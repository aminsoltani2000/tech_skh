/* انتخاب فایل زیبا: کادر کشیدن‌ورهاکردن، نمایش نام/حجم/نوع فایل انتخاب‌شده و دکمهٔ حذف.
   ورودی اصلی (input[type=file]) سر جایش می‌ماند؛ پس ارسال فرم، نوار پیشرفت و اعتبارسنجی سرور بدون تغییر کار می‌کنند.
   برای ردیف‌های تازهٔ فرم‌ست: window.FileDrop.init(node) */
(function () {
  "use strict";
  var ICONS = { pdf: "PDF", doc: "DOC", docx: "DOC", xls: "XLS", xlsx: "XLS", ppt: "PPT", pptx: "PPT", zip: "ZIP", rar: "ZIP", "7z": "ZIP",
                jpg: "IMG", jpeg: "IMG", png: "IMG", webp: "IMG", gif: "IMG", mp4: "VID", webm: "VID", mkv: "VID",
                mp3: "AUD", ogg: "AUD", wav: "AUD", m4a: "AUD", txt: "TXT", csv: "CSV" };
  var KIND = { IMG: "image", VID: "video", AUD: "audio" };
  var DIGITS = "۰۱۲۳۴۵۶۷۸۹";

  function fa(s) { return String(s).replace(/\d/g, function (d) { return DIGITS[d]; }); }
  function size(n) {
    var u = ["بایت", "کیلوبایت", "مگابایت", "گیگابایت"], i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return fa(i === 0 ? Math.round(n) : (Math.round(n * 10) / 10).toString().replace(".", "٫")) + " " + u[i];
  }
  function ext(name) { var m = /\.([A-Za-z0-9]+)$/.exec(name || ""); return m ? m[1].toLowerCase() : ""; }
  function hint(input) {
    var n = input.name || "";
    if (/-file$/.test(n)) return "PDF، Word، Excel، PowerPoint، ZIP، تصویر، فیلم یا صوت";
    if (/image/.test(n)) return "jpg، png یا webp — حداکثر ۵ مگابایت";
    return "";
  }

  // صفحه‌های گواهی کادر خودشان را دارند (cert-ui.js)؛ دوبار ساخته نشود
  var CERT = !!document.querySelector('script[src*="cert-ui.js"]');
  function build(input) {
    if (input.dataset.ff || input.dataset.cu || CERT || input.closest(".cert-drop")) return;
    input.dataset.ff = "1";
    var wrap = document.createElement("div");
    wrap.className = "ff";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    input.classList.add("ff__input");
    var ui = document.createElement("div");
    ui.className = "ff__ui";
    ui.innerHTML =
      '<span class="ff__ico"><svg class="ico"><use href="#d-upload"/></svg></span>' +
      '<span class="ff__txt"><strong class="ff__main">فایل را بکشید و اینجا رها کنید</strong>' +
      '<small class="ff__sub">یا برای انتخاب از دستگاه کلیک کنید' + (hint(input) ? " · " + hint(input) : "") + "</small></span>" +
      '<span class="ff__btn" aria-hidden="true">' + (input.multiple ? "انتخاب فایل‌ها" : "انتخاب فایل") + "</span>";
    var pick = document.createElement("div");
    pick.className = "ff__pick";
    pick.hidden = true;
    pick.innerHTML = '<span class="ff__badge"></span><span class="ff__name"></span><span class="ff__size"></span>' +
      '<span class="ff__btn ff__btn--alt" aria-hidden="true">تغییر</span>' +
      '<button type="button" class="ff__x" aria-label="حذف فایل انتخاب‌شده" title="حذف"><svg class="ico"><use href="#d-close"/></svg></button>';
    wrap.appendChild(ui);
    wrap.appendChild(pick);
    ["dragenter", "dragover"].forEach(function (ev) {
      input.addEventListener(ev, function () { wrap.classList.add("is-drag"); });
    });
    ["dragleave", "drop", "blur"].forEach(function (ev) {
      input.addEventListener(ev, function () { wrap.classList.remove("is-drag"); });
    });
    pick.querySelector(".ff__x").addEventListener("click", function () {
      input.value = "";
      render(input);
    });
    render(input);
  }

  function render(input) {
    var wrap = input.closest(".ff");
    if (!wrap) return;
    var f = input.files && input.files[0];
    var pick = wrap.querySelector(".ff__pick");
    var ui = wrap.querySelector(".ff__ui");
    wrap.classList.toggle("has-file", !!f);
    pick.hidden = !f;
    ui.hidden = !!f;
    if (!f) return;
    var e = ext(f.name), badge = ICONS[e] || (e ? e.toUpperCase().slice(0, 4) : "FILE");
    var bd = pick.querySelector(".ff__badge");
    var old = pick.querySelector(".ff__thumb"); if (old) { URL.revokeObjectURL(old.src); old.remove(); }
    if (f.type && f.type.indexOf("image/") === 0 && window.URL) {
      var im = document.createElement("img"); im.className = "ff__thumb"; im.alt = ""; im.src = URL.createObjectURL(f);
      bd.hidden = true; pick.insertBefore(im, bd);
    } else { bd.hidden = false; bd.textContent = badge; }
    pick.querySelector(".ff__name").textContent = f.name;
    pick.querySelector(".ff__size").textContent = size(f.size);
    // ردیف پیوست: نوع را از روی پسوند حدس می‌زنیم و عنوان خالی را با نام فایل پر می‌کنیم
    var row = input.closest(".fs-row");
    if (row) {
      var kind = row.querySelector('select[name$="-kind"]');
      if (kind) { var k = KIND[ICONS[e]] || "file"; if (kind.querySelector('option[value="' + k + '"]')) kind.value = k; }
      var title = row.querySelector('input[name$="-title"]');
      if (title && !title.value) title.value = f.name.replace(/\.[^.]+$/, "");
    }
  }

  function init(root) {
    (root || document).querySelectorAll('input[type="file"]').forEach(build);
  }

  document.addEventListener("change", function (ev) {
    var t = ev.target;
    if (t && t.type === "file") { build(t); render(t); }
  });
  window.FileDrop = { init: init };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { init(); });
  else init();
})();
