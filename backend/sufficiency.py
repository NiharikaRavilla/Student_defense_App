"""Separate post-retrieval sufficiency judgments, never inferred from rank alone."""
from typing import Literal
from pydantic import Field
from .schemas import StrictOutput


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


def assess(provider, query, evidence, purpose='answer'):
    mode = 'openai_structured_judge'
    try:
        output = provider.assess_evidence(query,evidence,purpose).model_dump()
        output = verify_quotes(SufficiencyOutput.model_validate(output).model_dump(),evidence)
        return {**output,'policy':mode,'purpose':purpose,'independently_verified':False,
                'source_ids':list(dict.fromkeys(q['source_id'] for q in output['quotes']))}
    except Exception:
        return {'status':'related_insufficient' if evidence else 'no_support','rationale':'Assessment failed closed; no project-specific answer authorized.',
                'missing_aspects':[query],'quotes':[],'source_ids':[],'policy':mode,'purpose':purpose,
                'independently_verified':False,'error_code':'assessment_failed'}


def review_question(provider, question, evidence):
    try:
        output = provider.review_grounding(question,evidence).model_dump()
        verify_quotes(output,evidence)
        return {**output,'policy':'openai_grounding_review','independently_verified':False}
    except Exception:
        return {'supported':False,'rationale':'Grounding review failed closed.','policy':'openai_grounding_review','quotes':[],'independently_verified':False}
