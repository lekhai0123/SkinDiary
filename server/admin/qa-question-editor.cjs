// DOM behavior fixture, not browser visual QA.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const {parseHTML}=require('D:/Project/DATN/docx/output/qa/node_modules/linkedom');
const {window}=parseHTML(fs.readFileSync(__dirname+'/web/index.html','utf8'));const {document}=window;
Object.defineProperty(window.HTMLSelectElement.prototype,'value',{get(){return this.getAttribute('data-value')||this.querySelector('option')?.value||'';},set(v){this.setAttribute('data-value',v);}});
window.HTMLElement.prototype.showModal=function(){this.open=true;};window.HTMLElement.prototype.close=function(){this.open=false;this.onclose?.();};
const content=Object.fromEntries(['calibration','evaluation'].map(split=>[split,Array.from({length:20},(_,i)=>({question:split+' engineering question '+i,expected_ids:i<10?['source-'+i]:[]}))]));
let draft={status:'san_sang',hash:'a'.repeat(64),content};
const fetch=async(url,opt={})=>({ok:true,json:async()=>{
 if(url.endsWith('/questions')&&opt.method==='PUT'){draft={...draft,hash:'b'.repeat(64),content:JSON.parse(opt.body).content};return {draft};}
 if(url.endsWith('/questions'))return {draft};
 if(url.includes('/question-sources'))return {total:40,page:Number(new URL(url,'http://fixture').searchParams.get('page'))||1,items:[{id:'source-0',text:'Engineering fixture source text',title:'Engineering fixture',pages:[1],url:'https://example.org/fixture.pdf'}]};
 if(url.endsWith('/me'))return {username:'fixture',csrf:'x'};
 return {items:[]};
}});
const context=vm.createContext({window,document,console,Event:window.Event,structuredClone,setTimeout,clearTimeout,fetch,confirm:()=>true,Blob,URL,FormData});
for(const asset of ['chunk-browser.js','app.js','question-editor.js'])vm.runInContext(fs.readFileSync(__dirname+'/web/'+asset,'utf8'),context);
(async()=>{
 await new Promise(r=>setTimeout(r,0));vm.runInContext("clearTimeout(refreshTimer);view='versions';$('#workspace').hidden=false;$('#account').textContent='fixture';",context);
 await vm.runInContext("window.renderQuestionEditor($('#version-detail'),{ma_phien_ban:'fixture'},async()=>{})",context);
 assert.equal(document.querySelectorAll('.question-row').length,5);
 const check=document.querySelector('.question-workbench .check input'),run=[...document.querySelectorAll('.question-workbench>button')].find(b=>b.textContent.includes('kiểm định'));
 assert(run.disabled);check.checked=true;check.onchange();assert(!run.disabled);
 const text=document.querySelector('.question-row textarea');text.value='Edited engineering question';text.oninput();assert(!check.checked&&run.disabled);
 const save=[...document.querySelectorAll('.question-save button')][0];await save.onclick();assert(document.querySelector('.question-save span').textContent.includes('server'));
 const next=[...document.querySelectorAll('.question-workbench .chunk-pagination button')].find(b=>b.textContent.includes('Sau'));next.onclick();assert(document.querySelector('.question-row strong').textContent.includes('6'));
 assert.equal(document.querySelector('input[type=file]').required,undefined);
 assert(!document.querySelector('.question-advanced').open);
 vm.runInContext('window.disposeQuestions()',context);
 console.log('Question editor DOM checks passed: pagination, source panel, save, explicit confirmation, edit invalidates confirmation and advanced JSON.');
})().catch(e=>{console.error(e);process.exitCode=1;});
