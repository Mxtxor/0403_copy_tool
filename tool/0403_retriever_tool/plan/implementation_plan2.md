# Glossary 노드 ReAct Agent 전환 계획

`t2sql_raw`의 `glossary()` 노드를 `create_agent` 기반 agentic 방식으로 교체하여, unresolved/ambiguous 용어 수를 줄이는 구현 계획입니다.

> [!NOTE]
> **사용자 답변 반영 (2026-04-01)**
> - Q1 (import 경로): `t2sql_tool/t2s/retriever.py`는 향후 `t2sql_raw/t2s/retriever_tool.py`로 복사될 예정. import 구문은 미리 그 경로로 작성.
> - ReAct 구현 방식: `create_react_agent` (deprecated) 대신 `from langchain.agents import create_agent` 사용.
> - 프롬프트: `PROMPT_GLOSSARY` 사용처를 전수 조사 후 결정.

---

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

## 접근 방법 결정

### ✅ 채택: `relevant_table()`을 `t2sql_tool/t2s/retriever.py`에 이식

`t2sql_tool/t2s/retriever.py`는 향후 `t2sql_raw/t2s/retriever_tool.py`로 복사될 예정이므로, **import 구문은 처음부터 아래 경로로 작성**한다:

```python
# topic_decision_graph.py
from t2s.retriever_tool import (
    SchemaIngestConfig,
    SchemaIngester,
    glossary_biz_retriever_tool,
    glossary_new_account_term_retriever_tool,
    glossary_new_account_code_value_retriever_tool,
    glossary_retriever_tool,
)
```

파일 복사 이전 임시 개발 단계에서는 `t2s/retriever_tool.py`가 없으므로 `t2sql_tool/t2s/retriever.py`를 직접 참조하거나, 복사 후 진행.

---

## PROMPT_GLOSSARY 사용처 조사 결과

`PROMPT_GLOSSARY`는 **두 개의 별도 파일에 정의**되어 있고, 여러 곳에서 사용 중이다.

| 파일 | 역할 |
|------|------|
| `t2sql_raw/t2s/prompt.py:L155` | raw 쪽 원본 프롬프트 (현재 `glossary()` 노드가 사용) |
| `t2sql_tool/t2s/prompt.py:L85` | tool 쪽 프롬프트 |

**사용 위치 전수 조사:**

| 파일 | 용도 |
|------|------|
| `t2sql_raw/t2s/topic_decision_graph.py:L107` | 현재 `glossary()` 노드 (→ **교체 대상**) |
| `t2sql_tool/t2s/topic_decision_graph.py:L95` | tool 쪽 동일 노드 |
| `t2sql_tool/react_ab_compare.py:L84` | AS-IS 비교 실험용 (단순 체인) |
| `t2sql_tool/agent_ab_compare.py:L269` | AS-IS 비교 실험용 |
| `t2sql_tool/agent_ab_compare_group2.py:L263` | AS-IS 비교 실험용 |

> [!IMPORTANT]
> **결론: `PROMPT_GLOSSARY`는 기존 AS-IS 경로에서 계속 사용되므로 절대 덮어쓰지 않는다.**
> ReAct agent용으로는 `PROMPT_GLOSSARY_REACT`라는 새 이름을 `t2sql_raw/t2s/prompt.py`에 추가한다.
> 이미 `t2sql_tool/agent_ab_compare.py`에 `TOBE_COMPARE_SYSTEM_PROMPT`라는 완성된 ReAct 시스템 프롬프트가 존재하므로, 이것을 그대로 참고/이식한다.

---

## 핵심: create_agent 기반 동작 방식

현재 `glossary()` 노드:
```
질문 → relevant_glossary() 1회 호출 → LLM이 resolved/unresolved 판단 → 끝
```

`create_agent`로 전환 후:
```
질문
  → agent: "신규계정이 ambiguous, 비즈용어 검색 필요" → glossary_biz_retriever_tool("신규계정") 호출
  → agent: "운용리스 unresolved, 표준용어 검색 필요" → glossary_new_account_term_retriever_tool("운용리스") 호출
  → agent: "금융 resolved" → 종료
  → 최종 glossary_json 반환
```

`create_agent` 사용 패턴 (기존 `agent_ab_compare.py` 참고):
```python
from langchain.agents import create_agent

def _build_glossary_agent(llm):
    return create_agent(
        model=llm,
        tools=[
            glossary_biz_retriever_tool,
            glossary_new_account_term_retriever_tool,
            glossary_new_account_code_value_retriever_tool,
        ],
        system_prompt=PROMPT_GLOSSARY_REACT,
    )
```

agent 호출 방식:
```python
response = agent.invoke(
    {"messages": [HumanMessage(content=state["question"])]},
    config={"configurable": {"thread_id": "..."}}
)
final_text = _get_final_ai_text(response.get("messages", []))
glossary_json = _extract_glossary_json(final_text)
```

---

## 영향받는 파일 목록

| 파일 | 변경 내용 |
|------|-----------|
| `t2sql_tool/t2s/retriever.py` | `relevant_table()` 메서드 추가 (약 30줄), `opensearchpy.helpers` import 추가 |
| `t2sql_raw/t2s/topic_decision_graph.py` | `glossary()` 노드를 `create_agent` 기반으로 교체, import 경로를 `retriever_tool`로 변경 |
| `t2sql_raw/t2s/prompt.py` | `PROMPT_GLOSSARY_REACT` 상수 추가 (기존 `PROMPT_GLOSSARY` 유지) |

