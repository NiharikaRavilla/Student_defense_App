"""Readable analysis text with an explicit mapping back to unchanged source characters."""
import re

KEEP_HYPHEN={'parameter','state','low','high','task','pre','post','fine','cross','domain','real','open','small','large','data','in','out','held','rank','memory','model','zero','few','multi'}
SAFE_JOIN=set('language languages social approximate approximation unlearning mitigation gradient gradients algorithm algorithms architecture architectures parameter parameters training preserving targeted techniques contrastive demographic demographics categories category bias biased biasing debiasing efficient efficiency precise precision evaluation evaluations computational information performance experiments experimental comparative comparison implementation understanding generalization generalizability fidelity fluency independently limitations negative negation selective knowledge adaptation transformers transformer sequence sequences sentence sentences retrieval methodology methodological results objective objectives accuracy perplexity vocabulary improvement improvements updates update annotations annotation dataset datasets outputs inputs represented represented representations representations harmful harmless fairness substantially substantial observed observe models model minimizing optimization applying dimensional dimensions distribution alternative alternatives tokens token context contextual method methods machine learning'.split())

def normalize_source(raw):
    chars=[];mapping=[];warnings=[];i=0
    while i<len(raw):
        if ord(raw[i])<32 and not raw[i].isspace():i+=1;continue
        if raw[i]=='\u00ad':i+=1;continue
        split=re.match(r'-[ \t]*\n[ \t]*([A-Za-z])',raw[i:]) if raw[i]=='-' else None
        if split:
            before=re.search(r'([A-Za-z]+)$',raw[:i])
            if before:
                rest=re.match(r'[A-Za-z]+',raw[i+split.end()-1:])[0]
                joined=(before[1]+rest).lower()
                known=joined in SAFE_JOIN or bool(re.search(r'\b'+re.escape(joined)+r'\b',raw,re.I))
                if before[1].lower() in KEEP_HYPHEN or split[1].isupper():chars.append('-');mapping.append(i)
                elif not known:
                    chars.append('-');mapping.append(i);warnings.append('ambiguous_line_hyphen_requires_review')
                i+=split.end()-1;continue
        if raw[i].isspace():
            j=i
            while j<len(raw) and raw[j].isspace():j+=1
            separator='\n\n' if raw[i:j].count('\n')>=2 else ' '
            if chars:
                chars.extend(separator);mapping.extend([i]*len(separator))
            i=j;continue
        chars.append(raw[i]);mapping.append(i);i+=1
    while chars and chars[-1].isspace():chars.pop();mapping.pop()
    text=''.join(chars)
    if re.search(r'\w-\s*$',text):warnings.append('dangling_word_fragment')
    if re.search(r'\w-\s+\w',text):warnings.append('unresolved_line_fragment')
    return {'text':text,'offset_map':mapping,'warnings':warnings,'version':'source-mapped-normalization-v2'}

def complete_sentences(text):
    # Paragraphs and headings are not mistaken for complete technical claims.
    results=[]
    for paragraph in re.split(r'\n\s*\n',text):
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z(\d])',paragraph):
            sentence=sentence.strip()
            sentence=re.sub(r'^#{1,6}\s+[^\n]+\n','',sentence)
            if len(re.findall(r'\b\w+\b',sentence))>=4 and len(sentence)>=20 and re.search(r'[.!?]["\u201d)]?$',sentence) and not re.search(r'\w-\s*$',sentence):
                results.append(sentence)
    return results

def coherent(text):
    return bool(complete_sentences(text)) and not re.search(r'\b\w+-\s+\w+.*\w-\s*$',text)

def raw_windows(raw,target=1300):
    """Split after sentence endings/paragraphs, never at arbitrary character offsets."""
    analysis=normalize_source(raw);text=analysis['text'];mapping=analysis['offset_map']
    boundaries=[m.end() for m in re.finditer(r'[.!?](?=\s+[A-Z(\d]|$)|\n\n',text)]
    boundaries.append(len(text));start=0;last=0
    for end in sorted(set(boundaries)):
        if end-start>=target and last>start:
            yield mapping[start],mapping[last-1]+1
            start=last
            while start<len(text) and text[start].isspace():start+=1
        last=end
    if start<len(text):yield mapping[start],mapping[-1]+1

PROFILE_PATTERNS={
 'research_problem':r'problem|challenge|objective|addresses|aim',
 'proposed_method':r'we (?:use|propose|compare|introduce|apply|implement)|our (?:method|approach|study)|method|algorithm',
 'algorithms_architectures':r'algorithm|architecture|transformer|regression|network|model|gradient',
 'technical_contributions':r'contribut|we introduc|we propos|novel|our approach',
 'design_decisions':r'we (?:choose|chose|select|use)|because|trade.off|baseline|decision',
 'experimental_setup':r'dataset|reviews|split|training|validation|experiment|held.out',
 'evaluation_metrics':r'macro.f1|accuracy|precision|recall|bleu|metric|perplexity|bias score',
 'findings':r'achiev|obtain|result|outperform|improv|drops?|\b\d+(?:\.\d+)?\b',
 'limitations':r'limitation|unverified|uncertain|cannot|does not|no confidence|small|failure|sarcasm',
 'terminology':r'we (?:use|propose|compare)|our (?:method|approach)|algorithm|model',
}

def extractive_profile(evidence):
    result={}
    for key,pattern in PROFILE_PATTERNS.items():
        candidates=[(e,s) for e in evidence for s in complete_sentences(e['text']) if re.search(pattern,s,re.I)]
        # Prefer the student's own work over a prior-work citation or introductory claim.
        candidates.sort(key=lambda item:('we ' not in item[1].lower() and 'our ' not in item[1].lower(),len(item[1])>650))
        if candidates:
            e,s=candidates[0];result[key]={'text':s,'source_ids':[e['id']]}
        else:result[key]={'text':'Unknown: not established in the available project evidence.','source_ids':[]}
    return result

def check_profile(profile,evidence):
    lookup={e['id']:e['text'] for e in evidence}
    validated={}
    for field in PROFILE_PATTERNS:
        claim=profile.get(field,{})
        ids=claim.get('source_ids',[]);value=claim.get('text','')
        if ids and set(ids)<=lookup.keys() and any(value in lookup[i] for i in ids) and complete_sentences(value):
            validated[field]={'text':value,'source_ids':ids}
        else:validated[field]={'text':'Unknown: no validated complete source passage for this field.','source_ids':[]}
    return validated
