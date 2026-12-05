/* Source review first. JSON and chunk identifiers remain advanced tools. */
let questionTimer=null,questionEpoch=0,questionDirty=false;
window.guardQuestions=()=>!questionDirty||confirm('Có câu hỏi chưa lưu. Rời trang và bỏ các thay đổi này?');
window.disposeQuestions=()=>{clearTimeout(questionTimer);questionEpoch++;questionDirty=false;};
window.addEventListener('admin-session',()=>{clearTimeout(questionTimer);questionEpoch++;questionDirty=false;});
window.renderQuestionEditor=async(box,item,reload)=>{
  clearTimeout(questionTimer);const epoch=++questionEpoch;questionDirty=false;
  const endpoint='/versions/'+encodeURIComponent(item.ma_phien_ban),locked=!!item.ten_collection||item.da_thu_hoi;
  let draft=null,content={calibration:[],evaluation:[]},split='calibration',number=1,working=false;
  const section=el('section',undefined,'question-workbench');box.append(section);
  const heading=el('div',undefined,'question-heading');heading.append(el('h3','Chuẩn bị câu hỏi kiểm định'));
  const generate=el('button','Tạo bộ câu hỏi gợi ý từ tài liệu'),blank=el('button','Tự soạn câu hỏi','quiet');generate.type=blank.type='button';heading.append(generate);section.append(heading,el('p','Trợ lý đề xuất câu hỏi và nguồn liên quan. Cần tối thiểu 20 vị trí nguồn đủ nội dung ở các trang khác nhau để tạo hai tập kiểm định. Bạn đọc, chỉnh sửa và đối chiếu trước khi chạy. Các câu “cần từ chối” phải được kiểm tra trên toàn bộ kho.'));
  const status=el('p',undefined,'question-status');status.setAttribute('role','status');section.append(status,blank);
  const editor=el('div');section.append(editor);
  const sourceDialog=el('dialog',undefined,'question-source-dialog');section.append(sourceDialog);
  const tools=el('div',undefined,'question-tools'),filter=el('select'),count=el('span');filter.setAttribute('aria-label','Chọn tập câu hỏi');
  for(const [value,label]of [['calibration','Tập hiệu chỉnh ngưỡng'],['evaluation','Tập đánh giá độc lập']]){const o=el('option',label);o.value=value;filter.append(o);}tools.append(filter,count);editor.append(tools);
  const rows=el('div');editor.append(rows);const nav=el('div',undefined,'chunk-pagination');editor.append(nav);
  const add=el('button','Thêm câu hỏi','quiet');add.type='button';editor.append(add);
  const controls=el('div',undefined,'question-save'),save=el('button','Lưu bộ câu hỏi','quiet'),saveState=el('span');save.type='button';controls.append(save,saveState);editor.append(controls);
  const checkLabel=el('label',undefined,'check'),checked=el('input');checked.type='checkbox';checkLabel.append(checked,el('span','Tôi đã đối chiếu câu hỏi và các nguồn hỗ trợ, kiểm tra câu cần từ chối và tránh câu gần trùng giữa hai tập.'));editor.append(checkLabel);
  const advanced=el('details',undefined,'question-advanced');advanced.append(el('summary','Tùy chọn nâng cao: JSON và cấu hình truy xuất'));
  const file=el('input');file.type='file';file.accept='.json,application/json';const fileLabel=el('label','Nhập bộ câu hỏi JSON');fileLabel.append(file);advanced.append(fileLabel);
  const download=el('button','Xuất bộ câu hỏi JSON','quiet');download.type='button';advanced.append(download);
  const candidate=el('a','Tải candidate và mã chunk ↗');candidate.href='/api/admin'+endpoint+'/candidate';advanced.append(candidate);
  const rerankLabel=el('label',undefined,'check'),reranker=el('input');reranker.type='checkbox';reranker.checked=item.bao_cao?.retrieval_config?.mode==='rerank';rerankLabel.append(reranker,el('span','Thử BGE reranker và hiệu chỉnh ngưỡng riêng.'));advanced.append(rerankLabel,el('p','Mỗi tập cần ít nhất 10 câu có nguồn và 10 câu cần từ chối. Tập hiệu chỉnh chọn ngưỡng; tập đánh giá đo chất lượng với ngưỡng đã chọn.','footnote'));section.append(advanced);
  const evaluationGpu=gpuIndexOption(advanced,item.ma_phien_ban);
  const run=el('button',item.bao_cao?'Kiểm định lại':'Chạy kiểm định truy xuất');run.type='button';section.append(run);
  function alive(){return epoch===questionEpoch&&view==='versions'&&!$('#workspace').hidden;}
  function counts(){return Object.fromEntries(['calibration','evaluation'].map(s=>[s,{positive:content[s].filter(c=>c.expected_ids.length).length,negative:content[s].filter(c=>!c.expected_ids.length).length}]));}
  function readiness(){const c=counts();return ['calibration','evaluation'].every(s=>c[s].positive>=10&&c[s].negative>=10);}
  function flags(){const disabled=locked||working||draft?.status==='dang_tao';generate.disabled=blank.disabled=save.disabled=add.disabled=file.disabled=reranker.disabled=checked.disabled=disabled;rows.querySelectorAll('textarea,select,button').forEach(x=>x.disabled=disabled);run.disabled=disabled||!checked.checked||!readiness();saveState.textContent=questionDirty?'Có thay đổi chưa lưu':draft?'Đã lưu trên server':'';}
  function dirty(){questionDirty=true;checked.checked=false;flags();}
  function progress(){status.textContent=draft?.status==='dang_tao'?'Đang tạo gợi ý từ tài liệu… '+draft.progress+'/40 câu đã xử lý. Có thể quay lại sau.':draft?.status==='loi'?draft.error:content.calibration.length+content.evaluation.length?'Bộ câu hỏi gợi ý chưa được xác nhận. Kiểm tra nội dung và nguồn trước khi chạy.':'Tạo gợi ý hoặc tự soạn để bắt đầu.';flags();}
  function render(){
    rows.replaceChildren();number=Math.max(1,Math.min(number,Math.ceil(content[split].length/5)||1));filter.value=split;
    const c=counts();count.textContent=c[split].positive+' câu có nguồn · '+c[split].negative+' câu cần từ chối';
    content[split].slice((number-1)*5,number*5).forEach((q,offset)=>{
      const index=(number-1)*5+offset,row=el('article',undefined,'question-row');rows.append(row);
      const title=el('div',undefined,'question-row-heading');title.append(el('strong','Câu '+(index+1)));
      const remove=el('button','Xóa câu','quiet danger');remove.type='button';remove.disabled=locked||draft?.status==='dang_tao';remove.onclick=()=>{content[split].splice(index,1);dirty();render();};title.append(remove);row.append(title);
      const label=el('label','Câu hỏi'),text=el('textarea');text.rows=2;text.maxLength=1600;text.value=q.question;text.disabled=locked||draft?.status==='dang_tao';label.append(text);row.append(label);text.oninput=()=>{q.question=text.value;dirty();};
      const mode=el('select');mode.setAttribute('aria-label','Kết quả mong đợi của câu '+(index+1));for(const [value,name]of [['source','Có nguồn hỗ trợ'],['refuse','Cần từ chối vì thiếu căn cứ']]){const o=el('option',name);o.value=value;mode.append(o);}mode.value=q.expected_ids.length?'source':'refuse';mode.disabled=text.disabled;row.append(mode);
      const source=el('div',undefined,'question-evidence');row.append(source);
      async function evidence(){
        source.replaceChildren();if(!q.expected_ids.length){source.append(el('p','Đối chiếu toàn bộ kho để xác nhận câu này không có đủ nguồn trả lời. Đây chưa phải kết luận của hệ thống.'));return;}
        source.append(el('p','Đang tải nguồn…'));
        try{const result=await api(endpoint+'/question-sources?ids='+encodeURIComponent(q.expected_ids.join(',')));if(!alive()||!row.isConnected)return;source.replaceChildren();for(const s of result.items){const details=el('details');details.open=true;details.append(el('summary',s.title+' · trang '+s.pages.join(', ')),el('p',s.text));const link=el('a','Mở nguồn chính thức ↗');link.href=s.url;link.target='_blank';link.rel='noopener noreferrer';details.append(link);const del=el('button','Bỏ nguồn này','quiet');del.type='button';del.disabled=text.disabled;del.onclick=()=>{q.expected_ids=q.expected_ids.filter(id=>id!==s.id);dirty();mode.value=q.expected_ids.length?'source':'refuse';evidence();};details.append(del);source.append(details);}}
        catch(e){source.replaceChildren(el('p',e.message,'error'));}
      }
      const pick=el('button','Tìm / thêm nguồn hỗ trợ','quiet');pick.type='button';pick.disabled=text.disabled;pick.onclick=()=>sourcePicker(q,()=>{mode.value=q.expected_ids.length?'source':'refuse';dirty();evidence();});row.append(pick);
      mode.onchange=()=>{if(mode.value==='refuse'){q.expected_ids=[];dirty();evidence();}else if(!q.expected_ids.length){sourcePicker(q,()=>{dirty();evidence();},()=>mode.value=q.expected_ids.length?'source':'refuse');}};evidence();
    });
    if(!content[split].length)rows.append(el('p','Chưa có câu hỏi trong tập này.'));
    nav.replaceChildren(el('span','Trang '+number+'/'+(Math.ceil(content[split].length/5)||1)));const prev=el('button','← Trước','quiet'),next=el('button','Sau →','quiet');prev.type=next.type='button';prev.disabled=number===1;next.disabled=number>=Math.ceil(content[split].length/5);prev.onclick=()=>{number--;render();};next.onclick=()=>{number++;render();};nav.append(prev,next);progress();
  }
  function sourcePicker(q,onChange,onClose=()=>{}){
    sourceDialog.replaceChildren();sourceDialog.append(el('h3','Chọn nguồn thực sự hỗ trợ câu hỏi'),el('p',q.question));const close=el('button','Đóng','quiet');close.type='button';close.onclick=()=>sourceDialog.close();sourceDialog.append(close);sourceDialog.onclose=onClose;
    const search=el('input');search.type='search';search.placeholder='Tìm trong nội dung tài liệu';search.setAttribute('aria-label','Tìm nguồn cho câu hỏi');const results=el('div'),paging=el('div',undefined,'chunk-pagination');sourceDialog.append(search,results,paging);let page=1,sequence=0;
    async function find(){const request=++sequence;results.replaceChildren(el('p','Đang tìm…'));try{const result=await api(endpoint+'/question-sources?query='+encodeURIComponent(search.value)+'&page='+page);if(request!==sequence||!alive())return;page=result.page;results.replaceChildren();for(const s of result.items){const d=el('details');d.append(el('summary',s.title+' · trang '+s.pages.join(', ')),el('p',s.text));const choose=el('button',q.expected_ids.includes(s.id)?'Đã chọn':'Thêm nguồn này','quiet');choose.type='button';choose.disabled=q.expected_ids.includes(s.id)||q.expected_ids.length>=10;choose.onclick=()=>{q.expected_ids.push(s.id);choose.disabled=true;choose.textContent='Đã chọn';onChange();};d.append(choose);results.append(d);}if(!result.total)results.append(el('p','Không tìm thấy đoạn phù hợp.'));paging.replaceChildren(el('span',result.total+' đoạn · trang '+page+'/'+(Math.ceil(result.total/10)||1)));const prev=el('button','← Trước','quiet'),next=el('button','Sau →','quiet');prev.type=next.type='button';prev.disabled=page===1;next.disabled=page>=Math.ceil(result.total/10);prev.onclick=()=>{page--;find();};next.onclick=()=>{page++;find();};paging.append(prev,next);}catch(e){results.replaceChildren(el('p',e.message,'error'));}}
    search.onchange=()=>{page=1;find();};sourceDialog.showModal();find();
  }
  async function persist(){const r=await api(endpoint+'/questions',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_hash:draft?.hash||null,content})});draft=r.draft;questionDirty=false;flags();return draft;}
  save.onclick=async()=>{working=true;flags();try{await persist();status.textContent='Đã lưu bộ câu hỏi. Chưa chạy kiểm định.';}catch(e){notice(e.message);}finally{working=false;flags();}};
  filter.onchange=()=>{split=filter.value;number=1;render();};checked.onchange=flags;
  add.onclick=()=>{if(content.calibration.length+content.evaluation.length>=200){notice('Giới hạn 200 câu.');return;}content[split].push({question:'',expected_ids:[]});number=Math.ceil(content[split].length/5);dirty();render();};
  blank.onclick=()=>{if(content.calibration.length+content.evaluation.length&&!confirm('Thay bộ câu hỏi đang xem bằng bộ trống? Chỉ thay trên server khi lưu.'))return;content={calibration:[],evaluation:[]};dirty();render();};
  file.onchange=async()=>{try{if(!file.files[0])return;if(file.files[0].size>256*1024)throw Error('Bộ câu hỏi tối đa 256 KB.');const suite=JSON.parse(await file.files[0].text());for(const s of ['calibration','evaluation'])if(!Array.isArray(suite[s])||suite[s].some(q=>typeof q.question!=='string'||!Array.isArray(q.expected_ids)||q.expected_ids.some(id=>typeof id!=='string')))throw Error('JSON chưa đúng định dạng câu hỏi.');content={calibration:suite.calibration,evaluation:suite.evaluation};dirty();render();}catch(e){notice(e.message);}};
  download.onclick=()=>{const blob=new Blob([JSON.stringify({schema_version:1,reviewed_by:$('#account').textContent,...content},null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download='cau-hoi-kiem-dinh.json';a.click();URL.revokeObjectURL(url);};
  async function poll(){if(!alive())return;try{const r=await api(endpoint+'/questions');if(!alive())return;draft=r.draft;if(draft?.status==='dang_tao'){progress();questionTimer=setTimeout(poll,3000);}else{content=structuredClone(draft?.content||{calibration:[],evaluation:[]});checked.checked=false;render();}}catch(e){status.textContent=e.message;}}
  generate.onclick=async()=>{if((questionDirty||content.calibration.length+content.evaluation.length)&&!confirm('Tạo lại gợi ý? Kết quả thành công sẽ thay bộ hiện tại và cần đối chiếu lại.'))return;working=true;status.classList.remove('error');status.textContent='Đang gửi yêu cầu tạo gợi ý…';flags();try{await post(endpoint+'/questions/generate',{expected_hash:draft?.hash||null});questionDirty=false;checked.checked=false;await poll();}catch(e){status.textContent=e.message;status.classList.add('error');status.scrollIntoView({block:'nearest',behavior:'smooth'});}finally{working=false;flags();}};
  run.onclick=async()=>{if(!checked.checked||!readiness())return;working=true;flags();run.textContent='Đang kiểm định truy xuất…';try{await persist();await post(endpoint+'/evaluate',{suite:{schema_version:1,reviewed_by:$('#account').textContent,...content},draft_hash:draft.hash,source_checked:true,use_reranker:reranker.checked,use_gpu_embedding:evaluationGpu.checked});questionDirty=false;await reload();notice('Đã lưu kết quả truy xuất. Đối chiếu câu trả lời trước khi công bố.');}catch(e){notice(e.message);run.textContent='Chạy lại kiểm định';}finally{working=false;flags();}};
  try{const r=await api(endpoint+'/questions');if(!alive())return;draft=r.draft;content=structuredClone(draft?.content||content);render();if(draft?.status==='dang_tao')questionTimer=setTimeout(poll,3000);}catch(e){status.textContent=e.message;generate.disabled=true;}
};
