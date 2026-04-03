# `agent.py` - `sql_response()` 호환성 점검 보고서

## 1. 검토 목적
- `t2sql_raw/agent.py` 기준 실행 흐름에서 `sql_response()`가 실제로 호출되는지 확인한다.
- `sql_response()`가 현재 구조에서 런타임 오류를 유발하는지 확인한다.
- `agent.py`와 연결된 주요 노드(`topic_decision_graph.py`, `router_graph.py`, `text2sql_graph.py`)의 호환성을 함께 점검한다.

## 2. 검토 범위
- `t2sql_raw/agent.py`
- `t2sql_raw/t2s/topic_decision_graph.py`
- `t2sql_raw/t2s/router_graph.py`
- `t2sql_raw/t2s/text2sql_graph.py`
- `t2sql_raw/t2s/prompt.py`
- `t2sql_raw/t2s/state_types.py`
- `main_chat/api/main_chat.py`

## 3. `sql_response()` 사용 위치 조사 결과

### 3-1. 정의 위치
- `t2sql_raw/t2s/text2sql_graph.py`
  - `sql_response()` 함수 정의 존재

### 3-2. 참조 위치
- `t2sql_raw/agent.py`
  - `from t2s.text2sql_graph import sql_generate, feedback, sql_response`
  - `graph_builder.add_node("sql_response", sql_response)`
- `main_chat/api/main_chat.py`
  - `response['sql_response']` 값을 읽어 응답 JSON에 포함
  - 단, 여기서의 `sql_response`는 함수 호출이 아니라 state/result 필드명이다.

### 3-3. 실제 그래프 연결 여부
현재 `agent.py`의 그래프 edge는 아래 흐름이다.

```text
guardrail
-> analyze_topic_node
-> analyze_table_node
-> table_router
-> glossary
-> prev_router
   -> sql_generate
   -> prev_clari
   -> END
```

확인 결과:
- `sql_response` 노드는 등록은 되어 있음
- 하지만 `sql_response`로 들어가는 edge가 없음
- 즉, 현재 그래프 기준으로는 `sql_response()`가 실제 호출되지 않음

## 4. `sql_response()` 단독 구조 점검

### 4-1. 현재 함수 구조 요약
`sql_response()`는 내부에서:
- `PROMPT_SQL_RESPONSE`로 프롬프트 생성
- `state['messages'][-1].content`를 입력으로 LLM 호출
- 응답을 `messages`, `response`로 반환

### 4-2. 문제점
함수 마지막 `finally` 블록에서 아래를 수행한다.

```python
if conn: conn.close()
if cursor: cursor.close()
```

하지만 `sql_response()` 안에서는:
- `conn`을 생성하지 않음
- `cursor`를 생성하지 않음

즉, 현재 함수가 실제로 호출되면 `finally`에서 `UnboundLocalError`가 발생할 수 있다.

### 4-3. 결론
- `sql_response()` 함수 자체는 현재 구조상 안전하지 않다.
- 다만 현재 그래프에서는 도달 불가능하기 때문에, 지금 당장 실사용 경로에서 바로 터지는 상태는 아니다.

## 5. `agent.py` 기준 전체 호환성 점검 결과

### 5-1. 정상적으로 맞아진 부분
- `guardrail_router()`는 이제 `"analyze_topic_node"`를 반환하므로 `agent.py`의 conditional edge와 맞다.
- `analyze_table_node()`의 `relevant_table` 변수명 오류는 수정되어 이전의 확정 `NameError`는 사라졌다.
- `PROMPT_GLOSSARY_REACT` 추가 및 `glossary()`의 `create_agent` 전환은 현재 `agent.py` 흐름과 맞게 연결되어 있다.
- `PROMPT_SQL_RESPONSE`가 추가되어 `text2sql_graph.py` import 문제는 해소되었다.
- `router_graph.py`에 `StrOutputParser` import가 추가되어 `clari()`의 import 오류는 해소되었다.

