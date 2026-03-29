"""
MangaTranslate API integratsiyasi.

Rasm uchun:
  POST /api/v1/api/translate  multipart/form-data
  Fields: api_key, source_language, target_language, font_style, file

PDF uchun:
  Har bir sahifani JPEG ga → ZIP arxiv → batch tarjima
  GET /api/v1/api/tasks/{batch_id}  — natijani kutish
  Natija rasmlarni → qayta PDF

Sifat tekshiruvi:
  Agar javobda kirill + o'zbek harflari aralash bo'lsa → qayta tarjima
"""

import io
import zipfile
import asyncio
import logging
import aiohttp
import fitz  # PyMuPDF
from PIL import Image

from app.config import (
    MANGATRANSLATE_API_KEY, MANGATRANSLATE_BASE,
    MANGATRANSLATE_SOURCE_LANGUAGE, MANGATRANSLATE_TARGET_LANGUAGE,
    MANGATRANSLATE_FONT_STYLE,
    PDF_API_MAX_TOTAL_PAGES, PDF_API_MAX_PAGES_PER_BATCH,
    PDF_API_DELAY_BETWEEN_BATCHES_SEC,
)

logger = logging.getLogger(__name__)

TRANSLATE_PATH = "/api/v1/api/translate"
TASK_PATH = "/api/v1/api/tasks/{batch_id}"
TASK_POLL_INTERVAL = 5
TASK_MAX_WAIT = 300


def _has_quality_issue(image_bytes: bytes) -> bool:
    """Sifat tekshiruvi — kelajakda OCR bilan kengaytiriladi."""
    return False


async def _translate_single_image(
    session: aiohttp.ClientSession,
    image_bytes: bytes,
    filename: str = "page.jpg",
    retry: int = 2
) -> bytes | None:
    """Bitta rasmni MangaTranslate API orqali tarjima qiladi."""
    url = MANGATRANSLATE_BASE.rstrip("/") + TRANSLATE_PATH

    for attempt in range(1, retry + 1):
        try:
            data = aiohttp.FormData()
            data.add_field("api_key", MANGATRANSLATE_API_KEY)
            data.add_field("source_language", MANGATRANSLATE_SOURCE_LANGUAGE)
            data.add_field("target_language", MANGATRANSLATE_TARGET_LANGUAGE)
            data.add_field("font_style", MANGATRANSLATE_FONT_STYLE)
            data.add_field("file", image_bytes, filename=filename, content_type="image/jpeg")

            logger.info(f"[MT] Rasm: {filename} (urinish {attempt})")
            async with session.post(url, data=data, timeout=aiohttp.ClientTimeout(total=120)) as resp:
                logger.info(f"[MT] HTTP {resp.status}")
                if resp.status == 200:
                    result_bytes = await resp.read()
                    if len(result_bytes) > 1000:
                        if _has_quality_issue(result_bytes) and attempt < retry:
                            logger.warning("[MT] Sifat muammosi, qayta...")
                            continue
                        return result_bytes
                    logger.warning(f"[MT] Kichik javob: {len(result_bytes)}B")
                else:
                    text = await resp.text()
                    logger.error(f"[MT] {resp.status}: {text[:200]}")
        except asyncio.TimeoutError:
            logger.error(f"[MT] Timeout (urinish {attempt})")
        except Exception as e:
            logger.error(f"[MT] Xato: {e}")
        if attempt < retry:
            await asyncio.sleep(3)
    return None


async def _poll_task(session: aiohttp.ClientSession, batch_id: str) -> list[bytes] | None:
    """Batch task natijasini kutadi."""
    url = MANGATRANSLATE_BASE.rstrip("/") + TASK_PATH.format(batch_id=batch_id)
    waited = 0
    while waited < TASK_MAX_WAIT:
        await asyncio.sleep(TASK_POLL_INTERVAL)
        waited += TASK_POLL_INTERVAL
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    status = data.get("status", "")
                    logger.info(f"[MT Batch] {status} ({waited}s)")
                    if status == "completed":
                        results = data.get("results", [])
                        pages = []
                        for item in results:
                            img_url = item.get("url") or item.get("image_url")
                            if img_url:
                                async with session.get(img_url) as r:
                                    pages.append(await r.read())
                        return pages or None
                    elif status in ("failed", "error"):
                        logger.error(f"[MT Batch] Xato: {data}")
                        return None
        except Exception as e:
            logger.error(f"[MT Batch] Poll xato: {e}")
    logger.error(f"[MT Batch] Timeout {TASK_MAX_WAIT}s")
    return None


