# agent.py Glossary Index 영향도 보고서

작성 일시: 2026-04-02 11:16

## 결론

- 현재 `agent.py` 실행 경로에서 [`retriever.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py)의 `relevant_glossary()`는 직접 호출되지 않는다.
- 다만 [`retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)가 [`retriever.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py)의 `SchemaIngestConfig`, `SchemaIngester`를 재사용하고 있어, `retriever.py`의 `glossary_collection_name`은 glossary tool 경로에 간접 영향을 준다.
- 따라서 `retriever.py`의 `glossary_collection_name`을 `glossary4_collection`으로 바꾸면 현재 `agent.py`의 glossary tool도 같은 index를 보게 된다.
- 구조적으로는 `retriever_tool.py`에서만 glossary index를 override하는 방식이 더 안전하다.

## 실행 경로 확인 결과

### 1. topic/table 단계

- [`topic_decision_graph.py:101`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L101)에서 `SchemaIngester(config)`를 생성한 뒤 `relevant_topic()`을 호출한다.
- [`topic_decision_graph.py:121`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L121)에서 `SchemaIngester(config)`를 생성한 뒤 `relevant_table()`을 호출한다.
- 이 경로는 `retriever.py`를 사용한다.

### 2. glossary 단계

- [`topic_decision_graph.py:134`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/topic_decision_graph.py#L134)에서 `create_agent(...)` 기반 glossary agent를 생성한다.
- 등록된 tool은 아래 3개뿐이다.
  - `glossary_biz_retriever_tool`
  - `glossary_new_account_term_retriever_tool`
  - `glossary_new_account_code_value_retriever_tool`
- 이 3개는 모두 [`retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)에 정의돼 있다.
- 즉 glossary 단계는 `retriever.py.relevant_glossary()`가 아니라 `retriever_tool.py`의 tool 함수들로 수행된다.

### 3. SQL 생성 단계

- [`text2sql_graph.py:23`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/text2sql_graph.py#L23)에서 `SchemaIngester(config)`를 생성한다.
- [`text2sql_graph.py:27`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/text2sql_graph.py#L27)~[`text2sql_graph.py:28`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/text2sql_graph.py#L28)에서 `relevant_schema()`, `relevant_fewshot()`만 호출한다.
- 이 경로도 `retriever.py`를 사용한다.

## retriever.py의 glossary 관련 요소 직접 사용 여부

`retriever.py`에는 다음 glossary 관련 요소가 존재한다.

- [`retriever.py:108`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py#L108) `glossary_collection_name`
- [`retriever.py:166`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py#L166) `glossary_client`
- [`retriever.py:173`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py#L173) `bm25_glossary_client`
- [`retriever.py:283`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever.py#L283) `relevant_glossary()`

하지만 현재 `agent.py` 실행 경로에서는 `relevant_glossary()` 직접 호출이 없다.

## 왜 retriever.py glossary index 변경이 tool 경로에 영향이 생기는가

현재 [`retriever_tool.py:6`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py#L6)에서 `SchemaIngestConfig`, `SchemaIngester`를 `retriever.py`에서 import한다.

또한 [`retriever_tool.py`](/c:/Users/USER/Downloads/SK인텔릭스/0402/0401_retriever_tool2/0401_retriever_tool/t2sql_raw/t2s/retriever_tool.py)의 `_create_schema_ingester()`는 공유 config를 그대로 사용한다.

그래서 다음이 성립한다.

- `retriever.py`가 `glossary_collection`을 쓰면 tool도 `glossary_collection`
- `retriever.py`가 `glossary4_collection`을 쓰면 tool도 `glossary4_collection`

즉 현재 구조에서는 direct call은 아니지만 shared config를 통해 간접 영향이 있다.

## 선택지 비교

### A. retriever.py의 glossary_collection_name을 glossary4_collection으로 변경

장점:

- 수정이 가장 빠르다.
- 현재 glossary tool 경로도 같이 바뀌므로 증상은 바로 해소될 가능성이 높다.

주의점:

- raw 공통 설정과 tool 전용 설정이 다시 묶인다.
- 향후 `relevant_glossary()`를 raw 경로에서 재사용하면 그쪽도 같은 index를 보게 된다.

### B. retriever_tool.py에서만 glossary4_collection override

예시 방향:

```python
def _create_schema_ingester():
    config = SchemaIngestConfig()
    config.glossary_collection_name = "glossary4_collection"
    return SchemaIngester(config)
```

장점:

- glossary tool 경로만 정확히 수정 가능하다.
- `retriever.py`의 raw 설정을 그대로 유지할 수 있다.
- 이후 raw/tool 경로를 다르게 가져가야 할 때 확장성이 더 좋다.

## 최종 판단

- `agent.py`를 돌릴 때 `retriever.py`의 glossary 메서드는 직접 사용되지 않는다.
- 하지만 현재는 `retriever_tool.py`가 `retriever.py`의 config를 재사용하므로, `retriever.py`의 glossary index 변경은 실제 런타임에 간접 영향을 준다.
- 따라서 "지금 당장 빠르게 맞추기"만 보면 `retriever.py`에서 `glossary4_collection`으로 바꿔도 동작할 가능성이 높다.
- 다만 구조적으로는 `retriever_tool.py`에서만 `glossary4_collection`을 override하는 편이 더 안전하다.

## 한 줄 요약

현재 `agent.py`의 glossary 단계는 raw `relevant_glossary()`를 직접 쓰지 않지만, `retriever_tool.py`가 shared config를 쓰고 있어서 `retriever.py`의 glossary index 변경은 실제 tool 동작에 간접 영향을 준다.
