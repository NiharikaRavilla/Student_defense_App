"""Separate post-retrieval sufficiency judgments, never inferred from rank alone."""
import re
from typing import Literal
from pydantic import Field
from .schemas import StrictOutput
from .retrieval_options import terms, bm25
from .project_text import complete_sentences


class EvidenceQuote(StrictOutput):
    source_id: str
    quote: str = Field(min_length=1, max_length=2000)


class SufficiencyOutput(StrictOutput):
    status: Literal['sufficient','related_insufficient','no_support']
    rationale: str
    missing_aspects: list[str]
    quotes: list[EvidenceQuote]


class GroundingOutput(StrictOutput):
    supported: bool
    rationale: str
    quotes: list[EvidenceQuote]


def normalized(text):
    return ' '.join(text.split())


def verify_quotes(output, evidence):
    lookup = {e['id']:normalized(e['text']) for e in evidence}
    for quote in output.get('quotes',[]):
        if quote['source_id'] not in lookup or normalized(quote['quote']) not in lookup[quote['source_id']]:
            raise ValueError('Assessment quote is not an exact span of supplied evidence.')
    if output.get('status') == 'sufficient' and not output.get('quotes'):
        raise ValueError('Sufficiency needs at least one verified source quotation.')
    return output


def local_assessment(query, evidence, purpose='answer'):
    """Conservative, explicitly unvalidated lexical test policy; not a semantic judge."""
    sentences, owners = [], []
    for e in evidence:
        for sentence in complete_sentences(e['text']):
            if sentence.strip():
                sentences.append(sentence.strip())
                owners.append(e['id'])
    if not sentences:
        return {'status':'no_support','rationale':'No retrieved evidence.','missing_aspects':[query],'quotes':[]}
    scores = bm25(query,sentences)
    order = sorted(range(len(scores)),key=lambda i:(-scores[i],i))
    query_terms = set(terms(query))
    matching = [i for i in order if scores[i]>0][:4]
    if purpose=='interview' and not matching:
        matching=order[:2]  # Complete project statements can support reasoning without lexical rubric overlap.
    if purpose=='interview':
        representatives=[]
        for owner in dict.fromkeys(owners):representatives.append(owners.index(owner))
        matching=list(dict.fromkeys(matching+representatives))[:12]
    covered = set().union(*(set(terms(sentences[i])) for i in matching)) if matching else set()
    coverage = len(query_terms & covered)/max(1,len(query_terms))
    quotes = [{'source_id':owners[i],'quote':sentences[i][:2000]} for i in matching]
    query_lower = query.lower()
    asks_limit = bool(re.search(r'why|limit|cannot|not |uncertain|absence|missing|unmeasured',query_lower))
    asks_measurement = bool(re.search(r'how many|how much|score|rating|rate\b|f1|bleu|measur|obtain',query_lower))
    negated = any(re.search(r'\bno\b|\bnot\b|exclud|future work|propos|cannot|not performed',sentences[i],re.I) for i in matching[:2])
    measured = any(re.search(r'\b\d+(?:\.\d+)?\b',sentences[i]) for i in matching[:2])
    # An interview can ask open reasoning about a cited method even if no factual answer is available.
    generic = purpose=='interview' and bool(re.search(r'method|reasoning|design|decision|evidence|limit|transfer',query_lower))
    if not matching or (coverage < .25 and not generic):
        status = 'no_support'
    elif ((coverage >= .65) or generic) and not (asks_measurement and (not measured or negated) and not asks_limit):
        status = 'sufficient'
    else:
        status = 'related_insufficient'
    return {'status':status,'rationale':f'Lexical test policy: query-term coverage {coverage:.3f}; no independent entailment validation.',
            'missing_aspects':[] if status=='sufficient' else sorted(query_terms-covered),
            'quotes':quotes if status!='no_support' else []}


def assess(provider, query, evidence, purpose='answer'):
    mode = 'openai_structured_judge' if hasattr(provider,'assess_evidence') else 'lexical_test_policy_v1'
    try:
        output = provider.assess_evidence(query,evidence,purpose).model_dump() if hasattr(provider,'assess_evidence') else local_assessment(query,evidence,purpose)
        output = verify_quotes(SufficiencyOutput.model_validate(output).model_dump(),evidence)
        return {**output,'policy':mode,'purpose':purpose,'independently_verified':False,
                'source_ids':list(dict.fromkeys(q['source_id'] for q in output['quotes']))}
    except Exception:
        return {'status':'related_insufficient' if evidence else 'no_support','rationale':'Assessment failed closed; no project-specific answer authorized.',
                'missing_aspects':[query],'quotes':[],'source_ids':[],'policy':mode,'purpose':purpose,
                'independently_verified':False,'error_code':'assessment_failed'}


def review_question(provider, question, evidence):
    if hasattr(provider,'review_grounding'):
        try:
            output = provider.review_grounding(question,evidence).model_dump()
            verify_quotes(output,evidence)
            if output['supported'] and not output.get('quotes'):
                raise ValueError('A supported question requires an exact evidence quotation.')
            return {**output,'policy':'openai_grounding_review','independently_verified':False}
        except Exception:
            return {'supported':False,'rationale':'Grounding review failed closed.','policy':'openai_grounding_review','quotes':[],'independently_verified':False}
    from .question_quality import candidates
    supported=False;quotes=[]
    for category in ['method','evidence','limitations']:
        for action in ['NEXT_COMPETENCY','CLARIFY','JUSTIFY','TRANSFER']:
            for q in candidates({'id':category,'name':category,'criteria':category},evidence,action):
                if q.text==question:
                    supported=True
                    quotes=[{'source_id':e['id'],'quote':complete_sentences(e['text'])[0]} for e in evidence if e['id'] in q.source_ids]
                    break
    return {'supported':supported,'rationale':'Checked an extractive test question against complete supplied sentences; faculty must judge educational quality.',
            'policy':'extractive_test_grounding_v2','quotes':quotes,'independently_verified':False}
