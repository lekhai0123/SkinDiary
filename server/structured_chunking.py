"""Rechunk reviewed text using Docling labels and library token splitting.

No OCR/LLM rewriting. Derived spans resolve to reviewed source chunks, including
their correction history. Original review is inherited, not a new clinical QA.
"""
import hashlib,json,re
from collections import defaultdict
from source_context import GENERIC

VERSION='docling_sections_langchain_bge_v1'
NUMBER=re.compile(r'^(\d+(?:\.\d+)*)(?:\.)?\s+')

def layout_label(labels,block):
    value=labels.get(block,'unknown')
    return value.get('label','unknown') if isinstance(value,dict) else value

def disease_font(labels,block):
    value=labels.get(block)
    # Book-specific typography guard from actual Docling glyph boxes. Missing
    # measurements stay conservative and use only the section label rule.
    return not isinstance(value,dict) or value.get('height') is None or value['height']>=12

def make_chunks(sources,labels,count_tokens,target=512):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    ordered=sorted(sources,key=lambda c:(c['ma_tai_lieu'],c['chi_so_muc']))
    table_context={}
    for i,c in enumerate(ordered):
        block=c['provenance']['block_id']
        if layout_label(labels,block)!='table':continue
        key=(c['ma_tai_lieu'],block)
        if key in table_context:continue
        context=[]
        if c['text'].lstrip().startswith('|'):
            context.append({'source_id':c['id'],'text':c['text'].splitlines()[0]})
        if i and ordered[i-1]['ma_tai_lieu']==c['ma_tai_lieu'] and layout_label(labels,ordered[i-1]['provenance']['block_id'])=='caption' and set(c['pages']).intersection(ordered[i-1]['pages']):
            context.insert(0,{'source_id':ordered[i-1]['id'],'text':ordered[i-1]['text']})
        table_context[key]=context
    groups=[];current=[];path=[];disease=None;document=None;chapter=None
    def flush(keep_headers=False):
        nonlocal current
        if keep_headers and current and all(layout_label(labels,c['provenance']['block_id'])=='section_header' or re.fullmatch(r'\([A-Za-z\s-]+\s*[-–]\s*[A-Z]{2,8}\)',c['text'].strip()) for c in current):
            return
        if current:groups.append((current,path.copy(),disease,chapter));current=[]
    for c in ordered:
        if not c['verified']:raise ValueError('Unreviewed source')
        if c['ma_tai_lieu']!=document:
            flush();document=c['ma_tai_lieu'];path=[];disease=None;chapter=None
        text=c['text'].strip();label=layout_label(labels,c['provenance']['block_id'])
        numbered=NUMBER.match(text)
        core=text.split('(')[0].strip()
        if label=='section_header' and re.match(r'(?i)^chương\s+\d+',text):
            flush();chapter=c;disease=None;path=[]
        elif label=='section_header' and disease_font(labels,c['provenance']['block_id']) and not numbered and len(core)>=3 and core.isupper() and (' ' in core or any(ord(ch)>127 for ch in core)) and core not in GENERIC and not core.startswith(('BẢNG ','HƯỚNG DẪN ','DANH MỤC ','TÀI LIỆU ')):
            flush();disease=c;path=[]
        elif label=='section_header':
            flush(keep_headers=True)
            if numbered:
                level=len(numbered.group(1).split('.'))
                path=[(depth,p) for depth,p in path if depth<level]+[(level,c)]
            else:path=[(1,c)]
        # Isolate table bodies; never merge unrelated paragraphs into a table.
        if label=='table':
            flush(keep_headers=True);current.append(c);flush()
        else:current.append(c)
    flush()
    derived=[];parents={};aliases={}
    for members,path,disease,chapter in groups:
        headers=[c for c in ([chapter,disease]+[p for _,p in path]) if c]
        heading_texts=list(dict.fromkeys(c['text'].strip() for c in headers))
        title=members[0]['title']+(' · '+' → '.join(heading_texts) if heading_texts else '')
        table=table_context.get((members[0]['ma_tai_lieu'],members[0]['provenance']['block_id']),[])
        if table:title+=' · Ngữ cảnh bảng: '+' / '.join(p['text'][:256] for p in table)
        text='\n'.join(c['text'] for c in members)
        parent_id='section-'+hashlib.sha256(json.dumps([c['id'] for c in members]).encode()).hexdigest()[:20]
        parent={'id':parent_id,'source_ids':[c['id'] for c in members],'headings':heading_texts,'disease':disease['text'].strip() if disease else None}
        parents[parent_id]=parent
        if disease:
            for c in members:
                m=re.fullmatch(r'\(([A-Za-z][A-Za-z\s-]+?)\s*[-–]\s*([A-Z]{2,8})\)',c['text'].strip())
                if m and ''.join(w[0].upper() for w in m[1].split())==m[2]:aliases.setdefault(m[2],set()).add(disease['text'].strip())
        splitter=RecursiveCharacterTextSplitter(chunk_size=target,chunk_overlap=48,
            length_function=count_tokens,strip_whitespace=False,
            separators=['\n\n','\n','. ','; ',' ',''])
        offset=0;spans=[]
        for c in members:
            spans.append((offset,offset+len(c['text']),c));offset+=len(c['text'])+1
        previous=-1;previous_end=0
        split_parts=splitter.split_text(text)
        for part_index,part in enumerate(split_parts):
            start=text.find(part,previous+1)
            while start>=0 and (start+len(part)<=previous_end or (start<previous_end and count_tokens(text[start:previous_end])>48)):
                start=text.find(part,start+1)
            if part_index==len(split_parts)-1:
                tail=text.rfind(part)
                if tail>=start and not text[tail+len(part):].strip():start=tail
            if start<0:raise ValueError('Library split cannot resolve exact source offset')
            previous=start;end=start+len(part);previous_end=end;pieces=[]
            for a,b,c in spans:
                left=max(start,a);right=min(end,b)
                if left<right:pieces.append({'source_id':c['id'],'source_start':left-a,'source_end':right-a,
                    'derived_start':left-start,'derived_end':right-start})
            evidence=[next(c for c in members if c['id']==p['source_id']) for p in pieces]
            row=dict(members[0]);row.update(id='struct-'+hashlib.sha256(json.dumps([VERSION,parent_id,start,end,part],ensure_ascii=False).encode()).hexdigest()[:24],
                title=title,text=part,pages=sorted({p for c in evidence for p in c['pages']}),
                chi_so_muc=len(derived),dau_van_ban=0,cuoi_van_ban=len(part),so_token=count_tokens(title+'\n'+part),
                provenance={'derived_chunking':VERSION,'parent_id':parent_id,'parts':pieces,
                    'heading_source_ids':[c['id'] for c in headers],'disease':parent['disease'],
                    'table_context':table,
                    'source_pdf_sha256':members[0]['provenance']['pdf_sha256'],
                    'review_status':'inherited_source_reviews_not_new_clinical_validation'})
            if len(part)>4000 or row['so_token']>1024:raise ValueError('Embedding/context contract exceeded')
            derived.append(row)
    return derived,parents,{a:next(iter(names)) for a,names in aliases.items() if len(names)==1}

