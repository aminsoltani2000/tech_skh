/* خانه: شمارندهٔ آمار «پورتال در یک نگاه» — یک‌بار هنگام دیده‌شدن؛ بدون جاوااسکریپت یا با کاهش حرکت، عدد نهایی همان است که سرور نوشته. */
(function () {
  "use strict";
  var els = [].slice.call(document.querySelectorAll(".stat b[data-to]"));
  if (!els.length) return;
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function fa(n) { return String(n).replace(/\d/g, function (d) { return FA[d]; }); }
  function run(el) {
    var to = parseInt(el.getAttribute("data-to"), 10);
    if (isNaN(to) || to < 1) return;
    var dur = Math.min(1600, 700 + to * 4), t0 = null;
    function step(t) {
      if (t0 === null) t0 = t;
      var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fa(Math.round(to * e));
      if (p < 1) requestAnimationFrame(step);
    }
    el.textContent = fa(0);
    requestAnimationFrame(step);
  }
  if (!("IntersectionObserver" in window)) return;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (en) {
      if (en.isIntersecting) { io.unobserve(en.target); run(en.target); }
    });
  }, { threshold: 0.6 });
  els.forEach(function (el) { io.observe(el); });
})();
