"""Mechanical metrics and constructed references, distinct from faculty judgments."""
import re
from difflib import SequenceMatcher


def normalized(text):
    return ' '.join(re.findall(r'\w+',text.lower()))


def session_metrics(state,labels=None):
    turns=state.get('history',[])
    rubric=state.get('rubric',[])
    texts=[normalized(h['question']['text']) for h in turns]
    pairs=[(a,b) for i,a in enumerate(texts) for b in texts[i+1:]]
    generated=[h['question'] for h in turns if h['question'].get('generator_called')]
    known={c['id'] for c in rubric}
    attempted={h['question']['competency'] for h in turns}&known
    coverage=state.get('competency_coverage',{})
    result={'source':'Observed traces; constructed references only where explicitly labeled. No automated educational-quality grade.',
        'turns':len(turns),'question_limit':state.get('question_limit'),'completion_status':state.get('status'),
        'termination_reason':state.get('termination_reason','not recorded; legacy or active session'),
        'within_question_limit':len(turns)<=state.get('question_limit',16),
        'exact_repeated_question_pairs':sum(a==b for a,b in pairs),
        'near_repeated_question_pairs':sum(SequenceMatcher(None,a,b,autojunk=False).ratio()>=.90 for a,b in pairs),
        'near_repeat_method':'Normalized character SequenceMatcher >=.90, autojunk=False; lexical overlap, not semantic duplication',
        'question_pairs_compared':len(pairs),'lexical_unique_question_fraction':len(set(texts))/len(texts) if texts else None,
        'competencies_attempted':len(attempted),'competencies_total':len(known),
        'attempted_coverage':len(attempted)/len(known) if known else None,
        'model_claimed_evidence_observed':sum(coverage.get(c)=='evidence_observed' for c in known),
        'hypothetical_only_competencies':sum(coverage.get(c)=='hypothetical_only' for c in known),
        'model_grounding_review_acceptance':sum(q.get('grounding_review',{}).get('supported',False) for q in generated)/len(generated) if generated else None,
        'generated_questions_reviewed':len(generated),
        'followup_actions':{a:sum(t.get('next_action')==a for t in turns) for a in ['CLARIFY','JUSTIFY','NEXT_COMPETENCY','END_INTERVIEW']},
        'difficulty_controller':'NOT IMPLEMENTED; no numeric difficulty state or calibrated progression policy',
        'followup_relevance':'NOT RATED; requires faculty review of response-to-question fit',
        'conceptual_misconception_diagnosis':'NOT RATED; no dedicated misconception classifier',
        'feedback_usefulness':'NOT RATED; human dimension, not model self-score',
        'learning_outcomes':'NOT EVALUATED'}
    history=[]
    for i,t in enumerate(turns):
        history.append({'turn':i+1,'question_id':t['question']['id'],'competency':t['question']['competency'],
            'coverage':t.get('coverage_after'),'origin':'observed trace' if 'coverage_after' in t else 'NOT RECORDED for this legacy turn'})
    result['coverage_history']=history
    observations=[o for c in (state.get('feedback') or {}).get('competencies',[]) for o in c.get('observations',[])]
    result['feedback_answer_excerpt_traceability']=sum(any(h['answer'].startswith(o.get('answer_excerpt','\0')) for h in turns) for o in observations)/len(observations) if observations else None
    if labels is not None:
        comparable=[t for t in turns if t['question']['id'] in labels and t['question'].get('sources')]
        strong=[t for t in comparable if labels[t['question']['id']]['expected_sufficient']]
        misconceptions=[t for t in comparable if labels[t['question']['id']]['category']=='misconception']
        eligible=[t for t in comparable if t.get('follow_up_count_before',0)<t.get('follow_up_limit',0)]
        eligible_strong=[t for t in strong if t in eligible]
        correct=0
        for t in eligible:
            deficient=not labels[t['question']['id']]['expected_sufficient']
            actual=t.get('next_action') in {'CLARIFY','JUSTIFY'}
            correct+=actual==deficient
        result['constructed_reference_checks']={
            'reference_source':'Explicitly authored synthetic labels, not the generator model. Question-response fit still needs faculty review.',
            'comparable_turns':len(comparable),'hypothetical_or_unlabeled_turns_excluded':len(turns)-len(comparable),
            'response_evaluation_agreement':sum(t['evaluation']['sufficient']==labels[t['question']['id']]['expected_sufficient'] for t in comparable)/len(comparable) if comparable else None,
            'unnecessary_followup_count':sum(t.get('next_action') in {'CLARIFY','JUSTIFY'} for t in eligible_strong),
            'strong_response_count':len(strong),
            'strong_responses_with_followup_budget':len(eligible_strong),
            'unnecessary_followup_frequency':sum(t.get('next_action') in {'CLARIFY','JUSTIFY'} for t in eligible_strong)/len(eligible_strong) if eligible_strong else None,
            'eligible_followup_decisions':len(eligible),'followup_policy_agreement':correct/len(eligible) if eligible else None,
            'misconception_response_count':len(misconceptions),
            'misconceptions_rejected_proxy':sum(not t['evaluation']['sufficient'] for t in misconceptions),
            'misconception_note':'Rejecting sufficiency is a proxy, not proof that the misconception was correctly explained.'}
    return result


def repeatability(runs):
    texts=[[normalized(t['question']['text']) for t in r['state'].get('history',[])] for r in runs]
    flat=[t for group in texts for t in group]
    return {'repeat_count':len(runs),'unique_question_fraction':len(set(flat))/len(flat) if flat else None,
        'attempted_competency_sets':[sorted({t['question']['competency'] for t in r['state'].get('history',[])}) for r in runs],
        'action_sequences':[[t.get('next_action') for t in r['state'].get('history',[])] for r in runs],
        'completed_count':sum(r['state'].get('status')=='completed' for r in runs),
        'feedback_quality':'NOT RATED: compare feedback in faculty dashboard; no LLM self-rating used',
        'semantic_question_diversity':'NOT RATED; lexical uniqueness does not establish conceptual diversity'}
