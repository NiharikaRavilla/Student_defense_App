from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Competency(BaseModel):
    id: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=3, max_length=120)
    criteria: str = Field(min_length=10, max_length=2000)
    weight: float = Field(default=1, gt=0, le=100)
    follow_up_limit: int = Field(default=1, ge=0, le=3)


DEFAULT_RUBRIC = [
    Competency(id='method', name='Method justification', criteria='Explain the method, justify a design decision and compare an alternative.'),
    Competency(id='evidence', name='Evidence interpretation', criteria='Use reported results to justify a claim and explain what the comparison supports.'),
    Competency(id='limits', name='Limitations and transfer', criteria='Identify a limitation and reason about a change to the data or deployment setting.'),
]


class NewProject(BaseModel):
    title: str = Field(min_length=3, max_length=160)


class RubricInput(BaseModel):
    competencies: list[Competency] = Field(min_length=1, max_length=8)


class Answer(BaseModel):
    text: str = Field(min_length=1, max_length=12000)
    request_id: str = Field(min_length=8, max_length=100)
    question_id: str


class ReflectionInput(BaseModel):
    text: str = Field(min_length=20, max_length=12000)
    revision: str = Field(min_length=20, max_length=12000)


class Question(StrictOutput):
    text: str = Field(min_length=10, max_length=2000)
    source_ids: list[str] = Field(min_length=1, max_length=5)


class SourceQuote(StrictOutput):
    source_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=1, max_length=2000)


class DocumentIssue(StrictOutput):
    id: str = Field(min_length=1, max_length=60)
    kind: Literal['claim','method','result','inconsistency','tension','unresolved_gap','other']
    description: str = Field(min_length=10, max_length=1200)
    quotes: list[SourceQuote] = Field(min_length=1, max_length=5)


class DocumentAnalysis(StrictOutput):
    issues: list[DocumentIssue] = Field(min_length=1, max_length=12)


class DocumentProbe(StrictOutput):
    issue_id: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=25, max_length=420)
    source_ids: list[str] = Field(min_length=1, max_length=5)


class Evaluation(StrictOutput):
    observation: str = Field(min_length=10, max_length=3000)
    gap: str = Field(max_length=2000)
    recommendation: str = Field(min_length=10, max_length=1200)
    sufficient: bool
    uncertainty: str = Field(min_length=1, max_length=1000)
    source_ids: list[str] = Field(min_length=1, max_length=5)


class Claim(StrictOutput):
    text: str
    source_ids: list[str]


class Profile(StrictOutput):
    research_problem: Claim
    proposed_method: Claim
    algorithms_architectures: Claim
    technical_contributions: Claim
    design_decisions: Claim
    experimental_setup: Claim
    evaluation_metrics: Claim
    findings: Claim
    limitations: Claim
    terminology: Claim
