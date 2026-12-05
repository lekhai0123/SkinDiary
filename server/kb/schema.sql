CREATE TABLE IF NOT EXISTS benh (
    ma_benh TEXT CONSTRAINT khoa_chinh_benh PRIMARY KEY,
    ten_lop_nghien_cuu TEXT NOT NULL,
    ten_hien_thi TEXT NOT NULL,
    chi_so_lop_nghien_cuu INTEGER NOT NULL CHECK (chi_so_lop_nghien_cuu >= 0),
    anh_xa_da_xac_minh BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS nguon_tham_khao (
    ma_nguon CHAR(64) CONSTRAINT khoa_chinh_nguon PRIMARY KEY,
    duong_dan TEXT NOT NULL UNIQUE CHECK (duong_dan LIKE 'https://%'),
    don_vi_xuat_ban TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS phien_ban_kho_kien_thuc (
    ma_phien_ban TEXT CONSTRAINT khoa_chinh_phien_ban_kien_thuc PRIMARY KEY,
    ma_bam_nguon CHAR(64) NOT NULL,
    mo_hinh_nhung TEXT NOT NULL,
    phien_ban_mo_hinh_nhung TEXT NOT NULL,
    so_chieu INTEGER NOT NULL CHECK (so_chieu > 0),
    cau_hinh_chia_doan JSONB NOT NULL,
    da_kiem_tra BOOLEAN NOT NULL DEFAULT FALSE,
    nguong_truy_hoi DOUBLE PRECISION,
    ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (NOT da_kiem_tra OR (nguong_truy_hoi IS NOT NULL AND nguong_truy_hoi > 0))
);
CREATE TABLE IF NOT EXISTS tai_lieu (
    ma_tai_lieu TEXT NOT NULL,
    ma_phien_ban TEXT NOT NULL REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban),
    ma_benh TEXT REFERENCES benh(ma_benh),
    ma_nguon CHAR(64) NOT NULL REFERENCES nguon_tham_khao(ma_nguon),
    tieu_de TEXT NOT NULL,
    ngay_truy_cap DATE NOT NULL,
    loai_noi_dung TEXT NOT NULL,
    noi_dung JSONB NOT NULL,
    ma_bam_noi_dung CHAR(64) NOT NULL,
    CONSTRAINT khoa_chinh_tai_lieu PRIMARY KEY(ma_tai_lieu,ma_phien_ban)
);
CREATE TABLE IF NOT EXISTS doan_kien_thuc (
    ma_doan TEXT NOT NULL,
    ma_phien_ban TEXT NOT NULL,
    ma_tai_lieu TEXT NOT NULL,
    tieu_de TEXT NOT NULL,
    noi_dung TEXT NOT NULL CHECK (length(noi_dung) BETWEEN 1 AND 4000),
    loai_muc TEXT NOT NULL,
    chi_so_muc INTEGER NOT NULL,
    dau_van_ban INTEGER NOT NULL CHECK (dau_van_ban >= 0),
    cuoi_van_ban INTEGER NOT NULL,
    so_token INTEGER NOT NULL CHECK (so_token BETWEEN 1 AND 1024),
    da_duyet BOOLEAN NOT NULL DEFAULT FALSE,
    nguoi_duyet TEXT,
    ngay_duyet DATE,
    CONSTRAINT khoa_chinh_doan_kien_thuc PRIMARY KEY(ma_doan,ma_phien_ban),
    CONSTRAINT khoa_ngoai_tai_lieu FOREIGN KEY(ma_tai_lieu,ma_phien_ban) REFERENCES tai_lieu(ma_tai_lieu,ma_phien_ban),
    CHECK (cuoi_van_ban > dau_van_ban),
    CHECK (NOT da_duyet OR (nguoi_duyet IS NOT NULL AND length(trim(nguoi_duyet)) > 0 AND ngay_duyet IS NOT NULL))
);
-- RAG sources do not require a disease-library classification.
ALTER TABLE tai_lieu ALTER COLUMN ma_benh DROP NOT NULL;
-- Preserve short extracted content when the administrator selects all chunks.
ALTER TABLE doan_kien_thuc DROP CONSTRAINT IF EXISTS doan_kien_thuc_noi_dung_check;
ALTER TABLE doan_kien_thuc ADD CONSTRAINT doan_kien_thuc_noi_dung_check CHECK (length(noi_dung) BETWEEN 1 AND 4000);
