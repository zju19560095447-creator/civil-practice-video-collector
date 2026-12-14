"""本地任务归档、去重和只读导出。"""
from contextlib import contextmanager
from datetime import datetime
import csv
import io
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qs, urlencode

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
NAMES = {"dy":"抖音", "xhs":"小红书", "ks":"快手", "bili":"哔哩哔哩"}
KEYS = ["新时代文明实践中心", "新时代文明实践", "文明实践站", "爱心食堂", "文化下乡"]
SEARCH = {
    "dy":"https://www.douyin.com/search/{}?type=video",
    "xhs":"https://www.xiaohongshu.com/search_result?keyword={}&source=web_search_result_notes",
    "ks":"https://www.kuaishou.com/search/video?searchKey={}",
    "bili":"https://search.bilibili.com/video?keyword={}",
}
LINK = {
    "dy":"https://www.douyin.com/video/",
    "xhs":"https://www.xiaohongshu.com/explore/",
    "ks":"https://www.kuaishou.com/short-video/",
    "bili":"https://www.bilibili.com/video/",
}
VALID = {"dy":r"\d{10,24}", "xhs":r"[a-fA-F0-9]{24}", "ks":r"[\w-]{6,48}", "bili":r"(?:BV[A-Za-z0-9]{10}|av\d+)"}

def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")

def search_url(p,k):
    return SEARCH[p].format(quote(k,safe=""))

def entry(p, vid, url):
    """只保留来自笔记页面链接本身的必要公开跳转参数。"""
    base = LINK[p] + vid
    if p == "xhs":
        u = urlparse(url)
        if u.hostname in ("www.xiaohongshu.com","xiaohongshu.com") and u.path.rstrip("/").endswith("/"+vid):
            values = parse_qs(u.query)
            params = {k:values[k][0] for k in ("xsec_token","xsec_source") if k in values}
            if params:
                return base+"?"+urlencode(params)
    return base

def parse_links(raw):
    roots={"dy":r"(?:www\.)?douyin\.com/video/(\d{10,24})",
           "xhs":r"(?:www\.)?xiaohongshu\.com/(?:explore|search_result|discovery/item)/([0-9a-fA-F]{24})",
           "ks":r"(?:www\.)?kuaishou\.com/(?:short-video|photo|fw/photo)/([A-Za-z0-9_-]{6,48})",
           "bili":r"(?:www\.)?bilibili\.com/video/(BV[A-Za-z0-9]{10}|av\d+)"}
    found={}
    for i,line in enumerate(raw.splitlines(),1):
        if not line.strip():continue
        url=line.strip()
        for p,pat in roots.items():
            m=re.fullmatch(r"https?://"+pat+r"/?(?:[?#][^\s]*)?",url)
            if m:
                vid=m[1]
                found[(p,vid)]=entry(p,vid,url)
                break
        else:
            raise ValueError(f"第 {i} 行不是可识别的详情页网址。请用浏览器打开作品后复制完整网址，每行一条。")
    if len(found)>500:raise ValueError("一次最多补采 500 个链接。")
    return found

def settings(obj):
    manual=parse_links(obj.get("links",""))
    p = list(dict.fromkeys(x for x in obj.get("platforms",[]) if x in NAMES))
    raw = obj.get("keywords","")
    if isinstance(raw,list):
        raw = "\n".join(raw)
    k = list(dict.fromkeys(t.strip() for t in re.split(r"[\n,，;；、]+",raw) if t.strip()))
    if manual:
        p=list(dict.fromkeys(t[0] for t in manual))
        k=["链接补采"]
    if not p or not k:
        raise ValueError("请至少选择一个平台并填写一个关键词。")
    if len(k)>100 or any(len(t)>80 or t in (".","..") for t in k):
        raise ValueError("一次最多 100 个关键词，每个不超过 80 字，请去掉单独的点号。")
    out = dict(platforms=p,keywords=k)
    for key,default,lo,hi in (("limit",20,1,500),("scrolls",12,0,100),("comments",0,0,100),("delay",3,2,30)):
        n = int(obj.get(key,default))
        if not lo <= n <= hi:
            raise ValueError("请检查采集数量、滚动次数和间隔。")
        out[key]=n
    out["match"] = bool(obj.get("match",False))
    out["detail"] = bool(manual or obj.get("detail",False))
    out["manual"] = bool(manual)
    out["browser"] = obj.get("browser","auto")
    if out["browser"] not in ("auto","chrome","msedge","chromium"):
        raise ValueError("浏览器选项无效。")
    return out

@contextmanager
def db():
    DATA.mkdir(exist_ok=True,parents=True)
    c=sqlite3.connect(DATA/"records.sqlite3",timeout=12)
    c.row_factory=sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()

