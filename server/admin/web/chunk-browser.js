/* Pure paging rules; original report indexes are preserved for review. */
const ChunkBrowser={
  filter(chunks,{query='',pdfPage='',mode='all'}={},selected=new Map()){
    const needle=query.trim().toLocaleLowerCase('vi');
    return chunks.map((chunk,index)=>({chunk,index})).filter(({chunk,index})=>
      (!needle||chunk.text.toLocaleLowerCase('vi').includes(needle))&&
      (!pdfPage||chunk.provenance.some(p=>p.page_no===Number(pdfPage)))&&
      (mode!=='selected'||selected.has(index))&&
      (mode!=='review'||chunk.needs_review)&&
      (mode!=='short'||!chunk.excluded&&chunk.text.trim().length>0&&chunk.text.trim().length<=20));
  },
  page(items,number,size){
    const pages=Math.max(1,Math.ceil(items.length/size));
    const current=Math.max(1,Math.min(number,pages));
    const start=(current-1)*size;
    return {items:items.slice(start,start+size),current,pages,total:items.length,start};
  }
};
if(typeof module!=='undefined')module.exports=ChunkBrowser;
