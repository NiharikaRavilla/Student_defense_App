"""Authorized human review of existing interview records; never calls a paid model."""
import copy
import csv
import hashlib
import io
import json
import uuid
import statistics
from datetime import datetime,timezone
from typing import Literal
from fastapi import Depends,HTTPException
from fastapi.responses import Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select
from .db import Course,Project,Artifact,Chunk,Interview,Reflection,FacultyReview
from .documents import inspect_document
from .faculty_rubric import instrument,DIMENSIONS,RUBRIC_VERSION


class Rating(BaseModel):
    model_config=ConfigDict(extra='forbid')
    score: int | None = Field(default=None,ge=1,le=5,strict=True)
    not_applicable: bool = False
    comment: str = Field(default='',max_length=4000)

    @model_validator(mode='after')
    def valid(self):
        if self.not_applicable and (self.score is not None or not self.comment.strip()):
            raise ValueError('N/A needs a reason and cannot also have a score.')
        return self


class TurnReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question_id: str = Field(max_length=100)
    ratings: dict[str,Rating] = Field(default_factory=dict,max_length=10)
    perceived_difficulty: int | None = Field(default=None,ge=1,le=5,strict=True)
    followup_verdict: Literal['not_rated','appropriate','unnecessary','missed_opportunity','irrelevant','unclear']='not_rated'
    misconception_verdict: Literal['not_rated','not_applicable','correctly_challenged','missed','reinforced','unclear']='not_rated'
    flags: list[Literal['technical_inaccuracy','unsupported_claim','misconception_missed','unnecessary_followup','repetition','unclear_question','fairness_concern','feedback_issue','other']] = Field(default_factory=list,max_length=9)
    comment: str = Field(default='',max_length=4000)


class ReviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    expected_snapshot_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    status: Literal['draft','final']='draft'
    overall: dict[str,Rating] = Field(default_factory=dict,max_length=10)
    turns: list[TurnReview] = Field(default_factory=list,max_length=100)
    comment: str = Field(default='',max_length=8000)

    @model_validator(mode='after')
    def dimension_ids(self):
        allowed={d[0] for d in DIMENSIONS}
        if set(self.overall)-allowed or any(set(t.ratings)-allowed for t in self.turns):
            raise ValueError('Unknown faculty rubric dimension.')
        ids=[t.question_id for t in self.turns]
        if len(ids)!=len(set(ids)):
            raise ValueError('Question ratings must not repeat a question ID.')
        if self.status=='final' and any(key not in self.overall or
            (self.overall[key].score is None and not self.overall[key].not_applicable) for key in allowed):
            raise ValueError('A final review needs a score or justified N/A for all ten overall dimensions.')
        return self


def context_manifest(db,p,artifact_id=None,profile=None):
    artifact_filter=(Artifact.project_id==p.id,)
    chunk_filter=(Chunk.project_id==p.id,)
    if artifact_id:
        artifact_filter+=(Artifact.id==artifact_id,)
        chunk_filter+=(Chunk.artifact_id==artifact_id,)
    return {'origin':'captured_at_interview_start','captured_at':datetime.now(timezone.utc).isoformat(),
        'project_id':p.id,'title':p.title,'course_id':p.course_id,'profile':copy.deepcopy(profile if profile is not None else p.profile),
        'artifacts':[{'id':a.id,'filename':a.filename,'sha256':a.digest} for a in db.scalars(select(Artifact).where(*artifact_filter).order_by(Artifact.id))],
        'chunk_ids':list(db.scalars(select(Chunk.id).where(*chunk_filter).order_by(Chunk.id)))}


def snapshot(db,row):
    p=db.get(Project,row.project_id)
    manifest=row.state.get('project_context_manifest')
    if manifest is None:
        manifest=context_manifest(db,p)
        manifest.pop('captured_at',None)
        manifest['origin']='current_context_only; original project manifest was not recorded for this legacy interview'
    documents=[]
    for ref in manifest['artifacts']:
        a=db.get(Artifact,ref['id'])
        if a is None or a.project_id!=p.id or a.digest!=ref['sha256'] or hashlib.sha256(a.content).hexdigest()!=ref['sha256']:
            documents.append({**ref,'status':'missing_or_changed_original'})
            continue
        try:
            extracted=a.extraction or inspect_document(a.filename,a.content)
        except ValueError:
            extracted={'status':'failed','units':[],'warnings':['Local extraction failed.']}
        documents.append({**ref,**extracted})
    chunks=[{'id':c.id,'source':c.source,'text':c.text} for c in db.scalars(select(Chunk).where(
        Chunk.project_id==p.id,Chunk.id.in_(manifest['chunk_ids'])).order_by(Chunk.id))]
    reflection=db.scalar(select(Reflection).where(Reflection.interview_id==row.id))
    return {'schema_version':1,'interview_id':row.id,'project_id':p.id,'project_title':manifest['title'],
        'course_id':p.course_id,'interview_status':row.status,'state':copy.deepcopy(row.state),
        'project_context':{**manifest,'documents':documents,'chunks':chunks},
        'reflection':{'text':reflection.text,'revision':reflection.revision} if reflection else None}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def review_public(row):
    return {'id':row.id,'interview_id':row.interview_id,'reviewer_id':row.reviewer_id,
            'revision':row.revision,'payload':row.payload,'snapshot_sha256':row.snapshot_sha256,
            'created_at':row.created_at.isoformat()}


