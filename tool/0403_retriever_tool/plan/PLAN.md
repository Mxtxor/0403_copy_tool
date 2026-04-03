# `retriever.py` glossary 메타데이터 리팩토링 계획

## Summary
- 현재 [retriever.py](/c:/Users/USER/Downloads/SK인텔릭스/0401/t2sql_tool/t2s/retriever.py)는 glossary 검색/포맷팅이 구 메타데이터 키인 `topic_nm`, `value`, `source_table`, `prdt_grp_cd`, `prdt_grp_cd_nm`에 직접 묶여 있다.
- 새 인덱스 기준 메타데이터는 [query3.py_인덱스_메타데이터_경우의수_보고서.md](/c:/Users/USER/Downloads/SK인텔릭스/0401/0326_DDL_query/MD/query3.py_%EC%9D%B8%EB%8D%B1%EC%8A%A4_%EB%A9%94%ED%83%80%EB%8D%B0%EC%9D%B4%ED%84%B0_%EA%B2%BD%EC%9A%B0%EC%9D%98%EC%88%98_%EB%B3%B4%EA%B3%A0%EC%84%9C.md) 기준으로 `sjct_are_cls_nm`, `tbl_lgcl_nm`, `table_id`, `smn_word_nm`, 동적 코드키, `code_value`, `content/search_text` 중심이다.
- 실제 [agent.py](/c:/Users/USER/Downloads/SK인텔릭스/0401/t2sql_raw/agent.py) 호환성의 핵심은 `@tool` 함수만이 아니라 `SchemaIngester.relevant_glossary()`가 내려주는 문자열 포맷이다. 따라서 이번 리팩토링은 tool 경로와 `relevant_glossary()` 경로를 같은 정규화 계층으로 묶어야 한다.

## Phase1. 메타데이터 정규화 계층 도입
- `normalize_doc()`를 확장해 nested `metadata`와 flat metadata를 모두 1단계로 맞추고, `document_type`를 공통 표준 필드로 포함해 glossary 전용 helper에서만 raw key를 읽게 만든다.
- glossary 전용 정규화 helper를 추가해 아래 의미 필드를 계산한다.
- `subject_area`: `topic_nm` 대신 `sjct_are_cls_nm`를 표준 topic 축으로 사용한다.
- `document_type`: canonical 값은 `{'비즈용어','용어','코드'}`로 고정한다.
- `document_type` fallback 규칙을 명시한다: 1순위는 `metadata.document_type`, 값이 없을 때만 2순위로 `content`의 `문서유형:` marker를 파싱한다.
- 영문 enum 매핑(`biz_term`, `standard_term`, `standard_code`)은 본 구현의 분기 기준에서 제거하고, 필요 시 하위호환 참고 규칙으로만 별도 관리한다.
- `code_value`: `metadata[word_phys_nm]`에 저장된 실제 코드값을 읽는다.
- `code_name`: `code_value` 키가 있으면 우선 사용하고, 없으면 `word_phys_nm`를 제외한 동적 코드명 컬럼을 탐지해 사용한다.
- `table_info`: `tbl_lgcl_nm`, `table_id`를 공통 접근자로 묶는다.
- `biz_related_term`: `smn_word_nm`를 비즈 문서 전용 부가 정보로 노출한다.
- 구 shape와 혼재되어도 깨지지 않도록 `topic_nm/value/prdt_grp_cd/prdt_grp_cd_nm`는 fallback read만 유지하고, 새 구현의 분기 기준으로는 사용하지 않는다.

## Phase2. 검색/필터 계층 교체
- `_glossary_topic_filter()`는 `topic_nm` 대신 `sjct_are_cls_nm` 기반 필터로 교체한다.
- `_glossary_value_exists_filter()`는 제거하고, 대체 로직도 `document_type` 기반으로 명시한다.
- 비즈/표준용어/표준코드 분기는 canonical `document_type` 값으로만 1차 분기한다.
- 비즈 그룹: `document_type='비즈용어'`
- 표준용어 그룹: `document_type='용어'`
- 표준코드 그룹: `document_type='코드'`
- `sjct_are_cls_nm`는 주제영역 세부 필터(2차 조건)로만 사용하고, 그룹 1차 분기 조건으로는 사용하지 않는다.
- `content`의 `문서유형:` 텍스트는 fallback 또는 디버깅/하위호환 용도로만 사용한다.
- 현재 `glossary_new_account_*` 계열은 이름은 유지하되 내부 필터의 `topic_nm='신규계정'`를 `sjct_are_cls_nm='신규계정'`로 치환한다.
- BM25는 glossary에 한해 `text`만 보지 말고 `metadata.search_text`, `search_text`, `metadata.content`, `content`를 함께 검색하도록 필드 리스트를 중앙화한다.
- `_filtered_glossary_bm25_search()`와 `CustomOpenSearchBM25Retriever`가 같은 glossary BM25 필드 설정을 재사용하도록 묶어 중복 구현을 없앤다.

