from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=root/'backend/main.py';s=p.read_text(encoding='utf-8')
s=s.replace('from .documents import extract, inspect_document','from .documents import extract, extract_records, inspect_document')
s=s.replace("controller = InterviewEngine(llm,lambda pid,q:pipeline.evidence(pid,q,profile=os.getenv('INTERVIEW_RETRIEVAL_PROFILE','baseline')),pipeline.assess)","controller = InterviewEngine(llm,pipeline.interview_evidence,pipeline.assess,pipeline.project_context)")
s=s.replace("spans = await run_in_threadpool(extract, filename, content, chunking_profile)","records = await run_in_threadpool(extract_records, filename, content, chunking_profile)\n            spans=[(r['source'],r['raw_text']) for r in records]")
s=s.replace("embeddings = llm.embed([passage for _, passage in spans])","embeddings = llm.embed([r['text'] for r in records])")
s=s.replace("'location': source_location(source), 'embedding': pipeline.descriptor(),","'location': source_location(source), 'embedding': pipeline.descriptor(),\n                                  'normalization':records[index]['normalization'],")
s=s.replace("evidence.append({'id': chunk.id, 'source': source, 'text': passage})","evidence.append({'id': chunk.id, 'source': source, 'text': records[index]['text']})")
start=s.index('                all_evidence = chunks_for(project_id) + evidence')
end=s.index('                p.profile = profile',start)
s=s[:start]+'''                from .project_text import check_profile,normalize_source,complete_sentences
                existing=[{**e,'text':normalize_source(e['text'])['text']} for e in chunks_for(project_id)]
                all_evidence=existing+evidence
                # Sample across the whole report rather than losing late results/limitations after chunk 40.
                usable=[e for e in all_evidence if complete_sentences(e['text'])]
                from .project_text import PROFILE_PATTERNS
                import re
                selected=[]
                for pattern in PROFILE_PATTERNS.values():
                    selected.extend(e for e in usable if re.search(pattern,e['text'],re.I))
                selected=list({e['id']:e for e in selected+usable}.values())
                budget=0;profile_evidence=[]
                # Round-robin over the report prevents an early section monopolizing the context budget.
                if len(selected)>50:
                    selected=[selected[round(i*(len(selected)-1)/49)] for i in range(50)]
                for e in selected:
                    if budget+len(e['text'])>55000:continue
                    profile_evidence.append(e);budget+=len(e['text'])
                profile=check_profile(llm.profile(profile_evidence),profile_evidence)
'''+s[end:]
# Block legacy unsafe active questions on display; retain their original text for faculty.
s=s.replace("current = state.get('current_question') if row.status == 'active' else None", """current = state.get('current_question') if row.status == 'active' else None
            review_required=state.get('faculty_review_required',False) or bool(current and not current.get('quality_validation',{}).get('approved'))
            if review_required:current=None""")
s=s.replace("'id':row.id,'project_id':row.project_id,'status':row.status,","'id':row.id,'project_id':row.project_id,'status':'faculty_review' if review_required else row.status,\n                'review_required':review_required,'review_notice':'A well-supported question could not be prepared. Your saved work is available for faculty review.' if review_required else '',")
s=s.replace("'provider': state.get('run_metadata',{}).get('provider',llm.name),", "'generation_audit':state.get('generation_audit',[]),'review_required':state.get('faculty_review_required',False),\n                'provider': state.get('run_metadata',{}).get('provider',llm.name),")
s=s.replace("                if active:\n                    return public_interview(active, db, user)","""                if active and active.state.get('current_question',{}).get('quality_validation',{}).get('approved'):
                    return public_interview(active, db, user)
                if active:
                    active.status='faculty_review'
                    active.state={**active.state,'status':'faculty_review','faculty_review_required':True,
                        'legacy_review_reason':'Pre-v2 question retained for faculty review; not presented as a newly approved question.'}""")
p.write_text(s,encoding='utf-8')
print('Wired normalized ingestion, profile, contextual retrieval, and legacy presentation guard.')
