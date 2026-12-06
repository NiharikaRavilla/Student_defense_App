from pathlib import Path
p=Path(__file__).resolve().parents[1]/'backend/engine.py';s=p.read_text(encoding='utf-8')
start=s.index('    def question(self, state):');end=s.index('    def evaluate(self, state):',start)
s=s[:start]+'''    def question(self, state):
        profile=self.project_context(state['project_id'])
        previous=[{**h['question'],'student_answer':h['answer'],'reasoning_gap':h['evaluation'].get('gap','')} for h in state['history']]+state.get('prior_questions',[])
        initial=state['competency_index'];valid={c['id'] for c in state['rubric']}
        anchors=' '.join(claim['text'] for claim in profile.values() if isinstance(claim,dict) and claim.get('source_ids'))[:900]
        plans=[('primary',initial),('additional_project_context',initial)]
        plans.extend(('alternate_competency',i) for i in range(initial+1,len(state['rubric'])))
        attempts=[];last_evidence=[];last_decision={};last_index=initial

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
            evidence=state.get('evidence',[]) if stage=='primary' else self.retrieve(state['project_id'],query)
            evidence=[e for e in evidence if complete_sentences(e['text']) and not e.get('normalization',{}).get('warnings')]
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

'''+s[end:]
p.write_text(s,encoding='utf-8')
print('Replaced generation with bounded, validated project-specific question policy.')
