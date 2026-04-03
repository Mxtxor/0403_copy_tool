from typing import List

from langchain_core.documents import Document
from langchain_core.tools import tool

from t2s.retriever import SchemaIngestConfig, SchemaIngester

# 2026.04.02 리팩토링
# retriever_tool.py는 t2sql_raw 런타임에서 실제 사용하는 glossary tool만 유지한다.

GLOSSARY_DOCUMENT_TYPE_BIZ = "비즈용어"
GLOSSARY_DOCUMENT_TYPE_TERM = "용어"
GLOSSARY_DOCUMENT_TYPE_CODE = "코드"
GLOSSARY_DOCUMENT_TYPES = {
    GLOSSARY_DOCUMENT_TYPE_BIZ,
    GLOSSARY_DOCUMENT_TYPE_TERM,
    GLOSSARY_DOCUMENT_TYPE_CODE,
}
GLOSSARY_LEGACY_DOCUMENT_TYPE_MAP = {
    "biz_term": GLOSSARY_DOCUMENT_TYPE_BIZ,
    "standard_term": GLOSSARY_DOCUMENT_TYPE_TERM,
    "standard_code": GLOSSARY_DOCUMENT_TYPE_CODE,
}
GLOSSARY_BM25_FIELDS = [
    "text^3",
    "metadata.search_text^2",
    "search_text^2",
    "metadata.content",
    "content",
]
GLOSSARY_RESERVED_METADATA_KEYS = {
    "code_value",
    "content",
    "data_type",
    "data_type_size",
    "document_type",
    "metadata",
    "prdt_grp_cd",
    "prdt_grp_cd_nm",
    "score",
    "search_text",
    "sjct_are_cls_nm",
    "smn_word_nm",
    "source_table",
    "table_id",
    "tbl_lgcl_nm",
    "text",
    "topic_nm",
    "value",
    "word_eng_nm_cntt",
    "word_hngl_cntt",
    "word_lgcl_nm",
    "word_phys_nm",
}


def _first_non_empty(*values):
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _build_bm25_search_body(query, k, filter_query=None):
    multi_match_query = {
        "multi_match": {
            "query": query,
            "fields": list(GLOSSARY_BM25_FIELDS),
            "type": "best_fields",
            "operator": "or",
            "fuzziness": "AUTO",
        }
    }

    search_query = multi_match_query
    if filter_query:
        search_query = {
            "bool": {
                "must": [multi_match_query],
                "filter": filter_query["bool"].get("filter", []),
                "must_not": filter_query["bool"].get("must_not", []),
            }
        }

    return {"size": k, "query": search_query}


def _resolve_glossary_document_type(metadata):
    raw_document_type = _first_non_empty(metadata.get("document_type"))
    if raw_document_type in GLOSSARY_DOCUMENT_TYPES:
        return raw_document_type

    if raw_document_type:
        mapped_document_type = GLOSSARY_LEGACY_DOCUMENT_TYPE_MAP.get(
            raw_document_type.lower()
        )
        if mapped_document_type:
            return mapped_document_type

    content = _first_non_empty(metadata.get("content"), metadata.get("text"))
    for document_type in (
        GLOSSARY_DOCUMENT_TYPE_BIZ,
        GLOSSARY_DOCUMENT_TYPE_TERM,
        GLOSSARY_DOCUMENT_TYPE_CODE,
    ):
        if f"문서유형: {document_type}" in content:
            return document_type

    return ""


def _resolve_glossary_code_name(metadata, word_phys_nm):
    fallback_code_name = _first_non_empty(
        metadata.get("code_value"),
        metadata.get("prdt_grp_cd_nm"),
    )
    if fallback_code_name:
        return fallback_code_name

    for key, value in metadata.items():
        if key in GLOSSARY_RESERVED_METADATA_KEYS or key == word_phys_nm:
            continue

        text = _first_non_empty(value)
        if text:
            return text

    return ""


