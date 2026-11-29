"""Loopback-only, single-user HTTP host. Bootstrap token is exchanged for a session cookie."""
import argparse
import hmac
import json
import os
import secrets
import sys
import threading
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from .service import Studio


class Host(ThreadingHTTPServer):
    daemon_threads = False
    def server_close(self):
        self.studio.close()
        super().server_close()
    def __init__(self, studio, port=0):
        self.studio=studio
        super().__init__(('127.0.0.1',port), Handler)
        self.session=secrets.token_urlsafe(32)
        self.ticket=secrets.token_urlsafe(32)
        self.guard=threading.Lock()
        self.authority='127.0.0.1:'+str(self.server_port)
        self.origin='http://'+self.authority
        self.cookie='studio_'+str(self.server_port)

    @property
    def login_url(self): return self.origin+'/enter/'+self.ticket


class Handler(BaseHTTPRequestHandler):
    server_version='BotStudio'
    def log_message(self,*args): pass  # Bootstrap URL is private.

    def send(self, code, data=b'', media='application/json; charset=utf-8', extra=()):
        self.send_response(code)
        for name,value in [*extra,('Content-Type',media),('Content-Length',str(len(data))),('Cache-Control','no-store'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),('X-Content-Type-Options','nosniff'),('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")]: self.send_header(name,value)
        self.end_headers()
        if data: self.wfile.write(data)

    def reply(self,obj,code=200): self.send(code,json.dumps(obj,ensure_ascii=False).encode())

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def do_GET(self): self.dispatch('GET')
    def do_POST(self): self.dispatch('POST')

    def dispatch(self,method):
        try:
            if self.headers.get('Host') != self.server.authority: return self.reply({'error':'Host 不匹配'},403)
            uri=urlsplit(self.path)
            if method=='GET' and uri.path.startswith('/enter/'):
                with self.server.guard:
                    if not self.server.ticket or not hmac.compare_digest(self.server.ticket,uri.path[7:]): return self.reply({'error':'入口已使用或已过期'},403)
                    self.server.ticket=None
                return self.send(303,extra=[('Location','/'),('Set-Cookie',f'{self.server.cookie}={self.server.session}; Path=/; HttpOnly; SameSite=Strict')])
            cookie=SimpleCookie(self.headers.get('Cookie','')).get(self.server.cookie)
            if cookie is None or not hmac.compare_digest(cookie.value,self.server.session): return self.reply({'error':'请使用启动时生成的本机入口'},403)
            if self.headers.get('Sec-Fetch-Site')=='cross-site': return self.reply({'error':'不接受跨站请求'},403)
            body={}
            if method=='POST':
                if self.headers.get('Origin')!=self.server.origin: return self.reply({'error':'请求来源不匹配'},403)
                if self.headers.get_content_type()!='application/json': return self.reply({'error':'需要 JSON'},415)
                size=int(self.headers.get('Content-Length','0'))
                if not 0 < size <= 512000: return self.reply({'error':'请求长度无效'},413)
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict): raise ValueError('需要 JSON 对象')
            if uri.path.startswith('/api/'):
                return self.reply(self.server.studio.route(method,uri.path,body,parse_qs(uri.query)))
            static={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}
            if method=='GET' and uri.path in static:
                name,media=static[uri.path]
                return self.send(200,(Path(__file__).parent/'web'/name).read_bytes(),media)
            return self.reply({'error':'Not found'},404)
        except (ConnectionResetError,BrokenPipeError): pass
        except BlockingIOError as exc: self.reply({'error':str(exc)},409)
        except KeyError as exc: self.reply({'error':str(exc)},404)
        except (ValueError,TypeError) as exc: self.reply({'error':str(exc)[:1000]},400)
        except Exception as exc: self.reply({'error':str(exc)[:1200]},500)


def single_instance(root):
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    handle=(root/'server.lock').open('a+b')
    handle.seek(0)
    try:
        if os.name=='nt':
            import msvcrt
            if not handle.read(1): handle.write(b'0');handle.flush()
            handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        handle.close();raise SystemExit('该数据目录已经在其他 Bot Studio 中打开。')
    return handle


def main():
    parser=argparse.ArgumentParser(description='Orca861 Bot Studio')
    parser.add_argument('--data',type=Path,default=Path.home()/'.orca861'/'bot-studio')
    parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--open',action='store_true',help='Open the local Studio in the browser')
    parser.add_argument('--parent-stdin',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if os.name!='nt': os.umask(0o077)
    with single_instance(args.data), Host(Studio(args.data),args.port) as host:
        print(host.login_url,flush=True)
        if args.open: webbrowser.open(host.login_url)
        if args.parent_stdin:
            def monitor():
                try: sys.stdin.buffer.read()
                finally: host.shutdown()
            threading.Thread(target=monitor,daemon=True).start()
        try: host.serve_forever()
        except KeyboardInterrupt: pass
