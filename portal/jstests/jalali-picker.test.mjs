// اجرا: npm i jsdom && node jstests/jalali-picker.test.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import { JSDOM } from "jsdom";

const core = fs.readFileSync(new URL("../static/js/jalali-core.js", import.meta.url), "utf8");
const picker = fs.readFileSync(new URL("../static/js/jalali-picker.js", import.meta.url), "utf8");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function setup(value, kind = "date") {
  const dom = new JSDOM(
    `<!doctype html><body><label for="id_d">تاریخ</label><input id="id_d" name="d" type="${kind === "date" ? "date" : "datetime-local"}" value="${value}" data-jalali="${kind}"></body>`,
    { runScripts: "outside-only", pretendToBeVisual: true }
  );
  dom.window.eval(core); dom.window.eval(picker);
  return dom;
}
const $ = (dom, sel) => dom.window.document.querySelector(sel);
const key = (dom, node, k) => node.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: k, bubbles: true }));
const wheels = (dom) => [...dom.window.document.querySelectorAll(".jw")];
const state = (dom) => wheels(dom).map((w) => w.getAttribute("aria-valuetext"));
import { createRequire } from "node:module";
const J = { JalaliCore: createRequire(import.meta.url)("../static/js/jalali-core.js") };

// ۱) نمایش اولیه و تبدیل: ۲۰۲۶-۱۱-۲۲ = ۱ آذر ۱۴۰۵
{
  const d = setup("2026-11-22");
  assert.equal($(d, ".jp-field__btn").textContent, "۱ آذر ۱۴۰۵");
  assert.equal($(d, "#id_d").type, "hidden");
  assert.equal($(d, "#id_d").value, "2026-11-22");
}
// ۲) حلقه: روز ۱ با ↑ می‌شود ۳۰ (آذر ۳۰ روزه است)، با ↓ دوباره ۱
{
  const d = setup("2026-11-22");
  $(d, ".jp-field__btn").click();
  const [day] = wheels(d);
  assert.equal(day.getAttribute("aria-valuetext"), "۱");
  key(d, day, "ArrowUp"); await sleep(700);
  assert.equal(day.getAttribute("aria-valuetext"), "۳۰");
  key(d, day, "ArrowDown"); await sleep(700);
  assert.equal(day.getAttribute("aria-valuetext"), "۱");
  // ماه هم حلقه‌ای است: آذر → (۴ بار ↓) → فروردین
  const month = wheels(d)[1];
  for (let i = 0; i < 4; i++) { key(d, month, "ArrowDown"); }
  await sleep(900);
  assert.equal(month.getAttribute("aria-valuetext"), "فروردین");
  assert.equal(wheels(d)[2].getAttribute("aria-valuetext"), "۱۴۰۵"); // سال با عبور از ماه عوض نمی‌شود
}
// ۳) ۳۱ شهریور + ماه بعد (مهر، ۳۰ روزه) → روز به ۳۰ برش می‌خورد؛ ستون روز ۳۰تایی می‌شود
{
  const g = J.JalaliCore.toGregorian(1405, 6, 31);
  const d = setup(`${g.y}-${String(g.m).padStart(2, "0")}-${String(g.d).padStart(2, "0")}`);
  $(d, ".jp-field__btn").click();
  const [day, month] = wheels(d);
  assert.equal(day.getAttribute("aria-valuetext"), "۳۱");
  key(d, month, "ArrowDown"); await sleep(700);
  assert.equal(month.getAttribute("aria-valuetext"), "مهر");
  assert.equal(day.getAttribute("aria-valuetext"), "۳۰");
  key(d, day, "ArrowDown"); await sleep(700); // بعد از ۳۰ → ۱
  assert.equal(day.getAttribute("aria-valuetext"), "۱");
  $(d, ".jp-actions .btn").click(); // تأیید
  const want = J.JalaliCore.toGregorian(1405, 7, 1);
  assert.equal($(d, "#id_d").value, `${want.y}-${String(want.m).padStart(2, "0")}-${String(want.d).padStart(2, "0")}`);
  assert.equal($(d, ".jp-field__btn").textContent, "۱ مهر ۱۴۰۵");
}
// ۴) اسفند: سال کبیسه (۱۴۰۳) ۳۰ روز، سال عادی (۱۴۰۴) ۲۹ روز
for (const [y, last] of [[1403, "۳۰"], [1404, "۲۹"]]) {
  const g = J.JalaliCore.toGregorian(y, 12, 1);
  const d = setup(`${g.y}-${String(g.m).padStart(2, "0")}-${String(g.d).padStart(2, "0")}`);
  $(d, ".jp-field__btn").click();
  const [day] = wheels(d);
  key(d, day, "ArrowUp"); await sleep(700);
  assert.equal(day.getAttribute("aria-valuetext"), last, `آخرین روز اسفند ${y}`);
}
// ۵) تاریخ‌وساعت: ساعت و دقیقه حلقه‌ای‌اند و مقدار YYYY-MM-DDTHH:MM تولید می‌شود
{
  const d = setup("2026-11-22T23:59", "datetime");
  assert.equal($(d, ".jp-field__btn").textContent, "۱ آذر ۱۴۰۵، ۲۳:۵۹");
  $(d, ".jp-field__btn").click();
  const w = wheels(d), hour = w[3], minute = w[4];
  key(d, minute, "ArrowDown"); key(d, hour, "ArrowDown"); await sleep(800);
  assert.equal(hour.getAttribute("aria-valuetext"), "۰۰");
  assert.equal(minute.getAttribute("aria-valuetext"), "۰۰");
  $(d, ".jp-actions .btn").click();
  assert.equal($(d, "#id_d").value, "2026-11-22T00:00");
}
// ۶) پاک‌کردن فیلد اختیاری
{
  const d = setup("2026-11-22");
  $(d, ".jp-field__x").click();
  assert.equal($(d, "#id_d").value, "");
  assert.ok($(d, ".jp-field__btn").classList.contains("is-empty"));
}
console.log("OK — انتخابگر غلتکی: حلقه، طول ماه‌ها، کبیسه، زمان، پاک‌کردن");
process.exit(0);
