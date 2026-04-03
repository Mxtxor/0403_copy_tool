# 라우터 컨텍스트 인수인계 보고서

## 1. 문서 목적

이 문서는 `table_router`, `topic_router`, `analyze_table_node` 관련 대화 내용을 주제별로 정리한 인수인계용 보고서다.
주니어 개발자가 짧은 시간 안에 현재 상태를 이해하고, 어디부터 테스트하고 무엇을 최소 수정해야 하는지 바로 판단할 수 있도록 만드는 것이 목적이다.

기준 시점은 `2026-04-01`이며, 본 문서는 실제 코드 읽기와 대화에서 정리된 판단 근거를 함께 담고 있다.

## 2. 현재 그래프 구조에서 먼저 알아둘 점

관련 흐름은 대략 아래와 같다.

1. `guardrail`
2. `analyze_topic_node`
3. `analyze_table_node`
4. `table_router`
5. `glossary`
6. `prev_router`

확인한 주요 연결 지점은 다음과 같다.

- `t2sql_raw/agent.py:50`
  - `guardrail` 다음 분기는 `guardrail_router`가 담당한다.
- `t2sql_raw/agent.py:53`
  - 현재 `analyze_topic_node` 다음 분기도 `topic_router`가 아니라 `guardrail_router`로 연결돼 있다.
- `t2sql_raw/agent.py:56`
  - `analyze_table_node` 다음은 바로 `table_router`다.

즉, 현재 코드 기준으로는 `topic_router` 함수가 존재하더라도 실제 그래프 메인 흐름에서는 직접 사용되지 않는다.
반대로 `table_router`는 그래프에 실제로 연결돼 있으므로, 테스트 우선순위는 `table_router` 쪽이 더 높다.

## 3. 우리가 대화에서 정리한 핵심 질문과 결론

### 3-1. `table_router`, `topic_router`를 어떻게 빨리 테스트할까?

결론은 `그래프 전체 E2E 테스트`보다 `라우터 함수 단위 스모크 테스트`가 더 낫다는 것이었다.

그 이유는 다음과 같다.

- `topic_router`는 현재 그래프에 직접 연결돼 있지 않다.
- `analyze_table_node`가 아직 불안정해서 그래프 전체를 돌리면 라우터 문제와 앞단 문제를 분리하기 어렵다.
- 저장소에 `pytest` 설정이 명확하지 않아도, 임시 스크립트 1개로 빠르게 검증할 수 있다.

### 3-2. 왜 `analyze_table_node`가 불안정하다고 봤나?

대화에서 정리한 근거는 아래 3가지다.

1. 런타임 에러 가능성
   - `t2sql_raw/t2s/topic_decision_graph.py:97`
   - `response = await chain.ainvoke({"relevant_table":relevant_table})`
   - 여기서 `relevant_table` 변수는 함수 안에서 정의되지 않았다.
   - 위에서 만든 변수명은 `relevant_documents`라서 현재 형태로는 `NameError` 가능성이 높다.

2. 다음 노드로 데이터 전달이 안 됨
   - `analyze_table_node`는 `response`를 받은 뒤 반환값이 없다.
   - 그런데 다음 노드 `table_router`는 이전 단계 결과를 입력으로 써야 한다.
   - 반환이 없으면 상태 업데이트가 비어 있어 흐름이 끊기거나 엉뚱한 이전 메시지를 참조할 수 있다.

3. 입력 키 이름이 일관되지 않음
   - 체인 구성에서는 `relevant_table`과 `relevant_documents`가 섞여 있다.
   - 프롬프트 템플릿도 `{relevant_documents}`를 기대한다.
   - 이런 상태는 당장 한 번 고쳐도 이후 유지보수에서 다시 깨질 가능성이 높다.

## 4. 주니어가 1시간 안에 할 수 있는 가장 단순한 테스트 전략

### 4-1. 원칙

- 그래프 전체를 먼저 돌리지 않는다.
- `topic_router`와 `table_router`를 함수 단위로 따로 본다.
- 실패하더라도 "어느 함수에서 왜 실패했는지"가 바로 보이게 한다.

### 4-2. 테스트 우선순위

1. `topic_router`
   - 순수 분기 함수에 가깝기 때문에 가장 먼저 본다.
   - 입력만 맞으면 빠르게 결과를 확인할 수 있다.

2. `table_router`
   - 실제 LLM 응답과 JSON 파싱이 섞여 있으므로 스모크 테스트로 확인한다.

3. `analyze_table_node`
   - 라우터 테스트 전에 최소한의 정상 입력을 다음 노드에 넘길 수 있는지 확인한다.

### 4-3. 빠른 테스트 예시

아래는 대화에서 추천한 가장 단순한 실행 예시다.

```python
import asyncio
from langchain_core.messages import AIMessage
from t2s.topic_decision_graph import topic_router, table_router

async def main():
    topic_cases = [
        ("same_topic", {"user_topic": "매출", "topic_info": {"topic": "매출"}}, "analyze_table_node"),
        ("diff_topic", {"user_topic": "매출", "topic_info": {"topic": "회원"}}, "analyze_topic_node"),
    ]

    for name, state, expected in topic_cases:
        result = await topic_router(state)
        print(name, result, "PASS" if result == expected else "FAIL")

    table_state = {
        "user_table": "1",
        "messages": [AIMessage(content="1. sales_daily\n2. customer_master")]
    }

    try:
        result = await table_router(table_state)
        print("table_router", result)
    except Exception as e:
        print("table_router_error", type(e).__name__, str(e))

asyncio.run(main())
```

