"""The metering gate against a local stand-in for the provider (no network, no key)."""
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

GATE = Path(__file__).resolve().parents[1] / 'baselines' / 'common' / 'llm_gate.py'


def post(url, obj):
    req = urllib.request.Request(url, data=json.dumps(obj).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_chat_requests_reach_the_provider_with_low_effort(tmp_path):
    seen = []

    class Provider(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            body = json.dumps(dict(id='r', model='gpt-6.2-sol', status='completed', reasoning=dict(effort='low'),
                                   output=[dict(type='message', content=[dict(type='output_text', text='hello')])],
                                   usage=dict(input_tokens=5, output_tokens=2))).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    provider = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Provider)
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    log = tmp_path / 'ledger.jsonl'
    env = dict(os.environ, WITNESS_UPSTREAM_BASE_URL='http://127.0.0.1:%d/v1' % provider.server_port, WITNESS_UPSTREAM_API_KEY='unused')
    env.pop('WITNESS_GATE_CHAT', None)
    gate = subprocess.Popen([sys.executable, str(GATE), str(port), str(log)], env=env)
    url = 'http://127.0.0.1:%d/v1/chat/completions' % port
    try:
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', port), 1).close()
                break
            except OSError:
                time.sleep(0.1)
        status, reply = post(url, dict(model='other', temperature=1, reasoning_effort='high', messages=[dict(role='user', content='hi')]))
        assert status == 200 and reply['choices'][0]['message']['content'] == 'hello' and reply['usage']['completion_tokens'] == 2
        path, sent = seen[0]
        assert path == '/v1/responses' and sent['reasoning'] == dict(effort='low') and sent['model'] == 'gpt-6.2-sol' and 'temperature' not in sent
        status, _ = post(url, dict(model='x', messages=[dict(role='user', content='hi')], tools=[dict(type='function')]))
        assert status == 400 and len(seen) == 1  # not mappable: refused, never sent
    finally:
        gate.terminate()
        gate.wait()
        provider.shutdown()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert rows[0]['served_effort'] == 'low' and rows[0]['output_tokens'] == 2 and rows[1]['refused'] == 'unmappable'
