"""Isolated, resumable Llama metric-selector trial; never writes historical results."""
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
DEST=HERE/'runs_context/llama'
MODEL='llama3.1:8b'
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
        old=ROOT/f'outputs/llama_512/predictions_llama3_1_8b_{d}_{p}_few_metric.csv'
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
    print('9 Llama runs / 1119 outputs; output:',DEST,flush=True)
    if not execute:
        print('DRY RUN: no generation and no output files written.');return
    import requests
    def get(path):
        r=requests.get('http://localhost:11434'+path,timeout=30);r.raise_for_status();return r.json()
    try:tags=get('/api/tags')
    except requests.RequestException as e:raise RuntimeError('Start Ollama first (ollama serve or the Ollama app).') from e
    model=next(x for x in tags['models'] if x.get('name')==MODEL or x.get('model')==MODEL)
    expected=json.loads((ROOT/'experiments/focused_ablation/model_provenance.json').read_text())['digest']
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

def compare():
    jobs,_=inputs()
    config=json.loads((DEST/'run_manifest.json').read_text(encoding='utf-8'))
    assert config['jobs']==jobs
    if (DEST/'running.lock').exists():raise RuntimeError('Generation still active.')
    os.environ['HF_HUB_OFFLINE']='1';os.environ['HF_DATASETS_OFFLINE']='1'
    import textstat
    from sacrebleu.metrics import BLEU
    # Load the standard cached implementation directly, without remote resolution.
    digest='a0dd86b272c088d488925f5735d937ac3f21014d322792ed359597d8a8faaf9b'
    source=Path.home()/'.cache/huggingface/modules/evaluate_modules/metrics/evaluate-metric--sari'/digest/'sari.py'
    if not source.exists():raise FileNotFoundError('Pinned standard SARI cache missing; no fallback.')
    spec=importlib.util.spec_from_file_location('metric_trial_standard_sari',source)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    sari=module.Sari(cache_dir=str(DEST/'metric_cache'))
    out=DEST/'comparison'
    assert not out.exists(),'Comparison exists; refusing overwrite.'
    summary=[];item_frames=[]
    for j in jobs:
        path=DEST/(j['key']+'.jsonl');cert=json.loads((DEST/(j['key']+'.complete.json')).read_text())
        assert sha(path)==cert['sha256']
        test=pd.read_csv(ROOT/j['test_path'],keep_default_na=False,dtype={'text_id':str})
        rows=read_records(path);aligned(rows,test);assert len(rows)==len(test)
        new=pd.DataFrame(rows)
        assert sha(ROOT/j['historical_path'])==j['historical_sha256']
        old=pd.read_csv(ROOT/j['historical_path'],keep_default_na=False,dtype={'text_id':str})
        assert old[['text_id','original','reference']].equals(test[['text_id','original','reference']])
        refs=[[str(x)] for x in test.reference]
        if j['dataset']=='tsar2025':
            gold=pd.read_csv(ROOT/'data/tsar2025/tsar2025_test_200.csv',keep_default_na=False,dtype={'text_id':str})
            gold['base_id']=gold.text_id.str.extract(r'^(\d+)')
            refs=[]
            for row in test.itertuples():
                group=gold[gold.base_id==row.text_id]
                assert len(group)==2 and set(group.original)=={row.original}
                refs.append(group.reference.tolist())
        rec=dict(dataset=j['dataset'],prompt_type=j['prompt_type'],items=len(test),
            identical_outputs=int((old.prediction==new.prediction).sum()))
        for label,frame in [('old',old),('new',new)]:
            pred=frame.prediction.tolist();sources=test.original.tolist()
            values=[float(sari.compute(sources=[s],predictions=[p],references=[r])['sari']) for s,p,r in zip(sources,pred,refs)]
            rec[label+'_SARI']=sum(values)/len(values)
            rec[label+'_BLEU']=BLEU().corpus_score(pred,list(map(list,zip(*refs)))).score
            rec[label+'_FKGL']=sum(textstat.flesch_kincaid_grade(p) for p in pred)/len(pred)
            rec[label+'_FRE']=sum(textstat.flesch_reading_ease(p) for p in pred)/len(pred)
            rec[label+'_capped']=int((frame.done_reason=='length').sum())
            item_frames.append(pd.DataFrame(dict(dataset=j['dataset'],prompt_type=j['prompt_type'],
                version=label,text_id=test.text_id,SARI=values)))
        for metric in ['SARI','BLEU','FKGL','FRE']:rec['delta_'+metric]=rec['new_'+metric]-rec['old_'+metric]
        summary.append(rec)
    out.mkdir()
    pd.DataFrame(summary).to_csv(out/'summary.csv',index=False)
    pd.concat(item_frames,ignore_index=True).to_csv(out/'item_sari.csv',index=False)
    save(out/'scope.json',dict(descriptive_only=True,metrics=['SARI','BLEU','FKGL','FRE'],
        historical_scores_recomputed=True,bert_metrics_not_computed=True,
        note='Historical runtime versus current runtime also differs; no causal attribution or significance claim.'))
    print(pd.DataFrame(summary).to_string(index=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['run','compare']);p.add_argument('--execute',action='store_true');p.add_argument('--resume',action='store_true')
    a=p.parse_args()
    if a.action=='compare':compare()
    else:run(a.execute,a.resume)
