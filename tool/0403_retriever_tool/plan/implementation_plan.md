# Glossary 노드 ReAct Agent 전환 계획

`t2sql_raw`의 `glossary()` 노드를 ReAct agentic 방식으로 교체하여, unresolved/ambiguous 용어 수를 줄이는 구현 계획입니다.

---

## 두 retriever 파일 비교 분석

| 항목 | `t2sql_raw/t2s/retriever.py` | `t2sql_tool/t2s/retriever.py` |
|------|-----|------|
| `SchemaIngestConfig` | ✅ 동일 | ✅ 동일 |
| `SchemaIngester` | ✅ 기본 구현 | ✅ 더 고도화된 구현 |
| `@tool` 데코레이터 | ❌ 없음 | ✅ 있음 (핵심) |
| `relevant_topic()` | ✅ | ✅ |
| `relevant_glossary()` | ⚠️ 단순버전 (필터 없음) | ✅ 고도화 (document_type 분류) |
| `relevant_table()` | ✅ **여기만 존재** | ❌ 없음 |
| `relevant_schema()` | ✅ topic+table 필터 포함 | ✅ 필터 없는 버전 |
| `normalize_doc()` | ✅ | ✅ |
| BM25 multi-field | ❌ 단일 필드(`text^3`) | ✅ 다중 필드 (`text^3`, `search_text^2` 등) |
| glossary 타입 분류 | ❌ | ✅ 비즈용어/표준용어/표준코드 분리 |
| `@tool` 목록 | ❌ | `glossary_retriever_tool`, `glossary_biz_retriever_tool`, `glossary_new_account_term_retriever_tool`, `glossary_new_account_code_value_retriever_tool`, `schema_retriever_tool` |

### ⚠️ `t2sql_raw`에만 있고, `t2sql_tool`에 없는 것

- **`relevant_table()`** — topic → 해당 테이블 목록을 OpenSearch `scan`으로 조회하는 함수
  - `analyze_table_node`가 이 함수를 사용 (`topic_decision_graph.py:92`)
  - `t2sql_tool/t2s/retriever.py`에 이식 필요

---

## 접근 방법 선택

### 방법 A: 두 파일 모두 import (빠름, 단기)
```python
# topic_decision_graph.py 상단
from t2s.retriever import SchemaIngester, SchemaIngestConfig  # raw: relevant_table용
from t2sql_tool.t2s.retriever import (                        # tool: @tool 함수들
    glossary_retriever_tool,
    glossary_biz_retriever_tool,
    ...
)
```
- **장점**: 빠르고 간단, 기존 코드 건드리지 않음
- **단점**: 패키지 경로 관리 필요 (`sys.path` 추가 또는 패키지 구조 정리), 두 파일이 각자 `SchemaIngester`를 초기화 → OpenSearch 연결이 2번 발생할 수 있음

### 방법 B: `relevant_table()`만 `t2sql_tool` retriever에 이식 (권장, 깔끔)
```python
# t2sql_tool/t2s/retriever.py에 relevant_table() 추가
# topic_decision_graph.py는 t2sql_tool retriever만 import
```
- **장점**: 단일 파일로 통일, 연결 중복 없음, 장기적으로 깔끔
- **단점**: `t2sql_tool/t2s/retriever.py` 수정 필요 (1개 함수 추가)

> **결론: 방법 B 권장** — `relevant_table()` 이식은 약 30줄이며 `opensearchpy.helpers` import만 추가하면 됨. 그 이후 모든 import를 `t2sql_tool` 하나로 통일 가능.

---

## 핵심: ReAct Agent 동작 방식

현재 `glossary()` 노드:
```
질문 → relevant_glossary() 1회 호출 → LLM이 resolved/unresolved 판단 → 끝
```

ReAct agent로 전환 후:
```
질문
  → LLM: "신규계정이 ambiguous, 비즈용어 검색 필요" → glossary_biz_retriever_tool("신규계정") 호출
  → LLM: "운용리스 unresolved, 표준용어 검색 필요" → glossary_new_account_term_retriever_tool("운용리스") 호출
  → LLM: "금융 resolved" → 종료
  → 최종 glossary_json 반환
```

---

## 영향받는 파일 목록

