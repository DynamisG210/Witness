"""Metering gate for the external baselines: an OpenAI-compatible reverse proxy on 127.0.0.1:PORT.

Every baseline framework (SkyDiscover EvoX / OpenEvolve / ShinkaEvolve, CORAL's Codex runtime) is pointed at
http://127.0.0.1:PORT/v1 with a dummy key. The gate
  * forces model = gpt-6.2-sol and reasoning effort = low on /v1/responses and /v1/chat/completions requests
    (rewrites the request and logs the rewrite) and refuses any other path except /v1/models;
  * attaches the real key, read from the environment and never logged;
  * logs one JSON line per call to LOG: time, path, stream, status, served model, served reasoning effort (when the
    response reports it), input/output/cached/reasoning tokens, seconds, request bytes, estimated USD;
  * refuses new calls once the run's STOP file exists, and writes STOP itself once the run's estimated spend
    reaches CAP_USD (optional).

Environment:
  WITNESS_UPSTREAM_BASE_URL   upstream OpenAI-compatible base URL, e.g. https://api.openai.com/v1 (required)
  WITNESS_UPSTREAM_API_KEY    upstream key (required)
  WITNESS_PRICE_PER_MTOK      "input,cached_input,output" USD per million tokens for the spend estimate
                              (default 2,0.1,10)

usage: python llm_gate.py PORT LOG [STOP_FILE [CAP_USD]]
"""
import http.client
import http.server
import json
import os
import socketserver
import ssl
import sys
import threading
import time

MODEL, EFFORT = 'gpt-6.2-sol', 'low'
PORT, LOG = int(sys.argv[1]), sys.argv[2]
STOP = sys.argv[3] if len(sys.argv) > 3 else None
CAP = float(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] else None
PRICE_IN, PRICE_CACHED, PRICE_OUT = (float(x) * 1e-6 for x in os.environ.get('WITNESS_PRICE_PER_MTOK', '2,0.1,10').split(','))
BASE = os.environ['WITNESS_UPSTREAM_BASE_URL'].rstrip('/')
BASE = BASE[:-3] if BASE.endswith('/v1') else BASE
SCHEME, rest = BASE.split('://', 1)
HOST = rest.split('/', 1)[0]
PREFIX = '/' + rest.split('/', 1)[1] if '/' in rest else ''
KEY = os.environ['WITNESS_UPSTREAM_API_KEY']
spent = [0.0]
lock = threading.Lock()
try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    CTX = ssl.create_default_context()


def log(entry):
    with lock, open(LOG, 'a') as f:
        f.write(json.dumps(entry) + '\n')


def usage_of(obj):
    u = (obj or {}).get('usage') or {}
    inp = u.get('input_tokens', u.get('prompt_tokens'))
    out = u.get('output_tokens', u.get('completion_tokens'))
    det_in = u.get('input_tokens_details') or u.get('prompt_tokens_details') or {}
    det_out = u.get('output_tokens_details') or u.get('completion_tokens_details') or {}
    return dict(input_tokens=inp, output_tokens=out, cached_tokens=det_in.get('cached_tokens'),
                reasoning_tokens=det_out.get('reasoning_tokens'))


