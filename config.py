import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")
ADMIN_IDS: list[int] = [
    int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()
]

# DB_PATH ni absolut yo'lga o'zgartiramiz (har doim kutubxona_bot papkasidan oladi)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH: str = os.path.join(BASE_DIR, "kutubxona.sqlite3")

PROVIDER_TOKEN: str = os.getenv("PROVIDER_TOKEN", "")
PAYMENT_CURRENCY: str = os.getenv("PAYMENT_CURRENCY", "USD")

OCR_API_URL: str = os.getenv("OCR_API_URL", "")
OCR_API_KEY: str = os.getenv("OCR_API_KEY", "")

MANGATRANSLATE_API_KEY: str = os.getenv("MANGATRANSLATE_API_KEY", "")
MANGATRANSLATE_BASE: str = os.getenv("MANGATRANSLATE_BASE", "https://www.mangatranslate.com")
MANGATRANSLATE_SOURCE_LANGUAGE: str = os.getenv("MANGATRANSLATE_SOURCE_LANGUAGE", "ja")
MANGATRANSLATE_TARGET_LANGUAGE: str = os.getenv("MANGATRANSLATE_TARGET_LANGUAGE", "uz")
MANGATRANSLATE_FONT_STYLE: str = os.getenv("MANGATRANSLATE_FONT_STYLE", "noto")

PDF_API_MAX_TOTAL_PAGES: int = int(os.getenv("PDF_API_MAX_TOTAL_PAGES", "120"))
PDF_API_MAX_PAGES_PER_BATCH: int = int(os.getenv("PDF_API_MAX_PAGES_PER_BATCH", "30"))
PDF_API_DELAY_BETWEEN_BATCHES_SEC: int = int(os.getenv("PDF_API_DELAY_BETWEEN_BATCHES_SEC", "8"))
