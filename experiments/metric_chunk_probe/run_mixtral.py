"""Isolated, resumable Mixtral metric-selector trial; never writes historical results."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
PROMPTS=HERE/'new_prompts_context'
DEST=HERE/'runs_context/mixtral'
MODEL='mixtral:latest'
OPTIONS=dict(max_new_tokens=512,num_ctx=8192,temperature=0.0,seed=42,top_k=1,
             top_p=1.0,repeat_penalty=1.1,repeat_last_n=64,num_gpu=999,require_gpu=True,timeout=900)
sys.path.insert(0,str(ROOT))

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,obj):
    with p.open('x',encoding='utf-8') as f:json.dump(obj,f,indent=2,ensure_ascii=False)

def inputs():
    m=json.loads((PROMPTS/'manifest.json').read_text())
    check=PROMPTS/m['context_check']
    c=json.loads(check.read_text())
    assert c['all_fit_with_512_and_64'] and c['calibration_all_matched']
    assert sha(ROOT/'model_utils.py')==c['generation_helper_sha256'],'Generation helper changed; rerun context check.'
    jobs=[]
    for e in m['files']:
        for path,digest in [('original_path','original_sha256'),('new_path','new_sha256')]:
            assert sha(ROOT/e[path])==e[digest],f'Prompt changed: {e[path]}'
        d=e['dataset'];p=e['prompt_type'];test=ROOT/f'data/{d}/{d}_test.csv'
        old=ROOT/f'outputs/mixtral_512/predictions_mixtral_latest_{d}_{p}_few_metric.csv'
        assert old.exists()
        jobs.append(dict(dataset=d,prompt_type=p,key=f'{d}_{p}_few_metric',prompt_path=e['new_path'],
            prompt_sha256=e['new_sha256'],test_path=str(test.relative_to(ROOT)),test_sha256=sha(test),
            historical_path=str(old.relative_to(ROOT)),historical_sha256=sha(old)))
    assert len(jobs)==9
    return jobs,dict(jobs=jobs,options=OPTIONS,model=MODEL,generation_helper_sha256=sha(ROOT/'model_utils.py'),
        prompt_manifest_sha256=sha(PROMPTS/'manifest.json'),context_check_sha256=sha(check),
        runner_sha256=sha(Path(__file__)))

def read_records(path):
    if not path.exists():return []
    # Refuse malformed/truncated records; never silently discard partial writes.
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s.strip()]

def aligned(records,test):
    assert len(records)<=len(test)
    for i,r in enumerate(records):
        assert r['row_index']==i
        assert all(str(r[k])==str(test.iloc[i][k]) for k in ['text_id','original','reference'])

def run(execute,resume):
    jobs,config=inputs()
    print('9 Mixtral runs / 1119 outputs; output:',DEST,flush=True)
    if not execute:
        print('DRY RUN: no generation and no output files written.');return
    import requests
    def get(path):
        r=requests.get('http://localhost:11434'+path,timeout=30);r.raise_for_status();return r.json()
    try:tags=get('/api/tags')
    except requests.RequestException as e:raise RuntimeError('Start Ollama first (ollama serve or the Ollama app).') from e
    model=next(x for x in tags['models'] if x.get('name')==MODEL or x.get('model')==MODEL)
    expected=json.loads((ROOT/'experiments/focused_ablation/mixtral/model_provenance.json').read_text())['digest']
    assert model['digest']==expected,'Installed model differs from checked model.'
    r=requests.post('http://localhost:11434/api/show',json={'model':MODEL},timeout=30);r.raise_for_status()
    show=r.json()
    config['runtime']=dict(version=get('/api/version'),digest=model['digest'],template=show.get('template'),
        parameters=show.get('parameters'),system=show.get('system'),details=show.get('details'))
    assert not show.get('system'),'Unexpected model system prompt.'
    if DEST.exists():
        assert resume,'Output directory exists. Use --resume to append verified missing rows.'
        assert json.loads((DEST/'run_manifest.json').read_text(encoding='utf-8'))==config,'Run inputs/runtime changed.'
    else:
        assert not resume,'Nothing to resume; run without --resume first.'
        DEST.mkdir(parents=True)
        save(DEST/'run_manifest.json',config)
    lock=DEST/'running.lock'
    with lock.open('x',encoding='utf-8') as f:f.write(str(os.getpid()))
    try:
        from model_utils import simplify_one_ollama
        for job in jobs:
            test=pd.read_csv(ROOT/job['test_path'],keep_default_na=False,dtype={'text_id':str})
            target=DEST/(job['key']+'.jsonl');done=read_records(target);aligned(done,test)
            complete=DEST/(job['key']+'.complete.json')
            if complete.exists():
                cert=json.loads(complete.read_text());assert len(done)==len(test) and cert['sha256']==sha(target)
                print('Already complete:',job['key'],flush=True);continue
            instructions=(ROOT/job['prompt_path']).read_text(encoding='utf-8')
            for i in range(len(done),len(test)):
                row=test.iloc[i]
                pred,_,_,_,meta=simplify_one_ollama(texto=row.original,instrucciones=instructions,
                    model_name=MODEL,marker='SIMPLIFIED TEXT:',**OPTIONS)
                if int(meta['prompt_eval_count'])>7616:raise RuntimeError('Runtime input count exceeds validated budget.')
                record=dict(row.to_dict(),row_index=i,prediction=pred,**meta)
                with target.open('a',encoding='utf-8') as f:
                    f.write(json.dumps(record,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
                print(f"{job['key']}: {i+1}/{len(test)} ({meta.get('done_reason')})",flush=True)
            records=read_records(target);aligned(records,test);assert len(records)==len(test)
            csv=DEST/(job['key']+'.csv')
            assert not csv.exists(),'CSV already exists without completion certificate; inspect before proceeding.'
            pd.DataFrame(records).to_csv(csv,index=False)
            save(complete,dict(rows=len(records),sha256=sha(target),csv_sha256=sha(csv)))
        assert all(sha(ROOT/j['historical_path'])==j['historical_sha256'] for j in jobs)
        print('All 9 runs complete. Historical results unchanged.',flush=True)
    finally:lock.unlink()

if __name__=='__main__':
    p=argparse.ArgumentParser(description='Isolated Mixtral inference with new fixed metric demonstrations.')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--resume',action='store_true')
    a=p.parse_args()
    run(a.execute,a.resume)
