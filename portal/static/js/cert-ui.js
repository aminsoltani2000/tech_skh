/* ظاهر بخش گواهی: کادر انتخاب فایل + نوار پیشرفت شناور.
   هیچ منطقی از فرم‌ها تغییر نمی‌کند؛ input اصلی فایل همان است (فقط درون یک کادر قرار می‌گیرد). */
(function () {
  'use strict';
  var FA = '۰۱۲۳۴۵۶۷۸۹';
  function fa(n) { return String(n).replace(/\d/g, function (d) { return FA[+d]; }); }
  function size(b) {
    if (b < 1024) return fa(b) + ' بایت';
    if (b < 1048576) return fa(Math.round(b / 1024)) + ' کیلوبایت';
    return fa((Math.round(b / 104857.6) / 10).toString().replace('.', '٫')) + ' مگابایت';
  }

  /* ───── نوار پیشرفت شناور ───── */
  var bar, txt, pct, fill, timer, hideT, safeT, cur = 0;
  function build() {
    if (bar) return;
    bar = document.createElement('div');
    bar.className = 'cp-top'; bar.setAttribute('role', 'status'); bar.setAttribute('aria-live', 'polite');
    bar.innerHTML = '<div class="cp-top__row"><span class="cp-top__t"></span><span class="cp-top__pct"></span></div>' +
      '<div class="cp-top__track"><i class="cp-top__fill"></i></div>';
    document.body.appendChild(bar);
    txt = bar.querySelector('.cp-top__t'); pct = bar.querySelector('.cp-top__pct'); fill = bar.querySelector('.cp-top__fill');
  }
  function paint(v, t) {
    cur = v; fill.style.width = v + '%'; pct.textContent = fa(Math.round(v)) + '٪'; if (t != null) txt.textContent = t;
  }
  var P = {
    start: function (t) {
      build(); clearInterval(timer); clearTimeout(hideT); clearTimeout(safeT);
      bar.classList.remove('is-done', 'is-fail'); bar.classList.add('is-on');
      paint(6, t || 'در حال انجام…');
      timer = setInterval(function () { if (cur < 90) paint(cur + (92 - cur) * 0.07); }, 300);
      safeT = setTimeout(function () { P.hide(); }, 60000);
    },
    done: function (t) {
      if (!bar) return; clearInterval(timer); clearTimeout(safeT);
      bar.classList.add('is-done'); paint(100, t || 'انجام شد');
      hideT = setTimeout(P.hide, 1100);
    },
    fail: function (t) {
      if (!bar) return; clearInterval(timer); clearTimeout(safeT);
      bar.classList.add('is-fail'); paint(100, t || 'انجام نشد');
      hideT = setTimeout(P.hide, 2600);
    },
    hide: function () { if (!bar) return; clearInterval(timer); bar.classList.remove('is-on'); }
  };
  window.CertProgress = P;

  /* ثبت فرم‌های POST: نوار تا لحظهٔ بارگذاری صفحهٔ بعد می‌ماند */
  window.addEventListener('submit', function (e) {
    var f = e.target;
    if (e.defaultPrevented || !f || f.tagName !== 'FORM' || (f.method || '').toLowerCase() !== 'post') return;
    var hasFile = Array.prototype.some.call(f.querySelectorAll('input[type=file]'), function (i) { return i.files && i.files.length; });
    P.start(hasFile ? 'در حال بارگذاری و بررسی فایل…' : 'در حال ذخیره…');
  });
  window.addEventListener('pageshow', function (e) { if (e.persisted) P.hide(); });

  /* طراح گواهی: پیگیری وضعیت ذخیره/پیش‌نمایش بدون دست‌زدن به کد طراح */
  function watchDesigner() {
    var st = document.getElementById('cd-status'); if (!st) return;
    var last = '';
    new MutationObserver(function () {
      var t = (st.textContent || '').trim(), c = st.className || '';
      if (t === last) return; last = t;
      if (/cd-status--ok/.test(c)) P.done(t.replace(/\s*✓\s*$/, ''));
      else if (/cd-status--err/.test(c)) P.fail(t);
      else if (/^در حال/.test(t)) P.start(t);
      else if (bar && bar.classList.contains('is-on') && !bar.classList.contains('is-done') && !bar.classList.contains('is-fail')) P.hide();
    }).observe(st, {childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['class']});
    var live = document.getElementById('cd-live');
    if (live) {
      live.addEventListener('load', function () { if (bar && bar.classList.contains('is-on')) P.done('پیش‌نمایش آماده شد'); });
      live.addEventListener('error', function () { if (bar && bar.classList.contains('is-on')) P.fail('ساخت پیش‌نمایش ناموفق بود'); });
    }
  }

  /* ───── کادر انتخاب فایل ───── */
  var ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3"/></svg>';
  function hint(inp) {
    var acc = (inp.getAttribute('accept') || '').split(',').map(function (x) { return x.trim(); }).filter(Boolean);
    if (!acc.length) return '';
    var ext = acc.filter(function (x) { return x.indexOf('/') < 0; }).map(function (x) { return x.replace(/^\./, '').toUpperCase(); });
    if (!ext.length) ext = acc.some(function (x) { return x.indexOf('image/') === 0; }) ? ['PNG', 'JPG'] : [];
    return ext.length ? 'فرمت‌های مجاز: ' + ext.join('، ') : '';
  }
  function enhance(inp) {
    if (inp.getAttribute('data-cu')) return; inp.setAttribute('data-cu', '1');
    var wrap = document.createElement('div'); wrap.className = 'cert-drop';
    inp.parentNode.insertBefore(wrap, inp); wrap.appendChild(inp);
    var ui = document.createElement('div'); ui.className = 'cert-drop__ui';
    ui.innerHTML = '<span class="cert-drop__ico">' + ICON + '</span><b class="cert-drop__t"></b><span class="cert-drop__s"></span><span class="cert-drop__b"></span>';
    wrap.insertBefore(ui, inp);
    var t = ui.querySelector('.cert-drop__t'), s = ui.querySelector('.cert-drop__s'), b = ui.querySelector('.cert-drop__b');
    var multi = inp.multiple;
    function sync() {
      var fl = inp.files;
      if (fl && fl.length) {
        wrap.classList.add('has-file');
        if (fl.length === 1) { t.textContent = fl[0].name; t.style.direction = 'ltr'; s.textContent = size(fl[0].size); }
        else { var tot = 0; for (var i = 0; i < fl.length; i++) tot += fl[i].size; t.style.direction = ''; t.textContent = fa(fl.length) + ' فایل انتخاب شد'; s.textContent = size(tot); }
        b.textContent = 'تغییر فایل';
      } else {
        wrap.classList.remove('has-file');
        t.style.direction = ''; t.textContent = multi ? 'فایل‌ها را اینجا رها کنید یا کلیک کنید' : 'فایل را اینجا رها کنید یا کلیک کنید';
        s.textContent = hint(inp); b.textContent = 'انتخاب فایل';
      }
    }
    inp.addEventListener('change', sync);
    ['dragenter', 'dragover'].forEach(function (ev) { wrap.addEventListener(ev, function () { wrap.classList.add('is-drag'); }); });
    ['dragleave', 'drop'].forEach(function (ev) { wrap.addEventListener(ev, function () { wrap.classList.remove('is-drag'); }); });
    if (inp.form) inp.form.addEventListener('reset', function () { setTimeout(sync, 0); });
    sync();
  }
  /* ───── تنظیمات صدور: «سریال» و تیک افزایش فقط در روش «شماره و سریال» دیده می‌شوند ───── */
  function initLetterFields() {
    var mode = document.querySelector('select[name=letter_mode]'); if (!mode) return;
    function box(name) { return document.querySelector('[data-field="' + name + '"]'); }
    function sync() {
      var v = mode.value || 'fixed';
      [['letter_number', v !== 'serial'], ['letter_serial', v === 'fixed'], ['letter_serial_increment', v === 'fixed']].forEach(function (p) {
        var b = box(p[0]); if (b) b.hidden = !p[1];
      });
      var num = box('letter_number'), lab = num && num.querySelector('label');
      if (lab) lab.firstChild.textContent = v === 'column' ? 'نام ستون اکسل' : 'شماره';
    }
    var serial = document.querySelector('input[name=letter_serial]'), inc = document.querySelector('input[name=letter_serial_increment]');
    if (serial && inc) {
      function syncInc() { inc.disabled = !serial.value.trim(); }
      serial.addEventListener('input', syncInc); syncInc();
    }
    mode.addEventListener('change', sync); sync();
  }

  /* ───── انتخاب قالب: فیلتر دسته‌ها + مودال «کپی قالب» ───── */
  function initPicker() {
    var grid = document.getElementById('cp-grid');
    var pills = document.querySelectorAll('.cp-pill');
    if (grid && pills.length) {
      var none = document.getElementById('cp-none');
      Array.prototype.forEach.call(pills, function (b) {
        b.addEventListener('click', function () {
          var f = b.getAttribute('data-filter'), shown = 0;
          Array.prototype.forEach.call(pills, function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
          Array.prototype.forEach.call(grid.querySelectorAll('.cp-card'), function (c) {
            var ok = f === 'all' || (f === 'ready' ? c.getAttribute('data-ready') === '1' : c.getAttribute('data-kind') === f);
            c.hidden = !ok; if (ok) shown++;
          });
          if (none) none.hidden = shown > 0;
        });
      });
    }
    var modal = document.getElementById('cpm'), form = document.getElementById('cpm-form');
    if (!modal || !form) return;
    var name = document.getElementById('cpm-name'), lastBtn = null;
    function close() { modal.hidden = true; document.removeEventListener('keydown', onKey, true); if (lastBtn) lastBtn.focus(); }
    function onKey(e) { if (e.key === 'Escape') { e.stopPropagation(); close(); } }
    Array.prototype.forEach.call(document.querySelectorAll('[data-copy]'), function (btn) {
      btn.addEventListener('click', function () {
        lastBtn = btn; form.action = btn.getAttribute('data-copy'); name.textContent = btn.getAttribute('data-title') || '';
        Array.prototype.forEach.call(form.querySelectorAll('input[type=checkbox]'), function (c) { c.checked = true; });
        modal.hidden = false; document.addEventListener('keydown', onKey, true);
        var first = form.querySelector('input[type=checkbox]'); if (first) first.focus();
      });
    });
    Array.prototype.forEach.call(modal.querySelectorAll('[data-cpm-close]'), function (b) { b.addEventListener('click', close); });
    modal.addEventListener('click', function (e) { if (e.target === modal) close(); });
  }
  function init() {
    initPicker();
    Array.prototype.forEach.call(document.querySelectorAll('.content input[type=file]'), enhance);
    watchDesigner();
    initLetterFields();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
