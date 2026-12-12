"""Local preview: python scripts/preview_effects.py [--video sample.mp4] [--port 8766]."""
from pathlib import Path
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from schemas.premium_effects import normalize_plan
from composer.premium_effects import CSS, REGISTRY


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', type=Path, default=ROOT/'frontend-next/public/videos/audience-network.mp4')
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    assets = {'/sample.mp4': (args.video, 'video/mp4')}
    for name in ('opening', 'color_layer'):
        assets[f'/{name}.js'] = (ROOT/f'blocks/{name}/anim.js', 'text/javascript')
    for category in REGISTRY.values():
        for entry in category.values():
            if entry.get('sfx'):
                assets['/sfx/'+entry['sfx']] = (ROOT/'assets/sfx'/entry['sfx'], 'audio/wav')

    class Handler(BaseHTTPRequestHandler):
        def send(self, data, mime, status=200):
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == '/':
                page = (ROOT/'scripts/effects_preview.html').read_text().replace('/* EFFECT_CSS */', CSS)
                page = page.replace('/* REGISTRY */ {}', json.dumps(REGISTRY))
                return self.send(page.encode(), 'text/html; charset=utf-8')
            if path in assets:
                file, mime = assets[path]
                if file.is_file():
                    return self.send(file.read_bytes(), mime)
            self.send(b'Not found', 'text/plain', 404)

        def do_POST(self):
            if self.path != '/validate':
                return self.send(b'Not found', 'text/plain', 404)
            try:
                length = int(self.headers.get('Content-Length', 0))
                if length > 1000000:
                    raise ValueError('request too large')
                data = json.loads(self.rfile.read(length))
                plan, warnings = normalize_plan(data.get('plan'), duration=data.get('duration'),
                    words=data.get('words', []), fps=30, enabled=data.get('enabled') is True)
                self.send(json.dumps({'plan': plan, 'warnings': warnings}).encode(), 'application/json')
            except (ValueError, TypeError, AttributeError):
                self.send(b'{"error":"Invalid request"}', 'application/json', 400)

    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'Effects preview: http://127.0.0.1:{args.port}', flush=True)
    server.serve_forever()

if __name__ == '__main__':
    main()
