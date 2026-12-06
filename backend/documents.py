import hashlib
import math
import re
from pathlib import Path
import pymupdf as fitz

ALLOWED = {'.pdf', '.txt', '.md', '.py', '.js', '.ts', '.tsx', '.java', '.sql', '.csv', '.json'}


def extract_records(filename: str, content: bytes, profile='baseline'):
    from .project_text import normalize_source, raw_windows
    suffix=Path(filename).suffix.lower()
    if suffix not in ALLOWED: raise ValueError('Unsupported file type.')
    if not content or len(content)>10*1024*1024: raise ValueError('File must be nonempty and at most 10 MB.')
    records=[]
    if profile not in {'baseline','small','large'}:raise ValueError('Unknown chunking profile.')
    target={'baseline':1300,'small':700,'large':2200}[profile]
    def add(raw,source,location):
        normalized=normalize_source(raw)
        records.append({'source':source,'raw_text':raw,'text':normalized['text'],
            'normalization':{**normalized,'raw_text':raw,'source_location':location}})
    if suffix=='.pdf':
        try:
            with fitz.open(stream=content,filetype='pdf') as doc:
                if doc.needs_pass or len(doc)>300: raise ValueError('Encrypted or oversized PDF.')
                for page in doc:
                    original=page.get_text()
                    cursor=0
                    # PyMuPDF blocks retain paragraph/column structure. Offsets refer to the unchanged original page extraction.
                    for block in page.get_text('blocks'):
                        if block[6]!=0: continue
                        raw=block[4];offset=original.find(raw,cursor)
                        if offset<0: offset=original.find(raw)
                        if offset<0: continue  # Do not fabricate an original-text offset.
                        cursor=offset+len(raw)
                        for begin,end in raw_windows(raw,target):
                            left,right=offset+begin,offset+end
                            add(original[left:right],f'{filename} · page {page.number+1} · chars {left}–{right}',
                                {'page':page.number+1,'char_start':left,'char_end':right,'bbox':list(block[:4])})
        except Exception as exc: raise ValueError('PDF could not be parsed; use a readable, unencrypted PDF.') from exc
    else:
        try: original=content.decode('utf-8-sig')
        except UnicodeDecodeError as exc: raise ValueError('Text files must use UTF-8.') from exc
        if '\x00' in original: raise ValueError('Binary content is not accepted as text.')
        for match in re.finditer(r'\S[\s\S]*?(?=\n[ \t]*\n|\Z)',original):
            raw=match[0]
            for begin,end in raw_windows(raw,target):
                left,right=match.start()+begin,match.start()+end
                first=original.count('\n',0,left)+1;last=original.count('\n',0,right)+1
                add(original[left:right],f'{filename} · lines {first}–{last} · document chars {left}–{right}',
                    {'line_start':first,'line_end':last,'document_char_start':left,'document_char_end':right})
    records=[r for r in records if r['text'].strip()]
    if not records: raise ValueError('No extractable text found. Scanned PDFs require OCR before upload.')
    if len(records)>2000: raise ValueError('Too much extracted text; split the report.')
    return records


def extract(filename: str, content: bytes, profile='baseline'):
    return [(r['source'],r['raw_text']) for r in extract_records(filename,content,profile)]



def local_embedding(text):
    """Deterministic hashed bag-of-words test embedding, not semantic inference."""
    vector = [0.0] * 256
    for token in re.findall(r'[a-z0-9]{2,}', text.lower()):
        digest = hashlib.sha256(token.encode()).digest()
        vector[int.from_bytes(digest[:2], 'big') % 256] += 1 if digest[2] % 2 else -1
    # PDF block extraction includes valid short spans (page numbers, single-letter
    # variables, equations). The test tokenizer has no words for these. Preserve
    # their source blocks without emitting an invalid zero vector. Existing
    # nonzero text vectors are unchanged; real-provider validation stays strict.
    if text.strip() and not any(vector):
        digest=hashlib.sha256(('short-source-span:'+text.strip()).encode('utf-8')).digest()
        vector[int.from_bytes(digest[:2],'big')%256]=1.0
    norm = math.sqrt(sum(x*x for x in vector)) or 1
    return [x/norm for x in vector]


def token_estimate(text):
    """Character heuristic, not a model tokenizer or billable token count."""
    return math.ceil(len(text) / 4)


def source_location(source):
    """Decode the existing citation format; offsets are zero-based, end-exclusive."""
    result = {}
    for pattern, names in [(r'page (\d+)', ['page']),
                           (r'lines (\d+)\D+(\d+)', ['line_start', 'line_end']),
                           (r'\bline (\d+)', ['line_start']),
                           (r'chars (\d+)\D+(\d+)', ['char_start', 'char_end'])]:
        match = re.search(pattern, source.split(' · ', 1)[-1])
        if match:
            result.update(zip(names, map(int, match.groups())))
    if 'line_start' in result and 'line_end' not in result:
        result['line_end'] = result['line_start']
    match = re.search(r'document chars (\d+)\D+(\d+)',source.split(' · ',1)[-1])
    if match:
        result.update(zip(['document_char_start','document_char_end'],map(int,match.groups())))
    return result


def inspect_document(filename, content):
    """Local, complete source units for inspection; does not change chunk boundaries."""
    spans = extract(filename, content)
    units, warnings = [], []
    if Path(filename).suffix.lower() == '.pdf':
        with fitz.open(stream=content, filetype='pdf') as doc:
            for page in doc:
                text = page.get_text()
                units.append({'page': page.number + 1, 'text': text, 'characters': len(text),
                              'token_estimate': token_estimate(text)})
                if not text.strip():
                    warnings.append(f'Page {page.number + 1} has no text layer. OCR is not implemented.')
    else:
        text = content.decode('utf-8-sig')
        units = [{'line_start': 1, 'line_end': len(text.splitlines()), 'text': text,
                  'characters': len(text), 'token_estimate': token_estimate(text)}]
    length = sum(u['characters'] for u in units)
    return {'status': 'parsed', 'units': units, 'characters': length,
            'token_estimate': token_estimate(''.join(u['text'] for u in units)),
            'token_method': 'ceil(characters / 4); estimate only, not model tokens',
            'warnings': warnings, 'chunk_count': len(spans), 'extractor_version': 'source-mapped-paragraph-v2'}
