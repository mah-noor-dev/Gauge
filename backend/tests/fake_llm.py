"""Stand-in for an OpenAI-compatible chat endpoint, for isolated integration checks only.
Answers deterministically from keywords so the API's guards can be exercised without a real model."""
import json, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer


def decide(system, user):
    if 'explain stored drainage' in system:
        facts = json.loads(system.split('FACTS: ', 1)[1])
        if 'invent' in user:
            return {'answer': 'Doubling the pipe would cut overflow by 63%.'}
        return {'answer': f"Run {facts['run_id'][:8]} is {facts['verdict']}: {facts['overflow_volume_m3']} m³ overflowed. These are simulated estimates."}
    text = user.lower()
    if 'canal' in text:
        return {'kind': 'decline', 'message': 'Canals are not in the catalogue.'}
    m = re.search(r'enlarge (\w+)(?: to (\d+) ?mm)?', text)
    if m:
        return {'kind': 'proposal', 'type_code': 'pipe_enlarge', 'targets': {'link_id': m.group(1).upper()},
                'params': {'new_diameter_m': int(m.group(2)) / 1000} if m.group(2) else {}, 'message': 'Enlarge the pipe.'}
    if 'tank' in text:
        return {'kind': 'proposal', 'type_code': 'storage_tank', 'targets': {}, 'params': {}}
    return {'kind': 'question', 'message': 'Which asset do you mean?'}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.headers.get('Authorization') != 'Bearer fake-test-key':
            self.send_response(401); self.end_headers(); return
        msgs = body['messages']
        out = decide(msgs[0]['content'], msgs[-1]['content'])
        data = json.dumps({'choices': [{'message': {'role': 'assistant', 'content': json.dumps(out)}}]}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    HTTPServer(('127.0.0.1', int(sys.argv[1]) if len(sys.argv) > 1 else 8765), Handler).serve_forever()
