"""Exact best-first score search with strict diversity and full-context feasibility."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import shutil
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
OUT=HERE/'new_prompts_context'
os.environ['HF_HUB_OFFLINE']='1'
os.environ['TRANSFORMERS_OFFLINE']='1'
sys.path.insert(0,str(ROOT/'experiments/reviewer2_concern5'))
from retrieval_engine import encode_full_sources
from budgeted_search import best_feasible_triple
from native_tokenizer_current import Vocabulary
import torch
from sentence_transformers import SentenceTransformer

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    if OUT.exists():raise FileExistsError('Preserve existing variant.')
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    pool=pd.read_csv(HERE/'cochrane/scored_candidates.csv',keep_default_na=False,dtype={'text_id':str})
    tests=pd.read_csv(ROOT/'data/cochrane/cochrane_test.csv',keep_default_na=False)
    helper=ROOT/'experiments/reviewer2_concern2/study.py'
    funcs=[n for n in ast.parse(helper.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name in ['slot','substitute']]
    ns={'re':re};exec(compile(ast.Module(body=funcs,type_ignores=[]),str(helper),'exec'),ns)
    fn=next(n for n in ast.parse((ROOT/'model_utils.py').read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name=='simplify_one_ollama')
    expr=next(n.value for n in fn.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='prompt' for t in n.targets))
    assert isinstance(expr,ast.JoinedStr) and not any(isinstance(n,ast.Call) for n in ast.walk(expr))
    code=compile(ast.Expression(expr),'actual_generation_prompt','eval')
    build=lambda original,instructions:eval(code,{'__builtins__':{}},{'texto':original,'instrucciones':instructions})
    def render(model,text):
        return '<|start_header_id|>user<|end_header_id|>\n\n'+text+'<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n' if model=='llama' else '[INST] '+text+' [/INST] '
    templates={p:(ROOT/f'prompts/cochrane_{p}_few_metric.md').read_text(encoding='utf-8') for p in ['minimal','iso','iso_examples']}
    old=json.loads((HERE/'new_prompts/manifest.json').read_text())
    for e in old['files']:
        assert sha(ROOT/e['original_path'])==e['original_sha256']
        assert sha(ROOT/e['new_path'])==e['new_sha256']
    proofs=json.loads((ROOT/'experiments/reviewer2_concern5/context_selection_20261102/complete.json').read_text())['model_proofs']
    store=Path.home()/'.ollama/models';vocabs={}
    revision='1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
    encoder=SentenceTransformer(str(Path.home()/'.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots'/revision),device='cpu',local_files_only=True)
    vectors={};attempts=[]
    try:
        for model,name,size in [('llama','llama3.1/8b',128256),('mixtral','mixtral/latest',32000)]:
            assert sha(store/'manifests/registry.ollama.ai/library'/name)==proofs[model]['manifest_digest']
            vocabs[model]=Vocabulary(store/'blobs'/proofs[model]['gguf_layer_digest'].replace(':','-'),size)
        # Check longest input sources first for prompt rejection, then every remaining input.
        ordered=sorted(range(len(tests)),key=lambda i:len(vocabs['mixtral'].encode(tests.iloc[i].original)),reverse=True)
        def feasible(ids):
            missing=[i for i in ids if i not in vectors]
            if missing:
                encoded,_,_=encode_full_sources(encoder,pool.iloc[missing].original.tolist())
                vectors.update(zip(missing,encoded))
            sim=max(float(vectors[ids[a]]@vectors[ids[b]]) for a,b in [(0,1),(0,2),(1,2)])
            record=dict(ids=[str(x) for x in pool.iloc[ids].text_id],score_sum=float(pool.iloc[ids].selection_score.sum()),maximum_source_cosine=sim)
            if sim>=0.85:
                record['outcome']='diversity_rejected';attempts.append(record);return False
            prompts={p:ns['substitute'](t,pool.iloc[ids]) for p,t in templates.items()}
            for model,prompt in [('mixtral','iso_examples'),('llama','iso_examples'),('mixtral','iso'),('mixtral','minimal'),('llama','iso'),('llama','minimal')]:
                for i in ordered:
                    n=len(vocabs[model].encode(render(model,build(tests.iloc[i].original,prompts[prompt]))))
                    if n>7616:
                        record.update(outcome='context_rejected',model=model,prompt=prompt,test_row=i,input_tokens=n)
                        attempts.append(record);return False
            record['outcome']='accepted';attempts.append(record);return True
        ids,certificate=best_feasible_triple(pool.selection_score.to_numpy(),pool.training_row_index.to_numpy(),
            list(range(len(pool))),pool.original.tolist(),feasible,max_checks=10000)
        certificate['mean_selection_score']=certificate.pop('mean_cosine')
        chosen=pool.iloc[ids].copy();chosen['position']=range(1,4)
        OUT.mkdir()
        chosen.to_csv(OUT/'cochrane_selected_examples.csv',index=False)
        for e in old['files']:
            src=ROOT/e['new_path'];dest=OUT/src.name
            if e['dataset']=='cochrane':
                dest.write_text(ns['substitute'](templates[e['prompt_type']],chosen),encoding='utf-8')
            else:shutil.copyfile(src,dest)
            mask=pd.DataFrame([dict(text_id=str(i),original='SOURCE',reference='REFERENCE') for i in range(3)])
            assert ns['substitute'](dest.read_text(encoding='utf-8'),mask)==ns['substitute']((ROOT/e['original_path']).read_text(encoding='utf-8'),mask)
            e.update(new_path=str(dest.relative_to(ROOT)),new_sha256=sha(dest),instructions_and_slot_format_verified=True)
            if e['dataset']=='cochrane':
                e.update(selection_path=str((OUT/'cochrane_selected_examples.csv').relative_to(ROOT)),selection_sha256=sha(OUT/'cochrane_selected_examples.csv'),example_ids=chosen.text_id.tolist())
        old.update(variant='Notebook score + retrieval encoder/chunking + fixed Cochrane context-constrained triple',
            context_preflight_performed=False,all_fit_with_512=None,all_fit_with_512_and_64=None,
            context_check=None,note='Exact highest score-sum triple with strict source cosine <0.85 and all Cochrane inputs <=7616; other datasets unchanged. Independent context check pending.')
        (OUT/'manifest.json').write_text(json.dumps(old,indent=2),encoding='utf-8')
        result=dict(dataset='cochrane',selected_ids=chosen.text_id.tolist(),candidate_pool_size=len(pool),
            objective='maximize sum of notebook selection scores',score_sum=float(chosen.selection_score.sum()),
            diversity='all source cosine similarities strictly below 0.85; no fallback',
            context='all 125 test inputs x 3 prompt types x 2 models <=7616 input tokens',
            certificate=certificate,attempts=attempts,inference_executed=False)
        (OUT/'selection_search.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps(result,indent=2),flush=True)
        for e in old['files']:assert sha(ROOT/e['original_path'])==e['original_sha256']
    finally:
        for v in vocabs.values():v.close()

if __name__=='__main__':main()
