"""Serve one annotation page on 127.0.0.1 and save every answer to <answers>/<prefix>_<name>.json (+ .log.jsonl history).
Run: python -I review_server.py [port] [html] [answers_dir] [prefix]
Default: REVIEW-26.html, answers/, ft26 (full-text check). Round-2 screening: 8628 ../human_check/round2/SCREEN-TOOL-round2.html ../human_check/round2/answers hc2"""
import json, re, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
H = Path(__file__).resolve().parent
arg = sys.argv[1:] + [None] * 4
PAGE = (H / arg[1]).resolve() if arg[1] else H / "REVIEW-26.html"
A = (H / arg[2]).resolve() if arg[2] else H / "answers"; A.mkdir(exist_ok=True)
PFX = arg[3] or "ft26"
fn = lambda who: A / (PFX + "_" + (re.sub(r"\W+", "_", who.strip().lower()) or "author") + ".json")

class S(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/" + PAGE.name):
            return self._send(200, PAGE.read_bytes(), "text/html")
        if u.path == "/load":
            p = fn(parse_qs(u.query).get("who", [""])[0])
            return self._send(200, p.read_text(encoding="utf-8") if p.exists() else "{}")
        self._send(404, "{}")
    def do_POST(self):
        if urlparse(self.path).path != "/save":
            return self._send(404, "{}")
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        p = fn(d.get("who", "")); tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d.get("data", {}), ensure_ascii=False, indent=1), encoding="utf-8"); tmp.replace(p)
        with open(p.with_suffix(".log.jsonl"), "a", encoding="utf-8") as fh:  # full history of every save (audit trail)
            fh.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "n": len(d.get("data", {})), "data": d.get("data", {})}, ensure_ascii=False) + "\n")
        m = re.search(r'const BUILD="([^"]+)"', PAGE.read_text(encoding="utf-8"))
        self._send(200, json.dumps({"ok": True, "n": len(d.get("data", {})), "build": m.group(1) if m else ""}))
    def log_message(self, *a): pass

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8626
print(f"{PAGE.name} at http://127.0.0.1:{port}/  (answers -> {A})", flush=True)
ThreadingHTTPServer(("127.0.0.1", port), S).serve_forever()
