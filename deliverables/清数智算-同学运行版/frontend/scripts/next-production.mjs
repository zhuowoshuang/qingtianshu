import { spawn } from "node:child_process";
import process from "node:process";
import { fileURLToPath } from "node:url";

const [command = "build", ...args] = process.argv.slice(2);
const nextBin = new URL("../node_modules/next/dist/bin/next", import.meta.url);
const child = spawn(process.execPath, [fileURLToPath(nextBin), command, ...args], {
  stdio: "inherit",
  env: {
    ...process.env,
    NEXT_DIST_DIR: process.env.NEXT_DIST_DIR || ".next-prod",
    NEXT_TELEMETRY_DISABLED: "1",
  },
});
child.on("exit", (code) => process.exit(code ?? 1));
