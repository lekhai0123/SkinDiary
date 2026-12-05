let versions=[];

function gpuIndexOption(parent,version){
  const label=el('label',undefined,'check'),input=el('input'),note=el('p','Đang kiểm tra tài nguyên…','footnote');
  input.type='checkbox';input.disabled=true;label.append(input,el('span','Dành GPU tạm thời cho embedding khi lập chỉ mục.'));parent.append(label,note);
  api('/versions/'+encodeURIComponent(version)+'/resource-plan').then(plan=>{
    const free=plan.gpu.free_bytes==null?'không đọc được':(plan.gpu.free_bytes/1024**3).toFixed(1)+' GiB';
    const ram=plan.system_ram?.free_bytes==null?'không đọc được':(plan.system_ram.free_bytes/1024**3).toFixed(1)+' GiB';
    const blockers=plan.gpu_indexing_blockers||[];let availability;
    if(plan.gpu_indexing_available)availability='Khi chọn, reranker tạm chuyển sang CPU rồi tự khôi phục.';
    else if(blockers.includes('insufficient_system_memory'))availability='Đang khóa: không đủ RAM trống để chuyển model an toàn.';
    else availability='Đang khóa: model service chưa bật điều khiển thiết bị an toàn.';
    note.textContent='Candidate '+plan.chunk_count+' đoạn · RAM trống '+ram+' · VRAM trống '+free+'. '+availability;
    input.disabled=!plan.gpu_indexing_available;
  }).catch(()=>{note.textContent='Không đọc được trạng thái tài nguyên; GPU indexing bị khóa.';});
  return input;
}

function versionState(item){
  if(item.ten_collection)return 'Đang phục vụ app';
  if(item.da_thu_hoi)return 'Đã thu hồi';
  if(!item.bao_cao)return 'Chưa kiểm định truy xuất';
  if(!item.bao_cao.retrieval_passed)return 'Cần xử lý kết quả truy xuất';
  if(!item.bao_cao_cau_tra_loi)return 'Cần đối chiếu câu trả lời';
  if(!item.nguoi_xac_nhan)return 'Chờ xác nhận câu trả lời';
  if(!item.rights_ready)return 'Cần xác nhận nguồn';
  return 'Sẵn sàng công bố';
}
function nextStep(item){
  if(item.ten_collection)return 'Đã được công bố cho ứng dụng.';
  if(item.da_thu_hoi)return 'Phiên bản đã thu hồi.';
  if(!item.bao_cao?.retrieval_passed)return 'Chuẩn bị bộ câu hỏi và chạy kiểm định truy xuất.';
  if(!item.bao_cao_cau_tra_loi)return 'Tạo câu trả lời mẫu rồi đối chiếu câu trả lời và nguồn.';
  if(!item.nguoi_xac_nhan)return 'Xem hết câu trả lời mẫu, sau đó lưu xác nhận kiểm định.';
  if(!item.rights_ready)return item.ten_ban_phat_hanh?'Xác nhận nguồn trên từng tài liệu trong phiên bản.':'Ghi nhận căn cứ nguồn để mở bước công bố.';
  return 'Các bước đã đủ. Công bố phiên bản cho ứng dụng.';
}
function stepIndex(item){
  if(item.ten_collection)return 4;
  if(!item.bao_cao?.retrieval_passed)return 0;
  if(!item.bao_cao_cau_tra_loi||!item.nguoi_xac_nhan)return 1;
  if(!item.rights_ready)return 2;
  return 3;
}
function addWorkflow(box,item){
  const labels=['Kiểm định truy xuất','Đối chiếu câu trả lời','Xác nhận nguồn','Công bố cho app'];
  const done=[!!item.bao_cao?.retrieval_passed,!!item.nguoi_xac_nhan,!!item.rights_ready,!!item.ten_collection];
  const current=stepIndex(item),list=el('ol',undefined,'kb-workflow');
  labels.forEach((label,index)=>{
    const state=done[index]?'complete':index===current?'current':'pending';
    const row=el('li',undefined,'kb-step '+state);row.append(el('span',String(index+1),'kb-step-number'),el('span',label,'kb-step-label'),el('span',done[index]?'Hoàn tất':index===current?'Đang làm':'Chưa đến','kb-step-state'));list.append(row);
  });
  box.append(list);
  const callout=el('section',undefined,'kb-next-step');
  callout.append(el('span',item.ten_collection?'ĐÃ CÔNG BỐ':'BƯỚC TIẾP THEO','eyebrow'),el('p',nextStep(item)));
  box.append(callout);
}
function renderScoreRows(parent,values){
  const definitions=[
    {label:'Tìm thấy nguồn được gán nhãn',rate:'hit_at_4',count:'hit_count',denominator:'positive_count',help:'Trong câu có nguồn, có ít nhất một đoạn được gán nhãn trong kết quả.'},
    {label:'Chấp nhận câu cần từ chối',rate:'false_accept_rate',count:'false_accept_count',denominator:'negative_count',help:'Trong câu không có đủ nguồn, có đoạn nào vượt ngưỡng truy xuất không.'},
    {label:'Độ chính xác đoạn trả về',rate:'precision_at_returned',count:'relevant_count',denominator:'returned_count',help:'Số đoạn khớp nhãn chia cho tổng đoạn trả về ở các câu có nguồn.'}
  ];
  for(const metric of definitions){
    const row=el('div',undefined,'qa-result-row'),label=el('div');
    label.append(el('strong',metric.label),el('small',metric.help));
    const rate=values?.[metric.rate],denom=values?.[metric.denominator];let result='—';
    if(Number.isFinite(rate)){
      const numerator=Number.isFinite(values?.[metric.count])?values[metric.count]:Number.isFinite(denom)?Math.round(rate*denom):null;
      result=numerator!==null&&Number.isFinite(denom)?`${numerator}/${denom} · ${Math.round(rate*100)}%`:`${Math.round(rate*100)}%`;
    }
    row.append(label,el('b',result));parent.append(row);
  }
}

