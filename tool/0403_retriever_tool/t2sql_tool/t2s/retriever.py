import boto3
from dataclasses import dataclass
from typing import Any, Dict, List
from pathlib import Path
import os
from utils import load_embedding_model, load_rerank_model
from langchain_core.retrievers import BaseRetriever
from langchain_community.vectorstores import OpenSearchVectorSearch
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_aws import ChatBedrock
from opensearchpy import OpenSearch
from langchain_classic.retrievers import EnsembleRetriever
from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_core.documents import Document
from langchain_core.tools import tool
# BM25 langchain 변환
# VectorDB OpenSearch 변환
# RAG 모듈화 및 함수화 진행하여 evaluation 한번에 실행 되도록 변환
# generator 단계 노드화 진행
# duckdb RDS 교체
# 2026.03.23 오후 3시 13분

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


def _get_glossary_bm25_fields():
    return list(GLOSSARY_BM25_FIELDS)


def _get_bm25_fields(index_name):
    if index_name == "glossary_collection":
        return _get_glossary_bm25_fields()
    return ["text^3"]


def _build_bm25_search_body(query, k, index_name, filter_query=None):
    multi_match_query = {
        "multi_match": {
            "query": query,
            "fields": _get_bm25_fields(index_name),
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


class CustomOpenSearchBM25Retriever(BaseRetriever):
    os_client: Any
    index_name: str
    k: int = 99

    def _build_search_body(self, query, filter_query=None):
        return _build_bm25_search_body(
            query=query,
            k=self.k,
            index_name=self.index_name,
            filter_query=filter_query,
        )

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun = None
    ) -> List[Document]:
        search_body = self._build_search_body(query)

        response = self.os_client.search(index=self.index_name, body=search_body)

        docs = []
        for hit in response["hits"]["hits"]:
            bm25_score = hit["_score"]
            doc_metadata = hit["_source"].copy()
            doc_metadata["score"] = bm25_score
            doc = Document(
                page_content=hit["_source"].get("text", ""),
                metadata=doc_metadata
            )
            docs.append(doc)
        return docs
@dataclass
class SchemaIngestConfig:
    """스키마 인제스트 설정"""

    # Opensearch 설정
    opensearch_url = "https://vpc-skix-dp-p-os-tx2sql-py4gfstedn6m74bysc7qhitiau.ap-northeast-2.es.amazonaws.com:443"
    http_auth = ("admin", "Password12!")
    db_name: str = "text2sql_db"
    topic_collection_name: str = "topic_collection"
    glossary_collection_name: str = "glossary_collection"
    fewshot_collection_name: str = "fewshot_collection"
    schema_collection_name: str = "schema_collection"

    # Embedding 설정
    embedding_model: str = "amazon.titan-embed-text-v2:0"
    embedding_dim: int = 1024
    titan_region: str = "ap-northeast-2"

    # BM25 인덱스 경로
    bm25_index_path: str = "rag2_test/data/bm25_text2sql_index.pkl"



class TitanEmbeddingProvider:
    """Amazon Titan Embeddings via Bedrock"""

    def __init__(self, config: SchemaIngestConfig):
        self.config = config
        self.client_embedding = load_embedding_model()

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """여러 개의 문서를 한 번에 벡터로 변환합니다."""
        # 입력받은 texts(리스트)를 실제 임베딩 모델에 통과시켜 벡터(숫자 배열)로 만듭니다.
        return self.client_embedding.embed_documents(texts)

    def embed_query(self, texts):

        return self.client_embedding.embed_query(texts)

class SchemaIngester:
    """
    스키마 인제스트 메인 클래스

    1. Schema Collection: Table + Column + Relationship 청크
    2. Few-shot Collection: Query Pattern 예제
    """

    def __init__(self, config: SchemaIngestConfig):
        self.config = config

        self.embedding = TitanEmbeddingProvider(config)
        opensearch_client = OpenSearch(hosts=[config.opensearch_url], http_auth=config.http_auth)


        ######### Topic Client #########
        self.topic_client = OpenSearchVectorSearch(
            index_name=config.topic_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')
        
        
        self.bm25_topic_client = CustomOpenSearchBM25Retriever(os_client=opensearch_client, index_name=config.topic_collection_name, k=99)

        
        ######### Glossary Client #########
        self.glossary_client = OpenSearchVectorSearch(
            index_name=config.glossary_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')
        
        self.bm25_glossary_client = CustomOpenSearchBM25Retriever(os_client=opensearch_client, index_name=config.glossary_collection_name, k=20)

        
        ######### Schema Client #########
        self.schema_client = OpenSearchVectorSearch(
            index_name=config.schema_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')
        
        
        self.bm25_schema_client = CustomOpenSearchBM25Retriever(os_client=opensearch_client, index_name=config.schema_collection_name, k=99)

        ######### Fewshot Client #########
        self.fewshot_client = OpenSearchVectorSearch(
            index_name=config.fewshot_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')

        self.bm25_fewshot_client = CustomOpenSearchBM25Retriever(os_client=opensearch_client, index_name=config.fewshot_collection_name, k=99)


        self.reranker = load_rerank_model(n=3)



    def relevant_topic(self, query, top_k=50,weight_vector=0.7):

        vector_docs_scores = self.topic_client.similarity_search_with_score(query, k=top_k)

        bm25_docs = self.bm25_topic_client._get_relevant_documents(query)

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
        final_docs = [self.normalize_doc(d) for d in sortedocs]


        i=0
        docs = ""


        for doc in final_docs:



            extracted_item = {
                "text": doc[0].page_content,
                "sjct_are_cls_nm":doc[0].metadata.get("sjct_are_cls_nm"),
                "score": doc[1]
            }
            doc_str = f"""<item index="{i+1}">
            - 설명(description): {doc[0].page_content}
            - 토픽명(sjct_are_cls_nm) : {doc[0].metadata.get("sjct_are_cls_nm")}
            - 점수(score): {doc[1]}
            </item>"""
            docs += '\n'
            docs += doc_str
            i+=1


        return docs

    def relevant_glossary(self, query, top_k=50,weight_vector=0.7):
        return _render_glossary_groups(
            self,
            query,
            top_k,
            weight_vector,
            _default_glossary_group_specs(),
        )


    def relevant_fewshot(self, query, top_k=3,weight_vector= 0.7):

        vector_docs_scores = self.fewshot_client.similarity_search_with_score(query, k=top_k)

        bm25_docs = self.bm25_fewshot_client._get_relevant_documents(query)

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
        final_docs = [self.normalize_doc(d) for d in sortedocs]
        # extracted_results = []
        # documents_for_rerank = []
        i=0
        docs = ""


        for doc in final_docs:
            i+=1

            extracted_item = {
                "text": doc[0].page_content,
                "sql": doc[0].metadata.get("sql", "익명"),
                "score": doc[0].metadata.get("score", "점수 없음")
            }
            doc_str = f"""<item index="{i+1}">
            - 질문(question): {doc[0].page_content}
            - SQL문(SQL): {doc[0].metadata.get("sql", "익명")}
            - 점수 (score): {doc[0].metadata.get("score", "점수 없음")}
            </item>"""
            docs += '\n'
            docs += doc_str

        return docs

    def relevant_schema(self,query, top_k=99,weight_vector= 0.7):
        # search_filter = {
        #     "bool": {
        #         "must": [
        #             {"term": {"metadata.topic": topic}}
        #         ]
        #     }
        # }
        vector_docs_scores = self.schema_client.similarity_search_with_score(query, k=top_k)


        bm25_docs = self.bm25_schema_client._get_relevant_documents(query)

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
        #normalized_docs = [self.normalize_doc(d) for d in sortedocs]
        # extracted_results = []
        # documents_for_rerank = []
        i=0
        docs = ""

        for doc in sortedocs:

            i+=1


            extracted_item = {
                "table_id": doc[0].metadata.get("tbl_phys_nm", "제목 없음"),
                "column_id": doc[0].metadata.get("col_phys_nm", "익명"),
                "column_name_kr": doc[0].metadata.get("col_lgcl_nm", "익명"),
                "score": doc[0].metadata.get("score", 0.0)
            }
            doc_str = f"""<item index="{i+1}">
            - 테이블명(Table ID): {doc[0].metadata.get("tbl_phys_nm", "제목 없음")}
            - 컬럼명(Column ID): {doc[0].metadata.get("col_phys_nm", "익명")}
            - 컬럼한글명(Column Name Kr): {doc[0].metadata.get("col_lgcl_nm", "익명")}
            - 점수 (score): {doc[0].metadata.get("score", "점수 없음")}
            </item>"""


            docs += '\n'
            docs += doc_str


        #   extracted_results.append(extracted_item)
        # for item in extracted_results:
        #
        #     doc = Document(
        #         page_content=query,
        #         metadata={
        #             "table_id": item["table_id"],
        #             "column_id": item["column_id"],
        #             "column_name_kr": item["column_name_kr"],
        #             "score": item["score"]
        #         }
        #     )
        #     documents_for_rerank.append(doc)
        # reranked_docs = self.reranker.compress_documents(
        #         documents=documents_for_rerank,
        #         query=query
        # )


        return docs

    def normalize_doc(self,doc):
        """"
        중첩된 metadata['metadata']를 꺼내서 1단계 metadata로 통일합니다.
        score가 어디에 있든 doc.metadata['score']로 접근 가능하게 만듭니다.
        """

        if 'metadata' in doc[0].metadata and isinstance(doc[0].metadata['metadata'], dict):
            inner_meta = doc[0].metadata.pop('metadata')
            # 중첩된 내용을 밖으로 꺼내 업데이트
            doc[0].metadata.update(inner_meta)

        # 혹시 score가 여전히 없다면 기본값 부여 (에러 방지)
        if 'score' not in doc[0].metadata:
            doc[0].metadata['score'] = 0.0

        return doc



    def run_reranking(self):
        """두 검색 결과를 합치고 Cohere로 재정렬하는 노드"""
        print("⚡ [Node] 문서 병합 및 Cohere Reranking 실행 중...")
        query = state["query"]

        # 1. 두 검색 결과 병합 및 중복 제거 (URL이나 내용 기준)
        all_docs = state.get("bm25_docs", []) + state.get("vector_docs", [])
        unique_docs_dict = {doc.page_content: doc for doc in all_docs}
        unique_docs = list(unique_docs_dict.values())

        if not unique_docs:
            return {"final_docs": []}

        # 2. Cohere Rerank 실행 (LangChain의 compress_documents 활용)
        reranked_docs = reranker.compress_documents(
            documents=unique_docs,
            query=query
        )

        return {"final_docs": reranked_docs}


def _metadata_value(metadata, key):
    value = metadata.get(key, "")
    return "" if value is None else value


def _resolve_glossary_document_type(metadata):
    raw_document_type = _first_non_empty(metadata.get("document_type"))
    if raw_document_type in GLOSSARY_DOCUMENT_TYPES:
        return raw_document_type

    mapped_document_type = GLOSSARY_LEGACY_DOCUMENT_TYPE_MAP.get(raw_document_type.lower())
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
    config = SchemaIngestConfig()
    return SchemaIngester(config)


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
        index_name=client.config.glossary_collection_name,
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
        doc = Document(
            page_content=hit["_source"].get("text", ""),
            metadata=doc_metadata,
        )
        docs.append(doc)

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
    vector_docs_scores = _filtered_glossary_vector_search(client, query, top_k, filter_query)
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
        lines.append(
            f"        - 연관어(smn_word_nm): {normalized['biz_related_term']}"
        )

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


def _default_glossary_group_specs():
    return [
        {
            "title": GLOSSARY_DOCUMENT_TYPE_BIZ,
            "document_type": GLOSSARY_DOCUMENT_TYPE_BIZ,
        },
        {
            "title": "표준용어",
            "document_type": GLOSSARY_DOCUMENT_TYPE_TERM,
        },
        {
            "title": "표준코드",
            "document_type": GLOSSARY_DOCUMENT_TYPE_CODE,
        },
    ]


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


@tool
def schema_retriever_tool(query: str, top_k: int = 99, weight_vector: float = 0.7) -> str:
    """React agent에서 사용할 schema retriever tool."""
    client = _create_schema_ingester()
    return client.relevant_schema(query, top_k=top_k, weight_vector=weight_vector)


@tool
def glossary_biz_retriever_tool(query: str, top_k: int = 50, weight_vector: float = 0.7) -> str:
    """비즈 용어 검색 전용 glossary tool."""
    return _run_glossary_group_tool(
        query,
        top_k,
        weight_vector,
        GLOSSARY_DOCUMENT_TYPE_BIZ,
        GLOSSARY_DOCUMENT_TYPE_BIZ,
    )


@tool
def glossary_new_account_term_retriever_tool(
    query: str, top_k: int = 50, weight_vector: float = 0.7
) -> str:
    """신규계정 표준용어 검색 전용 glossary tool."""
    return _run_glossary_group_tool(
        query,
        top_k,
        weight_vector,
        "신규계정 표준용어",
        GLOSSARY_DOCUMENT_TYPE_TERM,
        subject_area="신규계정",
    )


@tool
def glossary_new_account_code_value_retriever_tool(
    query: str, top_k: int = 50, weight_vector: float = 0.7
) -> str:
    """신규계정 코드/값 검색 전용 glossary tool."""
    return _run_glossary_group_tool(
        query,
        top_k,
        weight_vector,
        "신규계정 표준코드",
        GLOSSARY_DOCUMENT_TYPE_CODE,
        subject_area="신규계정",
    )


@tool
def glossary_retriever_tool(query: str, top_k: int = 50, weight_vector: float = 0.7) -> str:
    """React agent에서 사용할 glossary retriever tool."""
    client = _create_schema_ingester()
    return _render_glossary_groups(
        client,
        query,
        top_k,
        weight_vector,
        _default_glossary_group_specs(),
    )
