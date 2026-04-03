# OpenSearch 표준용어 `samp_data_cntt` 메타데이터 반영 리팩토링 계획

## 요약
- 작업 대상은 [glue_query_0403.py](C:/Users/USER/Downloads/SK인텔릭스/0403/glue_query/glue_query_0403.py) 1개 파일이다.
- 현재 로직은 `표준` 데이터에 대해 schema row를 조회한 뒤 `build_standard_metadata()` 또는 `build_standard_code_metadata()`에서 OpenSearch metadata를 만든다.
- 변경 범위는 `word/schema` 원천 테이블명 교체와, schema row의 `samp_data_cntt`를 표준 문서 metadata에 선택적으로 추가하는 것만으로 제한한다.

## Phase 1. SQL 및 schema 정규화 변경
- `BASE_QUERY`의 원천 테이블을 `skm_dev.co_anly_pltf_t2s_word_m`로 변경한다.
- `build_schema_lookup_sql()`의 원천 테이블을 `skm_dev.co_anly_pltf_t2s_schema_m`로 변경한다.
- schema lookup SQL에서 `samp_data_cntt`를 함께 조회하도록 `SELECT` 절을 확장한다.
- `normalize_schema_row()` 반환 구조에 `samp_data_cntt`를 optional 필드로 추가한다.
- `fetch_schema_rows()`의 미스 사유 문자열도 새 schema 테이블명 기준으로 맞춘다.

## Phase 2. OpenSearch metadata 반영
- `build_standard_metadata()`에서 `schema_row["samp_data_cntt"]`가 null/blank가 아닐 때만 `metadata["samp_data_cntt"]`를 추가한다.
- `build_standard_code_metadata()`에도 동일 규칙을 적용해 표준 코드 문서에도 같은 schema row의 `samp_data_cntt`가 실리도록 한다.
- `build_metadata()` 공통 구조, `search_text`, `content`, `document_type`, 코드 조회/폴백 분기, `비즈` 경로는 변경하지 않는다.

## 인터페이스 변경
- OpenSearch 문서 metadata 스키마에 optional 필드 `samp_data_cntt: str`가 추가된다.
- 적용 대상은 `word_dvs_nm='표준'`이면서 schema row가 매칭된 문서만이다.
- `비즈` 문서와 schema 미매칭 시 동작은 기존과 동일하다.

## Phase 3. 검증 및 기록
- 문법 검증: `python -m py_compile glue_query/glue_query_0403.py`
- 행위 검증 1: `표준` + schema 매칭 + `samp_data_cntt` 존재 시 표준용어 문서 metadata에 `samp_data_cntt`가 포함되는지 확인한다.
- 행위 검증 2: `표준` + 코드 lookup 경로에서도 생성되는 코드 문서 metadata에 `samp_data_cntt`가 포함되는지 확인한다.
- 행위 검증 3: `samp_data_cntt`가 null/blank면 metadata key가 생성되지 않는지 확인한다.
- 회귀 검증 4: `비즈` 문서, schema 미매칭, 코드 fallback, `search_text/content` 구성, 문서 건수 집계가 기존과 동일한지 확인한다.
- 실행 단계에서는 사용자 지침에 따라 `edit_log.md`를 생성 또는 갱신해 수정 시각, 변경 사유, 영향 로직을 기록한다.

## 가정 및 기본값
- `samp_data_cntt`는 기존 문자열 정규화 규칙과 동일하게 처리한다.
- `metadata.samp_data_cntt`는 값이 있을 때만 넣고, 빈 값은 적재하지 않는다.
- “나머지 로직에는 수정사항 없음” 기준으로 `samp_data_cntt`는 metadata에만 추가하고 `search_text`나 `content` 본문에는 포함하지 않는다.
- 현재 작업 디렉터리는 Git 저장소가 아니므로, 실행 단계 검증은 파일 기준 확인과 런타임/문법 검증 중심으로 진행한다.
