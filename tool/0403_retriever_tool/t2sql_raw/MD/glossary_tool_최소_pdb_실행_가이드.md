# Glossary Tool 최소 PDB 실행 가이드

작성 일시: 2026-04-02 15:12

## 목적

이 문서는 glossary tool이 실제로 호출되는지, 호출되더라도 왜 결과가 0건이 되는지 가장 적은 단계로 확인하기 위한 단일 가이드다.

이 문서만 따라 하면 된다.

## 사전 정리

먼저 코드에 직접 박아둔 기존 `breakpoint()`는 모두 지운다.

이유:

- 기존 `breakpoint()`가 여러 개 있으면 `pdb`가 엉뚱한 위치에서 계속 멈춘다.
- 이번 가이드는 딱 필요한 위치에만 임시로 `breakpoint()`를 넣는 방식이다.

## Phase 1. agent가 glossary tool을 실제 호출하는지 확인

### 수정 파일

- `c:\Users\USER\Downloads\SK인텔릭스\0402\0401_retriever_tool2\0401_retriever_tool\t2sql_raw\t2s\topic_decision_graph.py`

### 넣을 위치

`glossary()` 함수 안에서 `response = await agent.ainvoke(...)` 바로 아래

### 수정 예시

```python
async def glossary(state:State):
    agent = create_agent(
        model=llm,
        tools=[
            glossary_biz_retriever_tool,
            glossary_new_account_term_retriever_tool,
            glossary_new_account_code_value_retriever_tool,
        ],
        system_prompt=PROMPT_GLOSSARY_REACT,
    )

    response = await agent.ainvoke(
        {"messages": [HumanMessage(content=state["question"])]},
    )
    breakpoint()

    final_text = _get_final_ai_text(response.get("messages", []))
    glossary_json = _extract_glossary_json(final_text)
```

### 실행 후 `pdb`에서 입력할 명령

```python
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
```

### 해석

- `glossary_biz_retriever_tool`
- `glossary_new_account_term_retriever_tool`
- `glossary_new_account_code_value_retriever_tool`

중 하나 이상이 보이면 glossary tool은 실제 호출된 것이다.

아무것도 안 보이면 agent가 tool을 안 쓴 것이다.

### 다음 단계로 넘어가는 명령

```python
c
```

## Phase 2. glossary tool 내부에서 실제 검색 결과가 몇 건 나오는지 확인

### 수정 파일

- `c:\Users\USER\Downloads\SK인텔릭스\0402\0401_retriever_tool2\0401_retriever_tool\t2sql_raw\t2s\retriever_tool.py`

### 넣을 위치

`_collect_glossary_group_docs()` 함수의 첫 줄

### 수정 예시

```python
def _collect_glossary_group_docs(
    client,
    query,
    top_k,
    weight_vector,
    document_type,
    subject_area=None,
):
    breakpoint()
    filter_query = _build_glossary_group_filter(
        document_type=document_type,
        subject_area=subject_area,
    )
    vector_docs_scores = _filtered_glossary_vector_search(
        client,
        query,
        top_k,
        filter_query,
    )
    bm25_docs = _filtered_glossary_bm25_search(
        client,
        query,
        filter_query,
        k=client.bm25_glossary_client.k,
    )
```

### 실행 후 `pdb`에서 입력할 명령

아래 순서대로 한 줄씩 그대로 입력한다.

```python
p (query, document_type, subject_area)
n
p filter_query
n
p len(vector_docs_scores)
n
p len(bm25_docs)
p client.config.glossary_collection_name
p client.opensearch_client.count(index=client.config.glossary_collection_name, body={"query": filter_query})["count"]
```

## Phase 3. 결과 해석

### 1. `len(vector_docs_scores) > 0` 또는 `len(bm25_docs) > 0`

검색 자체는 된다.

이 경우 병목은 아래 둘 중 하나다.

- formatter
- agent가 tool 결과를 최종 답변에 반영하는 단계

### 2. `len(vector_docs_scores) == 0` 이고 `len(bm25_docs) == 0`

검색은 0건이다.

이 경우 아래 숫자를 본다.

```python
p client.opensearch_client.count(index=client.config.glossary_collection_name, body={"query": filter_query})["count"]
```

- `0`이면:
  - 현재 `filter_query`가 실제 인덱스 구조와 안 맞는다.
  - 즉 필드명 또는 값 체계가 다르다.
- `1 이상`이면:
  - 필터는 맞지만 vector/BM25 검색식이 못 찾는 것이다.

## Phase 4. 필드명이 실제로 무엇인지 한 번에 확인

위에서 `count == 0`이면 아래 두 줄만 추가로 본다.

### 문서 1건의 키 목록 확인

```python
p sorted(client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":1,"query":{"match_all":{}}})["hits"]["hits"][0]["_source"].keys())
```

### `document_type` 분포 확인

```python
p [b["key"] for b in client.opensearch_client.search(index=client.config.glossary_collection_name, body={"size":0,"aggs":{"doc_type":{"terms":{"field":"document_type.keyword","size":20}}}})["aggregations"]["doc_type"]["buckets"]]
```

### 해석

- 기대한 `비즈용어`, `용어`, `코드`가 안 보이면 현재 필터값이 틀린 것이다.
- 전혀 다른 값이 보이면 실제 적재값 기준으로 필터를 바꿔야 한다.

## 가장 최소한의 결론만 빨리 보고 싶을 때

아래 두 군데만 넣으면 된다.

### 1. `topic_decision_graph.py`

```python
breakpoint()
```

위치:

- `response = await agent.ainvoke(...)` 바로 아래

입력:

```python
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
```

### 2. `retriever_tool.py`

```python
breakpoint()
```

위치:

- `_collect_glossary_group_docs()` 함수 첫 줄

입력:

```python
p (query, document_type, subject_area)
n
p filter_query
n
p len(vector_docs_scores)
n
p len(bm25_docs)
p client.opensearch_client.count(index=client.config.glossary_collection_name, body={"query": filter_query})["count"]
```

## 마지막 정리

- tool 호출 여부만 보면: `topic_decision_graph.py`
- 실제 검색 0건 여부를 보면: `retriever_tool.py`
- 필터 스키마 불일치를 보면: `count(... filter_query ...)`와 `document_type.keyword` 분포 확인

이 세 가지만 보면 glossary tool 병목 위치를 거의 확정할 수 있다.
