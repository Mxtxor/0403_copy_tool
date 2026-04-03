# Glossary 코드 메타데이터 설계 메모

## 배경

이 문서는 glossary 코드 메타데이터의 적재와 조회가 어떤 의도로 설계되었고, 현재 구현이 그 의도와 어떻게 맞물리는지를 엔지니어 공유용으로 정리한 설계 메모다.

검토 기준 파일은 아래 두 개다.

- `query/glue_query/glue_query_0403.py`
- `tool/0403_retriever_tool/t2sql_raw/t2s/retriever_tool.py`

핵심 관심사는 다음과 같다.

- `topic_nm`가 현재도 핵심 분기 키인지 여부
- 코드 문서의 metadata가 어떤 기준으로 적재되는지
- `word_phys_nm -> *_NM` 규칙이 어디에 반영되어 있는지
- `metadata.code_value`의 실제 의미가 무엇인지
- legacy metadata와 현행 metadata를 어떻게 구분해야 하는지

## 데이터 흐름 요약

현재 코드 문서 적재는 크게 세 단계로 나뉜다.

1. `word` 테이블 row를 source row로 읽는다.
2. source row에 들어 있는 코드 lookup 메타정보를 이용해 실제 코드 테이블에서 코드값/코드명을 조회한다.
3. schema 테이블을 통해 실제 업무 테이블 정보를 확인한 뒤 OpenSearch metadata를 구성한다.

여기서 row의 역할은 아래처럼 구분해서 이해해야 한다.

- source row
  - `co_anly_pltf_t2s_word_m`에서 읽는 1행
  - `cd_sch_nm`, `cd_tbl_phys_nm`, `cd_col_phys_nm`, `cd_nm_col_phys_nm`, `cd_grp_id`, `use_sys_nm` 같은 lookup 메타정보를 가진다
- lookup row
  - `{cd_sch_nm}.{cd_tbl_phys_nm}`에서 조회한 실제 코드값/코드명 데이터
  - `lookup_code_value`, `lookup_code_name` 형태로 정규화된다
- schema row
  - `co_anly_pltf_t2s_schema_m`에서 `word_phys_nm` 기준으로 찾은 실제 업무 테이블 관련 정보
  - `sch_nm`, `tbl_phys_nm`, `table_id`, `sjct_are_cls_nm`, `samp_data_cntt` 등이 포함된다

## 핵심 논점

### 1. `topic_nm`의 현재 역할

현행 raw glossary tool에서 핵심 필터는 `document_type + sjct_are_cls_nm` 조합이다.

- `topic_nm`는 현행 검색 분기 기준이 아니다.
- `sjct_are_cls_nm`가 없을 때 fallback subject로만 읽힌다.
- code name 후보 탐색 시 잘못 잡히지 않도록 예약 키로 제외된다.

즉 `topic_nm`는 현행 주력 메타데이터라기보다 legacy 호환용 키로 보는 것이 맞다.

### 2. 코드 문서 분기 조건

코드 문서 후보는 `word` 테이블 row에서 아래 조건을 만족할 때 형성된다.

- `cd_type_nm` 존재
- `cd_grp_id` 존재

실제 운영 전제상 이 조건을 만족하는 row는 `cd_nm_col_phys_nm`도 함께 가지고 있다고 본다. 따라서 운영 관점의 핵심 이슈는 `cd_nm_col_phys_nm` 존재 여부가 아니라, 실제 업무 테이블에 대응 `*_NM` 칼럼이 있느냐 없느냐이다.

### 3. `word_phys_nm -> *_NM` 규칙

현행 테이블에서는 코드명 컬럼 현행화 기준을 `word_phys_nm`로 보는 것이 맞다.

즉 코드 칼럼이 예를 들어 `SELL_DEPT_CD`라면, 실제 업무 테이블에서 코드명 후보는 아래 순서로 찾는다.

- `SELL_DEPT_NM`
- `SELL_DEPT_CD_NM`

이 규칙은 코드 적재 시 실제 업무 테이블에 존재하는 현행 컬럼명을 탐색하기 위한 기준이다. `cd_nm_col_phys_nm` 내부 value를 metadata key로 그대로 쓰는 설계가 아니라는 점이 중요하다.

