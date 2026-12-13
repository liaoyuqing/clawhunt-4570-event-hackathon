// 生成 7 张 375x812 截图：先启动后端（scripts/seed.py 已灌演示数据），再 `SHOT_BASE=http://<部署主机>:8080 node shot.mjs`
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";

const BASE = process.env.SHOT_BASE;
if (!BASE) {
  console.error("请设置 SHOT_BASE，例如 SHOT_BASE=http://<部署主机>:8080");
  process.exit(2);
}
const OUT = process.env.SHOT_OUT || new URL("../docs/screenshots", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");

const pages = [
  ["01-projects", "/#/projects", null],
  ["02-demo", "/#/demo", null],
  ["03-import", "/#/import", null],
  ["04-setup", "/#/setup", null],
  ["05-judge", "/#/judge", null],
  ["06-market", "/#/market", async (page) => {
    const sel = page.locator("select").last();
    const options = await sel.locator("option").allTextContents();
    const idx = options.findIndex((t) => t.includes("终选"));
    if (idx >= 0) await sel.selectOption({ index: idx });
  }],
  ["07-leaderboard", "/#/leaderboard", async (page) => {
    const sel = page.locator("select").last();
    const options = await sel.locator("option").allTextContents();
    const idx = options.findIndex((t) => t.includes("终选"));
    if (idx >= 0) await sel.selectOption({ index: idx });
  }],
];

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, locale: "zh-CN" });
for (const [name, path, act] of pages) {
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE + path, { waitUntil: "networkidle" });
  await page.waitForTimeout(600);
  if (act) { await act(page); await page.waitForTimeout(1200); }
  await page.screenshot({ path: OUT + "/" + name + ".png", fullPage: true });
  const title = await page.locator("h1, h2").first().textContent().catch(() => "");
  console.log("SHOT " + name + " viewport=375x812 title=" + JSON.stringify((title || "").trim()) + " errors=" + errors.length);
  await page.close();
}
await browser.close();