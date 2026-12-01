---
name: benchmark-video-reverse
description: 对标账号视频逆向：抓取→0.5s 逐帧识读→Seedance 2.0 提示词与爆点→离线网页交付。
agent_created: true
---

# 对标视频逆向流水线

## 用途

把「获取对标视频 → 0.5s 逐帧逆向 → 生成 Seedance 2.0 提示词与爆点 → 交付网页」整套流程，在一个目标工作区里一键复现。抓取与逐帧分析逻辑全在后端脚本里，网页只读数据。

最终每次交付三份同源产物：
- `<workspace>/对标拆解与视频提示词.html` — 离线自包含网页，双击即看
- `<workspace>/对标拆解与视频提示词.md` — 精简表格 + 全部提示词
- `<workspace>/对标逆向工作台_离线快照.html` — 同网页快照
- 可选：本地服务 `http://127.0.0.1:8777`

## 硬闸（动手前先读，违反即返工）

1. **会话一开始先 `skill_view('benchmark-video-reverse')` 加载本 skill，再动手。** 不要凭压缩摘要里的记忆写作——摘要只留结论（「不能写时间码」「角色要溯源」），会丢掉方言规范、交付口径和生成器入口。实测代价：整条提示词手写三遍、风格与用户哥哥用同一 skill 跑出来的成品差一大截，被追问「你真正理解这个 skill 如何用了吗」。
2. **投喂版只能由 `seedance_prompt.build_all_strict()` / `build_strict()` 产出，禁止手写。** 只要该条已有 `tmpdata/half_one_*.json`，就不许在白纸上重写提示词：生成器能填的字段（`@图片1 作为首帧`、角色身份、道具清单、`镜头1：`…、`{角色用中文说："…"}`、`【字幕】`、`<声音>`）一律不由人手补。手写的机械特征就是丢说话人（`{台词}`）、丢镜头序号、把 `镜头1：` 写成 `Shot 1`——`check_deliverable.py` 第 6 项会直接判 FAIL。
3. **手工干预优先走开关，不要手改 txt**（`scripts/pipeline/prompt_options.py`，默认全关，产物逐字节不变）：
   - `max_shots=N` —— 镜头上限，原片几处硬切就几镜（12s 塞 6 镜必碎），超出部分合并为「保持第 N 镜机位」；
   - `strip_text=True` —— 隐去引号内的纯数字道具（`999.9` 价签、编号），文字渲染是弱项；
   - `max_cps=4.5` —— 台词密度上限，超了删整句并**保护结尾两句**（结尾是笑点，不能被删）。注意下限：原片自身常在 4.3 字/秒，设 4.0 会把真台词删掉。
   调用：`build_all_strict(dataset, max_shots=2, strip_text=True, max_cps=4.5)`。
   只有开关覆盖不到的地方（IP 行措辞、单句改写）才允许手改，且改完必须重新跑 `check_deliverable.py`。
4. **首帧图必须与文案对得上**：截帧 → 先确认「这条 clip 是哪一条片子」→ 再逐个道具对图。实测翻车两次：把第 1 集人行道帧当炸鸡摊用，文案里的不锈钢盆、金条在图上根本不存在；被烧上字幕的帧也要换掉，否则模型照着重绘文字。

## 目标模型侧的审核现实（豆包 / 即梦 App，2026-12 实测）

用户自己在 App 里跑时被「抱歉，我无法生成你要求的内容」拦下，排查记录（**分清已验证与未定位**）：

- **已验证不是原因**：① 上传原片首帧（含 IP 角色画面）能过；② 提示词里写「咕咕嘎嘎」能过。
- **未定位原因**：同一段 1900 字的完整投喂版被拒。**长度假说未获证实**——压到 284 字只留动作+对白仍被拒，另一个账号用约 900 字同结构投喂版能出片。所以既不能断言「太长」，也不要把截断提示词当解法（会把动作和台词砍成空镜）；照常由生成器产出完整投喂版，被拒再按单变量阶梯定位。
- **排查顺序（每步只改一个变量）**：完整版 → 去参数头与 `Shot 1` 标签、`{}` 换普通句号（约 250 字）→ 只留动作不写对白（约 150 字）→ 纯文生不传图。哪一步通过，就锁死在那一档。
- **出口**：App 端拦得死就走火山方舟 API（`doubao-seedance-2-0-fast`）。API 做内容安全审核，但**不做「他人作品指纹」判定**（那是 App 前端的版权策略），按秒计费。
- **不要用"金额/交易词"自我设限当结论**：实测把「一万」「你付钱」换成中性词后被拒的状态没变，说明主因不在这里；改词只是在缩小变量，不是在给出答案。

## 何时使用

- 用户给出对标账号主页 URL（或沿用内置示例账号），要求抓取热门视频
- 用户给出抖音/B 站/头条的对标作者（分享链接或账号名），要求「分析这个作者的爆款」/深度拆解爆款
- 要求逆向每条视频的提示词、爆点、内容，并集中展示到一个网页
- 要求复用/打包这套视频逆向流程

**边界：本 skill 只做「单条短视频复刻」**——一条成片 = 一个完播单元，生成侧一段提示词、时长档位 10/12/15s。用户要的是**短剧**（跨集连戏、按分镜 SHOT 切、每镜冻结关键帧 + 续接上一段实际尾帧）时，产物是《剧集/EP/视频提示词.md》而非一个网页，走 `short-drama-video-prompts`；不要拿这里的长片切段冒充分镜。

判「系列短视频」还是「短剧」只看连戏：编号「第N集」但每条独立反转、跳集不影响理解 = 系列短视频；跨条承接同一场景/冲突线、结尾留钩子给下一集 = 短剧。作者主页那种 10 分钟「合集」多为几十条单条拼盘（标题常带「合集」「儿童动画」），先按标题+时长判，别看到长视频就当短剧拆。源在抖音时有一道硬校验：主页「短剧」tab 写「该账号还未发布过短剧」就是平台自己没收录，长视频必定是合集拼盘，不用再抽帧验证。

