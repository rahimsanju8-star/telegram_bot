"""
vision_handler.py
=================
PDF → rasm → OCR API → bob raqami aniqlash.

Strategiya: 4 sahifa × 4 urinish = jami 16 sahifa skanlanadi.
  Urinish 1: sahifa 1–4
  Urinish 2: sahifa 5–8
  Urinish 3: sahifa 9–12
  Urinish 4: sahifa 13–16
"""

import io
import base64
import asyncio
import logging
import aiohttp
from PIL import Image
import fitz  # PyMuPDF

from app.config import OCR_API_URL, OCR_API_KEY
from app.chapter_detection import detect_chapter_number

logger = logging.getLogger(__name__)

DPI = 150
MAX_IMG_WIDTH = 1200

# 4 sahifa × 4 urinish
SCAN_RANGES = [(0, 4), (4, 8), (8, 12), (12, 16)]


def _pdf_pages_to_images(pdf_bytes: bytes, start: int, end: int) -> list[Image.Image]:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    for i in range(start, min(end, len(doc))):
        page = doc[i]
        mat = fitz.Matrix(DPI / 72, DPI / 72)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    return images


def _build_vertical_image(images: list[Image.Image]) -> bytes | None:
    """Rasmlarni vertikal birlashtiradi — OCR uchun grid dan afzal."""
    if not images:
        return None
    target_w = min(MAX_IMG_WIDTH, images[0].width)
    resized = []
    for img in images:
        scale = target_w / img.width
        new_h = int(img.height * scale)
        resized.append(img.resize((target_w, new_h), Image.LANCZOS))
    total_h = sum(img.height for img in resized)
    combined = Image.new("RGB", (target_w, total_h), color=(255, 255, 255))
    y = 0
    for img in resized:
        combined.paste(img, (0, y))
        y += img.height
    buf = io.BytesIO()
    combined.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


async def _call_ocr_api(image_bytes: bytes) -> str | None:
    """
    imagetotext.info API ga multipart/form-data yuboradi.
    Response: {"error": false, "result": "matn..."}
    """
    if not OCR_API_URL or not OCR_API_KEY:
        logger.warning("[OCR] OCR_API_URL yoki OCR_API_KEY sozlanmagan")
        return None

    b64_str = base64.b64encode(image_bytes).decode("utf-8")
    data_uri = f"data:image/jpeg;base64,{b64_str}"
    headers = {"Authorization": f"Bearer {OCR_API_KEY}"}

    try:
        async with aiohttp.ClientSession() as session:
            form = aiohttp.FormData()
            form.add_field("base64", data_uri)
            async with session.post(
                OCR_API_URL, data=form, headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                logger.info(f"[OCR] HTTP {resp.status}")
                raw = await resp.text()
                logger.info(f"[OCR] Response: {raw[:200]!r}")

                if resp.status == 429:
                    logger.error("[OCR] Rate limit!")
                    return None
                if resp.status != 200:
                    logger.error(f"[OCR] HTTP {resp.status}: {raw[:200]}")
                    return None

                import json as _json
                try:
                    result = _json.loads(raw)
                except _json.JSONDecodeError:
                    return raw.strip() if raw.strip() else None

                if isinstance(result, dict):
                    error_val = result.get("error")
                    if error_val is False or error_val == 0 or error_val is None:
                        text = result.get("result") or result.get("text") or ""
                        return text if text else None
                    else:
                        logger.error(f"[OCR] API xato: {result.get('message', '?')}")
                        return None

                if isinstance(result, list) and result:
                    item = result[0]
                    if isinstance(item, dict):
                        return item.get("text") or item.get("ParsedText") or item.get("result") or ""

    except asyncio.TimeoutError:
        logger.error("[OCR] Timeout (60s)!")
    except aiohttp.ClientError as e:
        logger.error(f"[OCR] Network: {e}")
    except Exception as e:
        logger.error(f"[OCR] Xato: {e}", exc_info=True)
    return None


async def detect_chapter_from_pdf(pdf_bytes: bytes) -> float | None:
    """
    PDF dan bob raqamini aniqlaydi.
    4 sahifa × 4 urinish = jami 16 sahifa.
    """
    loop = asyncio.get_event_loop()

    for attempt, (start, end) in enumerate(SCAN_RANGES, 1):
        label = f"sahifa {start+1}–{end}"
        logger.info(f"[OCR] Urinish {attempt}/4 — {label}")

        images = await loop.run_in_executor(
            None, _pdf_pages_to_images, pdf_bytes, start, end
        )
        if not images:
            logger.info(f"[OCR] {label}: sahifa yo'q, o'tkazildi")
            continue

        img_bytes = await loop.run_in_executor(None, _build_vertical_image, images)
        if not img_bytes:
            continue

        logger.info(f"[OCR] {label}: {len(images)} sahifa, {len(img_bytes)//1024}KB")

        text = await _call_ocr_api(img_bytes)
        if text:
            logger.info(f"[OCR] Matn: {text[:100]!r}")
            num = detect_chapter_number(text)
            if num is not None:
                logger.info(f"[OCR] ✅ Bob: {num}")
                return num
            logger.info("[OCR] Raqam aniqlanmadi, keyingi urinish...")
        else:
            logger.info("[OCR] API bo'sh javob qaytardi")

    logger.info("[OCR] 4 urinish tugadi — aniqlanmadi")
    return None
