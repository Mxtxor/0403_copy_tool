# `query3.py` 인덱스 메타데이터 경우의 수 보고서

문서 기준 코드 시점: `glue_query/query3.py`의 `build_metadata()` 구현(공통 metadata에 `document_type` 포함).

## phase1. 분석 범위와 기준

- 분석 대상 파일: `glue_query/query3.py`
- 분석 기준 시점: `metadata.code_value` 예외 분기가 반영된 최신 `query3.py`
- 소스 대상 범위: `BASE_QUERY`는 `word_dvs_nm IN ('비즈', '표준')`만 조회한다.
- 인덱스 적재 방식: `SchemaIngester.ingest_words()`는 `texts = [metadata["content"] ...]`를 본문으로 쓰고, 같은 metadata dict를 `add_texts(..., metadatas=metadatas)`로 함께 적재한다. 즉 `content`는 문서 본문이면서 metadata에도 중복 저장된다.
- 실제 분기 진입점: `iter_row_metadatas()`
- metadata 생성 함수
  - 비즈 용어: `build_biz_metadata()`
  - 표준 용어: `build_standard_metadata()`
  - 표준 코드: `build_standard_code_metadata()`

## phase2. 모든 적재 문서의 공통 metadata

`build_metadata()`는 적재되는 모든 문서에 아래 10개 key를 공통으로 만든다.

| key | 값 출처 | 비고 |
| --- | --- | --- |
| `sjct_are_cls_nm` | 분기별 인자 | 비즈는 `None`, 표준/코드는 schema row 값 |
| `word_phys_nm` | source row | 원본 물리명 |
| `word_lgcl_nm` | source row | 원본 논리명 |
| `word_eng_nm_cntt` | source row | 원본 영문명 |
| `word_hngl_cntt` | source row | 원본 설명 |
| `data_type` | source row | 원본 데이터 타입 |
| `data_type_size` | source row | 원본 데이터 타입 크기 |
| `document_type` | 분기별 인자 | 문서 유형(`비즈용어`/`용어`/`코드`) |
| `search_text` | 분기별 조합 문자열 | 검색 확장용 |
| `content` | 분기별 조합 문자열 | 실제 인덱스 본문으로도 사용 |

공통 규칙은 아래와 같다.

- `add_optional_metadata()`는 값이 `None`이 아닐 때만 key를 넣는다.
- 따라서 같은 case 안에서도 optional key는 빠질 수 있다.
- `search_text`, `content`는 `None` 값을 제외하고 조합된다.
- 표준 코드형 문서도 공통 10키를 먼저 만들고, 그 위에 schema 정보와 동적 key를 덧붙인다.

## phase3. 처리 결과 전체 요약

`iter_row_metadatas()` 기준으로 source row는 최종적으로 아래 9가지 결과 중 하나로 귀결된다.

| case | 진입 조건 | 최종 결과 | 문서 수 |
| --- | --- | --- | --- |
| 1 | `word_dvs_nm == '비즈'` | 비즈 metadata 적재 | 1 |
| 2 | 표준인데 schema lookup 0건 또는 조회 실패 | 적재 안 함 | 0 |
| 3 | 표준이고 `cd_type_nm` 공란 | 표준 용어 metadata 적재 | `len(schema_rows)` |
| 4 | 표준이고 `cd_type_nm` 존재, `cd_grp_id` 공란 | 표준 용어 metadata 적재 | `len(schema_rows)` |
| 5 | 표준 코드 후보지만 `build_lookup_spec()` 실패 | 표준 용어 metadata fallback 적재 | `len(schema_rows)` |
| 6 | 표준 코드 후보지만 lookup 결과 0건 또는 lookup 조회 실패 | 표준 용어 metadata fallback 적재 | `len(schema_rows)` |
| 7 | 표준 코드 후보이며 lookup 성공, 하지만 schema row별 코드 문서 조건 미충족 | 실패한 schema row만 표준 용어 metadata fallback 적재 | 실패한 schema row 수 |
| 8 | 표준 코드 후보이며 lookup 성공, 코드 칼럼은 있으나 명칭 칼럼 없음 | `metadata.code_value` 기반 코드 metadata 적재 | 성공 schema row 수 x `len(lookup_rows)` |
| 9 | 표준 코드 후보이며 lookup 성공, 동적 명칭 칼럼도 찾음 | 동적 명칭 컬럼 기반 코드 metadata 적재 | 성공 schema row 수 x `len(lookup_rows)` |

중요한 점은 case 3, 4, 5, 6, 7이 서로 다른 분기이지만 최종 metadata shape는 모두 `build_standard_metadata()`로 수렴한다는 점이다.

## phase4. 최종 metadata shape 요약

실제 인덱스에 들어가는 metadata shape는 최종적으로 4종이다.