### 4-4. 테스트 통과 기준

- `topic_router`
  - 같은 주제면 `analyze_table_node`
  - 다른 주제면 `analyze_topic_node`
- `table_router`
  - 최소한 `{"select_table": ...}` 형태를 반환해야 한다.
- `analyze_table_node`
  - 다음 노드가 사용할 메시지나 문서 후보를 상태에 반환해야 한다.

## 5. 코드별 상태 정리

### 5-1. `topic_router`

위치:
- `t2sql_raw/t2s/topic_decision_graph.py:125`

현재 동작:
- `state["user_topic"]`와 `state["topic_info"]["topic"]`를 비교한다.
- 같으면 `analyze_table_node`
- 다르면 `analyze_topic_node`

판단:
- 함수 자체는 단순하다.
- 다만 현재 그래프 메인 흐름에서는 직접 연결되어 있지 않다.
- 따라서 "함수는 있어도 실제 운영 흐름에서 안 쓰일 수 있다"는 점을 함께 기억해야 한다.

### 5-2. `table_router`

위치:
- `t2sql_raw/t2s/topic_decision_graph.py:149`

현재 동작:
- 사용자의 테이블 선택값 `user_table`
- 직전 메시지의 테이블 후보 목록 `state["messages"][-1].content`
- 위 두 값을 기반으로 LLM 호출 후 JSON에서 `select_table`을 꺼낸다.

판단:
- 그래프에 실제 연결돼 있어서 우선 테스트 대상이다.
- 다만 직전 노드가 제대로 메시지를 남겨주지 않으면 정상 동작하기 어렵다.
- JSON 파싱 실패 시 `select_table` 키가 없을 수 있어 예외 가능성이 있다.

### 5-3. `analyze_table_node`

위치:
- `t2sql_raw/t2s/topic_decision_graph.py:87`

현재 판단:
- 가장 먼저 손봐야 할 후보다.
- 이유는 런타임 에러 가능성과 상태 미반환 문제가 동시에 있기 때문이다.

## 6. 최소 수정안

주니어 개발자가 몇 시간 안에 처리할 수 있는 가장 작은 수정은 `analyze_table_node`만 먼저 안정화하는 것이다.

권장 최소 수정안:

```python
async def analyze_table_node(state: State):
    config = SchemaIngestConfig()
    client = SchemaIngester(config)

    relevant_documents = client.relevant_table(state["topic_info"]["topic"])
    prompt = ChatPromptTemplate.from_template(PROMPT_TABLE_ENTRY)

    chain = {
        "relevant_documents": RunnablePassthrough() | itemgetter("relevant_documents")
    } | prompt | llm

    response = await chain.ainvoke({
        "relevant_documents": relevant_documents
    })

    return {"messages": [response.content]}
```

이 수정의 의미는 아래와 같다.

- 미정의 변수 `relevant_table` 제거
- 입력 키 이름을 `relevant_documents`로 통일
- `table_router`가 읽을 수 있도록 결과를 `messages`에 저장

추가로 가능하면 아래 1줄도 같이 보완하면 좋다.

```python
return {"select_table": table_router_json.get("select_table", [])}
```

이렇게 하면 `table_router`에서 LLM 응답 JSON이 기대와 다를 때 `KeyError` 위험을 줄일 수 있다.

## 7. 주니어 작업 순서 추천

### 단계 1. 함수 단위 테스트 먼저

- `topic_router` 분기 확인
- `table_router` 스모크 테스트 확인

### 단계 2. `analyze_table_node` 최소 수정

- 변수명 정리
- 반환값 추가

### 단계 3. 다시 함수 단위 테스트

- `analyze_table_node` 결과가 `messages`에 들어오는지 확인
- 그 상태로 `table_router`가 정상 실행되는지 확인

### 단계 4. 마지막에 그래프 흐름 확인

- 그제서야 `agent.py` 전체 흐름 점검
- 특히 `topic_router`가 정말 그래프에서 필요한지, 아니면 현재 구조상 제거 대상인지 판단

## 8. 주니어가 헷갈리기 쉬운 포인트

1. `topic_router` 함수가 있다고 해서 실제 그래프에서 쓰이는 것은 아니다.
2. `table_router` 문제처럼 보여도 실제 원인은 직전 노드 `analyze_table_node`일 수 있다.
3. LLM 기반 함수는 "예외 없이 실행됐다"와 "정상 계약을 만족했다"가 다르다.
4. 이 작업에서는 처음부터 큰 리팩토링보다, 상태 전달 계약을 맞추는 작은 수정이 더 중요하다.

## 9. 최종 한 줄 정리

현재 기준 최우선은 `analyze_table_node`를 최소 수정으로 안정화하고, `topic_router`는 함수 단위로만 검증하며, `table_router`는 직전 상태를 포함한 스모크 테스트로 확인하는 것이다.
