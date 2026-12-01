"""Offline six-metric evaluation of the completed isolated Mixtral trial. No inference."""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_DATASETS_OFFLINE']='1'
os.environ['TRANSFORMERS_OFFLINE']='1'
import numpy as np
import pandas as pd
from run_mixtral import ROOT, HERE, DEST, inputs, aligned, read_records, sha

OUT=HERE/'evaluation_six_metrics/mixtral'
METRICS=['SARI','BLEU','BERTScore-F1','MeaningBERT','FKGL','FRE']

def exclusive_json(path,obj):
    with path.open('x',encoding='utf-8') as f:json.dump(obj,f,indent=2,ensure_ascii=False,allow_nan=False)

def load(job):
    test=pd.read_csv(ROOT/job['test_path'],keep_default_na=False,dtype={'text_id':str})
    path=DEST/(job['key']+'.jsonl')
    cert=json.loads((DEST/(job['key']+'.complete.json')).read_text())
    assert sha(path)==cert['sha256']
    rows=read_records(path);aligned(rows,test);assert len(rows)==len(test)==cert['rows']
    old_path=ROOT/job['historical_path'];assert sha(old_path)==job['historical_sha256']
    old=pd.read_csv(old_path,keep_default_na=False,dtype={'text_id':str})
    assert old[['text_id','original','reference']].equals(test[['text_id','original','reference']])
    refs=[[str(x)] for x in test.reference]
    hashes={str(path.relative_to(ROOT)):sha(path),job['test_path']:sha(ROOT/job['test_path']),job['historical_path']:sha(old_path)}
    if job['dataset']=='tsar2025':
        gp=ROOT/'data/tsar2025/tsar2025_test_200.csv';hashes[str(gp.relative_to(ROOT))]=sha(gp)
        gold=pd.read_csv(gp,keep_default_na=False,dtype={'text_id':str})
        gold['base_id']=gold.text_id.str.extract(r'^(\d+)')
        refs=[]
        for row in test.itertuples():
            group=gold[gold.base_id==row.text_id]
            assert len(group)==2 and set(group.original)=={row.original}
            refs.append(group.reference.tolist())
    return pd.DataFrame(rows),old,refs,hashes