| shape | 생성 함수 | 핵심 추가 key |
| --- | --- | --- |
| 비즈 용어형 | `build_biz_metadata()` | optional `smn_word_nm` |
| 표준 용어형 | `build_standard_metadata()` | optional `tbl_lgcl_nm`, `table_id` |
| 표준 코드형 A | `build_standard_code_metadata()` | `<word_phys_nm>`, `code_value` |
| 표준 코드형 B | `build_standard_code_metadata()` | `<word_phys_nm>`, `<resolved_name_column>` |

`표준 코드형 A`와 `표준 코드형 B`의 차이는 코드명 저장 위치뿐이다.

- A: 명칭 칼럼을 찾지 못했지만 코드 칼럼은 존재하는 경우, `metadata.code_value`에 코드명을 저장
- B: 명칭 칼럼을 찾은 경우, `metadata.<실제 명칭 칼럼명>`에 코드명을 저장

## phase5. 경우의 수별 상세

### case1. 비즈 용어 적재

- 분기 조건: `row["word_dvs_nm"] == "비즈"`
- 생성 함수: `build_biz_metadata()`
- 최종 metadata key
  - 공통 10개 key
  - optional `smn_word_nm`
- `search_text` 구성 요소
  - `word_lgcl_nm`
  - `word_phys_nm`
  - `word_eng_nm_cntt`
  - `word_hngl_cntt`
  - `smn_word_nm`
  - 상수 `"비즈"`
- `content` 구성 라벨
  - `용어구분: 비즈`
  - `용어명: ...`
  - `물리명: ...`
  - `영문명: ...`
  - `설명: ...`
  - `데이터타입: ...`
  - `연관어: ...`
  - `문서유형: 비즈용어`
- 특징
  - `sjct_are_cls_nm`는 항상 `None`
  - schema 정보(`tbl_lgcl_nm`, `table_id`)는 없다
  - 코드 관련 동적 key는 없다

예시

```json
{
  "sjct_are_cls_nm": null,
  "word_phys_nm": "BIZ_TERM_CD",
  "word_lgcl_nm": "예시 비즈용어",
  "word_eng_nm_cntt": "example business term",
  "word_hngl_cntt": "예시 설명",
  "data_type": "VARCHAR",
  "data_type_size": 30,
  "document_type": "비즈용어",
  "search_text": "예시 비즈용어 BIZ_TERM_CD example business term 예시 설명 관련어 비즈",
  "content": "용어구분: 비즈 / 용어명: 예시 비즈용어 / 물리명: BIZ_TERM_CD / 영문명: example business term / 설명: 예시 설명 / 데이터타입: VARCHAR(30) / 연관어: 관련어 / 문서유형: 비즈용어",
  "smn_word_nm": "관련어"
}
```

### case2. schema 미매칭으로 적재 없음

- 분기 조건: `fetch_schema_rows()` 결과가 0건이거나 조회 실패
- 최종 결과: metadata 생성 없이 skip
- skip 사유
  - `word_phys_nm` 자체가 비어 있음
  - `skm_dev.mbm_co_anly_pltf_t2s_schema_m.col_phys_nm` exact match 0건
  - schema 조회 예외 발생
- 운영 의미
  - 이 케이스는 index에 아무 문서도 들어가지 않는다.
  - 적재 누락 분석 시 별도 모니터링 대상이다.

### case3. 표준 용어 직접 적재

- 분기 조건: schema lookup 성공 후 `cd_type_nm`이 공란
- 생성 함수: `build_standard_metadata()`
- 최종 metadata key
  - 공통 10개 key
  - optional `tbl_lgcl_nm`
  - optional `table_id`
- `search_text` 구성 요소
  - `word_lgcl_nm`
  - `word_phys_nm`
  - `word_eng_nm_cntt`
  - `word_hngl_cntt`
  - `tbl_lgcl_nm`
  - `table_id`
  - `sjct_are_cls_nm`
- `content` 구성 라벨
  - `용어구분: 표준`
  - `용어명: ...`
  - `물리명: ...`
  - `영문명: ...`
  - `설명: ...`
  - `데이터타입: ...`
  - `테이블논리명: ...`
  - `테이블ID: ...`
  - `주제영역분류: ...`
  - `문서유형: 용어`
- 특징
  - schema row가 여러 건이면 source row 1건이 여러 문서로 확장된다.
  - 코드 관련 동적 key는 없다.

예시