function buildBundle(box,documents){
  if(!documents.length)return;
  const disclosure=el('details',undefined,'bundle-builder');
  disclosure.append(el('summary','Tạo phiên bản từ tài liệu đã duyệt'));
  const form=el('form');const titleLabel=el('label','Tên phiên bản');const title=el('input');
  title.required=true;title.minLength=3;title.maxLength=200;title.placeholder='Ví dụ: Hướng dẫn da liễu · 2023';titleLabel.append(title);form.append(titleLabel);
  const choices=el('fieldset');choices.append(el('legend','Chọn tài liệu đưa vào'));
  const inputs=[];
  for(const document of documents){
    const label=el('label',undefined,'check'),checkbox=el('input');checkbox.type='checkbox';checkbox.value=document.ma_phien_ban;inputs.push(checkbox);
    label.append(checkbox,el('span',document.ten_tai_lieu||document.ma_phien_ban));choices.append(label);
  }
  form.append(choices,el('p','Phiên bản mới cần kiểm định lại; không tự kế thừa trạng thái công bố.','footnote'));
  const submit=el('button','Tạo phiên bản');submit.type='submit';form.append(submit);
  form.onsubmit=async event=>{
    event.preventDefault();const selected=inputs.filter(i=>i.checked).map(i=>i.value);
    if(!selected.length){notice('Chọn ít nhất một tài liệu.');return;}
    submit.disabled=true;
    try{const result=await post('/bundles',{title:title.value,versions:selected});await loadVersions(result.version);notice('Đã tạo phiên bản. Tiếp tục theo các bước kiểm định bên dưới.');}
    catch(error){notice(error.message);submit.disabled=false;}
  };
  disclosure.append(form);box.append(disclosure);
}

