/* فرم کاربر: انتخاب همه / لغو همه، و نمایش تیک‌های دسترسی فقط برای «همکار پنل». بدون JS هم فرم کار می‌کند. */
(function () {
  var form = document.querySelector("[data-user-form]");
  if (!form) return;
  var box = form.querySelector("[data-perm-box]");
  var note = form.querySelector("[data-admin-note]");
  var boxes = function () { return Array.prototype.slice.call(form.querySelectorAll("[data-perm]")); };

  function setAll(v) { boxes().forEach(function (b) { b.checked = v; }); }
  var all = form.querySelector("[data-perm-all]");
  var none = form.querySelector("[data-perm-none]");
  if (all) all.addEventListener("click", function () { setAll(true); });
  if (none) none.addEventListener("click", function () { setAll(false); });

  function sync() {
    var r = form.querySelector('input[name="role"]:checked');
    var isAdmin = r && r.value === "admin";
    var isStaff = r && r.value === "staff";
    if (box) box.hidden = !isStaff;
    if (note) note.hidden = !isAdmin;
    form.querySelectorAll("[data-role-opt]").forEach(function (l) {
      l.classList.toggle("is-on", !!l.querySelector("input:checked"));
    });
  }
  form.addEventListener("change", function (e) { if (e.target.name === "role") sync(); });
  sync();
})();
