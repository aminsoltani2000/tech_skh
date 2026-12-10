"""
نویسندهٔ حداقلی PDF از تصویرهای JPEG (هر صفحه یک گواهی).

چرا خودمان؟ ذخیره‌ی چندصفحه‌ایِ Pillow همهٔ تصویرها را هم‌زمان در حافظه نگه می‌دارد و دوباره فشرده می‌کند؛
برای ۱۰۰ گواهی A4 حافظهٔ زیادی می‌خورد. اینجا هر JPEG مستقیم (DCTDecode) و صفحه‌به‌صفحه نوشته می‌شود.
"""
A4 = (595.276, 841.89)  # پوینت


class PdfBuilder:
    def __init__(self, fh):
        self.fh = fh
        self.offsets = {}
        self.page_ids = []
        self.next_id = 3  # ۱ = Catalog ، ۲ = Pages
        self._pos = 0
        self._write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")

    def _write(self, data: bytes):
        self.fh.write(data)
        self._pos += len(data)

    def _obj(self, oid: int, body: bytes):
        self.offsets[oid] = self._pos
        self._write(b"%d 0 obj\n" % oid + body + b"\nendobj\n")

    def add_jpeg_page(self, jpeg: bytes, px_w: int, px_h: int):
        pw, ph = (A4[1], A4[0]) if px_w >= px_h else A4
        scale = min(pw / px_w, ph / px_h)
        w, h = px_w * scale, px_h * scale
        x, y = (pw - w) / 2, (ph - h) / 2
        img_id, content_id, page_id = self.next_id, self.next_id + 1, self.next_id + 2
        self.next_id += 3

        self.offsets[img_id] = self._pos
        self._write(
            b"%d 0 obj\n<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
            b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % (img_id, px_w, px_h, len(jpeg))
        )
        self._write(jpeg)
        self._write(b"\nendstream\nendobj\n")

        content = b"q %.3f 0 0 %.3f %.3f %.3f cm /Im0 Do Q" % (w, h, x, y)
        self._obj(content_id, b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        self._obj(
            page_id,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Resources << /XObject << /Im0 %d 0 R >> >> "
            b"/Contents %d 0 R >>" % (pw, ph, img_id, content_id),
        )
        self.page_ids.append(page_id)

    def finish(self):
        kids = b" ".join(b"%d 0 R" % p for p in self.page_ids)
        self._obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        self._obj(2, b"<< /Type /Pages /Kids [ " + kids + b" ] /Count %d >>" % len(self.page_ids))
        xref_pos = self._pos
        size = self.next_id
        self._write(b"xref\n0 %d\n" % size)
        self._write(b"0000000000 65535 f \n")
        for oid in range(1, size):
            self._write(b"%010d 00000 n \n" % self.offsets[oid])
        self._write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref_pos))
