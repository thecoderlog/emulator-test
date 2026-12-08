"""otlp.py: a tiny local OpenTelemetry receiver (OTLP over HTTP with JSON bodies). Claude Code sends
its telemetry here when a run turns it on: one `claude_code.api_request` event per model request
(the main conversation and the side requests the session log leaves out: session titles, prompt
suggestions, compaction), with the tokens and the list-price cost of each. Nothing leaves the Mac.

  rx = Receiver(port, out_path).start()   ...   rx.stop()

Each POST is appended to out_path as one JSON line: {"t": receive time, "path": "/v1/logs", "body": {...}}.
Account fields (email, account and organisation ids) are blanked before anything is written.
"""
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MASK = {'user.email', 'user.account_uuid', 'user.account_id', 'organization.id', 'user.id'}


def _mask(node):
    if isinstance(node, dict):
        if node.get('key') in MASK and 'value' in node:
            return {'key': node['key'], 'value': {'stringValue': '***'}}
        return {k: _mask(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_mask(v) for v in node]
    return node


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get('content-length') or 0)
        raw = self.rfile.read(n)
        try:
            body = _mask(json.loads(raw or b'{}'))
        except ValueError:
            body = {'unparsed_bytes': len(raw), 'content_type': self.headers.get('content-type')}
        with self.server.lock:
            with open(self.server.out_path, 'a') as f:
                f.write(json.dumps({'t': time.time(), 'path': self.path, 'body': body}) + '\n')
        data = b'{}'
        self.send_response(200)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Receiver:
    def __init__(self, port, out_path):
        self.port, self.out_path = port, out_path

    def start(self):
        self.httpd = ThreadingHTTPServer(('127.0.0.1', self.port), _Handler)
        self.httpd.out_path = self.out_path
        self.httpd.lock = threading.Lock()
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def env(port, side, step):
    """The settings that point a Claude Code session's telemetry at the receiver."""
    return {
        'CLAUDE_CODE_ENABLE_TELEMETRY': '1',
        'OTEL_LOGS_EXPORTER': 'otlp',
        'OTEL_METRICS_EXPORTER': 'otlp',
        'OTEL_EXPORTER_OTLP_PROTOCOL': 'http/json',
        'OTEL_EXPORTER_OTLP_ENDPOINT': f'http://127.0.0.1:{port}',
        'OTEL_LOGS_EXPORT_INTERVAL': '1000',
        'OTEL_METRIC_EXPORT_INTERVAL': '10000',
        'OTEL_RESOURCE_ATTRIBUTES': f'w13.side={side},w13.step={step}',
    }


def _value(v):
    for k in ('stringValue', 'intValue', 'doubleValue', 'boolValue'):
        if k in v:
            x = v[k]
            return int(x) if k == 'intValue' else x
    if 'arrayValue' in v:
        return [_value(i) for i in v['arrayValue'].get('values', [])]
    return v


def events(path, name=None):
    """Every log record in a receiver file as a flat dict: event name, time and attributes."""
    out = []
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        for rl in (rec.get('body') or {}).get('resourceLogs', []):
            res = {a['key']: _value(a['value']) for a in (rl.get('resource') or {}).get('attributes', [])}
            for sl in rl.get('scopeLogs', []):
                for lr in sl.get('logRecords', []):
                    attrs = {a['key']: _value(a['value']) for a in lr.get('attributes', [])}
                    ev = attrs.get('event.name') or (lr.get('body') or {}).get('stringValue')
                    if name and ev not in (name, f'claude_code.{name}'):
                        continue
                    attrs['_event'] = ev
                    attrs['_resource'] = res
                    attrs['_received'] = rec.get('t')
                    out.append(attrs)
    return out
