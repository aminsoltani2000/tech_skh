/* تبدیل بین «ویرایشگر متن ساده» (contenteditable) و ساختار بندهای قالب گواهی.
 *
 * ساختار: [{a: 'right|center|left|justify|', d: 'rtl|ltr|', r: [{t, b, i, u, k, f, s, c}]}]
 *   a تراز، d جهت بند (خالی = راست‌به‌چپ)
 *   b بولد، i ایتالیک، u زیرخط، k خط‌خورده، f فونت، s مقیاس اندازه (۱ = معمولی)، c رنگ #rrggbb
 * هیچ متنی با innerHTML ساخته نمی‌شود (فقط DOM API) تا XSS ممکن نباشد.
 */
(function (root) {
  'use strict';

  var KEYWORD_SIZE = {'xx-small': 0.5, 'x-small': 0.65, 'small': 0.82, 'medium': 1, 'large': 1.2,
                      'x-large': 1.5, 'xx-large': 1.9, 'xxx-large': 2.4};
  var ATTR_SIZE = {1: 0.65, 2: 0.82, 3: 1, 4: 1.2, 5: 1.5, 6: 1.9, 7: 2.4};
  var BLOCKS = {div: 1, p: 1, h1: 1, h2: 1, h3: 1, h4: 1, h5: 1, h6: 1, li: 1, blockquote: 1, pre: 1};
  var ALIGN = {right: 'right', start: 'right', left: 'left', end: 'left', center: 'center', justify: 'justify'};

  function toHex(c) {
    if (!c) return '';
    c = String(c).trim().toLowerCase();
    var m = c.match(/^#([0-9a-f]{3})$/);
    if (m) return '#' + m[1].split('').map(function (x) { return x + x; }).join('');
    if (/^#[0-9a-f]{6}$/.test(c)) return c;
    m = c.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
    if (m) {
      return '#' + [m[1], m[2], m[3]].map(function (n) {
        n = Math.max(0, Math.min(255, parseInt(n, 10)));
        return (n < 16 ? '0' : '') + n.toString(16);
      }).join('');
    }
    return '';
  }

  function parseSize(v) {
    v = String(v || '').trim().toLowerCase();
    if (KEYWORD_SIZE.hasOwnProperty(v)) return KEYWORD_SIZE[v];
    var m = v.match(/^([\d.]+)em$/);
    if (m) return Math.max(0.4, Math.min(3, parseFloat(m[1])));
    m = v.match(/^([\d.]+)%$/);
    if (m) return Math.max(0.4, Math.min(3, parseFloat(m[1]) / 100));
    return null;   // px/pt و ... : نسبت معلوم نیست؛ نادیده
  }

  function firstFamily(v, families) {
    var parts = String(v || '').split(',');
    for (var i = 0; i < parts.length; i++) {
      var n = parts[i].replace(/["']/g, '').trim().replace(/^CF-/, '');
      if (families.indexOf(n) >= 0) return n;
    }
    return '';
  }

  function applyStyle(el, st, families) {
    var out = {b: st.b, i: st.i, u: st.u, k: st.k, f: st.f, s: st.s, c: st.c};
    var tag = el.nodeName.toLowerCase();
    if (tag === 'b' || tag === 'strong') out.b = 1;
    if (tag === 'u') out.u = 1;
    if (tag === 'i' || tag === 'em') out.i = 1;
    if (tag === 's' || tag === 'strike' || tag === 'del') out.k = 1;
    if (tag === 'font') {
      var face = firstFamily(el.getAttribute('face'), families);
      if (face) out.f = face;
      var sz = el.getAttribute('size');
      if (sz && ATTR_SIZE[sz] && !(el.style && el.style.fontSize)) out.s = ATTR_SIZE[sz];
      var col = toHex(el.getAttribute('color'));
      if (col) out.c = col;
    }
    var s = el.style;
    if (s) {
      var fw = (s.fontWeight || '').toString();
      if (fw === 'bold' || fw === 'bolder' || parseInt(fw, 10) >= 600) out.b = 1;
      else if (fw === 'normal' || (fw && parseInt(fw, 10) < 600)) out.b = 0;
      var td = (s.textDecoration || '') + ' ' + (s.textDecorationLine || '');
      if (/underline/.test(td)) out.u = 1;
      if (/line-through/.test(td)) out.k = 1;
      var fst = (s.fontStyle || '').toString();
      if (fst === 'italic' || fst === 'oblique') out.i = 1;
      else if (fst === 'normal') out.i = 0;
      var ff = firstFamily(s.fontFamily, families);
      if (ff) out.f = ff;
      var fs = parseSize(s.fontSize);
      if (fs) out.s = fs;
      var cc = toHex(s.color);
      if (cc) out.c = cc;
    }
    return out;
  }

  function blockDir(el) {
    var d = String((el.style && el.style.direction) || el.getAttribute('dir') || '').toLowerCase();
    return d === 'ltr' || d === 'rtl' ? d : '';
  }

  function blockAlign(el) {
    var a = String((el.style && el.style.textAlign) || el.getAttribute('align') || '').toLowerCase();
    if (a === 'start' || a === 'end') {            // نسبت به جهت بند: در بند LTR «شروع» یعنی چپ
      var ltr = blockDir(el) === 'ltr';
      return (a === 'start') === ltr ? 'left' : 'right';
    }
    return ALIGN[a] || '';
  }

  function domToParas(rootEl, families) {
    families = families || [];
    var paras = [], cur = null;

    function begin(align, dir) {
      cur = {a: align || '', d: dir || '', r: [], fresh: false};
      paras.push(cur);
    }
    function addText(text, st) {
      text = text.replace(/[\u200b\ufeff]/g, '').replace(/[\u00a0\r\n\t]+/g, ' ');
      if (!text) return;
      if (!cur) begin('');
      cur.fresh = false;
      var run = {t: text};
      if (st.b) run.b = 1;
      if (st.i) run.i = 1;
      if (st.u) run.u = 1;
      if (st.k) run.k = 1;
      if (st.f) run.f = st.f;
      if (st.s && Math.abs(st.s - 1) > 0.01) run.s = Math.round(st.s * 100) / 100;
      if (st.c) run.c = st.c;
      cur.r.push(run);
    }
    function hasContentAfter(node) {
      for (var n = node.nextSibling; n; n = n.nextSibling) {
        if (n.nodeType === 3) {
          if (n.nodeValue.replace(/[\u200b\s]/g, '')) return true;
        } else if (n.nodeType === 1) {
          if (n.nodeName.toLowerCase() !== 'br') return true;
          if (hasContentAfter(n)) return true;
        }
      }
      return false;
    }
    function walk(node, st) {
      if (node.nodeType === 3) { addText(node.nodeValue, st); return; }
      if (node.nodeType !== 1) return;
      var tag = node.nodeName.toLowerCase();
      if (tag === 'script' || tag === 'style') return;
      if (tag === 'br') {
        if (hasContentAfter(node)) begin(cur ? cur.a : '', cur ? cur.d : '');   // br پایانی (جای‌نگهدار مرورگر) نادیده است
        return;
      }
      var ns = applyStyle(node, st, families);
      if (BLOCKS[tag]) {
        var al = blockAlign(node), di = blockDir(node);
        if (cur && cur.fresh && !cur.r.length) { if (al) cur.a = al; if (di) cur.d = di; }
        else { begin(al, di); cur.fresh = true; }
        for (var c = node.firstChild; c; c = c.nextSibling) walk(c, ns);
        if (cur) cur.fresh = false;
        cur = null;       // بعد از بلوک، متنِ بی‌پدر بندِ تازه می‌سازد
        return;
      }
      for (var k = node.firstChild; k; k = k.nextSibling) walk(k, ns);
    }
    var base = {b: 0, i: 0, u: 0, k: 0, f: '', s: 1, c: ''};
    for (var ch = rootEl.firstChild; ch; ch = ch.nextSibling) walk(ch, base);
    paras.forEach(function (p) { delete p.fresh; if (!p.d) delete p.d; });
    return paras;
  }

  function parasToDom(paras, doc, container) {
    while (container.firstChild) container.removeChild(container.firstChild);
    (paras && paras.length ? paras : [{a: '', r: []}]).forEach(function (p) {
      var div = doc.createElement('div');
      if (p.a) div.style.textAlign = p.a;
      if (p.d) div.style.direction = p.d;
      if (!p.r || !p.r.length) div.appendChild(doc.createElement('br'));
      (p.r || []).forEach(function (r) {
        var span = doc.createElement('span');
        span.textContent = r.t;
        if (r.b) span.style.fontWeight = '700';
        if (r.i) span.style.fontStyle = 'italic';
        var deco = (r.u ? 'underline ' : '') + (r.k ? 'line-through' : '');
        if (deco) span.style.textDecoration = deco.trim();
        if (r.f) span.style.fontFamily = "'CF-" + r.f + "'";
        if (r.s) span.style.fontSize = r.s + 'em';
        if (r.c) span.style.color = r.c;
        div.appendChild(span);
      });
      container.appendChild(div);
    });
  }

  function plain(paras) {
    return (paras || []).map(function (p) {
      return (p.r || []).map(function (r) { return r.t; }).join('');
    }).join('\n');
  }

  var api = {domToParas: domToParas, parasToDom: parasToDom, plain: plain, toHex: toHex};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.CertRich = api;
})(typeof window !== 'undefined' ? window : globalThis);
