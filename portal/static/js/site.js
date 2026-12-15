/* منوی موبایل + کروسل‌ها (بنر با محو‌شدن، وبینارها با «پردهٔ» شیشه‌ای). بدون وابستگی؛
   بدون JS هم اولین اسلاید و همهٔ لینک‌ها در دسترس‌اند. */
(function () {
  var toggle = document.querySelector(".menu-toggle");
  var nav = document.getElementById("main-nav");

  /* زیرمنوها: دکمهٔ پیکان باز/بسته می‌کند (برای موبایل و تبلت)؛ در دسکتاپ هاور و فوکوس هم کافی‌اند */
  var subItems = nav ? [].slice.call(nav.querySelectorAll(".has-sub")) : [];
  function closeSubs(except) {
    subItems.forEach(function (li) {
      if (li === except) return;
      li.classList.remove("is-open");
      var b = li.querySelector(".sub-toggle"); if (b) b.setAttribute("aria-expanded", "false");
    });
  }
  subItems.forEach(function (li) {
    var btn = li.querySelector(".sub-toggle");
    if (!btn) return;
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var open = li.classList.toggle("is-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      closeSubs(li);
    });
    /* دکمهٔ والد بدون مقصد (نشانی «#»، مثل «سؤالات و محتوا»): کلیک روی خود عنوان هم زیرمنو را باز/بسته می‌کند */
    var head = li.querySelector(":scope > a");
    if (head && head.getAttribute("href") === "#") {
      head.setAttribute("role", "button");
      head.addEventListener("click", function (e) { e.preventDefault(); btn.click(); });
    }
  });
  document.addEventListener("click", function (e) { if (!e.target.closest || !e.target.closest(".has-sub")) closeSubs(null); });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    var openLi = nav && nav.querySelector(".has-sub.is-open");
    closeSubs(null);
    if (openLi) { var b = openLi.querySelector(".sub-toggle"); if (b) b.focus(); }
  });

  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open) closeSubs(null);
    });
  }

  /* دکمهٔ رفتن به بالای صفحه: بعد از کمی اسکرول پیدا می‌شود و نرم بالا می‌برد */
  var topBtn = document.querySelector(".to-top");
  if (topBtn) {
    var ticking = false;
    function syncTop() {
      ticking = false;
      var show = (window.pageYOffset || document.documentElement.scrollTop) > 400;
      if (show && topBtn.hidden) topBtn.hidden = false;
      // یک فریم بعد کلاس را می‌گذاریم تا انیمیشن ظاهرشدن اجرا شود
      requestAnimationFrame(function () { topBtn.classList.toggle("is-visible", show); });
    }
    window.addEventListener("scroll", function () { if (!ticking) { ticking = true; requestAnimationFrame(syncTop); } }, { passive: true });
    topBtn.addEventListener("click", function () {
      var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: reducedMotion ? "auto" : "smooth" });
    });
    syncTop();
  }

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var faDigits = "۰۱۲۳۴۵۶۷۸۹";
  function fa(n) { return String(n).replace(/\d/g, function (d) { return faDigits[d]; }); }

  function initCarousel(root) {
    var slides = [].slice.call(root.querySelectorAll("[data-slide]"));
    var n = slides.length;
    if (!n) return;
    root.classList.add("is-js");
    var prevBtn = root.querySelector("[data-prev]"), nextBtn = root.querySelector("[data-next]");
    var dotsBox = root.querySelector("[data-dots]"), counter = root.querySelector("[data-counter]");
    var pauseBtn = root.querySelector("[data-pause]"), progress = root.querySelector("[data-progress] i");
    var interval = parseInt(root.getAttribute("data-interval"), 10) || 6000;
    root.style.setProperty("--interval", interval + "ms");
    var i = 0, timer = null, hoverPause = false, userPause = reduce, offscreen = false;

    if (n < 2) {
      slides[0].classList.add("is-active");
      [prevBtn, nextBtn, dotsBox, pauseBtn, counter].forEach(function (el) { if (el) el.hidden = true; });
      return;
    }
    var dots = dotsBox ? slides.map(function (_, k) {
      var b = document.createElement("button");
      b.type = "button"; b.setAttribute("aria-label", "اسلاید " + fa(k + 1));
      b.addEventListener("click", function () { go(k); });
      dotsBox.appendChild(b); return b;
    }) : [];

    function schedule() {
      clearTimeout(timer);
      var running = !(userPause || hoverPause || offscreen || document.hidden);
      root.classList.toggle("is-paused", !running);
      if (progress) {
        progress.style.animation = "none"; void progress.offsetWidth; progress.style.animation = "";
        root.classList.toggle("is-running", running);
      }
      if (running) timer = setTimeout(function () { go(i + 1); }, interval);
    }
    function go(k) {
      var prev = slides[i];
      var next = (k + n) % n;               // حلقه: بعد از آخرین دوباره اولی
      if (next !== i) {
        prev.classList.remove("is-active"); prev.classList.add("is-prev");
        clearTimeout(prev._t); prev._t = setTimeout(function () { prev.classList.remove("is-prev"); }, 1000);
      }
      i = next;
      slides[i].classList.remove("is-prev"); slides[i].classList.add("is-active");
      slides.forEach(function (s, idx) { s.setAttribute("aria-hidden", idx === i ? "false" : "true"); });
      dots.forEach(function (d, idx) { d.setAttribute("aria-current", idx === i ? "true" : "false"); });
      if (counter) counter.textContent = fa(i + 1) + " / " + fa(n);
      schedule();
    }

    if (nextBtn) nextBtn.addEventListener("click", function () { go(i + 1); });
    if (prevBtn) prevBtn.addEventListener("click", function () { go(i - 1); });
    if (pauseBtn) pauseBtn.addEventListener("click", function () {
      userPause = !userPause;
      pauseBtn.setAttribute("aria-pressed", userPause ? "true" : "false");
      pauseBtn.setAttribute("aria-label", userPause ? "پخش خودکار" : "توقف");
      pauseBtn.classList.toggle("is-on", userPause); schedule();
    });
    root.addEventListener("mouseenter", function () { hoverPause = true; schedule(); });
    root.addEventListener("mouseleave", function () { hoverPause = false; schedule(); });
    root.addEventListener("focusin", function () { hoverPause = true; schedule(); });
    root.addEventListener("focusout", function () { hoverPause = false; schedule(); });
    document.addEventListener("visibilitychange", schedule);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (e) { offscreen = !e[0].isIntersecting; schedule(); }, { threshold: 0.15 }).observe(root);
    }
    // کیبورد: در راست‌به‌چپ، فلش چپ = بعدی
    root.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { go(i + 1); e.preventDefault(); }
      else if (e.key === "ArrowRight") { go(i - 1); e.preventDefault(); }
    });
    // کشیدن با انگشت
    var x0 = null, y0 = 0, swiped = false;
    root.addEventListener("pointerdown", function (e) {
      if (e.pointerType === "touch" && !e.target.closest("button")) { x0 = e.clientX; y0 = e.clientY; swiped = false; }
    });
    root.addEventListener("pointerup", function (e) {
      if (x0 === null) return;
      var dx = e.clientX - x0, dy = e.clientY - y0; x0 = null;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.2) { swiped = true; go(dx > 0 ? i + 1 : i - 1); }
    });
    root.addEventListener("pointercancel", function () { x0 = null; });
    // بعد از کشیدن با انگشت، لمس به‌عنوان کلیک روی لینک زیرِ انگشت حساب نشود
    root.addEventListener("click", function (e) { if (swiped) { e.preventDefault(); e.stopPropagation(); swiped = false; } }, true);
    go(0);
  }

  [].forEach.call(document.querySelectorAll("[data-carousel]"), initCarousel);
})();

