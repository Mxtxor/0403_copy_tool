import sys
import unittest
from pathlib import Path

from langchain_core.documents import Document

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from t2s.retriever import (  # noqa: E402
    GLOSSARY_BM25_FIELDS,
    GLOSSARY_DOCUMENT_TYPE_BIZ,
    GLOSSARY_DOCUMENT_TYPE_CODE,
    GLOSSARY_DOCUMENT_TYPE_TERM,
    SchemaIngester,
    _build_bm25_search_body,
    _build_glossary_group_filter,
    _format_glossary_group,
    _normalize_glossary_metadata,
    _resolve_glossary_document_type,
)


class RetrieverGlossaryTests(unittest.TestCase):
    def test_normalize_doc_flattens_nested_metadata_and_sets_score(self):
        doc = Document(
            page_content="설명",
            metadata={"metadata": {"word_lgcl_nm": "고객ID", "document_type": "용어"}},
        )

        normalized_doc, normalized_score = SchemaIngester.normalize_doc(None, (doc, 0.7))

        self.assertEqual(normalized_score, 0.7)
        self.assertEqual(normalized_doc.metadata["word_lgcl_nm"], "고객ID")
        self.assertEqual(normalized_doc.metadata["document_type"], "용어")
        self.assertEqual(normalized_doc.metadata["score"], 0.0)

    def test_resolve_document_type_prefers_metadata_over_content_marker(self):
        document_type = _resolve_glossary_document_type(
            {
                "document_type": GLOSSARY_DOCUMENT_TYPE_BIZ,
                "content": "문서유형: 코드",
            }
        )

        self.assertEqual(document_type, GLOSSARY_DOCUMENT_TYPE_BIZ)

    def test_resolve_document_type_falls_back_to_content_marker(self):
        document_type = _resolve_glossary_document_type(
            {"content": "설명 / 문서유형: 코드 / 기타"}
        )

        self.assertEqual(document_type, GLOSSARY_DOCUMENT_TYPE_CODE)

    def test_business_group_formats_related_term_only(self):
        docs = [
            (
                Document(
                    page_content="비즈 설명",
                    metadata={
                        "document_type": GLOSSARY_DOCUMENT_TYPE_BIZ,
                        "word_lgcl_nm": "비즈용어",
                        "word_phys_nm": "BIZ_TERM_CD",
                        "word_hngl_cntt": "비즈 설명",
                        "word_eng_nm_cntt": "business term",
                        "smn_word_nm": "연관어",
                    },
                ),
                0.91,
            )
        ]

        formatted = _format_glossary_group("비즈용어", docs)

        self.assertIn("[비즈용어]", formatted)
        self.assertIn("연관어(smn_word_nm): 연관어", formatted)
        self.assertNotIn("코드값(code_value)", formatted)
        self.assertNotIn("테이블ID(table_id)", formatted)

    def test_term_group_formats_table_metadata(self):
        docs = [
            (
                Document(
                    page_content="표준용어 설명",
                    metadata={
                        "document_type": GLOSSARY_DOCUMENT_TYPE_TERM,
                        "sjct_are_cls_nm": "신규계정",
                        "word_lgcl_nm": "상태코드",
                        "word_phys_nm": "STTS_CD",
                        "word_hngl_cntt": "상태 설명",
                        "word_eng_nm_cntt": "status code",
                        "tbl_lgcl_nm": "계약기본정보",
                        "table_id": "DW.CONTRACT",
                    },
                ),
                0.83,
            )
        ]

        formatted = _format_glossary_group("표준용어", docs)

        self.assertIn("주제영역(sjct_are_cls_nm): 신규계정", formatted)
        self.assertIn("테이블논리명(tbl_lgcl_nm): 계약기본정보", formatted)
        self.assertIn("테이블ID(table_id): DW.CONTRACT", formatted)
        self.assertNotIn("코드명(code_name)", formatted)

    def test_code_metadata_uses_word_phys_nm_value_and_code_value_name(self):
        normalized = _normalize_glossary_metadata(
            {
                "document_type": GLOSSARY_DOCUMENT_TYPE_CODE,
                "word_phys_nm": "STTS_CD",
                "STTS_CD": "A01",
                "code_value": "정상",
            }
        )

        self.assertEqual(normalized["code_value"], "A01")
        self.assertEqual(normalized["code_name"], "정상")

    def test_code_metadata_uses_dynamic_name_column_when_present(self):
        normalized = _normalize_glossary_metadata(
            {
                "document_type": GLOSSARY_DOCUMENT_TYPE_CODE,
                "word_phys_nm": "STTS_CD",
                "STTS_CD": "A01",
                "STTS_NM": "정상",
            }
        )

        self.assertEqual(normalized["code_value"], "A01")
        self.assertEqual(normalized["code_name"], "정상")

    def test_legacy_shape_fallback_is_supported_without_old_labels(self):
        docs = [
            (
                Document(
                    page_content="legacy 설명",
                    metadata={
                        "topic_nm": "신규계정",
                        "word_lgcl_nm": "상태코드",
                        "word_phys_nm": "STTS_CD",
                        "prdt_grp_cd": "A01",
                        "prdt_grp_cd_nm": "정상",
                        "source_table": "DW.CONTRACT",
                        "content": "문서유형: 코드",
                    },
                ),
                0.75,
            )
        ]

        formatted = _format_glossary_group("표준코드", docs)

        self.assertIn("주제영역(sjct_are_cls_nm): 신규계정", formatted)
        self.assertIn("코드값(code_value): A01", formatted)
        self.assertIn("코드명(code_name): 정상", formatted)
        self.assertIn("테이블ID(table_id): DW.CONTRACT", formatted)
        self.assertNotIn("cmn_cd", formatted)
        self.assertNotIn("value)", formatted)

    def test_glossary_bm25_query_uses_shared_fields_and_new_filter_shape(self):
        filter_query = _build_glossary_group_filter(
            document_type=GLOSSARY_DOCUMENT_TYPE_TERM,
            subject_area="신규계정",
        )
        search_body = _build_bm25_search_body(
            query="신규계정 상태코드",
            k=20,
            index_name="glossary_collection",
            filter_query=filter_query,
        )

        self.assertEqual(
            search_body["query"]["bool"]["must"][0]["multi_match"]["fields"],
            GLOSSARY_BM25_FIELDS,
        )
        self.assertEqual(len(search_body["query"]["bool"]["filter"]), 2)
        self.assertNotIn("must_not", filter_query["bool"])


if __name__ == "__main__":
    unittest.main()
