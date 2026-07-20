from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_script(name: str) -> dict:
    cmd = [sys.executable, str(SCRIPTS_DIR / name)]
    try:
        result = subprocess.run(cmd, cwd=str(SCRIPTS_DIR.parent), capture_output=True, text=True, timeout=300)
        return {
            "returncode": result.returncode,
            "stdout": result.stdout[-2000:],
            "stderr": result.stderr[-800:],
        }
    except Exception as exc:  # pragma: no cover - defensive
        return {"returncode": -1, "stdout": "", "stderr": str(exc)}


def main() -> None:
    print("=== run_data_integrity_regression ===")
    print(f"time={datetime.now().isoformat()}")
    print()

    for script in [
        "safe_verify_current_data_state.py",
        "verify_tushare_proxy_live.py",
        "verify_ifind_status_consistency.py",
    ]:
        result = run_script(script)
        print(f"[{script}] returncode={result['returncode']}")
        if result["stdout"]:
            print(result["stdout"].strip())
        if result["stderr"]:
            print(result["stderr"].strip())
        print()


if __name__ == "__main__":
    main()

