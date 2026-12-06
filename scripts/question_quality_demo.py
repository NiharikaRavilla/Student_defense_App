"""Reproducible before/after examples from synthetic sources, no paid provider calls."""
import json
from pathlib import Path
import pymupdf
from backend.documents import extract_records
from backend.providers import TestProvider
from backend.engine import InterviewEngine
from backend.project_text import extractive_profile
from backend.schemas import DEFAULT_RUBRIC

def main():
    root=Path(__file__).resolve().parents[1]
    pdf=pymupdf.open();page=pdf.new_page()
    page.insert_text((40,60),'Synthetic project: contrastive editing\n\nWe propose Contrastive Token Editing to reduce social bias in lan-\nguage models. Our parameter-\nefficient algorithm updates selected parameters.\nWe compare Contrastive Token Editing against Gradient Ascent using a shared split.\n\nWe train on 400 synthetic prompts and evaluate on 100 held-out prompts.\nWe measure bias rate and perplexity. The bias rate decreases from 0.30 to 0.20.\n\nOur evaluation excludes multilingual prompts. This limits multilingual generalization.')
    (root/'examples/quality/synthetic_hyphenated_report.pdf').write_bytes(pdf.tobytes())
    records=extract_records('synthetic_hyphenated_report.pdf',pdf.tobytes())
    evidence=[{'id':f'synthetic-source-{i}','source':r['source'],'text':r['text'],'normalization':r['normalization']} for i,r in enumerate(records)]
    llm=TestProvider();profile=extractive_profile(evidence)
    engine=InterviewEngine(llm,lambda pid,q:evidence,project_context=lambda pid:profile)
    state=engine.start('synthetic-example','p','student',[c.model_dump() for c in DEFAULT_RUBRIC])
    examples=[]
    while state['status']=='active':
        q=state['current_question'];examples.append({'question':q['text'],'source_ids':q['source_ids'],'quality_validation':q['quality_validation'],'grounding':q['grounding_review']})
        state=engine.answer(state,'The comparison supports this explanation because the two methods share a held out evaluation split. However the evidence concerns only synthetic prompts and a result cannot establish universal effectiveness. More data and uncertainty estimates are needed before broader deployment.',f'quality-demo-{len(examples):03}')
    assert state['status']=='completed'
    missing=(root/'examples/quality/insufficient_context.txt').read_text()
    bad=[{'id':'incomplete-source','source':'insufficient_context.txt','text':missing}]
    stopped=InterviewEngine(llm,lambda pid,q:bad).start('insufficient-example','p','student',[c.model_dump() for c in DEFAULT_RUBRIC])
    assert stopped['status']=='faculty_review' and stopped['current_question'] is None
    report={'provider':'deterministic extractive test adapter; not a validated professor or LLM assessment','before':'For method justification, explain a decision or claim in this passage, justify it, and identify what the evidence cannot establish. Project passage: efficient and precise method for debiasing lan- model to prefer any alternative token over a bi-',
        'after':examples,'insufficient_context':{'status':stopped['status'],'question':None,'attempts':len(stopped['generation_audit'])}}
    target=root/'docs/question-quality-examples.json';target.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'status':state['status'],'approved_questions':[q['question'] for q in examples],'insufficient_context':stopped['status']},indent=2))

if __name__=='__main__':main()
