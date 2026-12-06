"""Versioned human review instrument; no scores are filled by an AI provider."""
RUBRIC_VERSION = 'faculty-interview-v1'
DIMENSIONS = [
 ('project_relevance','Project relevance',[
  'Unrelated to the uploaded project or its stated scope.',
  'Only loosely topical; important project context is missed.',
  'Relevant to the project, with some generic or misplaced content.',
  'Closely tied to a specific project decision or result.',
  'Precisely situated in project evidence and its intended scope.']),
 ('technical_accuracy','Technical accuracy',[
  'Contains a material technical error or endorses a misconception.',
  'Contains misleading simplifications or several minor errors.',
  'Broadly correct but needs a substantive qualification.',
  'Technically correct with only minor imprecision.',
  'Technically precise; distinguishes assumptions, findings and uncertainty.']),
 ('evidence_grounding','Evidence grounding',[
  'Invents or contradicts project facts.',
  'Factual premises lack adequate source support.',
  'Some support exists but a premise or citation needs checking.',
  'Project-specific premises are supported by the cited passages.',
  'All factual premises are traceable; missing evidence and hypotheticals are explicit.']),
 ('rubric_alignment','Rubric alignment',[
  'Does not assess the intended competency.',
  'Touches the competency without eliciting its key reasoning.',
  'Addresses part of the competency with incomplete emphasis.',
  'Elicits the intended reasoning and evidence.',
  'Directly probes the criterion and distinguishes depth of understanding.']),
 ('question_difficulty','Question difficulty appropriateness',[
  'Inaccessible, trivial or unfair for the stated context.',
  'Substantially mismatched to the student response or course level.',
  'Generally suitable but poorly calibrated in one respect.',
  'Appropriately challenging with understandable demands.',
  'Well calibrated; supports progression without unnecessary burden.']),
 ('followup_relevance','Follow-up relevance',[
  'Ignores the response or reinforces an error.',
  'Responds superficially without addressing the actual gap.',
  'Addresses a plausible gap but misses a key issue.',
  'Directly addresses an identifiable gap in the previous response.',
  'Precisely diagnoses the gap and elicits useful clarification or justification.']),
 ('conceptual_depth','Conceptual depth',[
  'Only rote recall or unsupported opinion.',
  'Minimal explanation without reasoning about evidence.',
  'Some reasoning, but alternatives and assumptions are shallow.',
  'Requires justified analysis of choices, evidence or limitations.',
  'Requires critical reasoning, alternatives or carefully bounded transfer.']),
 ('competency_coverage','Competency coverage',[
  'Key competencies are omitted or falsely marked demonstrated.',
  'Coverage is severely imbalanced or weakly supported.',
  'Most competencies are attempted; gaps remain.',
  'Competencies receive appropriate opportunities and traceable observations.',
  'Coverage is balanced; observed, missing and hypothetical evidence are distinguished.']),
 ('feedback_usefulness','Feedback usefulness',[
  'Incorrect, harmful or unusable feedback.',
  'Vague judgments with little actionable guidance.',
  'Some actionable guidance but weak connection to the actual response.',
  'Specific feedback linked to responses and a feasible improvement.',
  'Accurate, evidence-linked guidance that supports reflection and revision.']),
 ('fairness_clarity','Student fairness and clarity',[
  'Confusing, biased or imposes irrelevant barriers.',
  'Substantial ambiguity or unnecessary language/format burden.',
  'Understandable with some ambiguity or avoidable burden.',
  'Clear, respectful and accessible without irrelevant demands.',
  'Precise and fair; permits different valid explanations and expresses uncertainty.']),
]


def instrument():
    return {'version':RUBRIC_VERSION,'dimensions':[{'id':key,'name':name,'anchors':{str(i+1):anchor for i,anchor in enumerate(anchors)}} for key,name,anchors in DIMENSIONS],
       'rating_note':'1 is weakest, 5 is strongest. Leave unrated or use N/A with a reason. These human ratings are not student grades.',
       'cognitive_levels':{'1':'Recall / identify','2':'Explain / interpret','3':'Apply / analyze','4':'Critique / compare alternatives','5':'Transfer / synthesize under new assumptions'},
       'cognitive_level_note':'Optional faculty-observed demand, distinct from difficulty appropriateness. The engine has no explicit numeric difficulty controller.',
       'reference_verdicts':['not_rated','appropriate','unnecessary','missed_opportunity','irrelevant','unclear'],
       'misconception_verdicts':['not_rated','not_applicable','correctly_challenged','missed','reinforced','unclear'],
       'flags':['technical_inaccuracy','unsupported_claim','misconception_missed','unnecessary_followup','repetition','unclear_question','fairness_concern','feedback_issue','other']}
