# edit_log

## 2026-04-03 15:15
- 변경 파일: `glue_query/glue_query_0403.py`
- 수정 유형: 리팩토링
- 변경 사유: OpenSearch 표준용어 적재 시 schema 테이블의 `samp_data_cntt`가 metadata로 전달되지 않아 검색/후처리 활용 정보가 누락되고 있었고, 적재 원천도 `co_anly_pltf_t2s_*` 운영 테이블명 기준으로 전환할 필요가 있었음.
- 상세 변경:
  - `BASE_QUERY`의 조회 대상을 `skm_dev.co_anly_pltf_t2s_word_m`로 변경함.
  - `build_schema_lookup_sql()`의 조회 대상을 `skm_dev.co_anly_pltf_t2s_schema_m`로 변경하고 `samp_data_cntt` 컬럼을 함께 조회하도록 확장함.
  - `normalize_schema_row()`에 `samp_data_cntt` 정규화 필드를 추가해 schema lookup 결과를 표준 metadata 생성 경로까지 전달하도록 수정함.
  - `build_standard_metadata()`와 `build_standard_code_metadata()`에서 `samp_data_cntt`가 null/blank가 아닐 때만 metadata에 `samp_data_cntt` 키를 적재하도록 수정함.
- 영향 범위 및 의존성:
  - 표준용어 문서 생성 경로: `iter_row_metadatas()` -> `build_standard_metadata()`
  - 표준코드 문서 생성 경로: `iter_row_metadatas()` -> `build_standard_code_metadata()`
  - schema 정규화 경로: `fetch_schema_rows()` -> `normalize_schema_row()`
  - 비즈 문서 경로, 코드 lookup/폴백 분기, `search_text`/`content` 구성 로직은 변경하지 않음.

## 2026-04-03 17:05
- 변경 파일: `glue_query/glossary_code_metadata_설계메모.md`, `glue_query/쿼리 관련 보고사항.md`, `edit_log.md`
- 수정 유형: 문서화
- 변경 사유: glossary 코드 메타데이터의 적재/조회 의도, fallback 기준, legacy metadata 구분 규칙을 추후 엔지니어가 동일하게 해석할 수 있도록 설계 메모형 문서가 필요했다.
- 상세 변경:
  - `glue_query/쿼리 관련 보고사항.md`는 기존 원문이 이미 반영된 상태임을 재확인하고 유지 대상으로 판단했다.
  - `glue_query/glossary_code_metadata_설계메모.md`를 신규 생성해 `topic_nm`, `document_type + sjct_are_cls_nm`, `source row / lookup row / schema row`, `word_phys_nm -> *_NM`, `metadata.code_value`, `prdt_grp_cd_nm`에 대한 해석 기준을 설계 메모형으로 정리했다.
  - 사용자 설계 의도와 현행 구현이 대체로 부합한다는 결론과 운영 시 주의사항을 문서화했다.
- 영향 범위 및 연관 로직:
  - 적재 로직 해석 기준: `glue_query/glue_query_0403.py`
  - glossary 조회/정규화 해석 기준: `tool/0403_retriever_tool/t2sql_raw/t2s/retriever_tool.py`
  - 코드 메타데이터 fallback 판단 기준: `build_standard_code_metadata()`, `resolve_code_name_metadata_key()`, `_normalize_glossary_metadata()`, `_resolve_glossary_code_name()`
