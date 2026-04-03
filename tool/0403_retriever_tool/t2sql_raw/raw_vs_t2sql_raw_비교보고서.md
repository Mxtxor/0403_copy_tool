# `raw` vs `t2sql/t2sql_raw` 비교 보고서

## 1. 비교 범위와 기준
- 비교 대상: `raw` 폴더 vs `t2sql/t2sql_raw` 폴더
- 비교 단위: 동일 파일명 기준
- 제외 대상: `.git`, `__pycache__`
- 정량 지표 기준
  - `raw 라인 수`: `raw` 파일의 전체 라인 수
  - `t2sql 라인 수`: `t2sql/t2sql_raw` 파일의 전체 라인 수
  - `+추가 / -삭제`: `git diff --no-index --numstat` 기준
  - `순증`: `t2sql 라인 수 - raw 라인 수`
  - `변경률`: `(추가 + 삭제) / (raw 라인 수 + t2sql 라인 수) * 100`

## 2. 한눈에 보는 결론
- 동일 파일명으로 매칭된 파일: `9개`
- 내용이 실제로 바뀐 파일: `7개`
- 완전히 동일한 파일: `2개`
- `raw`에만 있고 `t2sql/t2sql_raw`에는 없는 파일: `2개`
  - `edit_log.md`
  - `MD/요구사항_ver1.md`
- 변경된 7개 파일의 총 소스 변경량: `+297 / -166`, 총 `463라인`

핵심적으로는 폴더 구조 자체는 거의 그대로인데, 내부 실행 구조가 `주제 선택` 중심에서 `주제 선택 + 테이블 선택` 중심으로 바뀌었습니다.  
즉, 겉보기 구조 변화보다 `LangGraph 흐름`, `Retriever 필터링`, `State 모델`, `Prompt 구성`이 더 크게 바뀐 케이스입니다.

## 3. 폴더 구조 변화

### 이전 구조: `raw`
```text
raw/
├─ agent.py
├─ edit_log.md
├─ use_llm.py
├─ utils.py
├─ MD/
│  └─ 요구사항_ver1.md
└─ t2s/
   ├─ prompt.py
   ├─ retriever.py
   ├─ router_graph.py
   ├─ state_types.py
   ├─ text2sql_graph.py
   └─ topic_decision_graph.py
```

### 이후 구조: `t2sql/t2sql_raw`
```text
t2sql/t2sql_raw/
├─ agent.py
├─ use_llm.py
├─ utils.py
└─ t2s/
   ├─ prompt.py
   ├─ retriever.py
   ├─ router_graph.py
   ├─ state_types.py
   ├─ text2sql_graph.py
   └─ topic_decision_graph.py
```

### 구조 변화 요약
- 코드 파일 배치는 거의 동일합니다.
- 문서성 파일 2개가 빠졌습니다.
- 즉, 물리 폴더 구조 변화는 작고, 런타임 구조 변화는 큽니다.

## 4. 파일별 정량 비교표

| 파일 | raw 라인 | t2sql 라인 | +추가 | -삭제 | 순증 | 변경률 | 해석 |
|---|---:|---:|---:|---:|---:|---:|---|
| `t2s/retriever.py` | 473 | 506 | 106 | 73 | +33 | 18.3% | 검색 로직 변화가 가장 큼 |
| `t2s/text2sql_graph.py` | 122 | 94 | 35 | 63 | -28 | 45.4% | SQL 생성/응답 구조가 크게 재편됨 |
| `t2s/prompt.py` | 248 | 318 | 74 | 4 | +70 | 13.8% | 테이블 선택용 프롬프트가 대거 추가됨 |
| `agent.py` | 130 | 151 | 43 | 22 | +21 | 23.1% | 그래프 노드와 라우팅 구조가 확장됨 |
| `t2s/topic_decision_graph.py` | 138 | 168 | 33 | 3 | +30 | 11.8% | 토픽 이후 테이블 선택 단계가 추가됨 |
| `t2s/state_types.py` | 44 | 49 | 5 | 0 | +5 | 5.4% | 새 상태 필드가 추가됨 |
| `t2s/router_graph.py` | 78 | 78 | 1 | 1 | 0 | 1.3% | 실질 로직 변화 없음 |
| `use_llm.py` | 47 | 47 | 0 | 0 | 0 | 0.0% | 완전 동일 |
| `utils.py` | 89 | 89 | 0 | 0 | 0 | 0.0% | 완전 동일 |