/* فیلترهای جمع‌شونده + جستجوی آیکونی سربرگ */
(function () {
  [].forEach.call(document.querySelectorAll("[data-filters]"), function (root) {
    var btn = root.querySelector("[data-filters-toggle]"), panel = root.querySelector("[data-filters-panel]");
    if (!btn || !panel) return;
    btn.addEventListener("click", function () {
      var open = panel.classList.toggle("is-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });

  var form = document.querySelector("[data-search]");
  if (form) {
    var input = form.querySelector("input[name=q]"), go = form.querySelector(".search__go"), clr = form.querySelector(".search__clear");
    var setOpen = function (open) {
      form.classList.toggle("is-open", open);
      go.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) input.focus();
    };
    go.addEventListener("click", function (e) {
      if (!form.classList.contains("is-open")) { e.preventDefault(); setOpen(true); }
    });
    clr.addEventListener("click", function () { input.value = ""; setOpen(false); go.focus(); });
    form.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && form.classList.contains("is-open")) { setOpen(false); go.focus(); }
    });
    document.addEventListener("pointerdown", function (e) {
      if (form.classList.contains("is-open") && !input.value && !form.contains(e.target) && !(e.target.closest && e.target.closest("[data-open-search]"))) setOpen(false);
    });
  }
})();

/* کروسل شیشه‌ای چرخشی: کارت‌ها روی یک حلقه‌اند و هر فریم موقعیتشان از زاویه حساب می‌شود؛
   پس هیچ کارتی از وسط بقیه رد نمی‌شود و ترتیب روی‌هم‌قرارگرفتن همیشه پیوسته است. */
(function () {
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var faDigits = "۰۱۲۳۴۵۶۷۸۹";
  function fa(n) { return String(n).replace(/\d/g, function (d) { return faDigits[d]; }); }
  function mod(a, m) { return ((a % m) + m) % m; }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  function initCoverflow(root) {
    var slides = [].slice.call(root.querySelectorAll("[data-slide]"));
    var n = slides.length;
    if (!n) return;
    root.classList.add("is-js");
    var prevBtn = root.querySelector("[data-prev]"), nextBtn = root.querySelector("[data-next]");
    var dotsBox = root.querySelector("[data-dots]"), counter = root.querySelector("[data-counter]");
    var pauseBtn = root.querySelector("[data-pause]"), stage = root.querySelector("[data-stage]");
    var interval = parseInt(root.getAttribute("data-interval"), 10) || 6000;
    root.style.setProperty("--interval", interval + "ms");
    var pos = 0, cur = -1, raf = null, timer = null, hoverPause = false, userPause = reduce, offscreen = false;
    var STEP = 360 / Math.max(n, 3);

    var dots = (dotsBox && n > 1) ? slides.map(function (_, k) {
      var b = document.createElement("button");
      b.type = "button"; b.setAttribute("aria-label", "وبینار " + fa(k + 1));
      b.appendChild(document.createElement("i"));
      b.addEventListener("click", function () { go(k); });
      dotsBox.appendChild(b); return b;
    }) : [];

    // موقعیت هر کارت روی حلقه
    function layout() {
      var w = slides[0].offsetWidth || 340;
      slides.forEach(function (s, k) {
        var o = mod(k - pos + n / 2, n) - n / 2;             // فاصلهٔ علامت‌دار روی حلقه
        var deg = o * STEP, th = deg * Math.PI / 180;
        var c = Math.cos(th), sn = Math.sin(th);
        var x = -sn * w * 1.02;                               // راست‌به‌چپ: «بعدی» سمت چپ
        var z = (c - 1) * w * 0.15;
        var rot = -clamp(deg * 0.3, -34, 34);
        var sc = 0.78 + 0.22 * (c + 1) / 2;
        var op = clamp((c + 0.95) / 0.45, 0, 1);
        s.style.transform = "translate3d(" + x.toFixed(2) + "px,0," + z.toFixed(2) + "px) rotateY(" + rot.toFixed(2) + "deg) scale(" + sc.toFixed(4) + ")";
        s.style.opacity = op.toFixed(3);
        s.style.zIndex = Math.round((c + 1) * 50);
        s.style.visibility = op < 0.02 ? "hidden" : "visible";
        s.style.setProperty("--dim", ((1 - (c + 1) / 2) * 0.38).toFixed(3));
      });
    }
    function setCurrent(k) {
      if (k === cur) return;
      cur = k;
      slides.forEach(function (s, j) {
        s.classList.toggle("is-side", j !== cur);
        s.setAttribute("aria-hidden", j === cur ? "false" : "true");
        [].forEach.call(s.querySelectorAll("a,button"), function (a) { a.tabIndex = j === cur ? 0 : -1; });
      });
      dots.forEach(function (d, j) { d.setAttribute("aria-current", j === cur ? "true" : "false"); });
      if (counter) counter.textContent = fa(cur + 1) + " / " + fa(n);
    }
    function resetTilt() {
      var c = stage.querySelector(".cf-slide:not(.is-side) .cf-card");
      if (c) c.style.transform = "";
    }

    function schedule() {
      clearTimeout(timer);
      var running = n > 1 && !(userPause || hoverPause || offscreen || document.hidden);
      root.classList.toggle("is-paused", !running);
      root.classList.remove("is-running");
      if (running) { void root.offsetWidth; root.classList.add("is-running"); timer = setTimeout(function () { go(cur + 1); }, interval); }
    }
    function go(k) {
      if (n < 2) return;
      k = mod(k, n);
      var d = mod(k - pos + n / 2, n) - n / 2;               // کوتاه‌ترین مسیر روی حلقه
      if (n === 2 && d === -1) d = 1;
      setCurrent(k);
      schedule();
      if (d === 0) return;
      resetTilt();
      var from = pos, target = pos + d, t0 = null, dur = reduce ? 1 : 900;
      if (raf) cancelAnimationFrame(raf);
      function frame(now) {
        if (t0 === null) t0 = now;
        var t = clamp((now - t0) / dur, 0, 1);
        pos = from + (target - from) * ease(t);
        layout();
        if (t < 1) raf = requestAnimationFrame(frame);
        else { raf = null; pos = mod(target, n); layout(); }
      }
      raf = requestAnimationFrame(frame);
    }

    if (n < 2) { [prevBtn, nextBtn, dotsBox, pauseBtn, counter].forEach(function (el) { if (el) el.hidden = true; }); }
    if (nextBtn) nextBtn.addEventListener("click", function () { go(cur + 1); });
    if (prevBtn) prevBtn.addEventListener("click", function () { go(cur - 1); });
    slides.forEach(function (s, k) { s.addEventListener("click", function () { if (k !== cur) go(k); }); });
    if (pauseBtn) pauseBtn.addEventListener("click", function () {
      userPause = !userPause;
      pauseBtn.setAttribute("aria-pressed", userPause ? "true" : "false");
      pauseBtn.setAttribute("aria-label", userPause ? "پخش خودکار" : "توقف");
      schedule();
    });
    root.addEventListener("mouseenter", function () { hoverPause = true; schedule(); });
    root.addEventListener("mouseleave", function () { hoverPause = false; schedule(); });
    root.addEventListener("focusin", function () { hoverPause = true; schedule(); });
    root.addEventListener("focusout", function () { hoverPause = false; schedule(); });
    document.addEventListener("visibilitychange", schedule);
    window.addEventListener("resize", layout);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (e) { offscreen = !e[0].isIntersecting; schedule(); }, { threshold: 0.2 }).observe(root);
    }
    root.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { go(cur + 1); e.preventDefault(); }
      else if (e.key === "ArrowRight") { go(cur - 1); e.preventDefault(); }
    });
    var x0 = null, y0 = 0, swiped = false;
    stage.addEventListener("pointerdown", function (e) { if (e.pointerType === "touch") { x0 = e.clientX; y0 = e.clientY; swiped = false; } });
    stage.addEventListener("pointerup", function (e) {
      if (x0 === null) return;
      var dx = e.clientX - x0, dy = e.clientY - y0; x0 = null;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.2) { swiped = true; go(dx > 0 ? cur + 1 : cur - 1); }
    });
    stage.addEventListener("pointercancel", function () { x0 = null; });
    stage.addEventListener("click", function (e) { if (swiped) { e.preventDefault(); e.stopPropagation(); swiped = false; } }, true);
    // کج‌شدن ملایم کارت وسط با ماوس (فقط وقتی کارت‌ها ساکن‌اند)
    if (!reduce && window.matchMedia("(hover: hover)").matches) {
      stage.addEventListener("mousemove", function (e) {
        if (raf) return;
        var card = stage.querySelector(".cf-slide:not(.is-side) .cf-card");
        if (!card) return;
        var r = card.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
        if (x < 0 || x > r.width || y < 0 || y > r.height) { card.style.transform = ""; return; }
        card.style.transform = "perspective(900px) rotateX(" + ((y - r.height / 2) / (r.height / 2) * -3).toFixed(2) +
          "deg) rotateY(" + ((x - r.width / 2) / (r.width / 2) * 3).toFixed(2) + "deg)";
      });
      stage.addEventListener("mouseleave", resetTilt);
    }
    layout(); setCurrent(0); schedule();
  }
  [].forEach.call(document.querySelectorAll("[data-coverflow]"), initCoverflow);
})();


