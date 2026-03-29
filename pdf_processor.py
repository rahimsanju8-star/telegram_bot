"""
pdf_processor.py
================
PDF fayllardan bob raqamini aniqlash, saralash va hisobot berish moduli.

Faqat PDF mazmuniga qaraydi — fayl nomlari HECH QACHON ishlatilmaydi.

Integratsiya:
    from app.pdf_processor import PdfProcessor

    processor = PdfProcessor()
    result = await processor.process_batch(files)
    # result.detected   → {chapter_num: file_id, ...}
    # result.unknown    → [{"file_id": ..., "index": ...}, ...]
    # result.sorted     → [(1, file_id), (2, file_id), ...]
    # result.report     → str (admin uchun matn)
"""

from __future__ import annotations

import io
import re
import math
import base64
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import aiohttp
import fitz          # PyMuPDF
from PIL import Image

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════════════════════
# SOZLAMALAR
# ══════════════════════════════════════════════════════════════════════════════

# OCR uchun rasmga aylantirish sifati
PDF_RENDER_DPI = 200

# Grid rasmi maksimal kengligi (px)
GRID_MAX_WIDTH = 2400

# Har urinishda qancha sahifa olinadi — 4 sahifa × 4 urinish = 16 sahifa
SCAN_RANGES: list[tuple[int, int]] = [
    (0,  4),   # 1–4  sahifa
    (4,  8),   # 5–8  sahifa
    (8,  12),  # 9–12 sahifa
    (12, 16),  # 13–16 sahifa
]

# OCR so'rovi uchun timeout (sekund)
OCR_TIMEOUT = 45

# Bob raqami chegarasi
CHAPTER_MIN = 1
CHAPTER_MAX = 2000

# ══════════════════════════════════════════════════════════════════════════════
# REGEX PATTERN LER
# ══════════════════════════════════════════════════════════════════════════════

# Bob raqamini aniqlash uchun kalit so'zlar — barcha tillar (chapter_detection.py bilan bir xil)
_KEYWORDS = [
    # O'zbek
    r"bob", r"bob\.?",
    r"bop", r"bop\.?",
    r"bab", r"bab\.?",
    r"bap", r"bap\.?",
    r"qism",
    # Ingliz
    r"chapter", r"ch\.?",
    r"episode", r"ep\.?",
    r"vol\.?", r"volume",
    r"part",
    # Rus
    r"глава", r"гл\.?",
    r"часть", r"ч\.?",
    # Koreys/Yapon/Xitoy
    r"화", r"제",
    r"話", r"章", r"话", r"第",
]

# Yolg'on musbat (false positive) filtrlar — bu raqamlar bob emas
_FALSE_POSITIVE_PATTERNS = [
    r"\d+\s*yosh",       # yosh (18 yosh)
    r"\d+\s*kun",        # kun (3 kun)
    r"\d+\s*yil",        # yil (2024 yil)
    r"\d+\s*metr",       # metr
    r"\d+\s*km",         # km
    r"\d+\s*%",          # foiz
    r"\d+\s*won",        # valyuta
    r"\d+\s*yen",        # valyuta
    r"\d{4}",            # 4 xonali raqam (yillar: 2024, 1999...)
    r"\$\d+",            # dollar
]

# Asosiy pattern: "Chapter 12", "Ch.5", "Episode 90", "Bob 3"
CHAPTER_KEYWORD_RE = re.compile(
    r"(?:" + "|".join(_KEYWORDS) + r")\s*[.\-:]?\s*(\d{1,4}(?:\.\d{1,2})?)",
    re.IGNORECASE | re.UNICODE,
)

# Yolg'on musbatlarni o'chirish
FALSE_POSITIVE_RE = re.compile(
    "|".join(_FALSE_POSITIVE_PATTERNS),
    re.IGNORECASE,
)

# Izolyatsiyalangan raqam: "90" (boshqa so'z yoki raqam bilan tutashmagan)
ISOLATED_NUM_RE = re.compile(r"(?<!\d)(\d{1,4})(?!\d)")

# HTML teglarni tozalash
HTML_TAG_RE = re.compile(r"<[^>]+>")


# ══════════════════════════════════════════════════════════════════════════════
# MA'LUMOT TUZILMALARI
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class ProcessedFile:
    """Bitta PDF fayl natijasi."""
    index: int              # Yuklash tartib raqami (0-dan)
    file_id: str            # Telegram file_id
    filename: str           # Asl fayl nomi (faqat log uchun)
    chapter: float | None   # Aniqlangan bob raqami (None = aniqlanmadi)
    ocr_attempts: int = 0   # Necha marta OCR chaqirildi
    ocr_text_sample: str = ""  # Birinchi OCR matnidan namuna (debug)


