"""Resolve unambiguous acronym headings explicitly paired in canonical sources.

No medical synonym dictionary or generated definitions. Ambiguous aliases stay
unchanged. Only immediately adjacent heading/English expansion pairs qualify.
"""
import re

PAIR = re.compile(r'^\(([A-Za-z][A-Za-z\s-]+?)\s*[-–]\s*([A-Z]{2,8})\)$')

def aliases_from_sources(chunks):
    by_id={c.id:c for c in chunks}; candidates={}
    for index,c in enumerate(chunks):
        match=PAIR.fullmatch(c.text.strip())
        heading=(getattr(c,'provenance',None) or {}).get('context_heading',{})
        parent=by_id.get(heading.get('id'))
        # Some PDF parsers omit the context-heading link while preserving
        # adjacent canonical chunks. In that case accept only the immediately
        # preceding verified uppercase heading from the same document and page.
        if parent is None and index:
            adjacent=chunks[index-1]
            if (getattr(adjacent,'verified',False) and
                    getattr(adjacent,'ma_tai_lieu',None)==getattr(c,'ma_tai_lieu',None) and
                    type(getattr(c,'chi_so_muc',None)) is int and
                    getattr(c,'chi_so_muc')-getattr(adjacent,'chi_so_muc',-2)==1 and
                    set(getattr(adjacent,'pages',None) or []).intersection(getattr(c,'pages',None) or []) and
                    adjacent.text.strip()==adjacent.text.strip().upper()):
                parent=adjacent
        if not match or not parent or not getattr(parent,'verified',False) or not getattr(c,'verified',False):
            continue
        english,alias=match.groups()
        if ''.join(w[0].upper() for w in english.split())!=alias:
            continue
        document=getattr(c,'ma_tai_lieu',None)
        child_index=getattr(c,'chi_so_muc',None)
        parent_index=getattr(parent,'chi_so_muc',None)
        if (not document or document!=getattr(parent,'ma_tai_lieu',None) or
                type(child_index) is not int or type(parent_index) is not int or child_index-parent_index!=1):
            continue
        if not set(getattr(c,'pages',None) or []).intersection(getattr(parent,'pages',None) or []):
            continue
        name=parent.text.strip()
        if len(name)<12 or not name.isupper():
            continue
        candidates.setdefault(alias,set()).add(name)
    return {alias:next(iter(names)) for alias,names in candidates.items() if len(names)==1}

def expand_question(question,chunks):
    aliases=aliases_from_sources(chunks)
    return re.sub(r'(?<!\w)[A-Za-z]{2,8}(?!\w)',
                  lambda m:aliases.get(m.group().upper(),m.group()),question)
