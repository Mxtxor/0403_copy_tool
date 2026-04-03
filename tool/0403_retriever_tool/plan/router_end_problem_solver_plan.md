# Response 미반환 문제 수정 계획

## 문제 배경

현재 `guardrail_router`가 `"NO"` 반환 시, `topic_router`가 `"END"` 반환 시 그대로 LangGraph의 `END`로 종료됩니다.
이때 `state["response"]`에 이미 값이 들어있어도 **그래프 외부 호출자(ainvoke 결과)에게 별도 응답 텍스트가 전달되지 않는 구조**입니다.  
`messages`는 `add_messages` reducer로 누적되지만, `response` 필드는 그냥 string이라 마지막으로 set한 노드의 값이 남아있을 수도, 없을 수도 있습니다.

### 핵심 문제 위치 (`agent.py` L50~54)

```python
# NO → 바로 END (response 없음)
graph_builder.add_conditional_edges("guardrail", guardrail_router, {"analyze_topic_node":"analyze_topic_node",
                                                                    "NO":"END"})

# END → 바로 END (response 없음)
graph_builder.add_conditional_edges("analyze_topic_node", topic_router, {"analyze_table_node":"analyze_table_node",
                                                                    "END":"END"})
```

---

## 해결 방향 비교

| 방법 | 설명 | 장점 | 단점 |
|---|---|---|---|
| **A. Command update** | 라우터 함수 내부에서 `Command(update={"response": "..."}, goto=END)` 반환 | 노드 추가 없음, 라우터에서 직접 처리 | 라우터가 routing + state update 두 가지 역할을 동시에 가짐 → 역할 혼재, 가독성↓ |
| **B. 응답 노드 추가** | `response_node`를 하나 만들고 edge를 `NO/END → response_node → END`로 연결 | 역할 분리 명확, 유지보수 편함, **주니어가 읽기 쉬움** | 노드·엣지 각 2줄씩 추가 |

> [!IMPORTANT]
> **추천: 방법 B (응답 노드 추가)**
> 
> - 라우터는 "어디로 갈지"만 결정, 노드는 "무엇을 할지"만 처리하는 **LangGraph 설계 원칙**에 부합합니다.
> - 코드 줄 수 차이가 거의 없고, 나중에 응답 포맷을 수정할 때 `response_node` 하나만 건드리면 됩니다.
> - 주니어 개발자가 그래프 흐름을 시각적으로 이해하기 훨씬 쉽습니다.

---

## 제안 구현 (최소 수정)

### 영향 받는 파일

| 파일 | 변경 내용 |
|---|---|
| `agent.py` | `response_node` 함수 추가 + `add_node` 1줄 + edge 2줄 수정 |

**topic_decision_graph.py, state_types.py 등은 수정 없음.**

---

### 변경 상세

#### 1. `response_node` 함수 추가 (agent.py 상단)

```python
async def response_node(state: State):
    """guardrail NO 또는 topic END 분기 시 state['response']를 그대로 반환"""
    return {"response": state.get("response", "답변할 수 없습니다.")}
```

#### 2. 노드 등록 (L47 이후)

```python
graph_builder.add_node("response_node", response_node)
```

#### 3. 엣지 수정 (L50~54)

```python
# Before
graph_builder.add_conditional_edges("guardrail", guardrail_router,
    {"analyze_topic_node": "analyze_topic_node", "NO": "END"})
graph_builder.add_conditional_edges("analyze_topic_node", topic_router,
    {"analyze_table_node": "analyze_table_node", "END": "END"})

# After
graph_builder.add_conditional_edges("guardrail", guardrail_router,
    {"analyze_topic_node": "analyze_topic_node", "NO": "response_node"})
graph_builder.add_conditional_edges("analyze_topic_node", topic_router,
    {"analyze_table_node": "analyze_table_node", "END": "response_node"})

graph_builder.add_edge("response_node", END)
```

---

## 그래프 흐름 (변경 후)

```mermaid
flowchart TD
    guardrail -->|YES| analyze_topic_node
    guardrail -->|NO| response_node
    analyze_topic_node -->|analyze_table_node| analyze_table_node
    analyze_topic_node -->|END| response_node
    response_node --> END
    analyze_table_node --> table_router
    table_router --> glossary
    glossary --> prev_router
    prev_router -->|sql_generate| sql_generate
    prev_router -->|END| END
    prev_router -->|prev_clari| prev_clari
    prev_clari --> clarification
    clarification --> prev_router
```

---

## 추가 확인 사항

> [!WARNING]
> `guardrail` 노드가 현재 `"YES"/"NO"` 대신 `AIMessage` 객체를 `messages`에 추가하고 있습니다.
> `guardrail_router`에서 `state.get('messages')[-1].content == "YES"` 로 체크 중인데,
> `response_node`에서 반환할 `state["response"]`가 아직 set되지 않은 경우(NO 분기는 `analyze_table_node`를 거치지 않음)
> 기본값 `"답변할 수 없습니다."` 처리가 필요합니다. → 위 코드에 이미 반영되어 있습니다.

---

## 검증 계획

- `guardrail`이 NO 반환하는 질문으로 `ainvoke` 실행 후 최종 state에 `response` 키 값 확인
- `topic_router`가 END 반환하는 케이스(topic 불일치)로 동일 검증
- 기존 정상 플로우(YES → analyze_table_node → ... → sql_generate)가 영향받지 않는지 확인

