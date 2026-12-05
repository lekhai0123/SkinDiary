"""Immutable parse report + explicit page decisions. No source approval implied."""
from copy import deepcopy
from uuid import uuid4
from psycopg.types.json import Jsonb
from kb_pipeline import digest

DEFAULT_SELECTION={'mode':'all','excluded':[]}

def page_numbers(provenance):
    return {p['page_no'] for p in provenance if type(p.get('page_no')) is int}

def decisions(db,job):
    rows=db.execute('SELECT * FROM quyet_dinh_trang_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s ORDER BY so_trang',(job['ma_tac_vu'],job['ma_bam_ket_qua'])).fetchall()
    return [{'page':r['so_trang'],'action':r['hanh_dong'],'reason':r['ly_do'],'payload':r['noi_dung'],
             'actor':r['nguoi_xu_ly'],'updated_on':r['ngay_xu_ly'].isoformat()} for r in rows]

def selection(db,job):
    row=db.execute('SELECT lua_chon FROM lua_chon_doan_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s',(job['ma_tac_vu'],job['ma_bam_ket_qua'])).fetchone()
    return row['lua_chon'] if row else deepcopy(DEFAULT_SELECTION)

def ensure_editable(db,identifier,report_hash,preparation_hash=None):
    job=db.execute('SELECT * FROM tac_vu_nhap_tai_lieu WHERE ma_tac_vu=%s FOR UPDATE',(identifier,)).fetchone()
    if not job or job['trang_thai'] not in ('cho_duyet','can_kiem_tra') or not job['ket_qua']:
        raise ValueError('Chỉ xử lý tài liệu đã trích xuất và chưa tạo bản nháp.')
    if job['ma_bam_ket_qua']!=report_hash or digest(job['ket_qua'])!=report_hash:
        raise ValueError('Báo cáo nguồn đã thay đổi; tải lại tài liệu.')
    current=decisions(db,job)
    if preparation_hash!=digest(current) and (current or preparation_hash is not None):
        raise ValueError('Quyết định trang đã thay đổi ở phiên khác; tải lại trước khi tiếp tục.')
    return job,current

def effective_report(report,rows):
    result=deepcopy(report);resolved={r['page'] for r in rows}
    for i,c in enumerate(result['chunks']):
        c['selection_key']='raw:'+str(i)
        c['excluded']=bool(page_numbers(c['provenance'])&resolved)
    for row in rows:
        if row['action']=='loai':continue
        payload=row['payload']
        if not payload or payload.get('sha256')!=digest(payload['report']):raise ValueError('Bản phục hồi trang bị thay đổi.')
        restored=payload['report'];prefix='page:'+str(row['page'])+':'+payload['sha256']+':'
        for block in restored['blocks']:
            block=deepcopy(block);block['id']=prefix+str(block['id']);result['blocks'].append(block)
        for i,c in enumerate(restored['chunks']):
            c=deepcopy(c);c['block_id']=prefix+str(c['block_id']);c['selection_key']=prefix+str(i)
            c['text_origin']='manual' if row['action']=='bo_sung' else 'page_reparse'
            c['page_recovery']={'page':row['page'],'action':row['action'],'reason':row['reason'],'actor':row['actor'],
                                'updated_on':row['updated_on'],'payload_sha256':payload['sha256'],
                                'origin':c['text_origin']}
            result['chunks'].append(c)
    result['empty_pages_requiring_review']=[p for p in report.get('empty_pages_requiring_review',[]) if p not in resolved]
    result['issues']=[issue for issue in report.get('issues',[]) if not page_numbers(issue.get('provenance',[])) or not page_numbers(issue.get('provenance',[])).issubset(resolved)]
    return result

def eligible(c):
    return not c.get('excluded') and bool(c['text'].strip()) and len(c['text'])<=4000 and 1<=c['tokens']<=1024 and bool(c['provenance'])

