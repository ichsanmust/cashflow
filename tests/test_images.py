from io import BytesIO

import pypdfium2 as pdfium
import pytest
from PIL import Image

from cashflow.ai import images
from cashflow.ai.images import Unsupported, prepare


def encode(im, fmt="JPEG", **kw):
    out = BytesIO()
    im.save(out, fmt, **kw)
    return out.getvalue()


def jpeg(w, h):
    return encode(Image.new("RGB", (w, h), "white"))


def pdf(pages=1, size=(595, 842)):
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(*size)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def locked_pdf():
    """PDF terenkripsi dengan kunci acak, jadi password kosong selalu salah."""
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]>>",
            b"<</Filter/Standard/V 1/R 2/P -4/O<" + b"11" * 32 + b">/U<" + b"22" * 32 + b">>>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj" % i + body + b"endobj\n"
    xref = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    fid = b"<" + b"33" * 16 + b">"
    return out + b"trailer<</Size 5/Root 1 0 R/Encrypt 4 0 R/ID[" + fid + fid + b"]>>\nstartxref\n%d\n%%%%EOF" % xref


def heic_header():
    return b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 50


LONG_PNG = encode(Image.new("L", (500, 20_000)), "PNG")


def sizes(parts):
    out = []
    for p in parts:
        im = Image.open(BytesIO(p))
        assert im.format == "JPEG" and im.mode == "RGB"
        out.append(im.size)
    return out


def test_small_image_is_one_part_and_not_enlarged():
    assert sizes(prepare(jpeg(300, 400))) == [(300, 400)]


def test_wide_image_is_scaled_down():
    assert sizes(prepare(jpeg(3000, 1500))) == [(1000, 500)]


def test_long_receipt_keeps_width():
    # tinggi 6000: potongan 1200 dengan tumpang tindih 100
    assert sizes(prepare(jpeg(900, 6000))) == [(900, 1200)] * 5 + [(900, 500)]


def test_parts_overlap_so_no_line_is_lost():
    im = Image.new("RGB", (400, 1600), "white")
    im.paste("black", (0, 1150, 400, 1190))   # baris teks tepat sebelum batas potongan pertama
    first, second = (Image.open(BytesIO(p)).convert("L") for p in prepare(encode(im)))
    assert first.getpixel((200, 1170)) < 50 and second.getpixel((200, 70)) < 50


@pytest.mark.parametrize("fmt", ["PNG", "WEBP", "JPEG"])
def test_formats(fmt):
    assert sizes(prepare(encode(Image.new("RGB", (50, 60)), fmt))) == [(50, 60)]


def test_transparent_becomes_white():
    part = prepare(encode(Image.new("RGBA", (50, 50), (0, 0, 0, 0)), "PNG"))[0]
    assert min(Image.open(BytesIO(part)).getpixel((25, 25))) > 245


def test_exif_rotation_applied():
    exif = Image.Exif()
    exif[0x0112] = 6
    assert sizes(prepare(encode(Image.new("RGB", (100, 40)), exif=exif))) == [(40, 100)]


def test_pdf_pages():
    out = sizes(prepare(pdf(3)))
    assert len(out) == 6 and all(w == 1000 for w, _ in out)   # A4 selebar 1000 px butuh dua potongan


def test_pdf_with_text_before_the_header():
    assert len(prepare(b"\n" + pdf())) == 2


def test_filled_pdf_form_is_visible():
    """Slip gaji bisa berupa formulir PDF: angkanya ada di isian, bukan di halamannya."""
    objs = [b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R]>>>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]/Annots[4 0 R]>>",
            b"<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/V(1)/F 4/Rect[20 20 80 80]/P 3 0 R/AP<</N 5 0 R>>>>",
            b"<</Type/XObject/Subtype/Form/BBox[0 0 60 60]/Length 17>>stream\n0 g 0 0 60 60 re f\nendstream"]
    objs[4] = objs[4].replace(b"/Length 17", b"/Length 19")
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj" % i + body + b"endobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref
    assert max(Image.open(BytesIO(prepare(out)[0])).getpixel((500, 500))) < 100


def test_big_photo_is_decoded_small(monkeypatch):
    """Foto 48 MP yang didekode utuh menghabiskan batas memori service."""
    seen, transpose = [], images.ImageOps.exif_transpose

    def spy(im, **kw):
        seen.append(im.size)
        return transpose(im, **kw)
    monkeypatch.setattr(images.ImageOps, "exif_transpose", spy)
    exif = Image.Exif()
    exif[0x0112] = 6
    parts = prepare(encode(Image.new("RGB", (8000, 6000), "white"), exif=exif))
    assert seen == [(2000, 1500)] and sizes(parts)[0][0] == 1000 and len(parts) == 2


def test_too_long_is_known_before_decoding(monkeypatch):
    monkeypatch.setattr(Image.Image, "load", lambda self: pytest.fail("didekode"))
    with pytest.raises(Unsupported, match="panjang"):
        prepare(LONG_PNG)


def test_long_pdf_is_refused_before_drawing(monkeypatch):
    monkeypatch.setattr(pdfium.PdfPage, "render", lambda *a, **kw: pytest.fail("digambar"))
    with pytest.raises(Unsupported, match="panjang"):
        prepare(pdf(3, (100, 600)))


def test_16_bit_scan_keeps_its_greys():
    part = prepare(encode(Image.new("I;16", (50, 50), 40_000), "PNG"))[0]
    assert 145 < Image.open(BytesIO(part)).getpixel((25, 25))[0] < 165


def test_total_size_is_capped():
    noise = Image.effect_noise((1000, 8000), 200).convert("RGB")
    try:
        assert sum(map(len, prepare(encode(noise, quality=80)))) <= images.MAX_TOTAL
    except Unsupported as e:
        assert "besar" in str(e)


@pytest.mark.parametrize("data,word", [
    (b"bukan gambar", "JPG"), (b"", "JPG"), (heic_header(), "HEIC"), (locked_pdf(), "password"),
    (pdf(4), "3 halaman"), (b"%PDF-1.4 rusak", "rusak"), (jpeg(200, 200)[:-300], "rusak"),
    (jpeg(500, 20000), "panjang"), (b"\xff\xd8\xff" + b"x" * (10 * 1024 * 1024), "10 MB"),
    (encode(Image.new("1", (10_000, 6_000)), "PNG"), "besar"),
    (encode(Image.new("1", (6_000, 4_000)), "PNG"), "sebagai foto"),
    (encode(Image.new("1", (1_440, 15_900)), "PNG"), "Potong")],
    ids=["teks", "kosong", "heic", "pdf-password", "pdf-4", "pdf-rusak", "jpg-rusak", "panjang", "10mb", "piksel", "png-besar", "png-tinggi"])
def test_unsupported(data, word):
    with pytest.raises(Unsupported, match=word):
        prepare(data)
