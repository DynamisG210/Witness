"""Equation discovery: the ML trials' one-core sandbox, a fitting worker and a normalized-error scorer.

Identical to the frozen ML evaluator except the worker (sr_worker.py) and the scorer: every case is a
segment of evaluation rows with its own normalization scale; its cost is MSE / scale and the fitness
is the mean over segments (equal DEV segments make it the panel NMSE)."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import uuid
import time
from statistics import mean

HERE = Path(__file__).resolve().parent
VENV = Path(os.environ.get('WITNESS_SANDBOX_VENV', '/opt/witness/venv'))  # venv visible inside the sandbox

def h(raw):
    return hashlib.sha256(raw).hexdigest()

def canonical(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def caps():
    resource.setrlimit(resource.RLIMIT_CPU,(40,40))
    resource.setrlimit(resource.RLIMIT_AS,(3<<30,3<<30))
    resource.setrlimit(resource.RLIMIT_FSIZE,(1<<20,1<<20))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_NPROC,(12,12))

def group_cpu(group):
    counters=dict(line.split() for line in (group/'cpu.stat').read_text().splitlines())
    return int(counters['usage_usec'])/1e6

@contextmanager
def cpu_lease(opts):
    cpu=opts['cpus'][0]
    topology=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list').read_text()
    core=min(int(x.split('-')[0]) for x in topology.strip().split(','))
    with (Path(opts['resource_slots'])/f'core-{core}.lock').open('a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield cpu

class Adapter:
    def __init__(self, config, out):
        self.cfg,self.out=config,Path(out)
        self.out.mkdir(parents=True,exist_ok=False)
        self.index=0
        self.cumulative=0
        self.cases=json.loads(Path(config['data_path']).read_bytes())
        for key in ['input','labels']:
            if h(Path(config[key]).read_bytes()) != config[key+'_sha256']:
                raise ValueError('Frozen '+key+' bytes changed')

    def evaluate(self, source):
        cfg=self.cfg
        sid=h(source.encode())
        leaf=self.out/f'{self.index:04d}-{sid[:12]}'
        self.index+=1
        leaf.mkdir()
        code=leaf/'candidate.py'
        code.write_bytes(source.encode());code.chmod(0o444)
        start=time.monotonic(); own=time.process_time()
        timeout=False
        group=Path('/sys/fs/cgroup')/('witness-trial-'+uuid.uuid4().hex)
        group.mkdir()
        (group/'memory.max').write_text(str(3<<30))
        (group/'pids.max').write_text('16')
        def enter_group():
            (group/'cgroup.procs').write_text(str(os.getpid()))
            caps()
        with cpu_lease(cfg) as cpu, (leaf/'stdout').open('wb') as stdout,(leaf/'stderr').open('wb') as stderr:
            args=['taskset','-c',str(cpu),'bwrap','--unshare-all','--die-with-parent','--new-session','--cap-drop','ALL',
                  '--ro-bind','/usr','/usr','--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64',
                  '--ro-bind',str(VENV),'/venv','--dir','/job','--ro-bind',str(HERE/'sr_worker.py'),'/job/worker.py',
                  '--ro-bind',str(code),'/job/candidate.py','--ro-bind',cfg['input'],'/input.npz',
                  '--dev','/dev','--proc','/proc','--size',str(64<<20),'--tmpfs','/tmp','--chdir','/job',
                  '--gid','65534','--uid','65534','/venv/bin/python','-B','/job/worker.py']
            proc=subprocess.Popen(args,stdout=stdout,stderr=stderr,stdin=subprocess.DEVNULL,start_new_session=True,preexec_fn=enter_group,
                env=dict(PATH='/usr/bin:/bin',HOME='/tmp',TMPDIR='/tmp',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
                         MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1',PYTHONHASHSEED='0',PYTHONNOUSERSITE='1'))
            while proc.poll() is None:
                timeout=time.monotonic()-start>=60
                if timeout or group_cpu(group)>=40:
                    (group/'cgroup.kill').write_text('1')
                    proc.wait()
                    break
                time.sleep(.025)
        (group/'cgroup.kill').write_text('1')
        while (group/'cgroup.procs').read_text().strip():time.sleep(.005)
        cpu_used=group_cpu(group)
        (leaf/'CGROUP.json').write_bytes(canonical(dict(cpu_stat=(group/'cpu.stat').read_text(),
            memory_events=(group/'memory.events').read_text(),peak_bytes=int((group/'memory.peak').read_text()))))
        group.rmdir()
        elapsed=time.monotonic()-start
        self.cumulative+=cpu_used
        rows=[]; error=None
        try:
            if proc.returncode: raise ValueError('Worker exit '+str(proc.returncode)+' '+(leaf/'stderr').read_text(errors='replace')[-900:])
            output=json.loads((leaf/'stdout').read_bytes().splitlines()[-1])
            pred=output['predictions']
            labels=json.loads(Path(cfg['labels']).read_bytes())
            if len(pred)!=len(labels) or any(type(v) not in (int,float) or v!=v or v in (float('inf'),float('-inf')) for v in pred):
                raise ValueError('Invalid prediction vector')
            for case in self.cases:
                pp=pred[case['start']:case['start']+case['n']]; yy=case['labels']
                if len(pp)!=case['n'] or yy!=labels[case['start']:case['start']+case['n']]:raise ValueError('Panel segment mismatch')
                pp=[float(v) for v in pp]
                rows.append(dict(case_sha256=h(json.dumps(case,sort_keys=True).encode()),valid=True,predictions=pp,
                                 cost=sum((a-b)**2 for a,b in zip(pp,yy))/len(yy)/case['scale']))
        except (ValueError,IndexError,KeyError,TypeError) as exc: error=str(exc)
        cost=dict(api_calls=0,input_tokens=0,output_tokens=0,gpu_seconds=0,cpu_seconds=cpu_used+time.process_time()-own)
        result=dict(source_sha256=sid,context_id=cfg['context_id'],data_sha256=cfg['data_sha256'],protocol_sha256=h(canonical(cfg)),
            minimize=True,evidence_kind='FAILURE' if error else 'FULL_PROGRAM',error=error,error_type='WorkerFailure' if error else None,
            fatal_error=False,raw_rows=rows if not error else [],fitness=None if error else mean(r['cost'] for r in rows),
            cost=cost,adapter_cumulative_cpu=self.cumulative,remote_original_cost={'cpu_seconds':cpu_used},
            receipt=dict(cpu_seconds=cpu_used,wall_seconds=elapsed,returncode=proc.returncode,native_exit=dict(exit_code=proc.returncode,
            worker_cpu_seconds=cpu_used,wall_timeout=timeout)),transport=dict(local_ssh_child_cpu_seconds=0,remote_helper_cpu_seconds=0,
            remote_entry={'additional_cpu_seconds':0},wall_seconds=elapsed,unresolved=False))
        (leaf/'RESULT.json').write_bytes(canonical(result))
        return result

def factory(config,out):
    return Adapter(config,out)

