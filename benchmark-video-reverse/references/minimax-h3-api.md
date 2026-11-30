# MiniMax H3 直连出片（API / MCP 实测记录）

把逆向产出的提示词真正变成片子的最后一步。以下全部是 2026-12 实测 + 官方文档核对的结果，不是推测。

## 一、三条可用通路

| 通路 | 端点 | 计费 | 提示词是否会被改写 | 事前报价 |
|---|---|---|---|---|
| **本地 Design MCP**（MiniMax Design 客户端自带） | `http://127.0.0.1:18810/mcp` | Design 积分 | **会**（Agent 会扩展/改写） | ❌ 只有 `execute` 之后才知道 |
| **官方 REST API**（推荐） | `https://api.minimaxi.com/v2/video_generation`（国内）<br>`https://api.minimax.io`（海外） | 美元 / 输出秒 | 否，原样直发 | ✅ 公开单价 × 秒数 |
| 官方 `minimax-mcp` / `mmx-cli` | `uvx minimax-mcp` | 同 REST | 否 | ✅ |

国内与海外是**两套不互通的账号**；Design 的积分账号也**不等于**开放平台 API 账号。

## 二、Design MCP 的真实形状（实测）

28 个工具，调用顺序有强约束：`list_projects` → `open_project`（或 `create_project`）→ `capability_list` → `execute` → `task_wait` → `get_output`。项目上下文是**会话级**的，每个新会话都要重新 `open_project`。

- 首帧不能直接给路径：要 `deliver`（`sources:[{path}]` → Resource）→ `execute` 的 `references:[{resourceId}]`，且 `output` 必须声明 Composition 与 placement。
- 工具返回的中文可能被服务端按非 UTF-8 解码成乱码；**请求体全部用 `json.dumps(..., ensure_ascii=True)` 发送**（`\uXXXX` 转义）可规避。
- **`confirm_cost` 不一定会被调用**：项目自动批准时，`execute` 直接进入 `running` 并返回 `billing.estimatedCredits`，等于**提交即扣费**。不要假设有报价闸。

## 三、官方 API 的形状（推荐路径）

```python
POST /v2/video_generation
{
  "model": "MiniMax-H3",            # 或 -Highspeed / -Lite / -Max / -Max-Turbo / -NC
  "content": [
    {"type": "text", "text": "<提示词原样>"},
    {"type": "image_url",
     "image_url": {"url": "data:image/jpeg;base64,<...>"},
     "role": "first_frame"}          # 尾帧用 role=last_frame
  ],
  "resolution": "768P",              # 480P / 768P / 2K（部分型号不支持 2K）
  "duration": 12,                    # 整数，4–15s
  "generate_audio": true
}
# 图生视频不要传 ratio：比例由首帧图决定（官方要求恒为 adaptive，显式传会被拒）
# 异步：返回 task_id → GET /v2/query/video_generation?task_id=...
```

要点：
- **首帧可直接 base64 内嵌**（`data:image/jpeg;base64,...`），请求体上限 64MB，139KB 的图 base64 后约 190KB —— 不需要任何上传/资源库步骤。
- 每个 task 前 5 张输入图免费，音频输入免费。
- 768P → 2K 可用 `MiniMax-H3-Regeneration`（$0.05/秒）单独放大，比直接出 2K 更划算（可只放大合格的候选）。

## 四、公开单价（$ / 输出秒，12 秒实算）

| 型号 | 分辨率 | 单价 | 12s |
|---|---|---|---|
| MiniMax-H3 | 2K | 0.13 | $1.56 |
| MiniMax-H3 | 768P | 0.08 | $0.96 |
| MiniMax-H3-Highspeed | 768P | 0.06 | $0.72 |
| MiniMax-H3-Lite | 768P | 0.04 | $0.48 |
| MiniMax-H3-Max-Turbo | 768P | 0.04 | $0.48 |
| MiniMax-H3-NC（三方） | 768P | 0.03 | $0.36 |
| MiniMax-H3-NC | 480P | 0.022 | $0.26 |

对照：Design 一条 12s/768P 扣 **840 积分**，约等于 $0.92 —— 与官方 768P 单价基本对齐，没加价，但也没有低价档可选。

`scripts/pipeline/h3_rest.py` 内置上表，`--dry-run`（默认）只算钱不发请求，`--send` 才真扣费。

## 五、H3 提示词方言（和 Seedance 完全不同）

结构字段英文，中文台词只出现在 `<d>` 里：

```text
integrated_multimodal_description: [Shot 1] ... <Subject 1> (S1) is ... <d>[Chinese] 逐字台词</d> ...
[Shot 2] At 00:08.400, ...
overall_soundscape: ...
non_diegetic_music: N/A
```

- 只挂首帧 = three-case 结构（上面三段）；一旦挂身份图/场景图 = full-reference 六段结构。
- **首帧里没有的角色不要写**：`first-last-frame` 最多 2 张图，挂不了身份板，纯文字描述的新角色必崩。要加配角必须先有定妆帧，改走 reference 六段。
- 对白预算：中文约 **4.1 可发声字/秒**；首帧模式常在 1.3–2.4s 才开口，12 秒实际可塞约 40 字以内。
- 需要渲染具体数字/文字的道具（价签、编号）别写进提示词，文字渲染是弱项，改后期贴。

## 六、踩过的坑（都是花钱买的）

1. **不报备就提交**：Design MCP 自动批准，一次 12s/768P = 840 积分，无法拦截。涉及计费的调用必须先算出价格给用户确认。
2. **角色写成外观名**：把「咕咕嘎嘎」写成 "black penguin mascot"，提示词和发布侧同时丢掉 IP 流量（详见 `references/reading_prompt.md` 的 IP 溯源节）。
3. **首帧里没有的角色硬写**：新角色只靠文字描述，体型/配色/脸全漂。
4. **台词按 Seedance 密度写**：60 多字塞 12 秒，H3 会吞词。
5. **默认分辨率是 2K**：不显式写 768P，成本直接翻 1.6 倍。
