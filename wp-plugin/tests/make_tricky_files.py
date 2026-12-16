"""Makes the shared tricky files in tricky_files/ (review 2026-12-04).

The form plugin (unit.php) and the dashboard (dashboard-app/tests/
test_plugin_contract.py) are both checked against these files and must give
the same answer for each, so the form never thanks an applicant for a file
the dashboard will refuse. Fake content only. Needs Pillow:
    python3 wp-plugin/tests/make_tricky_files.py
"""
import io
import json
import re
import random
import zlib
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
OUT = HERE / "tricky_files"


def classic_pdf(objects):
    """objects: list of (body bytes, stream bytes or None); object 1 is the catalog."""
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, (body, stream) in enumerate(objects, start=1):
        offsets.append(len(pdf))
        if stream is None:
            pdf += b"%d 0 obj %s endobj\n" % (number, body)
        else:
            pdf += b"%d 0 obj %s\nstream\n%s\nendstream endobj\n" % (number, body, stream)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        pdf += b"%010d 00000 n \n" % offset
    pdf += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(pdf)


def objstm_pdf(catalog_extra=b""):
    """PDF 1.5: catalog, pages and page inside a compressed object stream,
    with a cross-reference stream (as Word, phones and scanners write them)."""
    inner = [
        b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b" >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ]
    header, data, pos = [], b"", 0
    for number, body in enumerate(inner, start=1):
        header.append(b"%d %d" % (number, pos))
        data += body + b"\n"
        pos = len(data)
    head = b" ".join(header) + b"\n"
    stream = zlib.compress(head + data)
    pdf = bytearray(b"%PDF-1.5\n")
    objstm_offset = len(pdf)
    pdf += b"4 0 obj << /Type /ObjStm /N 3 /First %d /Filter /FlateDecode /Length %d >>\nstream\n" % (len(head), len(stream))
    pdf += stream + b"\nendstream endobj\n"
    xref_offset = len(pdf)
    rows = [b"\x00\x00\x00\xff"]                                     # 0: free
    rows += [b"\x02" + (4).to_bytes(2, "big") + bytes([i]) for i in range(3)]  # 1-3: in object stream 4
    rows.append(b"\x01" + objstm_offset.to_bytes(2, "big") + b"\x00")          # 4: the object stream
    rows.append(b"\x01" + xref_offset.to_bytes(2, "big") + b"\x00")            # 5: this xref stream
    xdata = b"".join(rows)
    pdf += b"5 0 obj << /Type /XRef /Size 6 /W [1 2 1] /Root 1 0 R /Length %d >>\nstream\n" % len(xdata)
    pdf += xdata + b"\nendstream endobj\n"
    pdf += b"startxref\n%d\n%%%%EOF\n" % xref_offset
    return bytes(pdf)


PAGES = [(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", None)]


def page(contents=b""):
    return (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200]" + contents + b" >>", None)


def noisy_image(fmt):
    rnd = random.Random(7)
    image = Image.new("RGB", (400, 300))
    image.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(400 * 300)])
    out = io.BytesIO()
    image.save(out, fmt, quality=85) if fmt == "JPEG" else image.save(out, fmt)
    return out.getvalue()


def phone_style_jpeg():
    """Progressive JPEG with camera data and a thumbnail inside the EXIF
    block (the thumbnail has its own end marker, which must not count)."""
    rnd = random.Random(11)
    image = Image.new("RGB", (640, 480))
    image.putdata([(rnd.randrange(256), 120, rnd.randrange(256)) for _ in range(640 * 480)])
    thumb = io.BytesIO()
    image.resize((160, 120)).save(thumb, "JPEG", quality=70)
    exif = Image.Exif()
    exif[0x010F] = "FakeCam"       # Make
    exif[0x0110] = "Model 1"       # Model
    raw_exif = exif.tobytes()
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88, progressive=True, optimize=True, exif=raw_exif)
    data = out.getvalue()
    # Insert an extra APP1-style segment holding a complete JPEG thumbnail.
    payload = b"FakeThumb\x00" + thumb.getvalue()
    segment = b"\xff\xe2" + (len(payload) + 2).to_bytes(2, "big") + payload
    return data[:2] + segment + data[2:]


def main():
    OUT.mkdir(exist_ok=True)
    global PLAIN
    PLAIN = classic_pdf([(b"<< /Type /Catalog /Pages 2 0 R >>", None), *PAGES, page()])
    jpeg, png = noisy_image("JPEG"), noisy_image("PNG")
    phone = phone_style_jpeg()
    files = {
        # Accepted by both.
        "plain.pdf": (classic_pdf([(b"<< /Type /Catalog /Pages 2 0 R >>", None), *PAGES, page()]), True),
        "plain-object-stream.pdf": (objstm_pdf(), True),
        "js-name-in-page-drawing.pdf": (classic_pdf([
            (b"<< /Type /Catalog /Pages 2 0 R >>", None), *PAGES,
            page(b" /Contents 4 0 R"),
            (b"<< /Length 22 >>", b"BT /JS 12 Tf (Hi) Tj ET"),
        ]), True),
        "photo.jpg": (jpeg, True),
        "photo-with-phone-trailer.jpg": (jpeg + b"SEFHfake-phone-metadata" * 4, True),
        "scan.png": (png, True),
        "phone-progressive-with-thumbnail.jpg": (phone, True),
        "wrong-offsets.pdf": (re.sub(rb"(\d{10}) 00000 n", lambda m: b"%010d 00000 n" % (int(m.group(1)) + 7), PLAIN), True),
        # Refused by both.
        "script-on-open.pdf": (classic_pdf([
            (b"<< /Type /Catalog /Pages 2 0 R /OpenAction 4 0 R >>", None), *PAGES, page(),
            (b"<< /S /JavaScript /JS (app.alert\\(1\\)) >>", None),
        ]), False),
        "fillable-xfa-form.pdf": (classic_pdf([
            (b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [] /XFA 4 0 R >> >>", None), *PAGES, page(),
            (b"<< /Length 7 >>", b"<xdp/>"),
        ]), False),
        "launch-action.pdf": (classic_pdf([
            (b"<< /Type /Catalog /Pages 2 0 R /OpenAction << /S /Launch /F (calc.exe) >> >>", None), *PAGES, page(),
        ]), False),
        "xfa-in-object-stream.pdf": (objstm_pdf(b"/AcroForm << /Fields [] /XFA [] >>"), False),
        # Damaged PDFs (2026-12-16): the dashboard's reader refuses these, so
        # the form must too, or the applicant is thanked for an application
        # HR never gets. Wrong offsets are repaired by the reader: accepted.
        "no-pages.pdf": (classic_pdf([
            (b"<< /Type /Catalog /Pages 2 0 R >>", None), (b"<< /Type /Pages /Kids [] /Count 0 >>", None),
        ]), False),
        "cut-off-mid-object.pdf": (PLAIN[:60] + PLAIN[-60:], False),
        "garbage-inside.pdf": (PLAIN[:9] + bytes(len(PLAIN) - 9 - 60) + PLAIN[-60:], False),
        "cut-off-photo.jpg": (jpeg[: len(jpeg) * 6 // 10], False),
        "cut-off-scan.png": (png[: len(png) * 6 // 10], False),
        "cut-off-phone-photo.jpg": (phone[: len(phone) * 9 // 10], False),
    }
    manifest = []
    for name, (content, accepted) in files.items():
        (OUT / name).write_bytes(content)
        mime = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}[name.rsplit(".", 1)[1]]
        manifest.append({"name": name, "mime": mime, "accepted": accepted})
    (OUT / "files.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
