/* Page decisions, quality summary and source-bound recovery workbench. */
const methodNames={native:'Chữ gốc',hybrid:'OCR kết hợp',full:'OCR toàn trang',manual:'Nhập bổ sung',reparse:'Trích lại riêng trang',unknown:'Chưa xác định'};
const decisionNames={loai:'Đã loại khỏi KB',bo_sung:'Đã nhập bổ sung',trich_lai:'Đã chấp nhận trích lại'};
const qualityBox=el('section',undefined,'quality-summary');qualityBox.setAttribute('aria-label','Chất lượng trích xuất');$('#review-layout').before(qualityBox);
const pagePanel=el('section',undefined,'page-panel');pagePanel.hidden=true;qualityBox.after(pagePanel);
let pageFilter='missing',pageListNumber=1,pageSelection=new Set(),pagePollTimer=null,pageSearch='',taskPage=1;
window.addEventListener('admin-session',()=>{clearTimeout(pagePollTimer);if($('#workspace').hidden){dialog.close();confirmDialog.close();}});
const dialog=el('dialog',undefined,'page-dialog');document.body.append(dialog);
const confirmDialog=el('dialog',undefined,'confirm-dialog');document.body.append(confirmDialog);
window.closePreparationDialog=()=>confirmDialog.close();
const confirmClose=el('button','Đóng','quiet');confirmClose.type='button';confirmClose.onclick=()=>confirmDialog.close();
confirmDialog.append(confirmClose,el('h2','Chuẩn bị bản nháp RAG'),el('p','Bản nháp lưu nội dung đã chuẩn bị. Embedding, kiểm định và công bố là bước tiếp theo.'),$('#review-form'));
const finalSummary=el('p');$('#review-form').before(finalSummary);
const prepBar=el('div',undefined,'preparation-bar'),prepStatus=el('div'),prepareButton=el('button','Tạo bản nháp');prepareButton.type='button';prepBar.append(prepStatus,prepareButton);$('#review-layout').after(prepBar);
const zoom=el('input');zoom.type='range';zoom.min=100;zoom.max=250;zoom.value=100;zoom.setAttribute('aria-label','Phóng to trang PDF');
const zoomLabel=el('label','Phóng to PDF'),pageMethod=el('p',undefined,'page-method');zoomLabel.append(zoom);$('.page-picker').after(pageMethod,zoomLabel);
zoom.oninput=()=>$('#pdf-image').style.width=zoom.value+'%';
const mobileTabs=el('div',undefined,'review-tabs');for(const [name,label]of [['pdf','PDF gốc'],['content','Nội dung']]){const b=el('button',label,'quiet');b.type='button';b.onclick=()=>{$('#review-layout').dataset.tab=name;};mobileTabs.append(b);}$('#review-layout').before(mobileTabs);$('#review-layout').dataset.tab='content';
const monitorDetails=el('details',undefined,'monitor-disclosure');monitorDetails.append(el('summary','Tài nguyên máy · CPU / RAM / GPU'));$('#resource-monitor').before(monitorDetails);monitorDetails.append($('#resource-monitor'));
let pageViewJob=null;
function syncPageView(job){
  const changed=pageViewJob!==job.ma_tac_vu,ready=!!job.quality;
  pageViewJob=job.ma_tac_vu;
  if(changed||!ready){pageSelection.clear();pageSearch='';pageListNumber=taskPage=1;pagePanel.hidden=true;dialog.close();confirmDialog.close();clearTimeout(pagePollTimer);}
  qualityBox.hidden=prepBar.hidden=mobileTabs.hidden=taskBox.hidden=!ready;
}
window.syncPageView=syncPageView;

