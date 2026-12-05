"""Transactional, repeatable rename of the original journal schema."""
def _scalar(row):
    return next(iter(row.values())) if isinstance(row,dict) else row[0]

def chuyen_doi_ten(connection):
    connection.execute('SELECT pg_advisory_xact_lock(54329003)')
    for cu, moi in [('journal_owners','thiet_bi'),('journal_observations','lan_ghi_nhan')]:
        ton_tai_cu=_scalar(connection.execute('SELECT to_regclass(%s)',(cu,)).fetchone())
        ton_tai_moi=_scalar(connection.execute('SELECT to_regclass(%s)',(moi,)).fetchone())
        if ton_tai_cu and ton_tai_moi:
            raise RuntimeError(f'Both {cu} and {moi} exist; migration needs inspection.')
        if ton_tai_cu:
            # Identifiers are fixed source constants, never request input.
            connection.execute(f'ALTER TABLE {cu} RENAME TO {moi}')
    for bang, cu, moi in [
        ('thiet_bi','token_hash','ma_thiet_bi'),
        ('thiet_bi','created_at','ngay_tao'),
        ('lan_ghi_nhan','owner_hash','ma_thiet_bi'),
        ('lan_ghi_nhan','id','ma_ghi_nhan'),
        ('lan_ghi_nhan','ciphertext','du_lieu_ma_hoa'),
    ]:
        if connection.execute('SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s AND column_name=%s',(bang,cu)).fetchone():
            connection.execute(f'ALTER TABLE {bang} RENAME COLUMN {cu} TO {moi}')
    for bang, cu, moi in [
        ('thiet_bi','journal_owners_pkey','khoa_chinh_thiet_bi'),
        ('lan_ghi_nhan','journal_observations_pkey','khoa_chinh_lan_ghi_nhan'),
        ('lan_ghi_nhan','journal_observations_owner_hash_fkey','khoa_ngoai_thiet_bi'),
    ]:
        if connection.execute('SELECT 1 FROM pg_constraint WHERE conrelid=to_regclass(%s) AND conname=%s',(bang,cu)).fetchone():
            connection.execute(f'ALTER TABLE {bang} RENAME CONSTRAINT {cu} TO {moi}')