async function loadVersions(selectedVersion){
  if(!window.guardQuestions())return;window.disposeQuestions();
  try{
    versions=(await api('/versions')).items;const box=$('#versions-list');box.replaceChildren();$('#version-detail').hidden=true;
    if(!versions.length){
      const empty=el('div',undefined,'empty');empty.append(el('h2','Chưa có phiên bản để kiểm định.'),el('p','Trước tiên, đối chiếu tài liệu trong mục Tài liệu nguồn rồi tạo bản nháp RAG.'));box.append(empty);return;
    }
    const documents=versions.filter(v=>!v.ten_ban_phat_hanh&&!v.da_thu_hoi);
    buildBundle(box,documents);
    const heading=el('h2','Các phiên bản');heading.className='kb-list-heading';box.append(heading);
    for(const item of versions){
      const row=el('button',undefined,'version-row'),title=el('div');
      title.append(el('strong',item.ten_ban_phat_hanh||item.ten_tai_lieu||'Phiên bản KB'),el('small',item.ten_ban_phat_hanh?item.members.length+' tài liệu':item.ma_phien_ban));
      row.append(title,el('span',versionState(item),'badge'),el('span',nextStep(item),'version-next'));
      row.onclick=()=>renderVersion(item);box.append(row);
    }
    if(selectedVersion){const item=versions.find(v=>v.ma_phien_ban===selectedVersion);if(item)renderVersion(item);}
  }catch(error){notice(error.message);}
}

