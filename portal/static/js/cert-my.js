/* صفحهٔ «دریافت گواهی»: کادر فرم همیشه کامل در یک صفحهٔ دید بماند (بدون اسکرول).
   ارتفاع قابل‌استفاده = ارتفاع پنجره − سربرگ‌های بالا − نوار پایین موبایل؛ اگر کادر جا نشد، به‌تدریج بخش‌های تزئینی
   (تصویرک، توضیح، یادداشت) کنار می‌روند (data-fit=۱ تا ۶). فرم و فیلدها هیچ‌وقت حذف نمی‌شوند. */
(function () {
  "use strict";
  initIssuedList();
  initCaptcha();
  var hero = document.querySelector(".cm-hero");
  var card = hero && hero.querySelector(".cm-card");
  if (!hero || !card) return;
  var tabbar = document.querySelector(".tabbar");
  var lastW = 0, lastH = 0, timer = null;

  function fit() {
    var vh = window.innerHeight || document.documentElement.clientHeight;
    var top = hero.getBoundingClientRect().top + (window.pageYOffset || 0);
    var bar = 0;
    if (tabbar && getComputedStyle(tabbar).display !== "none") bar = tabbar.offsetHeight;
    var avail = Math.max(90, Math.round(vh - top - bar));
    hero.style.setProperty("--cm-h", avail + "px");
    var cs = getComputedStyle(hero);
    var pad = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
    for (var t = 0; t <= 6; t++) {
      hero.setAttribute("data-fit", t);
      if (card.offsetHeight <= avail - pad) break;
    }
  }
  function onResize() {
    var w = window.innerWidth, h = window.innerHeight;
    // نوار آدرس موبایل هنگام اسکرول ارتفاع را کمی تغییر می‌دهد؛ آن را نادیده بگیر
    if (w === lastW && Math.abs(h - lastH) < 120 && lastH) return;
    lastW = w; lastH = h;
    clearTimeout(timer); timer = setTimeout(fit, 80);
  }
  lastW = window.innerWidth; lastH = window.innerHeight;
  fit();
  // فوکوس خودکار فقط روی رایانه (روی گوشی کیبورد باز می‌شود و نیمی از کادر را می‌پوشاند)؛ بدون پرش صفحه
  var input = document.getElementById("code");
  if (input && window.matchMedia && matchMedia("(hover: hover) and (pointer: fine)").matches) {
    try { input.focus({ preventScroll: true }); } catch (e) { input.focus(); }
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
  window.addEventListener("load", fit);
  window.addEventListener("resize", onResize);
  window.addEventListener("orientationchange", function () { setTimeout(fit, 200); });

/* «تصویر جدید» برای کد تصویری؛ هر درخواست کد تازه می‌سازد و کد قبلی باطل می‌شود. */
function initCaptcha() {
  var img = document.querySelector("[data-captcha-img]");
  var btn = document.querySelector("[data-captcha-new]");
  if (!img || !btn) return;
  var base = img.getAttribute("src").split("?")[0];
  btn.addEventListener("click", function () {
    img.setAttribute("src", base + "?r=" + Date.now());
    var box = document.getElementById("captcha");
    if (box) { box.value = ""; box.focus(); }
  });
}

/* جست‌وجوی زندهٔ فهرست گواهی‌های صادرشده روی همین صفحه؛ دکمهٔ «جست‌وجو» همچنان در همهٔ دوره‌ها (سمت سرور) می‌گردد. */
function initIssuedList() {
  var q = document.querySelector("[data-cl-q]");
  var list = document.querySelector("[data-cl-list]");
  if (!q || !list) return;
  var rows = [].slice.call(list.querySelectorAll(".cl-row"));
  var empty = document.querySelector("[data-cl-empty]");
  var digits = {"۰":"0","۱":"1","۲":"2","۳":"3","۴":"4","۵":"5","۶":"6","۷":"7","۸":"8","۹":"9","٠":"0","١":"1","٢":"2","٣":"3","٤":"4","٥":"5","٦":"6","٧":"7","٨":"8","٩":"9"};
  function norm(t) {
    return String(t || "").replace(/[۰-۹٠-٩]/g, function (d) { return digits[d]; })
      .replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/[\u200c\u200d]/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
  }
  var cache = rows.map(function (r) { return norm(r.getAttribute("data-cl-text")); });
  function run() {
    var term = norm(q.value), shown = 0;
    rows.forEach(function (r, i) {
      var ok = !term || cache[i].indexOf(term) !== -1;
      r.hidden = !ok;
      if (ok) shown++;
    });
    if (empty) empty.hidden = shown !== 0;
  }
  q.addEventListener("input", run);
  run();
}
})();
