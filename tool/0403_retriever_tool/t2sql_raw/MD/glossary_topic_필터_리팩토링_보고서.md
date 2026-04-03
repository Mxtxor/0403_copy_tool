# Glossary Topic 필터 리팩토링 보고서
작성 일시: 2026-04-02 17:22

## 결론

- 이번 리팩토링은 glossary 검색 경로의 `신규계정` 하드코딩을 제거하고, topic 분석 결과인 `state["topic_info"]["topic"]`을 실제 `sjct_are_cls_nm` 필터로 연결하는 최소 수정이다.
- 검색량 정책은 유지했다.
  - vector `top_k=50`
  - BM25 `k=20`
  - RRF merge + dedupe 유지
- graph 구조, OpenSearch 호출 횟수, LLM 호출 횟수는 늘리지 않았다.

## 배경

- 기존 glossary tool은 [`retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)에서 검색 그룹별 filter를 구성하고 있었다.
- 하지만 일부 tool은 `subject_area="신규계정"`이 고정되어 있어, topic router가 먼저 토픽을 확정해도 glossary retrieval 범위 제한에는 직접 반영되지 않았다.
- 이 상태에서는 topic을 정한 뒤에도 glossary 단계에서 타 topic 문서가 섞일 수 있고, topic router의 의미가 retrieval 관점에서는 약해진다.

## 변경 전 동작

- glossary agent는 [`topic_decision_graph.py:130`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L130 )에서 고정 tool 3개를 agent에 등록했다.
- `glossary_new_account_term_retriever_tool`, `glossary_new_account_code_value_retriever_tool`는 `신규계정`을 고정 subject filter로 사용했다.
- 비즈/용어/코드 검색량은 각각 vector 최대 50, BM25 최대 20이었지만, topic 분석 결과와 glossary filter가 직접 연결되지는 않았다.

## 변경 후 동작

### 1. topic 기반 tool 생성으로 변경

- [`retriever_tool.py:400`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py#L400 )에 `build_glossary_tools_for_topic(topic)`를 추가했다.
- 이 helper는 현재 topic을 캡처한 tool 3개를 동적으로 생성한다.
- tool 이름은 기존과 동일하게 유지했다.
  - `glossary_biz_retriever_tool`
  - `glossary_new_account_term_retriever_tool`
  - `glossary_new_account_code_value_retriever_tool`

### 2. glossary filter를 topic에 연결

- 각 tool은 내부적으로 [`retriever_tool.py:385`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py#L385 )에서 `_run_glossary_group_tool()`을 호출한다.
- 이때 `subject_area=normalized_topic`을 전달하므로, 실제 glossary search는 `document_type + sjct_are_cls_nm(topic)` 조합으로 제한된다.
- 비즈 tool도 동일하게 topic 기반 subject filter를 사용하도록 통일했다.

### 3. glossary node에서 동적 tool 주입

- [`topic_decision_graph.py:130`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L130 )에서 `topic = state["topic_info"]["topic"]`을 읽는다.
- [`topic_decision_graph.py:132`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L132 )에서 `build_glossary_tools_for_topic(topic)`로 현재 topic 전용 tool 목록을 만든다.
- 그 결과 glossary agent는 기존 고정 tool 목록이 아니라 현재 topic에 맞는 tool 세트를 사용하게 된다.

### 4. 프롬프트 설명 정렬

- [`prompt.py:190`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py#L190 )의 `PROMPT_GLOSSARY_REACT`를 수정했다.
- `신규계정 표준용어`, `신규계정 코드/값` 같은 고정 표현을 제거하고, 현재 확정된 topic 기준 검색이라는 설명으로 맞췄다.
- 프롬프트와 실제 retrieval 동작을 일치시켜 LLM이 tool 역할을 더 정확히 이해하도록 정리했다.

## 병목 및 유지보수 관점 평가

### 병목 여부

- 추가 OpenSearch 호출 없음
- 추가 LLM 호출 없음
- graph 배선 변경 없음
- 검색량 정책 유지

즉 최악의 비용 상한은 기존과 동일하다. 오히려 topic 필터가 추가되어 실제 후보군이 줄어들 수 있으므로, merge/dedupe 관점에서는 같거나 더 유리하다.

### 유지보수성

- topic 관련 binding을 [`retriever_tool.py:400`]( /c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py#L400 ) helper 한 곳으로 모았다.
- 기존 함수 시그니처와 agent graph 흐름을 유지해 코드 추적 난도를 낮췄다.
- 클래스 추가나 state 구조 변경 없이 함수 수준 helper만 추가했기 때문에 주니어 개발자도 읽기 쉬운 편이다.

## 영향 범위

- 직접 수정 파일
  - [`retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)
  - [`topic_decision_graph.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py)
  - [`prompt.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py)
- 간접 영향
  - glossary 검색 결과 문자열 제목
  - glossary agent가 tool을 선택할 때 이해하는 검색 범위 설명

## 검증 결과

### 완료한 검증

- `python -m py_compile`로 아래 3개 파일 문법 검증을 통과했다.
  - [`retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)
  - [`topic_decision_graph.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py)
  - [`prompt.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/prompt.py)
- 대상 코드 경로에서 `신규계정` 하드코딩이 남아 있지 않은 것을 확인했다.

### 아직 못 한 검증

- 현재 터미널 Python 환경에는 `langchain_core`가 없어 agent import 및 실런타임 호출 검증은 수행하지 못했다.
- 따라서 실제 OpenSearch 응답 기준으로 `topic="신규계정"`, `topic="금융"` 등의 케이스를 실행 확인하는 후속 smoke test가 있으면 더 안전하다.

## 권장 후속 확인

1. `agent.py` 실행 경로에서 실제 질문 1건으로 glossary 단계 로그를 확인한다.
2. `vector_docs_scores`, `bm25_docs`, `filter_query`를 pdb 또는 로그로 확인해 `sjct_are_cls_nm`가 topic 값으로 들어가는지 본다.
3. 신규계정이 아닌 토픽 1건을 추가로 확인해 하드코딩 제거 효과를 검증한다.

## 한 줄 요약

이번 리팩토링은 topic 분석 결과를 glossary retrieval filter에 직접 연결한 최소 수정이며, 비용 상한을 늘리지 않으면서 검색 노이즈를 줄이고 유지보수성을 개선하는 방향으로 정리되었다.
