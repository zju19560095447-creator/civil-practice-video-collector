"""采集引擎。一个任务只使用一个独立的可见浏览器窗口。"""
from collections import deque
from datetime import datetime
from hashlib import sha256
from threading import Thread, Event, Lock
from time import monotonic
import json
import re
from urllib.parse import urlparse, parse_qs, unquote
import archive_db as store
from archive_db import BASE, NAMES, db, clean, now, search_url

SCRIPT = (BASE/"extract.js").read_text(encoding="utf-8")
HOSTS = {"dy":"douyin.com","xhs":"xiaohongshu.com","ks":"kuaishou.com","bili":"bilibili.com"}

class Stop(Exception): pass
class Skip(Exception): pass

def browser_context(pw,which="auto",headless=False,profile=None):
    choices=[which] if which!="auto" else ["chrome","msedge","chromium"]
    for channel in choices:
        try:
            opt={"channel":channel} if channel!="chromium" else {}
            return pw.chromium.launch_persistent_context(str(profile or store.DATA/"browser"),headless=headless,
                      viewport={"width":1360,"height":860},locale="zh-CN",**opt)
        except Exception as e:
            if "SingletonLock" in str(e) or "ProcessSingleton" in str(e):
                raise RuntimeError("采集浏览器已经打开。请关闭上次的采集窗口再继续。") from None
    raise RuntimeError("浏览器启动失败。请检查是否安装 Chrome 或 Edge，或在程序目录运行 python -m playwright install chromium。")

