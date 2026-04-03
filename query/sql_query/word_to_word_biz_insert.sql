-- INSERT문
-- A테이블에서 word_dvs_nm = '비즈' 인 행을 골라 B테이블에 넣되, rgst_dtm, upd_dtm만 CURRENT_TIMESTAMP로 치환합니다.
INSERT INTO skm_dev.co_anly_pltf_t2s_word_m (
    word_dvs_nm,
    word_lgcl_nm,
    word_phys_nm,
    word_eng_cntt,
    word_hngl_cntt,
    data_type_nm,
    data_type_size,
    word_srch_cndt_cntt,
    smn_word_nm,
    cd_type_nm,
    cd_sch_nm,
    cd_tbl_phys_nm,
    cd_tbl_lgcl_nm,
    cd_col_phys_nm,
    cd_nm_col_phys_nm,
    cd_grp_id,
    use_sys_nm,
    use_yn,
    anly_pltf_rgsr_id,
    rgst_dtm,
    anly_pltf_upper_id,
    upd_dtm
)
SELECT
    word_dvs_nm,
    word_lgcl_nm,
    word_phys_nm,
    word_eng_cntt,
    word_hngl_cntt,
    data_type_nm,
    data_type_size,
    word_srch_cndt_cntt,
    smn_word_nm,
    cd_type_nm,
    cd_sch_nm,
    cd_tbl_phys_nm,
    cd_tbl_lgcl_nm,
    cd_col_phys_nm,
    cd_nm_col_phys_nm,
    cd_grp_id,
    use_sys_nm,
    use_yn,
    anly_pltf_rgsr_id,
    CURRENT_TIMESTAMP,
    anly_pltf_upper_id,
    CURRENT_TIMESTAMP
FROM skm_dev.mbm_co_anly_pltf_t2s_word_m
WHERE word_dvs_nm = '비즈';

-- 건수확인용 SQL
SELECT COUNT(*)
FROM skm_dev.mbm_co_anly_pltf_t2s_word_m
WHERE word_dvs_nm = '비즈';