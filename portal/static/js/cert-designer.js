/* طراح قالب گواهی — جاوااسکریپت خالص، بدون کتابخانهٔ خارجی.
 * داده‌ها از <script id="designer-data" type="application/json"> می‌آید.
 * ذخیره و پیش‌نمایش واقعی با سرور (همان موتور رندر نهایی) انجام می‌شود. */
(function () {
  'use strict';
  var dataEl = document.getElementById('designer-data');
  if (!dataEl) return;
  var INIT = JSON.parse(dataEl.textContent);
  var R = window.CertRich;
  var READONLY = !!INIT.readonly;
  var FAMILIES = INIT.fonts.map(function (f) { return f.family; });
  var csrf = (document.querySelector('input[name=csrfmiddlewaretoken]') || {}).value || '';

  var stage = document.getElementById('cd-stage');
  var stageImg = document.getElementById('cd-bg');
  var liveImg = document.getElementById('cd-live');
  var propsBox = document.getElementById('cd-props');
  var layersBox = document.getElementById('cd-layers');
  var statusEl = document.getElementById('cd-status');
  var BG_ASPECT = (INIT.bg.w && INIT.bg.h) ? INIT.bg.w / INIT.bg.h : 1.414;

  var state = {els: [], sel: null, dirty: false, hist: [], hi: -1, live: false, custom: []};
  var seq = 0;

  /* ───── فونت‌ها ───── */
  (function injectFonts() {
    var css = INIT.fonts.map(function (f) {
      var out = '';
      if (f.regular) out += "@font-face{font-family:'CF-" + f.family + "';src:url('" + f.regular + "');font-weight:400}";
      if (f.bold) out += "@font-face{font-family:'CF-" + f.family + "';src:url('" + f.bold + "');font-weight:700}";
      return out;
    }).join('');
    var st = document.createElement('style');
    st.textContent = css;
    document.head.appendChild(st);
  })();

  /* ───── ابزارهای کوچک ───── */
  function h(tag, attrs, kids) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'class') e.className = attrs[k];
      else if (k === 'text') e.textContent = attrs[k];
      else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] !== false && attrs[k] != null) e.setAttribute(k, attrs[k] === true ? '' : attrs[k]);
    });
    [].concat(kids || []).forEach(function (c) { if (c != null) e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function round(v, n) { var p = Math.pow(10, n || 4); return Math.round(v * p) / p; }
  function uid() { return 'e' + (++seq) + Math.random().toString(36).slice(2, 5); }
  function byId(id) { for (var i = 0; i < state.els.length; i++) if (state.els[i].id === id) return state.els[i]; return null; }
  function selected() { return state.sel ? byId(state.sel) : null; }
  function say(msg, kind) { statusEl.textContent = msg; statusEl.className = 'cd-status' + (kind ? ' cd-status--' + kind : ''); }
  function setDirty(v) { state.dirty = v; if (v) say('تغییرات ذخیره نشده'); }
  function signerById(id) { for (var i = 0; i < INIT.signers.length; i++) if (INIT.signers[i].id === id) return INIT.signers[i]; return null; }
  function stageH() { return stage.getBoundingClientRect().height || 1; }

  /* ───── تاریخچه (برگردان/ازنو) ───── */
  function snap() { return JSON.stringify(state.els); }
  var histTimer = null;
  function commit(immediate) {
    function push() {
      var s = snap();
      if (state.hist[state.hi] === s) return;
      state.hist = state.hist.slice(0, state.hi + 1);
      state.hist.push(s);
      if (state.hist.length > 80) state.hist.shift();
      state.hi = state.hist.length - 1;
    }
    clearTimeout(histTimer);
    if (immediate) push(); else histTimer = setTimeout(push, 350);
  }
  function undo(redo) {
    clearTimeout(histTimer); commit(true);
    var ni = state.hi + (redo ? 1 : -1);
    if (ni < 0 || ni >= state.hist.length) return;
    state.hi = ni;
    state.els = JSON.parse(state.hist[ni]);
    if (!selected()) state.sel = null;
    setDirty(true); renderAll(); queueLive();
  }

  /* ───── ساخت عنصرهای تازه ───── */
  function baseText(over) {
    return Object.assign({id: uid(), type: 'text', x: 0.5, y: 0.4, w: 0.5, h: 0.07, paras: [{a: '', r: [{t: 'متن'}]}],
      multiline: false, font: INIT.defaultFont, bold: false, size: 0.04, color: '#000000', align: 'center',
      line_height: 1.7, digits: true}, over || {});
  }
  function addElement(kind, over) {
    var el;
    if (kind === 'text') el = baseText(over);
    else if (kind === 'paragraph') el = baseText(Object.assign({y: 0.55, w: 0.72, h: 0.3, size: 0.03, align: 'justify', multiline: true,
      paras: [{a: '', r: [{t: 'متن چندخطی را اینجا بنویسید. برای درج نام فرد از فهرست «متغیرها» استفاده کنید.'}]}]}, over));
    else if (kind === 'signature') el = {id: uid(), type: 'signature', x: 0.75, y: 0.8, w: 0.2, h: 0.18,
      signer: INIT.signers.length ? INIT.signers[0].id : null, caption: true, size: 0.022, color: '#000000', font: INIT.defaultFont};
    else if (kind === 'stamp') el = {id: uid(), type: 'stamp', x: 0.62, y: 0.8, w: 0.12, h: 0.12 * BG_ASPECT,
      signer: INIT.signers.length ? INIT.signers[0].id : null};
    else el = {id: uid(), type: 'qr', x: 0.12, y: 0.83, w: 0.13, h: 0.13 * BG_ASPECT, color: '#000000', plain: false};
    state.els.push(el);
    state.sel = el.id;
    setDirty(true); commit(true); renderAll(); queueLive();
    return el;
  }

  /* ───── نمایش روی صفحه ───── */
  function substitute(text) {
    return String(text).replace(/\{([^{}\n]{1,60})\}/g, function (m, name) {
      name = name.replace(/\s+/g, ' ').trim();
      return Object.prototype.hasOwnProperty.call(INIT.samples, name) ? INIT.samples[name] : '{' + name + '}';
    });
  }
  function renderText(box, el) {
    while (box.firstChild) box.removeChild(box.firstChild);
    var H = stageH();
    box.style.fontSize = (el.size * H) + 'px';
    box.style.lineHeight = el.multiline || el.paras.length > 1 ? el.line_height : 1.2;
    box.style.color = el.color;
    box.style.fontFamily = "'CF-" + el.font + "',Vazirmatn,Tahoma,sans-serif";
    box.style.fontWeight = el.bold ? '700' : '400';
    box.style.textAlign = el.align === 'justify' ? 'justify' : el.align;
    box.style.whiteSpace = el.multiline ? 'normal' : 'nowrap';
    el.paras.forEach(function (p) {
      var d = h('div', {});
      if (p.a) d.style.textAlign = p.a;
      if (!p.r.length) d.appendChild(document.createElement('br'));
      p.r.forEach(function (r) {
        var s = h('span', {text: substitute(r.t)});
        if (r.b) s.style.fontWeight = '700';
        if (r.u) s.style.textDecoration = 'underline';
        if (r.f) s.style.fontFamily = "'CF-" + r.f + "'";
        if (r.s) s.style.fontSize = r.s + 'em';
        if (r.c) s.style.color = r.c;
        d.appendChild(s);
      });
      box.appendChild(d);
    });
  }
  function qrPlaceholder(color) {
    var ns = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 21 21'); svg.setAttribute('preserveAspectRatio', 'none');
    var rnd = 7;
    for (var y = 0; y < 21; y++) for (var x = 0; x < 21; x++) {
      var finder = (x < 7 && y < 7) || (x > 13 && y < 7) || (x < 7 && y > 13);
      var on;
      if (finder) { var fx = x % 14 % 7, fy = y % 14 % 7; on = fx === 0 || fx === 6 || fy === 0 || fy === 6 || (fx > 1 && fx < 5 && fy > 1 && fy < 5); }
      else { rnd = (rnd * 73 + 11) % 101; on = rnd % 3 === 0; }
      if (on) { var r = document.createElementNS(ns, 'rect'); r.setAttribute('x', x); r.setAttribute('y', y); r.setAttribute('width', 1); r.setAttribute('height', 1); r.setAttribute('fill', color || '#000'); svg.appendChild(r); }
    }
    return svg;
  }
  function fillBox(box, el) {
    while (box.firstChild) box.removeChild(box.firstChild);
    if (el.type === 'text') {
      var t = h('div', {class: 'cd-text'}); box.appendChild(t); renderText(t, el);
    } else if (el.type === 'signature' || el.type === 'stamp') {
      var s = signerById(el.signer);
      var img = s && (el.type === 'signature' ? s.img : s.stamp);
      var wrap = h('div', {class: 'cd-pic' + (el.type === 'signature' && el.caption ? ' cd-pic--cap' : '')});
      if (img) wrap.appendChild(h('img', {src: img, alt: '', draggable: 'false'}));
      else wrap.appendChild(h('span', {class: 'cd-ph', text: el.type === 'signature' ? 'امضا' : 'مهر'}));
      box.appendChild(wrap);
      if (el.type === 'signature' && el.caption && s) {
        box.appendChild(h('div', {class: 'cd-cap', style: 'font-size:' + (el.size * stageH()) + 'px;color:' + el.color + ";font-family:'CF-" + (el.font || INIT.defaultFont) + "'"},
          [h('b', {text: s.name}), h('span', {text: s.title})]));
      }
    } else {
      var q = h('div', {class: 'cd-qr' + (el.plain ? ' cd-qr--plain' : '')}); q.appendChild(qrPlaceholder(el.color)); box.appendChild(q);
    }
  }
  function place(box, el) {
    box.style.left = ((el.x - el.w / 2) * 100) + '%';
    box.style.top = ((el.y - el.h / 2) * 100) + '%';
    box.style.width = (el.w * 100) + '%';
    box.style.height = (el.h * 100) + '%';
  }
  function labelOf(el) {
    if (el.type === 'text') { var t = R.plain(el.paras).replace(/\s+/g, ' ').trim(); return (el.multiline ? '¶ ' : 'T ') + (t.slice(0, 28) || '(خالی)'); }
    if (el.type === 'signature') { var s = signerById(el.signer); return 'امضا' + (s ? ': ' + s.name : ''); }
    if (el.type === 'stamp') return 'مهر';
    return 'QR استعلام';
  }

  function renderStage() {
    [].slice.call(stage.querySelectorAll('.cd-el')).forEach(function (n) { n.remove(); });
    state.els.forEach(function (el) {
      var box = h('div', {class: 'cd-el cd-el--' + el.type + (el.id === state.sel ? ' is-sel' : ''), 'data-id': el.id, tabindex: READONLY ? false : '0'});
      place(box, el); fillBox(box, el);
      if (!READONLY && el.id === state.sel) ['nw', 'ne', 'sw', 'se'].forEach(function (c) { box.appendChild(h('i', {class: 'cd-h cd-h--' + c, 'data-h': c})); });
      stage.appendChild(box);
    });
  }
  function renderLayers() {
    while (layersBox.firstChild) layersBox.removeChild(layersBox.firstChild);
    if (!state.els.length) { layersBox.appendChild(h('p', {class: 'muted', text: 'هنوز عنصری نگذاشته‌اید.'})); return; }
    state.els.slice().reverse().forEach(function (el) {
      layersBox.appendChild(h('button', {type: 'button', class: 'cd-layer' + (el.id === state.sel ? ' is-sel' : ''), text: labelOf(el),
        onclick: function () { select(el.id); }}));
    });
  }
  function renderAll() { renderStage(); renderLayers(); renderProps(); }
  function refreshEl(el) {
    var box = stage.querySelector('.cd-el[data-id="' + el.id + '"]');
    if (!box) return renderAll();
    place(box, el);
    var keep = [].slice.call(box.querySelectorAll('.cd-h'));
    fillBox(box, el);
    keep.forEach(function (k) { box.appendChild(k); });
    renderLayers();
  }
  function select(id) { state.sel = id; renderAll(); }

  /* ───── جابه‌جایی و تغییر اندازه با ماوس/لمس ───── */
  var drag = null;
  stage.addEventListener('pointerdown', function (ev) {
    if (READONLY) return;
    var box = ev.target.closest('.cd-el');
    if (!box) { if (ev.target === stage || ev.target === stageImg) { state.sel = null; renderAll(); } return; }
    var id = box.getAttribute('data-id');
    if (state.sel !== id) { state.sel = id; renderAll(); box = stage.querySelector('.cd-el[data-id="' + id + '"]'); }
    var el = byId(id), handle = ev.target.closest('.cd-h');
    var r = stage.getBoundingClientRect();
    drag = {id: id, mode: handle ? handle.getAttribute('data-h') : 'move', sx: ev.clientX, sy: ev.clientY, ox: el.x, oy: el.y,
            ow: el.w, oh: el.h, rect: r, moved: false};
    try { box.setPointerCapture(ev.pointerId); } catch (e) { /* ok */ }
    ev.preventDefault();
  });
  stage.addEventListener('pointermove', function (ev) {
    if (!drag) return;
    var el = byId(drag.id); if (!el) return;
    var r = drag.rect, dx = (ev.clientX - drag.sx) / r.width, dy = (ev.clientY - drag.sy) / r.height;
    if (Math.abs(dx) + Math.abs(dy) > 0.001) drag.moved = true;
    if (drag.mode === 'move') {
      el.x = round(clamp(drag.ox + dx, 0, 1)); el.y = round(clamp(drag.oy + dy, 0, 1));
    } else {
      var px = clamp((ev.clientX - r.left) / r.width, 0, 1), py = clamp((ev.clientY - r.top) / r.height, 0, 1);
      var L = drag.ox - drag.ow / 2, T = drag.oy - drag.oh / 2, Rr = drag.ox + drag.ow / 2, B = drag.oy + drag.oh / 2;
      if (drag.mode.indexOf('w') >= 0) L = Math.min(px, Rr - 0.02); else Rr = Math.max(px, L + 0.02);
      if (drag.mode.indexOf('n') >= 0) T = Math.min(py, B - 0.01); else B = Math.max(py, T + 0.01);
      el.w = round(Rr - L); el.h = round(B - T);
      if (el.type === 'qr') { el.h = round(el.w * BG_ASPECT); B = T + el.h; }
      el.x = round(L + el.w / 2); el.y = round(T + el.h / 2);
    }
    refreshEl(el); if (!drag.moved) return;
    var inputs = propsBox.querySelectorAll('[data-geo]');
    inputs.forEach(function (i) { i.value = round(el[i.getAttribute('data-geo')] * 100, 1); });
  });
  function endDrag() { if (drag && drag.moved) { setDirty(true); commit(true); queueLive(); } drag = null; }
  stage.addEventListener('pointerup', endDrag);
  stage.addEventListener('pointercancel', endDrag);

  /* ───── پنل ویژگی‌ها ───── */
  function row(label, input, hint) {
    return h('label', {class: 'cd-row'}, [h('span', {text: label}), input, hint ? h('small', {class: 'muted', text: hint}) : null]);
  }
  function numInput(el, key, scale, min, max, step, cb) {
    var i = h('input', {type: 'number', min: min, max: max, step: step, 'data-geo': key});
    i.value = round(el[key] * scale, 2);
    i.addEventListener('input', function () {
      var v = parseFloat(i.value); if (isNaN(v)) return;
      el[key] = clamp(v / scale, min / scale, max / scale);
      if (el.type === 'qr' && key === 'w') el.h = round(el.w * BG_ASPECT);
      refreshEl(el); setDirty(true); commit(false); queueLive(); if (cb) cb();
    });
    return i;
  }
  function selectInput(options, value, onchange) {
    var s = h('select', {});
    options.forEach(function (o) { var op = h('option', {value: o[0], text: o[1]}); if (String(o[0]) === String(value)) op.selected = true; s.appendChild(op); });
    s.addEventListener('change', function () { onchange(s.value); });
    return s;
  }
  function checkInput(label, value, onchange) {
    var c = h('input', {type: 'checkbox'}); c.checked = !!value;
    c.addEventListener('change', function () { onchange(c.checked); });
    return h('label', {class: 'cd-check'}, [c, h('span', {text: label})]);
  }
  function prop(el, key, v, rerender) { el[key] = v; refreshEl(el); setDirty(true); commit(false); queueLive(); if (rerender) renderProps(); }

  var lastRange = null, activeRte = null;
  function renderProps() {
    while (propsBox.firstChild) propsBox.removeChild(propsBox.firstChild);
    var el = selected();
    if (!el) { propsBox.appendChild(h('p', {class: 'muted cd-empty', text: READONLY ? 'این قالب فقط برای مشاهده است.' : 'یک عنصر را روی گواهی انتخاب کنید یا از بالا عنصر تازه بیفزایید.'})); return; }
    if (READONLY) { propsBox.appendChild(h('p', {class: 'muted', text: labelOf(el)})); return; }
    var P = propsBox;
    P.appendChild(h('h3', {text: {text: 'متن', signature: 'امضا', stamp: 'مهر', qr: 'QR استعلام'}[el.type]}));

    if (el.type === 'text') buildRte(P, el);

    if (el.type === 'text') {
      P.appendChild(row('فونت پایه', selectInput(INIT.fonts.map(function (f) { return [f.family, f.label]; }), el.font, function (v) { prop(el, 'font', v); })));
      var size = h('input', {type: 'range', min: 1, max: 14, step: 0.1}); size.value = round(el.size * 100, 1);
      var sizeOut = h('output', {text: size.value + '٪'});
      size.addEventListener('input', function () { sizeOut.textContent = size.value + '٪'; prop(el, 'size', parseFloat(size.value) / 100); });
      P.appendChild(row('اندازهٔ پایه (٪ ارتفاع گواهی)', h('div', {class: 'cd-range'}, [size, sizeOut])));
      var color = h('input', {type: 'color'}); color.value = el.color;
      color.addEventListener('input', function () { prop(el, 'color', color.value); });
      P.appendChild(row('رنگ پایه', color));
      P.appendChild(h('div', {class: 'cd-checks'}, [
        checkInput('همهٔ متن بولد', el.bold, function (v) { prop(el, 'bold', v); }),
        checkInput('چندخطی (شکستن خودکار خط)', el.multiline, function (v) { prop(el, 'multiline', v); if (v && el.h < 0.12) { el.h = 0.25; } renderProps(); }),
        checkInput('ارقام فارسی', el.digits, function (v) { prop(el, 'digits', v); }),
      ]));
      P.appendChild(row('تراز پیش‌فرض', selectInput([['right', 'راست'], ['center', 'وسط'], ['left', 'چپ'], ['justify', 'دوطرفه']], el.align, function (v) { prop(el, 'align', v); })));
      if (el.multiline) {
        var lh = h('input', {type: 'range', min: 1, max: 3, step: 0.1}); lh.value = el.line_height;
        var lho = h('output', {text: lh.value});
        lh.addEventListener('input', function () { lho.textContent = lh.value; prop(el, 'line_height', parseFloat(lh.value)); });
        P.appendChild(row('فاصلهٔ خطوط', h('div', {class: 'cd-range'}, [lh, lho])));
      }
    }
    if (el.type === 'signature' || el.type === 'stamp') {
      if (!INIT.signers.length) P.appendChild(h('p', {class: 'cd-warn', text: 'هنوز امضاکننده‌ای ذخیره نکرده‌اید. از بخش «امضاکننده‌ها» امضا (و در صورت نیاز مهر) خودتان را اضافه کنید.'}));
      P.appendChild(row('امضاکننده', selectInput([['', '— انتخاب —']].concat(INIT.signers.map(function (s) { return [s.id, s.name + (s.title ? ' — ' + s.title : '')]; })),
        el.signer == null ? '' : el.signer, function (v) { prop(el, 'signer', v === '' ? null : parseInt(v, 10), true); })));
      if (el.type === 'stamp') { var s0 = signerById(el.signer); if (s0 && !s0.stamp) P.appendChild(h('p', {class: 'cd-warn', text: 'برای این امضاکننده مهر ذخیره نشده است.'})); }
    }
    if (el.type === 'signature') {
      P.appendChild(h('div', {class: 'cd-checks'}, [checkInput('نام و سمت زیر امضا چاپ شود', el.caption, function (v) { prop(el, 'caption', v, true); })]));
      if (el.caption) {
        P.appendChild(row('فونت نام', selectInput(INIT.fonts.map(function (f) { return [f.family, f.label]; }), el.font, function (v) { prop(el, 'font', v); })));
        var sz = h('input', {type: 'range', min: 1, max: 6, step: 0.1}); sz.value = round(el.size * 100, 1);
        sz.addEventListener('input', function () { prop(el, 'size', parseFloat(sz.value) / 100); });
        P.appendChild(row('اندازهٔ نام', sz));
        var col = h('input', {type: 'color'}); col.value = el.color; col.addEventListener('input', function () { prop(el, 'color', col.value); });
        P.appendChild(row('رنگ نام', col));
      }
    }
    if (el.type === 'qr') {
      var qc = h('input', {type: 'color'}); qc.value = el.color; qc.addEventListener('input', function () { prop(el, 'color', qc.value); });
      P.appendChild(row('رنگ QR', qc, 'رنگ تیره بماند تا اسکن شود.'));
      P.appendChild(h('div', {class: 'cd-checks'}, [checkInput('بدون زمینهٔ سفید', el.plain, function (v) { prop(el, 'plain', v); })]));
      P.appendChild(h('p', {class: 'muted', text: 'QR به صفحهٔ استعلام سایت می‌رود و نام، عنوان، تاریخ و شمارهٔ گواهی را نشان می‌دهد. برای اسکن راحت، عرض آن را دست‌کم ۱۲٪ بگذارید.'}));
    }
    var geo = h('div', {class: 'cd-geo'}, [
      row('مرکز افقی ٪', numInput(el, 'x', 100, 0, 100, 0.5)), row('مرکز عمودی ٪', numInput(el, 'y', 100, 0, 100, 0.5)),
      row('عرض ٪', numInput(el, 'w', 100, 2, 100, 0.5)), el.type === 'qr' ? null : row('ارتفاع ٪', numInput(el, 'h', 100, 1, 100, 0.5)),
    ]);
    P.appendChild(h('details', {class: 'cd-geo-wrap'}, [h('summary', {text: 'موقعیت و اندازهٔ دقیق'}), geo]));
    P.appendChild(h('div', {class: 'cd-actions'}, [
      h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'تکثیر', onclick: duplicateSel}),
      h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'به جلو', onclick: function () { moveZ(1); }}),
      h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'به عقب', onclick: function () { moveZ(-1); }}),
      h('button', {type: 'button', class: 'btn btn--danger btn--sm', text: 'حذف', onclick: deleteSel}),
    ]));
  }

  /* ───── ویرایشگر متن ساده ───── */
  function exec(cmd, val) { document.execCommand(cmd, false, val == null ? null : val); }
  function buildRte(P, el) {
    var rte = h('div', {class: 'cd-rte', contenteditable: 'true', dir: 'rtl', role: 'textbox', 'aria-multiline': 'true', 'aria-label': 'متن'});
    R.parasToDom(el.paras, document, rte);
    activeRte = rte;
    function sync() {
      el.paras = R.domToParas(rte, FAMILIES);
      refreshEl(el); setDirty(true); commit(false); queueLive();
    }
    function remember() {
      var s = window.getSelection();
      if (s && s.rangeCount && rte.contains(s.anchorNode)) lastRange = s.getRangeAt(0).cloneRange();
    }
    rte.addEventListener('input', sync);
    ['keyup', 'mouseup', 'focusout', 'touchend'].forEach(function (ev) { rte.addEventListener(ev, remember); });
    rte.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !el.multiline) e.preventDefault();
      e.stopPropagation();
    });
    rte.addEventListener('paste', function (e) {
      e.preventDefault();
      var t = (e.clipboardData || window.clipboardData).getData('text/plain') || '';
      if (!el.multiline) t = t.replace(/\s*\n\s*/g, ' ');
      exec('insertText', t);
    });
    function btn(label, title, fn, cls) {
      var b = h('button', {type: 'button', class: 'cd-tb ' + (cls || ''), title: title, 'aria-label': title, text: label});
      b.addEventListener('mousedown', function (e) { e.preventDefault(); });   // انتخاب متن از دست نرود
      b.addEventListener('click', function () { rte.focus(); fn(); sync(); });
      return b;
    }
    document.execCommand('styleWithCSS', false, true);
    document.execCommand('defaultParagraphSeparator', false, 'div');
    var fontSel = selectInput([['', 'فونت…']].concat(INIT.fonts.map(function (f) { return ['CF-' + f.family, f.label]; })), '', function (v) { if (v) { rte.focus(); restore(); exec('fontName', v); sync(); } fontSel.value = ''; });
    var sizeSel = selectInput([['', 'اندازه…'], ['1', 'خیلی کوچک'], ['2', 'کوچک'], ['3', 'معمولی'], ['4', 'بزرگ'], ['5', 'بزرگ‌تر'], ['6', 'خیلی بزرگ']], '', function (v) { if (v) { rte.focus(); restore(); exec('fontSize', v); sync(); } sizeSel.value = ''; });
    var colorIn = h('input', {type: 'color', value: '#000000', class: 'cd-tb cd-tb--color', title: 'رنگ بخش انتخاب‌شده'});
    colorIn.addEventListener('mousedown', function () { remember(); });
    colorIn.addEventListener('input', function () { rte.focus(); restore(); exec('foreColor', colorIn.value); sync(); });
    function restore() { if (lastRange) { var s = window.getSelection(); s.removeAllRanges(); s.addRange(lastRange); } }
    fontSel.addEventListener('mousedown', remember); sizeSel.addEventListener('mousedown', remember);
    var tb = h('div', {class: 'cd-toolbar', role: 'toolbar'}, [
      btn('B', 'بولد', function () { exec('bold'); }, 'cd-tb--b'), btn('U', 'زیرخط', function () { exec('underline'); }, 'cd-tb--u'),
      btn('⇥', 'راست‌چین', function () { exec('justifyRight'); }), btn('≡', 'وسط‌چین', function () { exec('justifyCenter'); }),
      btn('⇤', 'چپ‌چین', function () { exec('justifyLeft'); }), btn('☰', 'دوطرفه', function () { exec('justifyFull'); }),
      fontSel, sizeSel, colorIn, btn('✕', 'پاک‌کردن قالب‌بندی بخش انتخاب‌شده', function () { exec('removeFormat'); }),
    ]);
    P.appendChild(h('div', {class: 'cd-rte-wrap'}, [tb, rte,
      h('small', {class: 'muted', text: 'متغیرها را به شکل {نام} بنویسید یا از فهرست «متغیرها» بزنید. قالب‌بندی روی متن انتخاب‌شده اعمال می‌شود؛ تراز روی بندی که مکان‌نما در آن است.'})]));
  }
  function insertVariable(name) {
    var tag = '{' + name + '}', el = selected();
    if (el && el.type === 'text' && activeRte && document.body.contains(activeRte)) {
      activeRte.focus();
      if (lastRange) { var s = window.getSelection(); s.removeAllRanges(); s.addRange(lastRange); }
      else { var r = document.createRange(); r.selectNodeContents(activeRte); r.collapse(false); var s2 = window.getSelection(); s2.removeAllRanges(); s2.addRange(r); }
      document.execCommand('insertText', false, tag);
      el.paras = R.domToParas(activeRte, FAMILIES);
      refreshEl(el); setDirty(true); commit(false); queueLive();
    } else {
      addElement('text', {paras: [{a: '', r: [{t: tag}]}], size: 0.045});
    }
  }

  /* ───── عملیات عنصر ───── */
  function deleteSel() { var el = selected(); if (!el) return; state.els = state.els.filter(function (e) { return e.id !== el.id; }); state.sel = null; setDirty(true); commit(true); renderAll(); queueLive(); }
  function duplicateSel() {
    var el = selected(); if (!el) return;
    var c = JSON.parse(JSON.stringify(el)); c.id = uid(); c.x = clamp(c.x + 0.02, 0, 1); c.y = clamp(c.y + 0.02, 0, 1);
    state.els.push(c); state.sel = c.id; setDirty(true); commit(true); renderAll(); queueLive();
  }
  function moveZ(d) {
    var i = state.els.findIndex(function (e) { return e.id === state.sel; }), j = i + d;
    if (i < 0 || j < 0 || j >= state.els.length) return;
    var t = state.els[i]; state.els[i] = state.els[j]; state.els[j] = t;
    setDirty(true); commit(true); renderAll(); queueLive();
  }

  /* ───── متغیرها ───── */
  function renderVars() {
    var box = document.getElementById('cd-vars');
    while (box.firstChild) box.removeChild(box.firstChild);
    function group(title, names, cls) {
      if (!names.length) return;
      box.appendChild(h('h4', {text: title}));
      var wrap = h('div', {class: 'cd-chips'});
      names.forEach(function (n) {
        var item = typeof n === 'string' ? {name: n} : n;
        var c = h('button', {type: 'button', class: 'cd-chip ' + cls, text: item.name, title: item.hint || 'درج {' + item.name + '}'});
        c.addEventListener('mousedown', function (e) { e.preventDefault(); });
        c.addEventListener('click', function () { if (!READONLY) insertVariable(item.name); });
        wrap.appendChild(c);
      });
      box.appendChild(wrap);
    }
    group('آماده (از سیستم)', INIT.builtin, 'cd-chip--b');
    group('ستون‌های اکسل', INIT.columns, 'cd-chip--c');
    group('متغیرهای دلخواه', state.custom, 'cd-chip--u');
    if (!INIT.columns.length) box.appendChild(h('p', {class: 'muted', text: 'ستون‌های اکسل را وقتی می‌بینید که طراح را از صفحهٔ یک کار باز کنید. تا آن موقع می‌توانید نام ستون را خودتان بنویسید.'}));
  }
  var addVarBtn = document.getElementById('cd-addvar');
  if (addVarBtn) addVarBtn.addEventListener('click', function () {
    var inp = document.getElementById('cd-newvar'); var v = inp.value.replace(/[{}]/g, '').replace(/\s+/g, ' ').trim().slice(0, 60);
    if (!v) return;
    if (state.custom.indexOf(v) < 0 && INIT.columns.indexOf(v) < 0) state.custom.push(v);
    inp.value = ''; renderVars(); insertVariable(v);
  });

  /* ───── ذخیره و پیش‌نمایش واقعی ───── */
  function post(url, body, asBlob) {
    return fetch(url, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
      body: JSON.stringify(body)}).then(function (r) {
      if (!r.ok) return r.json().catch(function () { return {message: 'خطا (' + r.status + ')'}; }).then(function (j) { throw new Error(j.message || 'خطا'); });
      return asBlob ? r.blob() : r.json();
    });
  }
  function payload() { return {elements: state.els, project: INIT.project || ''}; }
  function save() {
    if (READONLY) return;
    say('در حال ذخیره…');
    post(INIT.urls.save, payload()).then(function (j) {
      var keep = state.sel; state.els = j.elements; if (!byId(keep)) state.sel = null;
      state.dirty = false; commit(true); renderAll(); say('ذخیره شد ✓', 'ok');
    }).catch(function (e) { say(e.message, 'err'); });
  }
  var liveTimer = null, liveBusy = false, liveUrl = null;
  function fetchPreview() {
    if (liveBusy) { queueLive(); return Promise.resolve(); }
    liveBusy = true;
    return post(INIT.urls.preview, payload(), true).then(function (blob) {
      if (liveUrl) URL.revokeObjectURL(liveUrl);
      liveUrl = URL.createObjectURL(blob); return liveUrl;
    }).finally(function () { liveBusy = false; });
  }
  function queueLive() {
    if (!state.live) return;
    clearTimeout(liveTimer);
    liveTimer = setTimeout(function () {
      fetchPreview().then(function (u) { if (u && state.live) liveImg.src = u; }).catch(function (e) { say(e.message, 'err'); });
    }, 800);
  }
  function setLive(on) {
    state.live = on; stage.classList.toggle('is-live', on);
    liveImg.hidden = !on;
    if (on) { liveImg.removeAttribute('src'); say('در حال ساخت پیش‌نمایش واقعی…'); queueLive(); }
  }
  document.getElementById('cd-live-toggle').addEventListener('change', function (e) { setLive(e.target.checked); });
  document.getElementById('cd-preview').addEventListener('click', function () {
    say('در حال ساخت پیش‌نمایش…');
    fetchPreview().then(function (u) {
      if (!u) return;
      document.getElementById('cd-modal-img').src = u; document.getElementById('cd-modal').hidden = false; say('');
    }).catch(function (e) { say(e.message, 'err'); });
  });
  document.getElementById('cd-modal').addEventListener('click', function () { this.hidden = true; });

  /* ───── دکمه‌ها و کلیدها ───── */
  if (!READONLY) {
    document.getElementById('cd-save').addEventListener('click', save);
    document.getElementById('cd-undo').addEventListener('click', function () { undo(false); });
    document.getElementById('cd-redo').addEventListener('click', function () { undo(true); });
    [].forEach.call(document.querySelectorAll('[data-add]'), function (b) { b.addEventListener('click', function () { addElement(b.getAttribute('data-add')); }); });
    document.addEventListener('keydown', function (e) {
      var tag = (e.target.tagName || '').toLowerCase(), typing = tag === 'input' || tag === 'textarea' || tag === 'select' || e.target.isContentEditable;
      var mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === 's') { e.preventDefault(); save(); return; }
      if (typing) return;
      if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); undo(e.shiftKey); return; }
      if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); undo(true); return; }
      var el = selected(); if (!el) return;
      if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); deleteSel(); return; }
      var step = e.shiftKey ? 0.01 : 0.002, moved = true;
      if (e.key === 'ArrowLeft') el.x = clamp(el.x - step, 0, 1);
      else if (e.key === 'ArrowRight') el.x = clamp(el.x + step, 0, 1);
      else if (e.key === 'ArrowUp') el.y = clamp(el.y - step, 0, 1);
      else if (e.key === 'ArrowDown') el.y = clamp(el.y + step, 0, 1);
      else moved = false;
      if (moved) { e.preventDefault(); el.x = round(el.x); el.y = round(el.y); refreshEl(el); setDirty(true); commit(false); queueLive(); }
    });
    window.addEventListener('beforeunload', function (e) { if (state.dirty) { e.preventDefault(); e.returnValue = ''; } });
  }
  window.addEventListener('resize', function () { renderStage(); });
  if (window.ResizeObserver) new ResizeObserver(function () { state.els.forEach(function (el) { if (el.type === 'text') { var b = stage.querySelector('.cd-el[data-id="' + el.id + '"] .cd-text'); if (b) renderText(b, el); } }); }).observe(stage);

  /* ───── شروع ───── */
  stageImg.src = INIT.bg.url;
  state.els = JSON.parse(JSON.stringify(INIT.elements || []));
  state.els.forEach(function (e) {
    if (!e.id) e.id = uid();
    if (e.type === 'text' && !e.paras) e.paras = (e.text || '').split('\n').map(function (l) { return {a: '', r: l ? [{t: l}] : []}; });
  });
  commit(true); renderVars(); renderAll(); say(READONLY ? 'حالت مشاهده' : '');
})();