def human_summary(payload):
    levels=[t['perceived_difficulty'] for t in payload.get('turns',[]) if t.get('perceived_difficulty') is not None]
    return {'source':'faculty ratings only; no AI-populated scores',
            'question_rating_means':{key:{'rated_questions':len(values),'mean':statistics.mean(values) if values else None}
                for key,_,_ in DIMENSIONS for values in [[t['ratings'][key]['score'] for t in payload.get('turns',[])
                    if key in t['ratings'] and t['ratings'][key].get('score') is not None]]},
            'overall_rated_dimensions':sum(v.get('score') is not None for v in payload.get('overall',{}).values()),
            'question_reviews':len(payload.get('turns',[])),
            'followup_verdict_counts':{label:sum(t.get('followup_verdict')==label for t in payload.get('turns',[])) for label in instrument()['reference_verdicts']},
            'faculty_observed_cognitive_levels':levels,
            'faculty_rated_question_ids':[t['question_id'] for t in payload.get('turns',[]) if t.get('perceived_difficulty') is not None],
            'progression_note':'Changes are between rated questions only; missing ratings do not imply a complete difficulty trajectory.',
            'difficulty_progression':'NOT RATED' if len(levels)<2 else [b-a for a,b in zip(levels,levels[1:])],
            'learning_outcome_effect':'NOT EVALUATED'}


def spreadsheet(value):
    text=str(value)
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text