def main(execute):
    jobs,_=inputs()
    run=json.loads((DEST/'run_manifest.json').read_text(encoding='utf-8'))
    assert run['jobs']==jobs
    assert not (DEST/'running.lock').exists(),'Generation is still running.'
    for job in jobs:load(job)
    print('Validated 9 complete Mixtral runs / 1119 predictions. Output:',OUT,flush=True)
    if not execute:
        print('Validation only. Add --execute to evaluate all six metrics.');return
    sys.path.insert(0,str(ROOT))
    from focused_metric_runtime import configure, MODULE
    provenance=configure()
    verification=json.loads((ROOT/'experiments/focused_ablation/meaningbert_validation/verification.json').read_text())
    assert verification['all_match'] and verification['meaningbert_module_sha256']==sha(MODULE)
    import eval_utils
    import torch
    torch.set_num_threads(2)
    from sacrebleu.metrics import BLEU
    # Pinned standard SARI module, loaded locally rather than resolved remotely.
    source=Path.home()/'.cache/huggingface/modules/evaluate_modules/metrics/evaluate-metric--sari/a0dd86b272c088d488925f5735d937ac3f21014d322792ed359597d8a8faaf9b/sari.py'
    spec=importlib.util.spec_from_file_location('six_metrics_standard_sari',source)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    OUT.mkdir(parents=True,exist_ok=True)
    sari=mod.Sari(cache_dir=str(OUT/'metric_cache'))
    eval_utils.get_sari_metric=lambda:sari
    # Import the verified original module directly; do not write into the global HF cache.
    meaning_spec=importlib.util.spec_from_file_location('six_metrics_original_meaningbert',MODULE)
    meaning_module=importlib.util.module_from_spec(meaning_spec);meaning_spec.loader.exec_module(meaning_module)
    meaning_metric=meaning_module.MeaningBERT(cache_dir=str(OUT/'metric_cache'))
    eval_utils.get_meaningbert_metric=lambda:meaning_metric
    sys.path.insert(0,str(ROOT/'experiments/reviewer2_concern2'))
    from evaluate_metrics import compute_items
    versions={p:importlib.metadata.version(p) for p in ['numpy','pandas','sacrebleu','evaluate','bert-score','textstat','transformers','torch']}
    code={str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),ROOT/'eval_utils.py',ROOT/'focused_metric_runtime.py',MODULE]}
    code['standard_sari_module']=sha(source)
    lock=OUT/'evaluation.lock'
    with lock.open('x',encoding='utf-8') as f:f.write(str(os.getpid()))
    try:
        summary=[]
        for job in jobs:
            frame,old,refs,hashes=load(job)
            fingerprint=dict(inputs=hashes,code=code,versions=versions,meaningbert=provenance,
                bertscore_model='roberta-large',bert_score_rescale_with_baseline=False,
                bertscore_device='cuda' if torch.cuda.is_available() else 'cpu')
            record_path=OUT/(job['key']+'.json');item_path=OUT/(job['key']+'_items.csv')
            if record_path.exists():
                record=json.loads(record_path.read_text(encoding='utf-8'))
                assert record['fingerprint']==fingerprint and sha(item_path)==record['items_sha256'],'Checkpoint differs; refusing overwrite.'
                print('REUSE',job['key'],flush=True);summary.append(record['summary']);continue
            assert not item_path.exists(),'Uncertified item file exists; inspect it before retrying.'
            print('START',job['key'],'BERTScore:',fingerprint['bertscore_device'],'MeaningBERT: CPU',flush=True)
            start=time.perf_counter()
            # Exactly the established per-item pipeline; TSAR uses both references.
            items=compute_items(frame,refs)
            assert np.isfinite(items.to_numpy()).all()
            rec=dict(dataset=job['dataset'],prompt_type=job['prompt_type'],items=len(frame),
                identical_outputs=int((frame.prediction==old.prediction).sum()),
                old_capped=int((old.done_reason=='length').sum()),new_capped=int((frame.done_reason=='length').sum()))
            for metric in METRICS:
                if metric=='BLEU':
                    for label,table in [('old',old),('new',frame)]:
                        rec[label+'_'+metric]=float(BLEU().corpus_score(table.prediction.tolist(),list(map(list,zip(*refs)))).score)
                else:
                    rec['old_'+metric]=float(pd.to_numeric(old[metric]).mean())
                    rec['new_'+metric]=float(items[metric].mean())
                rec['delta_'+metric]=rec['new_'+metric]-rec['old_'+metric]
            items.insert(0,'text_id',frame.text_id)
            items.insert(0,'row_index',range(len(frame)))
            items['references_json']=[json.dumps(r,ensure_ascii=False) for r in refs]
            items['prediction']=frame.prediction
            items.to_csv(item_path,index=False,mode='x')
            assert all(sha(ROOT/p)==digest for p,digest in hashes.items()),'Inputs changed during evaluation.'
            record=dict(fingerprint=fingerprint,items_sha256=sha(item_path),summary=rec,seconds=time.perf_counter()-start)
            exclusive_json(record_path,record);summary.append(rec)
            print('DONE',job['key'],'SARI delta:',round(rec['delta_SARI'],3),flush=True)
        final=OUT/'summary.csv'
        if not final.exists():pd.DataFrame(summary).to_csv(final,index=False,mode='x')
        else:print('Existing summary retained.',flush=True)
        scope=OUT/'scope.json'
        if not scope.exists():exclusive_json(scope,dict(metrics=METRICS,descriptive_only=True,
            bertscore_scale='0-1; multiply by 100 for paper tables',
            historical_values='Saved per-item scores, except BLEU recomputed as corpus BLEU',
            predictions_unchanged=True,historical_results_unchanged=True,
            note='No joint statistical reanalysis. Runtime and demonstration changes are confounded.'))
        print('Saved six-metric comparison:',final,flush=True)
    finally:lock.unlink()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--execute',action='store_true');a=p.parse_args();main(a.execute)
