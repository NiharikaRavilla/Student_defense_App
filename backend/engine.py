import copy
import re
import time
import uuid
from typing import TypedDict
from langgraph.graph import StateGraph, END
from .sufficiency import assess, review_question
from .project_text import complete_sentences
from .question_quality import validate_question
from .retrieval_options import bm25


class InterviewState(TypedDict, total=False):
    session_id: str
    project_id: str
    artifact_id: str
    project_profile: dict
    student_id: str
    unresolved_concepts: list
    history: list
    evidence: list
    retrieval_query: str
    evidence_sufficiency: dict
    action: str
    follow_up_count: int
    status: str
    started_at: float
    remaining_time: float
    question_limit: int
    question_count_policy: str
    previous_completions: list
    answer: str
    request_id: str
    processed: dict
    current_question: dict
    evaluation: dict
    feedback: dict
    prior_questions: list
    project_context_manifest: dict
    run_metadata: dict
    provider_trace: list
    termination_reason: str
    generation_audit: list
    question_generated_at: float
    document_issues: list


def select_action(state):
    if len(state['history']) >= state['question_limit']:
        return 'END_INTERVIEW'
    if not state['evaluation']['sufficient'] and state['follow_up_count'] < 1:
        return 'CLARIFY'
    return 'NEXT_DOCUMENT_ISSUE'


def checked_ids(result, evidence):
    allowed = {e['id'] for e in evidence}
    if not result.source_ids or not set(result.source_ids) <= allowed:
        raise ValueError('Provider returned unsupported source references; no result was saved.')


def align_document_citations(candidate,evidence):
    """Keep citations complete and include passages that support named terms in the question."""
    coherent=[e for e in evidence if complete_sentences(e['text'])]
    by_id={e['id']:e for e in coherent}
    ids=list(dict.fromkeys(cid for cid in candidate.source_ids if cid in by_id))
    identifiers=re.findall(r'\b(?:[A-Z]{2,}[A-Za-z0-9.-]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|\d+(?:\.\d+)?%?)\b',candidate.text)
    for token in identifiers:
        if any(token.lower() in by_id[cid]['text'].lower() for cid in ids):
            continue
        match=next((e for e in coherent if re.search(r'(?<!\w)'+re.escape(token)+r'(?!\w)',e['text'],re.I)),None)
        if match and match['id'] not in ids and len(ids)<5:
            ids.append(match['id'])
    payload=candidate.model_dump()
    payload['source_ids']=ids
    return type(candidate)(**payload)


def trim_secondary_question(candidate):
    """Turn a joined pair of interrogatives into its first focused question."""
    match=re.search(r'\band\s+(?:why|how|what|which|identify|explain)\b',candidate.text,re.I)
    if not match:
        return None
    text=candidate.text[:match.start()].rstrip(' ,;:')
    if not text:
        return None
    text=text.rstrip('?')+'?'
    payload=candidate.model_dump()
    payload['text']=text
    try:
        return type(candidate)(**payload)
    except Exception:
        return None


