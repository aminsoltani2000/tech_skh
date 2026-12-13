/* صفحهٔ «دریافت گواهی»: کادر فرم همیشه کامل در یک صفحهٔ دید بماند (بدون اسکرول).
   ارتفاع قابل‌استفاده = ارتفاع پنجره − سربرگ‌های بالا − نوار پایین موبایل؛ اگر کادر جا نشد، به‌تدریج بخش‌های تزئینی
   (تصویرک، توضیح، یادداشت) کنار می‌روند (data-fit=۱ تا ۶). فرم و فیلدها هیچ‌وقت حذف نمی‌شوند. */
(function () {
  "use strict";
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
})();
