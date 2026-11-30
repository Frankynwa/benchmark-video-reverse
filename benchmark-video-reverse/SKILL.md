---
name: benchmark-video-reverse
description: 从对标短视频账号批量获取热门视频，按 0.5 秒抽帧逆向真实剧情/台词/硬切/笑点，生成可直接投喂 Seedance 2.0 的完整提示词与爆点，并交付自包含离线网页 + Markdown。当用户要求「抓取对标账号视频」「逆向视频提示词」「扒视频做网页」「把这套视频逆向流程打包/复用」或需要采集头条系视频、逐帧识读、Seedance 提示词生成时使用本 skill。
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

## 何时使用

- 用户给出对标账号主页 URL（或沿用内置示例账号），要求抓取热门视频
- 要求逆向每条视频的提示词、爆点、内容，并集中展示到一个网页
- 要求复用/打包这套视频逆向流程

## 环境依赖（运行前先确认）

- Python 3 + Pillow（`import PIL`），Playwright Python 包 + Chromium（仅采集阶段用）
- `ffmpeg` / `ffprobe`、`yt-dlp` 在 PATH 或 `~/.local/bin`；可用环境变量覆盖：
  - `BENCHMARK_USER_URL` 对标账号主页 URL，`BENCHMARK_ACCOUNT` 账号名
  - `BENCHMARK_FFMPEG` / `BENCHMARK_FFPROBE` / `BENCHMARK_YTDLP` 可执行文件路径
- 采集只取公开可见内容，不绕过登录/付费墙；素材仅作节奏观察，不进生成输入。
- 详情与踩坑见 `references/workflow.md`。

## 工作流（严格按顺序）

### 步骤 1：安装骨架

```bash
python3 <skill>/scripts/bootstrap.py <workspace>
```

把 `scripts/pipeline/*.py` 装到 `<workspace>/server/`，前端装到 `<workspace>/server/static/`，并建好 `references/evidence/{clips,grids,grids_half,meta,hypit}`、`hypit/svml`。所有后续脚本必须在 `<workspace>` 下、以 `server/xxx.py` 路径运行——脚本用 `Path(__file__).parent.parent` 定位项目根，换位置会找不到数据。

### 步骤 2：采集视频（后端）

```bash
cd <workspace>
BENCHMARK_USER_URL='<主页URL>' BENCHMARK_ACCOUNT='<账号名>' \
  python3 server/collector.py --limit 24 --scrolls 8
```

产出 `references/evidence/dataset.json` + `clips/*.mp4` + `grids/*.jpg` + `meta/*.json`。用户没给账号时沿用内置示例账号，并在交付里说明来源。

也可一步安装并采集：`python3 bootstrap.py <workspace> --run collect`。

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

产出 `grids_half/<id>_scene_1.jpg`、`_scene_2.jpg`（整幅 4×4，每格 0.5s，左上黄字时间码）和 `grids_half/<id>_sub_1.jpg`、`_sub_2.jpg`（下半部放大，专读字幕）。

**绝对不要用 1s 网格（`grids/`）做逆向依据**：会漏掉硬切、字幕换句、道具递换，把不同时刻拼成错误剧情。`grids/` 仅网页展示用。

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

1. 每条视频派 **1 个 agent**，读 4 张 `grids_half` 图（scene_1/2 + sub_1/2）。
2. 用 **前台 agent**（不要后台并发——后台任务会因连接错误 ECONNREFUSED 整批失败）。
3. 一条读完 **立即** 写 `<workspace>/tmpdata/half_one_<id>.json` 落盘，不要攒着整批最后写。
4. 一次可并行派 9 个前台 agent（每条独立文件，互不覆盖）；实测可行。
5. 识读 prompt 模板见 `references/reading_prompt.md`，必须逐字抄字幕、按真实时间分配台词、记录道具文字/数量突变、定位最后一格笑点。

识读产物字段与合并规则见 `references/schema.md`。

### 步骤 5：合并 + 说话主体体检 + 生成 + 交付

```bash
python3 server/merge_half_notes.py   # <workspace>/tmpdata/half_one_*.json → visual_notes_half.json
python3 server/check_speakers.py    # 说话主体体检，必跑：列出可疑 who 供人工复核
python3 server/analyzer.py           # → analysis.json（内容/爆点/提示词）
python3 server/snapshot.py           # → 两份 HTML + Markdown
```

**说话主体体检不可跳过**：它专门拦「举手机的人被当成说话人」「拟声/标语/微信消息被当成说话人」「同一句台词标给多人」这类错误。有 HARD 项时回 0.5s 网格复核并修正 `visual_notes_half.json`，确认无 HARD 后再生成。真人对白/字幕归属规则见 `references/reading_prompt.md`。

也可一步：`python3 bootstrap.py <workspace> --run build`（已内置体检步骤）。

可选本地服务：`python3 server/app.py --port 8777`（前端只读 API 与 `/media/*`）。

## 交付口径（用户偏好，务必遵守）

- 页面每条只给三块：**内容详解 / 爆点 / 一段完整 Seedance 2.0 提示词**；不展示推理链、证据等级、来源说明、改编方向列表。
- 爆点必须是逐格读到的真实反转整句，禁止用标题猜；网页整句显示，不拆标签+尾巴。
- 提示词忠实复刻原片，**不强调陶瓷/开模/釉/R 角**；无 500 字上限，场景/道具/动作/台词全保留。
- Seedance 2.0 方言：`@图片1 作为首帧`（每次提及重复绑定）、`镜头1：`/`镜头2：` 序号（**不写时间戳**）、`{角色用中文说：“逐字台词”}`、`<声音>`、`（音乐）`、`【字幕】`；不出现写实人脸。
- 官方「中文 ≤500 字」是建议值不是硬上限；页面与文档不得出现「≤500 字」表述。
- `hypit/svml/` 与 `hypit check` 只作后端存档，网页不展示、不提供复制按钮。
- 提示词模板中性化：机位/表演/音频段一律从识读数据派生，禁带示例剧设定（`柜台/冷柜`、`企鹅娃娃`、`店员在画外` 曾污染非目标题材的提示词）；投喂版出口统一消洗绝对时间码（2.0 只响应镜头序号），档案版保留实测时间码。dataset 条目带 `"ref_video": true` 时输出「参考 @视频1 的运镜/动作」重复绑定句式（全模态参考模式）。

## 资源

- `scripts/bootstrap.py` — 安装骨架 / 分阶段运行
- `scripts/pipeline/` — 采集、抽帧、Hypit、合并、生成、快照、服务脚本（原样复制到目标工作区）
- `scripts/static/` — 离线网页前端三件套（index.html / style.css / app.js）
- `references/workflow.md` — 完整流程、环境、踩坑与验证清单
- `references/reading_prompt.md` — 单条视频识读 agent 的 prompt 模板
- `references/schema.md` — visual_notes_half.json 字段结构与示例
- `scripts/pipeline/check_speakers.py` — 说话主体体检（合并后、生成前必跑）
- `scripts/pipeline/multi_account.py` — 多账号检索结果打分 + 视频质量筛选（播放/点赞/评论）
- `scripts/pipeline/fetch_selected.py` — 下载入选新视频
- `scripts/pipeline/merge_accounts.py` — 新账号视频并入 dataset（带账号归属/热度分）
