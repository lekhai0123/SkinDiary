"""Multi-document engineering fixtures in isolated PostgreSQL schemas."""
import json
import io
import zipfile
import os
import pytest
from fastapi.testclient import TestClient
from kb_bundle import create_bundle
from kb_release import build_candidate
from kb_lifecycle import ActiveKnowledge, revoke
from test_admin import environment,login,upload,review_data,fixture_parser
from admin_worker import process_one
from admin_app import create_admin
from test_kb_lifecycle import fake_qa,fake_index,seed_preview,confirm

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires real PostgreSQL')


def document(env,index=0):
    store,client,runtime=env;headers=login(client);identifier=upload(client,headers)
    assert process_one(store,runtime,fixture_parser)
    job=client.get('/api/admin/jobs/'+identifier).json();data=review_data(job);data['choices'][0]['index']=index
    response=client.post('/api/admin/jobs/'+identifier+'/review',headers=headers,json=data)
    assert response.status_code==200,response.text
    return response.json()['version']


def test_bundle_preserves_original_ids_and_pages_without_carrying_qa(environment):
    store,_,_=environment;a=document(environment,0);b=document(environment,1)
    version=create_bundle(store,'Synthetic bundle',[b,a],'fixture')
    with store.connect() as db:
        body,manifest=build_candidate(db,version)
        sources=[json.loads(build_candidate(db,v)[0]) for v in (a,b)]
        chunks=[json.loads(line) for line in body.splitlines()]
        assert chunks==sorted(sources,key=lambda c:c['id'])
        assert manifest['chunk_count']==2 and len(manifest['members'])==2
        assert not manifest['qa_validated'] and manifest['retrieval_threshold'] is None
        assert db.execute('SELECT da_kiem_tra FROM phien_ban_kho_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()['da_kiem_tra'] is False
        assert not db.execute('SELECT 1 FROM kiem_dinh_kien_thuc WHERE ma_phien_ban=%s',(version,)).fetchone()
        assert all(c['pages'] and c['provenance']==s['provenance'] for c,s in zip(chunks,sorted(sources,key=lambda c:c['id'])))


def test_duplicate_members_and_nested_bundles_are_rejected(environment):
    store,_,_=environment;a=document(environment)
    with pytest.raises(ValueError): create_bundle(store,'Synthetic duplicate',[a,a],'fixture')
    first=create_bundle(store,'Synthetic first',[a],'fixture')
    with pytest.raises(ValueError): create_bundle(store,'Synthetic nested',[first],'fixture')
    with pytest.raises(ValueError): create_bundle(store,'Synthetic missing',['missing-version'],'fixture')
    with store.connect() as db: assert db.execute('SELECT count(*) AS n FROM ban_phat_hanh_kien_thuc').fetchone()['n']==1


def test_same_source_excerpt_reimport_cannot_bias_bundle(environment):
    store,_,_=environment;a=document(environment);b=document(environment)
    with pytest.raises(ValueError,match='trùng'): create_bundle(store,'Synthetic reimports',[a,b],'fixture')
    with store.connect() as db: assert db.execute('SELECT count(*) AS n FROM ban_phat_hanh_kien_thuc').fetchone()['n']==0


def test_changed_member_hash_invalidates_bundle(environment):
    store,_,_=environment;a=document(environment)
    version=create_bundle(store,'Synthetic immutable',[a],'fixture')
    with store.connect() as db:
        db.execute("UPDATE doan_kien_thuc SET tieu_de='Changed fixture title' WHERE ma_phien_ban=%s",(a,))
        with pytest.raises(ValueError,match='thay đổi'): build_candidate(db,version)


def test_api_bundle_export_and_invalid_source_are_atomic(environment):
    store,client,_=environment;a=document(environment);headers=login(client)
    assert client.post('/api/admin/bundles',headers={'Origin':headers['Origin']},json={'title':'Synthetic bundle','versions':[a]}).status_code==403
    response=client.post('/api/admin/bundles',headers=headers,json={'title':'Synthetic named bundle','versions':[a]})
    assert response.status_code==201 and response.json()['published'] is False
    version=response.json()['version'];items=client.get('/api/admin/versions').json()['items']
    item=next(i for i in items if i['ma_phien_ban']==version)
    assert item['ten_ban_phat_hanh']=='Synthetic named bundle' and len(item['members'])==1
    archive=client.get(f'/api/admin/versions/{version}/candidate')
    assert archive.status_code==200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        assert json.loads(z.read('manifest.json'))['members'][0]['version']==a
    with store.connect() as db: db.execute('UPDATE doan_kien_thuc SET da_duyet=FALSE WHERE ma_phien_ban=%s',(a,))
    with pytest.raises(ValueError): create_bundle(store,'Synthetic unreviewed',[a],'fixture')
    with store.connect() as db: assert db.execute('SELECT count(*) AS n FROM ban_phat_hanh_kien_thuc').fetchone()['n']==1


def test_revoke_source_cascades_to_active_bundle(environment):
    store,_,runtime=environment;a=document(environment,0);b=document(environment,1)
    version=create_bundle(store,'Synthetic publication',[a,b],'fixture')
    client=TestClient(create_admin(store,runtime,qa_evaluator=fake_qa,kb_indexer=fake_index));headers=login(client)
    with store.connect() as db: first=json.loads(build_candidate(db,version)[0].splitlines()[0])['id']
    suite={'schema_version':1,'reviewed_by':'fixture',**{s:[{'question':f'{s} yes {i}','expected_ids':[first]} for i in range(10)]+
        [{'question':f'{s} no {i}','expected_ids':[]} for i in range(10)] for s in ('calibration','evaluation')}}
    assert client.post(f'/api/admin/versions/{version}/evaluate',headers=headers,json={'suite':suite}).status_code==200
    item=next(i for i in client.get('/api/admin/versions').json()['items'] if i['ma_phien_ban']==version)
    seed_preview(store,version);assert confirm(client,headers,version,item).status_code==200
    assert client.post(f'/api/admin/versions/{version}/publish',headers=headers,json={'report_hash':item['report_hash']}).status_code==200
    assert len(ActiveKnowledge(store)()[0].chunks)==2
    affected=revoke(store,a,'fixture','Synthetic source withdrawal.')
    assert affected==sorted([a,version]) and not ActiveKnowledge(store)()[0].validated
    with store.connect() as db:
        assert not db.execute('SELECT da_thu_hoi FROM phien_ban_kho_kien_thuc WHERE ma_phien_ban=%s',(b,)).fetchone()['da_thu_hoi']
        with pytest.raises(ValueError): build_candidate(db,version,allow_revoked=True)
        assert db.execute("SELECT chi_tiet FROM nhat_ky_quan_tri WHERE hanh_dong='thu_hoi_kien_thuc' ORDER BY ma_su_kien DESC LIMIT 1").fetchone()['chi_tiet']['affected_versions']==affected


def test_bundle_publication_requires_rights_for_each_pdf_member(environment):
    store,_,runtime=environment;a=document(environment,0);b=document(environment,1)
    version=create_bundle(store,'Synthetic rights gate',[a,b],'fixture')
    client=TestClient(create_admin(store,runtime,qa_evaluator=fake_qa,kb_indexer=fake_index));headers=login(client)
    with store.connect() as db: first=json.loads(build_candidate(db,version)[0].splitlines()[0])['id']
    suite={'schema_version':1,'reviewed_by':'fixture',**{s:[{'question':f'{s} yes {i}','expected_ids':[first]} for i in range(10)]+
        [{'question':f'{s} no {i}','expected_ids':[]} for i in range(10)] for s in ('calibration','evaluation')}}
    assert client.post(f'/api/admin/versions/{version}/evaluate',headers=headers,json={'suite':suite}).status_code==200
    item=next(i for i in client.get('/api/admin/versions').json()['items'] if i['ma_phien_ban']==version)
    seed_preview(store,version)
    # Only the first PDF has synthetic test permission; the second remains unconfirmed.
    rights=client.post(f'/api/admin/versions/{a}/confirm-source-rights',headers=headers,json={
        'allow_storage':True,'allow_chunking':True,'allow_vectorization':True,'allow_quoting':True,
        'basis':'Synthetic fixture-only permission; never represents real source rights.'})
    assert rights.status_code==200
    assert client.post(f'/api/admin/versions/{version}/confirm',headers=headers,json={
        'report_hash':item['report_hash'],'source_checked':True,'answers_checked':True,
        'note':'Synthetic engineering fixture only; no medical content is represented.'}).status_code==200
    refreshed=next(i for i in client.get('/api/admin/versions').json()['items'] if i['ma_phien_ban']==version)
    assert refreshed['rights_ready'] is False
    published=client.post(f'/api/admin/versions/{version}/publish',headers=headers,json={'report_hash':item['report_hash']})
    assert published.status_code==409 and 'xác nhận quyền hợp lệ' in published.text
    assert ActiveKnowledge(store)()[0].validated is False
