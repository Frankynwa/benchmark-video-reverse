# 完整流程、环境与踩坑

## 数据流总览

```
对标账号主页 URL
  └─ collector.py（Playwright 渲染 SPA → DOM 提卡片 → yt-dlp 下载 → ffprobe/ffmpeg 实测）
       └─ references/evidence/dataset.json + clips/*.mp4 + grids/*.jpg + meta/*.json
            └─ frame_probe.py --step 0.5 → grids_half/*.jpg（每 8s 一张 scene+sub，带时间码）
                 └─ auto_probe.py --id <id> → tmpdata/auto_notes_<id>.json（切点+ASR 草稿+OCR，机器预识读）
                      └─ agent 逐条识读 ViewImage（机器草稿作参照，画面证据优先）→ <workspace>/tmpdata/half_one_<id>.json
                      └─ merge_half_notes.py → visual_notes_half.json（唯一视觉事实源）
                           └─ seedance_prompt.py + analyzer.py → analysis.json
                                └─ snapshot.py → 两份 HTML + Markdown
```

可选存档支线：`hypit_probe.py`（`hypit media probe` / `boundaries`）→ `hypit_reverse.py`（SVML）→ `check_svml.py`。仅后端存档，不进网页。

## 各脚本职责与命令

| 脚本 | 输入 | 输出 | 命令 |
|---|---|---|---|
| `collector.py` | 账号 URL（环境变量） | dataset.json / clips / grids / meta | `python3 server/collector.py --limit 24 --scrolls 8` |
| `frame_probe.py` | clips/*.mp4 | grids_half/*.jpg | `python3 server/frame_probe.py --all --step 0.5 --workers 4` |
| `auto_probe.py` | clips/*.mp4 + grids_half/ | tmpdata/auto_notes_* + auto_draft_* | `python3 server/auto_probe.py --all` |
| `merge_half_notes.py` | <workspace>/tmpdata/half_one_*.json | visual_notes_half.json | `python3 server/merge_half_notes.py` |
| `check_speakers.py` | visual_notes_half.json | 可疑主体清单（人工复核） | `python3 server/check_speakers.py --strict` |
| `analyzer.py` | dataset.json + visual_notes_half.json | analysis.json + Markdown | `python3 server/analyzer.py` |
| `snapshot.py` | dataset.json + analysis.json + static/ | 两份 HTML + Markdown | `python3 server/snapshot.py` |
| `app.py` | 同上 | 本地服务 8777 | `python3 server/app.py --port 8777` |

采集单独跑：`bootstrap.py <ws> --run collect`；抽帧+生成：`--run all`；只生成：`--run build`。

## 环境

- 采集用带 Playwright 的 Python：`python3 server/collector.py`（依赖 playwright + Chromium，headless）；其余脚本 `python3` 即可（需 Pillow）。
- `ffmpeg` / `ffprobe` / `yt-dlp`：优先 PATH（`shutil.which`），可用 `BENCHMARK_FFMPEG` / `BENCHMARK_FFPROBE` / `BENCHMARK_YTDLP` 覆盖。
- 采集发布日期过滤用滚动窗口（默认 30 天）：`BENCHMARK_RELEASE_SINCE=YYYYMMDD` / `BENCHMARK_RELEASE_DAYS=<int>` 可覆盖。**别用固定月份/日期常量做过滤**——跨期后采集结果静默变 0 且不报错。
- 跨脚本临时交换文件统一放 `<workspace>/tmpdata/`（可用 `BENCHMARK_TMP` 覆盖）：识读落盘 `half_one_<ID>.json`、检索候选 `account_candidates.json` 等。
- Seedance 方言参考（本机）：`<skills>/short-drama-video-prompts/references/seedance-2.0.md`、`<skills>/seedance2-skill-zh/SKILL.md`。
- Hypit 工程根需 `package.json` 含 `"hypit":{"project":true}`，校验 `hypit check <file>.svml --project <root>`。
- 机器预识读三件套：`pip install faster-whisper scenedetect rapidocr-onnxruntime`（PyAV 必须 <19，faster-whisper 1.2.1 的 decode_audio 与 PyAV 19 签名不兼容）。whisper 模型用 `BENCHMARK_WHISPER_MODEL` 指向本地目录；HF 链路 HEAD 请求被代理掐死时（hub 报 "check your connection"），用 `curl -sL` 纯 GET 手动拉仓库文件到目录即可。
- Windows 环境实测配方（2026-11）：`python3 -m pip install --user playwright`（官方源；tsinghua 镜像无此包）→ `PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright/ python3 -m playwright install chromium`（npmmirror 镜像下载）→ hypit CLI：`npm install -g --allow-scripts=koffi,esbuild @hypit/hypit`（npm 新版默认拦截 koffi/esbuild 安装脚本，不放行则原生模块不可用）。

## 关键踩坑（都踩过，别重犯）

1. **1s 网格不能做逆向依据**：会漏掉硬切（曾把 13.0s 冷柜铺满瓶盖的硬切判成"一镜到底"）、把 12 句台词压成 3 句并全塞开头。必须以 0.5s 网格为准。
2. **后台 agent 并发必挂**：6 个后台识读任务全部 `400 connect ECONNREFUSED ...workbuddy-pac-*.sock`，零落盘。改用前台 agent、每条一个、读完立即写独立文件。
3. **一组塞多条会互相拖慢**：一组 6 条的前台 agent 只落盘 1 条。改成"每条一个 agent"，一次并行 9 个，全部落盘。
4. **内嵌 JSON 的 `</` 必须转义**：SVML 源码含 `</script>`，不转义会提前闭合宿主脚本；`snapshot.py` 里用 `.replace("</", "<\\/")`。
5. **字数上限是建议不是硬约束**：官方「中文 ≤500 字」不要当上限砍内容；用户明确无上限。
6. **爆点别用标题猜**：`guess_hook(clean_title)` 会产出"占便宜翻车"这类泛化标签，与真实剧情无关。必须用逐格 hook 整句。
7. **字数统计脚本口径**：校验台词覆盖时，按 subtitles 里的真实句子逐条 `in` 提示词判断（先剥双语翻译段（…）/(…) 与标点再做包含匹配），别用平均命中数误报。
8. **URL 参数**：头条主页是 SPA，curl 拿不到；必须 Playwright 渲染。视频页需发媒体请求，`yt-dlp --dump-single-json` + 下载更稳。
9. **时长配对**：按整页文本时长块顺序配对，别按标题猜；曾滚入 2022 年无关老视频。
10. **说话主体按动作判，不按道具判**：举手机的手通常全程不说话；贴耳张嘴的角色才是说话人。曾把 4 句台词全标给「拍摄者（手机持有者）」，实际说话人是假装打电话的企鹅。拟声（嘎嘣）、屏幕文字（微信消息）、摊位标语都不能当 `who`；真人在画外开口写「画外真人」。合并后必跑 `check_speakers.py`，HARD 项必须回帧修正。
11. **账号名相似 ≠ 同类内容**：用户搜索「企鹅/恐龙玩偶」会混入「小企鹅Stella」（萌娃号）、「PNSO恐龙大王」（玩具号）、「企鹅电竞」（电竞号）。必须逐个进主页看卡片标题，只保留真做同类玩偶短剧的账号，否则筛选出的"热门视频"全是无关内容。
12. **账号打分要用实测值**：`accounts_candidates.json` 里的 `related` 是初判值，采集后用 `videos_total` 真实数重算账号分，否则 2.4 万粉的号会排在 437 粉的号后面。
13. **平台 Video ID 必须完整 19 位**：头条 ID 如 `7651583412759134259`，截断取前 10 位只用于日志显示，下载/识读/grids 文件名必须用完整 ID，否则找不到片源。
14. **扩大检索要换关键词族**：只搜「咕嘎」会漏号。分三族轮换：`咕嘎X`（小剧场/很忙/日常/动漫）、`企鹅/恐龙/玩偶 + 搞笑短剧`、`明日方舟终末地 + 搞笑/二创/AI`。每族 6-8 个词，分批跑（一个浏览器实例约 8 词，超过会 OOM exit 137）。
15. **识读 agen 的脏数据要在体检前规范化**：agent 偶尔把 `cuts` 写成对象数组（`{"at":"8.5s","desc":...}`）而非字符串，`'、'.join(cuts)` 会抛 TypeError；还有 `subtitles`/`lines` 里的「看不清」占位会被体检判成漏标台词。合并后先规范化 cuts 为字符串、清除「看不清」占位，再跑 `analyzer.py`。
16. **前端卡片海报由 frame_probe 自动补**：`frame_probe.py` 抽帧后会给每条片源幂等地生成 `grids/<id>.jpg` + `thumbs/<id>.jpg` 首帧海报。只有「只跑 collector 不跑 frame_probe」的路径才需要手动 `ffmpeg -vframes 1` 补，否则前端卡片 404。
17. **analyzer 必须透传账号字段**：`videos.append()` 里要带上 `account`/`heat_score`/`view_count`/`like_count`，否则前端账号筛选拿到空值，全部归到「?」。

## 验证清单（交付前逐条过）

- [ ] `visual_notes_half.json` 条数 = dataset 视频数；每条有 beats / subtitles / hook
- [ ] `python3 server/check_speakers.py --strict` 无 HARD 项（说话主体无误标）
- [ ] 爆点字段 `hook_short` 逐条等于 `visual_notes_half.json` 的 `hook`（36/36）
- [ ] 提示词含真实逐字台词；有硬切的条目写出"镜头2"
- [ ] 陶瓷/开模/分模/釉 零命中；无精确时间戳；无「500 字」表述
- [ ] Playwright 实测网页：卡片数正确、爆点整句、内容详解带时间线、两版切换正常、无 JS 错误
- [ ] 本地服务 `/api/dataset` 返回新字段、`/api/export/md` 返回 200