function editablePages(){return ['cho_duyet','can_kiem_tra'].includes(activeJob?.trang_thai);}
function pageContext(){return {report_hash:activeJob.ma_bam_ket_qua,preparation_hash:activeJob.preparation_hash};}
async function flushPreparation(){await selectionPending;if(selectionError)throw Error('Lựa chọn chưa lưu: '+selectionError);if(hasUnsavedCorrections())throw Error('Lưu bản sửa OCR đang chỉnh trước khi xử lý trang.');}
function button(label,action,className='quiet'){const b=el('button',label,className);b.type='button';b.onclick=action;return b;}
function openPagePanel(filter='missing'){pageFilter=filter;pageListNumber=1;pagePanel.hidden=false;renderPagePanel();pagePanel.scrollIntoView({block:'start'});}
function updatePageMethod(number){const p=activeJob.quality?.pages.find(p=>p.page===number);pageMethod.textContent=p?(methodNames[p.method]||p.method)+(p.decision?' · '+decisionNames[p.decision]:'')+(p.missing?' · chưa có nội dung đầu ra':'')+(p.issue?' · lỗi bảng chưa giải quyết':''):'';}
window.updatePageMethod=updatePageMethod;
function renderPreparationStatus(){
  if(!activeJob?.quality)return;
  const q=activeJob.quality,n=q.unresolved_pages.length+q.unlocated_issues;
  prepStatus.replaceChildren(el('strong',selected.size+' đoạn dùng cho RAG'),el('small',!editablePages()?'Bản nháp đã được khóa nội dung':selectionError?'Chưa lưu được lựa chọn':selectionSaving?'Đang lưu lựa chọn…':n?n+' vấn đề chưa xử lý · chưa thể tạo bản nháp':'Lựa chọn được lưu trên server · sẵn sàng xác nhận'));
  prepareButton.textContent=n?'Xử lý '+n+' vấn đề':'Tạo bản nháp';prepareButton.disabled=!editablePages();
}
window.renderPreparationStatus=renderPreparationStatus;
prepareButton.onclick=async()=>{try{await flushPreparation();const q=activeJob.quality;if(q.unresolved_pages.length||q.unlocated_issues){openPagePanel('missing');return;}if(!selected.size){notice('Chọn ít nhất một đoạn sẵn sàng.');return;}finalSummary.textContent=q.total+' trang nguồn · '+q.excluded+' trang loại · '+q.recovered+' trang phục hồi · '+selected.size+' đoạn dùng cho RAG. Nguồn và phạm vi loại trang được lưu cùng bản nháp.';confirmDialog.showModal();}catch(e){notice(e.message);}};

function renderPageReview(job){
  syncPageView(job);if(!job.quality)return;const q=job.quality;
  qualityBox.replaceChildren();const head=el('div',undefined,'quality-heading');head.append(el('h2','Chất lượng trích xuất'),el('span',q.total+' trang nguồn'));qualityBox.append(head);
  const metrics=el('div',undefined,'quality-metrics');
  for(const [n,label,filter]of [[q.native,'Chữ gốc · lần trích xuất đầu','all'],[q.ocr,'OCR/kết hợp · lần trích xuất đầu','ocr'],[q.unresolved_pages.length,'Trang chưa xử lý','missing'],[q.excluded,'Trang đã loại','resolved'],[q.recovered,'Trang phục hồi','resolved']]){
    const b=button('',()=>openPagePanel(filter));b.append(el('strong',String(n)),el('span',label));metrics.append(b);
  }qualityBox.append(metrics);
  const note=el('div',undefined,'quality-notes');
  if(q.short_chunks){
    const pages=(q.short_chunk_pages||[]).map(p=>'trang '+p.page+' ('+p.count+')').join(', ');
    note.append(el('p',q.short_chunks+' đoạn ngắn (≤20 ký tự)'+(pages?' · tập trung ở '+pages+(q.short_chunk_pages.length===5?'…':''):'')),el('small','Đoạn ngắn có thể là tiêu đề hoặc nhãn hợp lệ. Chỉ dùng bộ lọc để rà soát; không đoạn nào tự bị bỏ chọn hoặc loại khỏi KB.'));
    note.append(button('Rà soát đoạn ngắn',()=>{const mode=$('#chunk-mode');mode.value='short';mode.dispatchEvent(new Event('change'));$('.chunk-tools').scrollIntoView({block:'start'});}));
  }
  if(q.unresolved_pages.length){const sample=q.unresolved_pages.slice(0,5).join(', ');note.append(el('p',q.unresolved_pages.length+' trang thiếu nội dung/còn lỗi: '+sample+(q.unresolved_pages.length>5?'…':'')),button('Xử lý các trang này',()=>openPagePanel('missing')));}
  else note.append(el('p','Không còn trang thiếu nội dung hoặc lỗi bảng chưa có quyết định.'));
  if(q.unlocated_issues)note.append(el('p',q.unlocated_issues+' lỗi chưa xác định được trang; cần sửa nguồn hoặc xử lý lại tài liệu.'));
  note.append(button('Xem danh sách trang',()=>openPagePanel('all')),el('small','OCR/kết hợp là chế độ xử lý, không có nghĩa mọi chữ trên trang đều từ OCR. Chữ gốc vẫn cần kiểm tra bảng, thứ tự đọc và nội dung bất thường.'));
  qualityBox.append(note);renderPreparationStatus();updatePageMethod(Number($('#source-page').value));if(!pagePanel.hidden)renderPagePanel();renderPageTasks();
  clearTimeout(pagePollTimer);if(job.page_tasks?.some(t=>['cho_xu_ly','dang_xu_ly'].includes(t.trang_thai)))pagePollTimer=setTimeout(pollPageTasks,2500);
}
window.renderPageReview=renderPageReview;

