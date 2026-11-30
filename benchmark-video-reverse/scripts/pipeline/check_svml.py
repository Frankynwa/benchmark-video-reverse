#!/usr/bin/env python3
"""批量校验 Hypit 逆向产出的每份 Author Source 能否通过 hypit check。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted(f for f in (ROOT / "hypit" / "svml").glob("*.svml") if not f.name.startswith("_"))
ok, bad = 0, []
for f in FILES:
    r = subprocess.run(
        ["hypit", "check", str(f.relative_to(ROOT)), "--project", "hypit", "--json"],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        d = {"ok": False, "error": (r.stdout + r.stderr)[:200]}
    if d.get("ok"):
        ok += 1
    else:
        bad.append((f.name, (d.get("error") or {}).get("message") if isinstance(d.get("error"), dict) else d.get("error")))
print(f"hypit check: {ok}/{len(FILES)} 通过")
for name, err in bad[:8]:
    print("  FAIL", name, err)
(ROOT / "references" / "evidence" / "svml_check.json").write_text(
    json.dumps({"passed": ok, "total": len(FILES),
                "failed": [n for n, _ in bad]}, ensure_ascii=False, indent=1),
    encoding="utf-8",
)
