from aiogram.fsm.state import State, StatesGroup


# ─── ADMIN ────────────────────────────────────────────────────────────────────

class AdminAddWorkFromChannel(StatesGroup):
    """Yangi asar qo'shish: tur → janr → nom → saqlash."""
    picking_type   = State()
    picking_genres = State()
    entering_title = State()


class AdminAddChapter(StatesGroup):
    """Mavjud asarga bob qo'shish."""
    picking_work           = State()
    entering_new_work_name = State()
    collecting_pages       = State()
    entering_chapter_number = State()


class AdminBulkUpload(StatesGroup):
    """
    Fayllar yuklash (OCR):
      1. Mavjud asardan nom tanlanadi (qidirish orqali)
      2. Fayllar yuboriladi
      3. OCR ishlaydi
      4. Aniqlanmaganlar — qo'lda
      5. Tasdiqlash → kutubxonaga qo'shish
    """
    searching_work  = State()   # Nom yozib asar qidirish
    collecting_files = State()  # Fayllar yuborish
    fixing_unknowns  = State()  # Qo'lda raqam kiritish
    confirming       = State()  # Tasdiqlash ekrani


class AdminBulkReady(StatesGroup):
    """Eski oqim (saqlangan, o'chirilmaydi)."""
    picking_work_or_new      = State()
    picking_type             = State()
    picking_genres           = State()
    entering_title           = State()
    collecting_files         = State()
    entering_chapter_for_file = State()


class AdminSmartScan(StatesGroup):
    picking_work          = State()
    collecting_files      = State()
    entering_manual_number = State()


class AdminTranslate(StatesGroup):
    waiting_file = State()


class AdminCardAdd(StatesGroup):
    entering_card = State()


class AdminPriceEdit(StatesGroup):
    price_type    = State()
    entering_value = State()


class AdminBroadcast(StatesGroup):
    entering_message = State()


class AdminSupportReply(StatesGroup):
    entering_message = State()


class AdminAddChannel(StatesGroup):
    entering_channel = State()


class AdminManualUpload(StatesGroup):
    """
    Qo'lda raqam kiritish:
      Harakat tanlash (Yangi / Mavjud)
      Yangi bo'lsa: Tur → Janr → Nom
      Mavjud bo'lsa: Asar tanlash
      [Fayl → Raqam] × N → Tugatish → Kutubxonaga
    """
    picking_action = State()
    picking_existing_work = State()
    picking_type   = State()
    picking_genres = State()
    entering_title = State()
    collecting     = State()   # Fayl yoki tugatish kutish
    entering_num   = State()   # Raqam kiritish (fayl kelgandan keyin)
    reviewing      = State()   # Qo'lda ko'rib chiqish (agar kerak bo'lsa)


class AdminDraftAttach(StatesGroup):
    """
    Saqlangan draft ni asarga biriktirish:
      Tur → Janr → Nom → Draft tanlash → Kutubxonaga
    """
    picking_type   = State()
    picking_genres = State()
    entering_title = State()
    picking_draft  = State()


# ─── USER ─────────────────────────────────────────────────────────────────────

class UserTopup(StatesGroup):
    """
    Hamyon to'ldirish — 2x xavfsizlik:
      miqdor → tasdiqlash tugmasi → karta ko'rsatiladi → chek yuboriladi
    """
    entering_amount = State()
    confirming      = State()   # Tasdiqlash so'rovi
    waiting_proof   = State()   # Chek kutish


class LibrarySearch(StatesGroup):
    entering_query = State()


class UserSupport(StatesGroup):
    choosing_type    = State()
    entering_message = State()


class UserBuyRange(StatesGroup):
    entering_range = State()


class UserComment(StatesGroup):
    entering_text = State()
