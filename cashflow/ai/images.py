"""Menyiapkan gambar atau PDF untuk dibaca AI: satu file menjadi beberapa JPEG. Semua di memori, tidak ada
yang ditulis ke disk.

Struk panjang dipotong mendatar, bukan dikecilkan utuh: API AI mengecilkan sendiri gambar yang tinggi sampai
tulisannya tidak terbaca. Potongannya bertumpang tindih supaya tidak ada baris yang terbelah di batas."""
from __future__ import annotations

import math
import threading
import warnings
from io import BytesIO

import pypdfium2 as pdfium
from PIL import Image, ImageOps

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_DECODED = 20_000_000   # piksel yang benar-benar dibuka; service dibatasi 512 MB
MAX_PAGES = 3
# 1000x1200 = 1548 token gambar; API Claude mengecilkan gambar yang lebih dari 1568
WIDTH, HEIGHT, OVERLAP = 1000, 1200, 100
MAX_PARTS = 10
MAX_TOTAL = 3 * 1024 * 1024   # base64 +33%; nano-gpt.com menolak permintaan di atas ±4,5 MB
_QUALITIES = (85, 70, 50)
_HEIC = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1", b"avif"}
_LOCK = threading.Lock()  # bot dan web bergantian: pdfium tidak aman dari beberapa thread, dan memorinya terbatas

TOO_BIG_FILE = "File ini lebih dari 10 MB."
NOT_AN_IMAGE = "File ini tidak didukung. Kirim gambar JPG, PNG, WebP, atau PDF."
TOO_LONG = "Gambar ini terlalu panjang. Potong dulu menjadi beberapa gambar, lalu kirim satu per satu."


TOO_BIG = "Ukuran gambar ini terlalu besar. Kirim lewat Telegram sebagai foto, bukan sebagai file."


class Unsupported(Exception):
    """File tidak bisa dibaca; pesannya ditujukan ke pemilik."""


def _count(width: int, height: float) -> int:
    """Berapa potongan yang dihasilkan _split."""
    if width > WIDTH:
        height = height * WIDTH / width
    return max(1, math.ceil((height - OVERLAP) / (HEIGHT - OVERLAP)))


def _upright(im: Image.Image) -> tuple[int, int]:
    turned = False
    if im.format in ("JPEG", "MPO"):   # PNG menaruhnya di akhir file, jadi harus dibuka dulu
        try:
            turned = im.getexif().get(0x0112, 1) >= 5
        except Exception:
            pass   # EXIF rusak: exif_transpose di bawah yang menilai
    return (im.height, im.width) if turned else im.size


def _open_image(data: bytes) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)  # MAX_PIXELS di bawah lebih ketat
            im = Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
    except Image.DecompressionBombError:
        raise Unsupported(TOO_BIG) from None
    except Exception:
        raise Unsupported(NOT_AN_IMAGE) from None
    # Semua batas diperiksa dari kepala file, sebelum pikselnya dibuka di memori.
    if _count(*_upright(im)) > MAX_PARTS:
        raise Unsupported(TOO_LONG)
    if im.width * im.height > MAX_PIXELS:
        raise Unsupported(TOO_BIG)
    if im.format in ("JPEG", "MPO"):
        im.draft(None, (WIDTH * 3 // 2, WIDTH * 3 // 2))   # foto besar langsung dibuka dalam ukuran 1/2, 1/4, atau 1/8
    if im.width * im.height > MAX_DECODED:   # sebagai foto, gambar yang tinggi malah dikecilkan Telegram
        raise Unsupported(TOO_LONG if im.height > 3 * im.width else TOO_BIG)
    try:
        ImageOps.exif_transpose(im, in_place=True)
        if im.mode.startswith("I"):   # hasil scan 16-bit: convert() biasa memotong abu-abu menjadi putih
            im = im.convert("I").point(lambda v: v * (1 / 257)).convert("L")
        if im.has_transparency_data:
            rgba = im if im.mode == "RGBA" else im.convert("RGBA")
            im = Image.new("RGB", rgba.size, "white")
            im.paste(rgba, mask=rgba.getchannel("A"))
        return im if im.mode == "RGB" else im.convert("RGB")
    except Exception:
        raise Unsupported("Gambar ini rusak atau tidak lengkap. Coba kirim ulang.") from None


def _pdf_pages(data: bytes) -> list[Image.Image]:
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise Unsupported("PDF ini memakai password. Kirim screenshot isinya saja.") from None
        raise Unsupported("PDF ini rusak atau tidak bisa dibuka.") from None
    try:
        doc.init_forms()   # tanpa ini isian formulir PDF tidak ikut tergambar
        if not 1 <= len(doc) <= MAX_PAGES:
            raise Unsupported(f"PDF maksimal {MAX_PAGES} halaman.")
        sizes = [page.get_size() for page in doc]
        if any(w <= 0 for w, _ in sizes) or sum(_count(WIDTH, h / w * WIDTH) for w, h in sizes) > MAX_PARTS:
            raise Unsupported(TOO_LONG)
        return [page.render(scale=WIDTH / w).to_pil().convert("RGB") for page, (w, _) in zip(doc, sizes)]
    except pdfium.PdfiumError:
        raise Unsupported("PDF ini rusak atau tidak bisa dibuka.") from None
    finally:
        doc.close()


def _split(im: Image.Image) -> list[Image.Image]:
    if im.width > WIDTH:
        im = im.resize((WIDTH, max(1, round(im.height * WIDTH / im.width))), Image.Resampling.LANCZOS)
    if im.height <= HEIGHT:
        return [im]
    tops = range(0, im.height - OVERLAP, HEIGHT - OVERLAP)
    return [im.crop((0, top, im.width, min(top + HEIGHT, im.height))) for top in tops]


def _jpeg(im: Image.Image, quality: int) -> bytes:
    out = BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


def prepare(data: bytes) -> list[bytes]:
    """Isi file dari pemilik menjadi JPEG siap kirim, berurutan dari atas ke bawah."""
    with _LOCK:
        return _prepare(data)


def _prepare(data: bytes) -> list[bytes]:
    if len(data) > MAX_BYTES:
        raise Unsupported(TOO_BIG_FILE)
    if data[4:8] == b"ftyp" and data[8:12] in _HEIC:
        raise Unsupported("Format HEIC belum didukung. Kirim lewat Telegram sebagai foto, atau pakai screenshot-nya.")
    pages = _pdf_pages(data) if b"%PDF-" in data[:1024] else [_open_image(data)]
    parts = [part for page in pages for part in _split(page)]
    if len(parts) > MAX_PARTS:
        raise Unsupported(TOO_LONG)
    for quality in _QUALITIES:
        out = [_jpeg(part, quality) for part in parts]
        if sum(map(len, out)) <= MAX_TOTAL:
            return out
    raise Unsupported("Gambar ini terlalu besar. Potong bagian struknya saja, lalu kirim ulang.")
