"""DOM contract checks catch missing elements; these are not visual/browser tests."""
import re
import shutil
import subprocess
from html.parser import HTMLParser
from admin_store import ROOT

def test_pagination_vietnamese_labels_are_utf8_intact():
    script=(ROOT/'admin/web/app.js').read_text(encoding='utf-8')
    html=(ROOT/'admin/web/index.html').read_text(encoding='utf-8')
    for label in ('← Trước','Sau →','Số đoạn mỗi trang','Không có đoạn phù hợp','đoạn đã chọn trên tất cả trang','bản nháp RAG'):
        assert label in script
    for label in ('Tìm trong nội dung','Tên bệnh, triệu chứng…','Tất cả đoạn','Đã chọn','Phân trang cuối danh sách'):
        assert label in html
    assert '\ufffd' not in script+html
    # This archive is an unvalidated draft; make its action label explicit.
    assert 'Tải bản nháp RAG để kiểm thử' in html
    # Broken shell encoding places question marks inside Vietnamese words.
    labels=' '.join(re.findall(r"'([^'\n]*)'",script))+html
    assert not re.search(r'[\wÀ-ỹ]\?[\wÀ-ỹ]',labels)

def test_all_static_script_targets_and_assets_exist_once():
    class Elements(HTMLParser):
        def __init__(self): super().__init__(); self.ids=[]; self.scripts=[]
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if 'id' in attrs: self.ids.append(attrs['id'])
            if tag=='script': self.scripts.append(attrs['src'])
    parser=Elements();parser.feed((ROOT/'admin/web/index.html').read_text(encoding='utf-8'))
    assert len(parser.ids)==len(set(parser.ids))
    for asset in parser.scripts:
        path=ROOT/'admin/web'/asset.removeprefix('/assets/')
        assert path.exists()
        for identifier in re.findall(r"\$\('#([\w-]+)'\)",path.read_text(encoding='utf-8')):
            assert identifier in parser.ids, f'Missing DOM target #{identifier}'
    assert {'source-page','pdf-image','versions-view','nav-versions'}.issubset(parser.ids)
    assert {'chunk-search','chunk-pdf-page','chunk-mode','chunk-pagination','chunk-pagination-bottom'}.issubset(parser.ids)
    assert {'resource-monitor','resource-updated','refresh-resources','resource-status'}.issubset(parser.ids)
    for metric in ('cpu','ram','gpu','vram'):
        assert all(metric+'-'+field in parser.ids for field in ('value','note','bar'))

def test_page_workbench_utf8_and_source_actions():
    script=(ROOT/'admin/web/page-review.js').read_text(encoding='utf-8')
    for label in ('Chất lượng trích xuất','Nhập bổ sung','Trích lại trang','Lý do loại trang','Hoàn tác','Chấp nhận nội dung trang','OCR/kết hợp','Rà soát đoạn ngắn','không đoạn nào tự bị bỏ chọn hoặc loại khỏi KB'):
        assert label in script
    assert '\ufffd' not in script
    labels=' '.join(re.findall(r"'([^'\n]*)'",script))
    assert not re.search(r'[\wÀ-ỹ]\?[\wÀ-ỹ]',labels)

def test_question_editor_vietnamese_and_advanced_json():
    script=(ROOT/'admin/web/question-editor.js').read_text(encoding='utf-8')
    for label in ('Tạo bộ câu hỏi gợi ý từ tài liệu','Lưu bộ câu hỏi','Tập đánh giá độc lập','Tìm / thêm nguồn hỗ trợ','Tùy chọn nâng cao'):
        assert label in script
    assert '\ufffd' not in script
    assert "file.required=true" not in script

def test_gpu_embedding_opt_in_covers_full_candidate_indexing_actions():
    question=(ROOT/'admin/web/question-editor.js').read_text(encoding='utf-8')
    versions=(ROOT/'admin/web/versions.js').read_text(encoding='utf-8')
    admin=(ROOT/'admin_app.py').read_text(encoding='utf-8')
    assert "use_gpu_embedding:previewGpu.checked" in versions
    assert "use_gpu_embedding:publishGpu.checked" in versions
    assert 'reranker tạm chuyển sang CPU' in versions
    # Evaluation indexes the full candidate too, so it must share the guarded GPU-swap path.
    evaluate=admin.split("@api.post('/api/admin/versions/{version}/evaluate')",1)[1].split("@api.get('/api/admin/versions/{version}/questions')",1)[0]
    assert 'use_gpu_embedding: bool' in admin.split('class Evaluation',1)[1].split('class QuestionDraft',1)[0]
    assert 'data.use_gpu_embedding' in evaluate and 'index_session_factory=device_factory' in evaluate
    assert 'use_gpu_embedding:evaluationGpu.checked' in question
    assert 'gpuIndexOption(advanced,item.ma_phien_ban)' in question
    assert "'/resource-plan'" in versions
    assert 'gpu_warning_threshold' in versions
    assert 'gpu_indexing_available' in versions
    assert 'system_ram' in versions and 'insufficient_system_memory' in versions

def test_progress_ui_reserves_completion_for_saved_draft():
    node=shutil.which('node')
    if not node:
        import pytest
        pytest.skip('Node.js is required for the progress UI behavior check.')
    script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
global.el=(tag,text,cls)=>({tag,text,cls,children:[],attrs:{},append(...items){this.children.push(...items)},setAttribute(k,v){this.attrs[k]=v}});
vm.runInThisContext(fs.readFileSync(process.argv[1],'utf8'));
function render(phase,completed=3){const target={children:[],append(item){this.children.push(item)}};renderProcessingProgress({progress:{phase,completed_pages:completed,total_pages:3,device:'cpu'}},target);return target.children[0]}
for(const phase of ['extracting','chunking']){const box=render(phase);const bar=box.children.find(x=>x.tag==='progress');assert(bar.value<bar.max,phase+' must remain below 100%');}
const finalBox=render('complete');const finalBar=finalBox.children.find(x=>x.tag==='progress');assert.strictEqual(finalBar.value,finalBar.max);
const text=finalBox.children.flatMap(x=>[x.text,...(x.children||[]).map(y=>y.text)]).filter(Boolean).join(' ');
assert(text.includes('chưa gồm kiểm định, lập chỉ mục hoặc công bố'));
"""
    result=subprocess.run([node,'-e',script,str(ROOT/'admin/web/progress.js')],capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stderr