另一条边界是**用户的目标而不是素材形态**：他要「一条能发出去的成片」时，报告与网页只是中间物——直接给可粘贴提示词 + 首帧 + 界面参数，并说清「哪段确定、哪段是概率」，别拿拆解报告当交付（他会反问「用途是什么、流程呢」）。

## 环境依赖（运行前先确认）

- Python 3 + Pillow（`import PIL`），Playwright Python 包 + Chromium（仅采集阶段用）
- `auto_probe.py` 另需 `faster-whisper`：先 `python3 -c "import faster_whisper"` 确认解释器，缺包就换装了它的系统 `python3` 跑（往 agent 自带 venv 装重型依赖会拖坏环境，也没必要）；其余脚本用哪个解释器都行。
- `ffmpeg` / `ffprobe`、`yt-dlp` 在 PATH 或 `~/.local/bin`；可用环境变量覆盖：
  - `BENCHMARK_USER_URL` 对标账号主页 URL，`BENCHMARK_ACCOUNT` 账号名
  - `BENCHMARK_FFMPEG` / `BENCHMARK_FFPROBE` / `BENCHMARK_YTDLP` 可执行文件路径
  - `BENCHMARK_RELEASE_SINCE=YYYYMMDD` / `BENCHMARK_RELEASE_DAYS=<int>` 采集的发布日期窗口（默认滚动 30 天，缺省日期放行）
- 采集只取公开可见内容，不绕过登录/付费墙；素材仅作节奏观察，不进生成输入。
- 详情与踩坑见 `references/workflow.md`。

## 工作流（严格按顺序）

### 步骤 0：选片——先定「真爆款」，再抽帧

逆向对象必须是**整个账号排出来的头部**，不是手边几个样本里的最大值。开工前先按点赞把这个号排一遍（抖音未登录可用合集侧栏，做法见 `references/cross-platform-sources.md`「抖音全号点赞排序」），并写出判定基准：**号均赞 ≈ 总获赞 / 作品数**。低于均值的条目只是中位水平，拿它当爆款会被用户当场质问「为什么找这条」。

- 抽样偏差是硬伤：为了试通流水线随手抽 5 条（或只抽某个合集前几集），它们的最大值往往正好落在均赞附近。**先排序、后抽帧**，顺序不能反。
- 选片结论要带三个数：全号条目数、榜首点赞、与号均赞的倍数；倍数 < 2 说明这个号本身没有明显头部，换号或换选题，不要硬吹。
- 榜首若分享数 ≥ 点赞数的 1/4（常规约 1/20），机制是「想转给朋友看」而非「好笑」：逆先拆传播点，别只拆反转。

### 步骤 1：安装骨架

```bash
python3 <skill>/scripts/bootstrap.py <workspace>
```

把 `scripts/pipeline/*.py` 装到 `<workspace>/server/`，前端装到 `<workspace>/server/static/`，并建好 `references/evidence/{clips,grids,grids_half,meta,hypit}`、`hypit/svml`。所有后续脚本必须在 `<workspace>` 下、以 `server/xxx.py` 路径运行——脚本用 `Path(__file__).parent.parent` 定位项目根，换位置会找不到数据。

**传参路径一律用 `C:/Users/...` 正斜杠原生路径，不要用 Git-Bash 的 `/c/Users/...`**：bootstrap 只做 `Path` 拼接 + `mkdir(parents=True)`，`/c/...` 不会被 MSYS 转成 `C:\`，于是静默造出一套 `C:\c\Users\...` 空骨架并打印「[ok] 骨架已安装」——真正的 `<workspace>/server/` 还是旧脚本，后面所有 fix 都跑在过期代码上。装完核对目标目录 mtime，别只看 ok。

### 步骤 2：采集视频（后端）

```bash
cd <workspace>
BENCHMARK_USER_URL='<主页URL>' BENCHMARK_ACCOUNT='<账号名>' \
  python3 server/collector.py --limit 24 --scrolls 8
