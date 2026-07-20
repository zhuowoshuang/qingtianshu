/**
 * 并行回归调度：前端 npm test + 后端 pytest 拆为两组并行跑，缩短 CI 时间。
 * Windows 兼容（不用 bash wait）。
 *   - 组1（主导）：smoke（约 69s）
 *   - 组2（并行）：signal-ordering + stock-pagination + stock-latest-score + readiness（约 35s）
 * 串行跑前端纯函数测试（<1s），后端两组并行 spawn，等全归。
 */
import { spawn } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const frontendRoot = resolve(__dirname, "..", ".."); // frontend/
const backendRoot = resolve(frontendRoot, "..", "backend");

function run(cmd, args, cwd, label) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { cwd, stdio: "inherit", shell: true });
    child.on("close", (code) => {
      console.log(`\n[${label}] exit ${code}`);
      resolve(code);
    });
  });
}

// 1. 前端纯函数测试（串行，<1s）—— args 用相对 frontendRoot 的路径
const fe = await run("node", ["src/lib/__tests__/researchFilters.test.mjs"], frontendRoot, "frontend-test");
if (fe !== 0) {
  console.error("前端测试失败，中止");
  process.exit(fe);
}

// 2. 后端两组并行 spawn
const smoke = run("python", ["-m", "pytest", "tests/test_api_smoke.py", "-q"], backendRoot, "smoke");
const parallel = run(
  "python",
  ["-m", "pytest", "tests/test_signal_ordering_contract.py", "tests/test_stock_library_pagination.py", "tests/test_stock_latest_score.py", "tests/test_backtest_readiness_contract.py", "-q"],
  backendRoot,
  "parallel-group",
);

const [smokeCode, parallelCode] = await Promise.all([smoke, parallel]);
const finalCode = smokeCode === 0 && parallelCode === 0 ? 0 : 1;
console.log(`\n=== 最终: smoke=${smokeCode} parallel=${parallelCode} ===`);
process.exit(finalCode);
