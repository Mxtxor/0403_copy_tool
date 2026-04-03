# 토픽 기반 Glossary 필터 최소 리팩토링 계획 v2

**수정 범위**
- `t2sql_raw` 런타임의 glossary 검색 경로만 수정한다.
- `신규계정` 하드코딩을 제거하고 `state["topic_info"]["topic"]`을 `sjct_are_cls_nm` 필터로 연결한다.
- 검색량 정책은 유지한다.
  - vector `top_k=50`
  - BM25 `k=20`
  - RRF merge + dedupe 유지
- 병목을 만들 수 있는 구조 변경은 하지 않는다.
  - 그래프 구조 유지
  - 추가 OpenSearch 호출 없음
  - 추가 LLM 호출 없음

**수정 예정 파일**
- [retriever_tool.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)
- [topic_decision_graph.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py)
- [prompt.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py)
- [edit_log.md](/c:/Users/USER/Downloads/SK인텔릭스/0402/edit_log.md)

## 요약
- 지금 구조를 최대한 유지한 채, glossary tool의 `subject_area`만 동적으로 바꾼다.
- 핵심은 “topic을 구한다”에서 끝내지 않고 “그 topic으로 실제 검색 범위를 제한한다”까지 연결하는 것이다.
- 구현은 주니어 개발자도 읽기 쉬운 수준으로, helper 1개 추가와 호출부 1곳 교체 중심으로 끝낸다.

## 구현 변경
- [retriever_tool.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)
- 기존 검색 코어 `_build_glossary_group_filter`, `_collect_glossary_group_docs`, `_run_glossary_group_tool`는 그대로 둔다.
- 새 helper `build_glossary_tools_for_topic(topic: str)`를 추가한다.
- 이 helper는 현재 topic을 캡처한 3개 tool을 반환한다.
- 반환 tool 이름은 기존과 동일하게 유지한다.
  - `glossary_biz_retriever_tool`
  - `glossary_new_account_term_retriever_tool`
  - `glossary_new_account_code_value_retriever_tool`
- 세 tool 모두 내부적으로 `subject_area=topic`을 전달한다.
- 비즈 tool도 `document_type="비즈용어"`와 함께 `sjct_are_cls_nm=topic`을 걸도록 맞춘다.
- 결과 섹션 제목은 고정 문자열 대신 topic 기반으로 바꾼다.
  - 예: `{topic} 표준용어`, `{topic} 표준코드`
- `query`, `top_k`, `weight_vector` 시그니처는 그대로 유지한다.

- [topic_decision_graph.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py)
- 고정 import된 3개 tool 대신 `build_glossary_tools_for_topic`만 import한다.
- `glossary(state)`에서 `topic = state["topic_info"]["topic"]`을 읽는다.
- `tools = build_glossary_tools_for_topic(topic)`로 tool 목록을 생성해 `create_agent()`에 넣는다.
- 그래프 노드 순서와 흐름은 유지한다.
  - `analyze_topic_node -> topic_router -> analyze_table_node -> table_router -> glossary`

- [prompt.py](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py)
- `PROMPT_GLOSSARY_REACT`에서 `신규계정 표준용어`, `신규계정 코드/값` 같은 고정 문구를 제거한다.
- “현재 확정된 topic 기준으로 비즈/용어/코드 검색”이라는 설명으로 바꾼다.
- tool 이름은 그대로 두고, 실제 검색 범위가 현재 topic 기준이라는 점만 명확히 적는다.

- [edit_log.md](/c:/Users/USER/Downloads/SK인텔릭스/0402/edit_log.md)
- 변경 시각, 하드코딩 제거 이유, 영향 경로를 기록한다.
- `topic_info.topic -> glossary sjct_are_cls_nm` 연결 사실을 남긴다.

## 병목 및 유지보수 체크
- 이번 변경은 검색 횟수를 늘리지 않는다.
- vector 50 + BM25 20 구조를 유지하므로 최악의 retrieval 비용은 기존과 동일하다.
- topic 필터가 추가되므로 실제 결과 후보군은 더 좁아져 merge/dedupe 비용은 같거나 감소한다.
- helper 1개로 topic binding을 몰아두기 때문에, 추후 topic 관련 수정 지점이 한 곳으로 줄어든다.
- 복잡한 클래스 추가, state 확장, graph 재배선은 하지 않는다.
- `SchemaIngester` 재사용 최적화 같은 더 큰 성능 리팩토링은 이번 범위에서 제외한다.
  - 이유: 최소 수정 원칙을 깨고 코드 이해 난도를 올릴 수 있기 때문

## 테스트 계획
- `topic="신규계정"`일 때 3개 tool 모두 `sjct_are_cls_nm="신규계정"`으로 검색되는지 확인한다.
- `topic="금융"` 같은 다른 토픽에서도 동일하게 동작하는지 확인한다.
- 더 이상 `subject_area="신규계정"` 하드코딩이 남아 있지 않은지 확인한다.
- tool 1회 호출당 retrieval 정책이 유지되는지 확인한다.
  - vector 최대 50
  - BM25 최대 20
  - 합산 후 dedupe
- glossary 결과 문자열 제목이 topic에 맞게 바뀌는지 확인한다.
- `topic_info.topic`을 내려받아도 graph 흐름이나 router 판단이 깨지지 않는지 smoke test 한다.

## 가정 및 기본값
- `state["topic_info"]["topic"]`은 현재 런타임에서 사실상 `sjct_are_cls_nm`에 대응되는 값으로 사용한다.
- `glossary` 노드는 topic 확정 이후에만 실행되므로 topic은 비어 있지 않다고 가정한다.
- topic이 비정상 문자열인 경우의 별도 방어 로직은 이번 최소 수정 범위에서 추가하지 않는다.
- `t2sql_tool` 복제 경로와 MD 문서 업데이트는 이번 구현 범위에서 제외한다.