class Engine:
    def __init__(self):
        self.lock=Lock()
        self.halt=Event()
        self.hold=Event()
        self.omit=Event()
        self.loglines=deque(maxlen=120)
        self.active=False
        self.label="等待开始"
        self.reason=""
        self.rid=0
        self.worker=None

    def note(self,s):
        with self.lock:
            self.loglines.appendleft(datetime.now().strftime("%H:%M:%S")+"  "+s)

    def status(self):
        with self.lock:
            return dict(active=self.active,paused=self.hold.is_set(),reason=self.reason,label=self.label,
                        current=self.rid,logs=list(self.loglines)[:30],stopping=self.halt.is_set() and self.active)

    def command(self,cmd,args):
        with self.lock:
            if cmd in ("start","restore"):
                if self.active: raise ValueError("已有任务在运行。")
                if cmd=="start":
                    cfg=store.settings(args)
                    rid=store.new_run(cfg,args.get("links",""))
                else:
                    rid=int(args["run"])
                    with db() as c:
                        row=c.execute("SELECT * FROM runs WHERE run=?",(rid,)).fetchone()
                        if not row: raise ValueError("找不到该任务。")
                        cfg=json.loads(row["config"])
                        c.execute("UPDATE runs SET state='运行中' WHERE run=?",(rid,))
                        c.execute("UPDATE jobs SET state='pending',note='' WHERE run=? AND state='skip'",(rid,))
                        c.execute("UPDATE videos SET stage='仅列表' WHERE run=? AND stage IN ('详情跳过','详情异常','未读到评论','未读到详情')",(rid,))
                self.rid=rid
                self.cfg=cfg
                self.bypassed=set()
                self.p=""
                self.loglines.clear()
                self.halt.clear()
                self.hold.clear()
                self.omit.clear()
                self.active=True
                self.reason=""
                self.label="正在打开采集浏览器"
                self.worker=Thread(target=self.run,daemon=True)
                self.worker.start()
                return rid
            if not self.active: raise ValueError("当前没有运行中的任务。")
            if cmd=="stop":
                self.halt.set()
                self.hold.clear()
            elif cmd=="pause":
                if not self.hold.is_set():
                    self.reason="已手动暂停。处理完浏览器中的提示后可继续。"
                    self.hold.set()
            elif cmd=="resume":
                self.reason=""
                self.hold.clear()
            elif cmd in ("skip","skipSite"):
                if cmd=="skipSite" and self.p:self.bypassed.add(self.p)
                self.omit.set()
                self.hold.clear()
            else: raise ValueError("操作无效。")
        return self.rid

    def check(self):
        while self.hold.is_set() and not self.halt.wait(.25):
            pass
        if self.halt.is_set(): raise Stop()
        if self.omit.is_set():
            self.omit.clear()
            raise Skip()

    def delay(self,secs=None):
        end=monotonic()+(secs if secs is not None else self.cfg["delay"])
        while monotonic()<end:
            self.check()
            self.halt.wait(min(.24,max(0,end-monotonic())))
        self.check()

    def ask(self,reason):
        with self.lock:
            self.reason=reason
            self.hold.set()
        self.note(reason)
        self.check()
        self.delay(.7)

    def read(self,action,**params):
        self.check()
        if self.page.is_closed(): raise Stop()
        hostname=urlparse(self.page.url).hostname or ""
        if hostname!=HOSTS[self.p] and not hostname.endswith("."+HOSTS[self.p]):
            return {"gate":"页面未停留在目标平台，请返回搜索结果或跳过。"}
        return self.page.evaluate(SCRIPT,dict(p=self.p,action=action,**params)) or {}

    def open_url(self,url):
        from playwright.sync_api import Error,TimeoutError
        while True:
            self.check()
            try:
                self.page.goto(url,wait_until="domcontentloaded",timeout=25000)
                break
            except TimeoutError:
                if self.page.url.startswith("https://"):break
            except Error:
                if self.page.is_closed():raise Stop()
            self.ask("页面打开失败。请检查网络，点继续重试，或跳过这一项。")
        self.delay(self.cfg["delay"])

    def ready(self):
        while True:
            probe=self.read("probe")
            if not probe.get("gate"):return probe
            self.ask(probe["gate"]+"。处理完请点继续，也可以跳过。")

    def search_page_ok(self,k):
        u=urlparse(self.page.url)
        if self.p=="dy":
            return u.path.startswith("/search/") and unquote(u.path[8:]).rstrip("/")==k.rstrip("/") and "modal_id" not in parse_qs(u.query)
        params=parse_qs(u.query)
        if self.p=="bili":
            return u.hostname=="search.bilibili.com" and params.get("keyword")==[k]
        if self.p=="ks":
            return u.path.startswith("/search") and params.get("searchKey")==[k] and "photoId" not in params
        return u.path.rstrip("/")=="/search_result" and params.get("keyword")==[k]

    def save_cards(self,k,items):
        p=self.p
        with db() as c:
            total=c.execute("SELECT count(*) FROM matches WHERE run=? AND platform=? AND keyword=?",
                            (self.rid,p,k)).fetchone()[0]
            for row in items:
                if total>=self.cfg["limit"]:break
                if store.add(c,self.rid,p,k,row,self.cfg["match"]):total+=1
        return total

    def ks_cover(self,k,skip):
        # 仅处理渲染了封面但没有链接的卡片。若地址没有作品 ID，不拼造地址。
        old=self.page.url
        before=self.page.context.pages[:]
        found=self.read("list",mode="open",skip=skip).get("covers",[])
        if not found:return False
        d=found[0]
        skip.append(d["key"])
        self.delay()
        popups=[x for x in self.page.context.pages if x not in before and x.url.startswith("https://www.kuaishou.com/short-video/")]
        page=popups[0] if popups else self.page
        check=page.evaluate(SCRIPT,dict(p=self.p,action="probe"))
        if check.get("gate"):
            self.ask(check["gate"]+"。请处理后继续，或跳过该关键词。")
        if check.get("id"):
            self.save_cards(k,[{**d,"id":check["id"],"href":page.url}])
        if popups:page.close()
        elif self.page.url!=old:
            self.page.go_back(wait_until="domcontentloaded",timeout=18000)
        else:self.page.keyboard.press("Escape")
        self.delay(1.2)
        return bool(check.get("id"))

    def search(self,k):
        if self.p in self.bypassed:raise Skip()
        self.open_url(search_url(self.p,k))
        self.ready()
        filtered=False
        def choose():
            if self.p!="xhs":return False
            selected=self.read("videoTab")
            if not selected:
                self.delay()
                selected=self.read("videoTab",mode="check")
            return selected is True
        filtered=choose()
        dry=0
        skipped=[]
        seen=set()
        n=self.save_cards(k,[])
        step=0
        while True:
            self.check()
            if n>=self.cfg["limit"]:return "达到每词上限"
            probe=self.ready()
            if not self.search_page_ok(k):
                self.ask(f"未停留在「{k}」搜索页。请在采集窗口返回相应搜索结果后继续，或跳过。")
                filtered=choose()
                continue
            result=self.read("list",filtered=filtered)
            items=result.get("data",[])
            if not items and not seen and step==0:
                for _ in range(3):
                    if probe.get("none"):return "平台显示无结果"
                    self.delay(1.4)
                    probe=self.ready()
                    result=self.read("list",filtered=filtered)
                    items=result.get("data",[])
                    if items or result.get("covers"):break
                if not items and not result.get("covers"):
                    self.ask(("需要先登录" if probe.get("login") else "没有识别到视频卡片")+
                      "。请检查登录、网络和视频分类，必要时在当前页重新搜索。也可跳过该关键词。")
                    filtered=choose()
                    continue
            if not self.search_page_ok(k) or result.get("gate"):continue
            before=len(seen)
            seen.update(d["id"] for d in items)
            n=self.save_cards(k,items)
            if self.p=="ks" and result.get("covers") and not items:
                for _ in range(min(24,self.cfg["limit"]-n)):
                    if not self.ks_cover(k,skipped):break
                    n=self.save_cards(k,[])
                if not n and not seen:
                    self.ask("快手未提供可识别的视频地址。请检查页面后继续，或跳过该词。")
                    continue
            self.note(f"{self.label}　已匹配 {n} 条，滚动 {step} 次")
            if n>=self.cfg["limit"]:return "达到每词上限"
            if step>=self.cfg["scrolls"]:return "达到滚动上限"
            dry=dry+1 if len(seen)==before and not result.get("covers") else 0
            if dry>=3:return "连续三次未出现新视频"
            self.read("scroll",mode="list")
            step+=1
            self.delay()

    def stage(self,vid,stage):
        with db() as c:
            c.execute("UPDATE videos SET stage=? WHERE run=? AND platform=? AND vid=?",(stage,self.rid,self.p,vid))

    def detail(self,v):
        p=self.p
        if p in self.bypassed:raise Skip()
        vid=v["vid"]
        self.open_url(v["access"])
        probe=self.ready()
        for _ in range(3):
            d=self.read("detail")
            if d.get("id")==vid and (d.get("author") or d.get("title")): break
            self.delay(1.1)
            probe=self.ready()
        while d.get("id")!=vid or d.get("gate") or (probe.get("login") and not d.get("author") and not d.get("title")):
            self.ask("作品未打开或已跳转。请检查登录和作品是否可见，返回原帖后继续，或跳过。")
            probe=self.ready()
            d=self.read("detail")
        # 详情补空，不将推荐区的昵称覆盖已有作者。
        with db() as c:
            meta={**d,"href":v["access"]}
            for field,newkey in (("author","author"),("author_url","authorUrl"),("title","title")):
                if v[field]:meta[newkey]=v[field]
            if not re.match(r"^\d{4}",meta.get("published","")) and v["published"]:meta["published"]=v["published"]
            if v["likes"] and not d.get("likes"):meta["likes"]=v["likes"]
            k=c.execute("SELECT keyword FROM matches WHERE run=? AND platform=? AND vid=? LIMIT 1",
                 (self.rid,p,vid)).fetchone()[0]
            store.add(c,self.rid,p,k,meta)
        limit=self.cfg["comments"]
        if not limit:
            return "已读详情" if d.get("author") or d.get("title") else "未读到详情"
        if probe.get("empty"):return "页面提示无评论"
        self.read("commentOpen")
        self.delay(1.6)
        dry=0
        total=0
        for _ in range(min(38,9+limit//3)):
            probe=self.ready()
            if probe.get("id")!=vid:
                self.ask("页面已切换，为避免评论错配，请切回原视频再继续，或跳过。")
                continue
            result=self.read("comments")
            if result.get("gate"):
                self.ask(result["gate"]+"，请处理后继续或跳过。")
                continue
            if self.read("probe").get("id")!=vid:continue
            prev=total
            with db() as c:
                total=c.execute("SELECT count(*) FROM replies WHERE run=? AND platform=? AND vid=?",
                                (self.rid,p,vid)).fetchone()[0]
                for msg in result.get("list",[]):
                    if total>=limit:break
                    s=clean(msg.get("message"),3000)
                    if not s:continue
                    # 同一作品的相同文本只留一份，不保存评论者昵称和主页。
                    code=sha256(s.encode("utf-8")).hexdigest()
                    total+=c.execute("INSERT OR IGNORE INTO replies VALUES(?,?,?,?,?,?,?,?)",
                        (self.rid,p,vid,code,s,clean(msg.get("posted"),50),clean(msg.get("likes"),20),now())).rowcount
            if total>=limit:return "达到评论上限"
            if probe.get("empty") and not total:return "页面提示无评论"
            dry=dry+1 if total==prev else 0
            if dry>=3:
                if not total and probe.get("login"):
                    self.ask("评论不可见，可能需要登录。可登录并展开评论后继续，或跳过。")
                    dry=0
                    continue
                break
            self.read("scroll",mode="comments")
            self.delay()
        return "已采部分评论" if total else "未读到评论"

    def collect(self):
        from playwright.sync_api import Error
        rid=self.rid
        with db() as c: jobs=store.jobs(c,rid)
        for i,job in enumerate(jobs,1):
            if job["state"]!="pending":continue
            self.p=p=job["platform"]
            k=job["keyword"]
            self.label=f"{i}/{len(jobs)}　{NAMES[p]}　{k}"
            self.note("开始检索　"+self.label)
            state="done"
            try:
                why=self.search(k)
            except Skip:state,why="skip","手动跳过"
            except Error as exc:
                if self.page.is_closed():raise Stop()
                state,why="skip","页面读取异常 "+type(exc).__name__
            self.note(why)
            with db() as c:
                c.execute("UPDATE jobs SET state=?,note=? WHERE run=? AND platform=? AND keyword=?",(state,why,rid,p,k))
        if not self.cfg["detail"] and not self.cfg["comments"]:return
        with db() as c:
            vs=[v for v in store.rows(c,rid) if v["stage"]=="仅列表"]
        for i,v in enumerate(vs,1):
            self.p=v["platform"]
            self.label=f"详情 {i}/{len(vs)}　{NAMES[self.p]}　"+(v["title"] or v["vid"])[:25]
            try:
                stage=self.detail(v)
            except Skip:stage="详情跳过"
            except Error:
                if self.page.is_closed():raise Stop()
                stage="详情异常"
            self.stage(v["vid"],stage)
            self.note(self.label+"　"+stage)

    def run(self):
        state="已完成"
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                ctx=browser_context(pw,self.cfg["browser"])
                try:
                    self.page=ctx.pages[0] if ctx.pages else ctx.new_page()
                    self.page.set_default_timeout(12000)
                    self.collect()
                    with db() as c:
                        skips=c.execute("SELECT count(*) FROM jobs WHERE run=? AND state='skip'",(self.rid,)).fetchone()[0]
                        unreads=c.execute("SELECT count(*) FROM videos WHERE run=? AND stage IN ('详情跳过','详情异常','未读到评论','未读到详情')",(self.rid,)).fetchone()[0]
                    if skips or unreads:state=f"已结束，{skips} 项跳过，{unreads} 条详情待查"
                finally:
                    try:ctx.close()
                    except Exception:pass
        except Stop:
            state="已停止，可续采"
        except Exception as exc:
            state="运行中断，可续采"
            self.note(str(exc)[:250] if isinstance(exc,(RuntimeError,ImportError)) else "异常 "+type(exc).__name__+"，请检查浏览器或本地数据目录。")
            import traceback
            traceback.print_exc()
        finally:
            with self.lock:
                self.label=state
                self.reason=""
                self.active=False
                self.hold.clear()
                with db() as c:c.execute("UPDATE runs SET state=? WHERE run=?",(state,self.rid))
            self.note(state+"。数据已保存在本机。")
