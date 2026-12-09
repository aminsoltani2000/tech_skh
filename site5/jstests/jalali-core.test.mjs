// اجرا: node jstests/jalali-core.test.mjs   (نیاز به Node 18+ با ICU کامل)
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const J = createRequire(import.meta.url)("../static/js/jalali-core.js");

const fmt = new Intl.DateTimeFormat("en-u-ca-persian-nu-latn", { year: "numeric", month: "numeric", day: "numeric", timeZone: "UTC" });
function icu(date) {
  const p = Object.fromEntries(fmt.formatToParts(date).filter(x => x.type !== "literal").map(x => [x.type, x.value]));
  return { y: +p.relatedYear || +p.year, m: +p.month, d: +p.day };
}

// ۱) هر روز از ۱۳۰۰ تا ۱۴۹۹ با ICU مقایسه می‌شود (رفت و برگشت)
let n = 0;
for (let t = Date.UTC(1921, 2, 1); t < Date.UTC(2121, 2, 1); t += 86400000) {
  const dt = new Date(t), g = { y: dt.getUTCFullYear(), m: dt.getUTCMonth() + 1, d: dt.getUTCDate() };
  const want = icu(dt), got = J.fromGregorian(g.y, g.m, g.d);
  assert.deepEqual(got, want, `fromGregorian ${g.y}-${g.m}-${g.d}`);
  assert.deepEqual(J.toGregorian(got.y, got.m, got.d), g, `toGregorian ${got.y}/${got.m}/${got.d}`);
  n++;
}
// ۲) طول ماه‌ها و کبیسه‌ها
assert.equal(J.monthLength(1405, 1), 31); assert.equal(J.monthLength(1405, 6), 31);
assert.equal(J.monthLength(1405, 7), 30); assert.equal(J.monthLength(1405, 11), 30);
for (const y of [1399, 1403, 1408, 1412, 1416, 1420]) { assert.ok(J.isLeap(y), "leap " + y); assert.equal(J.monthLength(y, 12), 30); }
for (const y of [1400, 1401, 1402, 1404, 1405, 1406, 1407]) { assert.ok(!J.isLeap(y), "common " + y); assert.equal(J.monthLength(y, 12), 29); }
// ۳) تاریخ‌های شناخته‌شده
assert.deepEqual(J.toGregorian(1400, 1, 1), { y: 2021, m: 3, d: 21 });
assert.deepEqual(J.toGregorian(1403, 12, 30), { y: 2025, m: 3, d: 20 });
assert.deepEqual(J.toGregorian(1405, 9, 1), { y: 2026, m: 11, d: 22 });
console.log(`OK — ${n} روز با ICU یکسان است`);
