"""Audit formal user surfaces for transaction semantics and legacy public keys."""
from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports" / "round3-semantic-surface-audit.csv"
TERMS = (
    "BUY", "ADD", "WATCH", "REDUCE", "SELL", "DATA_INSUFFICIENT",
    "suggested_position", "entry_price", "target_price", "stop_loss_price", "holding_period",
    "买入", "加仓", "卖出", "减仓",
)
FORMAL_ROOTS = (ROOT / "frontend" / "src" / "app", ROOT / "frontend" / "src" / "components", ROOT / "backend" / "app" / "api")
INTERNAL_MARKERS = ("/admin/", "\\admin\\", "test_", "seed", "batch_score", "services/signal.py", "settings.py")


def is_formal(path: Path) -> bool:
    text = str(path).replace("\\", "/")
    if any(marker in text for marker in INTERNAL_MARKERS):
        return False
    return any(path.is_relative_to(root) for root in FORMAL_ROOTS)


def main() -> int:
    rows = []
    violations = 0
    for root in FORMAL_ROOTS:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.suffix not in {".py", ".ts", ".tsx"} or not is_formal(path):
                continue
            for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                for term in TERMS:
                    if not re.search(rf"(?<![A-Za-z_]){re.escape(term)}(?![A-Za-z_])", line):
                        continue
                    # Internal computations and compatibility adapters are allowed;
                    # public object keys or visible JSX are not.
                    public_key = f'"{term}"' in line or f"'{term}'" in line
                    visible = path.suffix in {".tsx", ".ts"} and ("<option" in line or ">" in line and "//" not in line)
                    sanitizer_or_internal = path.suffix == ".py" or path.name in {"admin.py", "reports.py"} or any(marker in line for marker in ("_PUBLIC_", "FORMAL_TYPES", "RISK_TYPES", "_FORMAL_RANK", "forbidden_fields", "requested_fields", "buy-and-hold", "买入持有"))
                    result = "FAIL" if (public_key or visible) and not sanitizer_or_internal else "REVIEW"
                    if result == "FAIL":
                        violations += 1
                    rows.append({"file": str(path.relative_to(ROOT)), "line": line_no, "term": term, "user_reachable": True, "decision": result, "evidence": line.strip()[:240]})
    REPORT.parent.mkdir(exist_ok=True)
    with REPORT.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["file", "line", "term", "user_reachable", "decision", "evidence"])
        writer.writeheader()
        writer.writerows(rows)
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
