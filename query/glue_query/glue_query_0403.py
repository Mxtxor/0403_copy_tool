"""
glossary4_collection 비즈/표준 용어 적재 로직
04월 03일 지정 테이블 변경 및 신규 메타데이터 추가
"""
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Optional, Tuple

import awswrangler as wr
import boto3
import pandas
from langchain_aws import BedrockEmbeddings
from langchain_community.vectorstores import OpenSearchVectorSearch


IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")


@dataclass
class SchemaIngestConfig:
    opensearch_url: str = "https://vpc-skix-dp-p-os-tx2sql-py4gfstedn6m74bysc7qhitiau.ap-northeast-2.es.amazonaws.com:443"
    http_auth: Tuple[str, str] = ("admin", "Password12!")
    word_collection_name: str = "glossary4_collection"
    glue_redshift_connection_name: str = "dev_ap_redshift_connection_test"
    aws_region: str = "ap-northeast-2"
    batch_size: int = 50
    source_fetch_size: int = 50

    embedding_model: str = "amazon.titan-embed-text-v2:0"
    titan_region: str = "ap-northeast-2"


@dataclass(frozen=True)
class LookupSpec:
    schema_name: str
    table_name: str
    code_column_name: str
    code_name_column_name: str
    code_group_id: Optional[str]
    use_system_name: Optional[str]


@dataclass
class BuildStats:
    source_row_count: int = 0
    generated_doc_count: int = 0
    flush_count: int = 0
    biz_count: int = 0
    standard_term_count: int = 0
    standard_code_count: int = 0
    code_value_metadata_count: int = 0
    schema_unmatched_count: int = 0
    code_fallback_count: int = 0
    schema_query_count: int = 0
    lookup_query_count: int = 0
    column_probe_count: int = 0
    max_lookup_row_count: int = 0
    zero_doc_source_row_count: int = 0
    completed_source_row_count: int = 0
    standard_no_group_count: int = 0


@dataclass
class SchemaLookupResult:
    rows: List[Dict[str, Optional[str]]]
    miss_reason: Optional[str] = None


class LookupCaches:
    def __init__(self) -> None:
        self.schema_cache = {}  # type: Dict[str, SchemaLookupResult]
        self.lookup_cache = {}  # type: Dict[LookupSpec, List[Dict[str, Optional[str]]]]
        self.column_cache = {}  # type: Dict[Tuple[str, str], List[str]]


class TitanEmbeddingProvider:
    def __init__(self, config: SchemaIngestConfig):
        self.client_embedding = BedrockEmbeddings(
            region_name=config.titan_region,
            model_id=config.embedding_model,
            client=boto3.client(
                service_name="bedrock-runtime",
                region_name=config.titan_region,
                endpoint_url="https://vpce-095df641fa2ee614e-vzbvefgu.bedrock-runtime.ap-northeast-2.vpce.amazonaws.com",
            ),
        )

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self.client_embedding.embed_documents(texts)

    def embed_query(self, text: str) -> List[float]:
        return self.client_embedding.embed_query(text)


class SchemaIngester:
    def __init__(self, config: SchemaIngestConfig):
        self.collection_name = config.word_collection_name
        self.topic_client = OpenSearchVectorSearch(
            index_name=config.word_collection_name,
            embedding_function=TitanEmbeddingProvider(config),
            opensearch_url=config.opensearch_url,
            http_auth=config.http_auth,
            engine="lucene",
        )

    def ingest_words(self, metadatas: List[Dict[str, Any]]) -> None:
        if len(metadatas) == 0:
            return

        texts = [metadata["content"] for metadata in metadatas]
        doc_ids = self.topic_client.add_texts(texts=texts, metadatas=metadatas)
        print(" -> {} {}건 Insert 완료".format(self.collection_name, len(doc_ids)))