@dataclass
class BatchResult:
    """
    Barcha fayllar batch natijasi.
    Admin handleriga qaytariladi.
    """
    total: int
    detected: dict[float, ProcessedFile] = field(default_factory=dict)
    # {chapter_number: ProcessedFile}

    unknown: list[ProcessedFile] = field(default_factory=list)
    # Aniqlanmaganlar

    duplicates: list[tuple[float, ProcessedFile, ProcessedFile]] = field(default_factory=list)
    # [(chapter_num, birinchi, ikkinchi), ...] — bir xil raqam ikki faylda

    @property
    def sorted_chapters(self) -> list[tuple[float, str]]:
        """
        Bob raqami bo'yicha saralangan ro'yxat.
        Returns: [(chapter_num, file_id), ...]
        """
        return sorted(self.detected.items(), key=lambda x: x[0])

    @property
    def detected_count(self) -> int:
        return len(self.detected)

    @property
    def unknown_count(self) -> int:
        return len(self.unknown)

    def missing_in_range(self) -> list[int]:
        """
        Aniqlangan boblar orasidagi bo'shliqlarni topadi.
        Misol: [1,2,4,5] → [3] yo'q
        """
        if not self.detected:
            return []
        nums = sorted(int(n) for n in self.detected.keys())
        if not nums:
            return []
        full_range = set(range(nums[0], nums[-1] + 1))
        missing = sorted(full_range - set(nums))
        return missing

    def admin_report(self) -> str:
        """
        Admin uchun to'liq hisobot matni.
        Telegram HTML formatida.
        """
        lines = [
            f"📊 <b>Batch natijasi</b>\n",
            f"📁 Jami yuklangan: <b>{self.total}</b>",
            f"✅ Aniqlandi: <b>{self.detected_count}</b>",
            f"❓ Aniqlanmadi: <b>{self.unknown_count}</b>",
        ]

        if self.duplicates:
            dup_nums = ", ".join(str(int(n)) for n, _, _ in self.duplicates)
            lines.append(f"⚠️ Takroriy boblar: <b>{dup_nums}</b>")

        if self.detected:
            sorted_nums = [int(n) if n == int(n) else n for n, _ in self.sorted_chapters]
            nums_str = ", ".join(str(n) for n in sorted_nums[:20])
            if len(sorted_nums) > 20:
                nums_str += f" ... (jami {len(sorted_nums)})"
            lines.append(f"\n📖 Aniqlangan boblar:\n<code>{nums_str}</code>")

        missing = self.missing_in_range()
        if missing:
            miss_str = ", ".join(str(n) for n in missing[:20])
            if len(missing) > 20:
                miss_str += f"..."
            lines.append(f"\n⛔ Yo'q boblar: <code>{miss_str}</code>")

        if self.unknown:
            lines.append(f"\n❓ <b>Qo'lda kiritish kerak ({self.unknown_count} ta):</b>")
            for pf in self.unknown:
                lines.append(f"  • {pf.filename or f'fayl #{pf.index + 1}'}")

        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# PDF → RASM
# ══════════════════════════════════════════════════════════════════════════════