function filteredPages(){return activeJob.quality.pages.filter(p=>(!pageSearch||String(p.page).includes(pageSearch))&&(pageFilter==='all'||pageFilter==='missing'&&(p.missing||p.issue)||pageFilter==='ocr'&&['hybrid','full'].includes(p.source_method)||pageFilter==='attention'&&p.attention||pageFilter==='resolved'&&p.decision));}
function renderPagePanel(){
  pagePanel.replaceChildren();const top=el('div',undefined,'page-panel-heading');top.append(el('h3','Kiểm tra theo trang'),button('Thu gọn',()=>pagePanel.hidden=true));pagePanel.append(top);
  const tools=el('div',undefined,'page-panel-tools'),filter=el('select'),search=el('input');filter.setAttribute('aria-label','Lọc trang tài liệu');search.type='search';search.placeholder='Tìm số trang';search.value=pageSearch;search.setAttribute('aria-label','Tìm số trang');
  for(const [key,label]of [['missing','Thiếu nội dung / lỗi chưa xử lý'],['ocr','OCR/kết hợp'],['attention','Bảng/chữ cần đối chiếu'],['resolved','Đã có quyết định'],['all','Tất cả trang']]){const option=el('option',label);option.value=key;filter.append(option);}filter.value=pageFilter;
  filter.onchange=()=>{pageFilter=filter.value;pageListNumber=1;renderPagePanel();};search.onchange=()=>{pageSearch=search.value.trim();pageListNumber=1;renderPagePanel();};tools.append(filter,search);pagePanel.append(tools);
  const pages=filteredPages();pageListNumber=Math.max(1,Math.min(pageListNumber,Math.ceil(pages.length/20)||1));
  const actions=el('div',undefined,'selection-actions');
  actions.append(button('Chọn '+pages.length+' trang trong nhóm',()=>{pages.forEach(p=>pageSelection.add(p.page));renderPagePanel();}),button('Bỏ chọn trang',()=>{pageSelection.clear();renderPagePanel();}),button('Loại '+pageSelection.size+' trang khỏi KB',()=>excludePages([...pageSelection]),'page-danger'));
  for(const b of actions.children)b.disabled=!editablePages()||(!pageSelection.size&&b.className==='page-danger');pagePanel.append(actions);
  const list=el('div',undefined,'page-list');
  for(const p of pages.slice((pageListNumber-1)*20,pageListNumber*20)){
    const row=el('article',undefined,'page-row'),check=el('label',undefined,'check'),input=el('input');input.type='checkbox';input.checked=pageSelection.has(p.page);input.disabled=!editablePages();input.onchange=()=>{if(input.checked)pageSelection.add(p.page);else pageSelection.delete(p.page);renderPagePanel();};check.append(input,el('strong','Trang '+p.page));
    const info=el('div');info.append(el('span',methodNames[p.method]||'Chưa xác định'),el('small',p.decision?decisionNames[p.decision]:(p.missing?'Thiếu nội dung đầu ra':p.issue?'Lỗi bảng chưa giải quyết':p.attention?'Nên đối chiếu với PDF':'Có nội dung đầu ra')));if(p.reason)info.append(el('small',p.reason));
    const buttons=el('div',undefined,'page-actions');buttons.append(button('Xem PDF',()=>{showSourcePage(p.page);$('#review-layout').dataset.tab='pdf';$('#review-layout').scrollIntoView({block:'start'});}));
    if(editablePages()){buttons.append(button('Nhập bổ sung',()=>recoveryEditor(p.page,'nhap_tay')),button('Trích lại trang',()=>recoveryEditor(p.page,'trich_lai')));if(p.decision)buttons.append(button('Hoàn tác',()=>undoPage(p.page)));else buttons.append(button('Loại',()=>excludePages([p.page]),'page-danger'));}
    row.append(check,info,buttons);list.append(row);
  }
  if(!pages.length)list.append(el('p','Không có trang trong nhóm này.'));pagePanel.append(list);
  const nav=el('div',undefined,'chunk-pagination');nav.append(el('span',pages.length+' trang · trang danh sách '+pageListNumber+'/'+(Math.ceil(pages.length/20)||1)));
  const prev=button('← Trước',()=>{pageListNumber--;renderPagePanel();}),next=button('Sau →',()=>{pageListNumber++;renderPagePanel();});prev.disabled=pageListNumber===1;next.disabled=pageListNumber>=Math.ceil(pages.length/20);nav.append(prev,next);pagePanel.append(nav);
}