def _normalize_glossary_metadata(metadata, page_content=""):
    word_phys_nm = _first_non_empty(metadata.get("word_phys_nm"))
    code_value = ""
    if word_phys_nm:
        code_value = _first_non_empty(metadata.get(word_phys_nm))

    code_value = _first_non_empty(
        code_value,
        metadata.get("prdt_grp_cd"),
        metadata.get("value"),
    )

    return {
        "description": _first_non_empty(page_content, metadata.get("content")),
        "document_type": _resolve_glossary_document_type(metadata),
        "subject_area": _first_non_empty(
            metadata.get("sjct_are_cls_nm"),
            metadata.get("topic_nm"),
        ),
        "word_lgcl_nm": _first_non_empty(metadata.get("word_lgcl_nm")),
        "word_phys_nm": word_phys_nm,
        "word_hngl_cntt": _first_non_empty(metadata.get("word_hngl_cntt")),
        "word_eng_nm_cntt": _first_non_empty(metadata.get("word_eng_nm_cntt")),
        "tbl_lgcl_nm": _first_non_empty(
            metadata.get("tbl_lgcl_nm"),
            metadata.get("source_table"),
        ),
        "table_id": _first_non_empty(
            metadata.get("table_id"),
            metadata.get("source_table"),
        ),
        "biz_related_term": _first_non_empty(metadata.get("smn_word_nm")),
        "code_value": code_value,
        "code_name": _resolve_glossary_code_name(metadata, word_phys_nm),
    }


def _create_schema_ingester():
    return SchemaIngester(SchemaIngestConfig())


def _glossary_match_filter(field_name, value):
    return {
        "bool": {
            "should": [
                {"term": {f"metadata.{field_name}.keyword": value}},
                {"match_phrase": {f"metadata.{field_name}": value}},
                {"term": {f"{field_name}.keyword": value}},
                {"match_phrase": {field_name: value}},
            ],
            "minimum_should_match": 1,
        }
    }


def _build_glossary_group_filter(document_type, subject_area=None):
    filter_clauses = [_glossary_match_filter("document_type", document_type)]
    if subject_area:
        filter_clauses.append(_glossary_match_filter("sjct_are_cls_nm", subject_area))
    return {"bool": {"filter": filter_clauses}}


def _filtered_glossary_vector_search(client, query, top_k, filter_query):
    return client.glossary_client.similarity_search_with_score(
        query,
        k=top_k,
        search_type="painless_scripting",
        space_type="cosineSimilarity",
        pre_filter=filter_query,
    )


def _filtered_glossary_bm25_search(client, query, filter_query, k):
    search_body = _build_bm25_search_body(
        query=query,
        k=k,
        filter_query=filter_query,
    )

    response = client.bm25_glossary_client.os_client.search(
        index=client.config.glossary_collection_name,
        body=search_body,
    )

    docs = []
    for hit in response["hits"]["hits"]:
        bm25_score = hit["_score"]
        doc_metadata = hit["_source"].copy()
        doc_metadata["score"] = bm25_score
        docs.append(
            Document(
                page_content=hit["_source"].get("text", ""),
                metadata=doc_metadata,
            )
        )

    return docs


def _collect_glossary_group_docs(
    client,
    query,
    top_k,
    weight_vector,
    document_type,
    subject_area=None,
):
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

    doc_scores = {}
    doc_map = {}

    for rank, (doc, _) in enumerate(vector_docs_scores):
        rrf_score = 1.0 / (60 + rank) * weight_vector
        doc_scores[doc.page_content] = doc_scores.get(doc.page_content, 0) + rrf_score
        doc_map[doc.page_content] = doc

    weight_bm25 = 1.0 - weight_vector

    for rank, doc in enumerate(bm25_docs):
        rrf_score = 1.0 / (60 + rank) * weight_bm25
        doc_scores[doc.page_content] = doc_scores.get(doc.page_content, 0) + rrf_score
        doc_map[doc.page_content] = doc

    sorted_docs = sorted(doc_scores.items(), key=lambda x: x[1], reverse=True)
    sortedocs = [(doc_map[content], score) for content, score in sorted_docs]
    return [client.normalize_doc(d) for d in sortedocs]