```

产出 `references/evidence/dataset.json` + `clips/*.mp4` + `grids/*.jpg` + `meta/*.json`。用户没给账号时沿用内置示例账号，并在交付里说明来源。

也可一步安装并采集：`python3 bootstrap.py <workspace> --run collect`。

对标账号在抖音/B站等非头条平台、或头条采集被墙时：采集段改走 `references/cross-platform-sources.md` 的取数路由（B 站榜单 / 第三方数据站 / yt-dlp 单条下载），片源落 `clips/<ID>.mp4` 后后续步骤不变。

#### 多账号扩展 + 质量筛选（用户要求按账号分组、只要有质量的热门视频时）

从头条用户搜索（`so.toutiao.com/search?keyword=<词>&pd=user`）找同类账号，逐个进入主页验证真实内容后，用质量分筛选：

```bash
# 1) 检索候选账号（关键词在 multi 脚本外，用 Playwright 用户搜索）
#    账号卡片 .multi_view_class 提取 name/fans/user_id；主页 URL：
#    https://www.toutiao.com/c/user/<user_id>/  （会重定向到 token，可用）
# 2) 逐个验证主页卡片标题是否真同类（咕嘎/玩偶/短剧），别只看名字——
#    「小企鹅Stella」是萌娃号、「PNSO恐龙大王」是玩具号，名字像但不是同类。
# 3) 写入 references/evidence/accounts_candidates.json：
#    [{name, uid, fans:"2.4万粉丝", related:29, total:34, source:"检索"}, ...]
python3 server/multi_account.py --collect   # 账号打分 + 逐账号采集视频(播放/点赞/评论) + 取TOP10
python3 server/multi_account.py --report    # 看筛选报告
python3 server/fetch_selected.py            # 下载入选新视频（已有片源跳过）
```

筛选口径（用户明确要求热度/粉丝量/点赞量）：
- 账号分 = 粉丝量(对数归一)×0.30 + 同类短片数×0.40 + 内容纯度×0.30；门槛≥5 条同类中短片。
- 视频分 = 播放(对数归一)×0.40 + 点赞×0.35 + 评论×0.25；时长 10–16s 且内容同类；每账号取 TOP10。
- 低质账号（视频不足、播放几百、点赞个位数）不下载不拆解，避免污染交付。
- network：yt-dlp 取 `like_count`/`comment_count`/`view_count` 均已实测可用。

新视频下载后，跑 `server/merge_accounts.py` 把入选视频并入 `dataset.json`（带 `account` 归属与 `heat_score`），再走步骤 3–5。前端已支持 `fAccount` 账号筛选、`fSort=heat/account` 排序，卡片头显示 `@账号 · 热度分 · 播放 · 点赞`。

### 步骤 3：0.5s 抽帧网格（逆向依据，关键）

```bash
python3 server/frame_probe.py --all --step 0.5 --workers 4
```

产出 `grids_half/<id>_scene_*.jpg`、`_sub_*.jpg`（scene 整幅 4×4 每格 0.5s 左上黄字时间码；sub 下半部放大专读字幕，每 8s 各一张）。长片可用 `--sub-step 1.0` 把 sub 降密一半（0.5s 硬切规则只约束 scene，降密不影响剧情切分）。

首帧想「爆点直给」时：`--hero` 按识读笔记 hook 与各拍文本最大重合度定位最强一格，截 `evidence/hero/<id>.jpg`；提示词侧设 `BENCHMARK_FIRST_FRAME=best` 让 @图片1 用最强一格（档案版带时间码、投喂/严格版不带，因后两者契约=无时间戳）。

**绝对不要用 1s 网格（`grids/`）做逆向依据**：会漏掉硬切、字幕换句、道具递换，把不同时刻拼成错误剧情。`grids/` 仅网页展示用。

**手动下载的片源跑 `--all` 前必须先写最小 `references/evidence/dataset.json`**：`--all` 从它的 `videos[].id` 读清单，缺文件直接 FileNotFoundError。collector 产出的自带；手动片源写 `{"videos":[{"id":"<ID>","title":"...","duration":28.0}]}` 即可。

**但最小条目缺三项实测，生成物会照报「0 播放 · 硬切 0 处 · 静音 0 段」**——analyzer 全用 `v.get(x) or 0` 兜底，字段缺失等于假装测到零，这就是交付欺诈的来源。手工片源必须补齐：

```bash
# 播放/赞/评：B 站免登录 API → stat.view / stat.like / stat.reply
curl -s "https://api.bilibili.com/x/web-interface/view?bvid=<BV>"
# 硬切（0.25 阈值）与静音（-35dB ≥0.25s）
ffmpeg -i references/evidence/clips/<ID>.mp4 -vf "select='gt(scene,0.25)',showinfo" -f null -
ffmpeg -i references/evidence/clips/<ID>.mp4 -af silencedetect=noise=-35dB:d=0.25 -f null -
```

写回 dataset 时**键名是 `cuts`（`{"0.25": [秒, ...]}`）与 `silences`（`[{"start","end","duration"}]`）**：复数、且 silences 是 dict 列表。写成 `silence` 或 `[start, end]` 二元组会被 analyzer 当成 `None`，读回仍是「未实测」。注意 `cuts` 的 ffmpeg 秒数是**绝对时间码**，识读笔记里的 cuts 是 0.5s 网格对齐值，两者允许差 0.2s 内，不要互相覆盖。

### 步骤 3.5：机器预识读（三件套，强烈建议）

```bash
python3 server/auto_probe.py --all
```

PySceneDetect 切点 + faster-whisper 台词 + RapidOCR 字幕自动提取，产出
`tmpdata/auto_notes_<ID>.json`（机器事实）与 `tmpdata/auto_draft_<ID>.json`（half_one 结构草稿）。
实测（3 条短剧，对照人工识读）：切点召回 98%+（微切偏多需合并）、字幕预填短片 100% / 长片约 55%（花体/双语/动态字幕 OCR 会误读漏读）。
agent 裁决模式：以 auto_draft 为底稿对照 grids_half 修正 who/hook/ending/props、补漏 OCR 误读句、合并微切，完成另存 `half_one_<ID>.json` 进合并。
草稿刻意不叫 half_one_*——未经裁决不进下游。

### 步骤 4：逐条识读（agent 看图，必须前台、每条一个）

这一步需要多模态 agent 用 ViewImage 读图，无法纯脚本完成。规则：

1. **先跑机器预识读**：`python3 server/auto_probe.py --id <ID>` → `tmpdata/auto_draft_<ID>.json`（骨架）+ `auto_notes_<ID>.json`（ASR/OCR 原始数据），随网格图一起交给识读代理当参照（用法见 `references/reading_prompt.md`「机器预识读参照」）。然后每条视频派 **1 个 agent**，读 `grids_half` 全部网格图（每 8s 一张 scene + 一张 sub，短片 4–8 张，长视频 12–16 张可按时间拆段派多个代理）。
2. Hermes 上用 `delegate_task` 派识读子代理（`images` 参数传网格图路径），并行背景批量实测可行；子代理自报「已落盘」不算数——主代理必须回读文件验证存在且 JSON 可解析。
3. 一条读完 **立即** 写 `<workspace>/tmpdata/half_one_<id>.json` 落盘，不要攒着整批最后写。
4. 一次可并行派 9 个前台 agent（每条独立文件，互不覆盖）；实测可行。
5. 识读 prompt 模板见 `references/reading_prompt.md`，必须逐字抄字幕、按真实时间分配台词、记录道具文字/数量突变、定位最后一格笑点。
6. **图量预算**：0.5s 网格每 8s 素材产 scene+sub 各 1 张，单 agent 最多看 8 张 ≈ 32s 素材。超过 32s 的视频按时段拆给 2 个 agent（各 8 张），落盘 `half_one_<id>_p1.json` / `_p2.json`（带 `part` 字段，时间写图上绝对时间码），合并成 `half_one_<id>.json` 再走步骤 5。
7. **工期基准**：10–12s 短片单个识读代理约 5–12 分钟（含逐图自校与纠 ASR 错字），5 条并行整批约 15 分钟。按这个量级预约用户等待时间；代理还在跑时不要把「进度」反复当消息发。**超过基准 2 倍（约 20 分钟）仍未落盘就用 `delegate_task action='steer'` 收尾**：指令写明「不再抽帧、不再放大任何图，用已有证据立刻落盘，切点不确定就取近似值并在 ending 注明，who 归不上就按谁张嘴给最合理主体，写完只回落盘」。卡住的代理几乎都在反复放大同一两格抠硬切点（实测一个在 10.87–11.03s 来回比构图）；这种切点精度对下游零增量——提示词只写镜头序号不写时间码，`cuts` 差 0.2s 不影响任何产物，而拖住的是一条视频的整条交付。
7. **分段边界那一句只归一段**：p1 末拍与 p2 首拍会同时看到同一句跨切点台词（常见于内心 OS），两边都写 = 提示词里同一句口播两次，且两份常各用一套 who 命名，体检必然报「同一句台词被标给多个主体」。按时间归属定唯一归段，另一段只在 action 里写「承接上一段台词（不再重复口播）」。
8. **跨 session / session reset 后不要重派识读**：子代理随 session 一起死，但产物已落盘。先 `ls -lt <workspace>/tmpdata/half_one_*.json`，再逐个 `json.load` 校验，能解析且 beats/subtitles 非空即视为完工，直接进步骤 5；重派等于重复烧图且可能写出与旧产物冲突的第二版。

识读产物字段与合并规则见 `references/schema.md`。

### 步骤 5：合并 + 说话主体体检 + 生成 + 交付

```bash
python3 server/merge_half_notes.py   # <workspace>/tmpdata/half_one_*.json → visual_notes_half.json
python3 server/check_speakers.py    # 说话主体体检，必跑：列出可疑 who 供人工复核
python3 server/analyzer.py           # → analysis.json（内容/爆点/提示词）
python3 server/snapshot.py           # → 两份 HTML + Markdown；加 --embed 另出单文件自包含（媒体 data URI 内嵌）
```

**说话主体体检不可跳过**：它专门拦「举手机的人被当成说话人」「拟声/标语/微信消息被当成说话人」「同一句台词标给多人」这类错误。有 HARD 项时回 0.5s 网格复核并修正 `visual_notes_half.json`，确认无 HARD 后再生成。真人对白/字幕归属规则见 `references/reading_prompt.md`。

**要证明「能稳定复现」就重跑比对哈希，不要口头保证**：`merge_half_notes → analyzer → snapshot --embed` 连跑两次，`sha256sum` 对比 `visual_notes_half.json` / `analysis.json` / Markdown / HTML，四者一致才能说这一段是逐字节确定的；不一致先查时间戳、`now()`、dict/set 序、uuid 再下结论。识读（LLM 读图）与出片（生成模型）天然非确定，靠「产物落盘冻结 + 同提示词多跑候选」收敛，回答用户时把「确定段」与「概率段」分开说。

**修正要改源文件，且改完必须删掉 `references/evidence/visual_notes_half.json` 再重跑 merge**：merge 按 id 增量写，已存在的 id 会被跳过，日志照样打印「写入 N 条」——旧 who / 旧台词会阴魂不散，你会以为改了没生效而反复重跑、甚至去改代码。正确顺序：改 `tmpdata/half_one_*.json` → `rm references/evidence/visual_notes_half.json` → `merge` → `check_speakers` → `analyzer` → `snapshot`。

**改了仓库里的 `scripts/pipeline/*.py` 之后必须重新 `bootstrap.py <workspace>` 再跑**：工作区执行的是 bootstrap 复制过去的 `<workspace>/server/*.py` 旧副本，仓库改得再对，工作区仍跑老逻辑——症状是重跑 merge/analyzer 后产物毫无变化（新字段、新校验全不出现），很容易误判成「代码没生效」而回去翻代码。顺序：改脚本 → 重新 bootstrap → 删 `visual_notes_half.json` → merge/check_speakers/analyzer/snapshot。要验证新逻辑真的进来了，直接 grep 产物里的新字段/新句头，别只看日志。

判断告警真假时注意它比的是**字面量**：`牛（内心OS）` vs `花斑小牛（呆子）` 是命名体系差（同一人，改成逐字相同即可），`花斑小牛（呆子·内心OS）` vs `花斑小牛（呆子）` 也只差后缀、同样会触发——先统一 who 字符串再判断是不是真冲突（两个不同角色分到同一句）。

**「画外男声/画外女声/店员在画外」是确有台词的场外声源，提示词必须写成 `{画外音用中文说：…}`**：`seedance_prompt._speaker()` 里「画外/男声/女声」的判断要排在「拍摄者/举手机」之前，否则第一人称系列里那个全程在画外说话的男朋友会被当成「举手机的人」吞成 `{画面角色用中文说：…}`，人物身份直接丢掉。`check_speakers.py` 报 `who=画外男声（拍摄者）` 是提示人工复核的 WARN，不是 HARD——这类系列里拍摄者确实有台词，改 who 字符串前先看画面是否有张嘴动作。

**识读质量实测**：字幕逐字抄写稳定（盲读对账 100%），瓶颈在**说话人归属**。抽检对账用 `scripts/pipeline/audit_notes.py`（第二代理盲读复核 JSON vs 原识读，按字幕逐字/说话人归属两维输出一致率）；归属差异分三类，别把非错当错——名字体系差（复核用外观名、原读用角色名，大概率同一人）、真冲突（同一句给了不同人，需肉眼定）、存疑（复核见闭嘴/未见张嘴）。

也可一步：`python3 bootstrap.py <workspace> --run build`（已内置体检步骤）。

可选本地服务：`python3 server/app.py --port 8777`（前端只读 API 与 `/media/*`）。

### 步骤 6：交付前文本级自检（必跑，退出码非 0 不许交付）

```bash
python3 scripts/check_deliverable.py <workspace> [<workspace> ...]
```

生成链跑通、单测全绿都**不等于**产物可用：分析与消洗都有「静默降级」路径——测量失败时不会抛错，而是照常吐出一份自相矛盾的成品。脚本对这六类硬伤做断言：

1. **空时间占位**（`镜头1：0.0-中景双人`、`40.5- 同机位`）：投喂版消洗把 `0.0-2.5s` 洗成 `0.0-`。
2. **空括号 `（）`**：首帧 tag `（27.8s 最强一格）` 消洗后残留空壳。
3. **伪实测矛盾**：正文写「硬切 0 处」，同段却列出十几个切点；或 `dataset.videos[].cuts` 为 `null`（测量没跑成）却断言 0。这是「未实测」被当成「实测得到零」，属于交付欺诈。判定必须**按条**（同一段内容详解里既说 0 处又列切点），不能整工作区累加——别的视频有切点不该冤枉这一条。另注意**AI 生成片段的帧间差异低于 0.25 场景阈值，ffmpeg 会漏掉真实硬切**（实测 5 条里 4 条漏检，逐格识读能看见 4/1/2 处）：此时 `analyzer.measure_line()` 并列写「0.25 场景阈值实测 N 处、0.5s 逐格识读 M 处切镜（AI 生成帧间差异小，以逐格为准）」，绝不能只印「硬切 0 处」再在同一段列出切点。
4. **播放合计为 0**：表头「合计 0.0 万播放」而 dataset 明显有播放数。
5. **角色未溯源**：`roles` 只是「颜色+物种」的外观名（`黑企鹅`、`绿企鹅`、`企鹅娃娃`、`灰色恐龙娃娃`、`黑白企鹅（金链）`）且该条没有 `ip` 字段。修法是把 `ip` + `topics` 补进 `tmpdata/half_one_*.json` 再重跑 merge，**不要手改 Markdown 或 HTML**；补录时写清名字 + 出处 + 标志道具的梗（例：粗金链照《明日方舟》大帝，戴上了就是「装大老板」，这才是「低于一万我不吃」的落点），别写成一句外貌描述。
6. **有 IP 但缺发布话题**：`ip` 有值而 `topics` 为空。话题标签是分发入口，交付时必须给出（如 `#咕咕嘎嘎 #明日方舟终末地`）。

发现 1/2 类错误时改消洗逻辑，不要手工改产物；发现 3/4 类错误时改分析器取数源。改完必须重跑两个以上真实账号工作区复验——单账号跑通不代表另一套识读数据也不触发这些路径。

## 交付口径（用户偏好，务必遵守）

- 页面每条只给三块：**内容详解 / 爆点 / 一段完整 Seedance 2.0 提示词**；不展示推理链、证据等级、来源说明、改编方向列表。
- 爆点必须是逐格读到的真实反转整句，禁止用标题猜；网页整句显示，不拆标签+尾巴。
- 提示词忠实复刻原片，**不强调陶瓷/开模/釉/R 角**；无 500 字上限，场景/道具/动作/台词全保留。
- Seedance 2.0 方言：`@图片1 作为首帧`（每次提及重复绑定）、`镜头1：`/`镜头2：` 序号（**不写时间戳**）、`{角色用中文说：“逐字台词”}`、`<声音>`、`（音乐）`、`【字幕】`；不出现写实人脸。
- 官方「中文 ≤500 字」是建议值不是硬上限；页面与文档不得出现「≤500 字」表述。
- **目标模型不一定是 Seedance 2.0，方言必须换、不能直接粘**：用户点名别的模型（如 MiniMax H3）时，同一份识读数据要按目标方言重写——结构字段改写为目标的（H3：`integrated_multimodal_description` / `overall_soundscape` / `non_diegetic_music`）、台词写成 `<d>[Chinese] 逐字台词</d>` 并在前面给稳定说话人 ID `(S1)/(S2)`、切镜写 `[Shot 2] At 00:03.500`、分辨率 768P/2K（不是 720p）、时长取 4–15 任意整数而不是 10/12/15 三档。**先按目标模型的对白预算核字数**：H3 中文约 4.1 可发声字/秒，12s 只装得下约 40 字，Seedance 版那种 10 句/60 字直接超载，要压到 7–8 句；首帧模式还有 1.3–2.4s 的延迟开口，开场要留等待位。H3 文生偏真人实拍，3D 卡通 IP 必须挂首帧走 `first_frame`，否则出来是「真人穿玩偶服」。方言文档：`short-drama-video-prompts/references/minimax-h3.md`。交付顺序：先给零成本的可粘贴版让用户自己跑；**真要用 MCP/API 出片时，授权必须在 `execute` 之前拿到，而且提交前要把**三层摊开**给用户：提示词全文、参考图清单（谁在场、每张图锁什么）、这一笔的计费口径。自己已经看出的设计缺陷（角色在首帧里没有视觉锚点、台词超对白预算、切点缺关键帧）必须**先说、先停**，不许「先跑一版看看」——跑出来的问题再解释一遍，等于用用户的额度做自检，这是他最不能接受的黑箱。**——实测 `execute` 会直接进 `running` 并计费（`billing.estimatedCredits` 执行后才出现），自动批准的项目里 `confirm_cost` 那道报价关卡根本不出现，所以别向用户承诺「不确认不扣费」。链路、参数、计费与中文编码细节见 `references/minimax-design-mcp.md`。
- **要「先算钱再出片」就走官方 REST API，别用 Design MCP**：开放平台按「$/输出秒」公开计价，提交前就能把总价报给用户（12s 768P：H3 $0.96 / Highspeed $0.72 / Lite $0.48 / NC $0.36）；首帧用 `data:image/jpeg;base64` 直接塞进 content，**不需要上传/资源库/Composition**；**图生视频不能传 `ratio`**（比例由首帧决定）。验证顺序固定：先用最便宜型号验语法（切点、台词齐不齐、首帧一致性），通过后只改 model 名换正式型号；2K 不直接生成，768P 合格后走 regeneration（$0.05/s）。细节、单价表与可运行脚本：`references/minimax-api-direct.md`、`scripts/h3_rest.py`。
- `hypit/svml/` 与 `hypit check` 只作后端存档，网页不展示、不提供复制按钮。
- 提示词模板中性化：机位/表演/音频段一律从识读数据派生，禁带示例剧设定（`柜台/冷柜`、`企鹅娃娃`、`店员在画外` 曾污染非目标题材的提示词）；投喂版出口统一消洗绝对时间码（2.0 只响应镜头序号），档案版保留实测时间码；`dataset` 条目带 `"ref_video": true` 时输出「参考 @视频1 的运镜/动作」重复绑定句式（全模态参考模式）。
- **消洗统一走 `seedance_prompt.scrub_timecodes()`**（投喂版出口唯一入口，回归用例 `TestTimecodeScrub`）：先剥**区间**（`0.0s–3.0s`、`24.0–25.5s`——**至少一侧带 s 单位才算时间码**，否则「2-3 只」「500 魔石」这类真实数量会被吃掉）再剥单点，最后清残渣：空括号 `（）`、括号内只剩数字/「起」（`（24.0–）`、`（26.0s起）`）、句读后孤立的「起」（`34.5s起双手持剑` 只剩 `起双手持剑`）。只删「数字+s」的写法会把 `0.0-2.5s 中景双人` 洗成 `0.0- 中景双人`、把 `（27.8s 最强一格）` 洗成 `（）`，残句直接粘进 Seedance 提示词；交付前再用 `scripts/check_deliverable.py` 兜底。
- 示例研究样本的写死设定残留在**多层**，不止提示词模板：`mechanisms`（机制结论）、`DEFAULT_ROLES`、红线区、SVML `exclude`、`clean_roles()` 都曾是咕嘎双娃娃/企鹅服写死。换对标账号必须跑整层泄漏校验（`tests/test_pipeline.py` 的 `test_no_contamination_any_layer` 会把整份 `analysis.json` 里咕嘎/企鹅/恐龙头套/耍赖方/黑白女管理员全 grep 一遍），并至少用一个**真实第二账号**（题材/画风完全不同）端到端跑一遍——没有第二账号，这些残留永远藏得住。**但同题材账号不能充当这个第二账号**：源片本身就是咕嘎/企鹅时，泄漏词与正确识读词重合，grep 0 命中毫无信息量，泄漏被完全掩盖。防泄漏用题材画风不同的号（仙侠兽妖、真人短剧），另配一个真实平台号测取数与竖屏适配；两个跨题材 + 一个平台号就够，**别主动建议再加第三个账号**（用户会反问「还不够吗」）。
- 实测口径：`cuts`/`silences` 为 `null` 表示该条没跑过 ffmpeg 实测（手动片源常见），产物必须写「未实测」而不是 `0 处/0 段`（已收进 `analyzer.measure_line()`，回归用例 `TestPseudoMeasurement`）；表头「合计 N 万播放」同理必须从 `videos` 现算（`TestMarkdownTotals`），`stats.total_views` 是采集期快照、手动片源恒 0（`check_deliverable.py` 会直接判 FAIL）。
- **用户说「我信不过你 / 我自己来生成」时，交付物是一个能在他自己界面里自助跑完的包，不是又一次代跑**：建 `<workspace>/H3交付包/`，放 `01_首帧_<说明>.jpg`、`02_提示词.txt`（正文全文，文件内不加任何说明文字）、`03_发布话题.txt`、`04_操作流程.md`（步骤 + 参数默认值的坑 + 出片后的判断顺序），逐个 `MEDIA:` 发进对话并列出文件清单。注意 MiniMax Design 是 **Agent 对话 + 画布**产品而非表单，指令要一句话把「时长 / 比例 / 分辨率 / 首帧用哪张」说全并声明「提示词原样使用，不要改写、不要扩写」，详见 `references/minimax-design-mcp.md`「用户自己在 app 里跑时」。
- **用户说「给我一个可用的提示词」时，交付物就是一段可粘贴提示词 + 首帧图**：先给成品（顶部一行写界面参数 时长/比例/分辨率、标明 @图片1 用哪张），再一行说清机制；不要先铺状态汇报、对比表、流程说明。首帧图从 `clips/<ID>.mp4` 第 0 帧截原分辨率（`ffmpeg -ss 0 -i <clip> -frames:v 1`），用 `hermes send` + `MEDIA:` 发出去。
- **截首帧前必须核对「这条 clip 是哪一条片子」，出图后再逐个道具对图**：多片子工作区里文件名/ID 与剧情对不上是常态，按记忆认定「这是第2集」会把整条提示词写到不存在的场景上（实测把第1集的人行道帧当炸鸡摊用，文案里的不锈钢盆、金条在图上根本不存在，等于又制造一次「无锚点」错误）。顺序固定：先截一帧 → 用画面内容确认（几个人、什么场景、有没有烧进画面的字幕）→ 再以同一 clip 同一时间点出正式首帧 → 把提示词要写的每件道具逐个对照图上是否存在，对不上改文案不改图。被烧上字幕的帧尽量换掉，否则模型会照着重绘文字。
- **用户要「融会贯通 / 创新一条 / 流量为王」时，交付的是一条合成提示词，不是 N 份复刻**：先出机制对照表 + 融合骨架让他拍板，拍板后只写一条（台词沿用原片句式的语感、不自创角色）。三条杠杆分配——转发挂赌约、评论挂有争议的答案、收藏挂小人物反杀——见 `references/viral-fusion.md`。
- **角色先按 IP 命名，再谈外形**：头部片的角色多半自带话题（动漫/游戏角色的拟物化二创），观众的认亲点就是流量入口。识读产物必须带 `ip`（名字 + 出处 + 标志道具的梗）与 `topics`（该条挂的话题标签），查不到写「未溯源」并明说；**禁止用「黑企鹅」「绿企鹅」这类外观名往下写提示词**，那等于把 IP 与话题池一起丢掉。标志道具往往是笑点装置而不是装饰：黑企鹅 + 金链 + 墨镜是《明日方舟》大帝（企鹅物流老板），角色戴着它就是「装大老板」，「低于 1 万的我不吃」这类台词才有落点。同号固定配角也要写名字，别另编一个「新员工绿企鹅」。交付时把账号话题标签（如 #咕咕嘎嘎 #明日方舟终末地）一并给出，那是分发入口——提示词里写名字对模型帮助有限，对发布与认亲是决定性的。做法见 `references/reading_prompt.md`「IP 溯源」。
- **交付 = 把网页本体送到用户手上**：跑完主动把 `对标拆解与视频提示词.html` 发进用户对话（Feishu 用 `hermes send` + `MEDIA:`，回复体内的 MEDIA 不可靠），并明说「本 skill 的标准产物就是这个网页」。网页引用 `references/evidence/` 相对媒体，发出前做成自包含（媒体内嵌 data URI）或连媒体打 zip 并说明；**只发 .md、只报本地路径、或只给压缩包不讲清楚，都算交付失败**。

## 进度汇报口径（用户问「这个任务做的如何了」时）

**先确认「这个任务」确实指本 skill 的流水线任务。** 这句话是通用措辞，并行 session 或会话重置后常常是在问别的项目（本地视频部署、模型调研、字体训练）。判据是 `state.db` 里他最近几条 user 原话（做法见 `hermes-operations` Part 11），不是磁盘上最近改过的目录；对不上就先问一句，别套用下面的口径长篇汇报。

**不要凭对话记忆或上一轮答复回答**——跨 session 后上下文不可信。确认是本任务后，重新实测四件事，再按「工程面 / 数据面 / 还差什么」三段报：

1. `git log --oneline origin/main..HEAD | wc -l` + `git status -sb`：分清哪些 commit 只在本地、远端漂了多少。**汇报/体检时只陈述状态**，不要顺手 rebase/push；但用户明确说「上传仓库 / 推到仓库 / 发我链接」就是授权，见下面「仓库与发布」。
2. `python -m unittest discover -s tests -v`：贴真实用例数与结果，不写「应该没问题」。单测全绿只说明逻辑分支，**不构成产物可用**。
3. 产物面：`ls -lt <workspace>` 看 mtime、读 `references/evidence/dataset.json` 统计条数/时长/播放求和，别抄标题里给人看的数。
4. `python3 scripts/check_deliverable.py <workspace>`：把残余硬伤**主动摆出来**（包括自己上一轮声称修好的项）。用户会逐字复核产物，先自曝强于被指出。

汇报时发现的每一处缺陷都要带定位（文件:行号 / 正则片段 / 症状样例），并单独询问是否授权修改；给出「一行级修 + 补 golden 断言」的具体方案，不要笼统说「我再优化一下」。

## 仓库与发布（含 public 仓库的密钥卫生）

仓库：`https://github.com/Frankynwa/benchmark-video-reverse`（已设为 public；skill 安装目录一份 + 仓库 `benchmark-video-reverse/scripts|references` 一份，两边改完要同步）。

- **用户说「上传仓库 / 推上去 / 发我链接」= 授权推送，不是让你再确认一次。** 推完分支后看 `git rev-list --left-right --count main...<branch>`：若是 `0 N`（main 是祖先、纯 fast-forward），直接 `git checkout main && git merge --ff-only <branch> && git push origin main`，再报提交号与远端校验结果。把「要不要合并到 main」丢回用户会被反问「为什么不合并呢」——0 冲突的快进合并没有需要他决策的变量。
- **只推分支不合并 = 用户打开仓库看到旧代码**：push 完成后必须明说「改动在 `<branch>`，main 还停在 `<sha>`」，否则他会以为没上传成功。
- **设 public 前先扫全历史，0 命中才公开**：`git log --all --pretty=format: --name-only --diff-filter=A | sort -u` 查敏感文件名（`.env`/`secret`/`token`/`.pem`/`id_rsa`/`cookie`），再对 `git rev-list --all` 的每个版本 `git grep -E` 扫 `sk-…`/`api_key=`/`Bearer …`/`password=` 形态。公开之后每次提交前都要扫——私有仓库误提交还能改，公开的会被立刻抓取。
- **仓库里不许写死对标账号的 token / 主页 URL / 账号名**（`collector.py` 的 `USER_URL` 默认值曾带着头条用户 token）。一律走 `BENCHMARK_USER_URL` / `BENCHMARK_ACCOUNT` 环境变量；缺参数时在函数里 `raise SystemExit` 给可复制示例，**不要写模块级**——模块级 raise 会让 `import collector` 的 `app.py` 与单测一起崩（实测 11 个用例 ERROR）。
- 只改当前版本时，明确告诉用户「历史提交里那条仍可被翻到」；彻底清历史要 `git filter-repo --replace-text` + 强推，会改写全部 commit hash、已 clone 的副本强行分叉，必须先说明代价、拿到明确同意再动，并先 `git bundle create` 备份。清完**用全新匿名克隆逐 revision grep blob** 验证（`git log -S` 只报出现次数变化，字符串留在每个提交里也照样印 0 命中），并如实告知残留：强推后旧 commit 仍可按 SHA 访问（GitHub 保留不可达对象），只有 Support purge 或删库重建能真正清掉。可复制的完整步骤在 `github` skill 的 `references/repo-management.md`「Making a repo public」。
- 隐私复扫用一次性 Python 遍历 `git ls-files` 比单条 grep 可靠：同时查 Windows 用户路径、`Administrator`、抖音 `sec_uid`、手机号、飞书 `ou_/oc_` id、`app_secret`、本地端口；结论以「匿名视角」验证——`raw.githubusercontent.com/<owner>/<repo>/main/<path>` 匿名拉取后复扫，才是所有人都能看到的版本。

## 平台适配（2026-11 实测）

- 抖音 Web 未登录是全面登录墙（主页作品流「服务异常」、搜索页空白、iesdouyin 分享页 302 回桌面版），但**不等于取不到片**：真实浏览器开单条 `douyin.com/video/<19位ID>`，读 `video.currentSrc` 拿到 `douyinvod` 直链后立刻 curl 下载，作者身份从 `douyin.com/user/<sec_uid>` 的 `innerText` 读；完整步骤见 `references/cross-platform-sources.md`「抖音取数可用路由」。**别默认「抖音只能换 B 站同款」**——B 站同款（yt-dlp bilibili，未登录 480p）是备份路径。抖音不显示播放量 → `view_count` 留 `None`，产物印「播放未采集」。
- B 站精确互动数据免登录可得：`api.bilibili.com/x/web-interface/view?bvid=<BV>` 返回 view/like/coin/favorite/share/reply/danmaku，直接进 dataset.json。
- B 站搜索 API（yt-dlp `bilisearch` 或 web search）未登录会 412 反爬：改走 web_search 找候选 UP 与分集 BV 号，再逐条 `yt-dlp <BV链接>` 下载。B 站沙雕动画多为 30 分钟合集，单集短片找 AI 短剧类 UP（15–60s，或切前 35s 段）。
- 长视频（>16s）识读：grids_half 图数 = ceil(帧数/16)×2，超过 8 张按时间分段派多个代理，各写 `half_one_<ID>_p<N>.json`（带 `part` 字段，时间写绝对时间码）——`merge_half_notes` 会自动按时间聚合 `_p<N>` 分段（拼 beats/subtitles/cuts、后段补 ending/hook），但仅当该 id 没有完整 `half_one_<ID>.json` 时才补；完整条目优先，分段不覆盖。
- 交付禁词自查：grep 「分模」会误伤「部分模糊」，命中要按词边界复查。

## 资源

- `scripts/bootstrap.py` — 安装骨架 / 分阶段运行
- `scripts/pipeline/` — 采集、抽帧、Hypit、合并、生成、快照、服务脚本（原样复制到目标工作区）
- `scripts/static/` — 离线网页前端三件套（index.html / style.css / app.js）
- `references/workflow.md` — 完整流程、环境、踩坑与验证清单
- `references/cross-platform-sources.md` — 非头条平台（抖音/B站）的取数路由、平台墙现状与爆款判定口径
- `references/viral-fusion.md` — 多爆款机制提炼与合成（流量分型、三杠杆、融合交付顺序）
- `references/reading_prompt.md` — 单条视频识读 agent 的 prompt 模板
- `references/schema.md` — visual_notes_half.json 字段结构与示例
- `scripts/pipeline/check_speakers.py` — 说话主体体检（合并后、生成前必跑）
- `scripts/pipeline/multi_account.py` — 多账号检索结果打分 + 视频质量筛选（播放/点赞/评论）
- `scripts/pipeline/fetch_selected.py` — 下载入选新视频
- `scripts/pipeline/merge_accounts.py` — 新账号视频并入 dataset（带账号归属/热度分）
- `scripts/pipeline/audit_notes.py` — 识读抽检对账（盲读复核 vs 原识读，字幕/归属两维一致率）
- `scripts/check_deliverable.py` — 交付前文本级自检（空时间占位/空括号/伪实测矛盾/播放合计/角色未溯源/缺发布话题，退出码 1=不许交付）；仓库与 skill 各一份，改完两边都同步
- `references/style-transfer-routes.md` — 画风复刻三路线调研（纯文本 vs 参考图/元素库；生成式无像素级复刻，可靠路径=主体锚定+真人手部实拍合成）
- `references/minimax-design-mcp.md` — 本地 minimax-design MCP 出片链路（H3 参数实测差异、execute 直接计费、中文必须 \u 转义、项目上下文 per-connection）
- `references/minimax-api-direct.md` — 官方 REST API 直连（$/输出秒公开单价、首帧 base64 内嵌、i2v 不传 ratio、型号与 12s 实价、768P→2K regeneration）
- `scripts/minimax_mcp.py` — 本地 HTTP MCP 的最小 JSON-RPC 客户端（每次调用自带 handshake + open_project，可直接改 URL 复用）
- `scripts/h3_rest.py` — 官方 API 出片脚本（默认 dry-run 只报价，`--send` 才提交）
