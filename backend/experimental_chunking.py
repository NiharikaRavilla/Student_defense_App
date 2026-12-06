"""Opt-in source-preserving windows. Existing extract() remains the baseline."""
from pathlib import Path

WINDOWS = {'small':(650,100), 'large':(1600,200)}


def extract_windows(filename, content, profile):
    from .documents import inspect_document
    size, overlap = WINDOWS[profile]
    inspection = inspect_document(filename,content)
    spans = []
    for unit in inspection['units']:
        text = unit['text']
        start = 0
        while start < len(text):
            end = min(start+size,len(text))
            if end < len(text):
                # Prefer paragraph or line boundaries, while bounding every window.
                boundary = text.rfind('\n\n',start+size//2,end)
                if boundary < 0:
                    boundary = text.rfind('\n',start+size//2,end)
                if boundary >= 0:
                    end = boundary
            raw = text[start:end]
            passage = raw.strip()
            if passage:
                begin = start+len(raw)-len(raw.lstrip())
                finish = end-(len(raw)-len(raw.rstrip()))
                if 'page' in unit:
                    source = f'{filename} · page {unit["page"]} · chars {begin}–{finish}'
                else:
                    first = text.count('\n',0,begin)+1
                    last = text.count('\n',0,max(begin,finish-1))+1
                    source = f'{filename} · lines {first}–{last} · document chars {begin}–{finish}'
                spans.append((source,passage))
            if end == len(text):
                break
            start = max(start+1,end-overlap)
    if len(spans)>2000:
        raise ValueError('Too many experimental chunks; split the artifact.')
    return spans
