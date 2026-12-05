// DOM behavior checks only; this does not replace browser visual verification.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const {parseHTML}=require('D:/Project/DATN/docx/output/qa/node_modules/linkedom');
const {window}=parseHTML(fs.readFileSync(__dirname+'/web/index.html','utf8'));
const {document}=window;
Object.defineProperty(window.HTMLSelectElement.prototype,'value',{get(){return this.getAttribute('data-value')||this.querySelector('option')?.value||'';},set(v){this.setAttribute('data-value',v);}});
window.HTMLElement.prototype.scrollIntoView=function(){};
window.HTMLElement.prototype.showModal=function(){this.open=true;};
window.HTMLElement.prototype.close=function(){this.open=false;};
const context=vm.createContext({window,document,console,Event:window.Event,structuredClone,setTimeout,clearTimeout,FormData:global.FormData,fetch:async()=>({ok:true,json:async()=>({})})});
for(const asset of ['chunk-browser.js','app.js','page-review.js'])vm.runInContext(fs.readFileSync(__dirname+'/web/'+asset,'utf8'),context);
async function check(){
  await new Promise(resolve=>setTimeout(resolve,0));
  vm.runInContext(`
    $('#workspace').hidden=false;view='detail';catalog=[];
    const pages=Array.from({length:474},(_,i)=>({page:i+1,method:i<400?'hybrid':'native',source_method:i<400?'hybrid':'native',missing:[2,4,5,64].includes(i+1),issue:false,attention:i<400}));
    activeJob={ma_tac_vu:'fixture',trang_thai:'can_kiem_tra',ma_bam_ket_qua:'fixture',thong_tin_nguon:{tieu_de:'Engineering fixture'},corrections:[],selection:{mode:'all',excluded:[]},page_tasks:Array.from({length:23},(_,i)=>({so_trang:i+1,loai:'nhap_tay',trang_thai:'san_sang',ma_tac_vu_trang:String(i)})),quality:{pages,total:474,native:74,ocr:400,excluded:0,recovered:0,short_chunks:1,short_chunk_pages:[{page:1,count:1}],unresolved_pages:[2,4,5,64],unlocated_issues:0},ket_qua:{pages,blocks:[],chunks:Array.from({length:7080},(_,i)=>({text:'Engineering fixture content '+i,tokens:10,label:'text',provenance:[{page_no:1}],block_ids:[i],selection_key:'raw:'+i}))}};
    activeJob.ket_qua.chunks[0].label='section_header';activeJob.ket_qua.chunks[1].text='ABC';
    renderChunks(activeJob);openPagePanel('ocr');
  `,context);
  assert.equal(document.querySelectorAll('.page-row').length,20);
  assert.equal(document.querySelectorAll('.page-task-row').length,10);
  assert(document.querySelector('.quality-notes').textContent.length<500);
  assert(document.querySelector('.quality-notes').textContent.includes('1 đoạn ngắn'));
  document.querySelectorAll('.quality-notes button').find(b=>b.textContent==='Rà soát đoạn ngắn').click();
  assert.equal(document.querySelector('#chunk-mode').value,'short');
  assert.equal(document.querySelector('#chunk-pagination span').textContent,'Đoạn 1–1 / 1');
  assert(document.querySelector('.page-panel').textContent.includes('400'));
  vm.runInContext('pageListNumber=20;renderPagePanel();taskPage=3;renderPageTasks();',context);
  assert.equal(document.querySelectorAll('.page-row').length,20);
  assert.equal(document.querySelectorAll('.page-task-row').length,3);
  await vm.runInContext('prepareButton.onclick()',context);
  assert.equal(document.querySelectorAll('.page-row').length,4);
  await vm.runInContext("recoveryEditor(64,'nhap_tay')",context);
  assert(document.querySelector('.page-dialog').open);
  assert.equal(document.querySelector('.page-dialog textarea').maxLength,60000);
  assert(document.querySelector('.page-dialog').textContent.includes('Nội dung đúng theo trang PDF'));
  vm.runInContext("dialog.close();selectNone.onclick();selectAll.onclick();",context);
  assert(vm.runInContext('selected.size===7080',context));
  vm.runInContext("syncPageView({ma_tac_vu:'another-document'});",context);
  assert(document.querySelector('.quality-summary').hidden);
  assert(document.querySelector('.preparation-bar').hidden);
  assert(document.querySelector('.page-tasks').hidden);
  console.log('DOM checks passed: 7,080 chunks, 400 OCR pages, four unresolved pages, task pagination and manual editor.');
}
check().catch(e=>{console.error(e);process.exitCode=1;});