> `agent.py` — **변경 없음** ✅

---

## 제안하는 구현 상세

### 1단계: `t2sql_tool/t2s/retriever.py`에 `relevant_table()` 이식

`SchemaIngester` 클래스에 아래 메서드 추가 (`t2sql_raw/t2s/retriever.py`의 `relevant_table()`을 그대로 이식):
```python
# 파일 상단 import에 추가
from opensearchpy import helpers

# SchemaIngester 클래스 내부에 추가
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
        doc_str = f'\n<item index="{i+1}">\n'
        doc_str += f"  - 테이블 물리명 : {doc['_source']['metadata']['tbl_phys_nm']}\n"
        doc_str += f"  - 테이블 논리명 : {doc['_source']['metadata']['tbl_lgcl_nm']}\n"
        doc_str += f"  - 테이블 설명: {doc['_source']['metadata']['tbl_dscr_cntt']}\n"
        doc_str += "</item>"
        docs += doc_str
    return docs
```

### 2단계: `t2sql_raw/t2s/prompt.py`에 `PROMPT_GLOSSARY_REACT` 추가

기존 `PROMPT_GLOSSARY`는 **유지**하고, `agent_ab_compare.py`의 `TOBE_COMPARE_SYSTEM_PROMPT`를 참고하여 아래를 추가:

```python
PROMPT_GLOSSARY_REACT = """
너는 Text-to-SQL 사전 분석을 수행하는 agent다.

목표:
- 사용자 질문과 관련된 비즈니스 용어, 신규계정 표준용어, 신규계정 코드/값을 tool로 확인한다.
- 필요한 경우 tool을 재호출해 unresolved/ambiguous 항목을 보강한다.

tool 사용 규칙:
1. `glossary_biz_retriever_tool` - 비즈 용어 검색 (기본 첫 번째)
2. `glossary_new_account_term_retriever_tool` - 신규계정 표준용어 검색
3. `glossary_new_account_code_value_retriever_tool` - 신규계정 코드/값 검색

최종 답변 형식 (반드시 준수):
```json
{
  "resolved": [...],
  "ambiguous": [...],
  "unresolved": [...],
  "rewritten_query": "..."
}
```
"""
```

### 3단계: `topic_decision_graph.py`의 `glossary()` 노드 교체

```python
# ── import 변경 ──────────────────────────────────────
# 기존:
from t2s.retriever import SchemaIngestConfig, SchemaIngester
# 변경 후 (retriever_tool.py 복사 완료 이후 최종 형태):
from t2s.retriever_tool import (
    glossary_biz_retriever_tool,
    glossary_new_account_term_retriever_tool,
    glossary_new_account_code_value_retriever_tool,
)
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, AIMessage
from t2s.prompt import PROMPT_GLOSSARY_REACT  # 새로 추가

# ── 헬퍼 함수 추가 (agent_ab_compare.py 참고) ──────────
def _get_final_ai_text(messages) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not (getattr(msg, "tool_calls", None) or []):
            return msg.content if isinstance(msg.content, str) else str(msg.content)
    return ""

# ── glossary() 노드 교체 ────────────────────────────
async def glossary(state: State):
    agent = create_agent(
        model=llm,
        tools=[
            glossary_biz_retriever_tool,
            glossary_new_account_term_retriever_tool,
            glossary_new_account_code_value_retriever_tool,
        ],
        system_prompt=PROMPT_GLOSSARY_REACT,
    )

    response = agent.invoke(
        {"messages": [HumanMessage(content=state["question"])]},
    )
    final_text = _get_final_ai_text(response.get("messages", []))
    glossary_json = _extract_glossary_json(final_text)

    print(f"[LOG][glossary] glossary_json: {glossary_json}")
    return {
        "messages": [final_text],
        "glossary_result": final_text,
        "glossary_json": glossary_json,
    }
```

> [!NOTE]
> `glossary()` 노드는 현재 `async`로 선언되어 있으나, `create_agent`가 반환하는 graph는 동기 `invoke()`를 사용한다. `await`가 필요 없으므로 `async def`를 `def`로 바꾸거나, `asyncio.to_thread()` 또는 `loop.run_in_executor()`로 래핑하는 방안을 고려해야 한다.

---

## 잔여 Open Questions

> [!IMPORTANT]
> **Q. `async def glossary()` 처리**: `create_agent`가 반환하는 객체는 `invoke()` (동기) 방식입니다. 현재 `glossary()`는 `async def`로 선언되어 있어 그냥 `agent.invoke()`를 호출해도 기술적으로는 동작하지만, LangGraph가 `async` 노드로 처리하는 방식과의 정합성 문제가 있을 수 있습니다.
> - **옵션 A**: `async def glossary()` 유지 + 내부에서 `asyncio.to_thread(agent.invoke, ...)` 사용
> - **옵션 B**: `def glossary()`로 동기 변환 (agent.py의 그래프 설정이 async를 요구하는지 확인 필요)
> 어느 쪽이 편하신가요?

---

## Verification Plan

1. `t2sql_tool/t2s/retriever.py`의 `relevant_table()` 단독 테스트
2. `glossary()` 노드 단독 실행으로 `glossary_json`의 `unresolved` 수 비교 (before/after)
3. `agent.py`를 통해 전체 그래프 실행하여 정상 동작 확인
