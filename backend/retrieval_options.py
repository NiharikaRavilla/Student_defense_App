"""Frozen experimental profiles. baseline remains the default, including in v1 evaluation."""
from dataclasses import dataclass, asdict
import math
import re
from collections import Counter


@dataclass(frozen=True)
class RetrievalOptions:
    name: str
    chunking: str = 'baseline'
    reformulate: bool = False
    hybrid: bool = False
    rerank: bool = False
    candidates: int = 20


PROFILES = {p.name:p for p in [
    RetrievalOptions('baseline'),
    RetrievalOptions('competency', reformulate=True),
    RetrievalOptions('hybrid', hybrid=True),
    RetrievalOptions('rerank12', rerank=True, candidates=12),
    RetrievalOptions('hybrid_rerank', hybrid=True, rerank=True),
    RetrievalOptions('small_hybrid', chunking='small', hybrid=True, rerank=True),
    RetrievalOptions('large_hybrid', chunking='large', hybrid=True, rerank=True),
]}
STOP = set('a an the is are was were be been being and or to of for in on at by with from as it its this that these those what which who how does do did can could would should explain compare report reports reported study project synthetic values value using use uses measured records'.split())


def terms(text):
    return [w[:-1] if len(w)>4 and w.endswith('s') else w for w in re.findall(r'[a-z0-9]+(?:\.[0-9]+)?',text.lower()) if w not in STOP and len(w)>1]


def bm25(query, texts):
    """BM25 k1=1.2,b=.75. Local lexical score, not semantic inference."""
    bags = [Counter(terms(t)) for t in texts]
    avg = sum(sum(b.values()) for b in bags)/max(1,len(bags)) or 1
    dfs = Counter(w for b in bags for w in b)
    output = []
    for bag in bags:
        score = 0.0
        for token in set(terms(query)):
            tf = bag[token]
            if tf:
                idf = math.log(1+(len(bags)-dfs[token]+.5)/(dfs[token]+.5))
                score += idf*tf*2.2/(tf+1.2*(.25+.75*sum(bag.values())/avg))
        output.append(score)
    return output


def reformulate(query, rubric):
    if not rubric:
        return query, None
    scores = bm25(query,[c['name']+' '+c['criteria'] for c in rubric])
    index = max(range(len(scores)),key=lambda i:scores[i])
    if scores[index] <= 0:
        return query, None
    c = rubric[index]
    return query+'\nCompetency context: '+c['name']+' '+c['criteria'], c['id']


def rerank_scores(query, texts):
    """Best sentence BM25 limits domination by repeated document boilerplate."""
    sentences, owners = [], []
    for i,t in enumerate(texts):
        for sentence in re.split(r'(?<=[.!?])\s+|\n+',t):
            if sentence.strip():
                sentences.append(sentence)
                owners.append(i)
    scores = [0.0]*len(texts)
    for owner,score in zip(owners,bm25(query,sentences)):
        scores[owner] = max(scores[owner],score)
    return scores


def profile_dict(name):
    return asdict(PROFILES[name])
