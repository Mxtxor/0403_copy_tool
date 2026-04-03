# 토픽 기반 Glossary 필터 최소 리팩토링 계획

**수정 범위**
- `t2sql_raw` 런타임의 glossary retrieval 경로만 수정한다.
- `신규계정` 하드코딩을 제거하고, `state["topic_info"]["topic"]`을 `sjct_are_cls_nm` 필터로 연결한다.
- `top_k=50`, BM25 `k=20`, RRF merge, dedupe 로직은 유지한다.
- [retriever.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py)는 BM25 `k=20`이 이미 맞게 설정되어 있으므로 이번 변경 범위에서 제외한다.

**수정 예정 파일**
- [retriever_tool.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)
- [topic_decision_graph.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py)
- [prompt.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py)
- [edit_log.md](/c:/Users/USER/Downloads/SK인텔릭스/0402/edit_log.md)

**요약**
- glossary 단계에서 topic을 “판단만” 하지 않고 실제 retrieval filter에 반영한다.
- 비즈/용어/코드 3개 검색 모두 `document_type + sjct_are_cls_nm(topic)` 조합으로 제한한다.
- 기존 tool 이름과 호출 인자는 유지해서 그래프와 프롬프트 충돌을 최소화한다.

**구현 변경**
- [retriever_tool.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)
- 내부 검색 코어 `_build_glossary_group_filter()`와 `_run_glossary_group_tool()`는 유지한다.
- 새 내부 helper `build_glossary_tools_for_topic(topic: str)`를 추가해, 현재 topic을 캡처한 3개 tool을 반환하도록 한다.
- 반환되는 tool 이름은 기존과 동일하게 `glossary_biz_retriever_tool`, `glossary_new_account_term_retriever_tool`, `glossary_new_account_code_value_retriever_tool`로 유지한다.
- 세 tool 모두 내부적으로 `subject_area=topic`을 전달한다.
- 결과 섹션 제목은 `신규계정 표준용어`, `신규계정 표준코드` 같은 하드코딩 대신 `{topic} 표준용어`, `{topic} 표준코드`로 바꾼다.
- [topic_decision_graph.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py)
- static glossary tool import 3개를 제거하고 `build_glossary_tools_for_topic`만 import한다.
- `glossary(state)`에서 `state["topic_info"]["topic"]`을 읽어 topic-bound tool 목록을 생성한 뒤 `create_agent()`에 주입한다.
- tool 생성 시점은 `glossary` node 내부로 한정해, state 기반 동적 바인딩만 추가하고 그래프 구조는 유지한다.
- [prompt.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py)
- `PROMPT_GLOSSARY_REACT`의 설명을 `신규계정 표준용어/코드`에서 `현재 topic 기준 표준용어/코드`로 수정한다.
- tool 사용 규칙 문구는 유지하되, “현재 토픽 기준으로 검색된다”는 설명을 추가해 프롬프트와 실제 동작을 일치시킨다.
- [edit_log.md](/c:/Users/USER/Downloads/SK인텔릭스/0402/edit_log.md)
- 수정 시각, 하드코딩 제거 사유, `topic_info.topic -> sjct_are_cls_nm` 연결, 영향 받는 런타임 파일을 기록한다.

**인터페이스 영향**
- 기존 tool 이름은 유지한다.
- 기존 tool 인자 `query`, `top_k`, `weight_vector`는 유지한다.
- `State` 타입은 변경하지 않는다.
- 새로 추가되는 `build_glossary_tools_for_topic(topic)`는 내부 조립용 helper로만 사용한다.

**테스트 계획**
- `topic="신규계정"`일 때 비즈/용어/코드 3개 search 모두 `sjct_are_cls_nm="신규계정"` 필터가 vector와 BM25 양쪽에 들어가는지 확인한다.
- `topic="금융"` 같은 다른 토픽으로도 동일하게 동작해, 더 이상 `신규계정` 하드코딩에 묶이지 않는지 확인한다.
- glossary 결과 제목과 프롬프트 문구에 `신규계정` 고정 문자열이 남아 있지 않은지 확인한다.
- vector 50 + BM25 20, RRF merge, dedupe 결과 개수 정책이 기존과 동일한지 확인한다.
- `analyze_topic_node -> topic_router -> analyze_table_node -> glossary` 흐름이 그대로 유지되는지 smoke check 한다.

**가정 및 기본값**
- `glossary` node는 `topic_router` 통과 후에만 실행되므로 `state["topic_info"]["topic"]`은 유효한 `sjct_are_cls_nm` 값이라고 가정한다.
- 최소 수정 원칙에 따라 [agent.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/agent.py)의 그래프 배선, [retriever.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py)의 BM25 설정, `t2sql_tool` 복제본, MD 가이드는 이번 변경에서 제외한다.
- topic 추출 품질 자체를 높이는 작업은 이번 리팩토링 범위가 아니라 기존 topic 분석 로직의 별도 개선 과제로 분리한다.
