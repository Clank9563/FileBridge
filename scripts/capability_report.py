"""從程式碼產生轉換能力矩陣（Markdown），確保文件與實際白名單一致。

用法：python scripts/capability_report.py [輸出檔]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from universal_converter.converters import build_registry  # noqa: E402
from universal_converter.core.conversion_matrix import get_policy  # noqa: E402
from universal_converter.models.enums import CapabilityStatus as S, DocFormat as F  # noqa: E402
from universal_converter.utils.environment import collect_environment  # noqa: E402

SYMBOL = {S.ENABLED: "✅", S.ENABLED_WITH_WARNING: "⚠️", S.DISABLED: "—"}


def render() -> str:
    reg = build_registry(collect_environment())
    fmts = list(F)
    lines = ["# 轉換能力矩陣（列：來源，欄：目標）", "",
             "✅ ENABLED　⚠️ ENABLED_WITH_WARNING　— DISABLED　· 相同格式", "",
             "| 來源 \\ 目標 | " + " | ".join(f.value.upper() for f in fmts) + " |",
             "|---|" + "---|" * len(fmts)]
    for s in fmts:
        cells = ["·" if s == t else SYMBOL[reg.get_capability(s, t).status] for t in fmts]
        lines.append(f"| **{s.value.upper()}** | " + " | ".join(cells) + " |")

    summary = reg.summary()
    lines += ["", "## 統計（不含相同格式，共 156 組）", ""]
    lines += [f"- {st.value}：{summary[st]}" for st in S]

    lines += ["", "## 各組合明細", "", "| 組合 | 狀態 | 原因 / 警告 | 測試依據 |", "|---|---|---|---|"]
    for s in fmts:
        for cap in reg.targets_for(s):
            pol = get_policy(s, cap.target)
            note = cap.reason or "；".join(cap.warnings)
            tag = "（計畫中）" if pol.planned else ""
            evidence = "<br>".join(pol.evidence) or "—"
            lines.append(f"| {s.value.upper()} → {cap.target.value.upper()} | {cap.status.value}{tag} | {note} | {evidence} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = render()
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
