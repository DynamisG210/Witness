"""AlgoTune DEV judge service (root, see at_lib.py). usage: at_judge.py PORT CORES(comma)
POST /eval {task, code, cases: [index, ...]} -> {status, error, cases: [{judge, ms, ref_ms, speedup, message}], init_s, seconds, core, stderr}
DEV instances only: the frozen reference times are read from DEV_REF.json (at_dev_ref.py); test instances are never served here."""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import at_lib
REF = json.loads((at_lib.B / 'DEV_REF.json').read_text())
LOCK = threading.Lock()


def evaluate(req):
    r = REF['tasks'][req['task']]
    idx = [int(i) for i in req['cases']]
    core, fd = at_lib.take(CORES)
    try:
        res = at_lib.run(core, req['task'], r['n'], [r['seeds'][i] for i in idx], REF['runs'], program=req['code'],
                         ref_ms=[r['ref_ms'][i] for i in idx], keep=1500)
    finally:
        os.close(fd)
    for c, i in zip(res['cases'], idx):
        c.update(ref_ms=r['ref_ms'][i], speedup=r['ref_ms'][i] / c['ms'] if c['ms'] else None)
    return res


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)))
        t = time.time()
        res = evaluate(req)
        ok = [c['speedup'] for c in res['cases'] if c['judge'] == 'ACCEPTED']
        with LOCK, open(at_lib.B / 'judge.log', 'a') as f:
            f.write(json.dumps(dict(t=round(t, 1), task=req['task'], status=res['status'], cases=len(res['cases']), accepted=len(ok),
                                    mean=round(sum(ok) / len(ok), 4) if ok else None, init_s=res['init_s'], took=round(time.time() - t, 1),
                                    core=res['core'], error=(res.get('error') or '')[:160])) + '\n')
        raw = json.dumps(res).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == '__main__':
    CORES = [int(c) for c in sys.argv[2].split(',')]
    srv = ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), H)
    srv.daemon_threads = True
    print('algotune judge on', sys.argv[1:], flush=True)
    srv.serve_forever()