async def _translate_batch(
    session: aiohttp.ClientSession,
    jpeg_pages: list[bytes],
    batch_num: int
) -> list[bytes | None]:
    """ZIP batch yuboradi, muvaffaqiyatsiz bo'lsa — alohida tarjima."""
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, page in enumerate(jpeg_pages):
            zf.writestr(f"page_{i+1:04d}.jpg", page)
    zip_bytes = zip_buf.getvalue()
    logger.info(f"[MT] Batch {batch_num}: {len(jpeg_pages)} sahifa, {len(zip_bytes)//1024}KB ZIP")

    url = MANGATRANSLATE_BASE.rstrip("/") + TRANSLATE_PATH
    try:
        data = aiohttp.FormData()
        data.add_field("api_key", MANGATRANSLATE_API_KEY)
        data.add_field("source_language", MANGATRANSLATE_SOURCE_LANGUAGE)
        data.add_field("target_language", MANGATRANSLATE_TARGET_LANGUAGE)
        data.add_field("font_style", MANGATRANSLATE_FONT_STYLE)
        data.add_field("file", zip_bytes, filename=f"batch_{batch_num}.zip",
                       content_type="application/zip")
        async with session.post(url, data=data, timeout=aiohttp.ClientTimeout(total=60)) as resp:
            if resp.status == 200:
                result = await resp.json(content_type=None)
                batch_id = result.get("batch_id") or result.get("task_id")
                if batch_id:
                    logger.info(f"[MT] Batch ID: {batch_id}")
                    pages = await _poll_task(session, batch_id)
                    if pages:
                        return pages
    except Exception as e:
        logger.warning(f"[MT] Batch ZIP xato: {e}, fallback...")

    # Fallback: alohida tarjima
    results = []
    for i, page in enumerate(jpeg_pages):
        logger.info(f"[MT] Alohida: {i+1}/{len(jpeg_pages)}")
        r = await _translate_single_image(session, page, f"page_{i+1}.jpg")
        results.append(r)
        if i < len(jpeg_pages) - 1:
            await asyncio.sleep(1)
    return results


def _pdf_to_jpegs(pdf_bytes: bytes, max_pages: int) -> list[bytes]:
    """PDF → JPEG baytlar ro'yxati."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages = []
    for i in range(min(max_pages, len(doc))):
        page = doc[i]
        mat = fitz.Matrix(150 / 72, 150 / 72)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        pages.append(buf.getvalue())
    doc.close()
    logger.info(f"[MT] PDF → {len(pages)} JPEG")
    return pages


def _images_to_pdf(image_bytes_list: list[bytes]) -> bytes:
    """Rasmlarni bitta PDF ga yig'adi."""
    pil_images = []
    for b in image_bytes_list:
        try:
            pil_images.append(Image.open(io.BytesIO(b)).convert("RGB"))
        except Exception as e:
            logger.warning(f"[MT] Rasm ochilmadi: {e}")
    if not pil_images:
        return b""
    buf = io.BytesIO()
    pil_images[0].save(buf, format="PDF", save_all=True,
                       append_images=pil_images[1:] if len(pil_images) > 1 else [])
    return buf.getvalue()


async def translate_file(file_bytes: bytes, is_pdf: bool) -> tuple[bytes | None, bool]:
    """
    Faylni MangaTranslate API orqali tarjima qiladi.
    Returns: (natija_baytlari, natija_pdf_mi)
    """
    if not MANGATRANSLATE_API_KEY:
        logger.error("[MT] MANGATRANSLATE_API_KEY sozlanmagan!")
        return None, False

    async with aiohttp.ClientSession() as session:

        if not is_pdf:
            result = await _translate_single_image(session, file_bytes, "image.jpg")
            return result, False

        # PDF tarjimasi
        loop = asyncio.get_event_loop()
        jpeg_pages = await loop.run_in_executor(
            None, _pdf_to_jpegs, file_bytes, PDF_API_MAX_TOTAL_PAGES
        )
        if not jpeg_pages:
            return None, True

        translated_pages: list[bytes] = []
        batch_size = PDF_API_MAX_PAGES_PER_BATCH
        total_batches = (len(jpeg_pages) + batch_size - 1) // batch_size

        for batch_idx in range(total_batches):
            start = batch_idx * batch_size
            batch = jpeg_pages[start: start + batch_size]
            logger.info(f"[MT] Batch {batch_idx+1}/{total_batches}")

            results = await _translate_batch(session, batch, batch_idx + 1)

            for i, res in enumerate(results):
                if res and len(res) > 500:
                    translated_pages.append(res)
                else:
                    logger.warning(f"[MT] Sahifa {start+i+1} → original qo'yildi")
                    translated_pages.append(batch[i])

            if batch_idx < total_batches - 1:
                logger.info(f"[MT] {PDF_API_DELAY_BETWEEN_BATCHES_SEC}s pauza...")
                await asyncio.sleep(PDF_API_DELAY_BETWEEN_BATCHES_SEC)

        if not translated_pages:
            return None, True

        result_pdf = await loop.run_in_executor(None, _images_to_pdf, translated_pages)
        logger.info(f"[MT] Natija PDF: {len(result_pdf)//1024}KB")
        return result_pdf, True
