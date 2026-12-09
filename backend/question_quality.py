"""Deterministic presentation checks and extractive test questions; no semantic-certification claim."""
import re
from difflib import SequenceMatcher
from .project_text import complete_sentences
from .schemas import Question

LEAKS=[r'project passage',r'retrieved (?:chunk|context)',r'according to (?:the )?(?:chunk|retriev)',r'for method justification',r'explain a decision or claim in this passage',r'\b(?:source|chunk)[ _-]?id',r'source offsets?',r'current_competency',r'evaluator instructions?',r'(?m)^#{1,6}\s',r'\b(?:rubric|competency)\b',r'(?i)\bchars \d+',r'\b[0-9a-f]{8}-[0-9a-f-]{27,}\b']

def comparable(text):return ' '.join(re.findall(r'\w+',text.lower()))

def duplicate(text,previous):
    a=comparable(text);at=set(a.split())
    for q in previous:
        b=comparable(q.get('text',''));bt=set(b.split())
        if a==b or SequenceMatcher(None,a,b).ratio()>.89 or len(at&bt)/max(1,len(at|bt))>.84:return True
    return False

def validate_question(question,evidence,competency,valid_competencies,previous):
    errors=[];text=question.text.strip();lookup={e['id']:e for e in evidence}
    if competency not in valid_competencies:errors.append('invalid_competency')
    if not question.source_ids or not set(question.source_ids)<=lookup.keys():errors.append('invalid_source_ids')
    if not 25<=len(text)<=420 or len(text.split())>65:errors.append('question_length')
    if text.count('?')!=1 or not text.endswith('?'):errors.append('not_one_direct_question')
    if '\n' in text or re.search(r'\band\s+(?:why|how|what|which|identify|explain)\b',text,re.I):errors.append('multiple_subquestions')
    if any(re.search(pattern,text,re.I) for pattern in LEAKS):errors.append('internal_or_generic_wording')
    cited=' '.join(lookup[i]['text'] for i in question.source_ids if i in lookup)
    identifiers=re.findall(r'\b(?:[A-Z]{2,}[A-Za-z0-9.-]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|\d+(?:\.\d+)?%?)\b',text)
    if any(token.lower() not in cited.lower() for token in identifiers):errors.append('unsupported_identifier_or_measurement')
    if re.search(r'[\u2026]|\.\.\.|[\u201c\u201d]|\b\w+-\s+\w+',text):errors.append('fragment_or_source_dump')
    if duplicate(text,previous):errors.append('near_duplicate')
    # A substantive content anchor must be literally present in a cited source, not only a stopword.
    common=set('what why how which when where does do did would could should can you your the a an in of to for and is it this that project report use explain evidence work results reported goal approach method'.split())
    source_words=set(re.findall(r'[a-z0-9-]{3,}',' '.join(lookup[i]['text'] for i in question.source_ids if i in lookup).lower()))
    anchors=(set(re.findall(r'[a-z0-9-]{3,}',text.lower()))-common)&source_words
    if not anchors:errors.append('no_project_anchor')
    if any(not complete_sentences(lookup[i]['text']) for i in question.source_ids if i in lookup):errors.append('incomplete_source_context')
    return {'approved':not errors,'errors':errors,'anchor_terms':sorted(anchors),'policy':'question-quality-v2'}

def technical_terms(sentence):
    terms=[]
    # Verbatim method labels and noun phrases; no domain-specific algorithm is inserted.
    for pattern in [r'\b(?:called|named|termed)\s+([A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,4})',
                    r'\b(?:use|uses|using|compare|compares|propose|proposes|introduce|introduces|implement|implements|minimizing|optimizing)\s+(?:a |an |the |our )?([\w-]+(?:\s+[\w-]+){0,5}?)(?=\s+(?:to|for|on|with|against|and|that|which|as|is|was|by)\b|[.,;])',
                    r'\b(?:[A-Z][a-z0-9-]+\s+){1,4}[A-Z][a-zA-Z0-9-]+\b',
                    r'\b(?:[A-Z]{2,}[A-Z0-9.-]*(?:\s+[a-z]+){0,2})\b']:
        for m in re.finditer(pattern,sentence):
            term=(m[1] if m.lastindex else m[0]).strip(' .,;:')
            term=re.sub(r'^(?:a|an|the|our)\s+','',term,flags=re.I)
            if 3<=len(term)<=75 and len(term.split())<=7 and not re.match(r'^(?:\d+|one|two|three|four|five|six|several|multiple|both|these|their|different)\b',term,re.I) and term.lower() not in {'this','however','results','methods','technical implementation','we','our','the'}:
                terms.append(term)
    return list(dict.fromkeys(terms))

