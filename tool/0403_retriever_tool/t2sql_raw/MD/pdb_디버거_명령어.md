tool call 요청 횟수
```python
p sum(len(getattr(m, "tool_calls", []) or []) for m in response["messages"])
```

어떤 툴을 몇 번 불렀는지
```python
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
```

실제 실행 결과 메시지까지
```python
p [(type(m).__name__, getattr(m, "name", None), getattr(m, "tool_call_id", None)) for m in response["messages"]]
```

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size": 3, "query": {"bool": {"should": [{"term": {"metadata.document_type.keyword": "비즈용어"}}, {"term": {"document_type.keyword": "비즈용어"}}, {"term": {"metadata.document_type.keyword": "biz_term"}}, {"term": {"document_type.keyword": "biz_term"}}], "minimum_should_match": 1}}})
```

---
이 결과에서:

biz_term만 뜨면 필터 값 불일치가 원인입니다
둘 다 안 뜨면 document_type 필드 자체가 다르게 적재됐을 가능성`이 큽니다
---


(1)

```python
p client.opensearch_client.count(
    index=client.config.glossary_collection_name,
    body={"query": filter_query},
)
```

(2)

```python
pp client.opensearch_client.search(
    index=client.config.glossary_collection_name,
    body={"size": 1, "query": filter_query},
)
```

(3) 그리고 마지막으로 legacy 값 확인:

```python
pp client.opensearch_client.search(
    index=client.config.glossary_collection_name,
    body={
        "size": 3,
        "query": {
            "bool": {
                "should": [
                    {"term": {"metadata.document_type.keyword": "비즈용어"}},
                    {"term": {"document_type.keyword": "비즈용어"}},
                    {"term": {"metadata.document_type.keyword": "biz_term"}},
                    {"term": {"document_type.keyword": "biz_term"}},
                ],
                "minimum_should_match": 1,
            }
        },
    },
)
```
문서 자체가 있는지 확인
```python
p client.opensearch_client.count(index=client.config.glossary_collection_name, body={"query":{"match_all": {}}})
```

문서 1개를 그냥 꺼내서 _source 구조를 보기
```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size": 1, "query": {"match_all": {}}})["hits"]["hits"][0]["_source"]
```

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"doc_type":{"terms":{"field":"metadata.document_type.keyword","size":20}}}})
```

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"doc_type":{"terms":{"field":"document_type.keyword","size":20}}}})
```

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"subject":{"terms":{"field":"metadata.sjct_are_cls_nm.keyword","size":20}}}})
```

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"subject":{"terms":{"field":"sjct_are_cls_nm.keyword","size":20}}}})
```

```python
pp client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":3,"_source":["document_type","sjct_are_cls_nm","metadata","text","content"],"query":{"match_all":{}}})
```

