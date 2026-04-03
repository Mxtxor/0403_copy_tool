# Glossary Tool PDB 복붙 쿼리 모음

작성 일시: 2026-04-02 14:32

## 목적

이 문서는 `pdb` 디버깅 중 여러 줄 쿼리를 직접 타이핑하지 않고, 한 줄씩 그대로 복붙해서 확인할 수 있도록 정리한 쿼리 모음이다.

## 사용 원칙

- 아래 쿼리는 모두 `pdb` 프롬프트에서 한 줄로 입력한다.
- 현재 프레임에 해당 변수가 살아 있어야 한다.
- `response`는 `topic_decision_graph.py`의 `glossary()` 두 번째 `breakpoint()` 이후에 확인한다.
- `client`, `query`, `document_type`, `subject_area`, `filter_query`, `vector_docs_scores`, `bm25_docs`는 `retriever_tool.py` 내부 breakpoint에서 확인한다.

## Phase 1. agent가 tool을 실제 호출했는지 확인

### tool 호출 이름만 보기

```python
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
```

### tool call 총 횟수 보기

```python
p sum(len(getattr(m, "tool_calls", []) or []) for m in response["messages"])
```

### message 타입 / tool_calls / content 함께 보기

```python
for m in response["messages"]: print(type(m), getattr(m, "tool_calls", None), getattr(m, "content", None))
```

## Phase 2. `_run_glossary_group_tool()` 진입 시 입력값 확인

### 현재 호출 파라미터 확인

```python
p (query, title, document_type, subject_area)
```

### 현재 glossary index 확인

```python
p client.config.glossary_collection_name
```

### 현재 프레임 지역변수 확인

```python
p locals()
```

### 현재 호출 스택 확인

```python
w
```

## Phase 3. `_collect_glossary_group_docs()`에서 검색 전후 상태 확인

### 현재 입력값 확인

```python
p (query, document_type, subject_area)
```

### 현재 filter 확인

```python
p filter_query
```

### vector 검색 결과 개수 확인

```python
p len(vector_docs_scores)
```

### BM25 검색 결과 개수 확인

```python
p len(bm25_docs)
```

### vector 검색 샘플 1건 확인

```python
p vector_docs_scores[:1]
```

### BM25 검색 샘플 1건 확인

```python
p bm25_docs[:1]
```

## Phase 4. OpenSearch 직접 확인 쿼리

### 현재 glossary index 전체 문서 수 확인

```python
p client.opensearch_client.count(index=client.config.glossary_collection_name, body={"query": {"match_all": {}}})["count"]
```

### 문서 1건 샘플 확인

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size": 1, "query": {"match_all": {}}})["hits"]["hits"][0]["_source"]
```

### 핵심 필드만 골라 3건 확인

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":3,"_source":["document_type","sjct_are_cls_nm","metadata","text","content"],"query":{"match_all":{}}})
```

### 현재 filter로 몇 건 맞는지 확인

```python
p client.opensearch_client.count(index=client.config.glossary_collection_name, body={"query": filter_query})["count"]
```

### 현재 filter 그대로 검색 결과 1건 보기

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size": 1, "query": filter_query})
```

## Phase 5. document_type 값 분포 확인

### metadata.document_type 값 목록

```python
p [b["key"] for b in client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"doc_type":{"terms":{"field":"metadata.document_type.keyword","size":20}}}})["aggregations"]["doc_type"]["buckets"]]
```

### root document_type 값 목록

```python
p [b["key"] for b in client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"doc_type":{"terms":{"field":"document_type.keyword","size":20}}}})["aggregations"]["doc_type"]["buckets"]]
```

### 한글/legacy 값 직접 조회

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size": 3, "query": {"bool": {"should": [{"term": {"metadata.document_type.keyword": "비즈용어"}}, {"term": {"document_type.keyword": "비즈용어"}}, {"term": {"metadata.document_type.keyword": "biz_term"}}, {"term": {"document_type.keyword": "biz_term"}}], "minimum_should_match": 1}}})
```

### 한글/legacy 값 직접 조회 총 건수만 보기

```python
p client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size": 0, "query": {"bool": {"should": [{"term": {"metadata.document_type.keyword": "비즈용어"}}, {"term": {"document_type.keyword": "비즈용어"}}, {"term": {"metadata.document_type.keyword": "biz_term"}}, {"term": {"document_type.keyword": "biz_term"}}], "minimum_should_match": 1}}})["hits"]["total"]
```

## Phase 6. subject_area 값 분포 확인

### metadata subject_area 값 목록 일부

```python
p [b["key"] for b in client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"subject":{"terms":{"field":"metadata.sjct_are_cls_nm.keyword","size":20}}}})["aggregations"]["subject"]["buckets"][:10]]
```

### root subject_area 값 목록 일부

```python
p [b["key"] for b in client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"subject":{"terms":{"field":"sjct_are_cls_nm.keyword","size":20}}}})["aggregations"]["subject"]["buckets"][:10]]
```

## 빠른 판정표

- `tool_calls`가 보이지 않으면: agent가 tool을 안 쓴 것
- `client.config.glossary_collection_name`가 기대값과 다르면: index 설정 문제
- `match_all` 문서 수가 `0`이면: 적재 또는 index 지정 문제
- `match_all` 문서 수는 있는데 `filter_query` count가 `0`이면: 필터 값 또는 필드 경로 문제
- `vector_docs_scores == 0` 이고 `bm25_docs == 0`이면: 현재 검색 조건에서 실제 매칭 문서가 없음
- `document_type` bucket에 기대값이 없으면: 실제 적재값 기준으로 필터를 다시 맞춰야 함
