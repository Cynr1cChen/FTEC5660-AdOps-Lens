"""Collect one independent live answer per task. Persist receipts after each successful phase."""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from backend.model import ModelRouter, ModelSettings
from backend.v2.datasets import CASES, DOD
from backend.v2.investigation import MonitorInvestigations, MonitorStore
from backend.v2.provider import InteractiveRouter
from eval.protocol import ROOT, SCENARIOS, QUESTION

QUESTIONS = json.loads((ROOT / 'eval/questions_v2.json').read_text())
CACHE = ROOT / 'tmp/comparison_v2'
STANDARD = (QUESTION + " Report data quality, net revenue change in CNY, material signed slice contributions, "
            "onset times, confounding changes, mechanism if supported, missing fields and next team if relevant.")
FORMAT = 'Return your analytical answer in English in a JSON object with an answer field. Include the requested values, grouping labels and units.'


def capture(key, fn):
    CACHE.mkdir(parents=True, exist_ok=True)
    file = CACHE / (key + '.json')
    if file.exists():
        return json.loads(file.read_text())
    result = fn()
    tmp = file.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    os.replace(tmp, file)
    print(key, 'saved', flush=True)
    return result


def materials(case_id, mode):
    directory = CASES / case_id
    meta = json.loads((directory / 'data_metadata.json').read_text())
    current = meta['anomaly_window']['start_date']
    companion = DOD / case_id / 'metrics_previous.csv'
    metrics = (directory / 'metrics_hourly.csv').read_text()
    if mode == 'dod' and companion.is_file():
        text = companion.read_text().splitlines()
        metrics += '\n'.join(text[1:]) + '\n'
        baseline = text[1].split(',')[0]
    else:
        baseline = meta['comparison_windows'][mode]['start_date']
    logs = (directory / 'change_logs.csv').read_text()
    return (f'Compare {current} with {baseline}.\ndata_metadata.json\n{json.dumps(meta)}'
            f'\nmetrics_hourly.csv\n{metrics}\nchange_logs.csv\n{logs}')


def raw(task, case_id, mode, question, presets=()):
    settings = replace(ModelSettings.from_environment(), timeout=150)
    router = ModelRouter(settings)
    system = {'role':'system','content': FORMAT}
    messages = [system, {'role':'user','content': materials(case_id, mode) + '\n' + question}]
    def ask(history):
        with router.session() as client:
            started = perf_counter()
            reply, usage = router.complete(client, settings.primary, history, [], 3200)
            return {'answer':reply['content'], 'tokens':usage.get('total_tokens'), 'model':settings.primary.name,
                    'latency_sec':round(perf_counter()-started,3)}
    first = capture('raw_'+task, lambda: ask(messages))
    for preset in presets:
        data = (CASES / case_id / (preset+'.csv')).read_text()
        following = [*messages, {'role':'assistant','content':first['answer']},
                     {'role':'user','content':'Independently update the diagnosis using these additional logs. Identify affected stages, measured rates and responsible teams.\n'+data}]
        capture('raw_'+task+'_'+preset, lambda: ask(following))


def governed(q):
    def run():
        settings = ModelSettings.from_environment()
        router = InteractiveRouter(replace(settings, fallback=replace(settings.fallback, api_key='')))
        with TemporaryDirectory() as directory:
            service = MonitorInvestigations(CASES, MonitorStore(Path(directory)), router, DOD)
            params = dict(case_id=q['case_id'],compare=q['compare'],mode='agent',model_profile='primary',
                          focus_slice=None,query=q['question'])
            started = perf_counter()
            run = service.open_conversation(params)
            reply = service.message(run['run_id'],q['question'],'primary')
            evidence = service.store.get(run['run_id'])['evidences']
            return {'answer':reply['assistant_message'], 'metrics':reply['metrics'],'claims':reply['claims'],
                    'latency_sec':round(perf_counter()-started,3), 'evidence':evidence}
    capture('lens_'+q['qid'],run)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('system', choices=('raw','lens'))
    parser.add_argument('ids',nargs='*')
    args=parser.parse_args()
    jobs=[]
    if args.system=='raw':
        jobs.extend((s.case_id, raw,(s.case_id,s.case_id,'wow',STANDARD,s.presets)) for s in SCENARIOS[:7])
        jobs.extend((q['qid'],raw,(q['qid'],q['case_id'],q['compare'],q['question'])) for q in QUESTIONS)
    else:
        jobs.extend((q['qid'],governed,(q,)) for q in QUESTIONS)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[(key,pool.submit(fn,*p)) for key,fn,p in jobs if not args.ids or key in args.ids]
        failed=[]
        for key,future in futures:
            try:
                future.result()
            except Exception as exc:
                failed.append(key)
                print(key,type(exc).__name__,str(exc),flush=True)
        if failed:
            raise SystemExit(1)

if __name__=='__main__':
    main()