def _format_glossary_item(doc, index):
    normalized = _normalize_glossary_metadata(doc[0].metadata, doc[0].page_content)
    lines = [
        f'<item index="{index}">',
        f"        - 설명(description): {normalized['description']}",
        f"        - 주제영역(sjct_are_cls_nm): {normalized['subject_area']}",
        f"        - 논리명(word_lgcl_nm): {normalized['word_lgcl_nm']}",
        f"        - 물리명(word_phys_nm): {normalized['word_phys_nm']}",
        f"        - 한글명(word_hngl_cntt): {normalized['word_hngl_cntt']}",
        f"        - 영문명(word_eng_nm_cntt): {normalized['word_eng_nm_cntt']}",
    ]

    if (
        normalized["document_type"] == GLOSSARY_DOCUMENT_TYPE_BIZ
        and normalized["biz_related_term"]
    ):
        lines.append(f"        - 연관어(smn_word_nm): {normalized['biz_related_term']}")

    if normalized["document_type"] in {
        GLOSSARY_DOCUMENT_TYPE_TERM,
        GLOSSARY_DOCUMENT_TYPE_CODE,
    }:
        if normalized["tbl_lgcl_nm"]:
            lines.append(
                f"        - 테이블논리명(tbl_lgcl_nm): {normalized['tbl_lgcl_nm']}"
            )
        if normalized["table_id"]:
            lines.append(f"        - 테이블ID(table_id): {normalized['table_id']}")

    if normalized["document_type"] == GLOSSARY_DOCUMENT_TYPE_CODE:
        lines.append(f"        - 코드값(code_value): {normalized['code_value']}")
        lines.append(f"        - 코드명(code_name): {normalized['code_name']}")

    lines.append(f"        - 점수(score): {doc[1]}")
    lines.append("        </item>")
    return lines


def _format_glossary_group(title, docs):
    lines = [f"[{title}]"]

    for index, doc in enumerate(docs, start=1):
        lines.extend(_format_glossary_item(doc, index))

    return "\n".join(lines)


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
        glossary_groups.append(_format_glossary_group(group_spec["title"], docs))
    return "\n\n".join(glossary_groups)


def _run_glossary_group_tool(
    query,
    top_k,
    weight_vector,
    title,
    document_type,
    subject_area=None,
):
    client = _create_schema_ingester()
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


def _build_glossary_group_title(topic, suffix):
    normalized_topic = _first_non_empty(topic)
    if not normalized_topic:
        return suffix
    return f"{normalized_topic} {suffix}"


def _create_glossary_group_tool(
    tool_name,
    description,
    title,
    document_type,
    topic,
):
    normalized_topic = _first_non_empty(topic)

    def glossary_group_tool(
        query: str,
        top_k: int = 50,
        weight_vector: float = 0.7,
    ) -> str:
        return _run_glossary_group_tool(
            query,
            top_k,
            weight_vector,
            title,
            document_type,
            subject_area=normalized_topic,
        )

    glossary_group_tool.__name__ = tool_name
    glossary_group_tool.__qualname__ = tool_name
    glossary_group_tool.__doc__ = description
    return tool(glossary_group_tool)


def build_glossary_tools_for_topic(topic: str) -> List:
    normalized_topic = _first_non_empty(topic)
    return [
        _create_glossary_group_tool(
            "glossary_biz_retriever_tool",
            "현재 topic 기준 비즈 용어 검색용 glossary tool.",
            _build_glossary_group_title(normalized_topic, GLOSSARY_DOCUMENT_TYPE_BIZ),
            GLOSSARY_DOCUMENT_TYPE_BIZ,
            normalized_topic,
        ),
        _create_glossary_group_tool(
            "glossary_new_account_term_retriever_tool",
            "현재 topic 기준 표준용어 검색용 glossary tool.",
            _build_glossary_group_title(normalized_topic, "표준용어"),
            GLOSSARY_DOCUMENT_TYPE_TERM,
            normalized_topic,
        ),
        _create_glossary_group_tool(
            "glossary_new_account_code_value_retriever_tool",
            "현재 topic 기준 코드/값 검색용 glossary tool.",
            _build_glossary_group_title(normalized_topic, "표준코드"),
            GLOSSARY_DOCUMENT_TYPE_CODE,
            normalized_topic,
        ),
    ]
