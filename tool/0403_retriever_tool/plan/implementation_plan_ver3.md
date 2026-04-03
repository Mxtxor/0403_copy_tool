# Glossary 노드 `create_agent` 전환 — Final 계획서

`t2sql_raw`의 `glossary()` 노드를 `create_agent` 기반 agentic 방식으로 교체하여,
unresolved/ambiguous 용어 수를 줄이는 최종 구현 계획입니다.

---

## 논의 요약 (결정 사항)

| 항목 | 결정 |
|------|------|
| agent 구현 방식 | `from langchain.agents import create_agent` 사용 (`create_react_agent` deprecated) |
| async 처리 | `await agent.ainvoke()` 직접 사용 (Option C) — `asyncio.to_thread` 불필요 |
| retriever 파일 구조 | 두 파일 유지 (사수님 지침): `retriever.py` (raw) + `retriever_tool.py` (tool) |
| `retriever_tool.py` | `t2sql_tool/t2s/retriever.py`를 `t2sql_raw/t2s/`에 복사 → **이미 완료** ✅ |
| import 경로 | 같은 `t2s/` 폴더 내이므로 `sys.path` 조작 불필요 |
| `PROMPT_GLOSSARY` | 기존 유지 (5곳에서 AS-IS 경로로 사용 중), 신규 `PROMPT_GLOSSARY_REACT` 추가 |
| `SchemaIngester` 공유 | tool 호출마다 새로 생성 현행 유지 (LLM 대기시간에 비해 오버헤드 미미) |
| `agent.py` | **변경 없음** |

---

## 두 retriever 파일 역할 분리

```
t2sql_raw/t2s/retriever.py       — SchemaIngester 메서드 사용
                                    relevant_topic()   → analyze_topic_node
                                    relevant_table()   → analyze_table_node
                                    relevant_glossary(), relevant_schema(), relevant_fewshot()

t2sql_raw/t2s/retriever_tool.py  — @tool 함수만 사용 (복사 완료 ✅)
                                    glossary_biz_retriever_tool
                                    glossary_new_account_term_retriever_tool
                                    glossary_new_account_code_value_retriever_tool
                                    schema_retriever_tool
```

> [!NOTE]
> `t2sql_raw/t2s/retriever_tool.py`는 `t2sql_tool/t2s/retriever.py`의 복사본입니다.
> 두 파일은 독립적으로 유지되며, `retriever_tool.py`에도 자체 `SchemaIngester`가 포함되어 있습니다.

---

## PROMPT_GLOSSARY 사용처 조사 결과

`PROMPT_GLOSSARY`는 **절대 덮어쓰지 않는다.** 이유:

| 파일 | 용도 |
|------|------|
| `t2sql_raw/t2s/topic_decision_graph.py:L107` | 현재 `glossary()` 노드 → **교체 대상** |
| `t2sql_tool/t2s/topic_decision_graph.py:L95` | tool 쪽 동일 노드 |
| `t2sql_tool/react_ab_compare.py:L84` | AS-IS 비교 실험용 |
| `t2sql_tool/agent_ab_compare.py:L269` | AS-IS 비교 실험용 |
| `t2sql_tool/agent_ab_compare_group2.py:L263` | AS-IS 비교 실험용 |

**→ `PROMPT_GLOSSARY_REACT`라는 새 이름으로 `t2sql_raw/t2s/prompt.py`에 추가한다.**
`t2sql_tool/agent_ab_compare.py`의 `TOBE_COMPARE_SYSTEM_PROMPT`가 완성된 참고 예시로 존재한다.

---

## `create_agent` + `ainvoke()` 선택 이유

| 비교 | `asyncio.to_thread(invoke)` | `await ainvoke()` ← **채택** |
|------|-----|------|
| 스레드 풀 점유 | 있음 | 없음 |
| async tool 호환 | ❌ 깨질 수 있음 | ✅ 완벽 |
| OpenSearch 경합 위험 | ⚠️ 있음 | ✅ 없음 |
| 코드 복잡도 | 높음 | 낮음 |
| 현재 코드 스타일 일치 | `response = await chain.ainvoke(...)` 패턴 그대로 | ✅ 일치 |

---

## 영향받는 파일 목록

| 파일 | 변경 내용 | 상태 |
|------|-----------|------|
| `t2sql_raw/t2s/retriever_tool.py` | `t2sql_tool/t2s/retriever.py` 복사 | ✅ 완료 |
| `t2sql_raw/t2s/prompt.py` | `PROMPT_GLOSSARY_REACT` 상수 추가 (기존 `PROMPT_GLOSSARY` 유지) | ⬜ |
| `t2sql_raw/t2s/topic_decision_graph.py` | `glossary()` 노드 교체 + import 추가 | ⬜ |
| `t2sql_raw/t2s/retriever.py` | **변경 없음** | ✅ |
| `t2sql_tool/t2s/retriever.py` | **변경 없음** | ✅ |
| `t2sql_raw/agent.py` | **변경 없음** | ✅ |

---

## 구현 상세

### Step 1: `t2sql_raw/t2s/prompt.py` — `PROMPT_GLOSSARY_REACT` 추가

