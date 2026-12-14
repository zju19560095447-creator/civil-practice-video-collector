/* 只读取浏览器渲染的页面。每个平台的定位规则都集中在此文件。 */
({p,action,mode,filtered,skip=[]}) => {
  const txt=n=>(n?.innerText||n?.textContent||'').trim().replace(/\s+/g,' ');
  const Q=(el,sel)=>Array.from(el.querySelectorAll(sel));
  const shown=el=>!!(el && el.getClientRects().length && getComputedStyle(el).visibility!=='hidden');
  const first=(el,list)=>{
    for(const s of list.split('|')){
      const n=Q(el,s).find(shown);
      if(n) return n;
    }
    return null;
  };
  const body=document.body;
  if(!body) return {};
  const bodyText=body.innerText||'';
  const cleanUrl=(s)=>{try{return new URL(s,location.href)}catch{return null}};
  const config={
    dy:{
      cards:'[data-e2e="search-card-item"],[data-e2e="search_video-item"],[data-e2e="video-card"],.video-card,li',
      user:'a[href*="/user/"]:not([href*="/user/self"])',
      nickname:'[data-e2e="video-author-name"]|[data-e2e="search-card-user-name"]|.author-name|.nickname',
      title:'[data-e2e="video-desc"]|[data-e2e="search-card-desc"]|[data-e2e="video-title"]|h1|.title|.desc',
      like:'[data-e2e="video-player-digg"]|[data-e2e="like-count"]|.like-count|.like',
      total:'[data-e2e="video-player-comment"]|[data-e2e="comment-count"]|.comment-count',
      item:'[data-e2e="comment-item"],.comment-item',
      content:'[data-e2e="comment-content"]|.comment-content|[class*="comment-content"]|[class*="CommentContent"]',
      stamp:'[data-e2e="comment-time"]|.comment-time|.date',vote:'[data-e2e="comment-like-count"]|.like-count'
    },
    xhs:{
      cards:'section.note-item,.note-item,.feeds-item',user:'a[href*="/user/profile/"]',
      nickname:'.author .name|.author-wrapper .name|.username|.name',
      title:'#detail-title|.note-content .title|.footer .title|.title|#detail-desc|.desc',
      like:'.like-wrapper .count|.like-wrapper|.like-count',total:'.comments-container .total|.chat-wrapper .count|.comment-count',
      item:'.comment-item,.parent-comment>.comment-inner-container',
      content:'.content .note-text|.content|.comment-content',stamp:'.date|.time',vote:'.like-wrapper .count|.like-count|.like .count'
    },
    ks:{
      cards:'.video-card,.video-card-container,.search-video-card,.video-card-outer,.short-video-card,[class*="videoCard"],[class*="video-card-item"]',
      user:'a[href*="/profile/"]',nickname:'.author-name|.video-info-user-name|.name|.user-name|.profile-user-name|.author|[class*="authorName"]',
      title:'.video-info-title|.video-card-title|.video-desc|.video-info-detail|.short-video-info-title|.caption|.title|.desc|[class*="videoTitle"]',
      like:'.like-count|.like-num|.like .count|.like|[class*="likeCount"]',
      total:'.comment-count|.comment-num|.comment-list-title|.comment .count',
      item:'.comment-item,.comment-list-item,.comment-container-item,[class*="commentItem"]',
      content:'.comment-item-content|.comment-content|.comment-text|.comment-list-item-content|.content|[class*="commentContent"]',
      stamp:'.comment-time|.time|.date|.sub-time',vote:'.like-count|.like-num|.like .count'
    },
    bili:{
      cards:'.bili-video-card,.video-item,.bili-video-card__wrap',user:'a[href*="space.bilibili.com/"]',
      nickname:'.bili-video-card__info--author|.up-name|.up-name__text',
      title:'.bili-video-card__info--tit|h1.video-title|h3|.title',
      like:'.video-like-info|.like-count',total:'#count|.total-reply|.reply-header .total-reply',
      item:'bili-comment-thread-renderer,.reply-item,.root-reply-container',
      content:'.reply-content|.reply-content-container|#content|#contents',stamp:'.reply-time|#pubdate',vote:'.reply-like span|#like #count'
    }
  }[p];
  function getId(href) {
    const u=cleanUrl(href);
    if(!u)return '';
    const host={dy:'douyin.com',ks:'kuaishou.com',xhs:'xiaohongshu.com',bili:'bilibili.com'}[p];
    if(!(u.hostname===host||u.hostname.endsWith('.'+host)))return '';
    const re={dy:/^\/video\/(\d{10,24})(?:\/|$)/,ks:/^\/(?:short-video|photo|fw\/photo)\/([\w-]{6,48})(?:\/|$)/,
      xhs:/^\/(?:explore|search_result|discovery\/item)\/([a-f0-9]{24})(?:\/|$)/i,
      bili:/^\/video\/(BV[A-Za-z0-9]{10}|av\d+)(?:\/|$)/}[p];
    return u.pathname.match(re)?.[1] || (p==='dy' ? u.searchParams.get('modal_id') : p==='ks'?u.searchParams.get('photoId'):'')||'';
  }
  function gate(){
    const visible=bodyText.slice(0,5000);
    const challenge=first(body,'iframe[src*="captcha"]|#captcha_container|.captcha-verify-container|[class*="captcha_verify"]');
    if(challenge || /请完成安全验证|拖动滑块|完成下方验证|请完成验证|请求过于频繁|访问过于频繁|访问频繁|操作过于频繁|当前网络存在风险|安全限制|环境存在风险|当前访问受限|请进行安全验证/.test(visible)||
       /安全验证|验证码_|访问验证/.test(document.title))return '需要安全验证或访问受限';
    if(/登录后查看搜索结果|登录后才能搜索|请先登录再搜索|登录后可查看搜索结果|登录后即可搜索|登录后查看更多评论|登录后查看全部评论|请登录后查看评论/.test(visible)) return '请在采集浏览器中登录或完成提示';
    if(/服务器出错.{0,5}请刷新重试|网络异常.{0,6}重试|页面暂时无法访问|请求被拒绝|当前页面无法访问|笔记暂时无法浏览|该内容暂时无法查看|该作品已删除|视频已失效|视频不见了|当前笔记暂时无法浏览|^\s*\{\s*"result":\s*2,/.test(visible))return '平台提示加载异常或内容不可用';
    return '';
  }
  const dateRE=/(?:\d{4}[-./年]\d{1,2}[-./月]\d{1,2}日?(?:\s+\d\d?:\d\d(?::\d\d)?)?|\d{1,2}[-月]\d{1,2}日?(?![\d-])|(?:今天|昨天|前天)(?:\s+\d\d?:\d\d)?|\d+\s*(?:秒|分钟|小时|天|周|个月|月|年)前|刚刚)/;
  const count=s=>s.replace(/,/g,'').match(/\d+(?:\.\d+)?[万亿wWkK]?\+?/)?.[0]||'';
  const read=(el,sel)=>txt(first(el,sel));
  const commentsRoot=()=>first(body,'[data-e2e="comment-list"]|.comments-container|.comment-list|.comment-area|.comment-container|bili-comments|#comment');
  if(action==='probe'){
    return {gate:gate(),id:getId(location.href),title:document.title,
      login:/扫码登录|手机号登录|验证码登录|扫码安全登录/.test(bodyText.slice(0,4000)),
      none:/没有找到相关|暂无搜索结果|未找到相关|换个关键词试试|没搜到相关/.test(bodyText),
      empty:/暂无评论|抢首评|还没有评论|成为第一个评论|还没有人评论|评论已关闭/.test(bodyText)};
  }
  if(action==='videoTab'){
    const tab=Q(body,'[role=tab],.channel,button,span,div,a').filter(el=>shown(el)&&el.children.length<=1&&txt(el)==='视频'&&el.getBoundingClientRect().top<360).sort((a,b)=>a.children.length-b.children.length)[0];
    if(!tab)return false;
    const selected=[tab,tab.parentElement].some(el=>el?.getAttribute('aria-selected')==='true'||/(^|[\s_-])(active|selected|checked)([\s_-]|$)/i.test(el?.className||''));
    if(!selected&&mode!=='check') tab.click();
    return selected;
  }
  if(action==='commentOpen'){
    if(commentsRoot()||first(body,config.item))return false;
    const btn=first(body,{dy:'[data-e2e="video-player-comment"]',xhs:'.interact-container .chat-wrapper',ks:'.short-video-detail .comment-btn|.video-detail .comment-btn|.comment-icon',bili:'#comment'}[p]);
    if(btn && p!=='bili'){btn.click();return true;}
    return false;
  }
  if(action==='scroll'){
    const target=mode==='comments'?(first(body,config.item)||commentsRoot()):first(body,config.cards);
    if(mode==='comments' && target && target.getBoundingClientRect().top>innerHeight*.85){
      target.scrollIntoView({block:'center'});return true;
    }
    let el=target?.parentElement;
    while(el && el!==body){
      if(el.scrollHeight>el.clientHeight+20 && /(auto|scroll|overlay)/.test(getComputedStyle(el).overflowY))break;
      el=el.parentElement;
    }
    if(!el||el===body)el=document.scrollingElement;
    const prev=el.scrollTop;
    el.scrollBy(0,Math.max(270,el.clientHeight*.83));
    return prev!==el.scrollTop;
  }
  function meta(root,detail,anchor){
    const insideComment=n=>n.closest(config.item+',.comments-container,.comment-list,.reply-list');
    const authorBlock=detail?first(root,{dy:'[data-e2e="user-info"]',xhs:'.author-wrapper|.author-container',ks:'.author-info|.profile-info',bili:'.up-info|.up-info-container'}[p]):null;
    const choices=Q(authorBlock||root,config.user).filter(n=>shown(n)&&!insideComment(n)&&(!detail||!n.closest('.recommend-list,.related-list,.recommend-container,.video-recommend')));
    const u=choices.find(n=>txt(n))||choices[0];
    const byName=first(authorBlock||root,config.nickname);
    let author=(u && read(u,config.nickname))||txt(u)||(byName&&!insideComment(byName)?txt(byName):'');
    author=author.replace(/^@/,'').replace(/认证徽章$/,'').replace(/\s*[·•]\s*(\d+.*前|\d{4}-.*|昨天.*)$/,'').trim();
    if(author.length>65 || /^(?:关注|粉丝|作者|登录|我的)$/.test(author))author='';
    let title=read(root,config.title);
    if(!title&&anchor)title=anchor.getAttribute('title')||anchor.querySelector('img[alt]')?.alt||'';
    if(!title&&anchor){
      const choices=(anchor.innerText||'').split('\n').map(x=>x.trim()).filter(x=>x!==author && !x.startsWith('@')&&!/^[\d.:万亿wW\s]+$/.test(x)&&x.length>3);
      title=choices.sort((a,b)=>b.length-a.length)[0]||'';
    }
    if(detail && (!title||p==='ks') && document.title.length>5 && /[-_]\s*(抖音|小红书|快手|哔哩哔哩)/.test(document.title)){
      const t=document.title.replace(/\s*[-_]\s*(抖音|小红书|快手|哔哩哔哩).*$/,'').trim();
      if(t.length>title.length && !/搜索|记录美好生活|发现真实/.test(t)) title=t;
    }
    const timeNode=first(root,'time|.publish-time|[data-e2e="video-publish-time"]|.bili-video-card__info--date|.video-publish-time|.pubdate|.publish-date|.date|.time');
    const dateNode=timeNode&&!insideComment(timeNode)?txt(timeNode):'';
    let date=(detail?(root.innerText||'').match(/发布时间[：: ]+\s*([^\n]{1,26})/)?.[1]:'')||dateNode||'';
    if(!date&&!detail)date=(root.innerText||'').split('\n').filter(x=>x.length<28).reverse().find(x=>dateRE.test(x))||'';
    const likeNode=first(root,config.like);
    const rawLikes=likeNode&&!insideComment(likeNode)?txt(likeNode):'';
    return {title,author,authorUrl:u?.href?.split(/[?#]/)[0]||'',published:date.match(dateRE)?.[0]||'',
      likes:rawLikes.length<22?count(rawLikes):'',shown:detail?count(read(root,config.total)):''};
  }
  if(action==='list'){
    const data=new Map(), covers=[];
    const links=Q(body,'a[href], [data-video-id], [data-aweme-id], [data-photo-id]');
    for(const a of links){
      if(!shown(a))continue;
      const href=a.href||'';
      const id=(href?getId(href):'')||(p==='ks'?a.dataset.photoId:p==='dy'?(a.dataset.awemeId||a.dataset.videoId):'');
      if(!id||href.includes('/note/'))continue;
      let card=a.closest(config.cards)||a;
      if(card===a){
        let par=a.parentElement;
        for(let n=0;par&&n<4;n++,par=par.parentElement){
          if(Q(par,'a[href]').some(t=>getId(t.href)&&getId(t.href)!==id))break;
          if(first(par,config.user)||first(par,config.title)){card=par;break;}
        }
      }
      const video=first(card,'video|.play-icon|.video-icon|[class*="play-icon"]|[class*="video-play"]|[aria-label="视频"]')||Q(card,'svg use').some(n=>/play|video/.test(n.getAttribute('href')||n.getAttribute('xlink:href')||''));
      if(p==='xhs'&&!filtered&&!video)continue;
      const d={id,href,...meta(card,false,a)};
      const old=data.get(id);
      if(!old)data.set(id,d);
      else for(const key in d)if(!old[key] && d[key])old[key]=d[key];
    }
    if(p==='ks'){
      for(const el of Q(body,config.cards).filter(shown)){
        if(Q(el,'a[href]').some(a=>getId(a.href))||el.dataset.photoId)continue;
        const cover=first(el,'.cover|.poster|.video-card-cover|.video-card-poster|.card-img|img:not([class*="avatar"])');
        if(!cover || cover.closest('button,a,[role=button]'))continue;
        const rect=cover.getBoundingClientRect();
        if(rect.width<100||rect.height<80)continue;
        const d=meta(el,false,cover),key=[d.title,d.author,cover.getAttribute('src')||''].join('-');
        if(skip.includes(key)||!d.title)continue;
        covers.push({key,...d});
        if(action==='list' && mode==='open'){
          cover.scrollIntoView({block:'center'});cover.click();break;
        }
      }
    }
    return {data:[...data.values()],covers,gate:gate()};
  }
  if(action==='detail'){
    const root=first(body,{dy:'[data-e2e="video-detail"]|.video-detail',xhs:'#noteContainer|.note-container|.note-detail-mask',ks:'.short-video-detail|.video-detail|.video-container-detail',bili:'#viewbox_report|.video-container-v1'}[p])||body;
    const d=meta(root,true,null);
    if(p==='bili'&&!d.author){const up=first(body,'.up-info .up-name|.up-info-container a[href*="space.bilibili"]');d.author=txt(up);d.authorUrl=up?.href?.split('?')[0]||'';}
    return {id:getId(location.href),...d,gate:gate(),video:!!first(body,'video|.video-player|#video-player|.xgplayer')};
  }
  if(action==='comments'){
    const list=[];
    function deep(root,sel){
      const out=Q(root,sel);
      for(const el of Q(root,'*'))if(el.shadowRoot)out.push(...deep(el.shadowRoot,sel));
      return out;
    }
    const items=p==='bili'?deep(first(body,'bili-comments')||body,config.item):Q(body,config.item);
    for(const el of items.filter(shown)){
      if(el.parentElement?.closest(config.item)&&p!=='xhs')continue;
      let msg=read(el,config.content),time=read(el,config.stamp),likes=read(el,config.vote);
      if(p==='bili'&&el.shadowRoot){
        const root=el.shadowRoot;
        msg=txt(deep(root,'bili-rich-text')[0]?.shadowRoot?.querySelector('#contents'))||txt(deep(root,'#content')[0]);
        time=txt(deep(root,'#pubdate')[0]);likes=txt(deep(root,'#like #count')[0]);
      }
      if(p==='dy'&&(!msg||!time)){
        const lines=el.innerText.split('\n').map(s=>s.trim()).filter(Boolean);
        const at=lines.findIndex(s=>dateRE.test(s)&&s.length<30);
        if(!time&&at>=0)time=lines[at];
        if(!msg&&at>1)msg=lines.slice(1,at).filter(s=>!/^(\.{2,}|作者|置顶|展开|回复|分享)$/.test(s)).join(' ');
      }
      if(!msg||msg.length>3000||/^(展开.*回复|登录|点赞|回复|分享)$/.test(msg))continue;
      list.push({message:msg,posted:time.match(dateRE)?.[0]||'',likes:count(likes)});
    }
    return {list,gate:gate()};
  }
  return {};
}
