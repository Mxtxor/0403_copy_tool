# 멀티턴 Context 분석 보고서

## 1. 목적
이 문서는 `api/main_chat.py` 기준으로 멀티턴 context가 유지되지 않는 원인을 빠르게 공유하기 위한 분석 보고서다.  
특히 `233줄이 직접 원인인지`, 아니면 `상태 초기화 패턴과 그래프 설계가 더 큰 원인인지`를 구분하는 데 초점을 둔다.  
대상 독자는 이후 이 코드를 이어서 보는 개발자와, 같은 이슈를 다시 추적해야 할 미래의 나 자신이다.  
이 문서는 구현 제안서가 아니라 원인 분석 보고서이며, 현재 API 스펙을 변경하지 않는다.

## 2. 결론 요약
- `233줄은 직접 원인이 아니다.`
- `130줄의 상태 재초기화는 간접 원인이다.`
- `실제 핵심 원인은 누적 messages를 프롬프트에 제대로 반영하지 않는 구조다.`
- `DB 대화 이력 저장과 LangGraph 추론 메모리가 분리되어 있다.`

정리하면, `state를 비워서 멀티턴이 깨진다`는 문제의식 자체는 맞지만, 정확한 지점은 반환 직전의 `233줄`보다 새 턴 진입 시 상태를 다시 구성하는 흐름과 그래프 노드의 입력 설계 쪽에 가깝다.

## 3. 코드 근거

### 3.1 요청 흐름과 상태 진입점
- `conversation_id`는 요청 본문에서 받거나 새로 생성된다.  
  근거: [main_chat.py:68](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L68)
- 이 값은 LangGraph 체크포인터의 `thread_id`로 매핑된다.  
  근거: [main_chat.py:69](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L69)
- 요청 시작 시 현재 체크포인트 상태를 먼저 읽는다.  
  근거: [main_chat.py:105](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L105)
- 인터럽트가 있는 경우 `graph.aupdate_state(...)`로 일부 필드만 주입한 뒤 `graph.ainvoke(None, config)`로 이어서 실행한다.  
  근거: [main_chat.py:113](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L113), [main_chat.py:119](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L119), [main_chat.py:125](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L125)
- 인터럽트가 없으면 새 `state`를 만들어 그래프를 시작한다.  
  근거: [main_chat.py:130](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L130), [main_chat.py:134](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L134)
- 실행 후 다시 상태를 읽어 인터럽트 여부를 판별한다.  
  근거: [main_chat.py:139](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L139)

### 3.2 `233줄`이 실제 그래프 상태를 초기화하지 않는 이유
- 문제로 지목된 코드는 반환 직전 로컬 변수 `state`를 다시 만드는 코드다.  
  근거: [main_chat.py:233](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L233)
- 이 시점에는 이미 최종 DB 저장과 커밋이 끝나 있다.  
  근거: [main_chat.py:231](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L231), [main_chat.py:232](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L232)
- `233줄` 뒤에는 `graph.aupdate_state(...)`도 없고, 새 `state`를 다시 `graph.ainvoke(...)`에 넘기는 호출도 없다. 곧바로 응답을 반환한다.  
  근거: [main_chat.py:234](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L234)
- 따라서 `233줄`은 체크포인트에 저장된 LangGraph 상태를 비우는 코드가 아니라, 함수 종료 직전의 로컬 변수 재할당에 가깝다.

### 3.3 새 턴 시작 시 실제로 주입되는 상태
- 새 턴에서는 `messages`, `question`, `user_feedback`, `user_topic`, `response`, `sql_response`를 포함한 `state`가 다시 만들어진다.  
  근거: [main_chat.py:130](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L130), [main_chat.py:131](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L131)
- 여기서 `user_feedback`, `response`는 빈 문자열로 들어가고, `sql_response`는 기본 문구로 다시 채워진다. 이 패턴은 체크포인트 상태 위에 새 값을 덮어쓸 가능성을 만든다.

### 3.4 DB 이력과 LangGraph 메모리가 분리되어 있음
- 대화 내용은 `save_chat_to_db(...)`를 통해 DB에 별도로 저장된다.  
  근거: [main_chat.py:73](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L73)
- 최종 응답 저장도 같은 함수로 처리된다.  
  근거: [main_chat.py:231](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L231)