### `raw`에만 있는 파일

| 파일 | 삭제 라인 수 | 의미 |
|---|---:|---|
| `edit_log.md` | 18 | 변경 이력 문서 제거 |
| `MD/요구사항_ver1.md` | 14 | 요구사항 문서 제거 |

## 5. 전체 구조는 어떻게 바뀌었나

### 이전 흐름
```text
guardrail
→ analyze_topic_node
→ topic_router
→ glossary
→ prev_router
  → sql_generate
  → prev_clari → clarification → prev_router
```

### 이후 흐름
```text
guardrail
→ guardrail_router
→ analyze_topic_node
→ guardrail_router
→ analyze_table_node
→ table_router
→ glossary
→ prev_router
  → sql_generate
  → prev_clari → clarification → prev_router

+ sql_response 노드 정의 추가
```

### 구조 변화 핵심 해석
- 이전에는 `질문 -> 주제 파악 -> 용어 정리 -> SQL 생성` 흐름이었습니다.
- 이후에는 `질문 -> 주제 파악 -> 테이블 선택 -> 용어 정리 -> SQL 생성` 흐름으로 바뀌었습니다.
- 즉, `t2sql_raw`의 핵심 목표는 `토픽만으로 SQL을 만들지 말고, 선택된 테이블까지 확정한 뒤 SQL을 만들자`입니다.
- 그래서 `retriever.py`, `topic_decision_graph.py`, `state_types.py`, `text2sql_graph.py`가 같이 바뀌었습니다.

## 6. 파일별 차이와 이유

### 6-1. `agent.py`
변경 이유:
- 그래프 오케스트레이션이 `토픽 선택만 있는 구조`에서 `테이블 선택까지 포함하는 구조`로 확장됐기 때문입니다.

정량 요약:
- `130 -> 151라인`
- `+43 / -22`
- 변경률 `23.1%`

무엇이 달라졌나:
- 새 노드가 추가됐습니다.
  - `analyze_table_node`
  - `table_router`
  - `sql_response`
- 라우팅 방식이 바뀌었습니다.
  - 예전: `guardrail -> analyze_topic_node -> topic_router`
  - 지금: `guardrail -> guardrail_router -> analyze_topic_node -> guardrail_router`
- 사용자 입력 반영 방식이 분기됐습니다.
  - `table_router`에서는 `user_table`을 업데이트
  - `clarification`에서는 `user_feedback`을 업데이트

실무 해석:
- 이 파일은 단순 수정이 아니라, 전체 그래프의 허브 역할이 바뀐 파일입니다.
- 주니어 개발자는 이 파일을 보면 "`t2sql_raw`는 테이블 선택 단계가 추가된 버전"이라고 이해하면 됩니다.

주의:
- `sql_response` 노드는 추가됐지만 그래프 edge가 연결되지 않아 실제로는 도달 불가능합니다.
- `guardrail_router`의 반환값과 `add_conditional_edges()` 매핑 키가 서로 맞지 않아 현재 연결 상태는 실행 리스크가 큽니다.

### 6-2. `t2s/prompt.py`
변경 이유:
- 토픽 선택 다음에 `테이블 선택 UI`를 LLM 출력으로 만들기 위해 프롬프트가 추가됐기 때문입니다.

정량 요약:
- `248 -> 318라인`
- `+74 / -4`
- 변경률 `13.8%`

무엇이 달라졌나:
- 새 프롬프트가 추가됐습니다.
  - `PROMPT_TABLE_ENTRY`
  - `PROMPT_TABLE_ROUTER`