function dialogShell(title){dialog.replaceChildren();delete dialog.dataset.task;const close=button('Đóng',()=>dialog.close());const heading=el('div',undefined,'dialog-heading');heading.append(el('h2',title),close);dialog.append(heading);if(!dialog.open)dialog.showModal();return dialog;}
function dialogSource(page){const pane=el('div',undefined,'dialog-source'),img=el('img');img.src='/api/admin/jobs/'+activeJob.ma_tac_vu+'/page/'+page;img.alt='PDF gốc trang '+page;const canvas=el('div',undefined,'dialog-source-canvas');canvas.append(img);const slider=el('input');slider.type='range';slider.min=100;slider.max=250;slider.value=100;slider.setAttribute('aria-label','Phóng to ảnh trang nguồn');slider.oninput=()=>img.style.width=slider.value+'%';const label=el('label','Phóng to trang '+page);label.append(slider);pane.append(label,canvas);return pane;}
function labelled(name,input){const label=el('label',name);label.append(input);return label;}
function adoptJob(job){const filter=$('#chunk-pdf-page').value,query=$('#chunk-search').value,mode=$('#chunk-mode').value;activeJob=job;renderChunks(job);$('#chunk-pdf-page').value=filter;$('#chunk-search').value=query;$('#chunk-mode').value=mode;renderChunkPage();}
async function excludePages(pages){
  if(!pages.length)return;try{await flushPreparation();}catch(e){notice(e.message);return;}
  dialogShell('Loại '+pages.length+' trang khỏi KB');const affected=activeJob.ket_qua.chunks.filter(c=>!c.excluded&&c.provenance.some(p=>pages.includes(p.page_no))).length;
  dialog.append(el('p','Trang '+pages.slice(0,10).join(', ')+(pages.length>10?'…':'')+' · '+affected+' đoạn hiện tại liên quan sẽ không dùng. Đoạn liên quan nhiều trang cũng bị loại để tránh giữ nội dung thiếu nguồn. PDF gốc vẫn được giữ.'));
  const reason=el('textarea');reason.maxLength=2000;reason.rows=3;dialog.append(labelled('Lý do loại trang',reason));const status=el('p',undefined,'error');status.setAttribute('role','status');
  const save=button('Xác nhận loại khỏi KB',async()=>{if(reason.value.trim().length<5){status.textContent='Nhập lý do ít nhất 5 ký tự.';return;}save.disabled=true;try{const result=await post('/jobs/'+activeJob.ma_tac_vu+'/pages/decision',{...pageContext(),pages,action:'loai',reason:reason.value});adoptJob(result);pageSelection.clear();dialog.close();notice('Đã loại '+pages.length+' trang khỏi KB. Có thể hoàn tác trước khi tạo bản nháp.');}catch(e){status.textContent=e.message;save.disabled=false;}},'page-danger');dialog.append(save,status);
}
async function undoPage(page){try{await flushPreparation();const result=await post('/jobs/'+activeJob.ma_tac_vu+'/pages/decision',{...pageContext(),pages:[page],action:'hoan_tac',reason:'Hoàn tác quyết định trang theo yêu cầu quản trị.'});adoptJob(result);notice('Đã hoàn tác trang '+page+'. Nếu trang còn lỗi, bản nháp sẽ bị chặn lại.');}catch(e){notice(e.message);}}

