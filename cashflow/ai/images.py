"""Menyiapkan gambar atau PDF untuk dibaca AI: satu file menjadi beberapa JPEG. Semua di memori, tidak ada
yang ditulis ke disk.

Struk panjang dipotong mendatar, bukan dikecilkan utuh: API AI mengecilkan sendiri gambar yang tinggi sampai
tulisannya tidak terbaca. Potongannya bertumpang tindih supaya tidak ada baris yang terbelah di batas."""
from __future__ import annotations

import threading
import warnings
from io import BytesIO

import pypdfium2 as pdfium
from PIL import Image, ImageOps

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_PAGES = 3
# 1000x1200 = 1548 token gambar; API Claude mengecilkan gambar yang lebih dari 1568
WIDTH, HEIGHT, OVERLAP = 1000, 1200, 100
MAX_PARTS = 10
MAX_TOTAL = 3 * 1024 * 1024   # base64 +33%; nano-gpt.com menolak permintaan di atas ±4,5 MB
_QUALITIES = (85, 70, 50)
_HEIC = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1", b"avif"}
_PDF_LOCK = threading.Lock()  # pdfium tidak aman dipakai dari beberapa thread sekaligus

TOO_BIG_FILE = "File ini lebih dari 10 MB."
NOT_AN_IMAGE = "File ini tidak didukung. Kirim gambar JPG, PNG, WebP, atau PDF."
TOO_LONG = "Gambar ini terlalu panjang. Potong dulu menjadi beberapa gambar, lalu kirim satu per satu."


class Unsupported(Exception):
    """File tidak bisa dibaca; pesannya ditujukan ke pemilik."""


def _open_image(data: bytes) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)  # MAX_PIXELS di bawah lebih ketat
            im = Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
    except Image.DecompressionBombError:
        raise Unsupported("Ukuran gambar ini terlalu besar.") from None
    except Exception:
        raise Unsupported(NOT_AN_IMAGE) from None
    if im.width * im.height > MAX_PIXELS:
        raise Unsupported("Ukuran gambar ini terlalu besar.")
    try:
        im = ImageOps.exif_transpose(im)
        if im.mode.startswith("I"):   # hasil scan 16-bit: convert() biasa memotong abu-abu menjadi putih
            im = im.convert("I").point(lambda v: v * (1 / 257)).convert("L")
        if im.has_transparency_data:
            rgba = im.convert("RGBA")
            im = Image.new("RGB", rgba.size, "white")
            im.paste(rgba, mask=rgba.getchannel("A"))
        return im.convert("RGB")
    except Exception:
        raise Unsupported("Gambar ini rusak atau tidak lengkap. Coba kirim ulang.") from None


def _pdf_pages(data: bytes) -> list[Image.Image]:
    with _PDF_LOCK:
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
            out = []
            for page in doc:
                w, h = page.get_size()
                if w <= 0 or h / w * WIDTH > MAX_PARTS * HEIGHT:
                    raise Unsupported(TOO_LONG)
                out.append(page.render(scale=WIDTH / w).to_pil().convert("RGB"))
            return out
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
    if len(data) > MAX_BYTES:
        raise Unsupported(TOO_BIG_FILE)
    if data[4:8] == b"ftyp" and data[8:12] in _HEIC:
        raise Unsupported("Format HEIC belum didukung. Di Telegram, kirim sebagai foto, bukan sebagai file.")
    pages = _pdf_pages(data) if b"%PDF-" in data[:1024] else [_open_image(data)]
    parts = [part for page in pages for part in _split(page)]
    if len(parts) > MAX_PARTS:
        raise Unsupported(TOO_LONG)
    for quality in _QUALITIES:
        out = [_jpeg(part, quality) for part in parts]
        if sum(map(len, out)) <= MAX_TOTAL:
            return out
    raise Unsupported("Gambar ini terlalu besar. Potong bagian struknya saja, lalu kirim ulang.")