기존 `PROMPT_GLOSSARY` 뒤에 아래 내용 추가:

```python
PROMPT_GLOSSARY_REACT = """
너는 Text-to-SQL 사전 분석을 수행하는 agent다.

목표:
- 사용자 질문과 관련된 비즈니스 용어, 신규계정 표준용어, 신규계정 코드/값을 tool로 확인한다.
- 필요한 경우 tool을 재호출해 unresolved/ambiguous 항목을 보강한다.
- 다만 동일한 query를 의미 없이 반복 호출하지 말고, 무엇을 보강하려는지 분명할 때만 재호출한다.

tool 사용 규칙:
1. `glossary_biz_retriever_tool` — 비즈 용어 검색 (초기 탐색의 첫 번째)
2. `glossary_new_account_term_retriever_tool` — 신규계정 표준용어 검색 (두 번째)
3. `glossary_new_account_code_value_retriever_tool` — 신규계정 코드/값 검색 (세 번째)

최종 답변 형식 (반드시 준수, 블록 외 추가 설명 금지):
```json
{
  "resolved": ["확정적으로 특정할 수 있는 테이블명, 컬럼명, 용어 등"],
  "ambiguous": ["여러 후보가 있거나 해석 여지가 있는 항목과 이유"],
  "unresolved": ["전혀 근거를 찾지 못한 항목"],
  "rewritten_query": "검색 결과를 반영하여 재작성한 질문"
}
```
"""
```

---

### Step 2: `t2sql_raw/t2s/topic_decision_graph.py` — `glossary()` 노드 교체

#### 2-1. import 변경

```python
# 기존 (유지)
from t2s.retriever import SchemaIngestConfig, SchemaIngester

# 추가
from t2s.retriever_tool import (
    glossary_biz_retriever_tool,
    glossary_new_account_term_retriever_tool,
    glossary_new_account_code_value_retriever_tool,
)
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from t2s.prompt import (
    PROMPT_GUARDRAIL, PROMPT_ENTRY, PROMPT_TOPIC_ROUTER,
    PROMPT_GLOSSARY, PROMPT_TABLE_ENTRY, PROMPT_TABLE_ROUTER,
    PROMPT_GLOSSARY_REACT,  # 추가
)
```

#### 2-2. 헬퍼 함수 추가 (agent_ab_compare.py 참고)

```python
def _get_final_ai_text(messages: list) -> str:
    """agent 응답 메시지 리스트에서 최종 AI 텍스트만 추출."""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not (getattr(msg, "tool_calls", None) or []):
            content = msg.content
            return content if isinstance(content, str) else str(content)
    return ""
```

#### 2-3. `glossary()` 노드 교체

```python
# 기존 glossary() 노드 전체를 아래로 교체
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

    response = await agent.ainvoke(
        {"messages": [HumanMessage(content=state["question"])]},
    )

    final_text = _get_final_ai_text(response.get("messages", []))
    glossary_json = _extract_glossary_json(final_text)

    print(f"[LOG][glossary] glossary_json: {glossary_json}")
    print(f"[LOG][glossary] glossary_result: {final_text[:200]}")
    return {
        "messages": [final_text],
        "glossary_result": final_text,
        "glossary_json": glossary_json,
    }
```

> [!NOTE]
> `HumanMessage`는 이미 `topic_decision_graph.py`에 import되어 있으므로 추가 불필요.

---

## 동작 흐름 (Before → After)

### Before (단일 호출)
```
질문 → relevant_glossary() 1회 호출 → LLM 1회 판단 → glossary_json 반환
```

### After (ReAct 반복)
```
질문
  → agent: "신규계정 → 비즈용어 검색" → glossary_biz_retriever_tool("신규계정") 호출
  → agent: "운용리스 unresolved → 표준용어 검색" → glossary_new_account_term_retriever_tool("운용리스") 호출
  → agent: "금융 resolved, 리스 resolved" → 종료
  → glossary_json 반환 (unresolved/ambiguous 감소)
```

---

## SchemaIngester 공유 관련 (보류)

현재 `@tool` 함수들은 호출마다 `SchemaIngester`를 새로 생성하는 구조입니다.
agent 1회 실행에서 tool이 3회 호출되면 `SchemaIngester` 3개가 생성됩니다.

**지금 당장은 문제없음**: LLM 응답 대기(수 초) >> OpenSearch 연결 생성 오버헤드(< 1초)

추후 성능 문제가 실제로 발생할 경우, `retriever_tool.py`에 모듈 레벨 싱글턴 추가로 해결:
```python
_shared_ingester: SchemaIngester | None = None

def _get_shared_ingester() -> SchemaIngester:
    global _shared_ingester
    if _shared_ingester is None:
        _shared_ingester = SchemaIngester(SchemaIngestConfig())
    return _shared_ingester
```

---

## Verification Plan

1. `glossary()` 노드 단독 실행 → `glossary_json`의 `unresolved` 수 before/after 비교
2. `agent.py` 통해 전체 그래프 정상 실행 확인
3. `pdb.set_trace()` 제거 확인 (현재 `topic_decision_graph.py:106`에 남아있음)