async function recoveryEditor(page,kind){
  try{await flushPreparation();}catch(e){notice(e.message);return;}
  dialogShell((kind==='nhap_tay'?'Nhập nội dung theo PDF · ':'Trích lại riêng ')+'trang '+page);
  const work=el('div',undefined,'dialog-workbench'),form=el('div');work.append(dialogSource(page),form);dialog.append(work);
  form.append(el('p','Kết quả mới cần xem trước và chấp nhận. Nội dung đang dùng không bị ghi đè khi xử lý thất bại.'));
  const text=el('textarea');text.rows=15;text.maxLength=60000;let mode;
  if(kind==='nhap_tay'){
    text.value=activeJob.ket_qua.blocks.filter(b=>String(b.id).startsWith('page:'+page+':')&&b.route==='manual').map(b=>b.text).join('\n');
    form.append(labelled('Nội dung đúng theo trang PDF',text));const file=el('input');file.type='file';file.accept='.txt,text/plain';form.append(labelled('Hoặc nhập tệp TXT UTF-8',file));file.onchange=async()=>{if(!file.files[0])return;const content=await file.files[0].text();if(content.includes('\uFFFD')){notice('Tệp có ký tự lỗi. Lưu lại bằng UTF-8 rồi nhập lại.');return;}if(content.length>60000){notice('Giới hạn 60.000 ký tự mỗi trang.');return;}text.value=content.replace(/^\uFEFF/,'');};
    form.append(el('small','Giữ đúng thứ tự đọc, số và đơn vị. Với sơ đồ, cần thể hiện đúng các nhánh; nếu không thể đối chiếu đáng tin cậy thì loại trang.'));
  }else{mode=el('select');for(const [value,label]of [['auto','Tự động'],['off','Chỉ đọc chữ gốc'],['force','OCR toàn trang']]){const option=el('option',label);option.value=value;mode.append(option);}form.append(labelled('Phương pháp xử lý',mode));}
  const reason=el('textarea');reason.rows=2;reason.maxLength=2000;form.append(labelled('Lý do phục hồi',reason));const status=el('p',undefined,'error');status.setAttribute('role','status');
  const queue=button(kind==='nhap_tay'?'Chia đoạn và xem trước':'Chạy riêng trang này',async()=>{if(reason.value.trim().length<5||kind==='nhap_tay'&&text.value.trim().length<10){status.textContent='Nhập lý do ít nhất 5 ký tự; nội dung bổ sung ít nhất 10 ký tự.';return;}queue.disabled=true;try{const result=await post('/jobs/'+activeJob.ma_tac_vu+'/pages/'+page+'/recover',{...pageContext(),kind,mode:mode?.value||'auto',text:kind==='nhap_tay'?text.value:null,reason:reason.value});dialogShell('Đang chuẩn bị trang '+page);dialog.dataset.task=result.task;dialog.append(el('p','Tác vụ được lưu trong hàng đợi. Có thể đóng hộp thoại và quay lại xem kết quả.'));await pollPageTasks();}catch(e){status.textContent=e.message;queue.disabled=false;}});form.append(queue,status);
}
const taskBox=el('section',undefined,'page-tasks');pagePanel.after(taskBox);
function renderPageTasks(){
  taskBox.replaceChildren();const tasks=activeJob.page_tasks||[];if(!tasks.length)return;taskBox.append(el('h3','Phục hồi trang'));taskPage=Math.max(1,Math.min(taskPage,Math.ceil(tasks.length/10)));
  for(const task of tasks.slice((taskPage-1)*10,taskPage*10)){const row=el('div',undefined,'page-task-row');row.append(el('strong','Trang '+task.so_trang+' · '+(task.loai==='nhap_tay'?'Nhập bổ sung':'Trích lại')));const name={cho_xu_ly:'Đang chờ worker',dang_xu_ly:'Đang xử lý 1 trang',san_sang:'Có kết quả · chờ chấp nhận',loi:'Thất bại · bản cũ được giữ'};row.append(el('span',name[task.trang_thai]));if(['cho_xu_ly','dang_xu_ly'].includes(task.trang_thai)){const progress=el('progress');progress.setAttribute('aria-label','Đang xử lý trang '+task.so_trang);row.append(progress);}if(task.trang_thai==='san_sang')row.append(button('Xem kết quả',()=>viewPageTask(task.ma_tac_vu_trang)));if(task.thong_bao_loi)row.append(el('small',task.thong_bao_loi));taskBox.append(row);}
  if(tasks.length>10){const nav=el('div',undefined,'chunk-pagination'),prev=button('← Trước',()=>{taskPage--;renderPageTasks();}),next=button('Sau →',()=>{taskPage++;renderPageTasks();});prev.disabled=taskPage===1;next.disabled=taskPage>=Math.ceil(tasks.length/10);nav.append(el('span',tasks.length+' tác vụ · trang '+taskPage+'/'+Math.ceil(tasks.length/10)),prev,next);taskBox.append(nav);}
}
async function pollPageTasks(){
  clearTimeout(pagePollTimer);if(view!=='detail'||$('#workspace').hidden||!activeJob?.quality)return;const id=activeJob.ma_tac_vu;
  try{const job=await api('/jobs/'+id);if(activeJob.ma_tac_vu!==id)return;activeJob.page_tasks=job.page_tasks;renderPageTasks();const task=job.page_tasks.find(t=>String(t.ma_tac_vu_trang)===dialog.dataset.task);if(dialog.open&&task&&['san_sang','loi'].includes(task.trang_thai)){if(task.trang_thai==='san_sang')await viewPageTask(task.ma_tac_vu_trang);else{dialogShell('Không phục hồi được trang '+task.so_trang);dialog.append(el('p',task.thong_bao_loi));}}if(job.page_tasks.some(t=>['cho_xu_ly','dang_xu_ly'].includes(t.trang_thai)))pagePollTimer=setTimeout(pollPageTasks,2500);}catch(e){notice(e.message);pagePollTimer=setTimeout(pollPageTasks,5000);}
}
async function viewPageTask(id){
  try{
    const task=await api('/jobs/'+activeJob.ma_tac_vu+'/page-tasks/'+id);if(task.status!=='san_sang'){notice(task.error||'Kết quả chưa sẵn sàng.');return;}
    dialogShell('Đối chiếu bản phục hồi · trang '+task.page);const work=el('div',undefined,'dialog-workbench'),preview=el('div');work.append(dialogSource(task.page),preview);dialog.append(work);const report=task.result;let number=1;
    const chunks=el('div'),nav=el('div',undefined,'chunk-pagination');preview.append(el('p',report.chunks.length+' đoạn tạo tự động · chưa dùng cho KB trước khi chấp nhận'),chunks,nav);
    function render(){chunks.replaceChildren();report.chunks.slice((number-1)*10,number*10).forEach(c=>chunks.append(el('p',c.text,'recovery-text')));nav.replaceChildren(el('span','Trang đoạn '+number+'/'+(Math.ceil(report.chunks.length/10)||1)));const prev=button('← Trước',()=>{number--;render();}),next=button('Sau →',()=>{number++;render();});prev.disabled=number===1;next.disabled=number>=Math.ceil(report.chunks.length/10);nav.append(prev,next);}render();
    const blocked=report.issues?.length||report.empty_pages_requiring_review?.length||!report.chunks.some(ragEligible);if(blocked)preview.append(el('p','Bản phục hồi còn thiếu nội dung/lỗi. Không thể chấp nhận; nhập bổ sung, trích lại hoặc loại trang.','error'));
    const check=el('input');check.type='checkbox';const label=el('label',undefined,'check');label.append(check,el('span','Tôi đã đối chiếu nội dung, thứ tự đọc và các nhánh/bảng với PDF gốc.'));preview.append(label);const status=el('p',undefined,'error');status.setAttribute('role','status');
    const accept=button('Chấp nhận nội dung trang '+task.page,async()=>{if(!check.checked){status.textContent='Xác nhận đối chiếu trước khi chấp nhận.';return;}accept.disabled=true;try{await flushPreparation();const job=await post('/jobs/'+activeJob.ma_tac_vu+'/page-tasks/'+id+'/accept',{...pageContext(),result_hash:task.result_hash,checked:true});adoptJob(job);dialog.close();notice('Đã chấp nhận bản phục hồi trang '+task.page+'. Nội dung gốc và lịch sử vẫn được giữ.');}catch(e){status.textContent=e.message;accept.disabled=false;}});accept.disabled=!!blocked||!editablePages();preview.append(accept,status);
  }catch(e){notice(e.message);}
}