BASE_QUERY = """
SELECT
    NULLIF(TRIM(REGEXP_REPLACE(CAST(word_dvs_nm AS VARCHAR(100)), ' +', ' ')), '') AS word_dvs_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(word_phys_nm AS VARCHAR(500)), ' +', ' ')), '') AS word_phys_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(word_lgcl_nm AS VARCHAR(500)), ' +', ' ')), '') AS word_lgcl_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(word_eng_cntt AS VARCHAR(500)), ' +', ' ')), '') AS word_eng_nm_cntt,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(word_hngl_cntt AS VARCHAR(1000)), ' +', ' ')), '') AS word_hngl_cntt,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(data_type_nm AS VARCHAR(100)), ' +', ' ')), '') AS data_type,
    data_type_size,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(smn_word_nm AS VARCHAR(1000)), ' +', ' ')), '') AS smn_word_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(cd_type_nm AS VARCHAR(500)), ' +', ' ')), '') AS cd_type_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(cd_sch_nm AS VARCHAR(500)), ' +', ' ')), '') AS cd_sch_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(cd_tbl_phys_nm AS VARCHAR(500)), ' +', ' ')), '') AS cd_tbl_phys_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(cd_col_phys_nm AS VARCHAR(500)), ' +', ' ')), '') AS cd_col_phys_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(cd_nm_col_phys_nm AS VARCHAR(500)), ' +', ' ')), '') AS cd_nm_col_phys_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(cd_grp_id AS VARCHAR(500)), ' +', ' ')), '') AS cd_grp_id,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(use_sys_nm AS VARCHAR(500)), ' +', ' ')), '') AS use_sys_nm,
    upd_dtm
FROM skm_dev.co_anly_pltf_t2s_word_m
WHERE word_dvs_nm IN ('비즈', '표준')
ORDER BY
    CASE
        WHEN word_dvs_nm = '비즈' THEN 0
        ELSE 1
    END,
    COALESCE(word_lgcl_nm, ''),
    COALESCE(word_phys_nm, ''),
    upd_dtm
"""


SOURCE_QUERY_COLUMNS = [
    "word_dvs_nm",
    "word_phys_nm",
    "word_lgcl_nm",
    "word_eng_nm_cntt",
    "word_hngl_cntt",
    "data_type",
    "data_type_size",
    "smn_word_nm",
    "cd_type_nm",
    "cd_sch_nm",
    "cd_tbl_phys_nm",
    "cd_col_phys_nm",
    "cd_nm_col_phys_nm",
    "cd_grp_id",
    "use_sys_nm",
    "upd_dtm",
]


def close_connection(con: Optional[Any]) -> None:
    if con is None:
        return
    con.close()


def collapse_spaces(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None

    text = re.sub(r"\s+", " ", str(value)).strip()
    if text == "":
        return None
    return text


def as_nullable_string(value: Any) -> Optional[str]:
    if pandas.isna(value):
        return None
    return collapse_spaces(str(value))


def as_nullable_int(value: Any) -> Optional[int]:
    if pandas.isna(value):
        return None
    return int(value)


def is_blank(value: Optional[str]) -> bool:
    return value is None or value == ""


def is_valid_identifier(value: Optional[str]) -> bool:
    if value is None:
        return False
    return IDENTIFIER_PATTERN.match(value) is not None


def to_sql_literal(value: str) -> str:
    return "'{}'".format(value.replace("'", "''"))


def join_search_tokens(parts: List[Optional[str]]) -> str:
    text = collapse_spaces(" ".join([part for part in parts if part]))
    if text is None:
        return ""
    return text


def join_content_parts(parts: List[Optional[str]]) -> str:
    text = collapse_spaces(" / ".join([part for part in parts if part]))
    if text is None:
        return ""
    return text


def format_data_type(data_type: Optional[str], data_type_size: Optional[int]) -> Optional[str]:
    if data_type is not None and data_type_size is not None:
        return "{}({})".format(data_type, data_type_size)
    if data_type is not None:
        return data_type
    return None


def normalize_source_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "word_dvs_nm": as_nullable_string(row.get("word_dvs_nm")),
        "word_phys_nm": as_nullable_string(row.get("word_phys_nm")),
        "word_lgcl_nm": as_nullable_string(row.get("word_lgcl_nm")),
        "word_eng_nm_cntt": as_nullable_string(row.get("word_eng_nm_cntt")),
        "word_hngl_cntt": as_nullable_string(row.get("word_hngl_cntt")),
        "data_type": as_nullable_string(row.get("data_type")),
        "data_type_size": as_nullable_int(row.get("data_type_size")),
        "smn_word_nm": as_nullable_string(row.get("smn_word_nm")),
        "cd_type_nm": as_nullable_string(row.get("cd_type_nm")),
        "cd_sch_nm": as_nullable_string(row.get("cd_sch_nm")),
        "cd_tbl_phys_nm": as_nullable_string(row.get("cd_tbl_phys_nm")),
        "cd_col_phys_nm": as_nullable_string(row.get("cd_col_phys_nm")),
        "cd_nm_col_phys_nm": as_nullable_string(row.get("cd_nm_col_phys_nm")),
        "cd_grp_id": as_nullable_string(row.get("cd_grp_id")),
        "use_sys_nm": as_nullable_string(row.get("use_sys_nm")),
    }


