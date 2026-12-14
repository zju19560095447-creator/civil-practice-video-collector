"""运行 python main.py 后在本机操作。加 --no-open 可禁止自动弹出控制页。"""
import argparse
import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs

import archive_db as store
from archive_db import BASE, db, NAMES
from engine import Engine

engine=Engine()
token=secrets.token_urlsafe(24)

def view(rid):
    info=engine.status()
    with db() as c:
        c.execute("BEGIN")
        runs=[dict(r) for r in c.execute("SELECT run,state,created FROM runs ORDER BY run DESC")]
        if not rid and runs:rid=runs[0]["run"]
        r=c.execute("SELECT * FROM runs WHERE run=?",(rid,)).fetchone()
        if not r:return {**info,"runs":[],"id":0,"jobs":[],"videos":[],"count":0,"nc":0,"covered":0}
        tasks=[{**dict(j),"platform":NAMES[j["platform"]]} for j in store.jobs(c,rid)]
        n=c.execute("SELECT count(*) FROM videos WHERE run=?",(rid,)).fetchone()[0]
        nc,covered=c.execute("SELECT count(*),count(distinct platform||vid) FROM replies WHERE run=?",(rid,)).fetchone()
        vids=[]
        for v in c.execute("""SELECT v.platform,v.vid,v.title,v.author,v.url,v.stage,
              (SELECT count(*) FROM replies rc WHERE rc.run=v.run AND rc.platform=v.platform AND rc.vid=v.vid) AS nc
              FROM videos v WHERE v.run=? ORDER BY v.rowid DESC LIMIT 60""",(rid,)):
            vids.append({**dict(v),"platform":NAMES[v["platform"]],"relevance":store.relevant(v["title"])})
    return {**info,"runs":runs,"id":rid,"jobs":tasks,"videos":vids,"count":n,"nc":nc,
             "covered":covered,"config":json.loads(r["config"]),"state":r["state"]}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,content,ctype="application/json; charset=utf-8",status=200,name=None):
        if not isinstance(content,bytes):content=json.dumps(content,ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(content)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        if name:self.send_header("Content-Disposition",'attachment; filename="'+name+'"')
        self.end_headers()
        self.wfile.write(content)

    def handle_action(self,post):
        addr="127.0.0.1:"+str(self.server.server_port)
        if self.headers.get("Host")!=addr or self.headers.get("Origin","http://"+addr)!="http://"+addr:
            return self.send({"error":"仅限本机访问"},status=403)
        u=urlsplit(self.path)
        if not post and u.path in ("/","/ui.js"):
            file,typ=("index.html","text/html") if u.path=="/" else ("ui.js","text/javascript")
            return self.send((BASE/file).read_bytes(),typ+"; charset=utf-8")
        if not secrets.compare_digest(self.headers.get("X-Local-Key",""),token):
            return self.send({"error":"请重新打开启动窗口给出的完整链接。"},status=403)
        q=parse_qs(u.query)
        try:
            rid=int(q.get("run",[0])[0])
            if post and u.path=="/action":
                length=int(self.headers.get("Content-Length",0))
                if length<1 or length>100000:raise ValueError("请求长度无效。")
                data=json.loads(self.rfile.read(length))
                if data.get("cmd")=="exit":
                    if engine.active:raise ValueError("请先停止采集，再退出程序。")
                    self.send({"ok":True})
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                    return
                return self.send({"id":engine.command(data.get("cmd"),data)})
            if not post and u.path=="/status":
                return self.send(view(rid))
            if not post and u.path in ("/xlsx","/zip"):
                fmt=u.path[1:]
                mime="application/zip" if fmt=="zip" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                return self.send(store.export(rid,fmt),mime,name=f"videos-{rid}.{fmt}")
            return self.send({},status=404)
        except (ValueError,TypeError,KeyError) as e:
            return self.send({"error":str(e)},status=400)
        except (BrokenPipeError,ConnectionResetError):return
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self.send({"error":"读取或保存失败，详见启动窗口。"+type(e).__name__},status=500)
    def do_GET(self):self.handle_action(False)
    def do_POST(self):self.handle_action(True)

def main():
    args=argparse.ArgumentParser(description="文明实践短视频采集")
    args.add_argument("--no-open",action="store_true",help="仅显示本地操作页地址")
    args=args.parse_args()
    try:
        import playwright.sync_api, xlsxwriter
    except ImportError:
        sys.exit("缺少依赖，请先在程序目录运行 python -m pip install -r requirements.txt")
    store.init()
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as srv:
        url=f"http://127.0.0.1:{srv.server_port}/#{token}"
        print("\n短视频采集程序已启动。请在本机浏览器打开以下完整地址，保留本窗口。\n"+url+"\n",flush=True)
        if not args.no_open:
            threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
        try:srv.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            engine.halt.set()
            if engine.worker:engine.worker.join(30)

if __name__=="__main__":main()