### 5-2. 아직 남아 있는 주요 호환성 이슈

#### 이슈 1. `router_graph.py`의 router 출력 계약 불일치
`PROMPT_ROUTER`는 아래와 같은 형태를 요구한다.

```json
{
  "decision": ["SQL"],
  "reason": ["..."]
}
```

하지만 `router()`는 아래처럼 문자열과 직접 비교한다.

```python
if state.get("router")['decision'] == "SQL":
```

위와 같이 유지되면 모델이 프롬프트를 그대로 따르면:
- `decision`은 리스트가 될 가능성이 높고
- `router()`가 어떤 분기도 타지 못할 수 있다.

즉, 현재 실사용 경로에서 `sql_response()`보다 더 우선순위 높은 이슈는 `router` 계약 불일치다.

#### 이슈 2. `prev_router()`의 JSON 파싱 실패 후 처리
`json.loads()` 실패 시에도 마지막 return에서 `parsed_json`을 그대로 사용한다.

영향:
- 모델 응답이 형식에서 조금만 벗어나도 후속 예외 가능

#### 이슈 3. `state_types.py`의 타입 계약과 실제 사용 불일치
- `select_table: str`
- 실제 사용은 `state['select_table'][0]`

또한:
- `router: str`
- 실제 사용은 dict처럼 접근

즉, 런타임에서 항상 바로 터지진 않을 수 있어도 데이터 계약이 코드와 일치하지 않는다.

#### 이슈 4. `sql_response()`는 잠복 오류 상태
현재는 그래프가 도달하지 않아 잠복 상태이지만:
- future edge가 연결되거나
- 다른 곳에서 직접 호출되면
- `finally` 블록에서 예외가 날 가능성이 높다.

## 6. `main_chat.py` 관점에서의 해석
`main_chat/api/main_chat.py`는 현재:
- `graph.ainvoke(...)` 결과를 받고
- `response['sql_response']` 값을 응답에 포함한다.

여기서 말하는 `sql_response`는 함수 호출이 아니라 result key다.

따라서 현재 `main_chat.py`는:
- `sql_response()` 함수를 직접 실행하지 않음
- `sql_generate()`가 반환한 `sql_response` 문자열만 사용함

즉, API 기준 현재 문제는 `sql_response()`보다는:
- 그래프 분기
- router JSON 계약
- state 일관성
쪽에 더 가깝다.

## 7. 최종 결론

### 결론 1. `sql_response()` 자체
- 함수 단독 구조는 아직 문제 있음
- 실행되면 오류 가능성이 높음

### 결론 2. 현재 `agent.py` 실사용 경로
- 현재 그래프에서는 `sql_response()` 노드가 연결되지 않아 직접적인 장애 원인은 아님
- 즉, "지금 당장 이 함수 때문에 전체가 깨진다"는 결론은 아님

### 결론 3. 전체 호환성
- `agent.py`와 완전히 호환된 안정 상태라고 보긴 아직 어려움
- 현재 우선순위가 더 높은 이슈는 `router_graph.py`의 decision/reason 계약 불일치

## 8. 우선순위 정리
1. `router_graph.py`
   - `decision` / `reason` JSON 구조와 실제 비교 로직 정렬 필요
2. `prev_router()`
   - JSON 파싱 실패 시 fallback 처리 필요
3. `state_types.py`
   - 실제 사용하는 자료형과 선언 정합성 맞추기
4. `sql_response()`
   - future-safe 관점에서 `finally` 정리 필요

## 9. 한 줄 요약
현재 `sql_response()`는 함수 자체만 보면 위험하지만, `agent.py` 기준 현재 그래프에서는 아직 도달하지 않으므로 직접 원인은 아니다. 다만 전체 안정성 관점에서는 `router_graph.py` 쪽 호환성 문제가 더 우선이다.
