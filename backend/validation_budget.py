"""Persistent dollar guard for the explicitly authorized synthetic faculty benchmark."""
import json
import os
import threading
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

PRICING={'verified_date':'2026-11-25','currency':'USD','per_million_tokens':{
 'gpt-4.1-mini':{'input':'0.40','output':'1.60'},
 'gpt-4.1-mini-2025-04-14':{'input':'0.40','output':'1.60'},
 'text-embedding-3-small':{'input':'0.02','output':'0'}},
 'sources':['https://developers.openai.com/api/docs/models/gpt-4.1-mini','https://developers.openai.com/api/docs/models/text-embedding-3-small'],
 'accounting':'Standard rates, ignoring cached-input discounts. Taxes/other account activity are not included.'}


class BudgetExceeded(RuntimeError):
    pass


def cost(model,input_tokens,output_tokens=0):
    rates=PRICING['per_million_tokens'].get(model)
    if rates is None:raise ValueError('No verified price for this model; paid request rejected.')
    return (Decimal(rates['input'])*input_tokens+Decimal(rates['output'])*output_tokens)/Decimal(1000000)


class BudgetLedger:
    def __init__(self,path,limit='3.00'):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock();self.process_lock=Path(str(self.path)+'.lock')
        if not Decimal('0')<Decimal(str(limit))<=Decimal('3.00'):
            raise ValueError('This milestone is authorized for at most $3 USD.')
        self.handle=os.open(self.process_lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
        try:
            self.data=json.loads(self.path.read_text()) if self.path.exists() else {
                'schema_version':1,'scope':'faculty-validation-v1','limit_usd':str(limit),'pricing':PRICING,'calls':[],'halted':False}
            if Decimal(self.data['limit_usd'])!=Decimal(str(limit)) or self.data['pricing']!=PRICING:
                raise ValueError('Existing ledger limit/prices differ; do not reset spent budget.')
            self._save()
        except Exception:
            self.close();raise

    def close(self):
        if getattr(self,'handle',None) is not None:
            os.close(self.handle);self.handle=None;self.process_lock.unlink()

    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    @property
    def accounted(self):
        return sum((Decimal(c.get('accounted_usd',c['reserved_usd'])) for c in self.data['calls']),Decimal(0))

    @property
    def halted(self):return self.data['halted']

    def _save(self):
        temporary=Path(str(self.path)+'.tmp')
        temporary.write_text(json.dumps(self.data,indent=2)+'\n',encoding='utf-8')
        temporary.replace(self.path)

    def request(self,kind,kwargs,delegate):
        model=kwargs['model']
        if kind=='generation':
            kwargs={**kwargs,'max_completion_tokens':1400,'service_tier':'default'}
        # Byte-BPE tokens cannot outnumber serialized UTF-8 bytes. Reserve an
        # additional 2048 tokens for chat/schema protocol overhead. No retry is allowed.
        input_bound=len(json.dumps(kwargs,ensure_ascii=True).encode('utf-8'))+2048
        output_bound=1400 if kind=='generation' else 0
        reserve=cost(model,input_bound,output_bound)
        with self.lock:
            if self.halted or self.accounted+reserve>Decimal(self.data['limit_usd']):
                self.data.update(halted=True,halt_reason='Next worst-case request would exceed the remaining $3 scope budget.')
                self._save();raise BudgetExceeded(self.data['halt_reason'])
            record={'kind':kind,'model':model,'input_token_reservation':input_bound,'output_token_cap':output_bound,
                    'reserved_usd':str(reserve),'status':'reserved','automatic_retries':0}
            self.data['calls'].append(record);self._save()
        try:
            response=delegate(**kwargs)
        except Exception as exc:
            with self.lock:
                record.update(status='failed_usage_unknown',accounted_usd=str(reserve),error_type=type(exc).__name__)
                self._save()
            raise
        with self.lock:
            usage=getattr(response,'usage',None)
            if usage is None:
                record.update(status='completed_usage_unknown',accounted_usd=str(reserve))
            else:
                tokens_in=usage.total_tokens if kind=='embedding' else usage.prompt_tokens
                tokens_out=0 if kind=='embedding' else usage.completion_tokens
                actual=cost(model,tokens_in,tokens_out)
                record.update(status='completed',input_tokens=tokens_in,output_tokens=tokens_out,
                              token_based_cost_usd=str(actual),accounted_usd=str(actual),resolved_model=getattr(response,'model',model))
                if actual>reserve:
                    self.data.update(halted=True,halt_reason='Reported usage exceeded conservative reservation; further calls prohibited.')
            self._save()
        return response

    def summary(self):
        return {**self.data,'accounted_usd':str(self.accounted),
            'successful_token_cost_usd':str(sum((Decimal(c.get('token_based_cost_usd','0')) for c in self.data['calls']),Decimal(0))),
            'remaining_usd':str(max(Decimal(0),Decimal(self.data['limit_usd'])-self.accounted))}


def budget_client(client,ledger):
    if str(client.base_url).rstrip('/')!='https://api.openai.com/v1':
        raise ValueError('Verified budget prices apply only to the standard OpenAI API endpoint.')
    actual=client.with_options(max_retries=0)
    return SimpleNamespace(max_retries=0,
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw:ledger.request('generation',kw,actual.chat.completions.create))),
        embeddings=SimpleNamespace(create=lambda **kw:ledger.request('embedding',kw,actual.embeddings.create)))


def estimate_plan():
    # 10 bounded six-question sessions: at most 4 generation attempts plus
    # sufficiency, grounding and response evaluation per question; 10 profiles;
    # five fixed probes per case, each repeated twice (50 evaluations).
    calls=10*6*7+10+50
    estimated=cost('gpt-4.1-mini',calls*4000,calls*1400)+cost('text-embedding-3-small',200000)
    return {'planned_cases':5,'interviews_per_case':2,'fixed_probes_per_case':5,'probe_repeats':2,
        'maximum_planned_generation_calls':calls,'assumed_average_input_tokens_per_call':4000,
        'output_cap_per_call':1400,'embedding_input_allowance':200000,'estimated_usd':str(estimated),
        'estimate_note':'Conservative planning estimate using 4000 average input tokens, not a guarantee of input length; per-request reservations enforce the cap.',
        'maximum_authorized_usd':'3.00','pricing':PRICING}
