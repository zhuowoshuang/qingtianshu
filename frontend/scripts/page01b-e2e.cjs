const fs = require("fs");
const path = require("path");
const { chromium } = require("@playwright/test");

const root = path.resolve(__dirname, "../..");
const reportDir = path.join(root, "reports", "page01d-e2e");
for (const dir of ["1440", "1024", "768", "390", "states"]) fs.mkdirSync(path.join(reportDir, dir), { recursive: true });

(async () => {
  const consoleLog = []; const requests = []; const results = [];
  const browser = await chromium.launch({ executablePath: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, recordHar: { path: path.join(root, "reports", "page01d-network.har") } });
  const page = await context.newPage();
  page.on("console", msg => consoleLog.push({ type: msg.type(), text: msg.text() }));
  page.on("response", response => { if (response.url().includes("/api/")) requests.push({ url: response.url(), status: response.status() }); });
  const login = await (await fetch("http://127.0.0.1:8001/api/auth/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: "page01_user_a", password: "Page01Pass123" }) })).json();
  await page.goto("http://127.0.0.1:4101/login");
  await page.evaluate(data => { localStorage.setItem("token", data.access_token); localStorage.setItem("user", JSON.stringify({ username: data.username, phone: data.phone, user_id: data.user_id, display_name: data.display_name, role: data.role })); }, login);
  for (const [name, width, height, folder] of [["ready",1440,900,"1440"],["desktop1024",1024,768,"1024"],["tablet",768,1024,"768"],["mobile",390,844,"390"]]) {
    await page.setViewportSize({ width, height }); await page.goto("http://127.0.0.1:4101/candidates", { waitUntil: "networkidle" });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
    await page.screenshot({ path: path.join(reportDir, folder, `${name}.png`), fullPage: true }); results.push({ name, width, height, overflow });
  }
  await page.setViewportSize({ width: 1440, height: 900 }); await page.goto("http://127.0.0.1:4101/candidates", { waitUntil: "networkidle" });
  const pageChecks = {
    todayCandidateHeadings: await page.getByRole("heading", { name: "今日候选", exact: true }).count(),
    aShareSearchBoxes: await page.locator('input[placeholder="搜索A股股票、板块或代码"]').count(),
    hongKongCopyOnCandidateSurface: (await page.getByRole("main").innerText()).includes("港股"),
    candidateCards: await page.locator("article").count(),
    nextOpenScenarioCount: await page.getByText("次日开盘收益历史情景", { exact: true }).count(),
  };
  if (pageChecks.todayCandidateHeadings !== 1 || pageChecks.aShareSearchBoxes !== 1 || pageChecks.hongKongCopyOnCandidateSurface || pageChecks.candidateCards < 1 || pageChecks.nextOpenScenarioCount < 1) {
    throw new Error(`candidate surface assertions failed: ${JSON.stringify(pageChecks)}`);
  }
  await page.getByRole("button", { name: "加入研究清单" }).first().click();
  await page.getByRole("button", { name: "加入模拟跟踪" }).first().click();
  await page.screenshot({ path: path.join(reportDir, "states", "after-actions.png"), fullPage: true });
  await page.getByRole("button", { name: "组合分散" }).click(); await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(reportDir, "states", "diversified.png"), fullPage: true });
  await page.getByRole("button", { name: "主线集中" }).click(); await page.waitForLoadState("networkidle");
  await page.locator('input[type="date"]').fill("2026-07-10"); await page.getByRole("button", { name: "回放该日期" }).click(); await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(reportDir, "states", "historical-replay.png"), fullPage: true });
  await page.route("**/api/candidates/today**", route => route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "test failure" }) }));
  await page.goto("http://127.0.0.1:4101/candidates", { waitUntil: "networkidle" }); await page.screenshot({ path: path.join(reportDir, "states", "failed.png"), fullPage: true }); await page.unrouteAll();
  fs.writeFileSync(path.join(root, "reports", "page01d-console-log.json"), JSON.stringify(consoleLog, null, 2));
  const unexpectedConsoleErrors = consoleLog.filter(entry => entry.type === "error" && !entry.text.includes("status of 500"));
  fs.writeFileSync(path.join(root, "reports", "page01d-e2e-results.json"), JSON.stringify({ results, page_checks: pageChecks, api_requests: requests, injected_failure_console_errors: consoleLog.length - unexpectedConsoleErrors.length, unexpected_console_error_count: unexpectedConsoleErrors.length }, null, 2));
  await context.close(); await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