def iter_source_rows(con: Any, fetch_size: int) -> Iterator[Dict[str, Any]]:
    cursor = con.cursor()
    try:
        cursor.execute(BASE_QUERY)
        cursor_columns = [str(column[0]) for column in cursor.description]
        print(" -> source cursor columns: {}".format(", ".join(cursor_columns)))

        while True:
            raw_rows = cursor.fetchmany(fetch_size)
            if len(raw_rows) == 0:
                break

            for raw_row in raw_rows:
                if len(raw_row) != len(SOURCE_QUERY_COLUMNS):
                    print(
                        " -> source column count mismatch [expected={} / actual={}]".format(
                            len(SOURCE_QUERY_COLUMNS),
                            len(raw_row),
                        )
                    )

                raw_row_map = dict(zip(SOURCE_QUERY_COLUMNS, raw_row))
                normalized_row = normalize_source_row(raw_row_map)
                if is_blank(normalized_row.get("word_phys_nm")) and is_blank(
                    normalized_row.get("word_lgcl_nm")
                ):
                    print(
                        " -> source row key/value 확인 필요: word_phys_nm, word_lgcl_nm 모두 비어 있음 [raw_word_dvs_nm={!r} / raw_word_lgcl_nm={!r} / raw_word_phys_nm={!r}]".format(
                            raw_row_map.get("word_dvs_nm"),
                            raw_row_map.get("word_lgcl_nm"),
                            raw_row_map.get("word_phys_nm"),
                        )
                    )
                yield normalized_row
    finally:
        cursor.close()


def normalize_schema_row(row: Dict[str, Any]) -> Dict[str, Any]:
    schema_name = as_nullable_string(row.get("sch_nm"))
    table_name = as_nullable_string(row.get("tbl_phys_nm"))

    table_id = None
    if schema_name is not None and table_name is not None:
        table_id = "{}.{}".format(schema_name, table_name)

    return {
        "tbl_lgcl_nm": as_nullable_string(row.get("tbl_lgcl_nm")),
        "sch_nm": schema_name,
        "tbl_phys_nm": table_name,
        "table_id": table_id,
        "sjct_are_cls_nm": as_nullable_string(row.get("sjct_are_cls_nm")),
        "samp_data_cntt": as_nullable_string(row.get("samp_data_cntt")),
    }


def build_metadata(
    row: Dict[str, Any],
    sjct_are_cls_nm: Optional[str],
    document_type: str,
    search_text: str,
    content: str,
) -> Dict[str, Any]:
    return {
        "sjct_are_cls_nm": sjct_are_cls_nm,
        "document_type": document_type,
        "word_phys_nm": row.get("word_phys_nm"),
        "word_lgcl_nm": row.get("word_lgcl_nm"),
        "word_eng_nm_cntt": row.get("word_eng_nm_cntt"),
        "word_hngl_cntt": row.get("word_hngl_cntt"),
        "data_type": row.get("data_type"),
        "data_type_size": row.get("data_type_size"),
        "search_text": search_text,
        "content": content,
    }


def add_optional_metadata(metadata: Dict[str, Any], key: str, value: Optional[str]) -> None:
    if value is not None:
        metadata[key] = value


def build_biz_metadata(row: Dict[str, Any]) -> Dict[str, Any]:
    data_type_text = format_data_type(row.get("data_type"), row.get("data_type_size"))
    search_text = join_search_tokens(
        [
            row.get("word_lgcl_nm"),
            row.get("word_phys_nm"),
            row.get("word_eng_nm_cntt"),
            row.get("word_hngl_cntt"),
            row.get("smn_word_nm"),
            "비즈",
        ]
    )
    content = join_content_parts(
        [
            "용어구분: 비즈",
            "용어명: {}".format(row.get("word_lgcl_nm")) if row.get("word_lgcl_nm") else None,
            "물리명: {}".format(row.get("word_phys_nm")) if row.get("word_phys_nm") else None,
            "영문명: {}".format(row.get("word_eng_nm_cntt")) if row.get("word_eng_nm_cntt") else None,
            "설명: {}".format(row.get("word_hngl_cntt")) if row.get("word_hngl_cntt") else None,
            "데이터타입: {}".format(data_type_text) if data_type_text else None,
            "연관어: {}".format(row.get("smn_word_nm")) if row.get("smn_word_nm") else None,
            "문서유형: 비즈용어",
        ]
    )

    metadata = build_metadata(
        row=row,
        sjct_are_cls_nm=None,
        document_type="비즈용어",
        search_text=search_text,
        content=content,
    )
    add_optional_metadata(metadata, "smn_word_nm", row.get("smn_word_nm"))
    return metadata


