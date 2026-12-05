"""Create the first local admin once; credentials never printed to terminal."""
import os
import secrets
from dotenv import load_dotenv
from admin_store import AdminStore,ROOT,password_hash

if __name__=='__main__':
    load_dotenv(ROOT/'.env')
    store = AdminStore(os.environ['DATABASE_URL']); store.initialize()
    access = ROOT/'infra/runtime/admin-access.txt'
    with store.connect() as db:
        if not db.execute('SELECT 1 FROM quan_tri_vien LIMIT 1').fetchone():
            password = secrets.token_urlsafe(24)
            db.execute('INSERT INTO quan_tri_vien(ten_dang_nhap,bam_mat_khau) VALUES (%s,%s)',('admin',password_hash(password)))
            access.parent.mkdir(parents=True,exist_ok=True)
            access.write_text('URL: http://127.0.0.1:8767\nUsername: admin\nPassword: '+password+'\n',encoding='utf-8')
            print('Local administrator created. Credentials saved to ignored infra/runtime/admin-access.txt')
        else: print('Local administrator already exists; password unchanged.')
