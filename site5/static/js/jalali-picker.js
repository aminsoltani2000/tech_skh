/*
 * انتخابگر تاریخ شمسی «غلتکی» (Drum / Wheel) برای فیلدهای تاریخ و تاریخ‌وساعت.
 *  - ورودی‌های دارای data-jalali="date|datetime" را جایگزین می‌کند؛ مقدار پنهان همچنان میلادی
 *    (YYYY-MM-DD یا YYYY-MM-DDTHH:MM) است، پس سمت سرور هیچ تغییری لازم ندارد.
 *  - هر ستون (روز، ماه، سال، ساعت، دقیقه) حلقه‌ای است: بعد از ۳۰ دوباره ۱ می‌آید.
 *  - تعداد روزهای ماه (۲۹/۳۰/۳۱) و کبیسه‌بودن اسفند خودکار رعایت می‌شود؛ اگر ماه عوض شود و روز
 *    انتخاب‌شده در ماه جدید نباشد (مثلاً ۳۱ مهر ← آبان) به آخرین روز ماه می‌رود.
 *  - ورودی: چرخ ماوس، کشیدن با موس/لمس (با اینرسی)، کلیک روی ردیف، کلیدهای ↑ ↓ PageUp PageDown.
 *  بدون JS، همان ورودی date/datetime-local مرورگر کار می‌کند.
 */
