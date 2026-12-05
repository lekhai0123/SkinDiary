CREATE TABLE IF NOT EXISTS quan_tri_vien (
    ten_dang_nhap TEXT PRIMARY KEY,
    bam_mat_khau TEXT NOT NULL,
    dang_hoat_dong BOOLEAN NOT NULL DEFAULT TRUE,
    ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS phien_quan_tri (
    bam_phien CHAR(64) PRIMARY KEY,
    ten_dang_nhap TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ma_chong_gia_mao TEXT NOT NULL,
    het_han TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tac_vu_nhap_tai_lieu (
    ma_tac_vu UUID PRIMARY KEY,
    ten_tap_tin TEXT NOT NULL,
    ma_bam_pdf CHAR(64) NOT NULL,
    thong_tin_nguon JSONB NOT NULL,
    che_do_ocr TEXT NOT NULL CHECK (che_do_ocr IN ('auto','off','force')),
    trang_thai TEXT NOT NULL DEFAULT 'cho_xu_ly'
        CHECK (trang_thai IN ('cho_xu_ly','dang_xu_ly','cho_duyet','can_kiem_tra','loi','da_duyet','tu_choi')),
    ket_qua JSONB,
    ma_bam_ket_qua CHAR(64),
    thong_bao_loi TEXT,
    nguoi_tao TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now(),
    bat_dau TIMESTAMPTZ,
    ket_thuc TIMESTAMPTZ,
    ma_phien_ban TEXT REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban)
);
CREATE INDEX IF NOT EXISTS hang_doi_nhap_tai_lieu ON tac_vu_nhap_tai_lieu(trang_thai,ngay_tao);
CREATE TABLE IF NOT EXISTS chinh_sua_doan_nhap (
    ma_tac_vu UUID NOT NULL REFERENCES tac_vu_nhap_tai_lieu(ma_tac_vu),
    ma_bam_ket_qua CHAR(64) NOT NULL,
    chi_so_doan INTEGER NOT NULL CHECK(chi_so_doan>=0),
    noi_dung_goc TEXT NOT NULL,
    noi_dung_sua TEXT NOT NULL CHECK(length(noi_dung_sua) BETWEEN 1 AND 4000),
    so_token INTEGER NOT NULL CHECK(so_token BETWEEN 1 AND 1024),
    ly_do TEXT NOT NULL,
    nguoi_sua TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_sua TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY(ma_tac_vu,ma_bam_ket_qua,chi_so_doan)
);
CREATE TABLE IF NOT EXISTS quyet_dinh_trang_nhap (
    ma_tac_vu UUID NOT NULL REFERENCES tac_vu_nhap_tai_lieu(ma_tac_vu),
    ma_bam_ket_qua CHAR(64) NOT NULL,
    so_trang INTEGER NOT NULL CHECK(so_trang>0),
    hanh_dong TEXT NOT NULL CHECK(hanh_dong IN ('loai','bo_sung','trich_lai')),
    ly_do TEXT NOT NULL,
    noi_dung JSONB,
    nguoi_xu_ly TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_xu_ly TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY(ma_tac_vu,ma_bam_ket_qua,so_trang)
);
CREATE TABLE IF NOT EXISTS tac_vu_phuc_hoi_trang (
    ma_tac_vu_trang UUID PRIMARY KEY,
    ma_tac_vu UUID NOT NULL REFERENCES tac_vu_nhap_tai_lieu(ma_tac_vu),
    ma_bam_ket_qua CHAR(64) NOT NULL,
    so_trang INTEGER NOT NULL CHECK(so_trang>0),
    loai TEXT NOT NULL CHECK(loai IN ('nhap_tay','trich_lai')),
    che_do TEXT NOT NULL CHECK(che_do IN ('auto','off','force')),
    van_ban TEXT,
    ly_do TEXT NOT NULL,
    trang_thai TEXT NOT NULL DEFAULT 'cho_xu_ly' CHECK(trang_thai IN ('cho_xu_ly','dang_xu_ly','san_sang','loi')),
    ket_qua JSONB,
    thong_bao_loi TEXT,
    nguoi_tao TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS lua_chon_doan_nhap (
    ma_tac_vu UUID NOT NULL REFERENCES tac_vu_nhap_tai_lieu(ma_tac_vu),
    ma_bam_ket_qua CHAR(64) NOT NULL,
    lua_chon JSONB NOT NULL,
    PRIMARY KEY(ma_tac_vu,ma_bam_ket_qua)
);
CREATE TABLE IF NOT EXISTS nhat_ky_quan_tri (
    ma_su_kien BIGSERIAL PRIMARY KEY,
    nguoi_thuc_hien TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    hanh_dong TEXT NOT NULL,
    ma_tac_vu UUID REFERENCES tac_vu_nhap_tai_lieu(ma_tac_vu),
    chi_tiet JSONB NOT NULL,
    ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE doan_kien_thuc ADD COLUMN IF NOT EXISTS vi_tri_nguon JSONB;
CREATE TABLE IF NOT EXISTS kiem_dinh_kien_thuc (
    ma_phien_ban TEXT PRIMARY KEY REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban),
    ma_bam_kb CHAR(64) NOT NULL,
    bo_cau_hoi JSONB NOT NULL,
    bao_cao JSONB NOT NULL,
    noi_dung_kb TEXT NOT NULL,
    nguoi_kiem_tra TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_kiem_tra TIMESTAMPTZ NOT NULL DEFAULT now(),
    nguoi_xac_nhan TEXT REFERENCES quan_tri_vien(ten_dang_nhap),
    ghi_nhan_doi_chieu TEXT,
    ngay_xac_nhan TIMESTAMPTZ,
    da_thu_hoi BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS kho_kien_thuc_dang_dung (
    ma_kho TEXT PRIMARY KEY CHECK (ma_kho='chinh'),
    ma_phien_ban TEXT REFERENCES kiem_dinh_kien_thuc(ma_phien_ban),
    ten_collection TEXT,
    lan_cap_nhat BIGINT NOT NULL DEFAULT 0,
    ngay_cap_nhat TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO kho_kien_thuc_dang_dung(ma_kho) VALUES ('chinh') ON CONFLICT DO NOTHING;
ALTER TABLE kiem_dinh_kien_thuc ADD COLUMN IF NOT EXISTS bao_cao_cau_tra_loi JSONB;
ALTER TABLE phien_ban_kho_kien_thuc ADD COLUMN IF NOT EXISTS da_thu_hoi BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS ban_phat_hanh_kien_thuc (
    ma_phien_ban TEXT PRIMARY KEY REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban),
    ten_ban_phat_hanh TEXT NOT NULL CHECK (length(trim(ten_ban_phat_hanh)) BETWEEN 3 AND 200),
    nguoi_tao TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_tao TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tai_lieu_trong_ban_phat_hanh (
    ma_ban_phat_hanh TEXT NOT NULL REFERENCES ban_phat_hanh_kien_thuc(ma_phien_ban),
    ma_phien_ban_tai_lieu TEXT NOT NULL REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban),
    ma_bam_kb CHAR(64) NOT NULL,
    PRIMARY KEY(ma_ban_phat_hanh,ma_phien_ban_tai_lieu),
    CHECK (ma_ban_phat_hanh<>ma_phien_ban_tai_lieu)
);
UPDATE phien_ban_kho_kien_thuc v SET da_thu_hoi=TRUE FROM kiem_dinh_kien_thuc k
WHERE v.ma_phien_ban=k.ma_phien_ban AND k.da_thu_hoi AND NOT v.da_thu_hoi;
ALTER TABLE chinh_sua_doan_nhap DROP CONSTRAINT IF EXISTS chinh_sua_doan_nhap_noi_dung_sua_check;
ALTER TABLE chinh_sua_doan_nhap ADD CONSTRAINT chinh_sua_doan_nhap_noi_dung_sua_check CHECK(length(noi_dung_sua) BETWEEN 1 AND 4000);
CREATE TABLE IF NOT EXISTS bo_cau_hoi_nhap (
    ma_phien_ban TEXT PRIMARY KEY REFERENCES phien_ban_kho_kien_thuc(ma_phien_ban),
    ma_bam_kb CHAR(64) NOT NULL,
    noi_dung JSONB NOT NULL DEFAULT '{"calibration":[],"evaluation":[]}',
    trang_thai TEXT NOT NULL DEFAULT 'san_sang' CHECK(trang_thai IN ('san_sang','dang_tao','loi')),
    tien_do INTEGER NOT NULL DEFAULT 0,
    thong_bao_loi TEXT,
    nguoi_tao TEXT NOT NULL REFERENCES quan_tri_vien(ten_dang_nhap),
    ngay_cap_nhat TIMESTAMPTZ NOT NULL DEFAULT now()
);
