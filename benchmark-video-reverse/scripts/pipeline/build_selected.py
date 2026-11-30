import json, re, math, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from multi_account import fetch_meta, video_score, parse_plays

TMP = Path(os.environ.get("BENCHMARK_TMP") or (Path(__file__).resolve().parent.parent / "tmpdata"))
TMP.mkdir(parents=True, exist_ok=True)

cards=json.load(open(TMP / "new_accounts_cards.json", encoding="utf-8"))
by={a['name']:a for a in cards}
SEL = json.loads(os.environ.get("BENCHMARK_SELECTION", '{"咕嘎很忙":10,"Doro":10,"魔丸小咕嘎":10}'))  # 可配置，默认保留原始研究样本
out=[]
for name,topn in SEL.items():
    a=by[name]
    vids=[]
    for c in a['cards']:
        pv=parse_plays(c['plays'])
        if pv<500: continue   # 质量门槛：播放>=500
        m=fetch_meta(c['id'])  # 单条补采，命中缓存则秒回
        views=m.get('view_count') or pv
        likes=m.get('like_count') or 0
        comments=m.get('comment_count') or 0
        vids.append({'id':c['id'],'title':c['title'],'views':views,'likes':likes,'comments':comments,
                     'score':video_score(views,likes,comments),'duration':m.get('duration') or 15,
                     'release_date':m.get('release_date'),'account':name})
    vids.sort(key=lambda x:-x['score'])
    out.append({'name':name,'uid':a['uid'],'fans':a['fans'],'videos':vids[:topn]})
    print(f"@{name}: 入选 {len(vids[:topn])} 条, 最高 {vids[0]['score'] if vids else 0} 分",flush=True)
json.dump(out,open(TMP / "new_selected.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print('saved',flush=True)
