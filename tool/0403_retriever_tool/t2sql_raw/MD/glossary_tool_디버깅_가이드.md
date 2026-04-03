# Glossary Tool 디버깅 가이드

작성 일시: 2026-04-02 13:32

## 목적

이 문서는 `agent.py` 실행 시 glossary tool이 실제로 호출되는지, 호출은 됐는데 왜 결과 참조가 안 되는지, 문제 지점을 어떤 순서로 좁혀야 하는지를 정리한 현장용 가이드다.

이 가이드는 아래 5가지를 순서대로 분리해서 확인하는 데 목적이 있다.

1. agent가 glossary tool을 실제로 호출했는가
2. tool 내부에서 실제로 어떤 query / document_type / subject_area로 들어왔는가
3. tool이 어떤 glossary index를 보고 있는가
4. vector 검색 / BM25 검색 중 어느 쪽이 0건인가
5. 검색 결과는 있는데 포맷 단계에서 비는가

## 가장 먼저 기억할 점

- 현재 문제는 `tool 함수에 return이 없어서 못 나오는 구조`는 아니다.
- 따라서 디버깅의 핵심은 `미호출`, `잘못된 index`, `filter mismatch`, `0건 조회`, `formatter 문제` 중 어디인지 찾는 것이다.
- 가장 빠른 분기 기준은 아래 5개다.

```python
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
p client.config.glossary_collection_name
p filter_query
p len(vector_docs_scores)
p len(bm25_docs)
```

## 디버깅 순서 요약

### Phase 1. agent가 tool을 실제 호출했는지 확인

대상 파일:

- `c:\Users\USER\Downloads\SK인텔릭스\0402\0401_retriever_tool2\0401_retriever_tool\t2sql_raw\t2s\topic_decision_graph.py`

수정 예시:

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

    breakpoint()  # 1차: agent 생성 직후

    response = await agent.ainvoke(
        {"messages": [HumanMessage(content=state["question"])]},
    )

    breakpoint()  # 2차: tool_calls 확인 핵심 지점

    final_text = _get_final_ai_text(response.get("messages", []))
    glossary_json = _extract_glossary_json(final_text)
```

첫 번째 breakpoint에 멈췄을 때:

```python
p state["question"]
p agent
c
```

두 번째 breakpoint에 멈췄을 때:

```python
p response.keys()
p response["messages"]
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
```

상세 확인:

```python
for m in response["messages"]:
    print(type(m))
    print(getattr(m, "tool_calls", None))
    print(getattr(m, "content", None))
    print("-----")
```

판정:

- tool 이름이 안 보이면: agent가 tool을 안 쓴 것
- tool 이름이 보이면: agent -> tool 호출까지는 정상

## Phase 2. tool 내부 입력값과 index 확인

대상 파일:

- `c:\Users\USER\Downloads\SK인텔릭스\0402\0401_retriever_tool2\0401_retriever_tool\t2sql_raw\t2s\retriever_tool.py`

대상 함수:

- `_run_glossary_group_tool()`

수정 예시:

```python
def _run_glossary_group_tool(
    query,
    top_k,
    weight_vector,
    title,
    document_type,
    subject_area=None,
):
    breakpoint()  # 3차: tool 함수 진입 직후
    client = _create_schema_ingester()
    breakpoint()  # 4차: 실제 config 확인
    return _render_glossary_groups(
        client,
        query,
        top_k,
        weight_vector,
        [
            {
                "title": title,
                "document_type": document_type,
                "subject_area": subject_area,
            }
        ],
    )
```

세 번째 breakpoint에서:

```python
p query
p title
p document_type
p subject_area
c
```

네 번째 breakpoint에서:

```python
p client
p client.config.glossary_collection_name
```

판정:

- `glossary4_collection`이 아니면 index 설정 문제
- `query`, `document_type`, `subject_area`가 기대와 다르면 prompt 또는 tool 선택 문제

## Phase 3. filter와 검색 결과 건수 확인

대상 함수:

- `_collect_glossary_group_docs()`

수정 예시:

```python
def _collect_glossary_group_docs(
    client,
    query,
    top_k,
    weight_vector,
    document_type,
    subject_area=None,
):
    breakpoint()  # 5차: 검색 전 입력 확인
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
    breakpoint()  # 6차: 검색 후 건수 확인

    doc_scores = {}
    doc_map = {}