def build_standard_metadata(row: Dict[str, Any], schema_row: Dict[str, Any]) -> Dict[str, Any]:
    data_type_text = format_data_type(row.get("data_type"), row.get("data_type_size"))
    search_text = join_search_tokens(
        [
            row.get("word_lgcl_nm"),
            row.get("word_phys_nm"),
            row.get("word_eng_nm_cntt"),
            row.get("word_hngl_cntt"),
            schema_row.get("tbl_lgcl_nm"),
            schema_row.get("table_id"),
            schema_row.get("sjct_are_cls_nm"),
        ]
    )
    content = join_content_parts(
        [
            "용어구분: 표준",
            "용어명: {}".format(row.get("word_lgcl_nm")) if row.get("word_lgcl_nm") else None,
            "물리명: {}".format(row.get("word_phys_nm")) if row.get("word_phys_nm") else None,
            "영문명: {}".format(row.get("word_eng_nm_cntt")) if row.get("word_eng_nm_cntt") else None,
            "설명: {}".format(row.get("word_hngl_cntt")) if row.get("word_hngl_cntt") else None,
            "데이터타입: {}".format(data_type_text) if data_type_text else None,
            "테이블논리명: {}".format(schema_row.get("tbl_lgcl_nm")) if schema_row.get("tbl_lgcl_nm") else None,
            "테이블ID: {}".format(schema_row.get("table_id")) if schema_row.get("table_id") else None,
            "주제영역분류: {}".format(schema_row.get("sjct_are_cls_nm")) if schema_row.get("sjct_are_cls_nm") else None,
            "문서유형: 용어",
        ]
    )

    metadata = build_metadata(
        row=row,
        sjct_are_cls_nm=schema_row.get("sjct_are_cls_nm"),
        document_type="용어",
        search_text=search_text,
        content=content,
    )
    add_optional_metadata(metadata, "tbl_lgcl_nm", schema_row.get("tbl_lgcl_nm"))
    add_optional_metadata(metadata, "table_id", schema_row.get("table_id"))
    add_optional_metadata(metadata, "samp_data_cntt", schema_row.get("samp_data_cntt"))
    return metadata


def build_standard_code_metadata(
    row: Dict[str, Any],
    schema_row: Dict[str, Any],
    code_name_key: Optional[str],
    code_value: str,
    code_name_value: Optional[str],
) -> Dict[str, Any]:
    data_type_text = format_data_type(row.get("data_type"), row.get("data_type_size"))

    search_text = join_search_tokens(
        [
            row.get("word_lgcl_nm"),
            row.get("word_phys_nm"),
            row.get("word_eng_nm_cntt"),
            row.get("word_hngl_cntt"),
            schema_row.get("tbl_lgcl_nm"),
            schema_row.get("table_id"),
            schema_row.get("sjct_are_cls_nm"),
            code_value,
            code_name_value,
        ]
    )
    content = join_content_parts(
        [
            "용어구분: 표준코드",
            "용어명: {}".format(row.get("word_lgcl_nm")) if row.get("word_lgcl_nm") else None,
            "물리명: {}".format(row.get("word_phys_nm")) if row.get("word_phys_nm") else None,
            "영문명: {}".format(row.get("word_eng_nm_cntt")) if row.get("word_eng_nm_cntt") else None,
            "설명: {}".format(row.get("word_hngl_cntt")) if row.get("word_hngl_cntt") else None,
            "데이터타입: {}".format(data_type_text) if data_type_text else None,
            "테이블논리명: {}".format(schema_row.get("tbl_lgcl_nm")) if schema_row.get("tbl_lgcl_nm") else None,
            "테이블ID: {}".format(schema_row.get("table_id")) if schema_row.get("table_id") else None,
            "주제영역분류: {}".format(schema_row.get("sjct_are_cls_nm")) if schema_row.get("sjct_are_cls_nm") else None,
            "코드값: {}".format(code_value),
            "코드명: {}".format(code_name_value) if code_name_value else None,
            "문서유형: 코드",
        ]
    )

    metadata = build_metadata(
        row=row,
        sjct_are_cls_nm=schema_row.get("sjct_are_cls_nm"),
        document_type="코드",
        search_text=search_text,
        content=content,
    )
    add_optional_metadata(metadata, "tbl_lgcl_nm", schema_row.get("tbl_lgcl_nm"))
    add_optional_metadata(metadata, "table_id", schema_row.get("table_id"))
    add_optional_metadata(metadata, "samp_data_cntt", schema_row.get("samp_data_cntt"))
    metadata[row["word_phys_nm"]] = code_value
    if code_name_key is None:
        add_optional_metadata(metadata, "code_value", code_name_value)
    else:
        add_optional_metadata(metadata, code_name_key, code_name_value)
    return metadata