function renderVersion(item){
  if(!window.guardQuestions())return;
  const box=$('#version-detail');box.hidden=false;box.replaceChildren();
  const heading=el('header',undefined,'kb-version-heading'),copy=el('div');
  copy.append(el('span','PHIÊN BẢN KIẾN THỨC','eyebrow'),el('h2',item.ten_ban_phat_hanh||item.ten_tai_lieu||'Phiên bản KB'),el('p',versionState(item),'badge'));
  heading.append(copy);box.append(heading);addWorkflow(box,item);

  if(item.members?.length){
    const sourceList=el('details',undefined,'kb-secondary');sourceList.append(el('summary',item.members.length+' tài liệu trong phiên bản'));
    const list=el('ul');
    for(const member of item.members){
      const document=versions.find(v=>v.ma_phien_ban===member.ma_phien_ban_tai_lieu),entry=el('li');
      entry.append(el('span',document?.ten_tai_lieu||member.ma_phien_ban_tai_lieu),el('small',document?.rights_ready?' · nguồn đã xác nhận':' · cần xác nhận nguồn'));
      if(document&&!document.rights_ready){const open=el('button','Mở','quiet');open.type='button';open.onclick=()=>renderVersion(document);entry.append(open);}
      list.append(entry);
    }
    sourceList.append(list);box.append(sourceList);
  }

  const report=item.bao_cao;
  if(!item.da_thu_hoi&&!item.ten_collection){
    const questionWrap=el('section',undefined,'kb-stage');
    questionWrap.append(el('h3','1. Kiểm định truy xuất'),el('p',report?.retrieval_passed?'Kết quả truy xuất đã đạt. Mở phần này nếu cần xem hoặc chỉnh bộ câu hỏi.':'Tạo bộ câu hỏi gợi ý, kiểm tra nhãn và nguồn, rồi chạy kiểm định.'));
    if(report?.retrieval_passed){
      const details=el('details',undefined,'kb-secondary');details.append(el('summary','Xem bộ câu hỏi kiểm định'));
      const editor=el('div');details.append(editor);box.append(questionWrap,details);
      window.renderQuestionEditor(editor,item,()=>loadVersions(item.ma_phien_ban));
    }else{
      box.append(questionWrap);window.renderQuestionEditor(questionWrap,item,()=>loadVersions(item.ma_phien_ban));
    }
  }

  if(report){
    const result=el('section',undefined,'qa-result');
    const evaluation=report.evaluation||{};
    result.append(el('h3','Kết quả trên tập đánh giá độc lập'));
    result.append(el('p',`${evaluation.positive_count??'—'} câu có nguồn · ${evaluation.negative_count??'—'} câu cần từ chối`,'qa-result-count'));
    const rows=el('div',undefined,'qa-result-rows');renderScoreRows(rows,evaluation);result.append(rows);
    if(!Number.isFinite(evaluation.returned_count))result.append(el('p','Báo cáo cũ chỉ lưu phần trăm cho độ chính xác đoạn, chưa lưu số đoạn khớp / tổng đoạn; các lần kiểm định mới sẽ hiện đủ tử số và mẫu số.','footnote'));
    const config=report.retrieval_config||{};
    result.append(el('p',config.mode==='rerank'?`BGE-M3 lấy ${config.candidate_k||20} ứng viên → BGE reranker → tối đa ${config.top_k||1} đoạn.`:`BGE-M3/Qdrant → tối đa ${config.top_k||4} đoạn.`,'footnote'));
    if(Number.isFinite(report.retrieval_threshold))result.append(el('p',`Ngưỡng ${report.retrieval_threshold.toFixed(3)} được chọn trên tập hiệu chỉnh rồi áp dụng nguyên trạng lên tập đánh giá.`,'footnote'));
    result.append(el('p',report.retrieval_passed?'Đạt các ngưỡng kiểm định truy xuất đã cấu hình.':'Chưa đạt ngưỡng kiểm định truy xuất.',report.retrieval_passed?'badge':'badge error'));
    result.append(el('p','Các tỷ lệ chỉ đo việc tìm đoạn nguồn trên bộ câu hỏi đã gán nhãn; chúng không xác nhận câu trả lời y khoa đúng.','footnote'));
    const calibration=el('details',undefined,'kb-secondary');calibration.append(el('summary','Xem tập hiệu chỉnh và cấu hình kỹ thuật'));
    const calibrationMetrics=report.calibration||{};calibration.append(el('p',`${calibrationMetrics.positive_count??'—'} câu có nguồn · ${calibrationMetrics.negative_count??'—'} câu cần từ chối`,'footnote'));
    const calibrationRows=el('div',undefined,'qa-result-rows');renderScoreRows(calibrationRows,calibrationMetrics);calibration.append(calibrationRows);
    calibration.append(el('p','Cổng hiện tại: tìm thấy nguồn ≥90%, chấp nhận câu cần từ chối ≤5%, độ chính xác đoạn ≥75%. Cả tập hiệu chỉnh và tập đánh giá phải đạt.','footnote'));
    calibration.append(el('pre',JSON.stringify({version:item.ma_phien_ban,report_hash:item.report_hash,policy:report.policy,report},null,2)));
    result.append(calibration);box.append(result);
  }

  if(report?.retrieval_passed){
    const answerStage=el('section',undefined,'kb-stage');answerStage.append(el('h3','2. Đối chiếu câu trả lời'),el('p','Đọc câu trả lời mẫu và mở nguồn/trang để kiểm tra trước khi xác nhận.'));
    const preview=item.bao_cao_cau_tra_loi;
    if(!preview){
      const controls=el('details',undefined,'kb-secondary');controls.append(el('summary','Tùy chọn tốc độ lập chỉ mục'));
      const previewGpu=gpuIndexOption(controls,item.ma_phien_ban);answerStage.append(controls);
      const previewButton=el('button','Tạo câu trả lời mẫu để đối chiếu');
      previewButton.onclick=async()=>{previewButton.disabled=true;previewButton.textContent='Đang tạo câu trả lời mẫu…';try{await post('/versions/'+encodeURIComponent(item.ma_phien_ban)+'/preview',{report_hash:item.report_hash,use_gpu_embedding:previewGpu.checked});await loadVersions(item.ma_phien_ban);notice('Đã tạo câu trả lời mẫu. Đối chiếu từng câu và nguồn.');}catch(error){notice(error.message);previewButton.disabled=false;previewButton.textContent='Thử tạo lại câu trả lời mẫu';}};
      answerStage.append(previewButton);
    }else{
      const samples=el('div',undefined,'answer-samples');
      for(const sample of preview.samples){
        const details=el('details'),summary=el('summary',sample.question+' · '+(sample.expected_ids.length?'Câu có nguồn':'Câu cần từ chối'));
        details.append(summary,el('p',sample.response.answer),el('small','Trạng thái: '+sample.response.status));
        for(const citation of sample.response.citations||[]){
          const link=el('a','['+citation.reference+'] '+citation.title+' · trang '+(citation.pages||[]).join(', '),'source-link');link.href=citation.url;link.target='_blank';link.rel='noopener noreferrer';details.append(link,el('p',citation.quote));
        }
        samples.append(details);
      }
      answerStage.append(samples);
      if(!item.nguoi_xac_nhan&&!item.da_thu_hoi){
        const form=el('form',undefined,'version-confirm');
        form.append(el('h4','Xác nhận sau khi đã đối chiếu'),el('p','Kiểm tra toàn bộ câu trả lời, trích dẫn và cả các câu cần từ chối.'));
        function check(text){const label=el('label',undefined,'check'),input=el('input');input.type='checkbox';input.required=true;label.append(input,el('span',text));form.append(label);return input;}
        const source=check('Tôi đã đối chiếu câu hỏi, nguồn chính thức và số trang.'),answers=check('Tôi đã kiểm tra câu trả lời, trích dẫn và hành vi từ chối.');
        const label=el('label','Ghi chú đối chiếu');const note=el('textarea');note.minLength=30;note.maxLength=4000;note.required=true;note.placeholder='Ghi các câu đã kiểm tra hoặc lỗi đã xử lý.';label.append(note);form.append(label);
        const confirmButton=el('button','Lưu xác nhận kiểm định');confirmButton.type='submit';form.append(confirmButton);
        form.onsubmit=async event=>{event.preventDefault();confirmButton.disabled=true;try{await post('/versions/'+encodeURIComponent(item.ma_phien_ban)+'/confirm',{report_hash:item.report_hash,note:note.value,source_checked:source.checked,answers_checked:answers.checked});await loadVersions(item.ma_phien_ban);notice('Đã lưu xác nhận kiểm định. Tiếp theo xác nhận nguồn và công bố.');}catch(error){notice(error.message);confirmButton.disabled=false;}};
        answerStage.append(form);
      }else if(item.nguoi_xac_nhan){answerStage.append(el('p','Đã xác nhận bởi '+item.nguoi_xac_nhan+'. '+(item.ghi_nhan_doi_chieu||''),'footnote'));}
    }
    box.append(answerStage);
  }

  const rightsStage=el('section',undefined,'kb-stage');rightsStage.append(el('h3','3. Xác nhận nguồn'),el('p','Mỗi tài liệu cần có ghi nhận căn cứ nguồn trước khi công bố.'));
  if(item.ten_ban_phat_hanh){
    rightsStage.append(el('p',item.rights_ready?'Đã ghi nhận cho tất cả tài liệu trong phiên bản.':'Còn tài liệu chưa xác nhận. Mở từng tài liệu trong danh sách phía trên để xử lý.',item.rights_ready?'badge':'error'));
  }else if(item.rights_ready){
    rightsStage.append(el('p','Đã ghi nhận bởi '+(item.rights_reviewer||'quản trị viên')+(item.rights_reviewed_on?' · '+new Date(item.rights_reviewed_on).toLocaleDateString('vi-VN'):''),'badge'),el('p',item.rights_basis||'','footnote'));
  }else if(!item.da_thu_hoi&&!item.ten_collection){
    rightsStage.append(el('p','Xác nhận quyền lưu PDF, trích xuất/chia đoạn, tạo vector và hiển thị trích dẫn. Ghi rõ căn cứ đã được xác nhận.','footnote'));
    const form=el('form',undefined,'rights-confirm');
    function scope(text){const label=el('label',undefined,'check'),input=el('input');input.type='checkbox';input.required=true;label.append(input,el('span',text));form.append(label);return input;}
    const storage=scope('Được phép lưu PDF nguồn.'),chunks=scope('Được phép trích xuất và chia đoạn.'),vectors=scope('Được phép tạo vector truy xuất.'),quotes=scope('Được phép hiển thị trích dẫn trong app.');
    const basisLabel=el('label','Căn cứ xác nhận');const basis=el('textarea');basis.minLength=30;basis.maxLength=4000;basis.required=true;basis.placeholder='Nêu văn bản, điều khoản hoặc xác nhận của đơn vị có thẩm quyền.';basisLabel.append(basis);form.append(basisLabel);
    const save=el('button','Lưu xác nhận nguồn');save.type='submit';form.append(save);
    form.onsubmit=async event=>{event.preventDefault();save.disabled=true;try{await post('/versions/'+encodeURIComponent(item.ma_phien_ban)+'/confirm-source-rights',{allow_storage:storage.checked,allow_chunking:chunks.checked,allow_vectorization:vectors.checked,allow_quoting:quotes.checked,basis:basis.value});await loadVersions(item.ma_phien_ban);notice('Đã lưu xác nhận nguồn.');}catch(error){notice(error.message);save.disabled=false;}};
    rightsStage.append(form);
  }
  box.append(rightsStage);

  const publishStage=el('section',undefined,'kb-stage');publishStage.append(el('h3','4. Công bố cho ứng dụng'));
  if(item.ten_collection)publishStage.append(el('p','Phiên bản này đang phục vụ Thư viện và Hỏi đáp.','badge'));
  else if(!item.nguoi_xac_nhan)publishStage.append(el('p','Hoàn tất đối chiếu câu trả lời trước khi công bố.','footnote'));
  else if(!item.rights_ready)publishStage.append(el('p','Hoàn tất xác nhận nguồn trước khi công bố.','footnote'));
  else if(!item.da_thu_hoi){
    const indexingOptions=el('details',undefined,'kb-secondary');indexingOptions.append(el('summary','Tùy chọn tốc độ lập chỉ mục'));
    const publishGpu=gpuIndexOption(indexingOptions,item.ma_phien_ban);publishStage.append(indexingOptions);
    const button=el('button','Công bố phiên bản cho app');
    button.onclick=async()=>{if(!confirm('Dùng phiên bản này cho Thư viện và Hỏi đáp? Phiên bản đang phục vụ sẽ được thay thế.'))return;button.disabled=true;button.textContent='Đang công bố…';try{await post('/versions/'+encodeURIComponent(item.ma_phien_ban)+'/publish',{report_hash:item.report_hash,use_gpu_embedding:publishGpu.checked});await loadVersions(item.ma_phien_ban);notice('Đã công bố. Backend đang nạp phiên bản mới.');}catch(error){notice(error.message);button.disabled=false;button.textContent='Thử công bố lại';}};
    publishStage.append(button);
  }
  box.append(publishStage);

  const advanced=el('details',undefined,'kb-secondary danger-zone');advanced.append(el('summary','Thao tác nâng cao'));
  advanced.append(el('p','Mã phiên bản: '+item.ma_phien_ban,'version-id'));
  if(!item.da_thu_hoi){
    const revoke=el('button','Thu hồi phiên bản','quiet danger');
    revoke.onclick=async()=>{const reason=prompt('Lý do thu hồi (ít nhất 5 ký tự). Các phiên bản có chứa tài liệu này cũng sẽ bị thu hồi.');if(!reason)return;try{const result=await post('/versions/'+encodeURIComponent(item.ma_phien_ban)+'/revoke',{reason});await loadVersions(item.ma_phien_ban);notice('Đã thu hồi '+result.affected_versions.length+' phiên bản liên quan.');}catch(error){notice(error.message);}};
    advanced.append(revoke);
  }
  box.append(advanced);
}

$('#nav-versions').onclick=()=>showView('versions');$('#refresh-versions').onclick=()=>loadVersions();
