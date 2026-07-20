"""iFinD MCP 状态一致性核查"""
import json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
load_dotenv()

TOKEN = os.getenv("IFIND_AUTH_TOKEN", "")
BASE = os.getenv("IFIND_MCP_BASE_URL", "https://api-mcp.51ifind.com:8643/ds-mcp-servers")
STOCK_URL = f"{BASE}/hexin-ifind-ds-stock-mcp"


def call_tool(tool_name, arguments):
    import requests
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": TOKEN,
    }
    # Initialize
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "verify", "version": "1.0.0"}}}
    try:
        resp = requests.post(STOCK_URL, json=init, headers=headers, verify=False, timeout=15)
        sid = resp.headers.get("Mcp-Session-Id", "")
        if sid:
            headers["Mcp-Session-Id"] = sid
        requests.post(STOCK_URL, json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                      headers=headers, verify=False, timeout=5)
    except Exception as e:
        return {"http": 0, "success": False, "error": f"init_failed: {e}"}

    payload = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
               "params": {"name": tool_name, "arguments": arguments}}
    t0 = time.time()
    try:
        resp = requests.post(STOCK_URL, json=payload, headers=headers, verify=False, timeout=30)
        ms = int((time.time() - t0) * 1000)
        data = None
        ct = resp.headers.get("Content-Type", "")
        if "text/event-stream" in ct:
            for line in resp.text.split("\n"):
                if line.startswith("data: "):
                    try:
                        data = json.loads(line[6:])
                    except:
                        pass
        else:
            try:
                data = resp.json()
            except:
                pass

        if data and "result" in data:
            content = data["result"].get("content", [])
            answer = ""
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    raw = item.get("text", "")
                    try:
                        inner = json.loads(raw)
                        answer = inner.get("data", {}).get("answer", "")
                        if not answer:
                            answer = inner.get("answer", "")
                    except:
                        answer = raw
                    break
            return {"http": resp.status_code, "success": True, "answerExtracted": bool(answer),
                    "answerLength": len(answer), "answer": answer[:200], "ms": ms}
        elif data and "error" in data:
            return {"http": resp.status_code, "success": False, "error": str(data["error"])[:100], "ms": ms}
        return {"http": resp.status_code, "success": False, "error": f"parse_error ct={ct}", "ms": ms}
    except Exception as e:
        return {"http": 0, "success": False, "error": str(e)[:100], "ms": int((time.time() - t0) * 1000)}


def main():
    print("=== iFinD 状态一致性核查 ===")
    print(f"Token: {'configured' if TOKEN else 'NOT configured'}, length={len(TOKEN)}")
    print(f"Stock URL: {STOCK_URL}")
    print()

    tests = [
        ("get_stock_summary", {"query": "贵州茅台 600519"}),
        ("get_stock_info", {"query": "600519.SH"}),
        ("get_stock_financials", {"query": "600519 最新财务数据"}),
        ("get_stock_performance", {"query": "600519 近一个月行情"}),
    ]

    print(f"{'tool':30} | {'HTTP':4} | {'ok':3} | {'answer':6} | {'len':5} | {'ms':5} | {'error':30}")
    print('-'*100)

    success_count = 0
    for tool, args in tests:
        r = call_tool(tool, args)
        ok_str = "Y" if r["success"] else "N"
        ans_str = "Y" if r.get("answerExtracted") else "N"
        ans_len = r.get("answerLength", 0)
        err = r.get("error", "")[:30] if not r["success"] else ""
        print(f"{tool:30} | {r['http']:4} | {ok_str:3} | {ans_str:6} | {ans_len:5} | {r.get('ms',0):5} | {err}")
        if r["success"]:
            success_count += 1
        time.sleep(1)

    print()
    tools_call_available = success_count > 0
    print(f"=== 结论 ===")
    print(f"successCount: {success_count}/{len(tests)}")
    print(f"ifindToolsCallAvailable: {tools_call_available}")
    print(f"aiExplanationSource: {'ifind_skill' if tools_call_available else 'local_template'}")


if __name__ == "__main__":
    main()