## 설계 의도 대 현행 구현

### 설계 의도

사용자 의도는 아래와 같이 정리된다.

- 코드 테이블에서는 `cd_col_phys_nm`, `cd_nm_col_phys_nm`를 이용해 실제 코드값/코드명을 조회한다.
- 이후 schema 기준 실제 업무 테이블에서는 `word_phys_nm`에 해당하는 코드 칼럼은 존재하더라도, 대응 `*_NM` 칼럼이 없을 수 있다.
- 이 경우에도 lookup으로 읽은 코드명을 버리면 안 된다.
- 따라서 fallback metadata key인 `code_value`를 두고, 여기에 코드명을 저장한다.

즉 raw metadata의 `code_value`는 코드값 슬롯이 아니라 fallback 코드명 보존 슬롯이라는 것이 설계 의도다.

### 현행 구현 해석

현행 구현은 위 설계 의도와 대체로 부합한다.

- 실제 코드값은 `metadata[word_phys_nm] = lookup_code_value` 형태로 저장된다.
- 실제 업무 테이블에서 대응 `*_NM` 칼럼을 찾으면 그 동적 컬럼명 key에 `lookup_code_name`을 저장한다.
- 대응 `*_NM` 칼럼을 찾지 못하면 `metadata["code_value"] = lookup_code_name`으로 fallback 저장한다.

따라서 아래처럼 이해해야 한다.

- raw metadata의 `code_value`
  - 의미: fallback 코드명
- retrieval 출력의 `code_value`
  - 의미: 실제 코드값

이 두 개는 이름은 같지만 의미가 다르다.

## legacy metadata와의 관계

현행 적재 스크립트는 `prdt_grp_cd_nm`를 생성하지 않는다.

따라서 `prdt_grp_cd_nm`는 현행 적재 산출물이 아니라 legacy metadata 흔적이다. 다만 조회 로직에서는 mixed index나 과거 적재 데이터 호환을 위해 fallback으로 계속 읽고 있다.

정리하면 다음과 같다.

- `prdt_grp_cd_nm`
  - 현행 적재 산출물 아님
  - legacy 호환용 fallback
- `topic_nm`
  - 현행 분기 키 아님
  - legacy 호환용 fallback
- `metadata.code_value`
  - 현행 적재에서는 fallback 코드명 슬롯

## 운영 시 주의사항

### 1. `metadata.code_value` 해석 주의

장애 대응이나 데이터 검증 시 raw metadata의 `code_value`를 실제 코드값으로 보면 안 된다. 현행 shape에서는 fallback 코드명일 가능성이 높다.

### 2. retrieval 출력 해석 주의

retrieval에서 보여주는 `코드값(code_value)`는 `metadata[word_phys_nm]`에서 다시 읽어 구성한 값이다. raw metadata key 이름과 화면 출력 라벨이 의미상 동일하지 않다.

### 3. `word_phys_nm -> *_NM` 규칙 의존성

현재 구조는 이 naming 규칙이 유지된다는 전제에서 안전하다. 향후 테이블 naming 규칙이 깨지면 동적 코드명 컬럼 적재보다 `code_value` fallback 비율이 높아질 수 있다.

### 4. mixed index 가능성

`metadata.code_value`와 `prdt_grp_cd_nm`가 동시에 관찰되면, 현행 적재만으로 설명하기보다 mixed index 또는 legacy 데이터 혼재 가능성을 먼저 검토하는 것이 합리적이다.

## 최종 결론

- `topic_nm`는 현행 glossary tool의 핵심 필터 키가 아니다.
- 코드 문서 metadata는 `source row -> lookup row -> schema row` 흐름으로 구성된다.
- `word_phys_nm -> *_NM` 규칙은 현행화된 코드명 컬럼 탐색 기준으로 유효하다.
- 실제 업무 테이블에 대응 `*_NM` 칼럼이 없을 때 `metadata.code_value`에 코드명을 저장하는 fallback 설계는 현재 구현에 살아 있다.
- `prdt_grp_cd_nm`는 현행 적재 결과가 아니라 legacy metadata 흔적이다.
- 전체적으로 현재 로직은 사용자 설계 의도와 대체로 부합한다고 판단한다.