/* ───── تم شب و روز: دکمهٔ اسلایدی؛ تغییر رنگ به‌صورت دایره‌ای از محل دکمه پخش می‌شود ───── */
(function () {
  var root = document.documentElement;
  var btn = document.querySelector("[data-theme-toggle]");
  if (!btn) return;
  var meta = document.querySelector('meta[name="theme-color"]');
  var lightColor = meta ? meta.getAttribute("content") : "#1479a0";
  if (lightColor === "#0f1b24") lightColor = "#1479a0";
  var DARK_COLOR = "#0f1b24";

  function isDark() { return root.getAttribute("data-theme") === "dark"; }
  function sync() {
    var d = isDark();
    btn.setAttribute("aria-checked", d ? "true" : "false");
    btn.setAttribute("aria-label", d ? "تغییر به تم روز" : "تغییر به تم شب");
    btn.title = d ? "تم روز" : "تم شب";
    if (meta) meta.setAttribute("content", d ? DARK_COLOR : lightColor);
  }
  function apply(theme, save) {
    root.setAttribute("data-theme", theme);
    if (save) { try { localStorage.setItem("theme", theme); } catch (e) {} }
    sync();
  }
  sync();

  btn.addEventListener("click", function () {
    var next = isDark() ? "light" : "dark";
    var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { apply(next, true); return; }
    if (!document.startViewTransition) {
      // مرورگرهای قدیمی‌تر: محو‌شدن ساده‌ی رنگ‌ها
      root.classList.add("theme-anim");
      apply(next, true);
      setTimeout(function () { root.classList.remove("theme-anim"); }, 450);
      return;
    }
    var r = btn.getBoundingClientRect();
    var x = r.left + r.width / 2, y = r.top + r.height / 2;
    var end = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
    var vt = document.startViewTransition(function () { apply(next, true); });
    vt.ready.then(function () {
      root.animate(
        { clipPath: ["circle(0px at " + x + "px " + y + "px)", "circle(" + end + "px at " + x + "px " + y + "px)"] },
        { duration: 650, easing: "ease-in-out", pseudoElement: "::view-transition-new(root)" }
      );
    }, function () {});
  });

  // اگر کاربر هنوز انتخابی نکرده، تغییر تنظیم سیستم‌عامل را دنبال کن
  var mq = window.matchMedia("(prefers-color-scheme: dark)");
  var onMq = function (e) {
    var saved = null; try { saved = localStorage.getItem("theme"); } catch (er) {}
    if (saved !== "dark" && saved !== "light") apply(e.matches ? "dark" : "light", false);
  };
  if (mq.addEventListener) mq.addEventListener("change", onMq);
  // هماهنگی بین تب‌ها
  window.addEventListener("storage", function (e) {
    if (e.key === "theme" && (e.newValue === "dark" || e.newValue === "light")) apply(e.newValue, false);
  });
})();


/* ───── نوار پایین موبایل: برجسته‌کردن صفحهٔ فعلی و باز‌کردن جستجو ───── */
(function () {
  var bar = document.getElementById("tabbar");
  if (!bar) return;
  var path = location.pathname;
  [].forEach.call(bar.querySelectorAll("a[data-tab]"), function (a) {
    var h = a.getAttribute("href") || "";
    var on = h === "/" ? path === "/" : h && path.indexOf(h) === 0;
    if (on) a.setAttribute("aria-current", "page");
  });
  var opener = bar.querySelector("[data-open-search]");
  var form = document.querySelector("[data-search]");
  if (!opener || !form) return;
  var input = form.querySelector("input[name=q]"), go = form.querySelector(".search__go");
  opener.setAttribute("aria-expanded", "false");
  opener.addEventListener("click", function () {
    form.classList.add("is-open");
    if (go) go.setAttribute("aria-expanded", "true");
    if (input) input.focus();
  });
  new MutationObserver(function () {
    opener.setAttribute("aria-expanded", form.classList.contains("is-open") ? "true" : "false");
  }).observe(form, { attributes: true, attributeFilter: ["class"] });
})();
