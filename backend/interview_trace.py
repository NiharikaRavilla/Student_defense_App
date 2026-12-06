"""Request-scoped provider traces; no credentials or unrelated request inputs."""
import hashlib
import json
import time
from contextvars import ContextVar
from contextlib import contextmanager

ACTIVE = ContextVar('interview_provider_trace',default=None)


@contextmanager
def capture_calls(include_inputs=False):
    records=[]
    token=ACTIVE.set({'records':records,'include_inputs':include_inputs})
    try:
        yield records
    finally:
        ACTIVE.reset(token)


@contextmanager
def measured_call(kind,model,inputs,**details):
    record={'kind':kind,'configured_model':model,**details,
            'input_sha256':hashlib.sha256(json.dumps(inputs,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
    started=time.perf_counter()
    try:
        yield record
        record['status']='completed'
    except Exception as exc:
        record.update(status='failed',error_type=type(exc).__name__)
        raise
    finally:
        record['latency_ms']=(time.perf_counter()-started)*1000
        target=ACTIVE.get()
        if target is not None:
            if target['include_inputs']:
                record['inputs']=inputs
            target['records'].append(record)