def _render_pdf_pages(pdf_bytes: bytes, start: int, end: int) -> list[Image.Image]:
    """
    PDF ning [start, end) sahifalarini PIL Image ga aylantiradi.
    DPI=200, RGB.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images: list[Image.Image] = []
    page_count = len(doc)
    for i in range(start, min(end, page_count)):
        page = doc[i]
        mat = fitz.Matrix(PDF_RENDER_DPI / 72, PDF_RENDER_DPI / 72)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    return images


def _build_grid_image(images: list[Image.Image]) -> bytes | None:
    """
    Bir nechta rasmni bitta grid JPEG ga birlashtiradi.
    Maksimal kenglik: GRID_MAX_WIDTH px.
    Nisbat saqlanadi.
    """
    if not images:
        return None

    cols = math.ceil(math.sqrt(len(images)))
    rows = math.ceil(len(images) / cols)

    # Barcha rasmlarni bir xil o'lchamga keltirish uchun birinchisiga qarab
    ref_w = images[0].width
    ref_h = images[0].height

    cell_w = GRID_MAX_WIDTH // cols
    scale = cell_w / ref_w
    cell_h = int(ref_h * scale)

    grid = Image.new("RGB", (cols * cell_w, rows * cell_h), color=(255, 255, 255))
    for idx, img in enumerate(images):
        row, col = divmod(idx, cols)
        resized = img.resize((cell_w, cell_h), Image.LANCZOS)
        grid.paste(resized, (col * cell_w, row * cell_h))

    buf = io.BytesIO()
    grid.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


# ══════════════════════════════════════════════════════════════════════════════
# OCR API
# ══════════════════════════════════════════════════════════════════════════════

async def _ocr_request(
    session: aiohttp.ClientSession,
    image_bytes: bytes,
    api_url: str,
    api_key: str,
) -> str | None:
    """
    imagetotext.info API ga rasm yuboradi, matn qaytaradi.

    Request format:
        POST /api/imageToText
        Content-Type: application/json
        {
            "apiKey": "...",
            "language": "eng",
            "base64Image": "data:image/jpeg;base64,...",
            "isOverlayRequired": false
        }

    Response format:
        {"status": "success", "text": "Chapter 12\\n..."}
        yoki OCR.space:
        {"ParsedResults": [{"ParsedText": "..."}]}
    """
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    payload = {
        "base64": f"data:image/jpeg;base64,{b64}",
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with session.post(
            api_url,
            json=payload,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=OCR_TIMEOUT),
        ) as resp:
            raw = await resp.text()
            logger.debug(f"[OCR] HTTP {resp.status} | preview: {raw[:200]!r}")

            if resp.status != 200:
                logger.error(f"[OCR] HTTP {resp.status}: {raw[:300]}")
                return None

            # JSON parse
            try:
                import json as _json
                data = _json.loads(raw)
            except Exception as e:
                logger.error(f"[OCR] JSON parse xato: {e} | raw: {raw[:200]}")
                return None

            # imagetotext.info format
            if isinstance(data, dict):
                if data.get("error") == False:
                    return data.get("result", "")
                else:
                    logger.error(f"[OCR] API error: {data.get('message', 'Unknown error')}")
                    return None

            # Array format
            if isinstance(data, list) and data:
                item = data[0]
                if isinstance(item, dict):
                    return item.get("text") or item.get("ParsedText") or ""

    except asyncio.TimeoutError:
        logger.error("[OCR] Timeout!")
    except aiohttp.ClientError as e:
        logger.error(f"[OCR] Network xato: {e}")
    except Exception as e:
        logger.error(f"[OCR] Kutilmagan xato: {e}")

    return None


# ══════════════════════════════════════════════════════════════════════════════
# BOB RAQAMI ANIQLASH (matndan)
# ══════════════════════════════════════════════════════════════════════════════

def extract_chapter_from_text(raw_text: str) -> float | None:
    """
    OCR matni (raw) dan bob raqamini chiqaradi.
    Fayl nomi HECH QACHON bu funksiyaga kirmaydi.

    Algoritm (prioritetlar bo'yicha):
      1. HTML teglarni tozalash
      2. Yolg'on musbatlarni (yosh, yil, %) o'chirish
      3. Kalit so'z + raqam pattern: "Chapter 12", "Bob 5"
      4. Dastlabki 2 satrda izolyatsiyalangan raqam (sarlavha hududi)
      5. Dastlabki 6 satrda izolyatsiyalangan raqam

    Returns: float yoki None
    """
    if not raw_text or not raw_text.strip():
        return None

    # 1. HTML tozalash
    clean = HTML_TAG_RE.sub(" ", raw_text)

    # 2. Yolg'on musbatlarni o'chirish
    clean = FALSE_POSITIVE_RE.sub(" ", clean)

    # Satrlar ro'yxati
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    full_text = "\n".join(lines)

    # 3. Kalit so'z + raqam (eng ishonchli)
    match = CHAPTER_KEYWORD_RE.search(full_text)
    if match:
        try:
            val = float(match.group(1))
            if CHAPTER_MIN <= val <= CHAPTER_MAX:
                logger.debug(f"[detect] Kalit so'zdan: {val!r} (match: {match.group()!r})")
                return val
        except ValueError:
            pass

    # 4. Dastlabki 2 satr — sarlavha hududi (eng ko'p chapter nomi shu yerda)
    for line in lines[:2]:
        nums = ISOLATED_NUM_RE.findall(line)
        for n in nums:
            try:
                val = float(n)
                if CHAPTER_MIN <= val <= CHAPTER_MAX:
                    logger.debug(f"[detect] Sarlavha satridan: {val!r}")
                    return val
            except ValueError:
                pass

    # 5. Dastlabki 6 satr
    for line in lines[:6]:
        nums = ISOLATED_NUM_RE.findall(line)
        for n in nums:
            try:
                val = float(n)
                if CHAPTER_MIN <= val <= CHAPTER_MAX:
                    logger.debug(f"[detect] Birinchi 6 satrdan: {val!r}")
                    return val
            except ValueError:
                pass

    return None


# ══════════════════════════════════════════════════════════════════════════════
# ASOSIY PROCESSOR SINFI
# ══════════════════════════════════════════════════════════════════════════════

class PdfProcessor:
    """
    PDF fayllardan bob raqamini aniqlash, saralash va hisobot berish.

    Ishlatish:
        processor = PdfProcessor(ocr_url="...", ocr_key="...")
        result: BatchResult = await processor.process_batch(files, bot)

    files = [
        {"file_id": "...", "filename": "abc.pdf"},  # fayl nomi faqat log uchun
        ...
    ]
    """

    def __init__(self, ocr_url: str = "", ocr_key: str = ""):
        # .env dan olish fallback
        if not ocr_url or not ocr_key:
            try:
                from app.config import OCR_API_URL, OCR_API_KEY
                self.ocr_url = ocr_url or OCR_API_URL
                self.ocr_key = ocr_key or OCR_API_KEY
            except ImportError:
                self.ocr_url = ocr_url
                self.ocr_key = ocr_key
        else:
            self.ocr_url = ocr_url
            self.ocr_key = ocr_key

    # ──────────────────────────────────────────────────────────────────────────
    # PDF → OCR matn → bob raqami (bitta fayl)
    # ──────────────────────────────────────────────────────────────────────────

    async def _detect_from_pdf_bytes(
        self,
        pdf_bytes: bytes,
        session: aiohttp.ClientSession,
    ) -> tuple[float | None, int, str]:
        """
        PDF baytlaridan bob raqamini aniqlaydi.

        Returns:
            (chapter_number | None, ocr_attempts_count, ocr_text_sample)
        """
        loop = asyncio.get_event_loop()
        attempts = 0
        last_text = ""

        for scan_idx, (start, end) in enumerate(SCAN_RANGES):
            # Rasmlarni render qilish (CPU-bound → executor)
            images: list[Image.Image] = await loop.run_in_executor(
                None, _render_pdf_pages, pdf_bytes, start, end
            )
            if not images:
                logger.debug(f"[PDF] Scan #{scan_idx+1}: sahifa yo'q ({start}–{end})")
                continue

            # Grid rasm yasash
            grid_bytes: bytes | None = await loop.run_in_executor(
                None, _build_grid_image, images
            )
            if not grid_bytes:
                continue

            logger.debug(
                f"[PDF] Scan #{scan_idx+1}: {len(images)} sahifa, "
                f"grid {len(grid_bytes)//1024}KB"
            )

            # OCR API
            text = await _ocr_request(session, grid_bytes, self.ocr_url, self.ocr_key)
            attempts += 1

            if text:
                last_text = text[:150]
                logger.debug(f"[PDF] OCR matn: {text[:100]!r}")
                chapter = extract_chapter_from_text(text)
                if chapter is not None:
                    logger.info(f"[PDF] Bob aniqlandi: {chapter} (scan #{scan_idx+1})")
                    return chapter, attempts, last_text
                else:
                    logger.debug(f"[PDF] Scan #{scan_idx+1}: bob aniqlanmadi, davom etiladi")
            else:
                logger.debug(f"[PDF] Scan #{scan_idx+1}: OCR bo'sh qaytardi")

        return None, attempts, last_text

    # ──────────────────────────────────────────────────────────────────────────
    # BATCH — barcha fayllar (ketma-ket navbat)
    # ──────────────────────────────────────────────────────────────────────────

    async def process_batch(
        self,
        files: list[dict[str, Any]],
        bot: Any,                          # aiogram Bot instance
        progress_callback=None,            # async fn(current, total, pf) — ixtiyoriy
    ) -> BatchResult:
        """
        Fayllar ro'yxatini ketma-ket OCR ga yuboradi.

        Args:
            files: [{"file_id": str, "filename": str}, ...]
            bot:   Telegram Bot obyekti (fayl yuklab olish uchun)
            progress_callback: har fayl uchun chaqiriladi (ixtiyoriy)

        Returns:
            BatchResult — to'liq hisobot
        """
        result = BatchResult(total=len(files))

        async with aiohttp.ClientSession() as session:
            for idx, file_info in enumerate(files):
                file_id = file_info.get("file_id", "")
                filename = file_info.get("filename", f"file_{idx+1}.pdf")

                logger.info(f"[Batch] {idx+1}/{len(files)}: {filename}")

                pf = ProcessedFile(
                    index=idx,
                    file_id=file_id,
                    filename=filename,
                    chapter=None,
                )

                # PDF baytlarini Telegram dan yuklab olish
                try:
                    pdf_bytes = await self._download_file(bot, file_id)
                except Exception as e:
                    logger.error(f"[Batch] Fayl yuklanmadi ({filename}): {e}")
                    result.unknown.append(pf)
                    if progress_callback:
                        await progress_callback(idx + 1, len(files), pf)
                    continue

                # Bob raqamini aniqlash
                chapter, attempts, text_sample = await self._detect_from_pdf_bytes(
                    pdf_bytes, session
                )
                pf.chapter = chapter
                pf.ocr_attempts = attempts
                pf.ocr_text_sample = text_sample

                if chapter is not None:
                    # Takroriy bob raqami tekshiruvi
                    if chapter in result.detected:
                        existing = result.detected[chapter]
                        result.duplicates.append((chapter, existing, pf))
                        logger.warning(
                            f"[Batch] Takroriy bob {chapter}: "
                            f"{existing.filename} va {filename}"
                        )
                        # Ikkinchisi unknown ga qo'shiladi
                        pf.chapter = None
                        result.unknown.append(pf)
                    else:
                        result.detected[chapter] = pf
                        logger.info(f"[Batch] ✅ {filename} → Bob {chapter}")
                else:
                    result.unknown.append(pf)
                    logger.info(f"[Batch] ❓ {filename} → aniqlanmadi")

                # Progress xabar
                if progress_callback:
                    await progress_callback(idx + 1, len(files), pf)

        logger.info(
            f"[Batch] Tugadi: {result.detected_count} aniqlandi, "
            f"{result.unknown_count} aniqlanmadi"
        )
        return result

    # ──────────────────────────────────────────────────────────────────────────
    # YORDAMCHI: fayl yuklab olish
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    async def _download_file(bot: Any, file_id: str) -> bytes:
        """Telegram file_id orqali fayl baytlarini yuklab oladi."""
        tg_file = await bot.get_file(file_id)
        buf = io.BytesIO()
        await bot.download_file(tg_file.file_path, destination=buf)
        return buf.getvalue()

    # ──────────────────────────────────────────────────────────────────────────
    # YORDAMCHI: bitta faylni qayta tekshirish (qo'lda raqam kiritilgandan keyin)
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def assign_manual(
        result: BatchResult,
        unknown_index: int,
        chapter_number: float,
    ) -> BatchResult:
        """
        Admin qo'lda raqam kiritganda unknown dan detected ga ko'chiradi.

        Args:
            result:         Mavjud BatchResult
            unknown_index:  result.unknown ro'yxatidagi indeks
            chapter_number: Admin kiritgan bob raqami

        Returns:
            Yangilangan BatchResult
        """
        if unknown_index >= len(result.unknown):
            raise IndexError(f"unknown_index {unknown_index} chegaradan tashqari")

        pf = result.unknown[unknown_index]

        if chapter_number in result.detected:
            raise ValueError(
                f"Bob {chapter_number} allaqachon mavjud: "
                f"{result.detected[chapter_number].filename}"
            )

        pf.chapter = chapter_number
        result.detected[chapter_number] = pf
        result.unknown.pop(unknown_index)
        return result


# ══════════════════════════════════════════════════════════════════════════════
# SARALASH — yakuniy natija
# ══════════════════════════════════════════════════════════════════════════════

def get_sorted_chapters(result: BatchResult) -> list[tuple[float, str]]:
    """
    BatchResult dan saralangan (chapter_num, file_id) ro'yxati.

    Returns:
        [(1.0, "file_id_1"), (2.0, "file_id_2"), ...]
    """
    return result.sorted_chapters


def format_sorted_list(result: BatchResult) -> str:
    """
    Saralangan boblar ro'yxatini matn ko'rinishida qaytaradi.
    Faqat log / debug uchun.

    Misol:
        1.pdf
        2.pdf
        ...
        90.pdf
    """
    lines = []
    for num, pf in result.sorted_chapters:
        label = str(int(num)) if num == int(num) else str(num)
        lines.append(f"{label}.pdf  ←  {pf.filename}")
    return "\n".join(lines) if lines else "(bo'sh)"
