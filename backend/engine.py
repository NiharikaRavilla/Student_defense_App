import copy
import time
import uuid
from typing import TypedDict
from difflib import SequenceMatcher
from langgraph.graph import StateGraph, END
from .retrieval import criterion_query
from .sufficiency import assess, review_question
from .project_text import complete_sentences
from .question_quality import validate_question


class InterviewState(TypedDict, total=False):
    session_id: str
    project_id: str
    artifact_id: str
    project_profile: dict
    student_id: str
    rubric: list
    competency_index: int
    competency_coverage: dict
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
    faculty_review_required: bool
    question_generated_at: float


def select_action(state):
    if len(state['history']) >= state['question_limit']:
        return 'END_INTERVIEW'
    criterion = state['rubric'][state['competency_index']]
    if not state['evaluation']['sufficient'] and state['follow_up_count'] < criterion['follow_up_limit']:
        # The transient request answer is removed before persistence. Resume must
        # make the same decision from the durable, most recent history entry.
        answer=state['history'][-1]['answer']
        return 'JUSTIFY' if len(answer.split()) >= 15 else 'CLARIFY'
    return 'NEXT_COMPETENCY'


def checked_ids(result, evidence):
    allowed = {e['id'] for e in evidence}
    if not result.source_ids or not set(result.source_ids) <= allowed:
        raise ValueError('Provider returned unsupported source references; no result was saved.')