```json
{
  "sjct_are_cls_nm": "고객",
  "word_phys_nm": "CUST_ID",
  "word_lgcl_nm": "고객ID",
  "word_eng_nm_cntt": "customer id",
  "word_hngl_cntt": "고객 식별자",
  "data_type": "VARCHAR",
  "data_type_size": 20,
  "document_type": "용어",
  "search_text": "고객ID CUST_ID customer id 고객 식별자 고객기본정보 DW.CUSTOMER 고객",
  "content": "용어구분: 표준 / 용어명: 고객ID / 물리명: CUST_ID / 영문명: customer id / 설명: 고객 식별자 / 데이터타입: VARCHAR(20) / 테이블논리명: 고객기본정보 / 테이블ID: DW.CUSTOMER / 주제영역분류: 고객 / 문서유형: 용어",
  "tbl_lgcl_nm": "고객기본정보",
  "table_id": "DW.CUSTOMER"
}
```

### case4. `cd_grp_id` 누락으로 표준 용어 적재

- 분기 조건: `cd_type_nm`은 있지만 `cd_grp_id`가 공란
- 최종 metadata 생성 함수: `build_standard_metadata()`
- metadata shape: case3과 동일
- 특징
  - 코드 후보처럼 보이지만 그룹 기준이 없어 lookup을 하지 못한다.
  - 통계상 `standard_no_group_count`가 증가한다.

### case5. lookup spec 검증 실패로 표준 용어 fallback

- 분기 조건: `build_lookup_spec()`가 `None` 반환
- 최종 metadata 생성 함수: `build_standard_metadata()`
- metadata shape: case3과 동일
- fallback 사유
  - `word_phys_nm`, `cd_sch_nm`, `cd_tbl_phys_nm`, `cd_col_phys_nm`, `cd_nm_col_phys_nm` 중 하나라도 비어 있거나 식별자 형식이 아님
  - `cd_grp_id`는 있는데 `use_sys_nm`이 비어 있음
- 운영 의미
  - 코드 적재로 가려던 row가 안전성 검증에서 차단된 케이스다.

### case6. lookup 결과 0건 또는 lookup 조회 실패로 표준 용어 fallback

- 분기 조건: `fetch_lookup_rows()` 결과가 0건
- 최종 metadata 생성 함수: `build_standard_metadata()`
- metadata shape: case3과 동일
- fallback 사유
  - lookup SQL 실행 예외 발생
  - lookup 결과는 왔지만 `lookup_code_value`가 모두 `None`이라 실질 결과가 0건
  - 실제 코드 마스터 결과 자체가 0건
- 운영 의미
  - lookup 대상 테이블까지는 계산됐지만 코드값 확장을 못 한 케이스다.

### case7. 코드 문서 조건 미충족으로 표준 용어 fallback

- 분기 조건: schema row별 `resolve_code_name_metadata_key()`가 `use_code_value_metadata=False`와 함께 `code_name_key=None` 반환
- 최종 metadata 생성 함수: `build_standard_metadata()`
- metadata shape: case3과 동일
- fallback 사유
  - schema row의 `sch_nm`가 식별자 형식이 아님
  - schema row의 `tbl_phys_nm`가 식별자 형식이 아님
  - 대상 테이블 컬럼 조회 실패
  - 대상 테이블에 `word_phys_nm` 코드 칼럼 자체가 없음
- 운영 의미
  - 명칭 칼럼 부재만으로는 더 이상 fallback되지 않는다.
  - 이제 fallback은 “코드 문서 자체를 신뢰할 수 없는 경우”에 한정된다.

### case8. `metadata.code_value` 기반 표준 코드 적재

- 분기 조건
  - schema lookup 성공
  - `cd_type_nm` 존재
  - `cd_grp_id` 존재
  - `build_lookup_spec()` 성공
  - `fetch_lookup_rows()` 1건 이상
  - schema row별 `resolve_code_name_metadata_key()` 결과가 `code_name_key=None`, `use_code_value_metadata=True`
- 생성 함수: `build_standard_code_metadata()`
- 최종 metadata key
  - 공통 10개 key
  - optional `tbl_lgcl_nm`
  - optional `table_id`
  - 동적 필수 `<word_phys_nm>` = 코드값
  - optional `code_value` = 코드명
- `search_text` 구성 요소
  - 표준 용어형 구성 요소 전체
  - `lookup_code_value`
  - `lookup_code_name`
- `content` 구성 라벨
  - `용어구분: 표준코드`
  - `용어명: ...`
  - `물리명: ...`
  - `영문명: ...`
  - `설명: ...`
  - `데이터타입: ...`
  - `테이블논리명: ...`
  - `테이블ID: ...`
  - `주제영역분류: ...`
  - `코드값: ...`
  - `코드명: ...`
  - `문서유형: 코드`
- 특징
  - 대상 테이블에 코드 칼럼은 존재하지만, 추론된 명칭 칼럼 후보는 찾지 못한 경우다.
  - 이 경우 코드명 저장 key를 동적 컬럼명 대신 고정 `code_value`로 사용한다.
  - `lookup_code_name`이 `None`이면 `code_value` key도 생략된다.
  - 통계상 `standard_code_count`와 `code_value_metadata_count`가 함께 증가한다.