def build_schema_lookup_sql(word_phys_nm: str) -> str:
    return """
SELECT
    NULLIF(TRIM(REGEXP_REPLACE(CAST(tbl_lgcl_nm AS VARCHAR(500)), ' +', ' ')), '') AS tbl_lgcl_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(sch_nm AS VARCHAR(500)), ' +', ' ')), '') AS sch_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(tbl_phys_nm AS VARCHAR(500)), ' +', ' ')), '') AS tbl_phys_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(sjct_are_cls_nm AS VARCHAR(500)), ' +', ' ')), '') AS sjct_are_cls_nm,
    NULLIF(TRIM(REGEXP_REPLACE(CAST(samp_data_cntt AS VARCHAR(4000)), ' +', ' ')), '') AS samp_data_cntt
FROM skm_dev.co_anly_pltf_t2s_schema_m
WHERE NULLIF(TRIM(REGEXP_REPLACE(CAST(col_phys_nm AS VARCHAR(500)), ' +', ' ')), '') = {word_phys_nm}
ORDER BY
    COALESCE(tbl_lgcl_nm, ''),
    COALESCE(sch_nm, ''),
    COALESCE(tbl_phys_nm, '')
""".format(
        word_phys_nm=to_sql_literal(word_phys_nm),
    )


def fetch_schema_rows(
    con: Any,
    word_phys_nm: Optional[str],
    cache: Dict[str, SchemaLookupResult],
    stats: BuildStats,
) -> SchemaLookupResult:
    if is_blank(word_phys_nm):
        return SchemaLookupResult(rows=[], miss_reason="word_phys_nm 값이 비어 있습니다.")

    cache_key = word_phys_nm or ""
    if cache_key in cache:
        return cache[cache_key]

    stats.schema_query_count += 1

    try:
        schema_df = wr.redshift.read_sql_query(sql=build_schema_lookup_sql(cache_key), con=con)
    except Exception as exc:
        print(" -> schema 조회 실패 [col_phys_nm={}]: {}".format(cache_key, exc))
        cache[cache_key] = SchemaLookupResult(
            rows=[],
            miss_reason="schema 조회 실패: {}".format(exc),
        )
        return cache[cache_key]

    schema_rows = []  # type: List[Dict[str, Optional[str]]]
    for schema_row in schema_df.to_dict(orient="records"):
        schema_rows.append(normalize_schema_row(schema_row))

    if len(schema_rows) == 0:
        print(" -> schema 조회 0건 [col_phys_nm={}]".format(cache_key))
        cache[cache_key] = SchemaLookupResult(
            rows=[],
            miss_reason="skm_dev.co_anly_pltf_t2s_schema_m.col_phys_nm exact match 0건",
        )
        return cache[cache_key]

    cache[cache_key] = SchemaLookupResult(rows=schema_rows)
    return cache[cache_key]


def build_lookup_spec(row: Dict[str, Any]) -> Tuple[Optional[LookupSpec], Optional[str]]:
    schema_name = row.get("cd_sch_nm")
    table_name = row.get("cd_tbl_phys_nm")
    code_column_name = row.get("cd_col_phys_nm")
    code_name_column_name = row.get("cd_nm_col_phys_nm")
    code_group_id = row.get("cd_grp_id")
    use_system_name = row.get("use_sys_nm")

    identifier_fields = [
        ("word_phys_nm", row.get("word_phys_nm")),
        ("cd_sch_nm", schema_name),
        ("cd_tbl_phys_nm", table_name),
        ("cd_col_phys_nm", code_column_name),
        ("cd_nm_col_phys_nm", code_name_column_name),
    ]

    for field_name, field_value in identifier_fields:
        if not is_valid_identifier(field_value):
            return None, "{} 값이 없거나 식별자 형식이 아닙니다.".format(field_name)

    if not is_blank(code_group_id) and is_blank(use_system_name):
        return None, "cd_grp_id가 있는데 use_sys_nm이 비어 있습니다."

    return (
        LookupSpec(
            schema_name=schema_name,
            table_name=table_name,
            code_column_name=code_column_name,
            code_name_column_name=code_name_column_name,
            code_group_id=code_group_id,
            use_system_name=use_system_name,
        ),
        None,
    )


