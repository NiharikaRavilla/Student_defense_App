"""Non-secret configuration and code provenance for new interviews."""
import os
import hashlib
from pathlib import Path
from importlib.metadata import version,PackageNotFoundError


def runtime_metadata(llm):
    packages={}
    for name in ['openai','langgraph','fastapi','pydantic']:
        try:packages[name]=version(name)
        except PackageNotFoundError:packages[name]='unknown'
    root=Path(__file__).parent
    return {'provider':llm.name,'generation_model':getattr(llm,'model',None),
        'embedding_model':os.getenv('OPENAI_EMBEDDING_MODEL','text-embedding-3-small') if hasattr(llm,'client') else 'sha256-bag-of-words-v1',
        'retrieval_profile':os.getenv('INTERVIEW_RETRIEVAL_PROFILE','baseline'),'chunking_profile':os.getenv('CHUNKING_PROFILE','baseline'),
        'packages':packages,'code_sha256':{name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in ['engine.py','providers.py','sufficiency.py','retrieval.py']},
        'difficulty_policy':'No explicit difficulty controller','temperature':'unspecified provider default','seed':None,
        'validation_constraints':getattr(llm,'validation_constraints',None),
        'full_input_capture':os.getenv('FACULTY_VALIDATION_CAPTURE_INPUTS')=='true'}
