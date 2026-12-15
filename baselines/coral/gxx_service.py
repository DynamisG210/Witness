"""Compile entrance for CORAL's agent on ALE boards.

Without it the agent has no compiler in its sandbox, so every compile check would cost a graded submission. The
agent's `g++` (OUT/bin/g++, written by agent_wrapper()) runs inside the agent's sandbox: it writes
OUT/gxx/<n>/REQUEST.json {cwd, args} and waits for RESULT.json. The host thread serve() compiles each request
outside the sandbox, with OUT available at its own path so the agent's file names work unchanged, 120 s per
compile. Linking adds -static so the binary also runs on the host. Compiling is not an evaluation: no judge cases,
no score, no budget.

Where it compiles:
  CORAL_GXX_IMAGE set   `docker run` in that image (use the ALE judge's C++20 image for the judge's exact compiler),
                        no network, 2 GB, on the job's cores;
  otherwise             the host's g++.
"""
import json
import os
import subprocess
import time
from pathlib import Path

IMAGE = os.environ.get('CORAL_GXX_IMAGE')


def agent_wrapper(out, venv):
    return f'''#!{venv}/bin/python
import json, os, sys, time
base = '{out}/gxx'
os.makedirs(base, exist_ok=True)
n = 0
while True:
    d = os.path.join(base, '%04d' % n)
    try:
        os.mkdir(d); break
    except FileExistsError:
        n += 1
json.dump(dict(cwd=os.getcwd(), args=sys.argv[1:]), open(d + '/REQUEST.json.tmp', 'w'))
os.replace(d + '/REQUEST.json.tmp', d + '/REQUEST.json')
t0 = time.time()
while not os.path.exists(d + '/RESULT.json'):
    if time.time() - t0 > 300:
        sys.stderr.write('g++: compile service timed out\\n'); sys.exit(1)
    time.sleep(0.5)
r = json.load(open(d + '/RESULT.json'))
sys.stdout.write(r.get('stdout', '')); sys.stderr.write(r.get('stderr', ''))
sys.exit(r.get('rc', 1))
'''


def compile_one(out, d, cores):
    req = json.loads((d / 'REQUEST.json').read_text())
    args = list(req['args'])
    if not any(a in ('-c', '-E', '-S', '-fsyntax-only', '--version', '-v') for a in args):
        args.append('-static')
    cwd = req['cwd'] if req['cwd'].startswith(str(out)) else str(out)
    if IMAGE:
        cmd = ['docker', 'run', '--rm', '--network', 'none', '--memory', '2g', '--cpuset-cpus', ','.join(map(str, cores)),
               '-v', f'{out}:{out}', '-w', cwd, '--entrypoint', 'g++', IMAGE] + args
    else:
        cmd = ['g++'] + args
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
        res = dict(rc=p.returncode, stdout=p.stdout[-20000:], stderr=p.stderr[-20000:])
    except subprocess.TimeoutExpired:
        res = dict(rc=124, stdout='', stderr='g++: compile time limit (120 s) exceeded\n')
    (d / 'RESULT.json.tmp').write_text(json.dumps(res))
    os.replace(d / 'RESULT.json.tmp', d / 'RESULT.json')
    return res


def serve(out, cores, log):
    base = out / 'gxx'
    base.mkdir(exist_ok=True)
    while True:
        for d in sorted(x for x in base.iterdir() if x.is_dir() and not x.name.startswith('.')):
            if (d / 'REQUEST.json').exists() and not (d / 'RESULT.json').exists():
                t0 = time.time()
                try:
                    r = compile_one(out, d, cores)
                except Exception as e:
                    r = dict(rc=1, stdout='', stderr='g++: compile service error %r\n' % (e,))
                    (d / 'RESULT.json').write_text(json.dumps(r))
                with open(log, 'a') as f:
                    f.write(json.dumps(dict(t=t0, n=d.name, rc=r['rc'], secs=round(time.time() - t0, 1))) + '\n')
        time.sleep(1)


if __name__ == '__main__':  # self-test: python gxx_service.py TESTDIR CORE
    import sys
    import threading
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / 'bin').mkdir(exist_ok=True)
    w = out / 'bin' / 'g++'
    w.write_text(agent_wrapper(out, Path(sys.executable).parent.parent))
    w.chmod(0o755)
    threading.Thread(target=serve, args=(out, [int(sys.argv[2])], out / 'gxx.log'), daemon=True).start()
    (out / 'a.cpp').write_text('#include <bits/stdc++.h>\nint main(){int n;std::cin>>n;std::cout<<n*2<<"\\n";}\n')
    (out / 'b.cpp').write_text('int main(){ return x; }\n')
    for src in ('a.cpp', 'b.cpp'):
        p = subprocess.run([str(w), '-std=gnu++20', '-O2', src, '-o', src + '.bin'], cwd=out, capture_output=True, text=True)
        print(src, 'rc', p.returncode, p.stderr[-300:])
    p = subprocess.run([str(out / 'a.cpp.bin')], input='21\n', capture_output=True, text=True)
    print('run a:', p.stdout.strip(), p.returncode)