def build_lookup_sql(spec: LookupSpec) -> str:
    where_clause = ""
    if not is_blank(spec.code_group_id):
        where_clause = "\nWHERE cd_grp_id = {} AND use_sys_nm = {}".format(
            to_sql_literal(spec.code_group_id or ""),
            to_sql_literal(spec.use_system_name or ""),
        )

    return """
SELECT
    {code_column_name} AS lookup_code_value,
    {code_name_column_name} AS lookup_code_name
FROM {schema_name}.{table_name}{where_clause}
""".format(
        code_column_name=spec.code_column_name,
        code_name_column_name=spec.code_name_column_name,
        schema_name=spec.schema_name,
        table_name=spec.table_name,
        where_clause=where_clause,
    )


def fetch_lookup_rows(
    con: Any,
    spec: LookupSpec,
    cache: Dict[LookupSpec, List[Dict[str, Optional[str]]]],
    stats: BuildStats,
) -> List[Dict[str, Optional[str]]]:
    if spec in cache:
        return cache[spec]

    lookup_sql = build_lookup_sql(spec)
    stats.lookup_query_count += 1

    try:
        lookup_df = wr.redshift.read_sql_query(sql=lookup_sql, con=con)
    except Exception as exc:
        print(
            " -> 코드 조회 실패 [{}.{} / {} / {}]: {}".format(
                spec.schema_name,
                spec.table_name,
                spec.code_column_name,
                spec.code_name_column_name,
                exc,
            )
        )
        cache[spec] = []
        return []

    lookup_rows = []
    for lookup_row in lookup_df.to_dict(orient="records"):
        code_value = as_nullable_string(lookup_row.get("lookup_code_value"))
        if code_value is None:
            continue

        lookup_rows.append(
            {
                "lookup_code_value": code_value,
                "lookup_code_name": as_nullable_string(lookup_row.get("lookup_code_name")),
            }
        )

    if len(lookup_rows) > stats.max_lookup_row_count:
        stats.max_lookup_row_count = len(lookup_rows)

    cache[spec] = lookup_rows
    return lookup_rows


def build_column_probe_sql(schema_name: str, table_name: str) -> str:
    return """
SELECT DISTINCT
    UPPER(column_name) AS column_name
FROM information_schema.columns
WHERE LOWER(table_schema) = LOWER({schema_name})
  AND LOWER(table_name) = LOWER({table_name})
ORDER BY UPPER(column_name)
""".format(
        schema_name=to_sql_literal(schema_name),
        table_name=to_sql_literal(table_name),
    )


def build_name_column_candidates(word_phys_nm: Optional[str]) -> List[str]:
    if is_blank(word_phys_nm):
        return []

    normalized_word_phys_nm = (word_phys_nm or "").upper()
    candidates = []

    if normalized_word_phys_nm.endswith("_CD"):
        candidates.append("{}_NM".format(normalized_word_phys_nm[:-3]))

    fallback_candidate = "{}_NM".format(normalized_word_phys_nm)
    if fallback_candidate not in candidates:
        candidates.append(fallback_candidate)

    return candidates


