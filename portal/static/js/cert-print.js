/* چاپ گواهی در صفحهٔ «گواهی من»: نام پیش‌فرض فایلِ چاپ/ذخیره‌به‌صورت‌PDF همان نام دانلود است:
   «عنوان دوره ـ نام فرد ـ سال». عنوان صفحه فقط هنگام چاپ عوض می‌شود. */
(function () {
  "use strict";
  var box = document.querySelector("[data-print-title]");
  if (!box) return;
  var title = box.getAttribute("data-print-title") || "", saved = document.title;
  window.addEventListener("beforeprint", function () { if (title) { saved = document.title; document.title = title; } });
  window.addEventListener("afterprint", function () { document.title = saved; });
  var btn = document.querySelector("[data-print]");
  if (btn) btn.addEventListener("click", function () { window.print(); });
})();