class InterviewEngine:
    def __init__(self, llm, retrieve, assess_evidence=None, project_context=None, retrieve_document=None):
        self.llm, self.retrieve = llm, retrieve
        self.assess_evidence = assess_evidence or (lambda query,evidence,purpose:assess(llm,query,evidence,purpose))
        self.project_context=project_context or (lambda pid:{})
        self.retrieve_document=retrieve_document
        graph = StateGraph(InterviewState)
        graph.add_node('evaluate_response', self.evaluate)
        graph.add_node('record_answer', self.update)
        graph.add_node('select_next_action', self.decide)
        graph.add_node('retrieve_evidence', self.evidence)
        graph.add_node('generate_question', self.question)
        graph.add_node('finalize_interview', self.finalize)
        graph.set_entry_point('evaluate_response')
        graph.add_edge('evaluate_response', 'record_answer')
        graph.add_edge('record_answer', 'select_next_action')
        graph.add_conditional_edges('select_next_action', lambda s: 'finish' if s['action'] == 'END_INTERVIEW' else 'continue', {'finish': 'finalize_interview', 'continue': 'retrieve_evidence'})
        graph.add_edge('retrieve_evidence', 'generate_question')
        graph.add_edge('generate_question', END)
        graph.add_edge('finalize_interview', END)
        self.graph = graph.compile()

    def start(self, session_id, project_id, student_id, rubric=None, prior_questions=None, artifact_id=None):
        state = dict(session_id=session_id, project_id=project_id, student_id=student_id,
                     unresolved_concepts=[], history=[], action='ADAPT_TO_PRIOR_WORK' if prior_questions else 'START_DOCUMENT_ANALYSIS', follow_up_count=0,
                     status='active', started_at=time.time(), remaining_time=1200, question_limit=6,
                     question_count_policy='fixed-six-v1',
                     processed={}, prior_questions=prior_questions or [])
        if artifact_id:
            state.update(artifact_id=artifact_id)
        return {**state, **self.initial_document_question(state)}

    def initial_document_question(self,state):
        evidence=(self.retrieve_document(state['project_id'],state['artifact_id'])
                  if self.retrieve_document and state.get('artifact_id') else
                  self.retrieve_for(state,'central claims, method choices, reported results, inconsistencies, tensions, and other reasoning angles across the report'))
        evidence=[e for e in evidence if e['text'].strip()]
        previous=[{'text':h['question']['text'],'question':h['question']['text'],'student_answer':h['answer'],
            'evaluation':h.get('evaluation',{}),'reasoning_gap':h.get('evaluation',{}).get('gap',''),
            'issue_id':h['question'].get('document_issue_id'),
            'follow_up_already_used':any(
                earlier.get('question',{}).get('document_issue_id')==h['question'].get('document_issue_id')
                and earlier.get('follow_up_count_before',0)>=1
                for earlier in state.get('history',[]))}
            for h in state.get('history',[])]+state.get('prior_questions',[])
        issue_set=state.get('document_issues',[])
        if not evidence or not any(complete_sentences(e['text']) for e in evidence):
            attempt={'stage':'whole_paper_probe','provider':self.llm.name,
                'document_passage_count':len(evidence),'generator_called':False,
                'error_code':'no_coherent_document_passages'}
            return {'status':'question_retry','current_question':None,'evidence':[],
                'generation_audit':state.get('generation_audit',[])+[attempt],
                'generation_error':'The paper did not yield coherent text passages. Check that it has a readable text layer and retry.'}
        attempt={'stage':'whole_paper_probe','provider':self.llm.name,
                 'document_passage_count':len(evidence),'generator_called':True}
        try:
            source_map={e['id']:e for e in evidence if complete_sentences(e['text'])}
            if hasattr(self.llm,'analyze_document') and not issue_set:
                analysis=self.llm.analyze_document(evidence)
                verified=[]
                for issue in analysis.issues:
                    quotes=[]
                    for quote in issue.quotes:
                        source=source_map.get(quote.source_id)
                        if source and ' '.join(quote.quote.split()) in ' '.join(source['text'].split()):
                            quotes.append(quote.model_dump())
                    if issue.kind=='inconsistency' and len(quotes)<2:
                        continue
                    if quotes:
                        verified.append({**issue.model_dump(),'quotes':quotes})
                if not verified:
                    raise ValueError('No verifiable reasoning angle was identified across claims, methods, results, inconsistencies, tensions, or other topics.')
                issue_set=verified
            if hasattr(self.llm,'analyze_document'):
                issue_passages={}
                for issue in issue_set:
                    quote_ids={q['source_id'] for q in issue['quotes'] if q['source_id'] in source_map}
                    passages=list(source_map.values())
                    scores=bm25(issue['description'],[e['text'] for e in passages])
                    ranked=sorted(enumerate(passages),key=lambda item:(-scores[item[0]],item[0]))
                    related=[e['id'] for index,e in ranked if scores[index]>0 and e['id'] not in quote_ids][:10]
                    selected_ids=quote_ids|set(related)
                    issue_passages[issue['id']]=[e for e in passages if e['id'] in selected_ids]
                supporting=[]
                seen=set()
                for passages in issue_passages.values():
                    for passage in passages:
                        if passage['id'] not in seen:
                            supporting.append(passage);seen.add(passage['id'])
                if not issue_set or not supporting:
                    raise ValueError('The document analysis did not provide citeable evidence.')
            else:
                supporting=evidence
            checks=None;feedback=None;candidate=None;selected_issue=None;review=None;cited=[]
            for draft_number in range(2):
                if hasattr(self.llm,'analyze_document'):
                    candidate=self.llm.document_question(issue_set,supporting,previous,feedback=feedback)
                    selected_issue=next((i for i in issue_set if i['id']==candidate.issue_id),None)
                    if selected_issue is None:
                        feedback=['issue_id_not_found'];continue
                    issue_evidence=issue_passages.get(selected_issue['id'],[])
                    candidate=align_document_citations(candidate,issue_evidence)
                    validation_evidence=issue_evidence
                else:
                    candidate=self.llm.document_question(evidence,previous,feedback=feedback)
                    candidate=align_document_citations(candidate,evidence)
                    validation_evidence=evidence
                checks=validate_question(candidate,validation_evidence,'document_analysis',{'document_analysis'},previous)
                if 'multiple_subquestions' in checks['errors']:
                    focused=trim_secondary_question(candidate)
                    if focused is not None:
                        focused_checks=validate_question(focused,validation_evidence,'document_analysis',{'document_analysis'},previous)
                        if focused_checks['approved']:
                            candidate=focused
                            checks={**focused_checks,'single_question_fallback':True}
                if not checks['approved']:
                    feedback=checks['errors']
                    attempt.setdefault('draft_validation_attempts',[]).append(checks)
                    continue
                cited=[e for e in validation_evidence if e['id'] in candidate.source_ids]
                if len(cited)!=len(set(candidate.source_ids)):
                    feedback=['source_ids_outside_selected_document_issue']
                    attempt.setdefault('draft_validation_attempts',[]).append({'errors':feedback})
                    continue
                review=review_question(self.llm,candidate.text,cited)
                attempt.setdefault('grounding_attempts',[]).append(review)
                if review['supported']:
                    break
                feedback=['grounding_review_failed']
            attempt['candidate']=candidate.text
            attempt['source_ids']=candidate.source_ids
            attempt['quality_validation']=checks
            if not checks['approved']:
                raise ValueError('Question quality validation failed.')
            attempt['grounding_review']=review
            if not review or not review['supported']:
                raise ValueError('Question grounding review failed.')
            question={**candidate.model_dump(),'id':str(uuid.uuid4()),'competency':'document_analysis',
                'document_issue_id':selected_issue['id'] if selected_issue else 'test_adapter',
                'action':'PAPER_PROBE','generation_action':'PAPER_PROBE','sources':cited,
                'retrieval_context':cited,'ranked_context':cited,
                'retrieval_query':'whole-paper claims, methods, results, inconsistencies, tensions, and other reasoning angles',
                'grounding_review':review,'quality_validation':checks,
                'question_kind':'document_analysis','generator_called':True,'generation_discarded':False,
                'generation_attempts':[attempt],'generated_at':time.time(),'provider_mode':self.llm.name}
            attempt['document_issue_count']=len(issue_set)
            return {'status':'active','current_question':question,'evidence':cited,
                'document_issues':issue_set,'generation_audit':state.get('generation_audit',[])+[attempt],
                'question_generated_at':question['generated_at']}
        except Exception as exc:
            attempt['document_issue_count']=len(issue_set)
            attempt.setdefault('generator_called',False if 'candidate' not in locals() else True)
            attempt['error_code']='document_probe_not_approved'
            attempt['error_type']=type(exc).__name__
            return {'status':'question_retry','current_question':None,'evidence':[],
                'document_issues':issue_set,'generation_audit':state.get('generation_audit',[])+[attempt],
                'generation_error':'The app could not prepare a grounded probe from the paper. Retry the paper-wide analysis.'}
    def retrieve_for(self,state,query):
        if state.get('artifact_id'):
            return self.retrieve(state['project_id'],query,artifact_id=state['artifact_id'])
        return self.retrieve(state['project_id'],query)

    def evidence(self, state):
        query='whole-paper claims, methods, results, inconsistencies, tensions, and other unresolved reasoning angles'
        if self.retrieve_document and state.get('artifact_id'):
            evidence=self.retrieve_document(state['project_id'],state['artifact_id'])
        else:
            evidence=self.retrieve_for(state,query)
        return {'evidence':evidence,'retrieval_query':query}

    def question(self, state):
        return self.initial_document_question(state)
    def evaluate(self, state):
        result=self.llm.evaluate(state['answer'],state['current_question']['text'],state['current_question']['sources'])
        checked_ids(result,state['current_question']['sources'])
        return {'evaluation':result.model_dump(),'remaining_time':max(0,1200-(time.time()-state['started_at']))}

    def update(self, state):
        evaluation=state['evaluation']
        history=state['history']+[{'question':state['current_question'],'answer':state['answer'],'evaluation':evaluation,
            'follow_up_count_before':state['follow_up_count'],'remaining_time_after_evaluation':state['remaining_time']}]
        gaps=[h['evaluation']['gap'] for h in history if h['evaluation'].get('gap') and not h['evaluation'].get('sufficient')]
        return {'history':history,'unresolved_concepts':list(dict.fromkeys(gaps))}

    def decide(self, state):
        action=select_action(state)
        history=copy.deepcopy(state['history'])
        history[-1]['next_action']=action
        history[-1]['decision_reason']=('question_limit' if len(state['history'])>=state['question_limit'] else
            'probe_unresolved_reasoning' if action=='CLARIFY' else 'move_to_another_document_issue')
        result={'action':action,'history':history}
        result['follow_up_count']=state['follow_up_count']+1 if action=='CLARIFY' else 0
        return result

    def finalize(self, state, reason=None):
        if len(state['history'])<state['question_limit']:
            raise ValueError('All questions must be answered before completing the assessment.')
        strengths=[]
        areas_to_strengthen=[]
        improvement_steps=[]
        observations=[]
        for number,h in enumerate(state['history'],start=1):
            evaluation=h.get('evaluation',{})
            question=h.get('question',{})
            item={'question_number':number,'question':question.get('text',''),
                  'answer_excerpt':h.get('answer','')[:300]}
            observations.append({**item,**evaluation,'sources':question.get('sources',[])})
            if evaluation.get('sufficient') and evaluation.get('observation'):
                strengths.append({**item,'observation':evaluation['observation']})
            gap=evaluation.get('gap','').strip()
            if gap:
                areas_to_strengthen.append({**item,'gap':gap})
            recommendation=evaluation.get('recommendation','').strip()
            if recommendation:
                improvement_steps.append({**item,'recommendation':recommendation})
        return {'status':'completed','termination_reason':reason or 'question_limit','feedback':{
            'schema_version':1,'label':'Your interview report','provider':self.llm.name,
            'strengths':strengths,'areas_to_strengthen':areas_to_strengthen,
            'improvement_steps':improvement_steps,'observations':observations,
            'unresolved_reasoning':state['unresolved_concepts']}}
    def answer(self, state, text, request_id):
        # Database transaction saves the returned state atomically, including idempotency key.
        result = dict(self.graph.invoke({**copy.deepcopy(state), 'question_limit':6,
            'question_count_policy':'fixed-six-v1', 'answer': text, 'request_id': request_id}))
        result['processed'] = {**state.get('processed', {}), request_id: state['current_question']['id']}
        result.pop('answer', None)
        return result

    def resume(self, saved):
        state=copy.deepcopy(saved)
        state.update(question_limit=6,question_count_policy='fixed-six-v1')
        if state['status']=='active':return state
        if state['status']=='question_retry':
            state['status']='active'
            state.update(self.question(state))
            return state
        if state['status']!='completed' or len(state['history'])>=6:
            raise ValueError('This assessment cannot be resumed.')
        state['previous_completions']=state.get('previous_completions',[])+[{
            'termination_reason':state.pop('termination_reason',None),
            'feedback':state.pop('feedback',None),'answered':len(state['history'])}]
        state.update(status='active')
        state.update(self.decide(state))
        state.update(self.evidence(state))
        state.update(self.question(state))
        return state
