from playwright.sync_api import sync_playwright
from urllib.parse import quote
import json, os, sys
from pathlib import Path

TMP = Path(os.environ.get("BENCHMARK_TMP") or (Path(__file__).resolve().parent.parent / "tmpdata"))
TMP.mkdir(parents=True, exist_ok=True)

UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
KEYWORDS=[
 "咕嘎小剧场","企鹅玩偶搞笑","玩偶配音短剧","玩具搞笑短剧",
 "毛绒玩偶剧场","咕嘎日常","企鹅娃娃搞笑视频","终末地 企鹅 搞笑",
 "手办搞笑短剧","玩偶剧情号","二次元玩偶短剧","咕嘎表情包短剧",
 "咕嘎搞笑动画","企鹅恐龙玩偶","玩偶对口型","咕嘎 短剧 热门",
]
CARD=r"""() => Array.from(document.querySelectorAll('.multi_view_class')).map(card=>{
  const n=card.querySelector('.h4'); if(!n) return null;
  const name=(n.innerText||'').trim();
  const t=(card.innerText||'').replace(/\n/g,' ');
  const f=t.match(/([\d.]+)万?粉丝/);
  const a=card.querySelector('a[href*="search/jump"]');
  const href=a?a.getAttribute('href'):'';
  const real=href?(new URL(href,location.origin)).searchParams.get('url'):'';
  const real2=real?decodeURIComponent(real):'';
  const uid=(real2.match(/user_id=(\d+)/)||[])[1]||'';
  return {name,fans:f?f[0]:'',uid,desc:t.replace(name,'').replace(f?f[0]:'','').replace(/\s+/g,' ').trim().slice(0,50)};
}).filter(x=>x&&x.name&&x.name.length<25)"""

def main():
    cand_file = TMP / "account_candidates.json"
    seed = json.load(open(cand_file, encoding="utf-8")) if cand_file.exists() else []
    seen={r["uid"]:r for r in seed if r.get("uid")}
    start=int(sys.argv[1]) if len(sys.argv)>1 else 0
    end=int(sys.argv[2]) if len(sys.argv)>2 else len(KEYWORDS)
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=["--disable-blink-features=AutomationControlled"])
        c=b.new_context(user_agent=UA,locale="zh-CN",viewport={"width":1280,"height":1000})
        pg=c.new_page()
        for kw in KEYWORDS[start:end]:
            try:
                pg.goto("https://so.toutiao.com/search?keyword="+quote(kw)+"&pd=user",wait_until="domcontentloaded",timeout=25000)
                pg.wait_for_timeout(3500)
                rows=pg.evaluate(CARD)
                new=0
                for r in rows:
                    if r["uid"] and r["uid"] not in seen:
                        r["found_by"]=kw; seen[r["uid"]]=r; new+=1
                print(f"{kw}: {len(rows)}结果 / {new}新",flush=True)
            except Exception as e:
                print(kw,"ERR",str(e)[:50],flush=True)
        c.close(); b.close()
    json.dump(list(seen.values()),open(cand_file,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
    print("候选池总数:",len(seen),flush=True)
main()
