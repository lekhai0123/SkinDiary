"""Change one local admin password without placing it in shell history/logs."""
import os
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from admin_store import AdminStore,password_hash


def change_password(store,username,password):
    if not isinstance(username,str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,64}',username):
        raise ValueError('Tên tài khoản admin không hợp lệ.')
    if not isinstance(password,str) or not 16<=len(password)<=1024:
        raise ValueError('Mật khẩu cần dài từ 16 đến 1024 ký tự.')
    with store.connect() as db:
        row=db.execute('SELECT ten_dang_nhap FROM quan_tri_vien WHERE ten_dang_nhap=%s FOR UPDATE',(username,)).fetchone()
        if not row:
            raise ValueError('Không tìm thấy tài khoản admin.')
        db.execute('UPDATE quan_tri_vien SET bam_mat_khau=%s WHERE ten_dang_nhap=%s',(password_hash(password),username))
        revoked=db.execute('DELETE FROM phien_quan_tri WHERE ten_dang_nhap=%s',(username,)).rowcount
        store.audit(db,username,'doi_mat_khau_admin',None,{'sessions_revoked':revoked})
    return revoked


def retire_access_file(path):
    """Delete the one-time plaintext bootstrap credential after rotation."""
    try:
        Path(path).unlink(missing_ok=True)
        return True
    except OSError:
        return False


if __name__=='__main__':
    from getpass import getpass
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    store=AdminStore(os.environ['DATABASE_URL'])
    username=input('Admin username: ').strip()
    password=getpass('New password (min 16 characters): ')
    confirm=getpass('Confirm new password: ')
    if password!=confirm:
        raise SystemExit('Passwords do not match; no change made.')
    try:
        revoked=change_password(store,username,password)
    except ValueError as exc:
        raise SystemExit(str(exc))
    retired=retire_access_file(ROOT/'infra/runtime/admin-access.txt')
    print(f'Admin password changed. Revoked {revoked} existing session(s).')
    if not retired:
        print('The old local bootstrap credential file could not be removed; delete it manually.')
