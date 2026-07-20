const fs = require("fs");
const path = require("path");
const { chromium } = require("@playwright/test");

(async () => {
  const root = path.resolve(__dirname, "../..");
  const dir = path.join(root, "reports", "page02c-e2e", "1440");
  fs.mkdirSync(dir, { recursive: true });
  const browser = await chromium.launch({ executablePath: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, recordHar: { path: path.join(root, "reports", "page02c-network.har") } });
  const page = await context.newPage(); const responses = [];
  page.on("response", async r => { if (r.url().includes("/api/research-list")) responses.push({ url: r.url(), status: r.status(), body: await r.text().catch(() => null) }); });
  const login = await (await fetch("http://127.0.0.1:8001/api/auth/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: "page01_user_a", password: "Page01Pass123" }) })).json();
  await page.goto("http://127.0.0.1:4101/login");
  await page.evaluate(v => { localStorage.setItem("token", v.access_token); localStorage.setItem("user", JSON.stringify({ username: v.username, user_id: v.user_id, display_name: v.display_name, role: v.role })); }, login);
  await page.goto("http://127.0.0.1:4101/research-list", { waitUntil: "networkidle" });
  const text = await page.locator("body").innerText();
  await page.screenshot({ path: path.join(dir, "user-a-research-list.png"), fullPage: true });
  fs.writeFileSync(path.join(root, "reports", "page02c-browser-api-response.json"), JSON.stringify(responses, null, 2));
  fs.writeFileSync(path.join(root, "reports", "page02c-e2e-results.json"), JSON.stringify({ hasSymbol: text.includes("600000"), hasResearchRow: text.includes("验收样本1"), responseCount: responses.length }, null, 2));
  await context.close(); await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
