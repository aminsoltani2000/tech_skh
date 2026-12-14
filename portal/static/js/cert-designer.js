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

  var state = {els: [], sel: null, dirty: false, hist: [], hi: -1, live: false, custom: [], step: 1};
  var B_LETTER = 'شماره نامه', B_DATE = 'تاریخ صدور', B_SERIAL = 'شماره گواهی';
  var STEP_HASH = {1: 'text', 2: 'sign'};
  var letter = {mode: (INIT.letter && INIT.letter.mode) || 'fixed', value: (INIT.letter && INIT.letter.value) || '',
    serial: (INIT.letter && INIT.letter.serial) || '', increment: !!(INIT.letter && INIT.letter.increment)};
  INIT.stamps = INIT.stamps || [];
  var dateIso = INIT.issue_date || '';
  function stepOf(el) { return el.type === 'text' ? 1 : 2; }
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
  function stampById(id) { for (var i = 0; i < INIT.stamps.length; i++) if (INIT.stamps[i].id === id) return INIT.stamps[i]; return null; }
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
    else if (kind === 'signature') el = Object.assign({id: uid(), type: 'signature', x: 0.75, y: 0.8, w: 0.2, h: 0.18,
      signer: null, caption: true, size: 0.022, color: '#000000', font: INIT.defaultFont}, over || {});
    else if (kind === 'stamp') el = Object.assign({id: uid(), type: 'stamp', x: 0.62, y: 0.8, w: 0.12, h: 0.12 * BG_ASPECT,
      stamp: null}, over || {});
    else {
      var oldQr = state.els.filter(function (e) { return e.type === 'qr'; })[0];
      if (oldQr) { state.sel = oldQr.id; renderAll(); say('برای هر قالب فقط یک QR مجاز است.'); return oldQr; }
      el = {id: uid(), type: 'qr', x: 0.12, y: 0.83, w: 0.13, h: 0.13 * BG_ASPECT, color: '#000000', plain: false};
    }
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
    /* دقیقاً همان قواعد موتور رندر نهایی: چندخطی = تیک «چندخطی» یا بیش از یک بند؛ فاصلهٔ خط تک‌خطی ۱٫۰؛
       بلوک متن وسط کادر قرار می‌گیرد (نه بالای کادر)؛ اگر جا نشد، اندازه تا ۴۰٪ کم می‌شود. */
    var multi = !!el.multiline || el.paras.length > 1;
    var base0 = Math.max(8, el.size * H);
    box.style.lineHeight = multi ? el.line_height : 1;
    box.style.color = el.color;
    box.style.fontFamily = "'CF-" + el.font + "',Vazirmatn,Tahoma,sans-serif";
    box.style.fontWeight = el.bold ? '700' : '400';
    box.style.textAlign = el.align === 'justify' ? 'justify' : el.align;
    box.style.whiteSpace = multi ? 'normal' : 'nowrap';
    el.paras.forEach(function (p) {
      var d = h('div', {});
      d.style.flex = 'none';
      if (p.a) d.style.textAlign = p.a;
      if (p.d) d.style.direction = p.d;
      if (!p.r.length) d.appendChild(document.createElement('br'));
      p.r.forEach(function (r) {
        var s = h('span', {text: substitute(r.t)});
        if (r.b) s.style.fontWeight = '700';
        if (r.i) s.style.fontStyle = 'italic';
        if (r.u || r.k) s.style.textDecoration = ((r.u ? 'underline ' : '') + (r.k ? 'line-through' : '')).trim();
        if (r.f) s.style.fontFamily = "'CF-" + r.f + "'";
        if (r.s) s.style.fontSize = r.s + 'em';
        if (r.c) s.style.color = r.c;
        d.appendChild(s);
      });
      box.appendChild(d);
    });
    function overflows() {
      var w = 0, hh = 0, i, c;
      for (i = 0; i < box.children.length; i++) {
        c = box.children[i];
        w = Math.max(w, c.scrollWidth);
        hh += c.getBoundingClientRect().height;
      }
      return w > box.clientWidth + 1 || (multi && hh > box.clientHeight + 1);
    }
    var size = base0, min = Math.max(8, base0 * 0.4), guard = 60;
    box.style.fontSize = size + 'px';
    if (!box.clientWidth) return;                       // صحنه هنوز چیده نشده
    while (guard-- > 0 && size > min && overflows()) {
      size = Math.max(min, size - Math.max(1, size / 25));
      box.style.fontSize = size + 'px';
    }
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
      var s = el.type === 'signature' ? signerById(el.signer) : null;
      var img = el.type === 'signature' ? (s && s.img) : (stampById(el.stamp) || {}).img;
      var wrap = h('div', {class: 'cd-pic' + (el.type === 'signature' && el.caption ? ' cd-pic--cap' : '')});
      if (img) wrap.appendChild(h('img', {src: img, alt: '', draggable: 'false'}));
      else wrap.appendChild(h('span', {class: 'cd-ph', text: el.type === 'signature' ? 'امضا' : 'مهر / نشان'}));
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
    if (el.type === 'stamp') { var m = stampById(el.stamp); return 'مهر و نشان' + (m ? ': ' + m.name : ''); }
    return 'QR استعلام';
  }

  function renderStage() {
    [].slice.call(stage.querySelectorAll('.cd-el')).forEach(function (n) { n.remove(); });
    state.els.forEach(function (el) {
      var other = stepOf(el) !== state.step;
      var box = h('div', {class: 'cd-el cd-el--' + el.type + (el.id === state.sel ? ' is-sel' : '') + (other ? ' is-dim' : ''), 'data-id': el.id, tabindex: READONLY || other ? false : '0'});
      place(box, el); fillBox(box, el);
      if (!READONLY && !other && el.id === state.sel) ['nw', 'ne', 'sw', 'se'].forEach(function (c) { box.appendChild(h('i', {class: 'cd-h cd-h--' + c, 'data-h': c})); });
      stage.appendChild(box);
    });
  }
  function renderLayers() {
    while (layersBox.firstChild) layersBox.removeChild(layersBox.firstChild);
    var mine = state.els.filter(function (e) { return stepOf(e) === state.step; });
    if (!mine.length) { layersBox.appendChild(h('p', {class: 'muted', text: 'هنوز عنصری در این مرحله نگذاشته‌اید.'})); return; }
    mine.slice().reverse().forEach(function (el) {
      layersBox.appendChild(h('button', {type: 'button', class: 'cd-layer' + (el.id === state.sel ? ' is-sel' : ''), text: labelOf(el),
        onclick: function () { select(el.id); }}));
    });
  }
  function renderAll() { renderStage(); renderLayers(); renderProps(); renderFoot(); }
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
  var snapBox = document.getElementById('cd-snap');
  function guideLine(kind, pos) {
    var g = stage.querySelector('.cd-guide--' + kind);
    if (pos == null) { if (g) g.remove(); return; }
    if (!g) { g = h('div', {class: 'cd-guide cd-guide--' + kind}); stage.appendChild(g); }
    if (kind === 'v') g.style.left = (pos * 100) + '%'; else g.style.top = (pos * 100) + '%';
  }
  function hideGuides() { guideLine('v', null); guideLine('h', null); }
  /* چسبیدن مرکز عنصر به وسط صفحه یا مرکز عنصرهای دیگر (هم‌مرحله)؛ با نگه‌داشتن Alt غیرفعال می‌شود */
  function snapCenter(el, nx, ny, off) {
    if (off) { hideGuides(); return [nx, ny]; }
    var TH = 0.006, xs = [0.5], ys = [0.5];
    state.els.forEach(function (o) { if (o.id !== el.id && stepOf(o) === state.step) { xs.push(o.x); ys.push(o.y); } });
    function near(v, arr) { var best = null; arr.forEach(function (c) { if (Math.abs(c - v) <= TH && (best === null || Math.abs(c - v) < Math.abs(best - v))) best = c; }); return best; }
    var sx = near(nx, xs), sy = near(ny, ys);
    guideLine('v', sx); guideLine('h', sy);
    return [sx === null ? nx : sx, sy === null ? ny : sy];
  }
  stage.addEventListener('pointerdown', function (ev) {
    if (READONLY) return;
    var box = ev.target.closest('.cd-el');
    if (box && box.classList.contains('is-dim')) box = null;   // عنصر مرحلهٔ دیگر قابل انتخاب نیست
    if (!box) { if (ev.target === stage || ev.target === stageImg || (ev.target.closest && ev.target.closest('.is-dim'))) { state.sel = null; renderAll(); } return; }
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
      var sn = snapCenter(el, clamp(drag.ox + dx, 0, 1), clamp(drag.oy + dy, 0, 1), !(snapBox && snapBox.checked) || ev.altKey);
      el.x = round(sn[0]); el.y = round(sn[1]);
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
  function endDrag() { hideGuides(); if (drag && drag.moved) { setDirty(true); commit(true); queueLive(); } drag = null; }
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
    if (el && stepOf(el) !== state.step) { state.sel = null; el = null; }
    if (!el) { propsBox.appendChild(h('p', {class: 'muted cd-empty', text: READONLY ? 'این قالب فقط برای مشاهده است.' : 'یک عنصر را روی گواهی انتخاب کنید یا از پنل «افزودن» عنصر تازه بیفزایید.'})); return; }
    if (READONLY) { propsBox.appendChild(h('p', {class: 'muted', text: labelOf(el)})); return; }
    var P = propsBox;
    P.appendChild(h('h3', {text: {text: 'متن', signature: 'امضا', stamp: 'مهر و نشان', qr: 'QR استعلام'}[el.type]}));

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
    if (el.type === 'signature') {
      if (!INIT.signers.length) P.appendChild(h('p', {class: 'cd-warn', text: 'هنوز امضاکننده‌ای ذخیره نکرده‌اید. از تب «امضاکننده‌ها» امضای خودتان را اضافه کنید.'}));
      var cur = signerById(el.signer);
      P.appendChild(row('امضاکننده', h('button', {type: 'button', class: 'btn btn--ghost btn--sm cd-pick', text: cur ? cur.name + (cur.title ? ' — ' + cur.title : '') : '— انتخاب —',
        onclick: function () { openPicker('signature', function (sg) { prop(el, 'signer', sg.id, true); }); }})));
    }
    if (el.type === 'stamp') {
      if (!INIT.stamps.length) P.appendChild(h('p', {class: 'cd-warn', text: 'هنوز مهر یا نشانی ذخیره نکرده‌اید. از تب «مهر و نشان» اضافه کنید (در برگهٔ تازه باز می‌شود؛ بعد از ذخیرهٔ طرح، این صفحه را تازه کنید).'}));
      var curM = stampById(el.stamp);
      P.appendChild(row('مهر یا نشان', h('button', {type: 'button', class: 'btn btn--ghost btn--sm cd-pick', text: curM ? curM.name : '— انتخاب —',
        onclick: function () { openPicker('stamp', function (m) { prop(el, 'stamp', m.id, true); }); }})));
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
      P.appendChild(row('زمینه', selectInput([['bg', 'با زمینهٔ سفید'], ['plain', 'بدون زمینه']], el.plain ? 'plain' : 'bg', function (v) { prop(el, 'plain', v === 'plain'); })));
      P.appendChild(h('p', {class: 'muted', text: 'QR به صفحهٔ استعلام سایت می‌رود و نام، عنوان، تاریخ و شمارهٔ گواهی را نشان می‌دهد. برای اسکن راحت، عرض آن را دست‌کم ۱۲٪ بگذارید.'}));
    }
    P.appendChild(h('div', {class: 'cd-alignrow'}, [
      h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'وسط افقی صفحه', title: 'مرکز عنصر را روی وسط عرض صفحه می‌گذارد', onclick: function () { prop(el, 'x', 0.5, true); }}),
      h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'وسط عمودی صفحه', title: 'مرکز عنصر را روی وسط ارتفاع صفحه می‌گذارد', onclick: function () { prop(el, 'y', 0.5, true); }}),
    ]));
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
    var SVGNS = 'http://www.w3.org/2000/svg';
    function alignIcon(kind) {   // آیکون تراز: چهار خط با طول‌های متفاوت (فقط DOM API)
      var svg = document.createElementNS(SVGNS, 'svg');
      svg.setAttribute('viewBox', '0 0 16 16'); svg.setAttribute('width', '16'); svg.setAttribute('height', '16'); svg.setAttribute('aria-hidden', 'true');
      var rows = {right: [[1, 15], [6, 15], [3, 15], [8, 15]], left: [[1, 15], [1, 10], [1, 13], [1, 8]],
                  center: [[1, 15], [4, 12], [2.5, 13.5], [5, 11]], justify: [[1, 15], [1, 15], [1, 15], [1, 15]]}[kind];
      rows.forEach(function (r, i) {
        var l = document.createElementNS(SVGNS, 'line');
        l.setAttribute('x1', r[0]); l.setAttribute('x2', r[1]); l.setAttribute('y1', 2.5 + i * 3.7); l.setAttribute('y2', 2.5 + i * 3.7);
        l.setAttribute('stroke', 'currentColor'); l.setAttribute('stroke-width', '1.6'); l.setAttribute('stroke-linecap', 'round');
        svg.appendChild(l);
      });
      return svg;
    }
    var alignBtns = {}, dirBtns = {};
    function btn(label, title, fn, cls) {
      var b = h('button', {type: 'button', class: 'cd-tb ' + (cls || ''), title: title, 'aria-label': title});
      if (typeof label === 'string') b.textContent = label; else b.appendChild(label);
      b.addEventListener('mousedown', function (e) { e.preventDefault(); });   // انتخاب متن از دست نرود
      b.addEventListener('click', function () { rte.focus(); fn(); sync(); });
      return b;
    }
    /* جهت بند: روی همهٔ بندهایی که انتخاب لمسشان کرده (یا بندِ مکان‌نما). همراه جهت، اگر ترازِ بند
       راست/چپ است به سمت شروعِ جهت تازه می‌رود (مثل Word)؛ وسط‌چین و دوطرفه دست نمی‌خورند. */
    function topBlock(n) {
      while (n && n.parentNode !== rte) n = n.parentNode;
      return n || null;
    }
    function setDir(dir) {
      var s = window.getSelection();
      if (!s || !s.rangeCount || !rte.contains(s.anchorNode)) return;
      var rg = s.getRangeAt(0), kids = rte.childNodes;
      function edge(node, off, back) {
        if (node !== rte) return topBlock(node);
        return kids[Math.max(0, Math.min(kids.length - 1, back ? off - 1 : off))] || null;
      }
      var a = edge(rg.startContainer, rg.startOffset, false), b = edge(rg.endContainer, rg.endOffset, true);
      if (!a || a.nodeType !== 1 || !b || b.nodeType !== 1) {   // متن بدون بند (div) اطراف آن
        exec('formatBlock', 'div');
        rg = s.getRangeAt(0);
        a = edge(rg.startContainer, rg.startOffset, false); b = edge(rg.endContainer, rg.endOffset, true);
      }
      if (!a || !b) return;
      var on = false;
      Array.prototype.slice.call(kids).forEach(function (blk) {
        if (blk === a) on = true;
        if (on && blk.nodeType === 1) {
          blk.style.direction = dir;
          var al = blk.style.textAlign || el.align;
          if (al === 'right' || al === 'left') blk.style.textAlign = dir === 'ltr' ? 'left' : 'right';
        }
        if (blk === b) on = false;
      });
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
      btn('B', 'بولد', function () { exec('bold'); }, 'cd-tb--b'), btn('I', 'ایتالیک (کج)', function () { exec('italic'); }, 'cd-tb--i'),
      btn('U', 'زیرخط', function () { exec('underline'); }, 'cd-tb--u'), btn('S', 'خط‌خورده', function () { exec('strikeThrough'); }, 'cd-tb--s'),
      h('span', {class: 'cd-tb-sep', 'aria-hidden': 'true'}),
      alignBtns.right = btn(alignIcon('right'), 'راست‌چین (پیش‌فرض)', function () { exec('justifyRight'); }, 'cd-tb--al'),
      alignBtns.center = btn(alignIcon('center'), 'وسط‌چین', function () { exec('justifyCenter'); }, 'cd-tb--al'),
      alignBtns.left = btn(alignIcon('left'), 'چپ‌چین', function () { exec('justifyLeft'); }, 'cd-tb--al'),
      alignBtns.justify = btn(alignIcon('justify'), 'دوطرفه (تراز از هر دو طرف)', function () { exec('justifyFull'); }, 'cd-tb--al'),
      h('span', {class: 'cd-tb-sep', 'aria-hidden': 'true'}),
      dirBtns.rtl = btn('فا', 'جهت بند: راست‌به‌چپ (فارسی)', function () { setDir('rtl'); }, 'cd-tb--dir'),
      dirBtns.ltr = btn('En', 'جهت بند: چپ‌به‌راست (انگلیسی)', function () { setDir('ltr'); }, 'cd-tb--dir'),
      h('span', {class: 'cd-tb-sep', 'aria-hidden': 'true'}),
      fontSel, sizeSel, colorIn, btn('✕', 'پاک‌کردن قالب‌بندی بخش انتخاب‌شده', function () { exec('removeFormat'); }),
    ]);
    /* نشان‌دادن تراز و جهت بندِ مکان‌نما روی دکمه‌ها؛ بند بدون تراز صریح = راست‌چین (پیش‌فرض جعبه) */
    function refreshTb() {
      var s = window.getSelection(), n = s && s.rangeCount ? s.anchorNode : null;
      if (!n || !rte.contains(n)) n = rte.firstChild;          // هنوز مکان‌نما نیست: بند اول
      var blk = n ? topBlock(n) : null, al = 'right', di = 'rtl';
      if (blk && blk.nodeType === 1) {
        al = blk.style.textAlign || 'right'; di = blk.style.direction || 'rtl';
        if (al === 'start') al = di === 'ltr' ? 'left' : 'right';
        if (al === 'end') al = di === 'ltr' ? 'right' : 'left';
      }
      Object.keys(alignBtns).forEach(function (k) { alignBtns[k].classList.toggle('is-on', k === al); alignBtns[k].setAttribute('aria-pressed', k === al ? 'true' : 'false'); });
      Object.keys(dirBtns).forEach(function (k) { dirBtns[k].classList.toggle('is-on', k === di); dirBtns[k].setAttribute('aria-pressed', k === di ? 'true' : 'false'); });
    }
    ['keyup', 'mouseup', 'focusin', 'touchend', 'input'].forEach(function (ev) { rte.addEventListener(ev, refreshTb); });
    tb.addEventListener('click', function () { setTimeout(refreshTb, 0); });
    setTimeout(refreshTb, 0);
    P.appendChild(h('div', {class: 'cd-rte-wrap'}, [tb, rte,
      h('small', {class: 'muted', text: 'متغیرها را به شکل {نام} بنویسید یا از فهرست «متغیرها» بزنید. قالب‌بندی روی متن انتخاب‌شده اعمال می‌شود. تراز (راست، وسط، چپ، دوطرفه) و جهت (فا/En) روی بندی است که مکان‌نما در آن است؛ پیش‌فرض راست‌چین است.'})]));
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

  /* ───── متغیرها (پنل «اطلاعات اکسل» و آماده‌ها) ───── */
  function renderVars() {
    var box = document.getElementById('cd-vars');
    if (!box) return;
    while (box.firstChild) box.removeChild(box.firstChild);
    function group(title, names, cls, onclick) {
      if (!names.length) return;
      box.appendChild(h('h4', {text: title}));
      var wrap = h('div', {class: 'cd-chips'});
      names.forEach(function (n) {
        var item = typeof n === 'string' ? {name: n} : n;
        var c = h('button', {type: 'button', class: 'cd-chip ' + cls, text: item.name, title: item.hint || 'درج {' + item.name + '}'});
        c.addEventListener('mousedown', function (e) { e.preventDefault(); });
        c.addEventListener('click', function () { if (!READONLY) onclick(item.name); });
        wrap.appendChild(c);
      });
      box.appendChild(wrap);
    }
    var builtin = INIT.builtin.filter(function (b) { return b.name !== B_LETTER && b.name !== B_DATE; });
    group('آماده (درج در متن انتخاب‌شده)', builtin, 'cd-chip--b', insertVariable);
    group('متغیرهای دلخواه', state.custom, 'cd-chip--u', insertVariable);
  }
  function renderExcel(host) {
    var has = INIT.columns.length > 0;
    var d = h('details', {class: 'cd-excel' + (has ? ' is-hot' : ''), open: has});
    d.appendChild(h('summary', {text: 'اطلاعات اکسل'}));
    if (has) {
      d.appendChild(h('p', {class: 'muted', text: 'روی هر ستون بزنید تا یک متن با همان متغیر روی گواهی قرار بگیرد.'}));
      var wrap = h('div', {class: 'cd-chips'});
      INIT.columns.forEach(function (c) {
        wrap.appendChild(h('button', {type: 'button', class: 'cd-chip cd-chip--c', text: c, title: 'متن تازه با {' + c + '}',
          onclick: function () { if (!READONLY) addElement('text', {paras: [{a: '', r: [{t: '{' + c + '}'}]}], size: 0.045}); }}));
      });
      d.appendChild(wrap);
    } else {
      d.appendChild(h('p', {class: 'muted', text: 'ستونی نیست (طراح مستقل از پروژه باز شده). نام ستون را در «متغیر دلخواه» بنویسید.'}));
    }
    host.appendChild(d);
  }

  /* ───── کشوی شمارهٔ نامه و تاریخ ───── */
  function refreshSamples() { renderStage(); renderLayers(); }
  function cleanSerial(v) {
    return String(v || '').replace(/[۰-۹]/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'.indexOf(d); })
      .replace(/[٠-٩]/g, function (d) { return '٠١٢٣٤٥٦٧٨٩'.indexOf(d); }).replace(/\D/g, '').slice(0, 9);
  }
  function letterText(num, ser) { return [String(num || '').replace(/\s+/g, ' ').trim(), String(ser || '').trim()].filter(Boolean).join('/'); }
  function applyLetter() {
    var v;
    if (letter.mode === 'serial') v = INIT.samples[B_SERIAL] || 'CERT-1405-0001';
    else if (letter.mode === 'column') v = letter.value ? '(' + letter.value + ')' : '';
    else v = letterText(letter.value, letter.serial);
    INIT.samples[B_LETTER] = v || B_LETTER;
  }
  function jalaliText(iso) {
    var J = window.JalaliCore, m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
    if (!J || !m) return '';
    var j = J.fromGregorian(+m[1], +m[2], +m[3]);
    return j.y + '/' + J.pad2(j.m) + '/' + J.pad2(j.d);
  }
  function applyDate() { var t = jalaliText(dateIso); if (t) INIT.samples[B_DATE] = t; }
  function todayIso() { var d = new Date(); return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }
  function addVarText(name, label) {
    addElement('text', {paras: [{a: '', r: [{t: (label || '') + '{' + name + '}'}]}], size: 0.03, w: 0.3});
  }
  function drawer(title, build) {
    var d = h('details', {class: 'cd-drawer'});
    d.appendChild(h('summary', {text: title}));
    var body = h('div', {class: 'cd-drawer__body'}); build(body); d.appendChild(body);
    return d;
  }
  function letterDrawer() {
    return drawer('شماره', function (body) {
      var modes = [['fixed', 'شماره و سریال'], ['serial', 'همان شمارهٔ گواهی (خودکار)']];
      if (INIT.columns.length) modes.splice(1, 0, ['column', 'از ستون اکسل']);
      var field = h('div', {class: 'cd-drawer__field'});
      var note = h('p', {class: 'cd-preview-note'});
      function paintNote() {
        while (note.firstChild) note.removeChild(note.firstChild);
        note.hidden = letter.mode !== 'fixed' || !letterText(letter.value, letter.serial);
        if (note.hidden) return;
        var first = letterText(letter.value, letter.serial);
        note.appendChild(document.createTextNode(letter.serial && letter.increment ? 'گواهی اول: ' : 'روی همهٔ گواهی‌ها: '));
        note.appendChild(h('b', {text: first}));
        if (letter.serial && letter.increment) {
          var nx = String(parseInt(letter.serial, 10) + 1);
          while (nx.length < letter.serial.length) nx = '0' + nx;
          note.appendChild(document.createTextNode(' ، دوم: ')); note.appendChild(h('b', {text: letterText(letter.value, nx)}));
          note.appendChild(document.createTextNode(' و همین‌طور ادامه'));
        }
      }
      function changed() { applyLetter(); paintNote(); refreshSamples(); setDirty(true); queueLive(); }
      function paintField() {
        while (field.firstChild) field.removeChild(field.firstChild);
        if (letter.mode === 'fixed') {
          var num = h('input', {type: 'text', maxlength: 60, placeholder: '۵۵۶۵۷۵', 'aria-label': 'شماره', dir: 'ltr'}); num.value = letter.value;
          num.addEventListener('input', function () { letter.value = num.value; changed(); });
          var ser = h('input', {type: 'text', inputmode: 'numeric', maxlength: 9, placeholder: '۲۱', 'aria-label': 'سریال', dir: 'ltr'}); ser.value = letter.serial;
          var inc = h('input', {type: 'checkbox'}); inc.checked = letter.increment; inc.disabled = !letter.serial;
          ser.addEventListener('input', function () {
            var c = cleanSerial(ser.value); if (c !== ser.value) ser.value = c;
            letter.serial = c; inc.disabled = !c; if (!c) { inc.checked = false; letter.increment = false; }
            changed();
          });
          inc.addEventListener('change', function () { letter.increment = inc.checked; changed(); });
          field.appendChild(h('div', {class: 'cd-letter2'}, [h('label', {}, [h('span', {text: 'شماره'}), num]), h('label', {}, [h('span', {text: 'سریال'}), ser])]));
          field.appendChild(h('label', {class: 'cd-check'}, [inc, h('span', {text: 'سریال به ترتیب افزایش یابد'})]));
          field.appendChild(h('p', {class: 'muted', text: 'فقط شماره بزنید تا همان چاپ شود؛ با سریال، به شکل «شماره/سریال». با تیک، گواهی‌های بعدی یکی یکی بالا می‌روند.'}));
        } else if (letter.mode === 'column') {
          field.appendChild(selectInput([['', '— ستون —']].concat(INIT.columns.map(function (c) { return [c, c]; })), letter.value, function (v) { letter.value = v; changed(); }));
        } else field.appendChild(h('p', {class: 'muted', text: 'همان شمارهٔ خودکار گواهی (CERT-سال-۰۰۰۱ و …).'}));
      }
      body.appendChild(row('روش', selectInput(modes, letter.mode, function (v) { letter.mode = v; letter.value = ''; paintField(); changed(); })));
      paintField(); body.appendChild(field); body.appendChild(note); paintNote();
      body.appendChild(h('button', {type: 'button', class: 'btn btn--sm', text: 'افزودن به گواهی', onclick: function () { if (!READONLY) addVarText(B_LETTER, 'شمارهٔ نامه: '); }}));
      body.appendChild(h('p', {class: 'muted', text: 'شمارهٔ نامه را همین‌جا یک‌بار وارد کنید؛ با متغیر «شماره نامه» چاپ می‌شود و هنگام فعال‌سازی برای هر گواهی ثبت می‌شود. شمارهٔ یکتای گواهی (مثل CERT-1405-0001) کاملاً خودکار ساخته می‌شود و چیزی برای تایپ ندارد.'}));
      if (!INIT.project) body.appendChild(h('p', {class: 'muted', text: 'این‌جا فقط نمونه است؛ شمارهٔ نامه فقط با باز کردن طراح از داخل یک پروژه (مرحلهٔ «قالب و امضا») ذخیره می‌شود و در مرحلهٔ «تأیید و انتشار» دوباره پرسیده نمی‌شود.'}));
    });
  }
  function dateDrawer() {
    return drawer('تاریخ', function (body) {
      if (!dateIso) { dateIso = todayIso(); applyDate(); }
      var inp = h('input', {type: 'date', 'data-jalali': 'date', 'data-years-before': '3', 'data-years-after': '3', 'aria-label': 'تاریخ صدور'}); inp.value = dateIso;
      inp.required = true;
      inp.addEventListener('change', function () { dateIso = inp.value || dateIso; applyDate(); refreshSamples(); setDirty(true); queueLive(); });
      body.appendChild(inp);
      body.appendChild(h('button', {type: 'button', class: 'btn btn--sm', text: 'افزودن به گواهی', onclick: function () { if (!READONLY) addVarText(B_DATE, 'تاریخ: '); }}));
      body.appendChild(h('p', {class: 'muted', text: INIT.project ? 'همان «تاریخ صدور» پروژه است و با مرحلهٔ «تأیید و انتشار» یکی می‌ماند.' : 'این‌جا فقط نمونه است؛ مقدار واقعی را موقع ساخت پروژه می‌گیرد.'}));
      setTimeout(function () { if (window.JalaliPicker) window.JalaliPicker.init(body); }, 0);
    });
  }

  /* ───── پنل کناری هر مرحله ───── */
  function renderSide() {
    var host = document.getElementById('cd-side-body');
    while (host.firstChild) host.removeChild(host.firstChild);
    [].forEach.call(document.querySelectorAll('#cd-steps .cd-step'), function (b) { b.classList.toggle('is-on', +b.getAttribute('data-step') === state.step); b.setAttribute('aria-current', +b.getAttribute('data-step') === state.step ? 'step' : 'false'); });
    if (READONLY) return;
    if (state.step === 1) {
      host.appendChild(h('h3', {text: 'افزودن'}));
      host.appendChild(h('div', {class: 'cd-addgrid'}, [
        h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'متن بلند', onclick: function () { addElement('paragraph'); }}),
        h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'متن کوتاه', onclick: function () { addElement('text'); }}),
      ]));
      renderExcel(host);
      host.appendChild(letterDrawer());
      host.appendChild(dateDrawer());
      host.appendChild(h('h3', {text: 'متغیرها'}));
      host.appendChild(h('p', {class: 'muted', text: 'روی یک متغیر بزنید تا در متن انتخاب‌شده درج شود.'}));
      host.appendChild(h('div', {id: 'cd-vars'}));
      host.appendChild(h('div', {class: 'cd-newvar'}, [
        h('input', {id: 'cd-newvar', maxlength: 60, placeholder: 'نام متغیر دلخواه، مثل کد پرسنلی', 'aria-label': 'نام متغیر دلخواه'}),
        h('button', {type: 'button', id: 'cd-addvar', class: 'btn btn--ghost btn--sm', text: 'افزودن', onclick: addCustomVar}),
      ]));
      renderVars();
    } else {
      host.appendChild(h('h3', {text: 'افزودن'}));
      host.appendChild(h('div', {class: 'cd-addgrid'}, [
        h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'امضا', onclick: function () { openPicker('signature', function (sg) { addElement('signature', {signer: sg.id}); }); }}),
        h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'مهر و نشان', onclick: function () { openPicker('stamp', function (m) { addElement('stamp', {stamp: m.id}); }); }}),
        h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: 'QR استعلام', onclick: function () { addElement('qr'); }}),
      ]));
      host.appendChild(h('p', {class: 'muted', text: 'فقط امضاکننده‌ها و مهر و نشان‌هایی که خودتان ساخته‌اید دیده می‌شوند. مهر و نشان یک بخش جداست و مستقل از امضاکننده انتخاب می‌شود. هر قالب یک QR دارد؛ در «پیش‌نمایش واقعی» QR هر نفر متفاوت است.'}));
      if (INIT.urls.stamps) host.appendChild(h('p', {class: 'muted'}, [
        h('a', {href: INIT.urls.stamps, target: '_blank', rel: 'noopener', text: 'مهر و نشان‌ها ›'}), ' · ',
        h('a', {href: INIT.urls.signers, target: '_blank', rel: 'noopener', text: 'امضاکننده‌ها ›'})]));
    }
  }
  function setStep(n, noHash) {
    state.step = n === 2 ? 2 : 1;
    var cur = selected(); if (cur && stepOf(cur) !== state.step) state.sel = null;
    if (!noHash && window.history && history.replaceState) history.replaceState(null, '', '#' + STEP_HASH[state.step]);
    renderSide(); renderAll();
  }
  [].forEach.call(document.querySelectorAll('#cd-steps .cd-step'), function (b) { b.addEventListener('click', function () { setStep(+b.getAttribute('data-step')); }); });
  window.addEventListener('hashchange', function () { setStep(location.hash === '#sign' ? 2 : 1, true); });

  /* ───── مودال انتخاب امضاکننده / مهر ───── */
  var sgModal = document.getElementById('sg-modal'), sgList = document.getElementById('sg-list');
  function closeSigner() { sgModal.hidden = true; document.removeEventListener('keydown', sgKey, true); }
  function sgKey(e) { if (e.key === 'Escape') { e.stopPropagation(); closeSigner(); } }
  function openPicker(kind, onPick) {
    var isStamp = kind === 'stamp', list = isStamp ? INIT.stamps : INIT.signers;
    while (sgList.firstChild) sgList.removeChild(sgList.firstChild);
    document.getElementById('sg-title').textContent = isStamp ? 'انتخاب مهر یا نشان' : 'انتخاب امضا';
    if (!list.length) sgList.appendChild(h('p', {class: 'cd-warn', text: isStamp ? 'هنوز مهر یا نشانی ذخیره نکرده‌اید. از تب «مهر و نشان» اضافه کنید.' : 'هنوز امضاکننده‌ای ذخیره نکرده‌اید. از تب «امضاکننده‌ها» امضای خودتان را اضافه کنید.'}));
    list.forEach(function (it) {
      var off = !it.img;
      var card = h('button', {type: 'button', class: 'sg-card' + (off ? ' is-off' : ''), disabled: off}, [
        it.img ? h('img', {src: it.img, alt: '', draggable: 'false'}) : h('span', {class: 'cd-ph', text: 'تصویر ندارد'}),
        h('b', {text: it.name}), h('small', {text: it.title || ''}),
      ]);
      card.addEventListener('click', function () { closeSigner(); onPick(it); });
      sgList.appendChild(card);
    });
    sgModal.hidden = false; document.addEventListener('keydown', sgKey, true);
    var first = sgList.querySelector('button:not([disabled])'); if (first) first.focus();
  }
  document.getElementById('sg-close').addEventListener('click', closeSigner);
  sgModal.addEventListener('click', function (e) { if (e.target === sgModal) closeSigner(); });

  /* ───── دکمه‌های پایین پنل (ذخیره و مرحلهٔ بعد / پایان / قالب آماده) ───── */
  var footBox = document.getElementById('cd-foot');
  function postForm(url, extra) {
    var kids = [h('input', {type: 'hidden', name: 'csrfmiddlewaretoken', value: csrf})];
    Object.keys(extra || {}).forEach(function (k) { kids.push(h('input', {type: 'hidden', name: k, value: extra[k]})); });
    var f = h('form', {method: 'post', action: url, hidden: true}, kids);
    document.body.appendChild(f); state.dirty = false; f.submit();
  }
  /* ───── پایان طراحی: ذخیره ← پرسش «قالب آماده؟» ← بازگشت ───── */
  var rdm = document.getElementById('rdm'), askKey = 'cd-ready-no:' + (INIT.ready_url || '');
  function askedNo() { try { return sessionStorage.getItem(askKey) === '1'; } catch (e) { return false; } }
  function finishHref() { var a = document.querySelector('.page-head__actions a'); return a ? a.href : (INIT.urls.list || location.pathname); }
  function goFinish() { state.dirty = false; location.href = finishHref(); }
  function closeReady() { if (!rdm) return; rdm.hidden = true; document.removeEventListener('keydown', rdmKey, true); }
  function rdmKey(e) { if (e.key === 'Escape') { e.stopPropagation(); closeReady(); } }
  function openReady() {
    rdm.hidden = false; document.addEventListener('keydown', rdmKey, true);
    var y = document.getElementById('rdm-yes'); if (y) y.focus();
  }
  function finish() {
    if (READONLY) { goFinish(); return; }
    save().then(function (ok) {
      if (!ok) return;
      if (!rdm || INIT.is_ready || !INIT.ready_url || askedNo()) goFinish(); else openReady();
    });
  }
  if (rdm) {
    document.getElementById('rdm-yes').addEventListener('click', function () {
      closeReady(); say('در حال افزودن به قالب‌های آماده…');
      postForm(INIT.ready_url, INIT.project ? {project: INIT.project} : {});
    });
    document.getElementById('rdm-no').addEventListener('click', function () {
      try { sessionStorage.setItem(askKey, '1'); } catch (e) { /* بدون ذخیره‌سازی: فقط ادامه */ }
      closeReady(); goFinish();
    });
    document.getElementById('rdm-x').addEventListener('click', closeReady);
    rdm.addEventListener('click', function (e) { if (e.target === rdm) closeReady(); });
  }
  if (!READONLY) {
    var headLink = document.querySelector('.page-head__actions a');
    if (headLink) headLink.addEventListener('click', function (e) { e.preventDefault(); finish(); });
  }
  function renderFoot() {
    while (footBox.firstChild) footBox.removeChild(footBox.firstChild);
    if (READONLY) return;
    if (state.step === 1) {
      footBox.appendChild(h('button', {type: 'button', class: 'btn btn--save', text: 'ذخیره و مرحلهٔ بعد ›', onclick: function () { save().then(function (ok) { if (ok) setStep(2); }); }}));
    } else {
      footBox.appendChild(h('button', {type: 'button', class: 'btn btn--save', text: 'ذخیره و پایان', onclick: finish}));
      footBox.appendChild(h('button', {type: 'button', class: 'btn btn--ghost btn--sm', text: '‹ مرحلهٔ قبل', onclick: function () { setStep(1); }}));
    }
  }
  function addCustomVar() {
    var inp = document.getElementById('cd-newvar'); var v = inp.value.replace(/[{}]/g, '').replace(/\s+/g, ' ').trim().slice(0, 60);
    if (!v) return;
    if (state.custom.indexOf(v) < 0 && INIT.columns.indexOf(v) < 0) state.custom.push(v);
    inp.value = ''; renderVars(); insertVariable(v);
  }
  /* ───── ذخیره و پیش‌نمایش واقعی ───── */
  function post(url, body, asBlob) {
    return fetch(url, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
      body: JSON.stringify(body)}).then(function (r) {
      if (!r.ok) return r.json().catch(function () { return {message: 'خطا (' + r.status + ')'}; }).then(function (j) { throw new Error(j.message || 'خطا'); });
      return asBlob ? r.blob() : r.json();
    });
  }
  function payload() { return {elements: state.els, project: INIT.project || '', letter: {mode: letter.mode, value: letter.value, serial: letter.serial, increment: letter.increment}, issue_date: dateIso}; }
  function save() {
    if (READONLY) return Promise.resolve(false);
    say('در حال ذخیره…');
    return post(INIT.urls.save, payload()).then(function (j) {
      var keep = state.sel; state.els = j.elements; if (!byId(keep)) state.sel = null;
      state.dirty = false; commit(true); renderAll(); say('ذخیره شد ✓', 'ok'); return true;
    }).catch(function (e) { say(e.message, 'err'); return false; });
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
  applyLetter(); if (dateIso) applyDate(); else if (!INIT.project) { dateIso = todayIso(); applyDate(); }
  state.step = location.hash === '#sign' ? 2 : 1;
  commit(true); renderSide(); renderAll(); say(READONLY ? 'حالت مشاهده' : '');
})();