def resolve_code_name_metadata_key(
    con: Any,
    schema_row: Dict[str, Any],
    word_phys_nm: Optional[str],
    cache: Dict[Tuple[str, str], List[str]],
    stats: BuildStats,
) -> Tuple[Optional[str], Optional[str], bool]:
    schema_name = schema_row.get("sch_nm")
    table_name = schema_row.get("tbl_phys_nm")
    table_id = schema_row.get("table_id") or "UNKNOWN"
    normalized_word_phys_nm = (word_phys_nm or "").upper()
    candidates = build_name_column_candidates(word_phys_nm)

    if not is_valid_identifier(schema_name):
        return None, "schema table의 sch_nm 값이 없거나 식별자 형식이 아닙니다. [table_id={}]".format(
            table_id
        ), False
    if not is_valid_identifier(table_name):
        return None, "schema table의 tbl_phys_nm 값이 없거나 식별자 형식이 아닙니다. [table_id={}]".format(
            table_id
        ), False
    if is_blank(word_phys_nm):
        return None, "word_phys_nm 값이 비어 있어 코드 칼럼 존재 여부를 확인할 수 없습니다. [table_id={}]".format(
            table_id
        ), False

    cache_key = (schema_name, table_name)
    if cache_key not in cache:
        stats.column_probe_count += 1

        try:
            probe_df = wr.redshift.read_sql_query(sql=build_column_probe_sql(schema_name, table_name), con=con)
        except Exception as exc:
            return None, "대상 테이블 컬럼 조회 실패 [table_id={}]: {}".format(table_id, exc), False

        cache[cache_key] = [
            as_nullable_string(column_row.get("column_name"))
            for column_row in probe_df.to_dict(orient="records")
            if as_nullable_string(column_row.get("column_name")) is not None
        ]

    available_columns = cache.get(cache_key, [])
    if normalized_word_phys_nm not in available_columns:
        return None, "코드 칼럼이 대상 테이블에 없습니다. [table_id={} / code_column={} / available_columns_count={}]".format(
            table_id,
            normalized_word_phys_nm,
            len(available_columns),
        ), False

    for candidate in candidates:
        if candidate in available_columns:
            return candidate, None, False

    return None, "명칭 컬럼 후보를 찾지 못했습니다. [table_id={} / candidates={} / available_columns_count={}]".format(
        table_id,
        ", ".join(candidates) if len(candidates) > 0 else "NONE",
        len(available_columns),
    ), True


def iter_row_metadatas(
    row: Dict[str, Any],
    con: Any,
    caches: LookupCaches,
    stats: BuildStats,
) -> Iterator[Dict[str, Any]]:
    if row.get("word_dvs_nm") == "비즈":
        stats.biz_count += 1
        yield build_biz_metadata(row)
        return

    schema_lookup = fetch_schema_rows(
        con=con,
        word_phys_nm=row.get("word_phys_nm"),
        cache=caches.schema_cache,
        stats=stats,
    )
    schema_rows = schema_lookup.rows
    if len(schema_rows) == 0:
        stats.schema_unmatched_count += 1
        print(
            " -> schema 미매칭 skip [word_lgcl_nm={} / word_phys_nm={}]: {}".format(
                row.get("word_lgcl_nm") or "UNKNOWN",
                row.get("word_phys_nm") or "UNKNOWN",
                schema_lookup.miss_reason or "schema row 0건",
            )
        )
        return

    if is_blank(row.get("cd_type_nm")):
        for schema_row in schema_rows:
            stats.standard_term_count += 1
            yield build_standard_metadata(row=row, schema_row=schema_row)
        return

    if is_blank(row.get("cd_grp_id")):
        for schema_row in schema_rows:
            stats.standard_term_count += 1
            stats.standard_no_group_count += 1
            yield build_standard_metadata(row=row, schema_row=schema_row)
        return

    spec, reason = build_lookup_spec(row)
    if spec is None:
        for schema_row in schema_rows:
            stats.standard_term_count += 1
            stats.code_fallback_count += 1
            yield build_standard_metadata(row=row, schema_row=schema_row)
        print(
            " -> 코드 적재형 fallback [word_phys_nm={}]: {}".format(
                row.get("word_phys_nm") or row.get("word_lgcl_nm") or "UNKNOWN",
                reason,
            )
        )
        return

    lookup_rows = fetch_lookup_rows(con=con, spec=spec, cache=caches.lookup_cache, stats=stats)
    if len(lookup_rows) == 0:
        for schema_row in schema_rows:
            stats.standard_term_count += 1
            stats.code_fallback_count += 1
            yield build_standard_metadata(row=row, schema_row=schema_row)
        print(
            " -> 코드 조회 0건 fallback [{}.{} / {}]".format(
                spec.schema_name,
                spec.table_name,
                row.get("word_phys_nm") or row.get("word_lgcl_nm") or "UNKNOWN",
            )
        )
        return

    for schema_row in schema_rows:
        code_name_key, code_name_reason, use_code_value_metadata = resolve_code_name_metadata_key(
            con=con,
            schema_row=schema_row,
            word_phys_nm=row.get("word_phys_nm"),
            cache=caches.column_cache,
            stats=stats,
        )
        if code_name_key is None and not use_code_value_metadata:
            stats.standard_term_count += 1
            stats.code_fallback_count += 1
            print(
                " -> 코드 문서 fallback [table_id={} / word_phys_nm={}]: {}".format(
                    schema_row.get("table_id") or "UNKNOWN",
                    row.get("word_phys_nm") or "UNKNOWN",
                    code_name_reason,
                )
            )
            yield build_standard_metadata(row=row, schema_row=schema_row)
            continue

        if use_code_value_metadata:
            print(
                " -> 명칭 컬럼 미탐색, code_value로 코드명 적재 [table_id={} / word_phys_nm={}]: {}".format(
                    schema_row.get("table_id") or "UNKNOWN",
                    row.get("word_phys_nm") or "UNKNOWN",
                    code_name_reason,
                )
            )

        for lookup_row in lookup_rows:
            stats.standard_code_count += 1
            if use_code_value_metadata:
                stats.code_value_metadata_count += 1
            yield build_standard_code_metadata(
                row=row,
                schema_row=schema_row,
                code_name_key=code_name_key,
                code_value=lookup_row.get("lookup_code_value") or "",
                code_name_value=lookup_row.get("lookup_code_name"),
            )


