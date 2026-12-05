"""Resolve explicit list questions through verified document headings."""
import re
import unicodedata

from source_aliases import aliases_from_sources, expand_question

HEADING = re.compile(r"^\s*(\d+(?:\.\d+)+)\.\s*(.+?)\s*$")
LIST_INTENT = re.compile(r"\b(gom|bao gom|liet ke|cac loai|nhung loai|loai nao|nhung gi|what|which|list|precancerous)\b")
STOP = {"cac", "nhung", "loai", "la", "gi", "cua", "trong", "muc", "nao", "theo", "tai", "gom", "ton", "thuong"}


def _fold(value):
    value = value.lower().replace("đ", "d")
    return "".join(c for c in unicodedata.normalize("NFD", value)
                   if unicodedata.category(c) != "Mn")


def section_list_chunks(question, chunks):
    """Return sibling evidence only when a list question names a verified parent and subsection.

    A parent alias must be attested by adjacent source chunks. A numbered subsection
    must be explicitly named in the question, and its children are bounded by the
    next sibling heading. This lets split list items be retrieved together without
    broadening ordinary top-1 retrieval.
    """
    expanded = expand_question(question, chunks)
    normalized_question = _fold(expanded)
    if not LIST_INTENT.search(normalized_question):
        return []
    aliases = aliases_from_sources(chunks)
    parents = {title for title in aliases.values() if _fold(title) in normalized_question}
    if len(parents) != 1:
        return []
    parent_title = next(iter(parents))
    parent_folded = _fold(parent_title)
    if not parent_folded:
        return []
    ordered = sorted(chunks, key=lambda c: (c.ma_tai_lieu or "", c.chi_so_muc if c.chi_so_muc is not None else -1))
    by_doc = {}
    for c in ordered:
        if c.ma_tai_lieu:
            by_doc.setdefault(c.ma_tai_lieu, []).append(c)
    matches = []
    for document, items in by_doc.items():
        parent_positions = [i for i, c in enumerate(items)
                            if c.verified and c.text.strip() == parent_title and c.pages]
        if not parent_positions:
            continue
        for i, heading in enumerate(items):
            match = HEADING.fullmatch(heading.text.strip()) if heading.verified else None
            if not match:
                continue
            phrase = _fold(match.group(2))
            terms = [t for t in re.findall(r"\w+", phrase) if len(t) > 1 and t not in STOP]
            if not terms or not all(t in normalized_question for t in terms):
                continue
            if not any(p < i and items[p].pages and set(items[p].pages).intersection(heading.pages)
                       for p in parent_positions):
                continue
            depth = match.group(1).count(".")
            evidence = []
            for child in items[i+1:]:
                sibling = HEADING.fullmatch(child.text.strip()) if child.verified else None
                if sibling and sibling.group(1).count(".") == depth:
                    break
                if child.verified and child.text.strip() and set(child.pages).intersection(heading.pages):
                    evidence.append(child)
                if len(evidence) >= 6 or sum(len(c.text) for c in evidence) >= 8000:
                    break
            if evidence:
                matches.append(evidence)
    return matches[0] if len(matches) == 1 else []


def expand_sections(ranked, chunks, threshold, question):
    """Expand a calibrated hit into sibling chunks under its verified subsection."""
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
        return []
    expanded = expand_question(question, chunks)
    query = _fold(expanded)
    aliases = aliases_from_sources(chunks)
    if not any(_fold(title) in query for title in aliases.values()):
        return []
    by_id = {c.id: c for c in chunks}
    for heading, score in ranked:
        if score < threshold or not heading.verified:
            continue
        match = HEADING.fullmatch(heading.text.strip())
        if not match:
            continue
        phrase = _fold(match.group(2))
        terms = [t for t in re.findall(r"\w+", phrase) if len(t) > 1 and t not in STOP]
        if not terms or not all(t in query for t in terms):
            continue
        context = (heading.provenance or {}).get("context_heading", {})
        parent = by_id.get(context.get("id"))
        if not parent or not parent.verified or parent.ma_tai_lieu != heading.ma_tai_lieu:
            continue
        evidence = []
        prior = heading
        for child in sorted((c for c in chunks if c.ma_tai_lieu == heading.ma_tai_lieu),
                            key=lambda c: c.chi_so_muc if c.chi_so_muc is not None else -1):
            if child.chi_so_muc <= heading.chi_so_muc:
                continue
            if child.chi_so_muc != prior.chi_so_muc + 1:
                break
            child_context = (child.provenance or {}).get("context_heading", {})
            if child_context.get("id") != context.get("id") or set(child.pages).isdisjoint(heading.pages):
                break
            sibling = HEADING.fullmatch(child.text.strip()) if child.verified else None
            if sibling and sibling.group(1).count(".") == match.group(1).count("."):
                break
            provenance = dict(child.provenance or {})
            provenance["context_subheading"] = {"id": heading.id, "text": heading.text}
            evidence.append(child.model_copy(update={"provenance": provenance}))
            prior = child
            if len(evidence) >= 6:
                break
        if evidence:
            return evidence + [heading]
    return []
