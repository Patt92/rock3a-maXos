from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import threading,runpy,sys
r=Path('/mnt/build/ravynOS/arm64');name='arm-live-web-console-01';uart=r/'logs'/(name+'-serial.raw')
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/uart':
   body=uart.read_bytes() if uart.exists() else b'Waiting for guest serial output...';mime='text/plain'
  else:
   body=b'''<!doctype html><meta charset="utf-8"><title>Live Darwin ARM64 serial console</title><style>body{margin:24px;background:#121419;color:#e7e8ed;font:16px/1.45 Consolas,monospace}h1{font-size:21px;margin:0}p{color:#a7b6ca}pre{white-space:pre-wrap;overflow-wrap:anywhere;border-top:1px solid #343842;padding-top:16px}</style><h1>Darwin ARM64 - live guest serial console</h1><p>Apple Big Sur Bash on custom Darwin 19.6 | QEMU neoverse-v1 reference | serial only</p><pre id="uart">Connecting...</pre><script>setInterval(async()=>{let s=await(await fetch('/uart')).text();s=s.replace(/\\r/g,'');while(/[^\\n]\\x08/.test(s))s=s.replace(/[^\\n]\\x08/g,'');document.querySelector('#uart').textContent=s.split('\\n').slice(-29).join('\\n')},250)</script>''';mime='text/html'
  self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
server=HTTPServer(('0.0.0.0',8973),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();sys.argv=['live-serial-console.py',name,'150']
try:runpy.run_path(str(r/'tools/live-serial-console.py'),run_name='__main__')
finally:server.shutdown()