def ingest_row_metadatas(
    client: SchemaIngester,
    row_metadatas: List[Dict[str, Any]],
    batch_size: int,
    stats: BuildStats,
) -> None:
    start_index = 0
    while start_index < len(row_metadatas):
        batch = row_metadatas[start_index : start_index + batch_size]
        client.ingest_words(batch)
        stats.flush_count += 1
        start_index += batch_size


def main() -> None:
    config = SchemaIngestConfig()
    started_at = time.perf_counter()
    source_con = None  # type: Optional[Any]
    lookup_con = None  # type: Optional[Any]
    try:
        source_con = wr.redshift.connect(connection=config.glue_redshift_connection_name)
        lookup_con = wr.redshift.connect(connection=config.glue_redshift_connection_name)
        print(" -> redshift connection: {}".format(config.glue_redshift_connection_name))
    except Exception as exc:
        print(" -> redshift 접속 실패로 적재 중단: {}".format(exc))
        close_connection(source_con)
        close_connection(lookup_con)
        raise

    try:
        client = SchemaIngester(config)
        caches = LookupCaches()
        stats = BuildStats()

        print(" -> 컬렉션: {}".format(config.word_collection_name))
        print(" -> 적재 대상: 비즈 + 표준")
        print(" -> 적재 기준: source row 완료 단위")
        print(
            " -> batch_size: {} / source_fetch_size: {}".format(
                config.batch_size,
                config.source_fetch_size,
            )
        )

        for row in iter_source_rows(con=source_con, fetch_size=config.source_fetch_size):
            stats.source_row_count += 1
            row_metadatas = list(
                iter_row_metadatas(
                    row=row,
                    con=lookup_con,
                    caches=caches,
                    stats=stats,
                )
            )
            row_generated_doc_count = len(row_metadatas)

            if row_generated_doc_count > 0:
                ingest_row_metadatas(
                    client=client,
                    row_metadatas=row_metadatas,
                    batch_size=config.batch_size,
                    stats=stats,
                )

            stats.generated_doc_count += row_generated_doc_count
            stats.completed_source_row_count += 1
            if row_generated_doc_count == 0:
                stats.zero_doc_source_row_count += 1

        elapsed_seconds = time.perf_counter() - started_at
        print(" -> 처리한 source row 수: {}건".format(stats.completed_source_row_count))
        print(" -> 0건 source row 수: {}건".format(stats.zero_doc_source_row_count))
        print(" -> 총 생성 문서 수: {}건".format(stats.generated_doc_count))
        print(
            " -> biz_count: {} / standard_term_count: {} / standard_code_count: {} / code_value_metadata_count: {} / standard_no_group_count: {}".format(
                stats.biz_count,
                stats.standard_term_count,
                stats.standard_code_count,
                stats.code_value_metadata_count,
                stats.standard_no_group_count,
            )
        )
        print(
            " -> schema_unmatched_count: {} / code_fallback_count: {} / schema_query_count: {} / lookup_query_count: {} / column_probe_count: {}".format(
                stats.schema_unmatched_count,
                stats.code_fallback_count,
                stats.schema_query_count,
                stats.lookup_query_count,
                stats.column_probe_count,
            )
        )
        print(" -> max_lookup_row_count: {}".format(stats.max_lookup_row_count))
        print(
            " -> flush_count: {} / batch_size: {} / source_fetch_size: {}".format(
                stats.flush_count,
                config.batch_size,
                config.source_fetch_size,
            )
        )
        print(" -> elapsed_seconds: {:.2f}".format(elapsed_seconds))
        print(" -> elapsed_minutes: {:.2f}".format(elapsed_seconds / 60))
    finally:
        close_connection(source_con)
        close_connection(lookup_con)


if __name__ == "__main__":
    main()