class InterviewEngine:
    def __init__(self, llm, retrieve, assess_evidence=None, project_context=None):
        self.llm, self.retrieve = llm, retrieve
        self.assess_evidence = assess_evidence or (lambda query,evidence,purpose:assess(llm,query,evidence,purpose))
        self.project_context=project_context or (lambda pid:{})
        graph = StateGraph(InterviewState)
        graph.add_node('evaluate_response', self.evaluate)
        graph.add_node('update_competency', self.update)
        graph.add_node('select_next_action', self.decide)
        graph.add_node('retrieve_evidence', self.evidence)
        graph.add_node('generate_question', self.question)
        graph.add_node('finalize_interview', self.finalize)
        graph.set_entry_point('evaluate_response')
        graph.add_edge('evaluate_response', 'update_competency')
        graph.add_edge('update_competency', 'select_next_action')
        graph.add_conditional_edges('select_next_action', lambda s: 'finish' if s['action'] == 'END_INTERVIEW' else 'continue', {'finish': 'finalize_interview', 'continue': 'retrieve_evidence'})
        graph.add_edge('retrieve_evidence', 'generate_question')
        graph.add_edge('generate_question', END)
        graph.add_edge('finalize_interview', END)
        self.graph = graph.compile()

    def start(self, session_id, project_id, student_id, rubric, prior_questions=None, artifact_id=None):
        state = dict(session_id=session_id, project_id=project_id, student_id=student_id, rubric=copy.deepcopy(rubric), competency_index=0,
                     competency_coverage={}, unresolved_concepts=[], history=[], action='TRANSFER' if prior_questions else 'NEXT_COMPETENCY', follow_up_count=0,
                     status='active', started_at=time.time(), remaining_time=1200, question_limit=6,
                     question_count_policy='fixed-six-v1',
                     processed={}, prior_questions=prior_questions or [])
        if artifact_id:
            state.update(artifact_id=artifact_id,project_profile=self.project_context(project_id,artifact_id))
        return {**state, **self.question({**state, **self.evidence(state)})}

    def retrieve_for(self,state,query):
        if state.get('artifact_id'):
            return self.retrieve(state['project_id'],query,artifact_id=state['artifact_id'])
        return self.retrieve(state['project_id'],query)

    def evidence(self, state):
        criterion = state['rubric'][state['competency_index']]
        query = criterion_query(criterion)
        evidence = self.retrieve_for(state, query)
        decision = self.assess_evidence(query,evidence,'interview')
        return {'evidence': evidence, 'retrieval_query': query,'evidence_sufficiency':decision}

    def question(self, state):
        profile=state.get('project_profile') or self.project_context(state['project_id'])
        previous=[{**h['question'],'student_answer':h['answer'],'reasoning_gap':h['evaluation'].get('gap','')} for h in state['history']]+state.get('prior_questions',[])
        initial=state['competency_index'];valid={c['id'] for c in state['rubric']}
        anchors=' '.join(claim['text'] for claim in profile.values() if isinstance(claim,dict) and claim.get('source_ids'))[:900]
        plans=[('primary',initial),('additional_project_context',initial)]
        plans.extend(('alternate_competency',i) for i in range(initial+1,len(state['rubric'])))
        attempts=[];last_evidence=[];last_decision={};last_index=initial

        def diversify(evidence):
            # Prefer documents and passages not yet used in this assessment.
            # IDs are included in new contexts; filenames cover saved legacy contexts.
            def document(e):return e.get('artifact_id') or e['source'].split(' · ')[0]
            documents={};passages={}
            for turn in state['history']:
                for key in {document(e) for e in turn['question']['sources']}:
                    documents[key]=documents.get(key,0)+1
                for e in turn['question']['sources']:
                    passages[e['id']]=passages.get(e['id'],0)+1
            return sorted(evidence,key=lambda e:(documents.get(document(e),0),passages.get(e['id'],0)))

        def generate(index,evidence,decision,stage,action):
            criterion=state['rubric'][index]
            attempt={'stage':stage,'competency':criterion['id'],'provider':self.llm.name,
                'source_ids':[e['id'] for e in evidence],'sufficiency':decision,'generator_called':True}
            attempts.append(attempt)
            try:
                enriched={**criterion,'project_profile':profile}
                candidate=self.llm.question(enriched,evidence,action,previous)
                checks=validate_question(candidate,evidence,criterion['id'],valid,previous)
                attempt['candidate']=candidate.text;attempt['quality_validation']=checks
                if not checks['approved']:return None
                review=review_question(self.llm,candidate.text,evidence)
                attempt['grounding_review']=review
                if not review['supported']:return None
                question={**candidate.model_dump(),'id':str(uuid.uuid4()),'competency':criterion['id'],
                    'action':action,'generation_action':action,'sources':[e for e in evidence if e['id'] in candidate.source_ids],
                    'retrieval_context':evidence,'ranked_context':evidence,'retrieval_query':criterion_query(criterion),
                    'evidence_sufficiency':decision,'grounding_review':review,'quality_validation':checks,
                    'question_kind':'hypothetical' if candidate.text.startswith('Hypothetical:') else 'evidence_grounded',
                    'generator_called':True,'generation_discarded':False,'generation_attempts':list(attempts),
                    'generated_at':time.time(),'provider_mode':self.llm.name}
                return {'current_question':question,'evidence':evidence,'evidence_sufficiency':decision,
                    'competency_index':index,'follow_up_count':state['follow_up_count'] if index==initial else 0,
                    'generation_audit':state.get('generation_audit',[])+attempts,'faculty_review_required':False,
                    'question_generated_at':question['generated_at']}
            except Exception as exc:
                # Retain a reviewable failure category without exposing provider errors to students.
                attempt['error_code']='question_generation_or_validation_failed';attempt['error_type']=type(exc).__name__
                return None

        # At most four grounded candidates plus one supported, explicitly hypothetical candidate.
        for stage,index in plans[:4]:
            criterion=state['rubric'][index]
            query=criterion_query(criterion)+((' '+anchors) if stage=='additional_project_context' else '')
            evidence=state.get('evidence',[]) if stage=='primary' else self.retrieve_for(state,query)
            evidence=diversify([e for e in evidence if complete_sentences(e['text']) and not e.get('normalization',{}).get('warnings')])
            decision=self.assess_evidence(query,evidence,'interview')
            last_evidence,last_decision,last_index=evidence,decision,index
            approved_ids={q['source_id'] for q in decision.get('quotes',[])}
            # Keep complete approved-source paragraphs, not disconnected line snippets. Grounding still checks the candidate.
            context=[e for e in evidence if e['id'] in approved_ids]
            if decision['status']!='sufficient' or not context:
                attempts.append({'stage':stage,'competency':criterion['id'],'provider':self.llm.name,
                    'source_ids':[e['id'] for e in evidence],'sufficiency':decision,'generator_called':False})
                continue
            action=state['action'] if index==initial else 'NEXT_COMPETENCY'
            result=generate(index,context,decision,stage,action)
            if result:return result

        profile_ids={i for claim in profile.values() if isinstance(claim,dict) for i in claim.get('source_ids',[])}
        hypothetical_context=[e for e in last_evidence if e['id'] in profile_ids]
        if last_decision.get('status')=='related_insufficient' and hypothetical_context:
            result=generate(last_index,hypothetical_context,last_decision,'project_anchored_hypothetical','TRANSFER')
            if result:return result
        return {'status':'faculty_review','faculty_review_required':True,'current_question':None,
            'generation_audit':state.get('generation_audit',[])+attempts,
            'termination_reason':'no_approved_project_specific_question'}

    def evaluate(self, state):
        criterion = state['rubric'][state['competency_index']]
        if not state['current_question']['sources']:
            return {'evaluation':{'observation':'Hypothetical reasoning response recorded; no project-specific factual correctness was established.',
                    'gap':'Obtain supporting project evidence before making a factual claim.','sufficient':False,
                    'uncertainty':'No supported project-specific conclusion or learning gain is inferred.','source_ids':[]},
                    'remaining_time':max(0,1200-(time.time()-state['started_at']))}
        result = self.llm.evaluate(state['answer'], criterion, state['current_question']['sources'])
        checked_ids(result, state['current_question']['sources'])
        return {'evaluation': result.model_dump(), 'remaining_time': max(0, 1200 - (time.time()-state['started_at']))}

    def update(self, state):
        evaluation = state['evaluation']
        criterion = state['rubric'][state['competency_index']]
        coverage = {**state['competency_coverage'], criterion['id']: ('hypothetical_only' if not state['current_question']['sources'] else
                    'evidence_observed' if evaluation['sufficient'] else 'needs_review')}
        history = state['history'] + [{'question': state['current_question'], 'answer': state['answer'], 'evaluation': evaluation,
            'coverage_after':copy.deepcopy(coverage),'competency_index_before':state['competency_index'],
            'follow_up_count_before':state['follow_up_count'],'follow_up_limit':criterion['follow_up_limit'],
            'remaining_time_after_evaluation':state['remaining_time']}]
        latest = {h['question']['competency']: h['evaluation'] for h in history}
        gaps = [evaluation['gap'] for evaluation in latest.values() if evaluation['gap'] and not evaluation['sufficient']]
        return {'competency_coverage': coverage, 'history': history, 'unresolved_concepts': list(dict.fromkeys(gaps))}

    def decide(self, state):
        action = select_action(state)
        history = copy.deepcopy(state['history'])
        history[-1]['next_action'] = action
        history[-1]['decision_reason'] = ('question_limit' if len(state['history'])>=state['question_limit'] else
            'insufficient_response_with_followup_budget' if action in {'CLARIFY','JUSTIFY'} else
            'last_competency_reached' if action=='END_INTERVIEW' else 'advance_after_sufficiency_or_exhausted_followup_budget')
        result = {'action': action, 'history': history}
        if action == 'NEXT_COMPETENCY':
            result.update(competency_index=(state['competency_index']+1)%len(state['rubric']), follow_up_count=0)
        elif action != 'END_INTERVIEW':
            result['follow_up_count'] = state['follow_up_count']+1
        return result

    def finalize(self, state, reason=None):
        if len(state['history']) < state['question_limit']:
            raise ValueError('All questions must be answered before completing the assessment.')
        items = []
        for criterion in state['rubric']:
            observations = [h for h in state['history'] if h['question']['competency'] == criterion['id']]
            items.append({'competency': criterion['name'], 'status': state['competency_coverage'].get(criterion['id'], 'not_observed'),
                          'observations': [{'answer_excerpt': h['answer'][:300], **h['evaluation'], 'sources': h['question']['sources']} for h in observations]})
        termination=reason or 'question_limit'
        return {'status': 'completed','termination_reason':termination, 'feedback': {'label': 'Provisional formative feedback — instructor review required', 'provider': self.llm.name,
                'competencies': items, 'review_areas': state['unresolved_concepts'],
                'reflection_prompt': 'Which explanation changed? Cite a project passage, describe a gap, and revise your reasoning without overstating the evidence.'}}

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
        if state['status']!='completed' or len(state['history'])>=6:
            raise ValueError('This assessment cannot be resumed.')
        state['previous_completions']=state.get('previous_completions',[])+[{
            'termination_reason':state.pop('termination_reason',None),
            'feedback':state.pop('feedback',None),'answered':len(state['history'])}]
        state.update(status='active',faculty_review_required=False)
        state.update(self.decide(state))
        state.update(self.evidence(state))
        state.update(self.question(state))
        return state