def overview(report,rows):
    effective=effective_report(report,rows);by_page={r['page']:r for r in rows}
    missing=set(effective.get('empty_pages_requiring_review',[]));issue_pages=set()
    for issue in effective.get('issues',[]):issue_pages|=page_numbers(issue.get('provenance',[]))
    suspect=set();characters={};short_chunks=0;short_by_page={}
    original_ids={b['id'] for b in report['blocks']};resolved={r['page'] for r in rows}
    for b in effective['blocks']:
        if b['id'] in original_ids and page_numbers(b['provenance'])&resolved:continue
        for n in page_numbers(b['provenance']):
            characters[n]=characters.get(n,0)+len(b['text'])
            if b.get('needs_review'):suspect.add(n)
    for c in effective['chunks']:
        text=c.get('text','').strip()
        if c.get('excluded') or not text or len(text)>20:continue
        short_chunks+=1
        for n in page_numbers(c.get('provenance',[])):
            short_by_page[n]=short_by_page.get(n,0)+1
    pages=[]
    for source in report['pages']:
        n=source['page'];decision=by_page.get(n);route=source.get('route','unknown')
        replacement=decision and decision['action']!='loai'
        pages.append({'page':n,'method':'manual' if decision and decision['action']=='bo_sung' else ('reparse' if replacement else route),
                      'source_method':route,'missing':n in missing,'issue':n in issue_pages,
                      'attention':n in suspect or source.get('suspect_text',False),
                      'output_characters':characters.get(n,0),'decision':decision['action'] if decision else None,
                      'reason':decision['reason'] if decision else ''})
    return {'pages':pages,'total':len(pages),'native':sum(p.get('route')=='native' for p in report['pages']),
            'ocr':sum(p.get('route') in ('hybrid','full') for p in report['pages']),
            'unknown':sum(p.get('route') not in ('native','hybrid','full') for p in report['pages']),
            'unresolved_pages':sorted(missing|issue_pages),'unlocated_issues':sum(not page_numbers(i.get('provenance',[])) for i in effective.get('issues',[])),
            'excluded':sum(r['action']=='loai' for r in rows),'recovered':sum(r['action']!='loai' for r in rows),
            'eligible_chunks':sum(eligible(c) for c in effective['chunks']),
            'short_chunks':short_chunks,
            'short_chunk_pages':[{'page':page,'count':count} for page,count in sorted(short_by_page.items(),key=lambda x:(-x[1],x[0]))[:5]],
            'affected_original_chunks':sum(c.get('excluded',False) for c in effective['chunks'])}

def prepare_view(store,job):
    if not job['ket_qua']:return job
    with store.connect() as db:
        rows=decisions(db,job);policy=selection(db,job)
        tasks=db.execute('SELECT ma_tac_vu_trang,so_trang,loai,che_do,trang_thai,thong_bao_loi,ngay_tao FROM tac_vu_phuc_hoi_trang WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s ORDER BY ngay_tao DESC',(job['ma_tac_vu'],job['ma_bam_ket_qua'])).fetchall()
    job['original_chunk_count']=len(job['ket_qua']['chunks'])
    job['quality']=overview(job['ket_qua'],rows)
    job['page_decisions']=[{k:v for k,v in r.items() if k!='payload'} for r in rows]
    job['preparation_hash']=digest(rows);job['selection']=policy;job['selection_hash']=digest(policy);job['page_tasks']=tasks
    job['ket_qua']=effective_report(job['ket_qua'],rows)
    return job

def decide_pages(store,identifier,user,report_hash,preparation_hash,pages,action,reason):
    if action not in ('loai','hoan_tac') or not pages or len(set(pages))!=len(pages) or len(reason.strip())<5:
        raise ValueError('Chọn trang không lặp, thao tác và lý do hợp lệ.')
    with store.connect() as db:
        job,rows=ensure_editable(db,identifier,report_hash,preparation_hash)
        known={p['page'] for p in job['ket_qua']['pages']}
        if not set(pages).issubset(known):raise ValueError('Có trang không thuộc tài liệu.')
        for page in pages:
            if action=='hoan_tac':db.execute('DELETE FROM quyet_dinh_trang_nhap WHERE ma_tac_vu=%s AND ma_bam_ket_qua=%s AND so_trang=%s',(identifier,report_hash,page))
            else:db.execute('''INSERT INTO quyet_dinh_trang_nhap VALUES (%s,%s,%s,'loai',%s,NULL,%s,now())
              ON CONFLICT(ma_tac_vu,ma_bam_ket_qua,so_trang) DO UPDATE SET hanh_dong='loai',ly_do=EXCLUDED.ly_do,noi_dung=NULL,nguoi_xu_ly=EXCLUDED.nguoi_xu_ly,ngay_xu_ly=now()''',(identifier,report_hash,page,reason,user))
        store.audit(db,user,'quyet_dinh_trang',identifier,{'pages':pages,'action':action,'reason':reason,'report_hash':report_hash})

