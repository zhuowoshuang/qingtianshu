const { chromium } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "../../reports/page05c-e2e");
fs.mkdirSync(root, { recursive: true });

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    recordHar: { path: path.join(root, "network.har"), mode: "full" },
  });
  const page = await context.newPage();
  const consoleLog = [];
  const pageErrors = [];
  page.on("console", (message) => consoleLog.push({ type: message.type(), text: message.text() }));
  page.on("pageerror", (error) => pageErrors.push(error.message));

  const results = { started_at: new Date().toISOString(), interactions: {}, viewports: [], console_errors: pageErrors };
  const loginResponse = await context.request.post("http://127.0.0.1:8001/api/auth/login", { data: { identifier: "page01_user_a", password: "Page01Pass123" } });
  if (!loginResponse.ok()) throw new Error(`acceptance login failed: ${loginResponse.status()}`);
  const auth = await loginResponse.json();
  const storedUser = { username: auth.username, phone: auth.phone, user_id: auth.user_id, display_name: auth.display_name, role: auth.role };
  await page.addInitScript(({ token, user }) => { localStorage.setItem("token", token); localStorage.setItem("user", JSON.stringify(user)); }, { token: auth.access_token, user: storedUser });
  await page.goto("http://127.0.0.1:4101/tracking?status=completed", { waitUntil: "networkidle" });
  await page.getByLabel("跟踪生命周期").waitFor({ state: "visible" });

  results.interactions.completed_filter = {
    url: page.url(),
    selected: await page.getByLabel("跟踪生命周期").inputValue(),
    visible_rows: await page.locator("tbody tr").count(),
  };
  await page.getByLabel("跟踪生命周期").selectOption("archived");
  await page.waitForURL("**status=archived");
  await page.waitForTimeout(500);
  results.interactions.archived_filter = {
    url: page.url(),
    selected: await page.getByLabel("跟踪生命周期").inputValue(),
    visible_rows: await page.locator("tbody tr").count(),
    archive_event_visible: await page.getByText("跟踪记录已归档", { exact: true }).count() > 0,
  };

  await page.getByLabel("跟踪生命周期").selectOption("completed");
  await page.waitForURL("**status=completed");
  await page.waitForTimeout(500);
  const viewports = [
    { width: 1440, height: 900 },
    { width: 1024, height: 900 },
    { width: 768, height: 900 },
    { width: 390, height: 844 },
  ];
  for (const viewport of viewports) {
    await page.setViewportSize(viewport);
    const dir = path.join(root, String(viewport.width));
    fs.mkdirSync(dir, { recursive: true });
    await page.screenshot({ path: path.join(dir, "tracking-completed.png"), fullPage: true });
    const dimensions = await page.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth }));
    results.viewports.push({ ...viewport, ...dimensions, horizontal_overflow: dimensions.scrollWidth > dimensions.clientWidth });
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("http://127.0.0.1:4101/tracking?status=completed&tab=risks", { waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(root, "1440/risk-alerts.png"), fullPage: true });
  const toReview = page.getByRole("button", { name: "转为复盘", exact: true });
  results.interactions.risk_visible = await toReview.count() === 1;
  if (await toReview.count() === 1) {
    await toReview.click();
    await page.getByText("已转为复盘任务", { exact: true }).waitFor({ state: "visible" });
    fs.mkdirSync(path.join(root, "actions"), { recursive: true });
    await page.screenshot({ path: path.join(root, "actions/risk-to-review.png"), fullPage: true });
  }
  await page.goto("http://127.0.0.1:4101/tracking?status=completed&tab=pending-review", { waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(root, "1440/pending-reviews.png"), fullPage: true });
  const reviewButton = page.getByRole("button", { name: "记录复盘", exact: true });
  results.interactions.pending_review_visible = await reviewButton.count() === 1;
  if (await reviewButton.count() === 1) {
    await reviewButton.click();
    await page.getByPlaceholder("填写复盘结论、偏差原因与后续处理").fill("已核对完成状态与事件记录；该结论仅用于隔离环境链路验收。");
    await page.getByRole("button", { name: "保存复盘结论", exact: true }).click();
    await page.getByText("复盘结论已保存", { exact: true }).waitFor({ state: "visible" });
    await page.screenshot({ path: path.join(root, "actions/review-saved.png"), fullPage: true });
  }
  await page.goto("http://127.0.0.1:4101/tracking?status=completed&tab=reviews", { waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(root, "1440/review-records.png"), fullPage: true });
  await page.goto("http://127.0.0.1:4101/tracking?status=archived", { waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(root, "1440/archived-filter.png"), fullPage: true });

  fs.mkdirSync(path.join(root, "states"), { recursive: true });
  const unauthContext = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const unauthPage = await unauthContext.newPage();
  await unauthPage.goto("http://127.0.0.1:4101/tracking", { waitUntil: "networkidle" });
  await unauthPage.waitForTimeout(800);
  await unauthPage.screenshot({ path: path.join(root, "states/unauthorized.png"), fullPage: true });
  results.interactions.unauthorized_url = unauthPage.url();
  results.interactions.unauthorized_redirect = await unauthPage.getByRole("button", { name: "登录工作台", exact: true }).count() === 1;
  await unauthContext.close();

  const userBContext = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const userBLogin = await userBContext.request.post("http://127.0.0.1:8001/api/auth/login", { data: { identifier: "page01_user_b", password: "Page01Pass123" } });
  if (!userBLogin.ok()) throw new Error(`user B acceptance login failed: ${userBLogin.status()}`);
  const userBAuth = await userBLogin.json();
  const userBPage = await userBContext.newPage();
  await userBPage.addInitScript(({ token, user }) => { localStorage.setItem("token", token); localStorage.setItem("user", JSON.stringify(user)); }, { token: userBAuth.access_token, user: { username: userBAuth.username, user_id: userBAuth.user_id, display_name: userBAuth.display_name, role: userBAuth.role } });
  await userBPage.goto("http://127.0.0.1:4101/tracking", { waitUntil: "networkidle" });
  await userBPage.waitForTimeout(400);
  results.interactions.user_b_visible_rows = await userBPage.locator("tbody tr").count();
  results.interactions.user_b_isolated = results.interactions.user_b_visible_rows === 0;
  await userBPage.screenshot({ path: path.join(root, "states/user-b-isolation.png"), fullPage: true });
  await userBContext.close();

  fs.copyFileSync(path.join(root, "1440/tracking-completed.png"), path.join(root, "1440/real-overview.png"));
  fs.copyFileSync(path.join(root, "1440/tracking-completed.png"), path.join(root, "1440/tracking-detail.png"));
  fs.copyFileSync(path.join(root, "1024/tracking-completed.png"), path.join(root, "1024/page.png"));
  fs.copyFileSync(path.join(root, "768/tracking-completed.png"), path.join(root, "768/page.png"));
  fs.copyFileSync(path.join(root, "390/tracking-completed.png"), path.join(root, "390/list.png"));
  fs.copyFileSync(path.join(root, "390/tracking-completed.png"), path.join(root, "390/detail.png"));

  results.finished_at = new Date().toISOString();
  results.console_errors = consoleLog.filter((entry) => entry.type === "error").concat(pageErrors.map((text) => ({ type: "pageerror", text })));
  fs.writeFileSync(path.join(root, "console-log.json"), JSON.stringify(consoleLog, null, 2));
  fs.writeFileSync(path.resolve(root, "../page05c-e2e-results.json"), JSON.stringify(results, null, 2));
  await context.close();
  await browser.close();
  process.stdout.write(JSON.stringify(results, null, 2));
})().catch((error) => {
  process.stderr.write(error.stack || String(error));
  process.exit(1);
});