def validate_derived(chunks,sources):
    source={c['id']:c for c in sources};ids=set();source_coverage=defaultdict(list)
    def unmapped(text,spans,allowed):
        end=0
        for a,b in sorted(spans):
            if a>end and not allowed(text[end:a]):return True
            end=max(end,b)
        return not allowed(text[end:])
    for c in chunks:
        if c['id'] in ids:raise ValueError('Duplicate derived ID')
        ids.add(c['id']);covered=[];pages=set()
        for p in c['provenance']['parts']:
            s=source[p['source_id']]
            if not s['verified'] or s['ma_tai_lieu']!=c['ma_tai_lieu']:raise ValueError('Source boundary/review mismatch')
            a,b=p['source_start'],p['source_end'];x,y=p['derived_start'],p['derived_end']
            if not (0<=a<b<=len(s['text']) and 0<=x<y<=len(c['text'])) or s['text'][a:b]!=c['text'][x:y]:raise ValueError('Derived text changed')
            covered.append((x,y));pages.update(s['pages'])
            source_coverage[s['id']].append((a,b))
        if unmapped(c['text'],covered,lambda gap:not gap.strip('\n')):raise ValueError('Unmapped source text')
        if c['pages']!=sorted(pages):raise ValueError('Citation pages mismatch')
        for h in c['provenance']['heading_source_ids']:
            if not source[h]['verified'] or source[h]['ma_tai_lieu']!=c['ma_tai_lieu']:raise ValueError('Invalid heading source')
        for header in c['provenance'].get('table_context',[]):
            s=source[header['source_id']]
            if header['text'] not in s['text'] or s['ma_tai_lieu']!=c['ma_tai_lieu']:raise ValueError('Invalid table context')
    for s in sources:
        if unmapped(s['text'],source_coverage[s['id']],lambda gap:not gap.strip()):
            raise ValueError('Rechunking lost source content')
    return True
