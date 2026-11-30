from playwright.sync_api import sync_playwright
import json, sys, re, os
from pathlib import Path

TMP = Path(os.environ.get("BENCHMARK_TMP") or (Path(__file__).resolve().parent.parent / "tmpdata"))
TMP.mkdir(parents=True, exist_ok=True)

UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
CARD=r"""() => Array.from(document.querySelectorAll('a.title[href*="/video/"]')).map(a=>{
  const c=a.closest('.profile-normal-video-card')||a.closest('[class*="card-wrapper"]')||a.parentElement;
  const d=c?c.querySelector('.duration'):null;
  const p=c?c.querySelector('.profile-feed-card-tools-text'):null;
  return {title:(a.getAttribute('title')||a.textContent||'').trim(),dur:d?d.textContent.trim():'',plays:p?p.textContent.trim():''};
})"""
KW=["咕嘎","咕咕嘎嘎","玩偶","公仔","企鹅","恐龙","doro","终末地","小剧场","短剧"]

def secs(lbl):
    m = re.match(r'00:(\d+)', lbl or '')
    return int(m.group(1)) if m else 0

def main():
    cands = json.load(open(TMP / "account_candidates.json", encoding="utf-8"))
    # 已验证过的 uid（之前批次 + 已知真同类）
    done=set()
    for f in os.listdir(TMP):
        if f.startswith('verified_batch_') and f.endswith('.json'):
            try:
                for x in json.load(open(TMP / f, encoding="utf-8")):
                    if x.get('uid'): done.add(x['uid'])
            except: pass
        if f.startswith('high_batch_') and f.endswith('.json'):
            try:
                for x in json.load(open(TMP / f, encoding="utf-8")):
                    if x.get('uid'): done.add(x['uid'])
            except: pass
    known = set(json.loads(os.environ.get("BENCHMARK_KNOWN_UIDS", '["439393001415160","3370432331785930","4213745530974030","149180805293744","3789283550"]')))  # 可配置
    done |= known
    # 待验证：有 uid 且未验证
    pick=[r for r in cands if r.get('uid') and r['uid'] not in done]
    s=int(sys.argv[1]); e=int(sys.argv[2])
    out=[]
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,args=["--disable-blink-features=AutomationControlled"])
        c=b.new_context(user_agent=UA,locale="zh-CN",viewport={"width":1280,"height":900})
        pg=c.new_page()
        for r in pick[s:e]:
            try:
                pg.goto(f"https://www.toutiao.com/c/user/{r['uid']}/",wait_until="domcontentloaded",timeout=20000)
                pg.wait_for_timeout(2600)
                for _ in range(2):
                    pg.evaluate("window.scrollBy(0,1800)"); pg.wait_for_timeout(450)
                cards=pg.evaluate(CARD)
                rel=[x for x in cards if any(k in x['title'] for k in KW) and 10<=secs(x['dur'])<=16]
                out.append({'uid':r['uid'],'name':r['name'],'fans':r.get('fans',''),'found_by':r.get('found_by',''),
                            'total':len(cards),'rel':len(rel),'sample':[x['title'][:50] for x in rel[:3]],
                            'all_sample':[x['title'][:40] for x in cards[:4]]})
                print(f"  {r['name'][:16]:<16} {r.get('fans',''):<8} 卡{len(cards):>3} 相关短片{len(rel):>3} | {(rel[0]['title'] if rel else (cards[0]['title'] if cards else ''))[:38]}",flush=True)
            except Exception as ex:
                out.append({'uid':r['uid'],'name':r['name'],'fans':r.get('fans',''),'total':0,'rel':0,'error':str(ex)[:50]})
                print(f"  {r['name'][:16]:<16} ERR {str(ex)[:40]}",flush=True)
        c.close(); b.close()
    json.dump(out,open(TMP / f"r2_batch_{s}.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    print("待验证总数",len(pick),"本批",s,e,"saved",flush=True)
main()
