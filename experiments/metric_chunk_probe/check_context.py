"""Count new prompts with native vocabulary-only tokenizers; no inference."""
import ast
import argparse
import hashlib
import json
from pathlib import Path
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE/'new_prompts/context_check_calibrated'
sys.path.insert(0,str(ROOT/'experiments/reviewer2_concern5'))
from native_tokenizer_current import Vocabulary, LIBDIR


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--prompt-folder',default='new_prompts')
    folder=HERE/parser.parse_args().prompt_folder
    OUT=folder/'context_check_calibrated'
    if OUT.exists():
        raise FileExistsError('Preserve existing check.')
    manifest=json.loads((folder/'manifest.json').read_text())
    expected=json.loads((ROOT/'experiments/reviewer2_concern5/context_selection_20261102/complete.json').read_text())
    fn=next(n for n in ast.parse((ROOT/'model_utils.py').read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name=='simplify_one_ollama')
    expr=next(n.value for n in fn.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='prompt' for t in n.targets))
    assert isinstance(expr,ast.JoinedStr) and not any(isinstance(n,ast.Call) for n in ast.walk(expr))
    code=compile(ast.Expression(expr),'generation_prompt','eval')
    build=lambda original,instructions:eval(code,{'__builtins__':{}},{'texto':original,'instrucciones':instructions})
    def render(model,text):
        if model=='llama':
            return '<|start_header_id|>user<|end_header_id|>\n\n'+text+'<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n'
        return '[INST] '+text+' [/INST] '
    store=Path.home()/'.ollama/models'
    records=[]
    calibration=[]
    seed_manifest=json.loads((ROOT/'experiments/reviewer2_concern2/experiment_manifest.json').read_text())
    for model,name,size in [('llama','llama3.1/8b',128256),('mixtral','mixtral/latest',32000)]:
        mp=store/'manifests/registry.ollama.ai/library'/name
        proof=expected['model_proofs'][model]
        assert sha(mp)==proof['manifest_digest']
        mf=json.loads(mp.read_text())
        template=next(x['digest'] for x in mf['layers'] if x['mediaType']=='application/vnd.ollama.image.template')
        assert sha(store/'blobs'/template.replace(':','-'))==proof['template_sha256']
        blob=store/'blobs'/proof['gguf_layer_digest'].replace(':','-')
        vocab=Vocabulary(blob,size)
        try:
            # Validate tokenizer and rendered prompt against recorded runtime counts.
            for d in ['cochrane','plaba','tsar2025']:
                short='llama3_1_8b' if model=='llama' else 'mixtral_latest'
                job=next(j for j in seed_manifest['jobs'] if j['model']==model and j['dataset']==d and j['prompt']=='iso_examples' and j['strategy']=='few_random' and j['selection_seed']==44)
                old=pd.read_csv(ROOT/job['prediction_path'],keep_default_na=False)
                instructions=(ROOT/job['prompt_path']).read_text(encoding='utf-8')
                for index in [0,len(old)//2,len(old)-1]:
                    row=old.iloc[index]
                    count=len(vocab.encode(render(model,build(row.original,instructions))))
                    calibration.append(dict(model=model,dataset=d,row_index=index,count=count,recorded=int(row.prompt_eval_count)))
                    if count!=int(row.prompt_eval_count):
                        print('Calibration difference',model,d,index,count,int(row.prompt_eval_count),flush=True)
                    assert count==int(row.prompt_eval_count)
            for entry in manifest['files']:
                path=ROOT/entry['new_path']
                assert sha(path)==entry['new_sha256']
                assert sha(ROOT/entry['original_path'])==entry['original_sha256']
                instructions=path.read_text(encoding='utf-8')
                test_path=ROOT/f"data/{entry['dataset']}/{entry['dataset']}_test.csv"
                tests=pd.read_csv(test_path,keep_default_na=False,dtype={'text_id':str})
                for i,row in tests.iterrows():
                    n=len(vocab.encode(render(model,build(row.original,instructions))))
                    records.append(dict(model=model,dataset=entry['dataset'],prompt_type=entry['prompt_type'],
                        row_index=i,text_id=row.text_id,input_tokens=n,headroom_after_512=8192-n-512,
                        fits_512=n+512<=8192,fits_512_and_64_margin=n+512+64<=8192))
        finally:
            vocab.close()
    frame=pd.DataFrame(records)
    assert len(frame)==2238
    summary=frame.groupby(['model','dataset','prompt_type']).agg(items=('input_tokens','size'),
        max_input_tokens=('input_tokens','max'),minimum_headroom_after_512=('headroom_after_512','min'),
        exceeds_context=('fits_512',lambda s:int((~s).sum())),
        fails_safety_margin=('fits_512_and_64_margin',lambda s:int((~s).sum()))).reset_index()
    OUT.mkdir()
    frame.to_csv(OUT/'per_input_token_counts.csv',index=False)
    summary.to_csv(OUT/'summary.csv',index=False)
    pd.DataFrame(calibration).to_csv(OUT/'tokenizer_calibration.csv',index=False)
    result=dict(checked_inputs=len(frame),calibration_checks=len(calibration),calibration_all_matched=True,
        all_fit_with_512=bool(frame.fits_512.all()),all_fit_with_512_and_64=bool(frame.fits_512_and_64_margin.all()),
        maximum_input_tokens=int(frame.input_tokens.max()),inference_executed=False,
        native_library_sha256=sha(LIBDIR/'libllama.dll'),generation_helper_sha256=sha(ROOT/'model_utils.py'))
    (OUT/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(summary.to_string(index=False))
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