- `PROMPT_TOPIC_ROUTER`가 파일 안에서 두 번 선언됩니다.
- `PROMPT_FEEDBACK`의 JSON 예시에서 중괄호 이스케이프가 보강됐습니다.

실무 해석:
- 이 파일의 목적은 "`사용자가 어떤 테이블을 고를지`를 사람이 읽기 쉬운 형식으로 보여주게 만드는 것"입니다.

주의:
- `text2sql_graph.py`는 `PROMPT_SQL_RESPONSE`를 import하는데, 이 파일에는 해당 상수가 정의되어 있지 않습니다.
- 즉, 프롬프트 확장은 있었지만 응답 프롬프트 정의는 빠진 상태입니다.

### 6-3. `t2s/retriever.py`
변경 이유:
- 검색 결과를 `토픽 단위`에서 `토픽 + 테이블 단위`로 더 좁게 가져오도록 바꾸려 했기 때문입니다.

정량 요약:
- `473 -> 506라인`
- `+106 / -73`
- 변경률 `18.3%`

무엇이 달라졌나:
- `OpenSearch` 클라이언트를 인스턴스 변수 `self.opensearch_client`로 통일했습니다.
- `helpers` import가 추가됐습니다.
- 새 메서드가 추가됐습니다.
  - `relevant_table(topic)`
- 기존 시그니처가 바뀌었습니다.
  - 예전: `relevant_schema(query, top_k=99, ...)`
  - 지금: `relevant_schema(query, topic, table, top_k=99, ...)`
- `relevant_schema()`에서 `topic`과 `table` 필터를 걸도록 변경됐습니다.

실무 해석:
- 이 파일의 변화는 "`선택된 테이블에 맞는 스키마만 가져오겠다`"는 방향으로 이해하면 됩니다.
- 정확도 향상 목적의 변경입니다.

주의:
- `_get_relevant_documents()` 내부에서 실제 `docs`를 채우고 반환하는 코드가 주석 처리돼 있습니다.
- 이 상태면 BM25 기반 검색 결과가 `None`이 되거나 후속 로직이 깨질 수 있습니다.
- 즉, 의도는 좋아졌지만 현재 코드는 미완성 또는 회귀(regression) 가능성이 큽니다.

### 6-4. `t2s/topic_decision_graph.py`
변경 이유:
- 토픽 선택 후 바로 glossary로 가지 않고, 중간에 `테이블 선택 단계`를 넣었기 때문입니다.

정량 요약:
- `138 -> 168라인`
- `+33 / -3`
- 변경률 `11.8%`

무엇이 달라졌나:
- 새 async 함수가 추가됐습니다.
  - `analyze_table_node`
  - `guardrail_router`
  - `table_router`
- `topic_router()`의 성공 분기가 바뀌었습니다.
  - 예전: `glossary`
  - 지금: `analyze_table_node`

실무 해석:
- 이 파일은 `토픽 판정 그래프`에서 `토픽 + 테이블 선택 그래프`로 역할이 커졌습니다.

주의:
- `analyze_table_node()` 안에서 `relevant_table` 변수를 사용하지만 실제 정의된 변수명은 `relevant_documents`입니다.
- `analyze_table_node()`는 `response`를 만든 뒤 `return`이 없습니다.
- `glossary()`에 `pdb.set_trace()`가 남아 있어 실행 중 중단될 수 있습니다.
- `table_router()`는 `state['messages']`가 아니라 `state['message']`를 사용하고 있어 KeyError 가능성이 있습니다.

### 6-5. `t2s/state_types.py`
변경 이유:
- 새 그래프 흐름에서 필요한 상태를 담기 위해 State 모델을 늘렸기 때문입니다.

정량 요약:
- `44 -> 49라인`
- `+5 / -0`
- 변경률 `5.4%`

무엇이 달라졌나:
- 추가된 필드
  - `user_table`
  - `select_table`
  - `router_input_text`

실무 해석:
- 이 파일은 새 기능을 위한 데이터 계약(contract)이 늘어난 것입니다.
- 즉, 구조 변화 자체는 작지만 의미는 큽니다.

