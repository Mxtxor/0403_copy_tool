# `retriever_tool.py`의 `samp_data_cntt` 대응 최소 리팩토링 계획

## Summary
- 대상은 [`tool/0403_retriever_tool/t2sql_raw/t2s/retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0403/tool/0403_retriever_tool/t2sql_raw/t2s/retriever_tool.py) 1파일로 한정한다.
- 전제는 이미 [`query/glue_query/glue_query_0403.py`](/c:/Users/USER/Downloads/SK인텔릭스/0403/query/glue_query/glue_query_0403.py)에서 `metadata.samp_data_cntt`가 적재되고 있다는 점이다.
- 목표는 `retriever_tool.py`가 이 메타데이터를 안전하게 정규화하고, 표준용어/코드 문서 출력에 선택적으로 노출하도록 만드는 것이다.
- 함수 시그니처, 검색 필터, BM25 필드, `search_text`, `content` 생성 방식은 바꾸지 않는다.
- 사용자 선택에 따라 이번 범위는 raw 툴만 수정하고, `t2sql_tool` 쪽 복제 로직과 테스트 파일 동기화는 제외한다.

## Implementation Changes
- `GLOSSARY_RESERVED_METADATA_KEYS`에 `samp_data_cntt`를 추가한다.
- 이유는 `_resolve_glossary_code_name()`가 예약 키가 아닌 첫 번째 non-empty 값을 `code_name`으로 잡는 구조라, `samp_data_cntt`가 코드명으로 오인되는 것을 막아야 하기 때문이다.
- `_normalize_glossary_metadata()` 반환값에 `samp_data_cntt`를 추가한다.
- 값은 `_first_non_empty(metadata.get("samp_data_cntt"))`로만 읽고, 별도 가공이나 fallback 확장은 하지 않는다.
- `_format_glossary_item()`에서 `document_type`이 `표준용어` 또는 `코드`일 때만 `samp_data_cntt`를 출력 후보로 본다.
- 출력 조건은 `normalized["samp_data_cntt"]`가 비어 있지 않을 때만으로 고정한다.
- 출력 위치는 `tbl_lgcl_nm`, `table_id` 뒤, `코드값/코드명` 앞에 둔다.
- 출력 라벨은 `샘플데이터(samp_data_cntt)`로 고정해 기존 포맷의 “한글 설명 + 원본 키” 패턴을 유지한다.
- `biz_term` 출력, 주제 필터, 벡터/BM25 랭킹, 문서 그룹화 로직은 변경하지 않는다.

## Public Interface
- 툴 반환 문자열 포맷에 optional 항목 1줄이 추가된다.
- 추가 대상은 표준용어/코드 문서뿐이며, 값이 없으면 기존 출력과 완전히 동일해야 한다.
- 새 출력 예시는 `- 샘플데이터(samp_data_cntt): ...` 형식으로 고정한다.

## Test Plan
- 정적 검증: `python -m py_compile tool/0403_retriever_tool/t2sql_raw/t2s/retriever_tool.py`
- 함수 스모크 1: 표준용어 metadata에 `samp_data_cntt`가 있으면 출력에 `샘플데이터(samp_data_cntt)` 줄이 포함되는지 확인한다.
- 함수 스모크 2: 코드 metadata에 `word_phys_nm`, 실제 코드값, `samp_data_cntt`가 있으면 `code_value`, `code_name`, `samp_data_cntt`가 각자 올바른 줄에 분리되어 나오는지 확인한다.
- 함수 스모크 3: 코드 metadata에 코드명 후보가 없고 `samp_data_cntt`만 있을 때 `code_name`이 `samp_data_cntt`로 오염되지 않는지 확인한다.
- 함수 스모크 4: `samp_data_cntt`가 null/blank면 출력 줄이 추가되지 않는지 확인한다.
- 회귀 검증: `GLOSSARY_BM25_FIELDS`, `_build_glossary_group_filter()`, `topic_nm` fallback, 기존 `code_value/code_name` 해석은 변경되지 않는지 확인한다.

## Assumptions
- `samp_data_cntt`는 적재 단계에서 이미 optional metadata로 들어오며, retrieval 단계에서는 검색용이 아니라 표시용 metadata로만 취급한다.
- 표준용어와 코드 문서만 schema 기반 metadata를 가지므로 `samp_data_cntt` 출력 대상도 이 두 문서형으로 제한한다.
- 이번 작업은 raw 툴 최소 수정이 목적이므로 [`tool/0403_retriever_tool/t2sql_tool/t2s/retriever.py`](/c:/Users/USER/Downloads/SK인텔릭스/0403/tool/0403_retriever_tool/t2sql_tool/t2s/retriever.py) 및 관련 테스트 동기화는 후속 범위로 남긴다.
- 실제 구현 시 repo 규칙에 따라 변경 고지 블록을 채팅 상단에 남기고, [`edit_log.md`](/c:/Users/USER/Downloads/SK인텔릭스/0403/edit_log.md)에 분 단위 시각과 영향 범위를 기록한다.
