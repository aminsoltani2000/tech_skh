/*
 * محاسبات تقویم شمسی (بدون وابستگی). هم در مرورگر (window.JalaliCore) و هم در Node (برای تست) کار می‌کند.
 * قاعدهٔ کبیسه: سال y کبیسه است اگر (25*y + 11) % 33 < 8 — همان الگوریتم ۳۳ساله‌ای که تقویم رسمی تا
 * صدها سال با آن هم‌خوان است و با الگوریتم سمت سرور (apps/core/jalali.py) یکی است.
 * مبنا: ۱ فروردین ۱۴۰۰ = ۲۱ مارس ۲۰۲۱.
 */
(function (root) {
  "use strict";

  var MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];
  var ANCHOR = { y: 1400, utc: Date.UTC(2021, 2, 21) };
  var DAY_MS = 86400000;

  function isLeap(y) { return ((25 * y + 11) % 33 + 33) % 33 < 8; }

  function monthLength(y, m) {
    if (m <= 6) return 31;
    if (m <= 11) return 30;
    return isLeap(y) ? 30 : 29;
  }

  // تعداد سال‌های کبیسه در بازهٔ [1, n]
  function leapsUpTo(n) {
    if (n <= 0) return 0;
    var q = Math.floor(n / 33), r = n % 33, c = q * 8;
    for (var k = 1; k <= r; k++) if (isLeap(k)) c++;
    return c;
  }

  // شمارهٔ روز از ۱ فروردین سال ۱
  function dayNumber(y, m, d) {
    var doy = m <= 6 ? (m - 1) * 31 + d : 186 + (m - 7) * 30 + d;
    return 365 * (y - 1) + leapsUpTo(y - 1) + doy;
  }

  var ANCHOR_DAYNO = dayNumber(ANCHOR.y, 1, 1);

  function toGregorian(jy, jm, jd) {
    var date = new Date(ANCHOR.utc + (dayNumber(jy, jm, jd) - ANCHOR_DAYNO) * DAY_MS);
    return { y: date.getUTCFullYear(), m: date.getUTCMonth() + 1, d: date.getUTCDate() };
  }

  function fromGregorian(gy, gm, gd) {
    var offset = Math.round((Date.UTC(gy, gm - 1, gd) - ANCHOR.utc) / DAY_MS);
    var no = ANCHOR_DAYNO + offset;
    var y = Math.floor(no / 365.2424) + 1;
    while (dayNumber(y, 1, 1) > no) y--;
    while (dayNumber(y + 1, 1, 1) <= no) y++;
    var doy = no - dayNumber(y, 1, 1) + 1; // ۱..۳۶۶
    var m, d;
    if (doy <= 186) { m = Math.ceil(doy / 31); d = doy - (m - 1) * 31; }
    else { var r = doy - 186; m = 7 + Math.ceil(r / 30) - 1; d = r - (m - 7) * 30; }
    return { y: y, m: m, d: d };
  }

  var FA = "۰۱۲۳۴۵۶۷۸۹";
  function faDigits(v) { return String(v).replace(/\d/g, function (c) { return FA[+c]; }); }
  function pad2(n) { return (n < 10 ? "0" : "") + n; }

  var api = {
    MONTHS: MONTHS, isLeap: isLeap, monthLength: monthLength,
    toGregorian: toGregorian, fromGregorian: fromGregorian, faDigits: faDigits, pad2: pad2
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.JalaliCore = api;
})(typeof window !== "undefined" ? window : this);