def install_faculty_review(app,Session,instructor,interview_access,mutation_lock):
    @app.get('/api/faculty/rubric')
    def rubric(user=Depends(instructor)):
        return instrument()

    @app.get('/api/faculty/interviews')
    def interviews(user=Depends(instructor)):
        with Session() as db:
            rows=db.scalars(select(Interview).join(Project,Project.id==Interview.project_id).join(Course,Course.id==Project.course_id)
                .where(Course.instructor_id==user.id).order_by(Interview.created_at.desc())).all()
            result=[]
            for row in rows:
                p=db.get(Project,row.project_id)
                review=db.scalar(select(FacultyReview).where(FacultyReview.interview_id==row.id,FacultyReview.reviewer_id==user.id).order_by(FacultyReview.revision.desc()).limit(1))
                result.append({'id':row.id,'project_title':p.title,'status':row.status,'turns':len(row.state.get('history',[])),
                    'provider':row.state.get('run_metadata',{}).get('provider','not recorded; legacy session'),
                    'review_revision':review.revision if review else 0,'review_status':review.payload['status'] if review else 'not reviewed'})
            return result

    @app.get('/api/faculty/interviews/{interview_id}')
    def inspect(interview_id:str,user=Depends(instructor)):
        with Session() as db:
            row=interview_access(db,interview_id,user)
            current=snapshot(db,row)
            reviews=db.scalars(select(FacultyReview).where(FacultyReview.interview_id==row.id,FacultyReview.reviewer_id==user.id).order_by(FacultyReview.revision.desc())).all()
            from .interview_metrics import session_metrics
            return {'snapshot':current,'snapshot_sha256':fingerprint(current),'reviews':[review_public(r) for r in reviews],
                    'metrics':session_metrics(row.state),'instrument':instrument(),
                    'latest_review_stale':bool(reviews and reviews[0].snapshot_sha256!=fingerprint(current)),
                    'human_summary':human_summary(reviews[0].payload) if reviews else None}

    @app.post('/api/faculty/interviews/{interview_id}/reviews',status_code=201)
    def save(interview_id:str,body:ReviewInput,user=Depends(instructor)):
        with mutation_lock,Session.begin() as db:
            row=interview_access(db,interview_id,user)
            current=snapshot(db,row)
            digest=fingerprint(current)
            latest=db.scalar(select(FacultyReview).where(FacultyReview.interview_id==row.id,FacultyReview.reviewer_id==user.id).order_by(FacultyReview.revision.desc()).limit(1))
            if body.expected_revision!=(latest.revision if latest else 0):
                raise HTTPException(409,'A newer faculty review exists. Reload before saving another revision.')
            if body.expected_snapshot_sha256!=digest:
                raise HTTPException(409,'The interview or context changed. Reload and review the new content before saving.')
            if body.status=='final' and row.status!='completed':
                raise HTTPException(409,'Save a draft while the interview is active; final reviews require a completed interview.')
            ids={h['question']['id'] for h in row.state.get('history',[])}
            if row.state.get('current_question'):ids.add(row.state['current_question']['id'])
            if any(t.question_id not in ids for t in body.turns):
                raise HTTPException(422,'Question does not belong to this interview snapshot.')
            # Canonical turn order makes human-rated progression interpretable, regardless of form submission order.
            order=[h['question']['id'] for h in row.state.get('history',[])]
            if row.state.get('current_question') and row.state['current_question']['id'] not in order:order.append(row.state['current_question']['id'])
            payload=body.model_dump(exclude={'expected_revision','expected_snapshot_sha256'})
            payload['turns'].sort(key=lambda t:order.index(t['question_id']))
            payload['rubric_version']=RUBRIC_VERSION
            payload['instrument']=instrument()
            review=FacultyReview(id=str(uuid.uuid4()),interview_id=row.id,reviewer_id=user.id,
                revision=body.expected_revision+1,payload=payload,snapshot=current,snapshot_sha256=digest)
            db.add(review);db.flush()
            return review_public(review)

    @app.get('/api/faculty/interviews/{interview_id}/export.{format}')
    def export(interview_id:str,format:Literal['json','csv'],revision:int|None=None,user=Depends(instructor)):
        with Session() as db:
            row=interview_access(db,interview_id,user)
            statement=select(FacultyReview).where(FacultyReview.interview_id==row.id,FacultyReview.reviewer_id==user.id)
            if revision is not None:statement=statement.where(FacultyReview.revision==revision)
            review=db.scalar(statement.order_by(FacultyReview.revision.desc()).limit(1))
            if review is None:raise HTTPException(409,'Save a faculty review before exporting this revision.')
            artifact={'schema_version':1,'kind':'faculty_interview_review','review':review_public(review),'instrument':review.payload.get('instrument',instrument()),
                'as_reviewed_snapshot':review.snapshot,'human_summary':human_summary(review.payload),
                'current_snapshot_matches':fingerprint(snapshot(db,row))==review.snapshot_sha256,
                'learning_outcome_effect':'NOT EVALUATED'}
            filename=f'faculty-review-{review.id}-r{review.revision}.{format}'
            if format=='json':
                return Response(json.dumps(artifact,indent=2,ensure_ascii=False),media_type='application/json',headers={'Content-Disposition':f'attachment; filename="{filename}"'})
            output=io.StringIO(newline='')
            writer=csv.DictWriter(output,fieldnames=['interview_id','reviewer_id','revision','snapshot_sha256','current_snapshot_matches','rubric_version','review_status','scope','question_id','dimension','score','not_applicable','comment','followup_verdict','misconception_verdict','perceived_difficulty','flags','review_comment','question_comment'])
            writer.writeheader()
            for scope,qid,ratings,extra in [('overall','',review.payload['overall'],{})]+[
                ('question',t['question_id'],t['ratings'],t) for t in review.payload['turns']]:
                for key,_name,_anchors in DIMENSIONS:
                    rating=ratings.get(key,{})
                    record={'interview_id':row.id,'reviewer_id':user.id,'revision':review.revision,'snapshot_sha256':review.snapshot_sha256,
                        'current_snapshot_matches':artifact['current_snapshot_matches'],'rubric_version':review.payload['rubric_version'],
                        'review_status':review.payload['status'],'scope':scope,'question_id':qid,'dimension':key,
                        'score':rating.get('score') or '', 'not_applicable':rating.get('not_applicable',False),'comment':rating.get('comment',''),
                        'followup_verdict':extra.get('followup_verdict',''),'misconception_verdict':extra.get('misconception_verdict',''),
                        'perceived_difficulty':extra.get('perceived_difficulty') or '', 'flags':'|'.join(extra.get('flags',[])),
                        'review_comment':review.payload['comment'],'question_comment':extra.get('comment','')}
                    writer.writerow({k:spreadsheet(v) for k,v in record.items()})
            return Response('\ufeff'+output.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{filename}"'})
