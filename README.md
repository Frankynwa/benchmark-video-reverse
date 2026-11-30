# 对标视频逆向 · Skill 全集

一套完整的「抓取对标账号视频 → 0.5s 逐帧逆向 → Seedance 2.0 提示词/爆点 → 离线网页交付」流水线 skill 合集。

## 包内 skill 清单

| 目录 | 作用 | 在本流程中的角色 |
|---|---|---|
| `benchmark-video-reverse/` | 主 skill：采集 → 抽帧 → 识读合并 → 生成 → 网页 | 总调度入口，`scripts/bootstrap.py` 一键装骨架、分阶段跑 |
| `hypit/` | Hypit 官方 skill：media probe / boundaries / SVML 校验 | 实测切点、静音、生成后端存档的 `.svml` |
| `hypit-seedance-kits/` | Hypit 官方 `@hypit/seedance-kits` 数据包 | `speaker-v1.svs` 等块结构来源（档案版提示词骨架） |
| `short-drama-video-prompts/` | Seedance 2.0 / 2.5 方言规范 | `references/seedance-2.0.md`：@图片绑定、镜头序号、逐字对白、声音标记 |
| `seedance2-skill-zh/` | 即梦 Seedance 2.0 中文提示词指南 | 字幕/时长/画幅等约束的中文依据 |
| `seedance2-skill/` | Seedance 2 原版 skill（含中英双语） | 官方提示词写法参考 |
| `playwright-browser-automation/` | Playwright 浏览器自动化 | 采集头条 SPA 页面、渲染动态内容 |
| `playwright-scraper-skill/` | Playwright 抓取规范 | 采集阶段的反爬与等待策略参考 |

## 安装

把需要的目录整体复制到 agent 的技能目录（Hermes：`<hermes>/skills/`；WorkBuddy：`~/.workbuddy/skills/`），新开会话即可触发。主入口是 `benchmark-video-reverse`。

## 环境依赖

- Python 3 + Pillow + playwright（+ Chromium）；`ffmpeg` / `ffprobe` / `yt-dlp` 在 PATH
- 可选存档支线：hypit CLI（`npm install -g --allow-scripts=koffi,esbuild @hypit/hypit`）
- Windows 实测安装配方与跨平台约定（临时交换文件统一 `<workspace>/tmpdata/`，`BENCHMARK_TMP` 可覆盖）见 `benchmark-video-reverse/references/workflow.md`

## 关键踩坑（已固化进主 skill 文档）

- 说话主体**按动作判、不按道具判**：举着手机的第一人称拍摄者通常全程不说话，真正说话的是贴耳打电话/张嘴的角色。生成器已加防御性归一化。
- 后台 agent 并发会 `ECONNREFUSED` 零落盘，识读必须前台、每条一个文件
- 1s 网格会漏掉关键硬切，逆向依据必须用 0.5s 网格
- 爆点不能用标题猜，必须取逐帧识读的真实反转整句
- SVML 含 `</script>`，内嵌 HTML 时须转义成 `<\\/`
- Seedance 2.0 响应「镜头1：」序号、不响应时间码；500 字是建议不是硬上限
- 提示词不强调陶瓷 / 开模 / 釉等工艺约束
