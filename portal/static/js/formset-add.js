/* افزودن ردیف جدید به فرم‌ست‌ها (مثلاً چند پیوست/فیلم) بدون بارگذاری دوباره‌ی صفحه. */
(function () {
  "use strict";
  document.querySelectorAll("[data-formset]").forEach(function (box) {
    var prefix = box.dataset.formset;
    var total = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
    var tpl = box.querySelector("template");
    var list = box.querySelector("[data-formset-rows]");
    var btn = box.querySelector("[data-formset-add]");
    if (!total || !tpl || !list || !btn) return;
    btn.hidden = false;
    btn.addEventListener("click", function () {
      var i = parseInt(total.value, 10);
      var max = parseInt((document.getElementById("id_" + prefix + "-MAX_NUM_FORMS") || {}).value || "1000", 10);
      if (i >= max) return;
      var holder = document.createElement("div");
      holder.innerHTML = tpl.innerHTML.replace(/__prefix__/g, i);
      var node = holder.firstElementChild;
      list.appendChild(node);
      total.value = i + 1;
      if (window.JalaliPicker) window.JalaliPicker.init(node);
      if (window.RTE) window.RTE.init(node);
      if (window.FileDrop) window.FileDrop.init(node);
      var first = node.querySelector("input:not([type=hidden]),select,textarea");
      if (first) first.focus();
    });
  });
})();