(function () {
  "use strict";
  var J = window.JalaliCore;
  if (!J) return;

  var ROW = 40, VISIBLE = 5, HEIGHT = ROW * VISIBLE, CENTER = HEIGHT / 2;
  var WEEKDAYS = ["یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه"];
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function mod(a, n) { return ((a % n) + n) % n; }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  /* ───────────── یک ستون غلتکی حلقه‌ای ───────────── */
  function Wheel(opts) {
    var self = this;
    this.n = opts.n;
    this.label = opts.label;
    this.format = opts.format;
    this.onChange = opts.onChange || function () {};
    this.pos = this.target = opts.index || 0;
    this.lastIdx = mod(Math.round(this.pos), this.n);
    this.acc = 0;
    this.raf = null;

    this.root = el("div", "jw");
    this.root.setAttribute("role", "spinbutton");
    this.root.setAttribute("tabindex", "0");
    this.root.setAttribute("aria-label", this.label);
    this.list = el("div", "jw__list");
    this.band = el("div", "jw__band");
    this.root.appendChild(el("div", "jw__title", this.label));
    var viewport = el("div", "jw__view");
    viewport.appendChild(this.band);
    viewport.appendChild(this.list);
    this.root.appendChild(viewport);
    this.viewport = viewport;

    this.items = [];
    for (var i = 0; i < VISIBLE + 4; i++) {
      var it = el("div", "jw__item");
      it.setAttribute("aria-hidden", "true");
      this.list.appendChild(it);
      this.items.push(it);
    }
    this._bind();
    this.render();
  }

  Wheel.prototype.index = function () { return mod(Math.round(this.pos), this.n); };

  Wheel.prototype.render = function () {
    var base = Math.floor(this.pos) - Math.floor(this.items.length / 2) + 1;
    for (var i = 0; i < this.items.length; i++) {
      var idx = base + i, off = idx - this.pos;
      var it = this.items[i], text = this.format(mod(idx, this.n));
      if (it.textContent !== text) it.textContent = text;
      var dist = Math.abs(off);
      var angle = Math.max(-75, Math.min(75, -off * 24));
      it.style.transform = "translateY(" + (CENTER - ROW / 2 + off * ROW).toFixed(2) + "px) rotateX(" + angle.toFixed(1) + "deg)";
      it.style.opacity = Math.max(0, 1 - dist / 3).toFixed(2);
      it.classList.toggle("is-sel", dist < 0.5);
    }
    var cur = this.index();
    this.root.setAttribute("aria-valuenow", cur);
    this.root.setAttribute("aria-valuetext", this.format(cur));
    if (cur !== this.lastIdx) { this.lastIdx = cur; this.onChange(cur); }
  };

  Wheel.prototype.goTo = function (t) {
    this.target = t;
    if (reduceMotion) { this.pos = t; this.render(); return; }
    if (this.raf) return;
    var self = this, last = performance.now();
    function frame(now) {
      var dt = Math.min(64, now - last); last = now;
      var diff = self.target - self.pos;
      if (Math.abs(diff) < 0.002) { self.pos = self.target; self.raf = null; self.render(); return; }
      self.pos += diff * (1 - Math.exp(-dt / 70));
      self.render();
      self.raf = requestAnimationFrame(frame);
    }
    this.raf = requestAnimationFrame(frame);
  };

  Wheel.prototype.step = function (k) { this.goTo(Math.round(this.target) + k); };

  // تغییر تعداد مقادیر ستون (مثلاً روزهای ماه)؛ مقدار فعلی به بازه برش می‌خورد.
  Wheel.prototype.setN = function (n, index) {
    if (n === this.n && index === this.index()) return;
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = null; }
    this.n = n;
    this.pos = this.target = Math.min(index, n - 1);
    this.lastIdx = mod(Math.round(this.pos), this.n);
    this.render();
  };

  Wheel.prototype.setIndex = function (index) {
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = null; }
    this.pos = this.target = index;
    this.lastIdx = mod(index, this.n);
    this.render();
  };

  Wheel.prototype._bind = function () {
    var self = this, v = this.viewport, drag = null;

    v.addEventListener("wheel", function (e) {
      e.preventDefault();
      var dy = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY;
      self.acc += dy;
      while (Math.abs(self.acc) >= 90) { self.step(self.acc > 0 ? 1 : -1); self.acc -= Math.sign(self.acc) * 90; } // یک «تق» چرخ ماوس = یک ردیف
    }, { passive: false });

    v.addEventListener("pointerdown", function (e) {
      if (e.button !== undefined && e.button !== 0) return;
      if (self.raf) { cancelAnimationFrame(self.raf); self.raf = null; }
      drag = { y0: e.clientY, p0: self.pos, moved: false, samples: [{ y: e.clientY, t: performance.now() }] };
      if (v.setPointerCapture) { try { v.setPointerCapture(e.pointerId); } catch (_) {} }
      self.root.focus({ preventScroll: true });
    });
    v.addEventListener("pointermove", function (e) {
      if (!drag) return;
      var dy = e.clientY - drag.y0;
      if (Math.abs(dy) > 4) drag.moved = true;
      if (!drag.moved) return;
      self.pos = drag.p0 - dy / ROW;
      self.target = self.pos;
      drag.samples.push({ y: e.clientY, t: performance.now() });
      if (drag.samples.length > 6) drag.samples.shift();
      self.render();
    });
    function end(e) {
      if (!drag) return;
      var d = drag; drag = null;
      if (!d.moved) { // کلیک: ردیف کلیک‌شده به مرکز می‌آید
        var rect = v.getBoundingClientRect();
        var off = Math.round((e.clientY - rect.top - CENTER) / ROW);
        self.pos = self.target = Math.round(self.pos);
        self.goTo(self.target + off);
        return;
      }
      var s = d.samples, a = s[0], b = s[s.length - 1];
      var vel = b.t > a.t ? (a.y - b.y) / (b.t - a.t) / ROW : 0; // ردیف بر میلی‌ثانیه
      self.goTo(Math.round(self.pos + Math.max(-8, Math.min(8, vel * 110))));
    }
    v.addEventListener("pointerup", end);
    v.addEventListener("pointercancel", end);

    this.root.addEventListener("keydown", function (e) {
      var k = e.key;
      if (k === "ArrowUp") self.step(-1);
      else if (k === "ArrowDown") self.step(1);
      else if (k === "PageUp") self.step(-5);
      else if (k === "PageDown") self.step(5);
      else return;
      e.preventDefault();
    });
  };

  /* ───────────── مقدار ↔ متن ───────────── */
  function parseValue(str, withTime) {
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(str || "");
    if (!m) return null;
    var j = J.fromGregorian(+m[1], +m[2], +m[3]);
    return { y: j.y, m: j.m, d: j.d, h: withTime ? +(m[4] || 0) : 0, mi: withTime ? +(m[5] || 0) : 0 };
  }
  function toIso(s, withTime) {
    var g = J.toGregorian(s.y, s.m, s.d);
    var iso = g.y + "-" + J.pad2(g.m) + "-" + J.pad2(g.d);
    return withTime ? iso + "T" + J.pad2(s.h) + ":" + J.pad2(s.mi) : iso;
  }
  function human(s, withTime) {
    var t = J.faDigits(s.d) + " " + J.MONTHS[s.m - 1] + " " + J.faDigits(s.y);
    return withTime ? t + "، " + J.faDigits(J.pad2(s.h) + ":" + J.pad2(s.mi)) : t;
  }
  function weekday(s) {
    var g = J.toGregorian(s.y, s.m, s.d);
    return WEEKDAYS[new Date(Date.UTC(g.y, g.m - 1, g.d)).getUTCDay()];
  }
  function today(withTime) {
    var n = new Date(), j = J.fromGregorian(n.getFullYear(), n.getMonth() + 1, n.getDate());
    return { y: j.y, m: j.m, d: j.d, h: withTime ? n.getHours() : 0, mi: withTime ? n.getMinutes() : 0 };
  }

  /* ───────────── پنجرهٔ انتخاب ───────────── */
  function openDialog(cfg) {
    var withTime = cfg.withTime;
    var s = cfg.value ? Object.assign({}, cfg.value) : today(withTime);
    var nowY = today(false).y;
    var yMin = Math.min(nowY - cfg.yearsBefore, s.y), yMax = Math.max(nowY + cfg.yearsAfter, s.y);
    var yearCount = yMax - yMin + 1;
    var opener = document.activeElement;

    var backdrop = el("div", "jp-backdrop");
    var dlg = el("div", "jp-dialog");
    dlg.setAttribute("role", "dialog"); dlg.setAttribute("aria-modal", "true"); dlg.setAttribute("dir", "rtl");
    dlg.setAttribute("aria-label", cfg.title || "انتخاب تاریخ");
    var head = el("div", "jp-head");
    head.appendChild(el("strong", "jp-title", cfg.title || "انتخاب تاریخ"));
    var preview = el("div", "jp-preview");
    head.appendChild(preview);
    dlg.appendChild(head);

    var row = el("div", "jp-wheels");
    function refresh() { preview.textContent = weekday(s) + " " + human(s, withTime); }

    var dayW = new Wheel({
      label: "روز", n: J.monthLength(s.y, s.m), index: s.d - 1,
      format: function (i) { return J.faDigits(i + 1); },
      onChange: function (i) { s.d = i + 1; refresh(); }
    });
    function syncDays() {
      var len = J.monthLength(s.y, s.m);
      if (s.d > len) s.d = len;
      dayW.setN(len, s.d - 1);
      refresh();
    }
    var monthW = new Wheel({
      label: "ماه", n: 12, index: s.m - 1,
      format: function (i) { return J.MONTHS[i]; },
      onChange: function (i) { s.m = i + 1; syncDays(); }
    });
    var yearW = new Wheel({
      label: "سال", n: yearCount, index: s.y - yMin,
      format: function (i) { return J.faDigits(yMin + i); },
      onChange: function (i) { s.y = yMin + i; syncDays(); }
    });
    row.appendChild(dayW.root); row.appendChild(monthW.root); row.appendChild(yearW.root);

    var hourW, minW;
    if (withTime) {
      var time = el("div", "jp-time");
      hourW = new Wheel({
        label: "ساعت", n: 24, index: s.h,
        format: function (i) { return J.faDigits(J.pad2(i)); },
        onChange: function (i) { s.h = i; refresh(); }
      });
      minW = new Wheel({
        label: "دقیقه", n: 60, index: s.mi,
        format: function (i) { return J.faDigits(J.pad2(i)); },
        onChange: function (i) { s.mi = i; refresh(); }
      });
      time.appendChild(hourW.root); time.appendChild(el("span", "jp-colon", ":")); time.appendChild(minW.root);
      row.appendChild(time);
    }
    dlg.appendChild(row);
    refresh();

    var actions = el("div", "jp-actions");
    var ok = el("button", "btn btn--sm", "تأیید"); ok.type = "button";
    var todayBtn = el("button", "btn btn--ghost btn--sm", withTime ? "اکنون" : "امروز"); todayBtn.type = "button";
    var cancel = el("button", "btn btn--ghost btn--sm", "انصراف"); cancel.type = "button";
    actions.appendChild(ok); actions.appendChild(todayBtn);
    var clear = null;
    if (!cfg.required && cfg.value) { clear = el("button", "btn btn--ghost btn--sm jp-clear", "پاک کردن"); clear.type = "button"; actions.appendChild(clear); }
    actions.appendChild(cancel);
    dlg.appendChild(actions);

    function close() {
      document.removeEventListener("keydown", onKey, true);
      document.documentElement.classList.remove("jp-lock");
      backdrop.remove();
      if (opener && opener.focus) opener.focus();
    }
    function onKey(e) {
      if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "Enter" && !(e.target && e.target.tagName === "BUTTON")) { e.preventDefault(); ok.click(); }
      else if (e.key === "Tab") { // حبس فوکوس داخل پنجره
        var f = dlg.querySelectorAll("[tabindex='0'],button");
        if (!f.length) return;
        var first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    }
    ok.addEventListener("click", function () { cfg.onPick(s); close(); });
    cancel.addEventListener("click", close);
    if (clear) clear.addEventListener("click", function () { cfg.onPick(null); close(); });
    todayBtn.addEventListener("click", function () {
      var t = today(withTime);
      s.y = Math.max(yMin, Math.min(yMax, t.y)); s.m = t.m; s.d = t.d; s.h = t.h; s.mi = t.mi;
      yearW.setIndex(s.y - yMin); monthW.setIndex(s.m - 1);
      dayW.setN(J.monthLength(s.y, s.m), s.d - 1); dayW.setIndex(s.d - 1);
      if (withTime) { hourW.setIndex(s.h); minW.setIndex(s.mi); }
      refresh();
    });
    backdrop.addEventListener("pointerdown", function (e) { if (e.target === backdrop) close(); });

    backdrop.appendChild(dlg);
    document.body.appendChild(backdrop);
    document.documentElement.classList.add("jp-lock");
    document.addEventListener("keydown", onKey, true);
    dayW.root.focus();
  }

  /* ───────────── اتصال به ورودی‌ها ───────────── */
  function enhance(input) {
    if (input.dataset.jpInit) return;
    var withTime = input.dataset.jalali === "datetime";
    input.dataset.jpInit = "1";
    var required = input.required;
    input.required = false;
    input.type = "hidden"; // مقدار میلادی همان‌طور که هست به سرور می‌رود

    var wrap = el("div", "jp-field");
    var btn = el("button", "jp-field__btn"); btn.type = "button";
    btn.setAttribute("aria-haspopup", "dialog");
    var x = el("button", "jp-field__x", "×"); x.type = "button"; x.setAttribute("aria-label", "پاک کردن تاریخ");
    wrap.appendChild(btn); wrap.appendChild(x);
    input.parentNode.insertBefore(wrap, input.nextSibling);

    var labelEl = input.id ? document.querySelector('label[for="' + input.id + '"]') : null;
    var title = labelEl ? labelEl.textContent.replace(/[:：]\s*$/, "").trim() : "";

    function paint() {
      var v = parseValue(input.value, withTime);
      btn.textContent = v ? human(v, withTime) : (input.dataset.placeholder || "انتخاب تاریخ…");
      btn.classList.toggle("is-empty", !v);
      x.hidden = !v || required;
    }
    function set(v) {
      input.value = v ? toIso(v, withTime) : "";
      paint();
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    btn.addEventListener("click", function () {
      openDialog({
        withTime: withTime, required: required, title: title,
        value: parseValue(input.value, withTime),
        yearsBefore: +(input.dataset.yearsBefore || 10), yearsAfter: +(input.dataset.yearsAfter || 10),
        onPick: set
      });
    });
    x.addEventListener("click", function () { set(null); });
    paint();
  }

  function init(root) {
    var nodes = (root || document).querySelectorAll("input[data-jalali]");
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i].name && nodes[i].name.indexOf("__prefix__") !== -1) continue; // قالب ردیف جدید
      enhance(nodes[i]);
    }
  }
  window.JalaliPicker = { init: init };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { init(); });
  else init();
})();
