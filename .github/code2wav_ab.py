import json, os, subprocess, sys, time, statistics, xml.etree.ElementTree as ET
from pathlib import Path
target=Path(os.environ['TARGET'])
tmp=Path(os.environ['RUNNER_TEMP'])
out=Path('results')
out.mkdir(exist_ok=True)
selector=['-m','not benchmark and not accelerator']
def run(arm, index, shard=None):
    target.write_bytes((tmp/arm).read_bytes())
    stem=f'{sys.argv[1]}-{index}-{arm}'
    xml=out/(stem+'.xml')
    args=[sys.executable,'-m','pytest',str(target) if shard is None else 'tests/',*selector,'-v','-x','--junitxml='+str(xml),'-p','scripts.ci.utils.pytest_partition_coverage','--partition-coverage-dir',str(out/stem)]
    if shard is not None:
        args+=['-p','scripts.ci.utils.pytest_partition','--auto-partition-size','8','--auto-partition-id',str(shard),'--partition-model-file','.github/unit_test_durations.json']
    start=time.monotonic()
    log=out/(stem+'.log')
    with log.open('w') as fp:
        ret=subprocess.run(args,stdout=fp,stderr=subprocess.STDOUT)
    seconds=time.monotonic()-start
    print(log.read_text()[-(3500 if ret.returncode else 180):],flush=True)
    ret.check_returncode()
    cases=ET.parse(xml).findall('.//testcase')
    chosen=[c for c in cases if 'qwen3_omni.test_code2wav_cuda_graph' in c.get('classname','')]
    assert chosen and not any(list(c) for c in chosen)
    row=dict(arm=arm,index=index,shard=shard,wall=round(seconds,3),cases=len(cases),target_cases=len(chosen),target_seconds=round(sum(float(c.get('time')) for c in chosen),3))
    print('MEASURE',json.dumps(row),flush=True)
    with (out/'timings.jsonl').open('a') as fp: print(json.dumps(row),file=fp)
    return row
if sys.argv[1]=='file':
    rows=[run(a,i) for i,a in enumerate('ABBAABBA')]
    for field in ('wall','target_seconds'):
        print(field, {a:statistics.median(r[field] for r in rows if r['arm']==a) for a in 'AB'})
else:
    target.write_bytes((tmp/'A').read_bytes())
    with (out/'collection.log').open('w') as fp:
        subprocess.run([sys.executable,'-m','pytest','tests/',*selector,'--collect-only','-qq','-p','scripts.ci.utils.pytest_partition_coverage','--partition-coverage-dir',str(out/'collect')],stdout=fp,check=True)
    from sglang.test.ci.ci_register import CIRegistry, HWBackend, auto_partition
    ids=json.loads((out/'collect/attempt-1.json').read_text())['selected_node_ids']
    weights=json.loads(Path('.github/unit_test_durations.json').read_text())
    files=sorted(set(s.split('::')[0] for s in ids))
    tests=[CIRegistry(backend=HWBackend.CPU,filename=p,est_time=weights.get(p,1.0)) for p in files]
    shard=next(i for i in range(8) if str(target) in {t.filename for t in auto_partition(list(tests),i,8)})
    print('PARTITION',shard,flush=True)
    for i,a in enumerate('AB'): run(a,i,shard)
    def rest(stem):
        results=json.loads((out/stem/'attempt-1.json').read_text())['executions_by_node_id']
        return {k:v for k,v in results.items() if not k.startswith(str(target)+'::')}
    assert rest('shard-0-A')==rest('shard-1-B')
    print('Other shard outcomes match')
