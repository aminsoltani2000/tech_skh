/*
 * ویرایشگر متن غنی سبک و راست‌به‌چپ (بدون وابستگی و بدون CDN).
 * روی <textarea data-rte> سوار می‌شود؛ مقدار نهایی همان textarea است، پس فرم‌ها و سرور بدون تغییر کار می‌کنند.
 * امنیت: خروجی همواره با فهرست سفید سمت کلاینت پاک می‌شود و سرور هم با nh3 دوباره پاک‌سازی می‌کند
 * (فهرست تگ‌ها دقیقاً هم‌راستا با settings.RICH_TEXT است).
 * بدون JS، textarea معمولی می‌ماند و HTML قابل‌ویرایش است.
 */
(function (root) {
  "use strict";

  /* ───── پاک‌ساز HTML (فهرست سفید) ───── */
  var ALLOWED = {
    A: ["href", "title"], ABBR: [], B: [], BLOCKQUOTE: [], BR: [], CAPTION: [], CODE: [], DIV: [], EM: [],
    FIGCAPTION: [], FIGURE: [], H2: [], H3: [], H4: [], H5: [], HR: [], I: [],
    IMG: ["src", "alt", "title", "width", "height"], LI: [], OL: [], P: [], PRE: [], S: [], SMALL: [],
    SPAN: [], STRONG: [], SUB: [], SUP: [], TABLE: [], TBODY: [], TD: ["colspan", "rowspan"], TFOOT: [],
    TH: ["colspan", "rowspan", "scope"], THEAD: [], TR: [], U: [], UL: []
  };
  var RENAME = { H1: "H2", H6: "H5", STRIKE: "S", DEL: "S", INS: "U" };
  var DROP = { SCRIPT: 1, STYLE: 1, IFRAME: 1, OBJECT: 1, EMBED: 1, NOSCRIPT: 1, TEMPLATE: 1, LINK: 1, META: 1, SVG: 1, MATH: 1,
    FORM: 1, INPUT: 1, BUTTON: 1, TEXTAREA: 1, SELECT: 1, HEAD: 1, TITLE: 1 };

  function safeUrl(v) {
    v = (v || "").trim();
    if (/^[a-z][a-z0-9+.\-]*:/i.test(v)) return /^(https?:|mailto:|tel:)/i.test(v);
    return true; // مسیر نسبی
  }

  // نشانی واردشده را نرمال می‌کند؛ نامعتبر = null (فقط http/https/mailto/tel و مسیر نسبی)
  function normalizeUrl(url) {
    url = (url || "").trim();
    if (!url) return null;
    if (/^[a-z][a-z0-9+.\-]*:/i.test(url)) return /^(https?:|mailto:|tel:)/i.test(url) ? url : null;
    if (url.charAt(0) === "/" || url.charAt(0) === "#") return url;
    if (/^[\w.\-]+\.[a-z]{2,}(\/|$|\?|#)/i.test(url)) return "https://" + url;
    return null;
  }

  function clean(html) {
    var doc = new DOMParser().parseFromString("<!doctype html><body>" + (html || ""), "text/html"); // سند بی‌اثر
    var out = document.createElement("div");
    (function walk(src, dst) {
      for (var n = src.firstChild; n; n = n.nextSibling) {
        if (n.nodeType === 3) { dst.appendChild(document.createTextNode(n.nodeValue)); continue; }
        if (n.nodeType !== 1) continue;
        var tag = n.tagName.toUpperCase();
        if (DROP[tag]) continue;
        tag = RENAME[tag] || tag;
        var attrs = ALLOWED[tag];
        if (!attrs) { walk(n, dst); continue; } // تگ ناشناخته: باز می‌شود و فقط محتوایش می‌ماند
        var e = document.createElement(tag.toLowerCase());
        if (tag === "IMG") { var sv = n.getAttribute("src"); if (!sv || !safeUrl(sv)) continue; } // عکس بدون نشانی معتبر (مثلاً data:) حذف می‌شود
        for (var i = 0; i < attrs.length; i++) {
          var v = n.getAttribute(attrs[i]);
          if (v == null) continue;
          if ((attrs[i] === "href" || attrs[i] === "src") && !safeUrl(v)) continue;
          e.setAttribute(attrs[i], v);
        }
        var dir = n.getAttribute("dir");
        if (dir && /^(rtl|ltr|auto)$/i.test(dir)) e.setAttribute("dir", dir.toLowerCase());
        walk(n, e);
        dst.appendChild(e);
      }
    })(doc.body, out);
    return out.innerHTML;
  }

  function escapeHtml(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function textToHtml(t) {
    return t.replace(/\r\n?/g, "\n").split(/\n{2,}/).map(function (p) {
      return "<p>" + escapeHtml(p).replace(/\n/g, "<br>") + "</p>";
    }).join("");
  }

  /* ───── ساخت ویرایشگر ───── */
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  var BUTTONS = [
    { cmd: "bold", label: "B", title: "پررنگ (Ctrl+B)", cls: "b" },
    { cmd: "italic", label: "I", title: "کج (Ctrl+I)", cls: "i" },
    { cmd: "underline", label: "U", title: "زیرخط (Ctrl+U)", cls: "u" },
    { cmd: "strikeThrough", label: "S", title: "خط‌خورده", cls: "s" },
    "|",
    { block: true },
    "|",
    { cmd: "insertUnorderedList", label: "• ــ", title: "فهرست نقطه‌ای" },
    { cmd: "insertOrderedList", label: "۱. ــ", title: "فهرست شماره‌دار" },
    { cmd: "formatBlock", arg: "<blockquote>", label: "❝", title: "نقل‌قول" },
    "|",
    { action: "link", label: "پیوند", title: "افزودن پیوند" },
    { cmd: "unlink", label: "حذف پیوند", title: "حذف پیوند" },
    { action: "table", label: "جدول", title: "درج جدول" },
    { action: "image", label: "تصویر", title: "درج تصویر از دستگاه" },
    { cmd: "insertHorizontalRule", label: "―", title: "خط جداکننده" },
    "|",
    { cmd: "undo", label: "↶", title: "واگرد (Ctrl+Z)" },
    { cmd: "redo", label: "↷", title: "ازنو (Ctrl+Y)" },
    { cmd: "removeFormat", label: "Tₓ", title: "پاک‌کردن قالب‌بندی" },
    "|",
    { action: "source", label: "</>", title: "ویرایش HTML" }
  ];
  var BLOCKS = [["p", "پاراگراف"], ["h2", "عنوان ۲"], ["h3", "عنوان ۳"], ["h4", "عنوان ۴"]];

  function build(ta) {
    if (ta.dataset.rteInit) return;
    ta.dataset.rteInit = "1";
    try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (_) {}

    var wrap = el("div", "rte");
    var bar = el("div", "rte__bar"); bar.setAttribute("role", "toolbar"); bar.setAttribute("aria-label", "ابزار ویرایش متن");
    var sub = el("div", "rte__sub"); sub.hidden = true;
    var area = el("div", "rte__area");
    area.contentEditable = "true"; area.setAttribute("role", "textbox"); area.setAttribute("aria-multiline", "true");
    area.setAttribute("dir", "rtl");
    var labelEl = ta.id ? document.querySelector('label[for="' + ta.id + '"]') : null;
    if (labelEl) area.setAttribute("aria-label", labelEl.textContent.trim());
    area.dataset.placeholder = ta.getAttribute("placeholder") || "متن را اینجا بنویسید…";

    var saved = null, sourceMode = false, buttons = {}, blockSel = null;

    function isEmpty() {
      if (area.querySelector("img,table,hr,iframe")) return false;
      return area.textContent.trim() === "";
    }
    function sync() {
      if (sourceMode) return;
      area.classList.toggle("is-empty", isEmpty());
      ta.value = isEmpty() ? "" : area.innerHTML;
    }
    function load(html) { area.innerHTML = clean(html); sync(); }

    function saveSel() {
      var s = window.getSelection();
      if (s.rangeCount && area.contains(s.anchorNode)) saved = s.getRangeAt(0).cloneRange();
    }
    function restoreSel() {
      area.focus({ preventScroll: true });
      if (!saved) return;
      var s = window.getSelection(); s.removeAllRanges(); s.addRange(saved);
    }
    function exec(cmd, arg) {
      if (sourceMode) return;
      restoreSel();
      document.execCommand(cmd, false, arg || null);
      sync(); refreshState();
    }

    function refreshState() {
      if (sourceMode) return;
      ["bold", "italic", "underline", "strikeThrough", "insertUnorderedList", "insertOrderedList"].forEach(function (c) {
        if (!buttons[c]) return;
        var on = false; try { on = document.queryCommandState(c); } catch (_) {}
        buttons[c].classList.toggle("is-on", on);
        buttons[c].setAttribute("aria-pressed", on ? "true" : "false");
      });
      if (blockSel) {
        var v = ""; try { v = (document.queryCommandValue("formatBlock") || "").toLowerCase().replace(/[<>]/g, ""); } catch (_) {}
        blockSel.value = /^(h2|h3|h4)$/.test(v) ? v : "p";
      }
    }

    /* نوار کمکی (پیوند / جدول) */
    function showSub(label, placeholder, value, onOk) {
      saveSel();
      sub.hidden = false; sub.textContent = "";
      var input = el("input"); input.type = "text"; input.placeholder = placeholder; input.value = value || "";
      input.setAttribute("aria-label", label); input.dir = "ltr";
      var ok = el("button", "rte__ok", "تأیید"); ok.type = "button";
      var no = el("button", "rte__no", "انصراف"); no.type = "button";
      sub.appendChild(el("span", "rte__sublabel", label)); sub.appendChild(input); sub.appendChild(ok); sub.appendChild(no);
      function close() { sub.hidden = true; restoreSel(); }
      ok.addEventListener("click", function () { if (onOk(input.value.trim()) !== false) { sub.hidden = true; } });
      no.addEventListener("click", close);
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter") { e.preventDefault(); ok.click(); }
        if (e.key === "Escape") { e.preventDefault(); close(); }
      });
      input.focus(); input.select();
    }

    function doLink() {
      var sel = window.getSelection();
      var existing = sel && sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentNode).closest("a");
      showSub("نشانی پیوند", "https://example.ir", existing ? existing.getAttribute("href") : "https://", function (raw) {
        var url = normalizeUrl(raw === "https://" ? "" : raw);
        if (!url) { sub.querySelector("input").classList.add("is-bad"); return false; }
        restoreSel();
        var s = window.getSelection();
        if (s.isCollapsed) document.execCommand("insertHTML", false, '<a href="' + escapeHtml(url).replace(/"/g, "&quot;") + '">' + escapeHtml(url) + "</a>");
        else document.execCommand("createLink", false, url);
        sync();
      });
    }
    function doTable() {
      showSub("سطر × ستون", "3x3", "3x3", function (v) {
        var m = /^(\d{1,2})\s*[x×*]\s*(\d{1,2})$/i.exec(v.replace(/[۰-۹]/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹".indexOf(d); }));
        if (!m || +m[1] < 1 || +m[2] < 1 || +m[1] > 30 || +m[2] > 12) { sub.querySelector("input").classList.add("is-bad"); return false; }
        var r = +m[1], c = +m[2], h = "<table><thead><tr>";
        for (var j = 0; j < c; j++) h += "<th scope=\"col\">عنوان</th>";
        h += "</tr></thead><tbody>";
        for (var i = 1; i < r; i++) { h += "<tr>"; for (var k = 0; k < c; k++) h += "<td><br></td>"; h += "</tr>"; }
        h += "</tbody></table><p><br></p>";
        restoreSel(); document.execCommand("insertHTML", false, h); sync();
      });
    }
    /* درج تصویر: فایل به سرور بارگذاری می‌شود و نشانی آن در متن می‌نشیند (بدون base64 در متن) */
    function uploadImage(file) {
      var url = ta.getAttribute("data-upload-url");
      if (!url || !file) return;
      if (!/^image\/(jpeg|png|webp|gif)$/.test(file.type)) { window.alert("فقط تصویر jpg، png، webp یا gif مجاز است."); return; }
      var tokenEl = ta.form && ta.form.querySelector("[name=csrfmiddlewaretoken]");
      var fd = new FormData(); fd.append("image", file, file.name || "image.png");
      if (buttons.image) { buttons.image.disabled = true; buttons.image.textContent = "…"; }
      function done() { if (buttons.image) { buttons.image.disabled = false; buttons.image.textContent = "تصویر"; } }
      fetch(url, { method: "POST", body: fd, credentials: "same-origin",
        headers: { "X-CSRFToken": tokenEl ? tokenEl.value : "", "X-Requested-With": "XMLHttpRequest" } })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          done();
          if (!res.ok || !res.j.url) { window.alert(res.j.error || "بارگذاری تصویر ناموفق بود."); return; }
          showSub("توضیح تصویر (برای نابینایان و گوگل)", "مثلاً: دانش‌آموزان در کارگاه رباتیک", "", function (alt) {
            restoreSel();
            document.execCommand("insertHTML", false, '<img src="' + escapeHtml(res.j.url).replace(/"/g, "&quot;") + '" alt="' + escapeHtml(alt).replace(/"/g, "&quot;") + '">');
            sync();
          });
        })
        .catch(function () { done(); window.alert("ارتباط با سرور برقرار نشد."); });
    }
    function doImage() {
      if (!ta.getAttribute("data-upload-url")) { window.alert("بارگذاری تصویر در این صفحه فعال نیست."); return; }
      saveSel();
      var inp = document.createElement("input"); inp.type = "file"; inp.accept = "image/jpeg,image/png,image/webp,image/gif";
      inp.addEventListener("change", function () { if (inp.files && inp.files[0]) uploadImage(inp.files[0]); });
      inp.click();
    }
    function toggleSource() {
      sourceMode = !sourceMode;
      wrap.classList.toggle("is-source", sourceMode);
      buttons.source.classList.toggle("is-on", sourceMode);
      Array.prototype.forEach.call(bar.querySelectorAll("button,select"), function (b) { if (b !== buttons.source) b.disabled = sourceMode; });
      sub.hidden = true;
      if (sourceMode) { ta.value = isEmpty() ? "" : area.innerHTML; ta.hidden = false; area.hidden = true; ta.focus(); }
      else { var h = ta.value; ta.hidden = true; area.hidden = false; load(h); area.focus(); }
    }

    /* نوار ابزار */
    BUTTONS.forEach(function (b) {
      if (b === "|") { bar.appendChild(el("span", "rte__sep")); return; }
      if (b.block) {
        blockSel = el("select", "rte__block"); blockSel.setAttribute("aria-label", "قالب بند");
        BLOCKS.forEach(function (o) { var op = el("option", null, o[1]); op.value = o[0]; blockSel.appendChild(op); });
        blockSel.addEventListener("mousedown", saveSel);
        blockSel.addEventListener("change", function () { exec("formatBlock", "<" + blockSel.value + ">"); });
        bar.appendChild(blockSel); return;
      }
      var btn = el("button", "rte__btn" + (b.cls ? " rte__btn--" + b.cls : ""), b.label);
      btn.type = "button"; btn.title = b.title; btn.setAttribute("aria-label", b.title);
      btn.addEventListener("mousedown", function (e) { e.preventDefault(); saveSel(); }); // فوکوس از متن نرود
      btn.addEventListener("click", function () {
        if (b.action === "link") doLink();
        else if (b.action === "table") doTable();
        else if (b.action === "image") doImage();
        else if (b.action === "source") toggleSource();
        else exec(b.cmd, b.arg);
      });
      buttons[b.cmd || b.action] = btn;
      bar.appendChild(btn);
    });

    /* رویدادهای ناحیهٔ ویرایش */
    area.addEventListener("input", sync);
    area.addEventListener("blur", function () { saveSel(); sync(); });
    area.addEventListener("keyup", function () { saveSel(); refreshState(); });
    area.addEventListener("mouseup", function () { saveSel(); refreshState(); });
    area.addEventListener("focus", function () {
      if (isEmpty() && !area.querySelector("p,h2,h3,h4,ul,ol,blockquote")) {
        area.innerHTML = "<p><br></p>";
        var r = document.createRange(); r.setStart(area.firstChild, 0); r.collapse(true);
        var s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
      }
    });
    area.addEventListener("paste", function (e) {
      var cd = e.clipboardData; if (!cd) return;
      if (cd.files && cd.files.length && /^image\//.test(cd.files[0].type) && ta.getAttribute("data-upload-url")) {
        e.preventDefault(); saveSel(); uploadImage(cd.files[0]); return; // اسکرین‌شات/عکس کپی‌شده
      }
      e.preventDefault();
      var html = cd.getData("text/html"), text = cd.getData("text/plain");
      var out = html ? clean(html) : textToHtml(text || "");
      document.execCommand("insertHTML", false, out);
      sync();
    });
    area.addEventListener("drop", function (e) { e.preventDefault(); }); // جلوگیری از رها کردن HTML ناخواسته
    document.addEventListener("selectionchange", function () { if (document.activeElement === area) refreshState(); });

    if (ta.form) ta.form.addEventListener("submit", function () { if (!sourceMode) sync(); });

    ta.parentNode.insertBefore(wrap, ta);
    wrap.appendChild(bar); wrap.appendChild(sub); wrap.appendChild(area); wrap.appendChild(ta);
    ta.hidden = true; ta.classList.add("rte__source"); ta.dir = "ltr";
    load(ta.value);
  }

  function init(scope) {
    var nodes = (scope || document).querySelectorAll("textarea[data-rte]");
    for (var i = 0; i < nodes.length; i++) {
      if (nodes[i].name && nodes[i].name.indexOf("__prefix__") !== -1) continue;
      build(nodes[i]);
    }
  }

  var api = { init: init, clean: clean };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else {
    root.RTE = api;
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { init(); });
    else init();
  }
})(typeof window !== "undefined" ? window : this);