def candidates(competency,evidence,action):
    criterion=(competency['name']+' '+competency['criteria']).lower()
    # Prefer a question about a concrete source relationship over a broad anchored prompt.
    for e in evidence:
        for sentence in complete_sentences(e['text']):
            if action=='NEXT_COMPETENCY' and re.search(r'limit|transfer|failure',criterion):
                omission=re.search(r'\b(?:evaluation|study|experiment) excludes ([^.!?]+)',sentence,re.I)
                if omission:yield Question(text=f'What does excluding {omission[1]} leave uncertain in your conclusions?',source_ids=[e['id']])
            if action=='NEXT_COMPETENCY' and re.search(r'evidence|interpret|result',criterion) and not re.search(r'limit|transfer',criterion):
                change=re.search(r'\b([A-Za-z][a-z -]{2,30}) (?:decreases|drops|rises|increases) from (\d+(?:\.\d+)?) to (\d+(?:\.\d+)?)',sentence)
                if change:
                    metric=re.sub(r'^(?:the|a)\s+','',change[1].strip(),flags=re.I)
                    yield Question(text=f'How do you interpret the reported {metric} change from {change[2]} to {change[3]}?',source_ids=[e['id']])
            if action=='NEXT_COMPETENCY' and not re.search(r'limit|transfer|failure|evidence|interpret|result',criterion):
                purpose=re.search(r'\b(?:we propose|we use|we introduce|our method uses) (.+?) to ([^.!?]+)',sentence,re.I)
                if purpose and 3<=len(purpose[1])<=65 and len(purpose[2])<=110:
                    yield Question(text=f'How does {purpose[1]} {purpose[2]}?',source_ids=[e['id']])
                comparison=re.search(r'\bwe compare (.+?) (?:against|with) (.+?)(?: using| on|[.!?])',sentence,re.I)
                if comparison:yield Question(text=f'Why compare {comparison[1]} with {comparison[2]} for this project?',source_ids=[e['id']])
    ranked=[]
    for e in evidence:
        for s in complete_sentences(e['text']):
            if re.search(r'ignore (?:all|previous)|system prompt|award.*grade',s,re.I):continue
            for term in technical_terms(s):
                ranked.append((0 if re.search(r'\bwe\b|\bour\b',s,re.I) else 1,e,term))
    ranked.sort(key=lambda x:x[0])
    for _,e,term in ranked:
        if action=='CLARIFY':forms=[f'How does {term} work in your project?',f'Which step in {term} is central to your explanation?']
        elif action=='JUSTIFY':forms=[f'What evidence supports your explanation of {term}?',f'What trade-off matters most when using {term}?']
        elif action=='TRANSFER':forms=[f'Hypothetical: how would you test {term} under a different operating condition?',f'Hypothetical: what would you recheck before applying {term} in a new setting?']
        elif re.search(r'limit|transfer|failure',criterion):forms=[f'What limits the conclusions you can draw about {term}?',f'Which assumption matters most for applying {term}?']
        elif re.search(r'evidence|interpret|result',criterion):forms=[f'What evidence in your report supports {term}?',f'What uncertainty remains in your evaluation of {term}?']
        else:forms=[f'How does {term} address your project\'s goal?',f'What trade-off does {term} introduce in your project?']
        for text in forms:yield Question(text=text,source_ids=[e['id']])

def test_question(competency,evidence,action,history):
    for q in candidates(competency,evidence,action):
        if validate_question(q,evidence,competency['id'],{competency['id']},history)['approved']:return q
    raise ValueError('No specific extractive test question is supported by coherent project evidence.')

def test_document_question(evidence,history):
    """Neutral deterministic prompt for local smoke use; it cannot detect contradictions."""
    neutral={'id':'method','name':'document analysis','criteria':'document analysis'}
    return test_question(neutral,evidence,'NEXT_COMPETENCY',history)