def init():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS runs (run INTEGER PRIMARY KEY, created TEXT, config TEXT, state TEXT);
        CREATE TABLE IF NOT EXISTS jobs (run INTEGER, platform TEXT, keyword TEXT, state TEXT DEFAULT 'pending',
            note TEXT DEFAULT '', PRIMARY KEY(run,platform,keyword));
        CREATE TABLE IF NOT EXISTS videos (run INTEGER, platform TEXT, vid TEXT, url TEXT, access TEXT,
            title TEXT, author TEXT, author_url TEXT, published TEXT, likes TEXT, shown TEXT, collected TEXT,
            stage TEXT, PRIMARY KEY(run,platform,vid));
        CREATE TABLE IF NOT EXISTS matches (run INTEGER, platform TEXT, vid TEXT, keyword TEXT,
            PRIMARY KEY(run,platform,vid,keyword));
        CREATE TABLE IF NOT EXISTS replies (run INTEGER, platform TEXT, vid TEXT, code TEXT, message TEXT,
            posted TEXT, likes TEXT, collected TEXT, PRIMARY KEY(run,platform,vid,code));
        """)
        c.execute("UPDATE runs SET state='已中断' WHERE state='运行中'")

def new_run(config,links=""):
    with db() as c:
        rid=c.execute("INSERT INTO runs(created,config,state) VALUES(?,?,'运行中')",
                  (now(),json.dumps(config,ensure_ascii=False))).lastrowid
        c.executemany("INSERT INTO jobs(run,platform,keyword) VALUES(?,?,?)",
                  [(rid,p,k) for p in config["platforms"] for k in config["keywords"]])
        if config.get("manual"):
            for (p,vid),url in parse_links(links).items():
                add(c,rid,p,"链接补采",dict(id=vid,href=url))
            c.execute("UPDATE jobs SET state='done',note='由用户提供详情页' WHERE run=?",(rid,))
    return rid

def clean(s,n=500):
    return re.sub(r"[\x00-\x08\x0b-\x1f]","",str(s or "")).strip()[:n]

def add(c,run,p,k,d,strict=False):
    vid=clean(d.get("id"))
    if not re.fullmatch(VALID[p],vid,re.ASCII):
        return False
    title=clean(d.get("title"),1800)
    if strict and re.sub(r"\s","",k).casefold() not in re.sub(r"\s","",title).casefold():
        return False
    a=clean(d.get("authorUrl"))
    if not re.fullmatch(r"https://(?:www\.(?:douyin\.com/user|xiaohongshu\.com/user/profile|kuaishou\.com/profile)|space\.bilibili\.com)/[\w.-]+/?",a):
        a=""
    link=LINK[p]+vid
    c.execute("""INSERT INTO videos VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'仅列表')
      ON CONFLICT(run,platform,vid) DO UPDATE SET
      title=CASE WHEN length(excluded.title)>length(title) THEN excluded.title ELSE title END,
      author=coalesce(nullif(excluded.author,''),author),author_url=coalesce(nullif(excluded.author_url,''),author_url),
      published=coalesce(nullif(excluded.published,''),published),likes=coalesce(nullif(excluded.likes,''),likes),
      shown=coalesce(nullif(excluded.shown,''),shown),
      access=CASE WHEN excluded.access!=url THEN excluded.access ELSE access END""",
      (run,p,vid,link,entry(p,vid,d.get("href","")),title,clean(d.get("author"),100),a,
       clean(d.get("published"),70),clean(d.get("likes"),30),clean(d.get("shown"),30),now()))
    return bool(c.execute("INSERT OR IGNORE INTO matches VALUES(?,?,?,?)",(run,p,vid,k)).rowcount)

def relevant(title):
    if "文明实践中心" in title: return "提及中心"
    if "文明实践站" in title: return "提及站"
    if "文明实践所" in title: return "提及所"
    if "文明实践" in title: return "提及文明实践"
    return "待核实"

def rows(c,run):
    return c.execute("""SELECT v.*, (SELECT group_concat(keyword,'、') FROM matches m
          WHERE m.run=v.run AND m.platform=v.platform AND m.vid=v.vid) AS keywords,
          (SELECT count(*) FROM replies r WHERE r.run=v.run AND r.platform=v.platform AND r.vid=v.vid) AS nc
          FROM videos v WHERE v.run=? ORDER BY v.rowid""",(run,)).fetchall()

def jobs(c,rid):
    return c.execute("""SELECT j.*,(SELECT count(*) FROM matches m WHERE m.run=j.run AND
       m.keyword=j.keyword AND m.platform=j.platform) AS n FROM jobs j WHERE run=? ORDER BY j.rowid""",(rid,)).fetchall()

def tables(run):
    v=[["视频编号","平台","发布者","标题或文案","视频链接","命中关键词","文案关联","发布时间（原页）","获赞（原页）",
        "评论数（原页）","采到评论数","作者主页","详情状态","首次采集时间","平台作品 ID"]]
    r=[["视频编号","平台","视频发布者","评论内容","评论时间（原页）","评论获赞","视频链接","采集时间"]]
    j=[["平台","关键词","匹配视频数","任务状态","结束原因","检索链接","任务开始时间","每词上限","滚动上限","每条评论上限","精确匹配"]]
    with db() as c:
        c.execute("BEGIN")
        config=c.execute("SELECT * FROM runs WHERE run=?",(run,)).fetchone()
        if not config: raise ValueError("请先创建任务。")
        cfg=json.loads(config["config"])
        for x in rows(c,run):
            v.append([x["platform"]+"-"+x["vid"],NAMES[x["platform"]],x["author"],x["title"],x["url"],
                      x["keywords"],relevant(x["title"]),x["published"],x["likes"],x["shown"],x["nc"],
                      x["author_url"],x["stage"],x["collected"],x["vid"]])
        for x in c.execute("""SELECT r.*,v.author,v.url FROM replies r JOIN videos v USING(run,platform,vid)
                WHERE run=? ORDER BY v.rowid,r.rowid""",(run,)):
            r.append([x["platform"]+"-"+x["vid"],NAMES[x["platform"]],x["author"],x["message"],x["posted"],x["likes"],x["url"],x["collected"]])
        for x in jobs(c,run):
            manual=cfg.get("manual")
            j.append([NAMES[x["platform"]],x["keyword"],x["n"],"已导入" if manual else {"done":"已检索","skip":"已跳过","pending":"未完成"}[x["state"]],
                      x["note"],"" if manual else search_url(x["platform"],x["keyword"]),config["created"],"" if manual else cfg["limit"],"" if manual else cfg["scrolls"],cfg["comments"],
                      "" if manual else ("是" if cfg["match"] else "否")])
    return {"视频":v,"评论":r,"检索记录":j}

def export(run,fmt):
    buf=io.BytesIO()
    groups=tables(run)
    if fmt=="zip":
        with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for name,tab in groups.items():
                f=io.StringIO(newline="")
                w=csv.writer(f)
                for line in tab:
                    w.writerow([("'"+s if isinstance(s,str) and re.match(r"^\s*[=+@-]",s) else s) for s in line])
                z.writestr(name+".csv",f.getvalue().encode("utf-8-sig"))
    elif fmt=="xlsx":
        import xlsxwriter
        with xlsxwriter.Workbook(buf,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
            head=book.add_format({"bg_color":"#154946","font_color":"white","bold":True,"valign":"vcenter","align":"center"})
            common={"text_wrap":True,"valign":"vcenter","font_size":10}
            form=[book.add_format({**common,"bg_color":c}) for c in ("#F1F7F6","#FFFFFF")]
            link=[book.add_format({**common,"bg_color":c,"font_color":"#006DA5","underline":1}) for c in ("#F1F7F6","#FFFFFF")]
            widths=[[31,13,24,58,41,27,18,25,18,19,17,38,24,30,29],[31,13,24,58,23,17,40,30],[14,30,18,16,38,48,30,14,14,19,16]]
            for idx,(name,tab) in enumerate(groups.items()):
                sh=book.add_worksheet(name)
                sh.freeze_panes(1,2)
                sh.hide_gridlines(2)
                sh.set_landscape()
                sh.fit_to_pages(1,0)
                sh.repeat_rows(0)
                for col,width in enumerate(widths[idx]): sh.set_column(col,col,width)
                sh.write_row(0,0,tab[0],head)
                sh.set_row(0,27)
                links=0
                for i,line in enumerate(tab[1:],1):
                    h=2
                    for col,s in enumerate(line):
                        if isinstance(s,str) and tab[0][col] in ("视频链接","检索链接","作者主页") and s.startswith("https://") and len(s)<2000 and links<65530:
                            sh.write_url(i,col,s,link[i%2],s)
                            links+=1
                        else:
                            sh.write(i,col,s,form[i%2])
                        h=max(h,sum(1+sum(1.85 if ord(t)>255 else 1 for t in p)//(widths[idx][col]-2) for p in str(s).splitlines()))
                    sh.set_row(i,min(395,16*h+6))
                sh.autofilter(0,0,max(1,len(tab)-1),len(tab[0])-1)
    else:
        raise ValueError("未知导出格式。")
    return buf.getvalue()
