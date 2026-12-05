CREATE TABLE IF NOT EXISTS xac_nhan_quyen_tai_lieu (
    ma_phien_ban TEXT PRIMARY KEY REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban),
    ma_bam_kb CHAR(64) NOT NULL CHECK (ma_bam_kb ~ '^[0-9a-f]{64}$'),
    ma_bam_nguon CHAR(64) NOT NULL CHECK (ma_bam_nguon ~ '^[0-9a-f]{64}$'),
    cho_phep_luu_pdf BOOLEAN NOT NULL CHECK (cho_phep_luu_pdf),
    cho_phep_trich_xuat_va_chia_chunk BOOLEAN NOT NULL CHECK (cho_phep_trich_xuat_va_chia_chunk),
    cho_phep_vector_hoa BOOLEAN NOT NULL CHECK (cho_phep_vector_hoa),
    cho_phep_trich_dan_trong_ung_dung BOOLEAN NOT NULL CHECK (cho_phep_trich_dan_trong_ung_dung),
    can_cu TEXT NOT NULL CHECK (length(trim(can_cu)) BETWEEN 30 AND 4000),
    nguoi_xac_nhan TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_xac_nhan TIMESTAMPTZ NOT NULL DEFAULT now()
);
