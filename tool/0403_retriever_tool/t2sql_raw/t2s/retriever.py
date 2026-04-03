import boto3
from dataclasses import dataclass
from typing import List, Dict
from pathlib import Path
import os
from utils import load_embedding_model, load_rerank_model
from langchain_core.retrievers import BaseRetriever
from langchain_community.vectorstores import OpenSearchVectorSearch
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from typing import List, Any
from langchain_aws import ChatBedrock
from opensearchpy import OpenSearch, helpers
from langchain_classic.retrievers import EnsembleRetriever
from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_core.documents import Document
# BM25 langchain 변환
# VectorDB OpenSearch 변환
# RAG 모듈화 및 함수화 진행하여 evaluation 한번에 실행 되도록 변환
# generator 단계 노드화 진행
# duckdb RDS 교체 
#03월 31일 11시 41분 확인 


class CustomOpenSearchBM25Retriever(BaseRetriever):
    os_client: Any
    index_name: str
    k: int = 99

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun = None
    ) -> List[Document]:

        if self.index_name == "glossary4_collection":
            search_body = {
                "size": self.k, # 가져올 결과 개수
                "query": {
                    "multi_match": {
                        "query": query,
                        "fields": ["text^3"],
                        "type": "best_fields",
                        "operator": "or",
                        "fuzziness": "AUTO"
                    }
                }
            }
        elif self.index_name == "topic_collection":
            search_body = {
                "size": self.k, # 가져올 결과 개수
                "query": {
                    "multi_match": {
                        "query": query,
                        "fields": ["text^3"],
                        "type": "best_fields",
                        "operator": "or",
                        "fuzziness": "AUTO"
                    }
                }
            }
        elif self.index_name == "fewshot_collection":
            search_body = {
                "size": self.k, # 가져올 결과 개수
                "query": {
                    "multi_match": {
                        "query": query,
                        "fields": ["text^3"],
                        "type": "best_fields",
                        "operator": "or",
                        "fuzziness": "AUTO"
                    }
                }
            }
        elif self.index_name == "schema_collection":
            search_body = {
                "size": self.k, # 가져올 결과 개수
                "query": {
                    "multi_match": {
                        "query": query,
                        "fields": ["text^3"],
                        "type": "best_fields",
                        "operator": "or",
                        "fuzziness": "AUTO"
                    }
                }
            }

        response = self.os_client.search(index=self.index_name, body=search_body)

        docs = []
        # for hit in response["hits"]["hits"]:
        #     bm25_score = hit["_score"]
        #     doc_metadata = hit["_source"].copy()
        #     doc_metadata["score"] = bm25_score
        #     doc = Document(
        #         page_content=hit["_source"].get("text", ""),
        #         metadata=doc_metadata
        #     )
        #     docs.append(doc)
        return docs
@dataclass
class SchemaIngestConfig:
    """스키마 인제스트 설정"""

    # Opensearch 설정
    opensearch_url = "https://vpc-skix-dp-p-os-tx2sql-py4gfstedn6m74bysc7qhitiau.ap-northeast-2.es.amazonaws.com:443"
    http_auth = ("admin", "Password12!")
    db_name: str = "text2sql_db"
    topic_collection_name: str = "topic_collection"
    glossary_collection_name: str = "glossary4_collection"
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
        self.opensearch_client = OpenSearch(hosts=[config.opensearch_url], http_auth=config.http_auth)


        ######### Topic Client #########
        self.topic_client = OpenSearchVectorSearch(
            index_name=config.topic_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')


        self.bm25_topic_client = CustomOpenSearchBM25Retriever(os_client=self.opensearch_client, index_name=config.topic_collection_name, k=99)


        ######### Glossary Client #########
        self.glossary_client = OpenSearchVectorSearch(
            index_name=config.glossary_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')

        self.bm25_glossary_client = CustomOpenSearchBM25Retriever(os_client=self.opensearch_client, index_name=config.glossary_collection_name, k=20)

        ######### Schema Client #########
        self.schema_client = OpenSearchVectorSearch(
            index_name=config.schema_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')


        self.bm25_schema_client = CustomOpenSearchBM25Retriever(os_client=self.opensearch_client, index_name=config.schema_collection_name, k=99)

        ######### Fewshot Client #########
        self.fewshot_client = OpenSearchVectorSearch(
            index_name=config.fewshot_collection_name,
            embedding_function=self.embedding,
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine='lucene')

        self.bm25_fewshot_client = CustomOpenSearchBM25Retriever(os_client=self.opensearch_client, index_name=config.fewshot_collection_name, k=99)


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
  - 점수 (score): {doc[1]}
</item>"""
            docs += '\n'
            docs += doc_str
            i+=1


        return docs

    def relevant_table(self, topic, top_k=50,weight_vector=0.7):

        query = {
            "_source": ["metadata"],
            "query": {
                "term": {
                    "metadata.sjct_are_cls_nm": topic
                }
            }
        }
        all_docs = helpers.scan(self.opensearch_client, query= query, index=self.config.topic_collection_name)

        results = []

        docs = ""
        i=0
        all_metadata = []
        for doc in all_docs:

            doc_str = f"""<item index="{i+1}">
  - 테이블 물리명 : {doc['_source']['metadata']['tbl_phys_nm']}
  - 테이블 논리명 : {doc['_source']['metadata']['tbl_lgcl_nm']}
  - 테이블 설명: {doc['_source']['metadata']['tbl_dscr_cntt']}
</item>"""

            docs += '\n'
            docs += doc_str
            i+=1

        return docs

    def relevant_glossary(self, query, top_k=50,weight_vector=0.7):
        search_filter = [
            {
                "term": {
                    "metadata.qry_cntt.keyword": "SKIX_DPH_PRJ"
                }
            }
        ]
        vector_docs_scores = self.glossary_client.similarity_search_with_score(query, k=top_k)

        bm25_docs = self.bm25_glossary_client._get_relevant_documents(query)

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
                "term_name":doc[0].metadata.get("word_lgcl_nm"),
                "cmn_cd": doc[0].metadata.get("prdt_grp_cd"),
                "cmn_nm": doc[0].metadata.get("prdt_grp_cd_nm"),
                # "source_table": doc[0].metadata.get("source_table"),
                "score": doc[1]
            }
            doc_str = f"""<item index="{i+1}">
  - 설명 (describe): {doc[0].page_content}
  - 표준용어(term_name) : {doc[0].metadata.get("word_lgcl_nm")}
  - 코드명(cmn_cd) : {doc[0].metadata.get("prdt_grp_cd")}
  - 코드명(cmn_nm) : {doc[0].metadata.get("prdt_grp_cd_nm")}
  - 점수 (score): {doc[1]}
</item>"""
            docs += '\n'
            docs += doc_str
            i+=1


        return docs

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

    def relevant_schema(self, query, topic, table, top_k=99,weight_vector= 0.7):

        search_filter = {
            "bool": {
                "filter": [
                    {"term": {"metadata.sjct_are_cls_nm.keyword": topic}},
                    {"term": {"metadata.tbl_lgcl_nm.keyword": table}}
                ]
            }
        }

        vector_docs_scores = self.schema_client.similarity_search_with_score(query, k=top_k,filter=search_filter)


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
        # normalized_docs = [self.normalize_doc(d) for d in sortedocs]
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

        #     extracted_results.append(extracted_item)
        # for item in extracted_results:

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
        """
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