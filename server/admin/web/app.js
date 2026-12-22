const $=s=>document.querySelector(s);
const states={cho_xu_ly:'Chờ xử lý',dang_xu_ly:'Đang trích xuất',cho_duyet:'Chờ đối chiếu',can_kiem_tra:'Cần kiểm tra',loi:'Xử lý thất bại',da_duyet:'Đã duyệt',tu_choi:'Đã từ chối'};
const statusText=job=>job.demo_published?'Đã đưa vào app':states[job.trang_thai];
const sections={overview:'Tổng quan',symptoms:'Triệu chứng',prevention:'Phòng ngừa',when_to_seek_care:'Khi cần khám'};
let csrf='',catalog=[],activeJob=null,selected=new Map(),drafts=new Map(),chunkPage=1,chunkSize=10,view='list',refreshTimer=null;
function el(tag,text,className){const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(className)x.className=className;return x;}
async function api(path,options={}){const headers={...(options.headers||{})};if(options.method&&options.method!=='GET')headers['X-CSRF-Token']=csrf;const r=await fetch('/api/admin'+path,{...options,headers});let data;try{data=await r.json();}catch{throw Error('Không đọc được phản hồi. Thử lại khi kết nối ổn định.');}if(!r.ok){if(r.status===401&&path!=='/login')showLogin();throw Error(typeof data.detail==='string'?data.detail:'Thông tin chưa hợp lệ. Kiểm tra các trường đã nhập.');}return data;}
function post(path,data){return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});}
function notice(message){$('#notice').textContent=message;$('#notice').hidden=false;}
function showLogin(){$('#workspace').hidden=true;$('#login').hidden=false;clearTimeout(refreshTimer);window.dispatchEvent(new Event('admin-session'));}
function showView(next){if(view==='versions'&&next!=='versions'){if(window.guardQuestions&&!window.guardQuestions())return;window.disposeQuestions?.();}view=next;for(const name of ['list','upload','detail','versions'])$('#'+name+'-view').hidden=name!==next;$('#nav-list').classList.toggle('active',['list','detail'].includes(next));$('#nav-upload').classList.toggle('active',next==='upload');$('#notice').hidden=true;$('#download-candidate').hidden=true;$('#nav-versions').classList.toggle('active',next==='versions');if(next==='list')loadJobs();if(next==='versions')loadVersions();}
function badge(status,published){if(published)return el('span','Đã đưa vào app','badge');const x=el('span',states[status]||status,'badge');if(['can_kiem_tra','cho_xu_ly','dang_xu_ly'].includes(status))x.classList.add('warning');if(['loi','tu_choi'].includes(status))x.classList.add('error');return x;}
async function loadJobs(){try{const data=await api('/jobs');const box=$('#jobs');box.replaceChildren();if(!data.items.length){const empty=el('div',undefined,'empty');empty.append(el('h2','Bắt đầu với một tài liệu nguồn.'),el('p','Nhập PDF chính thức, đối chiếu nội dung rồi chọn những đoạn có ích cho người dùng.'));box.append(empty);}for(const job of data.items){const row=el('button',undefined,'job-row');const title=el('div');title.append(el('strong',job.thong_tin_nguon.tieu_de),el('small',job.thong_tin_nguon.don_vi_phat_hanh+' · '+(job.thong_tin_nguon.nam||job.thong_tin_nguon.phien_ban)));row.append(title,badge(job.trang_thai,job.demo_published),el('time',new Date(job.ngay_tao).toLocaleDateString('vi-VN')));if(['cho_xu_ly','dang_xu_ly'].includes(job.trang_thai))renderProcessingProgress(job,title,true);row.addEventListener('click',()=>openJob(job.ma_tac_vu));box.append(row);}clearTimeout(refreshTimer);if(view==='list')refreshTimer=setTimeout(loadJobs,5000);}catch(e){notice(e.message);}}
function classSelect(value=''){const select=el('select');const blank=el('option','Chọn lớp nội dung');blank.value='';select.append(blank);for(const disease of catalog){const option=el('option',disease.ten_hien_thi);option.value=disease.ma_benh;select.append(option);}select.value=value;return select;}
function sectionSelect(value='overview'){const select=el('select');for(const [key,text] of Object.entries(sections)){const option=el('option',text);option.value=key;select.append(option);}select.value=value;return select;}
function candidateLink(job){const link=$('#download-candidate');link.hidden=job.trang_thai!=='da_duyet';link.href='/api/admin/jobs/'+job.ma_tac_vu+'/candidate';}
function updateCount(){$('#chunk-count').textContent=selected.size+' đoạn dùng cho RAG';}
function ragEligible(chunk){return !chunk.excluded&&chunk.text.trim().length>=1&&chunk.text.length<=4000&&chunk.tokens>=1&&chunk.tokens<=1024&&chunk.provenance?.length;}
function effectiveChunk(chunk,index){const correction=activeJob.corrections?.find(c=>c.chi_so_doan===index);return correction?{...chunk,text:correction.noi_dung_sua,tokens:correction.so_token}:chunk;}
function hasUnsavedCorrections(){return [...drafts].some(([index,draft])=>{const saved=activeJob.corrections?.find(c=>c.chi_so_doan===index);return draft.text!==effectiveChunk(activeJob.ket_qua.chunks[index],index).text||draft.reason!==(saved?.ly_do??'');});}
const selectionActions=el('div',undefined,'selection-actions');
const selectAll=el('button','Chọn tất cả đoạn','quiet'),selectNone=el('button','Bỏ chọn tất cả','quiet');
selectAll.type=selectNone.type='button';selectionActions.append(selectAll,selectNone);
$('.chunk-tools').before(selectionActions);
let selectionPolicy={mode:'all',excluded:[]},selectionPending=Promise.resolve(),selectionError='',selectionSaving=0;
function selectedByPolicy(chunk,index){const key=chunk.selection_key||'raw:'+index;return selectionPolicy.mode==='all'?!selectionPolicy.excluded.includes(key):selectionPolicy.included.includes(key);}
function saveSelection(){
  if(!activeJob.preparation_hash)return;
  const policy=structuredClone(selectionPolicy),jobId=activeJob.ma_tac_vu,hash=activeJob.ma_bam_ket_qua,prep=activeJob.preparation_hash;
  selectionSaving++;
  selectionPending=selectionPending.then(async()=>{
    if(activeJob.ma_tac_vu!==jobId||activeJob.ma_bam_ket_qua!==hash)return;
    const result=await api('/jobs/'+jobId+'/selection',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({report_hash:hash,preparation_hash:prep,selection_hash:activeJob.selection_hash,policy})});
    if(activeJob.ma_tac_vu===jobId&&activeJob.ma_bam_ket_qua===hash){activeJob.selection_hash=result.selection_hash;activeJob.selection=policy;selectionError='';}
  }).catch(e=>{if(activeJob?.ma_tac_vu===jobId&&activeJob.ma_bam_ket_qua===hash){selectionError=e.message;notice('Chưa lưu lựa chọn: '+e.message);}}).finally(()=>{selectionSaving--;window.renderPreparationStatus?.();});
  window.renderPreparationStatus?.();
}
selectAll.onclick=()=>{selected.clear();selectionPolicy={mode:'all',excluded:[]};activeJob.ket_qua.chunks.forEach((chunk,index)=>{if(ragEligible(effectiveChunk(chunk,index)))selected.set(index,{index,class_id:null,section:'general'});});saveSelection();renderChunkPage();notice('Đã chọn '+selected.size+' đoạn sẵn sàng trên toàn tài liệu. Trang đã loại và nội dung chưa được chấp nhận không được đưa vào.');};
selectNone.onclick=()=>{selected.clear();selectionPolicy={mode:'only',included:[]};saveSelection();renderChunkPage();notice('Đã bỏ chọn tất cả đoạn trên toàn tài liệu.');};
function correctionEditor(chunk,index,row){
  if(!['cho_duyet','can_kiem_tra'].includes(activeJob.trang_thai)||index>=(activeJob.original_chunk_count??activeJob.ket_qua.chunks.length)||chunk.excluded)return;
  const saved=activeJob.corrections?.find(c=>c.chi_so_doan===index),original=activeJob.ket_qua.chunks[index].text;
  const editor=el('details',undefined,'correction-editor');editor.append(el('summary',saved?'Đã sửa OCR · xem hoặc chỉnh sửa':'Sửa lỗi trích xuất'));
  const originalView=el('details');originalView.append(el('summary','Chữ gốc từ parser'),el('p',original));editor.append(originalView);
  const draft=drafts.get(index),label=el('label','Nội dung đúng theo PDF gốc'),text=el('textarea');text.rows=5;text.maxLength=4000;text.minLength=1;text.value=draft?.text??chunk.text;label.append(text);
  const reasonLabel=el('label','Lý do sửa'),reason=el('input');reason.maxLength=1000;reason.minLength=5;reason.value=draft?.reason??saved?.ly_do??'';reason.placeholder='Ví dụ: OCR nhận sai dấu, chữ bị lặp';reasonLabel.append(reason);
  const save=el('button','Lưu bản sửa'),restore=el('button','Khôi phục chữ gốc','quiet'),status=el('p',undefined,'error');save.type=restore.type='button';status.setAttribute('role','status');restore.hidden=!saved;
  const actions=el('div',undefined,'selection-actions');actions.append(save,restore);editor.append(label,reasonLabel,actions,status,el('small','Sửa theo PDF, không thêm kiến thức mới. Bản sửa chỉ được lưu khi bấm Lưu bản sửa.'));
  editor.open=!!draft?.open;
  function keep(){drafts.set(index,{text:text.value,reason:reason.value,open:editor.open});}
  editor.ontoggle=keep;text.oninput=reason.oninput=keep;
  async function persist(reset=false){
    if(!reset&&(!text.value.trim()||text.value.length>4000||reason.value.trim().length<5)){status.textContent='Nhập 1–4000 ký tự và lý do sửa ít nhất 5 ký tự.';return;}
    const jobId=activeJob.ma_tac_vu,hash=activeJob.ma_bam_ket_qua;save.disabled=restore.disabled=true;status.textContent='Đang lưu…';
    try{
      const result=await api('/jobs/'+jobId+'/chunks/'+index+'/correction',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({report_hash:hash,correction_hash:activeJob.correction_hash,text:reset?null:text.value,reason:reset?'':reason.value})});
      if(activeJob.ma_tac_vu!==jobId||activeJob.ma_bam_ket_qua!==hash)return;
      activeJob.corrections=result.corrections;activeJob.correction_hash=result.correction_hash;drafts.delete(index);renderChunkPage();notice(reset?'Đã khôi phục chữ gốc.':'Đã lưu bản sửa; chữ gốc và trang nguồn vẫn được giữ để đối chiếu.');
    }catch(e){status.textContent=e.message;save.disabled=restore.disabled=false;}
  }
  save.onclick=()=>persist();restore.onclick=()=>persist(true);row.append(editor);
}
function showSourcePage(page){
  $('#source-page').value=String(page);
  $('#pdf-image').src='/api/admin/jobs/'+activeJob.ma_tac_vu+'/page/'+page;
  $('#pdf-image').alt='Trang '+page+' của '+activeJob.thong_tin_nguon.tieu_de;
  window.updatePageMethod?.(Number(page));
}
function renderChunkPage(){
  const filtered=ChunkBrowser.filter(activeJob.ket_qua.chunks.map(effectiveChunk),{query:$('#chunk-search').value,pdfPage:$('#chunk-pdf-page').value,mode:$('#chunk-mode').value},selected);
  const page=ChunkBrowser.page(filtered,chunkPage,chunkSize);chunkPage=page.current;
  const box=$('#chunks');box.replaceChildren();
  for(const {chunk,index} of page.items){
    const row=el('article',undefined,'chunk');row.dataset.index=index;
    const check=el('label',undefined,'check'),checkbox=el('input');checkbox.type='checkbox';
    checkbox.disabled=!ragEligible(chunk)||!['cho_duyet','can_kiem_tra'].includes(activeJob.trang_thai);
    checkbox.setAttribute('aria-label','Dùng đoạn '+(index+1)+' cho hỏi đáp');
    checkbox.checked=selected.has(index);row.classList.toggle('selected',checkbox.checked);
    const pages=[...new Set(chunk.provenance.map(p=>p.page_no))];
    check.append(checkbox,el('span','Đoạn '+(index+1)+' · Trang '+pages.join(', ')+' · '+chunk.tokens+' token'+(chunk.excluded?' · không dùng (quyết định trang)':chunk.text_origin==='manual'?' · nhập bổ sung':chunk.text_origin==='page_reparse'?' · trích lại riêng trang':chunk.needs_review?' · cần đối chiếu OCR/bảng':'')));
    const source=el('button','Xem trang '+pages[0]+' ↗','quiet');source.type='button';source.onclick=()=>showSourcePage(pages[0]);
    row.append(check,source,el('p',chunk.text));
    correctionEditor(chunk,index,row);
    function sync(){
      const value={index,class_id:null,section:'general'};
      row.classList.toggle('selected',checkbox.checked);
      if(checkbox.checked)selected.set(index,value);else selected.delete(index);
      const key=chunk.selection_key||'raw:'+index;
      if(selectionPolicy.mode==='all'){selectionPolicy.excluded=selectionPolicy.excluded.filter(k=>k!==key);if(!checkbox.checked)selectionPolicy.excluded.push(key);}
      else{selectionPolicy.included=selectionPolicy.included.filter(k=>k!==key);if(checkbox.checked)selectionPolicy.included.push(key);}
      saveSelection();
      updateCount();
    }
    checkbox.addEventListener('change',()=>{sync();if($('#chunk-mode').value==='selected')renderChunkPage();});
    box.append(row);
  }
  if(!page.total)box.append(el('p','Không có đoạn phù hợp. Đổi bộ lọc để xem nội dung khác.','empty-chunks'));
  for(const id of ['#chunk-pagination','#chunk-pagination-bottom']){
    const nav=$(id);nav.replaceChildren();
    const summary=el('span',page.total?('Đoạn '+(page.start+1)+'–'+(page.start+page.items.length)+' / '+page.total):'0 đoạn');summary.setAttribute('role','status');
    const prev=el('button','← Trước','quiet'),next=el('button','Sau →','quiet');prev.type=next.type='button';
    prev.disabled=page.current===1;next.disabled=page.current===page.pages;
    const jump=el('input');jump.type='number';jump.min=1;jump.max=page.pages;jump.value=page.current;jump.setAttribute('aria-label','Chuyển đến trang danh sách');
    const position=el('label',undefined,'page-jump');position.append(jump,el('span','/ '+page.pages));
    function go(number){chunkPage=number;renderChunkPage();$('#chunk-pagination').scrollIntoView({block:'start'});$('#chunk-pagination input').focus({preventScroll:true});}
    prev.onclick=()=>go(page.current-1);next.onclick=()=>go(page.current+1);
    jump.onchange=()=>go(Number(jump.value)||1);
    const size=el('select');size.setAttribute('aria-label','Số đoạn mỗi trang');
    for(const n of [10,25,50]){const option=el('option',n+' Đoạn / trang');option.value=n;size.append(option);}size.value=chunkSize;
    size.onchange=()=>{chunkSize=Number(size.value);go(1);};
    nav.append(summary,prev,position,next,size);
  }
  updateCount();
}
function renderChunks(job){
  candidateLink(job);const report=job.ket_qua;selected.clear();drafts.clear();chunkPage=1;
  selectionActions.hidden=!['cho_duyet','can_kiem_tra'].includes(job.trang_thai);
  selectionPolicy=structuredClone(job.selection||{mode:'all',excluded:[]});selectionError='';
  report.chunks.forEach((chunk,index)=>{if(ragEligible(effectiveChunk(chunk,index))&&selectedByPolicy(chunk,index))selected.set(index,{index,class_id:null,section:'general'});});
  $('#chunk-search').value='';$('#chunk-mode').value='all';
  const filter=$('#chunk-pdf-page');filter.replaceChildren();const all=el('option','Tất cả trang');all.value='';filter.append(all);
  for(const page of report.pages){const option=el('option','Trang '+page.page);option.value=page.page;filter.append(option);}
  $('#issues').replaceChildren();
  for(const issue of job.quality?[]:report.issues||[]){
    const pages=issue.provenance?.map(p=>p.page_no).join(', ')||'';const warning=el('div');warning.append(el('strong','Bảng trang '+pages+' chưa được trích xuất đầy đủ.'));
    if(issue.recovery_for_review)warning.append(el('p','Chữ phục hồi để đối chiếu: '+issue.recovery_for_review.text));
    warning.append(el('p','Nhập lại bản có chữ gốc hoặc từ chối tài liệu. Không thể duyệt khi lỗi này còn tồn tại.'));$('#issues').append(warning);
  }
  if(!job.quality&&report.empty_pages_requiring_review?.length)$('#issues').append(el('p','Chưa lấy được chữ ở trang: '+report.empty_pages_requiring_review.join(', ')));
  $('#bulk-class').replaceChildren(...classSelect().children);
  const blocked=!['cho_duyet','can_kiem_tra'].includes(job.trang_thai)||(report.issues||[]).length>0||(report.empty_pages_requiring_review||[]).length>0;
  $('#review-form').hidden=['da_duyet','tu_choi'].includes(job.trang_thai);$('#review-submit').disabled=blocked;
  $('.bulk').hidden=true;$('#retry').hidden=$('#reject').hidden=['da_duyet','tu_choi'].includes(job.trang_thai);
  $('#release-note').textContent=job.trang_thai==='da_duyet'?'Đã lưu phiên bản '+job.ma_phien_ban+'. Kho kiến thức cần qua kiểm thử truy hồi trước khi công bố cho app.':'Duyệt nội dung lưu vào PostgreSQL. Chưa công bố cho app trước khi kho kiến thức qua kiểm thử.';
  renderChunkPage();
  window.renderPageReview?.(job);
}
let searchTimer;
$('#chunk-search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{chunkPage=1;renderChunkPage();},180);};
$('#chunk-mode').onchange=()=>{chunkPage=1;renderChunkPage();};
$('#chunk-pdf-page').onchange=()=>{chunkPage=1;if($('#chunk-pdf-page').value)showSourcePage($('#chunk-pdf-page').value);renderChunkPage();};
async function openJob(id,poll=false){try{clearTimeout(refreshTimer);const job=await api('/jobs/'+id);activeJob=job;window.syncPageView?.(job);if(!poll){showView('detail');$('#review-form').reset();$('#review-error').textContent='';}$('#detail-title').textContent=job.thong_tin_nguon.tieu_de;$('#source-info').replaceChildren(el('span',job.thong_tin_nguon.don_vi_phat_hanh+' · '+(job.thong_tin_nguon.nam||job.thong_tin_nguon.phien_ban)+' · '));const link=el('a','Nguồn chính thức ↗','source-link');link.href=job.thong_tin_nguon.url;link.target='_blank';link.rel='noopener noreferrer';$('#source-info').append(link);$('#detail-status').replaceWith(Object.assign(badge(job.trang_thai,job.demo_published),{id:'detail-status'}));const waiting=['cho_xu_ly','dang_xu_ly'].includes(job.trang_thai);$('#processing').hidden=!waiting&&!(!job.ket_qua);$('#review-layout').hidden=waiting||!job.ket_qua;$('#processing').replaceChildren();if(waiting){$('#processing').append(el('h2',job.trang_thai==='cho_xu_ly'?'Đã nhận tài liệu.':'Đang đọc tài liệu của bạn.'),el('p','Bạn có thể quay lại danh sách. Trạng thái tự cập nhật khi xử lý hoàn tất.'));renderProcessingProgress(job);refreshTimer=setTimeout(()=>openJob(id,true),4000);}else if(!job.ket_qua){$('#processing').append(el('h2',statusText(job)),el('p',job.thong_bao_loi||'Tài liệu chưa có nội dung trích xuất.'));if(job.trang_thai==='loi'){const retry=el('button','Thử lại');retry.onclick=()=>retryJob();$('#processing').append(retry);}}else{const url='/api/admin/jobs/'+id+'/pdf';$('#open-pdf').href=url;sourcePages(job);renderChunks(job);}}catch(e){notice(e.message);}}
async function retryJob(){try{await post('/jobs/'+activeJob.ma_tac_vu+'/retry',{mode:'auto'});await openJob(activeJob.ma_tac_vu);}catch(e){notice(e.message);}}
$('#login-form').addEventListener('submit',async event=>{event.preventDefault();const button=event.target.querySelector('button');button.disabled=true;$('#login-error').textContent='';try{const data=Object.fromEntries(new FormData(event.target));const session=await post('/login',data);csrf=session.csrf;event.target.reset();await enter(session);}catch(e){$('#login-error').textContent=e.message;}finally{button.disabled=false;}});
async function enter(session){csrf=session.csrf;$('#account').textContent=session.username;catalog=(await api('/catalog')).items;$('#login').hidden=true;$('#workspace').hidden=false;window.dispatchEvent(new Event('admin-session'));showView('list');}
$('#nav-list').onclick=()=>showView('list');$('#nav-upload').onclick=$('#new-upload').onclick=()=>showView('upload');document.querySelectorAll('.back').forEach(b=>b.onclick=()=>showView('list'));
$('#logout').onclick=async()=>{try{await post('/logout',{});showLogin();}catch(e){notice(e.message);}};
$('#upload-form [name="ngay_truy_cap"]').value=new Date().toLocaleDateString('en-CA');$('#upload-form [name="file"]').onchange=e=>$('#file-name').textContent=e.target.files[0]?.name||'';
$('#upload-form').addEventListener('submit',async event=>{event.preventDefault();$('#upload-error').textContent='';$('#upload-submit').disabled=true;try{const data=new FormData(event.target);const metadata={};for(const field of ['tieu_de','don_vi_phat_hanh','url','nam','phien_ban','ngay_truy_cap'])metadata[field]=data.get(field);const payload=new FormData();payload.append('file',data.get('file'));payload.append('metadata',JSON.stringify(metadata));payload.append('mode',data.get('mode'));const result=await api('/jobs',{method:'POST',body:payload});event.target.reset();$('#upload-form [name="ngay_truy_cap"]').value=new Date().toLocaleDateString('en-CA');$('#file-name').textContent='';await openJob(result.id);}catch(e){$('#upload-error').textContent=e.message;}finally{$('#upload-submit').disabled=false;}});
$('#apply-bulk').onclick=()=>{const disease=$('#bulk-class').value,section=$('#bulk-section').value;if(!disease){notice('Chọn lớp nội dung trước khi áp dụng.');return;}for(const [index] of selected){const value={index,class_id:disease,section};selected.set(index,value);drafts.set(index,value);}renderChunkPage();notice('Đã áp dụng cho '+selected.size+' đoạn đã chọn trên tất cả trang.');};
$('#review-form').addEventListener('submit',async event=>{event.preventDefault();$('#review-error').textContent='';if(hasUnsavedCorrections()){$('#review-error').textContent='Có bản sửa chưa lưu. Bấm Lưu bản sửa ở các đoạn đã chỉnh trước khi tạo bản nháp.';return;}const choices=[...selected.values()];if(!choices.length){$('#review-error').textContent='Không có đoạn đủ điều kiện để dùng cho RAG.';return;}$('#review-submit').disabled=true;try{await selectionPending;if(selectionError)throw Error('Lựa chọn chưa được lưu: '+selectionError);const data=new FormData(event.target);const result=await post('/jobs/'+activeJob.ma_tac_vu+'/review',{report_hash:activeJob.ma_bam_ket_qua,correction_hash:activeJob.correction_hash,preparation_hash:activeJob.preparation_hash,selection_hash:activeJob.selection_hash,choices,purpose:'rag',official:data.has('official'),checked:data.has('checked'),note:data.get('note')});window.closePreparationDialog?.();await openJob(activeJob.ma_tac_vu);notice('Đã lưu bản nháp RAG gồm '+choices.length+' đoạn. Phiên bản '+result.version+' cần kiểm định trước khi công bố.');}catch(e){$('#review-error').textContent=e.message;$('#review-submit').disabled=false;}});
$('#retry').onclick=retryJob;$('#reject').onclick=async()=>{const reason=prompt('Lý do từ chối tài liệu (ít nhất 5 ký tự):');if(!reason)return;try{await post('/jobs/'+activeJob.ma_tac_vu+'/reject',{reason});await openJob(activeJob.ma_tac_vu);}catch(e){notice(e.message);}};
api('/me').then(enter).catch(showLogin);

function sourcePages(job){const select=$('#source-page');select.replaceChildren();for(const page of job.ket_qua.pages){const option=el('option','Trang '+page.page);option.value=page.page;select.append(option);}select.onchange=()=>{showSourcePage(select.value);$('#chunk-pdf-page').value=select.value;chunkPage=1;renderChunkPage();};showSourcePage(select.value);}