| 파일 | 변경 내용 |
|------|-----------|
| `t2sql_tool/t2s/retriever.py` | `relevant_table()` 메서드 추가 (약 30줄), `opensearchpy.helpers` import 추가 |
| `t2sql_raw/t2s/topic_decision_graph.py` | `glossary()` 노드 내부 ReAct agent로 교체, import를 `t2sql_tool` retriever로 변경 |

> `agent.py` — **변경 없음** ✅

---

## 제안하는 구현 상세

### 1단계: `t2sql_tool/t2s/retriever.py`에 `relevant_table()` 이식

`SchemaIngester` 클래스에 아래 메서드 추가:
```python
from opensearchpy import helpers  # 추가

def relevant_table(self, topic: str) -> str:
    query = {
        "_source": ["metadata"],
        "query": {"term": {"metadata.sjct_are_cls_nm": topic}}
    }
    all_docs = helpers.scan(
        self.bm25_topic_client.os_client,
        query=query,
        index=self.config.topic_collection_name
    )
    docs = ""
    for i, doc in enumerate(all_docs):
        docs += f'\n<item index="{i+1}">\n'
        docs += f"  - 테이블 물리명 : {doc['_source']['metadata']['tbl_phys_nm']}\n"
        docs += f"  - 테이블 논리명 : {doc['_source']['metadata']['tbl_lgcl_nm']}\n"
        docs += f"  - 테이블 설명: {doc['_source']['metadata']['tbl_dscr_cntt']}\n"
        docs += "</item>"
    return docs
```

### 2단계: `topic_decision_graph.py`의 `glossary()` 노드 교체

```python
# import 변경
from t2sql_tool.t2s.retriever import (
    glossary_retriever_tool,
    glossary_biz_retriever_tool,
    glossary_new_account_term_retriever_tool,
    glossary_new_account_code_value_retriever_tool,
)

# glossary() 노드
async def glossary(state: State):
    from langchain.agents import create_react_agent
    from langchain_core.prompts import PromptTemplate

    tools = [
        glossary_retriever_tool,
        glossary_biz_retriever_tool,
        glossary_new_account_term_retriever_tool,
        glossary_new_account_code_value_retriever_tool,
    ]

    react_prompt = PromptTemplate.from_template(PROMPT_GLOSSARY_REACT)  # 프롬프트 추가 필요
    agent = create_react_agent(llm, tools, react_prompt)
    agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True, max_iterations=5)

    response = await agent_executor.ainvoke({"input": state["question"]})
    glossary_json = _extract_glossary_json(response["output"])
    ...
```

### 3단계: `PROMPT_GLOSSARY_REACT` 프롬프트 작성

`t2sql_raw/t2s/prompt.py`에 ReAct용 프롬프트 추가 필요:
- unresolved/ambiguous가 있으면 추가 tool 호출 지시
- 최종 출력은 기존 `glossary_json` 형식 유지

---

## Open Questions

> [!IMPORTANT]
> **Q1. import 경로**: `t2sql_raw`에서 `t2sql_tool` 패키지를 import하려면 `sys.path` 설정이 필요합니다. 현재 실행 방식(WSL에서 직접 실행)을 고려할 때, `sys.path`를 `topic_decision_graph.py`나 `agent.py` 상단에서 추가하는 방식으로 진행해도 괜찮으신가요?

> [!IMPORTANT]
> **Q2. 프롬프트**: 기존 `PROMPT_GLOSSARY`를 ReAct 형식으로 수정해야 합니다. 기존 프롬프트를 덮어쓰는 방식으로 진행할까요, 아니면 `PROMPT_GLOSSARY_REACT`라는 새 이름으로 추가할까요?

> [!IMPORTANT]
> **Q3. AgentExecutor vs LangGraph 내장 ReAct**: `create_react_agent` + `AgentExecutor`를 쓸 수도 있고, LangGraph의 `create_react_agent` (langgraph 버전)를 써서 서브그래프로 구성할 수도 있습니다. 어느 방식이 더 선호하시나요? (LangGraph 방식이 async에 더 자연스럽습니다)

---

## Verification Plan

1. `t2sql_tool/t2s/retriever.py`의 `relevant_table()` 단독 테스트
2. `glossary()` 노드 단독 실행으로 `glossary_json`의 `unresolved` 수 비교 (before/after)
3. `agent.py`를 통해 전체 그래프 실행하여 정상 동작 확인
