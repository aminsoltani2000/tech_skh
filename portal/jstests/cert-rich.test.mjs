// اجرا: npm i jsdom && node jstests/cert-rich.test.mjs
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { JSDOM } from "jsdom";

const R = createRequire(import.meta.url)("../static/js/cert-rich.js");
const doc = new JSDOM("<div id='r'></div>").window.document;
const box = doc.getElementById("r");
const norm = (ps) => ps.map((p) => ({ a: p.a, d: p.d || "", r: p.r.map((x) => Object.fromEntries(Object.entries(x).sort())) }));

// ۱) رفت‌وبرگشت: ساختار → DOM → ساختار (ایتالیک، خط‌خورده، زیرخط، جهت بند)
const paras = [
  { a: "right", r: [{ t: "سلام " }, { t: "کج", i: 1 }, { t: " خط", k: 1 }, { t: " همه", b: 1, i: 1, u: 1, k: 1 }] },
  { a: "left", d: "ltr", r: [{ t: "Hello ", c: "#ff0000" }, { t: "World", i: 1 }] },
  { a: "", d: "rtl", r: [] },
  { a: "", r: [{ t: "ساده" }] },
];
R.parasToDom(paras, doc, box);
assert.deepEqual(norm(R.domToParas(box, [])), norm(paras));

// ۲) نشانه‌گذاری مرورگر: تگ‌های i/em/s/del، ویژگی dir، و تراز start در بند LTR
box.innerHTML = '<div dir="ltr" style="text-align:start"><i>a</i> <s>b</s> <em><del>c</del></em></div><div style="text-align:start">ب</div>';
const got = R.domToParas(box, []);
assert.equal(got[0].d, "ltr");
assert.equal(got[0].a, "left");                       // start در LTR = چپ
assert.equal(got[1].a, "right");                      // start در RTL = راست
assert.deepEqual(got[0].r.filter((x) => x.i).map((x) => x.t), ["a", "c"]);
assert.deepEqual(got[0].r.filter((x) => x.k).map((x) => x.t), ["b", "c"]);

// ۳) خاموش‌کردن ایتالیک (font-style: normal) روی متنِ داخل بخش ایتالیک
box.innerHTML = '<div><span style="font-style:italic">x<span style="font-style:normal">y</span></span></div>';
const r3 = R.domToParas(box, [])[0].r;
assert.deepEqual(r3, [{ t: "x", i: 1 }, { t: "y" }]);

console.log("cert-rich: OK");