예시

```json
{
  "sjct_are_cls_nm": "계약",
  "word_phys_nm": "STTS_CD",
  "word_lgcl_nm": "상태코드",
  "word_eng_nm_cntt": "status code",
  "word_hngl_cntt": "상태 구분 코드",
  "data_type": "VARCHAR",
  "data_type_size": 10,
  "document_type": "코드",
  "search_text": "상태코드 STTS_CD status code 상태 구분 코드 계약기본정보 DW.CONTRACT 계약 A01 정상",
  "content": "용어구분: 표준코드 / 용어명: 상태코드 / 물리명: STTS_CD / 영문명: status code / 설명: 상태 구분 코드 / 데이터타입: VARCHAR(10) / 테이블논리명: 계약기본정보 / 테이블ID: DW.CONTRACT / 주제영역분류: 계약 / 코드값: A01 / 코드명: 정상 / 문서유형: 코드",
  "tbl_lgcl_nm": "계약기본정보",
  "table_id": "DW.CONTRACT",
  "STTS_CD": "A01",
  "code_value": "정상"
}
```

### case9. 동적 명칭 컬럼 기반 표준 코드 적재

- 분기 조건
  - schema lookup 성공
  - `cd_type_nm` 존재
  - `cd_grp_id` 존재
  - `build_lookup_spec()` 성공
  - `fetch_lookup_rows()` 1건 이상
  - schema row별 `resolve_code_name_metadata_key()`가 실제 명칭 컬럼명 반환
- 생성 함수: `build_standard_code_metadata()`
- 최종 metadata key
  - 공통 10개 key
  - optional `tbl_lgcl_nm`
  - optional `table_id`
  - 동적 필수 `<word_phys_nm>` = 코드값
  - 동적 optional `<resolved_name_column>` = 코드명
- 동적 key 규칙
  - `metadata[row["word_phys_nm"]] = lookup_code_value`는 항상 추가된다.
  - 코드명 key는 실제 업무 테이블에 존재하는 컬럼명으로 저장된다.
  - 명칭 컬럼 후보 규칙은 아래 순서다.
    - `word_phys_nm`이 `*_CD`면 1순위 후보는 `*_NM`
    - 그 외 fallback 후보는 `<WORD_PHYS_NM>_NM`
  - `lookup_code_name`이 `None`이면 명칭 컬럼 key는 생략된다.
- 문서 수 규칙
  - 성공한 schema row마다 `lookup_rows` 전체를 펼쳐 적재한다.
  - 따라서 생성량은 `성공 schema row 수 x lookup code row 수`다.

예시

```json
{
  "sjct_are_cls_nm": "계약",
  "word_phys_nm": "STTS_CD",
  "word_lgcl_nm": "상태코드",
  "word_eng_nm_cntt": "status code",
  "word_hngl_cntt": "상태 구분 코드",
  "data_type": "VARCHAR",
  "data_type_size": 10,
  "document_type": "코드",
  "search_text": "상태코드 STTS_CD status code 상태 구분 코드 계약기본정보 DW.CONTRACT 계약 A01 정상",
  "content": "용어구분: 표준코드 / 용어명: 상태코드 / 물리명: STTS_CD / 영문명: status code / 설명: 상태 구분 코드 / 데이터타입: VARCHAR(10) / 테이블논리명: 계약기본정보 / 테이블ID: DW.CONTRACT / 주제영역분류: 계약 / 코드값: A01 / 코드명: 정상 / 문서유형: 코드",
  "tbl_lgcl_nm": "계약기본정보",
  "table_id": "DW.CONTRACT",
  "STTS_CD": "A01",
  "STTS_NM": "정상"
}
```

## phase6. 운영 관점 요약

- 최종 metadata shape 기준으로는 4종이지만, 실제 처리 결과 기준으로는 9종이다.
- 표준 용어형 metadata로 보이는 문서도 내부적으로는 아래처럼 다른 원인에서 왔을 수 있다.
  - 일반 표준 용어
  - `cd_grp_id` 누락
  - lookup spec 검증 실패
  - lookup 0건
  - 코드 칼럼 부재 또는 probe 실패
- 코드형 metadata의 핵심 차이는 아래 2개다.
  - `<word_phys_nm>`에 코드값 저장
  - 코드명은 `code_value` 또는 `<resolved_name_column>` 중 하나에 저장
- 같은 source row라도 schema row별로 성공/실패가 섞일 수 있으므로, 문서 수는 row 단위가 아니라 `schema_rows`, `lookup_rows`, `column probe 결과`의 곱과 합으로 결정된다.
- 현재 로직에서 `명칭 칼럼 미탐색`은 더 이상 즉시 fallback 사유가 아니다. 이 케이스는 code metadata를 유지하면서 `metadata.code_value`로 흡수된다.
