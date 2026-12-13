/* رفتارهای سبک پنل مدیریت (بدون وابستگی). بدون JS هم همهٔ صفحه‌ها و فرم‌ها کار می‌کنند. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function fa(v) { return String(v).replace(/\d/g, function (d) { return FA[d]; }); }
  function fmtBytes(n) {
    if (n == null) return "—";
    var u = ["بایت", "کیلوبایت", "مگابایت", "گیگابایت", "ترابایت"], i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    var t = i === 0 ? String(Math.round(n)) : (Math.round(n * 10) / 10).toString().replace(".", "٫");
    return fa(t) + " " + u[i];
  }

  /* منوی کناری در موبایل */
  var side = $("#side"), back = $(".side-backdrop");
  function sideOpen(o) { if (!side) return; side.classList.toggle("is-open", o); if (back) back.hidden = !o; }
  $$("[data-side-toggle]").forEach(function (b) { b.addEventListener("click", function () { sideOpen(!side.classList.contains("is-open")); }); });
  $$("[data-side-close]").forEach(function (b) { b.addEventListener("click", function () { sideOpen(false); }); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") sideOpen(false); });

  /* موقعیت اسکرول سایدبار بین صفحه‌ها حفظ می‌شود و گزینهٔ فعال همیشه دیده می‌شود */
  if (side) {
    var saveSide = function () { try { sessionStorage.setItem("dashSideScroll", String(side.scrollTop)); } catch (e) {} };
    side.addEventListener("click", saveSide);
    window.addEventListener("pagehide", saveSide);
    var act = side.querySelector("a.is-active");
    if (act) {
      var top = act.offsetTop, h = act.offsetHeight;
      if (top < side.scrollTop + 8 || top + h > side.scrollTop + side.clientHeight - 8) side.scrollTop = Math.max(0, top - side.clientHeight / 3);
    }
  }

  /* بستن پیام‌ها و ناپدیدشدن خودکار پیام موفقیت */
  $$("[data-dismiss]").forEach(function (b) { b.addEventListener("click", function () { b.closest(".alert").remove(); }); });
  $$(".alert--success").forEach(function (a) { setTimeout(function () { a.style.transition = "opacity .4s"; a.style.opacity = "0"; setTimeout(function () { a.remove(); }, 450); }, 6000); });

  /* بستن منوی کاربر با کلیک بیرون */
  document.addEventListener("click", function (e) { $$("details.usermenu[open]").forEach(function (d) { if (!d.contains(e.target)) d.removeAttribute("open"); }); });

  /* انتخاب گروهی در فهرست‌ها */
  var bulk = $("[data-bulk]");
  if (bulk) {
    var bar = $("[data-bulkbar]", bulk), cnt = $("[data-bulk-count]", bulk), all = $("[data-check-all]", bulk);
    var checks = function () { return $$("[data-check]", bulk); };
    var refresh = function () {
      var n = checks().filter(function (c) { return c.checked; }).length;
      if (cnt) cnt.textContent = fa(n);
      if (bar) bar.hidden = n === 0;
      if (all) all.checked = n > 0 && n === checks().length;
    };
    if (all) all.addEventListener("change", function () { checks().forEach(function (c) { c.checked = all.checked; }); refresh(); });
    bulk.addEventListener("change", function (e) { if (e.target.matches("[data-check]")) refresh(); });
    bulk.addEventListener("click", function (e) {
      var b = e.target.closest("[data-confirm]");
      if (b && !window.confirm(b.getAttribute("data-confirm"))) e.preventDefault();
    });
  }

  /* نمایش/پنهان‌کردن گذرواژه */
  $$("[data-toggle-password]").forEach(function (b) {
    b.addEventListener("click", function () {
      var input = $("input", b.closest(".pw"));
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      b.setAttribute("aria-pressed", show ? "true" : "false");
      b.setAttribute("aria-label", show ? "پنهان‌کردن گذرواژه" : "نمایش گذرواژه");
    });
  });

  /* پیش‌نمایش تصویر انتخاب‌شده (تصویر شاخص و پیوست‌ها) */
  document.addEventListener("change", function (e) {
    var inp = e.target;
    if (!(inp instanceof HTMLInputElement) || inp.type !== "file" || !window.FileReader) return;
    if (inp.closest(".ff")) return; // کادر انتخاب فایل (file-drop.js) پیش‌نمایش خودش را دارد
    var old = inp.parentNode.querySelector(".preview"); if (old) old.remove();
    var f = inp.files && inp.files[0];
    if (!f || f.type.indexOf("image/") !== 0) return;
    var r = new FileReader();
    r.onload = function () { var img = document.createElement("img"); img.className = "preview"; img.alt = ""; img.src = r.result; inp.insertAdjacentElement("afterend", img); };
    r.readAsDataURL(f);
  });

  /* فرم ویرایش: هشدار خروج بدون ذخیره + جلوگیری از ثبت دوباره + نوار پیشرفت آپلود */
  var form = $("[data-editor]");
  if (form) {
    var dirty = false, submitting = false, xhr = null;
    var upbar = $("[data-upbar]", form), upText = $("[data-up-text]", form), upSub = $("[data-up-sub]", form),
        upFill = $("[data-up-fill]", form), upMeter = upFill && upFill.parentNode;
    form.addEventListener("input", function () { dirty = true; });
    window.addEventListener("beforeunload", function (e) { if (dirty && !submitting) { e.preventDefault(); e.returnValue = ""; } });
    window.addEventListener("pageshow", function (e) { if (e.persisted) unlock(); }); // برگشت با دکمهٔ Back

    function lock(busy) {
      submitting = true; form.classList.add("is-locked");
      if (upbar) { upbar.hidden = false; if (upMeter) upMeter.classList.toggle("is-busy", !!busy); }
      setTimeout(function () { $$(".savebar button", form).forEach(function (b) { b.disabled = true; }); }, 0);
    }
    function unlock() {
      submitting = false; xhr = null; form.classList.remove("is-locked");
      if (upbar) upbar.hidden = true;
      $$(".savebar button", form).forEach(function (b) { b.disabled = false; });
    }
    function setProgress(pct, text, sub) {
      if (upMeter) upMeter.classList.remove("is-busy");
      if (upFill) upFill.style.width = pct + "%";
      if (upText) upText.textContent = text;
      if (upSub) upSub.textContent = sub || "";
    }
    // پس از خطای اعتبارسنجی، صفحهٔ خطادار را می‌نشانیم و فایل‌های انتخاب‌شده را سر جایشان برمی‌گردانیم تا دوباره انتخاب نکنید
    function showResponseHtml(html, keep) {
      document.open(); document.write(html); document.close();
      var tries = 0;
      (function swap() {
        var nf = document.querySelector("[data-editor]");
        if (!nf || document.readyState !== "complete") { if (tries++ < 100) setTimeout(swap, 50); return; }
        var kept = 0;
        keep.forEach(function (old) {
          var target = nf.querySelector('input[type="file"][name="' + old.getAttribute("name") + '"]');
          if (target) { target.replaceWith(old); old.dispatchEvent(new Event("change", { bubbles: true })); kept++; }
        });
        if (kept) {
          var note = document.createElement("div"); note.className = "alert alert--warning"; note.setAttribute("role", "status");
          note.innerHTML = "<span>فایل‌هایی که انتخاب کرده بودید حفظ شده‌اند؛ پس از اصلاح خطاها دوباره ذخیره کنید.</span>";
          nf.insertBefore(note, nf.firstChild);
        }
      })();
    }

    form.addEventListener("submit", function (e) {
      if (submitting) { e.preventDefault(); return; }       // کلیک دوباره
      var sub = e.submitter;
      if (sub && sub.name && !$('input[type="hidden"][data-sub]', form)) {                      // دکمه‌ای که فشرده شد (مثل «ذخیره و ادامه»)
        var h = document.createElement("input"); h.type = "hidden"; h.name = sub.name; h.value = sub.value; h.setAttribute("data-sub", "1"); form.appendChild(h);
      }
      var withFiles = $$('input[type="file"]', form).filter(function (i) { return i.files && i.files.length; });
      if (!withFiles.length || !window.FormData || !window.XMLHttpRequest) { lock(true); if (upText) upText.textContent = "در حال ذخیره…"; return; }

      e.preventDefault();
      lock(false);
      setProgress(0, "در حال بارگذاری…", "");
      var fd = new FormData(form);
      xhr = new XMLHttpRequest();
      xhr.open("POST", form.getAttribute("action") || window.location.href);
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      var t0 = Date.now();
      xhr.upload.onprogress = function (ev) {
        if (!ev.lengthComputable) return;
        var pct = Math.round(ev.loaded / ev.total * 100), sec = Math.max(1, (Date.now() - t0) / 1000);
        setProgress(pct, pct < 100 ? "در حال بارگذاری… " + fa(pct) + "٪" : "در حال پردازش روی سرور…",
          fmtBytes(ev.loaded) + " از " + fmtBytes(ev.total) + " · " + fmtBytes(ev.loaded / sec) + " در ثانیه");
        if (pct >= 100 && upMeter) upMeter.classList.add("is-busy");
      };
      xhr.onload = function () {
        var ct = xhr.getResponseHeader("Content-Type") || "";
        if (xhr.status === 200 && ct.indexOf("application/json") === 0) {
          try { var j = JSON.parse(xhr.responseText); if (j.redirect) { dirty = false; window.location.href = j.redirect; return; } } catch (_) {}
        }
        if (xhr.status === 403 || xhr.status === 401) { unlock(); window.alert("نشست شما تمام شده یا دسترسی ندارید؛ صفحه را دوباره باز کنید."); return; }
        if (xhr.status === 413) { unlock(); window.alert("حجم فایل‌ها از سقف سرور بیشتر است (nginx: client_max_body_size)."); return; }
        showResponseHtml(xhr.responseText, withFiles);
      };
      xhr.onerror = function () { unlock(); window.alert("ارتباط قطع شد. فایل‌های انتخاب‌شده هنوز در فرم هست؛ دوباره ذخیره کنید."); };
      xhr.onabort = function () { unlock(); };
      xhr.send(fd);
    });
    var cancel = $("[data-up-cancel]", form);
    if (cancel) cancel.addEventListener("click", function () { if (xhr) xhr.abort(); else unlock(); });
  }

  /* نشانگرهای زندهٔ سرور */
  $$("[data-live-url]").forEach(function (box) {
    var url = box.getAttribute("data-live-url"), fails = 0, timer;
    function set(g, pct, sub) {
      var el = $('[data-g="' + g + '"]', box); if (!el) return;
      var v = $("[data-v]", el), m = $(".meter", el), i = $(".meter i", el), s = $("[data-s]", el);
      if (pct == null) { v.textContent = "—"; i.style.width = "0"; return; }
      v.textContent = fa(Math.round(pct * 10) / 10).replace(".", "٫") + "٪";
      i.style.width = Math.min(100, pct) + "%";
      m.className = "meter meter--" + (pct >= 90 ? "bad" : pct >= 75 ? "warn" : "ok");
      if (sub && s) s.textContent = sub;
    }
    function tick() {
      fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (d) {
          fails = 0; document.body.classList.remove("live-off");
          set("cpu", d.cpu.percent, fa(d.cpu.cores) + " هسته");
          set("ram", d.ram.percent, fmtBytes(d.ram.used) + " از " + fmtBytes(d.ram.total));
          set("disk", d.disk.percent, fmtBytes(d.disk.used) + " از " + fmtBytes(d.disk.total));
          $$('[data-live-text="process_rss"]').forEach(function (n) { n.textContent = fmtBytes(d.process_rss); });
        })
        .catch(function () { if (++fails >= 3) { document.body.classList.add("live-off"); clearInterval(timer); } });
    }
    timer = setInterval(function () { if (!document.hidden) tick(); }, 5000);
    tick();
  });

  /* کپی لینک دعوت/بازنشانی */
  $$("[data-copy-btn]").forEach(function (b) {
    b.addEventListener("click", function () {
      var src = $("[data-copy-source]"); if (!src) return;
      src.select();
      var done = function () { var t = b.textContent; b.textContent = "کپی شد ✓"; setTimeout(function () { b.textContent = t; }, 2000); };
      if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(src.value).then(done, function () { document.execCommand("copy"); done(); }); }
      else { try { document.execCommand("copy"); done(); } catch (e) {} }
    });
  });

  /* پس از خطای فرم: تمرکز روی خلاصهٔ خطا؛ کلیک روی هر خطا به فیلدش می‌پرد و باز می‌شود (حتی داخل بخش جمع‌شده) */
  var errBox = $("[data-error-summary]");
  if (errBox) {
    errBox.focus({ preventScroll: true });
    errBox.scrollIntoView({ block: "center" });
    errBox.addEventListener("click", function (e) {
      var a = e.target.closest("a[href^='#']"); if (!a) return;
      var el = document.getElementById(a.getAttribute("href").slice(1)); if (!el) return;
      e.preventDefault();
      var d = el.closest("details"); while (d) { d.open = true; d = d.parentElement && d.parentElement.closest("details"); }
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      var box = el.closest(".fld"); if (box) { box.classList.remove("is-flash"); void box.offsetWidth; box.classList.add("is-flash"); }
      if (el.focus) el.focus({ preventScroll: true });
    });
  }
})();
