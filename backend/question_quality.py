"""Mechanical presentation checks for LLM-drafted questions; no semantic-certification claim."""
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