def queue_page(store,identifier,user,report_hash,preparation_hash,page,kind,mode,text,reason):
    if kind not in ('nhap_tay','trich_lai') or mode not in ('auto','off','force') or len(reason.strip())<5:
        raise ValueError('Loại phục hồi, chế độ hoặc lý do không hợp lệ.')
    if kind=='nhap_tay' and (not isinstance(text,str) or not 10<=len(text)<=60000):raise ValueError('Nhập 10–60.000 ký tự theo PDF.')
    task=uuid4()
    with store.connect() as db:
        job,_=ensure_editable(db,identifier,report_hash,preparation_hash)
        if page not in {p['page'] for p in job['ket_qua']['pages']}:raise ValueError('Trang không thuộc tài liệu.')
        if db.execute("SELECT 1 FROM tac_vu_phuc_hoi_trang WHERE ma_tac_vu=%s AND so_trang=%s AND trang_thai IN ('cho_xu_ly','dang_xu_ly')",(identifier,page)).fetchone():raise ValueError('Trang này đang được xử lý.')
        db.execute('''INSERT INTO tac_vu_phuc_hoi_trang(ma_tac_vu_trang,ma_tac_vu,ma_bam_ket_qua,so_trang,loai,che_do,van_ban,ly_do,nguoi_tao)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',(task,identifier,report_hash,page,kind,mode,text if kind=='nhap_tay' else None,reason,user))
        store.audit(db,user,'yeu_cau_phuc_hoi_trang',identifier,{'task':str(task),'page':page,'kind':kind,'mode':mode,'reason':reason})
    return task

def accept_page(store,identifier,task_id,user,report_hash,preparation_hash,result_hash,checked):
    if not checked:raise ValueError('Đối chiếu nội dung phục hồi với PDF trước khi chấp nhận.')
    with store.connect() as db:
        job,_=ensure_editable(db,identifier,report_hash,preparation_hash)
        task=db.execute('SELECT * FROM tac_vu_phuc_hoi_trang WHERE ma_tac_vu_trang=%s AND ma_tac_vu=%s FOR UPDATE',(task_id,identifier)).fetchone()
        if not task or task['ma_bam_ket_qua']!=report_hash or task['trang_thai']!='san_sang':raise ValueError('Kết quả phục hồi chưa sẵn sàng hoặc khác nguồn.')
        report=task['ket_qua']
        if digest(report)!=result_hash or report.get('issues') or report.get('empty_pages_requiring_review') or not any(eligible(c) for c in report['chunks']):
            raise ValueError('Bản phục hồi thiếu nội dung, còn lỗi hoặc đã thay đổi.')
        if any(page_numbers(c['provenance'])!={task['so_trang']} for c in report['chunks']):raise ValueError('Nguồn trang phục hồi không khớp.')
        if any(page_numbers(b.get('provenance',[]))!={task['so_trang']} for b in report['blocks']):raise ValueError('Nguồn khối phục hồi không khớp.')
        payload={'report':report,'sha256':result_hash}
        action='bo_sung' if task['loai']=='nhap_tay' else 'trich_lai'
        db.execute('''INSERT INTO quyet_dinh_trang_nhap VALUES (%s,%s,%s,%s,%s,%s,%s,now())
          ON CONFLICT(ma_tac_vu,ma_bam_ket_qua,so_trang) DO UPDATE SET hanh_dong=EXCLUDED.hanh_dong,ly_do=EXCLUDED.ly_do,noi_dung=EXCLUDED.noi_dung,nguoi_xu_ly=EXCLUDED.nguoi_xu_ly,ngay_xu_ly=now()''',
          (identifier,report_hash,task['so_trang'],action,task['ly_do'],Jsonb(payload),user))
        store.audit(db,user,'chap_nhan_phuc_hoi_trang',identifier,{'task':str(task_id),'page':task['so_trang'],'result_hash':result_hash,'checked':checked})

def save_selection(store,identifier,report_hash,preparation_hash,expected_hash,policy):
    if policy.get('mode') not in ('all','only') or set(policy)!=({'mode','excluded'} if policy['mode']=='all' else {'mode','included'}):raise ValueError('Lựa chọn không hợp lệ.')
    keys=policy.get('excluded',policy.get('included'))
    if not isinstance(keys,list) or len(keys)>20000 or any(not isinstance(k,str) or len(k)>200 for k in keys) or len(keys)!=len(set(keys)):raise ValueError('Danh sách đoạn không hợp lệ.')
    with store.connect() as db:
        job,_=ensure_editable(db,identifier,report_hash,preparation_hash)
        if expected_hash!=digest(selection(db,job)):raise ValueError('Lựa chọn đã thay đổi ở phiên khác; tải lại tài liệu.')
        db.execute('INSERT INTO lua_chon_doan_nhap VALUES (%s,%s,%s) ON CONFLICT(ma_tac_vu,ma_bam_ket_qua) DO UPDATE SET lua_chon=EXCLUDED.lua_chon',(identifier,report_hash,Jsonb(policy)))
    return digest(policy)