- 하지만 `/api/chat` 경로 안에는 다음 요청에서 DB 이력을 다시 읽어 그래프 입력으로 복원하는 코드가 없다.
- 반대로 그래프 쪽 메모리는 `thread_id` 기반 체크포인터에 의존한다. 런타임 후보 구현 중 하나인 [agent.py:72](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/agent.py#L72), [agent.py:75](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/agent.py#L75)에서 `AsyncSqliteSaver`와 `interrupt_after` 설정을 확인했다.
- 즉, `DB 이력 저장`과 `추론 시 참조하는 메모리`가 현재는 서로 다른 층에 있다.

### 3.5 현재 인터페이스 / 타입
- 현재 API 스펙 변경은 없다. 이 보고서는 현재 인터페이스만 설명한다.
- `ChatMessage.conversation_id`는 클라이언트 세션 식별자 역할을 한다.  
  근거: [main_chat.py:28](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L28)
- 이 값은 LangGraph 쪽 `thread_id`로 전달되어 체크포인트 키가 된다.  
  근거: [main_chat.py:69](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L69)
- 검토한 런타임 후보 그래프 구현 기준으로 `messages`는 `add_messages` reducer가 적용된 누적 필드이고, `question`, `user_feedback`, `response`, `sql_response`는 일반 스칼라 필드다.  
  근거: [state_types.py:33](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L33), [state_types.py:34](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L34), [state_types.py:43](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L43), [state_types.py:44](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L44)

## 4. 원인 분석

### 4.1 직접 원인
- 그래프 노드들이 누적 `messages`보다 현재 턴 `question`을 더 강하게 사용한다.
- 예를 들어 검토한 런타임 후보 구현에서는 아래처럼 현재 질문이 주요 입력으로 들어간다.
- `guardrail` 단계는 현재 `question`만 기반으로 모델을 호출한다.  
  근거: [topic_decision_graph.py:88](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L88)
- `analyze_topic_node`도 현재 `question`을 중심으로 관련 문서를 찾고 호출한다.  
  근거: [topic_decision_graph.py:71](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L71), [topic_decision_graph.py:80](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L80)
- `prev_router`는 `question`, `glossary_result`, `user_feedback`를 주로 사용한다.  
  근거: [router_graph.py:25](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/router_graph.py#L25), [router_graph.py:30](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/router_graph.py#L30)
- `sql_generate`도 SQL 생성을 위해 현재 `question`을 직접 사용한다.  
  근거: [text2sql_graph.py:27](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/text2sql_graph.py#L27), [text2sql_graph.py:34](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/text2sql_graph.py#L34)
- 결과적으로 같은 `conversation_id`와 `thread_id`를 써도, 실제 모델 프롬프트는 이전 대화 전체보다는 방금 들어온 질문을 더 중심으로 보게 된다. 이 구조가 맥락 기억 실패의 핵심 원인이다.

### 4.2 간접 원인
- 새 턴에서 `user_feedback`, `response`, `sql_response` 등을 다시 비어 있거나 기본값인 상태로 주입한다.  
  근거: [main_chat.py:130](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L130), [main_chat.py:131](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L131)
- `messages`는 reducer가 있는 누적 필드지만, `question`, `user_feedback`, `response`, `sql_response` 같은 키는 일반 스칼라 필드이므로 새 값이 들어오면 이전 값이 덮어써질 수 있다.  
  근거: [state_types.py:33](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L33), [state_types.py:34](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L34), [state_types.py:41](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L41), [state_types.py:43](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/state_types.py#L43)
- 즉, `233줄`이 아니라 `새 턴 state 구성 방식`이 간접적으로 연속성을 약화시키는 쪽에 더 가깝다.

### 4.3 보조 위험요인
- `from agent import load_graph`는 bare import라서 런타임 경로 설정에 영향을 받는다. 현재 워크스페이스 안에는 로컬 `agent.py`가 없으므로 실제 어떤 그래프 구현이 로드되는지 환경에 따라 달라질 수 있다.  
  근거: [main_chat.py:9](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L9)
- 이번 분석에서는 `table_router` 분기와 인터럽트 처리 패턴이 더 잘 맞는 후보로 `t2sql_raw` 계열을 중심으로 확인했다. 다만 실제 배포 환경에서는 다른 후보가 로드될 수 있으므로, 이 부분은 반드시 런타임 기준 재확인이 필요하다.
- 보충질문 경로도 구조적으로 불안정하다. 예를 들어 검토한 후보 구현의 `clari`는 `PROMPT_CLARIFICATION`을 사용하지만 체인 입력은 `messages` 하나만 넘기고 있고, 반환은 등록된 노드명이 아닌 `"router"`로 이동하려고 한다.  
  근거: [router_graph.py:68](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/router_graph.py#L68), [router_graph.py:74](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/router_graph.py#L74), [router_graph.py:79](/e:/PROJECT/SK인텔릭스/0401/0401_retriever_tool/t2sql_raw/t2s/router_graph.py#L79)
- 이 보조 문제는 맥락 기억 실패와 별개로, 멀티턴 체감 품질을 추가로 악화시킬 수 있다.

## 5. 왜 233줄이 오해되기 쉬운가
- 코드 모양만 보면 `state = {...}`가 상태 초기화처럼 보인다.
- 하지만 실제로는 반환 직전의 로컬 변수 생성일 뿐이고, 이 값을 LangGraph에 다시 반영하는 호출이 없다.  
  근거: [main_chat.py:233](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L233), [main_chat.py:234](/e:/PROJECT/SK인텔릭스/0401/main_chat/api/main_chat.py#L234)
- 따라서 `state를 비워둔 탓`이라는 감각은 절반만 맞다. 문제의 핵심은 `233줄` 자체가 아니라, `130줄 이후 새 턴 state 설계`와 `그래프 노드가 누적 context를 실제 입력으로 거의 쓰지 않는 구조`다.

## 6. 참고 문서
- LangGraph persistence: <https://docs.langchain.com/oss/python/langgraph/persistence>
- LangGraph graph API / `add_messages`: <https://docs.langchain.com/oss/python/langgraph/use-graph-api>

위 문서 기준으로 `thread_id`는 체크포인트 단위의 식별자이고, `add_messages`는 메시지 누적용 reducer다. 즉, 저장 자체보다 `저장된 상태를 실제 노드 입력에서 어떻게 소비하느냐`가 멀티턴 품질에 직접 더 중요하다.

## 7. 후속 액션
1. 새 턴에서 과거 `messages`가 실제 프롬프트에 들어가는지 노드별 로그를 먼저 확인한다.
2. 요청 간 `conversation_id`와 `thread_id`가 항상 동일하게 이어지는지 서버 로그로 검증한다.
3. `DB 이력 복원`과 `LangGraph 체크포인터` 중 무엇을 단일 source of truth로 둘지 먼저 결정한 뒤 수정 방향을 고정한다.
