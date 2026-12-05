(() => {
  let timer=null,controller=null,active=false,busy=false;
  const panel=$('#resource-monitor');
  const format=new Intl.NumberFormat('vi-VN',{maximumFractionDigits:1});
  const gb=value=>format.format(value/1024**3)+' GB';
  function metric(id,value,note,percent){
    $('#'+id+'-value').textContent=value;$('#'+id+'-note').textContent=note;
    const bar=$('#'+id+'-bar');bar.hidden=percent===null;bar.value=percent===null?0:percent;
    bar.classList.toggle('pressure',percent!==null&&percent>=90);
  }
  function render(data){
    const cpu=data.cpu.utilization_percent;
    metric('cpu',cpu===null?'—':format.format(cpu)+'%',cpu===null?'Đang lấy mẫu đầu tiên':'Mức sử dụng toàn máy',cpu);
    const ram=data.ram;
    metric('ram',format.format(ram.utilization_percent)+'%',gb(ram.used_bytes)+' / '+gb(ram.total_bytes),ram.utilization_percent);
    const gpu=data.gpu.devices[0];
    if(gpu){
      const utilization=gpu.utilization_percent;
      metric('gpu',utilization===null?'—':format.format(utilization)+'%',gpu.name,utilization);
      const used=gpu.memory_used_bytes,total=gpu.memory_total_bytes;
      const ratio=used!==null&&total!==null?Math.min(100,100*used/total):null;
      metric('vram',used===null?'—':gb(used),total===null?'Không đọc được dung lượng':'Trong '+gb(total),ratio);
    }else{
      metric('gpu','—','Không đọc được GPU NVIDIA',null);
      metric('vram','—','Không có số liệu VRAM',null);
    }
    panel.classList.remove('stale');
    const stamp=$('#resource-updated');stamp.dateTime=data.sampled_at;
    stamp.textContent='Cập nhật '+new Date(data.sampled_at).toLocaleTimeString('vi-VN');
    $('#resource-status').textContent='Mỗi 5 giây';
  }
  async function poll(){
    clearTimeout(timer);
    if(!active||document.hidden||busy)return;
    busy=true;controller=new AbortController();
    $('#refresh-resources').disabled=true;
    const timeout=setTimeout(()=>controller?.abort(),6000);
    try{
      const data=await api('/resources',{signal:controller.signal});
      if(active&&!document.hidden)render(data);
    }catch(error){
      if(active&&!document.hidden){panel.classList.add('stale');$('#resource-status').textContent='Không cập nhật được';}
    }finally{
      clearTimeout(timeout);controller=null;busy=false;$('#refresh-resources').disabled=false;
      if(active&&!document.hidden)timer=setTimeout(poll,5000);
    }
  }
  function sessionChanged(){
    active=!$('#workspace').hidden;
    if(!active){clearTimeout(timer);controller?.abort();panel.classList.add('stale');}
    else poll();
  }
  window.addEventListener('admin-session',sessionChanged);
  document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(timer);controller?.abort();}else if(active)poll();});
  $('#refresh-resources').onclick=poll;
  sessionChanged();
})();
