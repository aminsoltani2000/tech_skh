/* صفحهٔ کد پیامکی: ۱) خانه‌های جداگانهٔ کد  ۲) شمارش معکوس «ارسال مجدد».
   بدون JS هم صفحه کار می‌کند (یک فیلد معمولی + دکمهٔ ارسال مجدد که سرور آن را کنترل می‌کند). */
(function () {
  "use strict";
  var FA = "۰۱۲۳۴۵۶۷۸۹", AR = "٠١٢٣٤٥٦٧٨٩";
  function digits(s) {
    return String(s)
      .replace(/[۰-۹]/g, function (d) { return FA.indexOf(d); })
      .replace(/[٠-٩]/g, function (d) { return AR.indexOf(d); })
      .replace(/\D/g, "");
  }
  function fa(n) { return String(n).replace(/\d/g, function (d) { return FA[d]; }); }

  /* ───── خانه‌های کد ───── */
  var form = document.querySelector("[data-otp-form]");
  var single = form && form.querySelector("[data-otp-single]");
  var wrap = form && form.querySelector("[data-otp]");
  if (form && single && wrap) {
    var len = parseInt(form.getAttribute("data-length"), 10) || 6;
    var boxes = [], sent = false;
    single.type = "hidden";
    single.removeAttribute("autofocus");
    wrap.hidden = false;
    if (form.hasAttribute("data-error")) wrap.className += " otp--error";

    var value = function () { return boxes.map(function (b) { return b.value; }).join(""); };
    var sync = function () { single.value = value(); };
    var focusBox = function (i) { var b = boxes[Math.max(0, Math.min(len - 1, i))]; b.focus(); b.select(); };
    var maybeSubmit = function () {
      sync();
      if (!sent && value().length === len) {
        sent = true;
        if (form.requestSubmit) form.requestSubmit(); else form.submit();
      }
    };
    /* ریختن چند رقم (چسباندن یا پر شدن خودکار از پیامک) از خانهٔ i به بعد */
    var fill = function (i, text) {
      var d = digits(text);
      for (var k = 0; k < d.length && i + k < len; k++) boxes[i + k].value = d.charAt(k);
      focusBox(Math.min(i + d.length, len - 1));
      maybeSubmit();
    };

    for (var n = 0; n < len; n++) {
      (function (i) {
        var b = document.createElement("input");
        b.type = "text";
        b.className = "otp__box";
        b.inputMode = "numeric";
        b.autocomplete = i === 0 ? "one-time-code" : "off";
        b.setAttribute("aria-label", "رقم " + fa(i + 1) + " از " + fa(len));
        b.dir = "ltr";
        b.addEventListener("input", function () {
          var d = digits(b.value);
          if (d.length > 1) { b.value = ""; fill(i, d); return; }
          b.value = d;
          if (d && i < len - 1) focusBox(i + 1);
          maybeSubmit();
        });
        b.addEventListener("keydown", function (e) {
          if (e.key === "Backspace") {
            if (b.value === "" && i > 0) {   /* خانهٔ خالی + بک‌اسپیس → برو خانهٔ قبل و پاکش کن */
              e.preventDefault();
              boxes[i - 1].value = "";
              focusBox(i - 1);
              sync();
            }
          } else if (e.key === "ArrowLeft") { e.preventDefault(); focusBox(i - 1); }
          else if (e.key === "ArrowRight") { e.preventDefault(); focusBox(i + 1); }
        });
        b.addEventListener("paste", function (e) {
          var t = (e.clipboardData || window.clipboardData).getData("text");
          e.preventDefault();
          fill(i, t);
        });
        b.addEventListener("focus", function () { b.select(); });
        wrap.appendChild(b);
        boxes.push(b);
      })(n);
    }
    form.addEventListener("submit", function () { sync(); sent = true; });
    window.addEventListener("pageshow", function () { sent = false; });  /* برگشت با دکمهٔ «قبلی» مرورگر */
    boxes[0].focus();
  }

  /* ───── شمارش معکوس ارسال مجدد (سرور هم همین فاصله را اجرا می‌کند) ───── */
  var rs = document.querySelector("[data-resend]");
  if (rs) {
    var btn = rs.querySelector("[data-resend-btn]"), label = rs.querySelector("[data-resend-timer]");
    var end = Date.now() + (parseInt(rs.getAttribute("data-remaining"), 10) || 0) * 1000, timer;
    var tick = function () {
      var left = Math.ceil((end - Date.now()) / 1000);
      if (left > 0) { btn.disabled = true; label.textContent = " (" + fa(left) + " ثانیه)"; }
      else { btn.disabled = false; label.textContent = ""; clearInterval(timer); }
    };
    tick();
    timer = setInterval(tick, 250);
    rs.addEventListener("submit", function (e) { if (btn.disabled) e.preventDefault(); else btn.disabled = true; });
  }
})();
