// 生成 7 页串联录屏 docs/videos/demo.webm：`SHOT_BASE=http://<部署主机>:8080 node video.mjs`
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const BASE = process.env.SHOT_BASE;
if (!BASE) {
  console.error("请设置 SHOT_BASE，例如 SHOT_BASE=http://<部署主机>:8080");
  process.exit(2);
}
const outDir = process.env.SHOT_OUT || path.resolve(new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"), "docs/videos");
fs.mkdirSync(outDir, { recursive: true });
const raw = path.join(outDir, "_raw");
fs.rmSync(raw, { recursive: true, force: true });

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, recordVideo: { dir: raw, size: { width: 375, height: 812 } } });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));

const routes = ["/projects", "/demo", "/import", "/setup", "/judge", "/market", "/leaderboard"];
for (const r of routes) {
  await page.goto(`${BASE}/#${r}`, { waitUntil: "networkidle" });
  await page.waitForTimeout(2200);
  if (r === "/market" || r === "/leaderboard") {
    const sel = await page.$("select");
    if (sel) { const opts = await sel.$$("option"); if (opts.length > 1) { await sel.selectOption({ index: opts.length - 1 }); await page.waitForTimeout(1800); } }
  }
  await page.evaluate(() => window.scrollTo({ top: document.body.scrollHeight * 0.45, behavior: "smooth" }));
  await page.waitForTimeout(1500);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" }));
  await page.waitForTimeout(700);
  console.log("ROUTE " + r);
}
await page.goto(`${BASE}/#/leaderboard`, { waitUntil: "networkidle" });
await page.waitForTimeout(2500);
const video = page.video();
await ctx.close();
await browser.close();
const src = await video.path();
const dest = path.join(outDir, "demo.webm");
fs.copyFileSync(src, dest);
console.log("VIDEO " + dest + " " + Math.round(fs.statSync(dest).size / 1024) + "KB errors=" + errors.length);