def upstream():
    if SCHEME == 'http':
        return http.client.HTTPConnection(HOST, timeout=1200)
    return http.client.HTTPSConnection(HOST, timeout=1200, context=CTX)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip('/').endswith('/models'):
            return self._reply(200, {'object': 'list', 'data': [{'id': MODEL, 'object': 'model'}]})
        return self._reply(404, {'error': {'message': 'gate: path not allowed'}})

    def do_POST(self):
        t0 = time.time()
        path = self.path
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if STOP and os.path.exists(STOP):
            log(dict(t=t0, path=path, refused='STOP'))
            return self._reply(429, {'error': {'message': 'gate: run budget exhausted', 'code': 'budget_stop'}})
        if not (path.endswith('/responses') or path.endswith('/chat/completions')):
            log(dict(t=t0, path=path, refused='path'))
            return self._reply(404, {'error': {'message': 'gate: path not allowed'}})
        try:
            req = json.loads(raw)
        except ValueError:
            return self._reply(400, {'error': {'message': 'gate: body is not JSON'}})
        rewrite = {}
        if req.get('model') != MODEL:
            rewrite['model'] = req.get('model')
            req['model'] = MODEL
        if path.endswith('/responses'):
            r = req.get('reasoning') or {}
            if r.get('effort') != EFFORT:
                rewrite['effort'] = r.get('effort')
                r['effort'] = EFFORT
            req['reasoning'] = r
            if isinstance(req.get('max_output_tokens'), int) and req['max_output_tokens'] < 16:  # provider minimum
                rewrite['max_output_tokens'] = req['max_output_tokens']
                req['max_output_tokens'] = 16
        else:
            if req.get('reasoning_effort') != EFFORT:
                rewrite['effort'] = req.get('reasoning_effort')
                req['reasoning_effort'] = EFFORT
            if 'max_tokens' in req:  # reasoning models take max_completion_tokens only
                rewrite['max_tokens'] = req.pop('max_tokens')
            for k in ('temperature', 'top_p'):  # reasoning models reject sampling knobs
                if k in req:
                    rewrite[k] = req.pop(k)
        stream = bool(req.get('stream'))
        if stream and path.endswith('/chat/completions'):
            req.setdefault('stream_options', {})['include_usage'] = True
        body = json.dumps(req).encode()
        up_path = PREFIX + ('/v1' + path.split('/v1', 1)[1] if '/v1' in path else path)
        conn = upstream()
        entry = dict(t=t0, path=up_path, stream=stream, rewrite=rewrite or None, req_bytes=len(body))
        try:
            conn.request('POST', up_path, body=body, headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + KEY,
                                                             'Accept': self.headers.get('Accept', '*/*'), 'User-Agent': 'witness-gate/1'})
            resp = conn.getresponse()
            entry['status'] = resp.status
            if not stream or resp.status != 200:
                data = resp.read()
                self.send_response(resp.status)
                self.send_header('Content-Type', resp.getheader('Content-Type', 'application/json'))
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                try:
                    obj = json.loads(data)
                    entry.update(served_model=obj.get('model'), served_effort=(obj.get('reasoning') or {}).get('effort'), **usage_of(obj))
                    if resp.status != 200:
                        entry['error'] = json.dumps(obj.get('error'))[:300]
                except ValueError:
                    entry['error'] = data[:200].decode(errors='replace')
            else:
                self.send_response(200)
                self.send_header('Content-Type', resp.getheader('Content-Type', 'text/event-stream'))
                self.send_header('Transfer-Encoding', 'chunked')
                self.end_headers()
                buf = b''
                client_ok = True
                while True:
                    chunk = resp.read1(65536) if hasattr(resp, 'read1') else resp.read(65536)
                    if not chunk:
                        break
                    buf += chunk
                    if client_ok:
                        try:
                            self.wfile.write(b'%x\r\n%s\r\n' % (len(chunk), chunk))
                            self.wfile.flush()
                        except OSError as e:  # client hung up: keep draining upstream so the billed usage is recorded
                            client_ok = False
                            entry['client_closed'] = repr(e)[:120]
                if client_ok:
                    try:
                        self.wfile.write(b'0\r\n\r\n')
                    except OSError as e:
                        entry['client_closed'] = repr(e)[:120]
                for line in buf.decode(errors='replace').split('\n'):  # the last event carrying usage wins
                    if line.startswith('data:') and '"usage"' in line:
                        try:
                            ev = json.loads(line[5:].strip())
                        except ValueError:
                            continue
                        obj = ev.get('response') or ev
                        entry.update(served_model=obj.get('model'), served_effort=(obj.get('reasoning') or {}).get('effort'), **usage_of(obj))
        except Exception as e:
            entry['error'] = repr(e)[:300]
            try:
                self._reply(502, {'error': {'message': 'gate upstream error'}})
            except Exception:
                pass
        finally:
            conn.close()
            entry['secs'] = round(time.time() - t0, 2)
            inp, cached, out = entry.get('input_tokens') or 0, entry.get('cached_tokens') or 0, entry.get('output_tokens') or 0
            entry['usd'] = round((inp - cached) * PRICE_IN + cached * PRICE_CACHED + out * PRICE_OUT, 6)
            with lock:
                spent[0] += entry['usd']
                entry['usd_total'] = round(spent[0], 4)
                if CAP is not None and STOP and spent[0] >= CAP:
                    with open(STOP, 'w') as f:
                        f.write('spend cap %.2f USD reached\n' % CAP)
            log(entry)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == '__main__':
    Server(('127.0.0.1', PORT), Handler).serve_forever()
