-- INSERT문
-- B테이블에 이미 존재하는 row를, word_lgcl_nm 기준으로 찾아서 특정 컬럼값을 채워 넣는 작업
UPDATE skm_dev.co_anly_pltf_t2s_word_m AS b
SET
    cd_type_nm         = a.cd_type_nm,
    cd_sch_nm          = a.cd_sch_nm,
    cd_tbl_phys_nm     = a.cd_tbl_phys_nm,
    cd_tbl_lgcl_nm     = a.cd_tbl_lgcl_nm,
    cd_col_phys_nm     = a.cd_col_phys_nm,
    cd_nm_col_phys_nm  = a.cd_nm_col_phys_nm,
    cd_grp_id          = a.cd_grp_id,
    use_sys_nm         = a.use_sys_nm,
    upd_dtm            = CURRENT_TIMESTAMP
FROM skm_dev.mbm_co_anly_pltf_t2s_word_m AS a
WHERE b.word_lgcl_nm = a.word_lgcl_nm
  AND a.cd_type_nm IS NOT NULL
  AND TRIM(a.cd_type_nm) <> '';


-- 사전 검증용 SQL
-- 실행 전에 어떤 건이 매핑되는지 먼저 보고 싶으면 아래 조회를 써서 확인한다.
SELECT
    a.word_lgcl_nm,
    a.cd_type_nm        AS a_cd_type_nm,
    b.cd_type_nm        AS b_cd_type_nm,
    a.cd_sch_nm         AS a_cd_sch_nm,
    b.cd_sch_nm         AS b_cd_sch_nm,
    a.cd_tbl_phys_nm    AS a_cd_tbl_phys_nm,
    b.cd_tbl_phys_nm    AS b_cd_tbl_phys_nm,
    a.cd_tbl_lgcl_nm    AS a_cd_tbl_lgcl_nm,
    b.cd_tbl_lgcl_nm    AS b_cd_tbl_lgcl_nm,
    a.cd_col_phys_nm    AS a_cd_col_phys_nm,
    b.cd_col_phys_nm    AS b_cd_col_phys_nm,
    a.cd_nm_col_phys_nm AS a_cd_nm_col_phys_nm,
    b.cd_nm_col_phys_nm AS b_cd_nm_col_phys_nm,
    a.cd_grp_id         AS a_cd_grp_id,
    b.cd_grp_id         AS b_cd_grp_id,
    a.use_sys_nm        AS a_use_sys_nm,
    b.use_sys_nm        AS b_use_sys_nm
FROM skm_dev.mbm_co_anly_pltf_t2s_word_m a
JOIN skm_dev.co_anly_pltf_t2s_word_m b
  ON a.word_lgcl_nm = b.word_lgcl_nm
WHERE a.cd_type_nm IS NOT NULL
  AND TRIM(a.cd_type_nm) <> '';


-- 반영 후 동일성 검증 쿼리
-- mismatch_cnt = 0 이면, 이번에 복사하려는 컬럼들은 전부 동일하게 맞춰진 것
SELECT COUNT(*) AS mismatch_cnt
FROM skm_dev.mbm_co_anly_pltf_t2s_word_m a
JOIN skm_dev.co_anly_pltf_t2s_word_m b
  ON a.word_lgcl_nm = b.word_lgcl_nm
WHERE a.cd_type_nm IS NOT NULL
  AND TRIM(a.cd_type_nm) <> ''
  AND (
       COALESCE(a.cd_type_nm, '')        <> COALESCE(b.cd_type_nm, '')
    OR COALESCE(a.cd_sch_nm, '')         <> COALESCE(b.cd_sch_nm, '')
    OR COALESCE(a.cd_tbl_phys_nm, '')    <> COALESCE(b.cd_tbl_phys_nm, '')
    OR COALESCE(a.cd_tbl_lgcl_nm, '')    <> COALESCE(b.cd_tbl_lgcl_nm, '')
    OR COALESCE(a.cd_col_phys_nm, '')    <> COALESCE(b.cd_col_phys_nm, '')
    OR COALESCE(a.cd_nm_col_phys_nm, '') <> COALESCE(b.cd_nm_col_phys_nm, '')
    OR COALESCE(a.cd_grp_id, '')         <> COALESCE(b.cd_grp_id, '')
    OR COALESCE(a.use_sys_nm, '')        <> COALESCE(b.use_sys_nm, '')
  );