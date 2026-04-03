-- insert
INSERT INTO skm_dev.co_anly_pltf_t2s_word_m (
    word_dvs_nm,
    word_phys_nm,
    word_hngl_cntt,
    word_lgcl_nm,
    word_srch_cndt_cntt,
    data_type_nm,
    data_type_size,
    use_yn,
    anly_pltf_rgsr_id,
    anly_pltf_uppr_id,
    rgst_dtm,
    upd_dtm
)
WITH schema_dedup AS (
    SELECT
        s.col_phys_nm,
        s.col_lgcl_nm,
        s.col_dscr_cntt,
        s.samp_data_cntt,
        s.data_type_nm,
        s.data_type_size,
        s.anly_pltf_rgsr_id,
        s.anly_pltf_uppr_id,
        ROW_NUMBER() OVER (
            PARTITION BY s.col_lgcl_nm
            ORDER BY s.col_phys_nm
        ) AS rn
    FROM skm_dev.co_anly_pltf_t2s_schema_m s
    WHERE s.col_lgcl_nm IS NOT NULL
      AND s.sjct_are_nm IS NOT NULL
)
SELECT
    '표준'                                   AS word_dvs_nm,
    col_phys_nm                              AS word_phys_nm,
    col_dscr_cntt                            AS word_hngl_cntt,
    col_lgcl_nm                              AS word_lgcl_nm,
    samp_data_cntt                           AS word_srch_cndt_cntt,
    data_type_nm,
    data_type_size,
    'Y'                                      AS use_yn,
    anly_pltf_rgsr_id,
    anly_pltf_uppr_id,
    ('now'::text)::timestamp with time zone  AS rgst_dtm,
    ('now'::text)::timestamp with time zone  AS upd_dtm
FROM schema_dedup
WHERE rn = 1;

-- 검증용 SQL

WITH schema_dedup AS (
    SELECT
        s.col_phys_nm,
        s.col_lgcl_nm,
        s.col_dscr_cntt,
        s.samp_data_cntt,
        s.data_type_nm,
        s.data_type_size,
        s.anly_pltf_rgsr_id,
        s.anly_pltf_uppr_id,
        ROW_NUMBER() OVER (
            PARTITION BY s.col_lgcl_nm
            ORDER BY s.col_phys_nm
        ) AS rn
    FROM skm_dev.co_anly_pltf_t2s_schema_m s
    WHERE s.col_lgcl_nm IS NOT NULL
      AND s.sjct_are_nm IS NOT NULL
)
SELECT
    '표준'                                   AS word_dvs_nm,
    col_phys_nm                              AS word_phys_nm,
    col_dscr_cntt                            AS word_hngl_cntt,
    col_lgcl_nm                              AS word_lgcl_nm,
    samp_data_cntt                           AS word_srch_cndt_cntt,
    data_type_nm,
    data_type_size,
    'Y'                                      AS use_yn,
    anly_pltf_rgsr_id,
    anly_pltf_uppr_id,
    ('now'::text)::timestamp with time zone  AS rgst_dtm,
    ('now'::text)::timestamp with time zone  AS upd_dtm
FROM schema_dedup
WHERE rn = 1;

