# visual_notes_half.json 字段结构

这是唯一的视觉事实源。生成器 `seedance_prompt.py` 与 `analyzer.py` 都从这里取数；查不到的条目才回退到旧的 1s 网格识读。

## 顶层

JSON 数组，每个元素对应 `dataset.json` 里的一条视频，用 `id` 对齐。合并脚本按 dataset 顺序输出，并保护已有的人工核准条目（`_manual` 标记不被覆盖）。

## 单条字段

| 字段 | 类型 | 用途 |
|---|---|---|
| `id` | str | 视频 ID，与 dataset 对齐 |
| `scene` | str | 场景一句话，进提示词 BASE/镜头 |
| `roles` | str | 角色与显著特征、常拿道具，进提示词 BASE |
| `props` | str | 可见道具清单（含颜色/文字），进提示词与约束 |
| `subtitles` | list[{t, text}] | 0.5s 逐格字幕，按时间顺序；相邻重复只留第一次 |
| `beats` | list[{from, to, action, lines, camera}] | 3–6 段真实剧情推进，`lines` 是带 `who` 的逐字台词 |
| `cuts` | list[str] | 明显硬切时间点；有则提示词写「镜头2」 |
| `ending` | str | 最后一格画面，用于镜头2描述 |
| `hook` | str | 真实反转整句，直接作为网页爆点 `hook_short` |

## 消费点

- `seedance_prompt.py`：`half_notes()` 加载 → `build_strict_from_half()`（2.0 投喂版，对白按 beats 真实阶段分配、硬切写镜头2）、`build_from_half()`（完整档案版，带时间码）。
- `analyzer.py`：`real_hook()` 取 `hook` → `content` / `hook_short` / `hook_analysis`；`content_detail()` 用 beats + subtitles + cuts 生成五模块详解。

## 最小示例

```json
{
  "id": "7705621838088372258",
  "scene": "便利店冷饮冰柜前，单一固定机位，上半角色下半冷柜",
  "roles": "黑发金链企鹅连体服娃娃、绿色恐龙头套娃娃抱西瓜；真人只从画外伸手指",
  "props": "红色「再来一瓶」瓶盖、绿色「谢谢惠顾」瓶盖、冷柜饮料、西瓜；结尾冷柜铺满几十枚绿白瓶盖",
  "subtitles": [
    {"t": "0.5s", "text": "老妹我不认识字"},
    {"t": "13.0s", "text": "还好我们没扔"}
  ],
  "beats": [
    {"from": "0.0s", "to": "2.5s", "action": "企鹅递瓶盖装作不识字请店员看",
     "lines": [{"who": "企鹅娃娃", "text": "老妹我不认识字"}], "camera": "固定机位"},
    {"from": "13.0s", "to": "15.1s", "action": "硬切：冷柜铺满瓶盖，两娃娃得意",
     "lines": [{"who": "企鹅娃娃", "text": "还好我们没扔"}], "camera": "固定机位硬切"}
  ],
  "cuts": ["13.0s"],
  "ending": "冷柜由两枚瓶盖硬切成铺满几十枚绿白瓶盖",
  "hook": "店员以为两个娃娃不识字好糊弄，结果人家攒了一整柜瓶盖来兑奖"
}
```