주의:
- `select_table` 타입은 `str`인데, 실제 사용 코드는 `state['select_table'][0]`처럼 리스트처럼 접근합니다.
- 타입 선언과 실제 사용이 어긋나 있습니다.

### 6-6. `t2s/text2sql_graph.py`
변경 이유:
- SQL 생성 전에 선택된 테이블 기준으로 스키마를 더 좁게 가져오고, 응답 생성을 분리하려 했기 때문입니다.

정량 요약:
- `122 -> 94라인`
- `+35 / -63`
- 변경률 `45.4%`

무엇이 달라졌나:
- 파일 안에 있던 `PROMPT_SQL_RESULT_SUMMARY`가 제거됐습니다.
- 검색 기준이 바뀌었습니다.
  - 예전: `relevant_topic(question)`
  - 지금: `relevant_schema(question, topic, table)`
- 새 함수가 추가됐습니다.
  - `sql_response()`
- 응답 생성이 별도 프롬프트 기반으로 분리됐습니다.

실무 해석:
- 이 파일은 코드량은 줄었지만, 역할은 더 분리됐습니다.
- `SQL 실행`과 `사용자 응답 문장 생성`을 분리하려는 리팩터링으로 볼 수 있습니다.

주의:
- `PROMPT_SQL_RESPONSE`를 import하지만 실제 정의가 없습니다.
- `sql_response()`의 `finally` 블록은 `conn`, `cursor`가 없는 함수인데 닫으려 합니다.
- 그래프상 `sql_response` 노드는 연결되지 않아 현재 구조에서는 실행되지 않습니다.

### 6-7. `t2s/router_graph.py`
변경 이유:
- 실질적으로는 없습니다. 주석/확인 시각 정도만 바뀌었습니다.

정량 요약:
- `78 -> 78라인`
- `+1 / -1`
- 변경률 `1.3%`

실무 해석:
- 라우팅 판단 로직은 그대로라고 봐도 됩니다.

### 6-8. `use_llm.py`, `utils.py`
정량 요약:
- 둘 다 `0라인 변경`

실무 해석:
- LLM 로딩과 유틸성 공통 기능은 그대로 유지됐습니다.
- 즉, 이번 변경의 초점은 인프라가 아니라 `그래프/프롬프트/검색 흐름`입니다.

## 7. 주니어 개발자가 꼭 먼저 봐야 할 포인트

### 1순위: 구조적 변경
- `t2sql_raw`는 `토픽 선택` 다음에 `테이블 선택`이 추가된 버전입니다.
- 이 때문에 `agent.py`, `topic_decision_graph.py`, `state_types.py`, `retriever.py`, `text2sql_graph.py`가 같이 바뀌었습니다.

### 2순위: 가장 많이 바뀐 파일
- `t2s/retriever.py`
- `t2s/text2sql_graph.py`
- `t2s/prompt.py`
- `agent.py`

### 3순위: 지금 바로 실행 이슈가 날 가능성이 높은 차이
- `guardrail_router` 반환값과 그래프 edge 매핑 불일치
- `PROMPT_SQL_RESPONSE` 미정의
- `_get_relevant_documents()` 반환 코드 주석 처리
- `analyze_table_node()`의 undefined 변수와 반환 누락
- `table_router()`의 `state['message']` 오타
- `glossary()`의 `pdb.set_trace()` 잔존
- `select_table` 타입 선언과 실제 사용 불일치

## 8. 최종 결론
- `t2sql/t2sql_raw`는 `raw`의 단순 복사본이 아니라, `테이블 선택 단계를 추가해서 Text-to-SQL 정확도를 높이려는 실험/확장 버전`입니다.
- 물리 파일 구조는 거의 유지됐지만, 실제 핵심 구조는 `그래프 흐름`, `State 모델`, `Retriever 필터링`, `Prompt 체계`까지 함께 바뀌었습니다.
- 다만 현재 diff만 보면 기능 추가가 완료된 안정 버전이라기보다, `의도는 명확하지만 아직 연결이 덜 끝난 작업 중간본`에 더 가깝습니다.