```

다섯 번째 breakpoint에서:

```python
p query
p document_type
p subject_area
c
```

여섯 번째 breakpoint에서:

```python
p filter_query
p len(vector_docs_scores)
p len(bm25_docs)
```

상세 확인:

```python
p vector_docs_scores[:2]
p bm25_docs[:2]
```

판정:

- 둘 다 0: index는 맞더라도 filter 또는 적재 데이터 mismatch 가능성 큼
- vector만 0: vector 검색 / pre_filter 조건 문제 가능성
- bm25만 0: BM25 검색 조건 또는 index 매핑 문제 가능성
- 둘 다 값 있음: 검색은 정상, 다음 단계로 이동

## Phase 4. formatter 단계에서 비는지 확인

대상 함수:

- `_render_glossary_groups()`
- `_format_glossary_group()`

가볍게 보려면 `_render_glossary_groups()`에 breakpoint 하나면 충분하다.

수정 예시:

```python
def _render_glossary_groups(client, query, top_k, weight_vector, group_specs):
    glossary_groups = []
    for group_spec in group_specs:
        docs = _collect_glossary_group_docs(
            client,
            query,
            top_k,
            weight_vector,
            group_spec["document_type"],
            subject_area=group_spec.get("subject_area"),
        )
        breakpoint()  # 7차: formatter 직전 docs 확인
        glossary_groups.append(_format_glossary_group(group_spec["title"], docs))
    return "\n\n".join(glossary_groups)
```

일곱 번째 breakpoint에서:

```python
p len(docs)
p docs[:2]
```

판정:

- `docs`가 비어 있으면 formatter 문제가 아니라 검색 문제
- `docs`가 차 있는데 최종 결과가 비면 formatter 문제

## 문제 유형별 빠른 판정표

### 1. tool 호출 자체가 안 됨

증상:

```python
p [tc["name"] for m in response["messages"] for tc in (getattr(m, "tool_calls", []) or [])]
```

결과가 빈 리스트

의미:

- agent가 tool 없이 바로 답했음
- prompt 또는 tool 선택 기준 문제

### 2. tool은 호출됐지만 index가 틀림

증상:

```python
p client.config.glossary_collection_name
```

결과가 `glossary_collection`

의미:

- glossary4 반영이 실제 실행 코드에 안 먹었음

### 3. index는 맞는데 검색이 0건

증상:

```python
p len(vector_docs_scores)
p len(bm25_docs)
```

둘 다 `0`

의미:

- `document_type`, `subject_area`, `search_text`, 적재 메타데이터 조합 불일치 가능성 큼

### 4. 검색은 되는데 결과가 이상함

증상:

- `docs`는 있는데 최종 `glossary_result`가 기대와 다름

의미:

- formatter 또는 metadata 정규화 로직 점검 필요

## 실행 후 원복 권장

디버깅이 끝나면 삽입한 `breakpoint()`는 모두 제거하는 것을 권장한다.

원복 대상은 주로 아래 파일이다.

- `topic_decision_graph.py`
- `retriever_tool.py`

## 가장 추천하는 최소 breakpoint 세트

시간이 없으면 아래 4개만 박아도 충분하다.

### 1. `topic_decision_graph.py`

```python
response = await agent.ainvoke(...)
breakpoint()
```

### 2. `retriever_tool.py::_run_glossary_group_tool`

```python
client = _create_schema_ingester()
breakpoint()
```

### 3. `retriever_tool.py::_collect_glossary_group_docs`

```python
bm25_docs = _filtered_glossary_bm25_search(...)
breakpoint()
```

### 4. `retriever_tool.py::_render_glossary_groups`

```python
docs = _collect_glossary_group_docs(...)
breakpoint()
```

## 최종 요약

디버깅은 아래 순서로 하면 된다.

1. `glossary()`에서 tool 호출 여부 확인
2. `_run_glossary_group_tool()`에서 실제 query / document_type / subject_area / index 확인
3. `_collect_glossary_group_docs()`에서 filter와 검색 건수 확인
4. `_render_glossary_groups()`에서 formatter 직전 docs 존재 여부 확인

이 순서대로 보면 문제를 `미호출`, `설정`, `조회`, `포맷` 중 어디인지 빠르게 좁힐 수 있다.