## Phase3. 출력 포맷과 agent 호환성 통일
- `SchemaIngester.relevant_glossary()`의 구 포맷(`cmn_cd/cmn_nm`, `prdt_grp_cd/prdt_grp_cd_nm`)은 제거하고, 새 메타데이터 기반 공통 formatter를 사용하게 바꾼다.
- `_format_glossary_group()`는 아래 출력 원칙으로 교체한다.
- 공통 출력: 설명, `sjct_are_cls_nm`, `word_lgcl_nm`, `word_phys_nm`, `word_hngl_cntt`, `word_eng_nm_cntt`, 점수.
- 비즈 문서: `smn_word_nm`가 있으면 연관어로 노출.
- 표준 문서: `tbl_lgcl_nm`, `table_id`가 있으면 함께 노출.
- 코드 문서: `code_value`와 `code_name`을 명시적으로 분리해 출력하고, `value`/`cmn_cd`/`cmn_nm` 같은 구 라벨은 더 이상 쓰지 않는다.
- `glossary_retriever_tool()`과 개별 `@tool` 함수들은 모두 같은 수집기/정규화기/formatter를 호출하게 해서 tool 경로와 agent 경로가 절대 다시 분기되지 않게 한다.
- 공개 계약은 유지한다.
- 유지 대상: `SchemaIngester.relevant_glossary(query, top_k=50, weight_vector=0.7) -> str`
- 유지 대상: 기존 `@tool` 함수명, 인자, 반환형 `str`
- 변경 대상: 내부 의미 해석과 출력 라벨만 새 metadata에 맞게 조정

## Phase4. 검증 및 완료 기준
- 단위 테스트를 추가한다. 파일은 `t2sql_tool/tests` 하위 신규 모듈로 잡고, OpenSearch 없이 helper 단위 검증이 가능하게 한다.
- 테스트 케이스는 최소 5개로 고정한다.
- 비즈 문서: `sjct_are_cls_nm=None`, `smn_word_nm` 포함, `문서유형: 비즈용어`
- 표준용어 문서: `sjct_are_cls_nm` 존재, `tbl_lgcl_nm/table_id` 존재, `문서유형: 용어`
- 표준코드 A: `code_value` 키 사용 케이스, 기대 `document_type='코드'`
- 표준코드 B: 동적 명칭 컬럼 키 사용 케이스, 기대 `document_type='코드'`
- 구 shape fallback: `topic_nm/value/prdt_grp_cd/prdt_grp_cd_nm`만 있는 문서
- fallback 기대값 명시: `metadata.document_type`가 없으면 `content`의 `문서유형:` 파싱으로 `document_type` 3종 원문(`비즈용어`,`용어`,`코드`) 중 하나가 결정되어야 함
- 스모크 검증은 2단계로 한다.
- helper 입력 fixture 기준으로 formatter 결과에 `None`, 빈 `cmn_cd/cmn_nm`, 잘못된 `value` 의존이 남지 않는지 확인
- 가능하면 실제 OpenSearch에 각 tool 1회씩 질의해 비즈/표준용어/표준코드가 의도한 그룹으로 분리되는지 확인
- 구현 완료 기준은 아래로 고정한다.
- `relevant_glossary()`와 `@tool` 함수들이 모두 새 metadata에서 의미 있는 필드를 출력할 것
- `topic_nm`/`value`/`prdt_grp_cd` 전제 없이도 비즈/표준용어/표준코드가 분리될 것
- `agent.py`가 기대하는 평문 glossary context 계약은 유지될 것
- glossary BM25가 `search_text`까지 활용해 기존보다 recall이 떨어지지 않을 것

## Assumptions
- 이번 계획의 실제 수정 대상은 [retriever.py](/c:/Users/USER/Downloads/SK인텔릭스/0401/t2sql_tool/t2s/retriever.py) 하나로 한정하고, `t2sql_raw` 경로 포팅은 이후 사용자가 직접 진행한다.
- `topic_nm`에 해당하는 축은 새 메타데이터의 `sjct_are_cls_nm`로 본다.
- 비즈 문서는 예외적으로 `sjct_are_cls_nm`가 비어 있을 수 있으므로 `문서유형: 비즈용어` marker를 함께 사용한다.
- 새 glossary 적재는 `text` 본문을 유지하되, 실제 검색 확장에는 `search_text`가 핵심이므로 BM25 필드에 포함하는 것을 기본값으로 잡는다.
- 실제 구현 시 [retriever.py](/c:/Users/USER/Downloads/SK인텔릭스/0401/t2sql_tool/t2s/retriever.py)의 현재 인코딩/개행(`UTF-8`, `CRLF`)을 유지하고, CRUD가 발생하면 `edit_log.md` 기록까지 포함한다.
