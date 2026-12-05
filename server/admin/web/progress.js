function extractionEtaText(p,now=Date.now()/1000){
  if(!p||p.phase!=='extracting')return '';
  const eta=p.eta;
  if(eta?.status==='complete')return 'Đã đọc đủ trang. Đang chuẩn bị chia đoạn.';
  if(p.updated_at&&now-p.updated_at>60)return 'Ước tính đang được cập nhật theo batch đang xử lý.';
  if(!eta||eta.status!=='estimated')return 'Đang đo tốc độ từng loại trang để ước tính thời gian.';
  const low=eta.lower_seconds,high=eta.upper_seconds;
  if(!Number.isFinite(low)||!Number.isFinite(high)||low<0||high<low)return '';
  const expected=eta.expected_seconds;
  if(Number.isFinite(expected)&&expected>=low&&expected<=high){
    const point=expected<60?'dưới 1 phút':Math.ceil(expected/60)+' phút';
    const lower=Math.max(1,Math.floor(low/60)),upper=Math.max(lower,Math.ceil(high/60));
    const range=high<60?'dưới 1 phút':low<60?'dưới '+upper+' phút':lower===upper?upper+' phút':lower+'–'+upper+' phút';
    return 'Ước tính còn '+point+' để đọc trang (khoảng '+range+'). Chưa gồm chia đoạn và lưu kết quả.';
  }
  if(high<60)return 'Còn khoảng dưới 1 phút để đọc trang.';
  if(low<60)return 'Còn khoảng dưới '+Math.ceil(high/60)+' phút để đọc trang · chưa gồm chia đoạn và lưu kết quả.';
  const minimum=Math.max(1,Math.floor(low/60)),maximum=Math.max(minimum,Math.ceil(high/60));
  const amount=minimum===maximum?minimum:minimum+'–'+maximum;
  return 'Còn khoảng '+amount+' phút để đọc trang · chưa gồm chia đoạn và lưu kết quả.';
}
function renderProcessingProgress(job,target=$('#processing'),compact=false){
  const box=el('div',undefined,'processing-progress'+(compact?' compact':''));
  const p=job.progress;
  const heading=el('div',undefined,'progress-heading');
  const label=el('strong',p?'Nhập tài liệu':'Đang chuẩn bị');
  const amount=el('span',p?new Intl.NumberFormat('vi-VN').format(p.completed_pages)+' / '+new Intl.NumberFormat('vi-VN').format(p.total_pages)+' trang':'Chưa có số trang');
  heading.append(label,amount);box.append(heading);
  const bar=el('progress');bar.setAttribute('aria-label','Tiến trình đọc PDF, chia đoạn và lưu bản nháp');
  if(p){bar.max=p.total_pages+1;bar.value=Math.min(p.completed_pages,p.total_pages)+(p.phase==='complete'?1:0);}
  box.append(bar);
  const caption=el('div',undefined,'progress-caption');
  if(p){
    const percent=Math.min(99,Math.floor(100*p.completed_pages/p.total_pages));
    const stage=p.phase==='extracting'?percent+'% trang đã đọc':p.phase==='chunking'?'Đã đọc đủ trang · đang chia đoạn':'Đã chia đoạn và lưu bản nháp';
    caption.append(el('span',stage),el('span',(p.device==='cuda'?'Docling: GPU · OCR: CPU':'Docling/OCR: CPU')+' · '+(p.phase==='extracting'?'Đang đọc trang':p.phase==='chunking'?'Đang chia đoạn':p.phase==='complete'?'Đã lưu bản nháp':'Đang hoàn tất')));
    const etaText=extractionEtaText(p);
    if(etaText)box.append(el('p',etaText,'progress-note'));
    if(p.phase==='chunking')box.append(el('p','Đã đọc đủ trang. Đang chia đoạn và lưu bản nháp để đối chiếu.','progress-note'));
    if(p.phase==='complete')box.append(el('p','Tiến độ này gồm đọc PDF, chia đoạn và lưu bản nháp; chưa gồm kiểm định, lập chỉ mục hoặc công bố.','progress-note'));
  }else caption.append(el('span',job.trang_thai==='cho_xu_ly'?'Đang chờ worker nhận tài liệu.':'Đang kiểm tra PDF và tải bộ xử lý.'));
  box.append(caption);target.append(box);
}
