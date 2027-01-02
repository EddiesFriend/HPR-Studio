"""Small same-origin bridge for our WebView2 window. There is no network listener beyond loopback."""
from __future__ import annotations

import errno
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import re
import secrets
import sys
import threading
from urllib.parse import parse_qs, urlsplit

from .library import Studio
from .store import dump
from .tasks import explain
from .vault import Conflict, Busy

TYPES = {".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",
         ".js":"text/javascript; charset=utf-8",".svg":"image/svg+xml",".ico":"image/x-icon",
         ".png":"image/png",".jpg":"image/jpeg",".webp":"image/webp",".mp4":"video/mp4",
         ".woff2":"font/woff2"}
CONTENT_SECURITY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
                    "font-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; "
                    "form-action 'none'; worker-src 'self' blob:")


def parse_range(value,length):
    match=re.fullmatch(r"bytes=(\d{0,19})-(\d{0,19})",value)
    if not match or not (match[1] or match[2]):
        raise ValueError
    if match[1]:
        low=int(match[1])
        high=min(length-1,int(match[2])) if match[2] else length-1
    else:
        low,high=max(0,length-int(match[2])),length-1
    if low>high:
        raise ValueError
    return low,high


class Server(ThreadingHTTPServer):
    daemon_threads=False
    request_queue_size=64
    allow_reuse_address=False

    def __init__(self,app,dist):
        self.app=app
        super().__init__(("127.0.0.1",0),Handler)
        self.dist=dist.resolve()
        self.address="127.0.0.1:"+str(self.server_port)
        self.origin="http://"+self.address
        self.prefix="/"+secrets.token_urlsafe(32)+"/"
        self.url=self.origin+self.prefix

    def server_bind(self):
        # A customized Windows dynamic range can assign a Fetch-blocked port
        # (e.g. 6667) to bind(0). Keep the listener on loopback and bind
        # directly in the private range, without a separate availability test.
        for attempt in range(32):
            self.server_address=("127.0.0.1",49152+secrets.randbelow(16384))
            try:
                return super().server_bind()
            except OSError as exc:
                # On Windows a reserved range can give WSAEACCES instead of
                # WSAEADDRINUSE. Other socket failures must not be hidden.
                if (exc.errno not in (errno.EADDRINUSE,errno.EACCES) and
                        getattr(exc,"winerror",None) not in (10048,10013)):
                    raise
                if attempt == 31:
                    raise OSError("未找到可用的本地端口，请稍后重新打开 HPR Studio。") from exc

    def shutdown(self):
        # stdin EOF is the user's close request. The monitor must stop now,
        # not after each idle HTTP/1.1 reader eventually reaches its timeout.
        self.app.begin_close()
        super().shutdown()

    def server_close(self):
        self.app.begin_close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version="HPR Studio"
    sys_version=""
    protocol_version="HTTP/1.1"

    def handle_one_request(self):
        # Keep the idle wait short without limiting a large active response.
        if self.server.app.stop.is_set():
            self.close_connection=True
            return
        self.connection.settimeout(1)
        super().handle_one_request()

    def parse_request(self):
        self.connection.settimeout(9)
        return super().parse_request()

    def log_message(self,*args):
        # Do not write the session capability or filesystem paths to request logs.
        pass

    def headers_for(self,code,content,size,*,cache=False):
        self.send_response(code)
        self.send_header("Content-Type",content)
        self.send_header("Content-Length",str(size))
        if self.close_connection:
            self.send_header("Connection","close")
        self.send_header("Cache-Control","private, max-age=7200, immutable" if cache else "no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy",CONTENT_SECURITY)
        self.send_header("Permissions-Policy","camera=(), microphone=(), geolocation=()")

    def reply(self,result,code=200):
        raw=dump(result).encode("utf-8")
        compress=len(raw)>4096 and "gzip" in self.headers.get("Accept-Encoding","")
        if compress:
            raw=gzip.compress(raw,compresslevel=2)
        self.headers_for(code,"application/json; charset=utf-8",len(raw))
        if compress:
            self.send_header("Content-Encoding","gzip")
        self.end_headers()
        if self.command!="HEAD":
            self.wfile.write(raw)

    def route(self):
        s=self.server
        if s.app.stop.is_set():
            raise Busy("工作室正在关闭")
        url=urlsplit(self.path)
        if (self.headers.get_all("Host")!=[s.address] or url.scheme or url.netloc or
                not url.path.startswith(s.prefix) or self.headers.get("Origin",s.origin)!=s.origin or
                self.headers.get("Sec-Fetch-Site","none") not in ("none","same-origin")):
            raise PermissionError("会话已失效")
        return url.path[len(s.prefix):], url.query

    def sendfile(self,path,cache=True):
        suffix=path.suffix.lower()
        if suffix not in TYPES or not path.is_file() or path.resolve()!=path:
            raise FileNotFoundError
        with path.open("rb") as source:
            size=source.seek(0,2)
            header=self.headers.get("Range")
            try:
                start,end=parse_range(header,size) if header else (0,size-1)
            except ValueError:
                self.headers_for(416,"text/plain",0)
                self.send_header("Content-Range",f"bytes */{size}")
                self.end_headers()
                return
            self.headers_for(206 if header else 200,TYPES[suffix],end-start+1,cache=cache)
            if header:
                self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges","bytes")
            self.end_headers()
            if self.command=="HEAD":
                return
            source.seek(start)
            left=end-start+1
            while left:
                block=source.read(min(256*1024,left))
                if not block:
                    self.close_connection=True
                    return
                self.wfile.write(block)
                left-=len(block)

    def get_inner(self):
        endpoint,query=self.route()
        app=self.server.app
        if re.fullmatch(r"media/[A-Za-z0-9_-]{32}",endpoint):
            app.check()
            return self.sendfile(app.media.file(endpoint.split("/")[1]))
        if endpoint=="thumb":
            args={k:v[0] for k,v in parse_qs(query,strict_parsing=True,max_num_fields=9).items()}
            width=int(args.pop("width","480"))
            if width not in (128,224,320,480,640,720,960,1280,1600,1920,2048,2560,3840):
                raise ValueError("不支持的预览尺寸")
            if args.get("role")=="slot":
                raw=app.picker_image(args)
                self.headers_for(200,"image/png",len(raw),cache=bool(args.get("sha")))
                self.end_headers()
                if self.command!="HEAD":
                    self.wfile.write(raw)
                return
            file=app.poster(args,width,args.pop("role",""))
            # A dashboard SHA alone does not identify the installed font atlases or locale.
            return self.sendfile(file,cache=bool(args.get("sha")) and not file.name.startswith("dashboard-"))
        endpoint=endpoint or "index.html"
        if not re.fullmatch(r"(?:assets/)?[\w-]+\.[A-Za-z0-9]{2,5}",endpoint,re.ASCII):
            raise FileNotFoundError
        return self.sendfile(self.server.dist/endpoint,cache=endpoint.startswith("assets/"))

    def post_inner(self):
        endpoint,query=self.route()
        if endpoint!="api" or query or self.headers.get_all("Origin")!=[self.server.origin] or \
                self.headers.get_content_type()!="application/json" or \
                self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))!=1:
            raise PermissionError("无效的本机会话")
        length=int(self.headers.get("Content-Length","0"))
        # One locally rendered batch may contain every HUD panel and both
        # plates. Other RPCs (including saving a design) keep the 4 MiB limit.
        if not 0<length<=16*1024*1024:
            raise ValueError("请求大小超出范围")
        data=json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data,dict) or not isinstance(data.get("action"),str):
            raise ValueError("请求类型不正确")
        if length>4*1024*1024:
            fields=data.get("data")
            if not (isinstance(fields,dict) and isinstance(fields.get("items"),list)
                    and (data["action"]=="stage" or
                         data["action"]=="sharing" and fields.get("op")=="stage")):
                raise ValueError("请求大小超出范围")
        if self.server.app.stop.is_set():
            raise Busy("工作室正在关闭")
        response=self.server.app.action(data["action"],data.get("data",{}))
        self.reply({"ok":True,"value":response})

    def safe(self,handler):
        try:
            handler()
        except (TimeoutError,ConnectionError):
            self.close_connection=True
        except Exception as exc:
            self.close_connection=True
            code=403 if isinstance(exc,PermissionError) else 404 if isinstance(exc,FileNotFoundError) else \
                 409 if isinstance(exc,(Conflict,Busy)) else 400
            if not isinstance(exc,(OSError,ValueError,KeyError,Conflict,Busy)):
                logging.exception("Local service error")
            try:
                self.reply(dict(ok=False,error=explain(exc),conflict=code==409),code)
            except OSError:
                pass

    def do_GET(self):
        self.safe(self.get_inner)

    do_HEAD=do_GET

    def do_POST(self):
        self.safe(self.post_inner)


def main():
    root=Path.cwd().resolve()
    logging.basicConfig(stream=sys.stderr,level=logging.WARNING,format="%(levelname)s %(message)s")
    dist=root/"web"/"dist"
    if not (dist/"index.html").is_file():
        raise FileNotFoundError("缺少 web/dist/index.html，请将软件解压到完整目录")
    app=Studio(root)
    with Server(app,dist) as server:
        app.start()
        def on_close():
            try:
                while sys.stdin.buffer.read(1):
                    pass
            finally:
                server.shutdown()
        threading.Thread(target=on_close,name="window",daemon=True).start()
        print(server.url, flush=True)
        try:
            server.serve_forever(poll_interval=.16)
        finally:
            server.server_close()
            app.close()


if __name__=="__main__":
    main()

