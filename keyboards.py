"""
keyboards.py — barcha tugmalar.
18+ olib tashlandi.
Hamyon: tez to'ldirish summalari.
Like/comment tugmalari qo'shildi.
"""

from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.constants import (
    MAIN_MENU_LIBRARY, MAIN_MENU_CONTINUE, MAIN_MENU_MY_LIBRARY,
    MAIN_MENU_WALLET, MAIN_MENU_GUIDE, MAIN_MENU_SEARCH,
    MAIN_MENU_SUPPORT, MAIN_MENU_ADMIN,
    TYPE_OPTIONS, GENRE_OPTIONS, TOPUP_QUICK_AMOUNTS,
)
from app.config import ADMIN_IDS


# ══════════════════════════════════════════════════════════════════════════════
# USER — ASOSIY MENYU (18+ yo'q)
# ══════════════════════════════════════════════════════════════════════════════

def main_menu_kb(user_id: int) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=MAIN_MENU_LIBRARY),    KeyboardButton(text=MAIN_MENU_CONTINUE)],
        [KeyboardButton(text=MAIN_MENU_MY_LIBRARY), KeyboardButton(text=MAIN_MENU_WALLET)],
        [KeyboardButton(text=MAIN_MENU_SEARCH),     KeyboardButton(text=MAIN_MENU_SUPPORT)],
        [KeyboardButton(text=MAIN_MENU_GUIDE)],
    ]
    if user_id in ADMIN_IDS:
        rows.append([KeyboardButton(text=MAIN_MENU_ADMIN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


# ══════════════════════════════════════════════════════════════════════════════
# USER — KUTUBXONA NAVIGATSIYA
# ══════════════════════════════════════════════════════════════════════════════

def type_select_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for t in TYPE_OPTIONS:
        builder.button(text=t, callback_data=f"lib_type:{t}")
    builder.button(text="🔥 Eng ko'p o'qilgan", callback_data="lib:top_read")
    builder.button(text="❤️ Eng ko'p liked",    callback_data="lib:top_liked")
    builder.button(text="⬅️ Orqaga",            callback_data="nav:main")
    builder.adjust(2)
    return builder.as_markup()


def genre_select_kb(work_type: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for i, g in enumerate(GENRE_OPTIONS):
        # Janr indeksi orqali ishlaymiz
        builder.button(text=g, callback_data=f"lib_genre:{work_type}:{i}")
    builder.button(text="🔍 Hammasi", callback_data=f"lib_genre:{work_type}:all")
    builder.button(text="⬅️ Orqaga", callback_data="nav:types")
    builder.adjust(2)
    return builder.as_markup()


def works_list_kb(works: list[dict], back_cb: str = "nav:types") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for w in works:
        builder.button(text=w["title"], callback_data=f"work:{w['id']}")
    builder.button(text="⬅️ Orqaga", callback_data=back_cb)
    builder.adjust(1)
    return builder.as_markup()


def chapters_kb(work_id: int, chapters: list[dict], purchased: list[float],
                page: int = 0, per_page: int = 10,
                back_cb: str = "nav:types") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    start = page * per_page
    page_chapters = chapters[start: start + per_page]
    for ch in page_chapters:
        num = ch["chapter_number"]
        owned = num in purchased
        icon = "🔓" if owned else "🔒"
        label = str(int(num)) if num == int(num) else str(num)
        cb = f"read:{work_id}:{num}" if owned else f"buy_one:{work_id}:{num}"
        builder.button(text=f"{icon} Bob {label}", callback_data=cb)
    builder.adjust(2)
    total_pages = (len(chapters) + per_page - 1) // per_page
    
    # Sahifalash tugmalari doimiy chiqishi uchun (agar sahifalar 1 dan ko'p bo'lsa)
    if total_pages > 1:
        nav_row = []
        if page > 0:
            nav_row.append(("◀️ Oldingi", f"chpage:{work_id}:{page-1}"))
        if page < total_pages - 1:
            nav_row.append(("Keyingi ▶️", f"chpage:{work_id}:{page+1}"))
            
        if nav_row:
            builder.row(*[InlineKeyboardButton(text=l, callback_data=d) for l, d in nav_row])

    # "Keyingi 10 ta bobni olish" tugmasi
    # Agar asarda sotib olinmagan boblar bo'lsa, chiqaramiz
    has_unpurchased = any(ch["chapter_number"] not in purchased for ch in page_chapters)
    
    if has_unpurchased:
        builder.row(InlineKeyboardButton(text="🛒 Shu sahifadagi boblarni sotib olish", 
                                         callback_data=f"buy_bulk:{work_id}:{page}"))

    builder.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data=back_cb))
    return builder.as_markup()


def work_detail_kb(work_id: int, liked: bool = False,
                   comment_count: int = 0) -> InlineKeyboardMarkup:
    """Asar sahifasi — like, comment, orqaga."""
    builder = InlineKeyboardBuilder()
    like_icon = "❤️" if liked else "🤍"
    builder.button(text=f"{like_icon} Like", callback_data=f"like:{work_id}")
    builder.button(text=f"💬 Izohlar ({comment_count})", callback_data=f"comments:{work_id}:0")
    builder.button(text="📖 Boblar", callback_data=f"nav:chapters:{work_id}")
    builder.button(text="⬅️ Orqaga", callback_data="nav:types")
    builder.adjust(2, 1, 1)
    return builder.as_markup()


def buy_chapter_kb(work_id: int, chapter_number: float) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💰 Sotib olish", callback_data=f"buy_one:{work_id}:{chapter_number}")
    builder.button(text="⬅️ Orqaga", callback_data=f"nav:chapters:{work_id}")
    builder.adjust(1)
    return builder.as_markup()

def chapter_nav_kb(work_id: int, prev_ch: float = None, next_ch: float = None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    nav_row = []
    if prev_ch is not None:
        nav_row.append(InlineKeyboardButton(text="◀️ Oldingi", callback_data=f"read:{work_id}:{prev_ch}"))
    if next_ch is not None:
        nav_row.append(InlineKeyboardButton(text="Keyingi ▶️", callback_data=f"read:{work_id}:{next_ch}"))
    
    if nav_row:
        builder.row(*nav_row)
    
    builder.row(InlineKeyboardButton(text="📖 Boblar ro'yxati", callback_data=f"nav:chapters:{work_id}"))
    return builder.as_markup()


def my_library_kb(works: list[dict]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for w in works:
        builder.button(text=w["title"], callback_data=f"mylib_work:{w['id']}")
    builder.button(text="⬅️ Orqaga", callback_data="nav:main")
    builder.adjust(1)
    return builder.as_markup()


def buy_bulk_confirm_kb(work_id: int, page: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash", callback_data=f"buy_bulk_confirm:{work_id}:{page}")
    builder.button(text="❌ Bekor qilish", callback_data=f"chpage:{work_id}:{page}")
    builder.adjust(1)
    return builder.as_markup()
# ══════════════════════════════════════════════════════════════════════════════

def wallet_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Balans to'ldirish", callback_data="topup:start")
    builder.button(text="⬅️ Orqaga",           callback_data="nav:main")
    builder.adjust(1)
    return builder.as_markup()


def topup_amount_kb() -> InlineKeyboardMarkup:
    """Tez summa tanlash + boshqa summa."""
    builder = InlineKeyboardBuilder()
    for amt in TOPUP_QUICK_AMOUNTS:
        label = f"{amt:,} so'm".replace(",", " ")
        builder.button(text=label, callback_data=f"topup_amt:{amt}")
    builder.button(text="✏️ Boshqa summa", callback_data="topup_amt:custom")
    builder.button(text="⬅️ Orqaga",       callback_data="nav:main")
    builder.adjust(2)
    return builder.as_markup()


def topup_confirm_kb(amount: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=f"✅ Tasdiqlash — {amount:,} so'm".replace(",", " "),
                   callback_data="topup_confirm")
    builder.button(text="❌ Bekor", callback_data="topup_cancel")
    builder.adjust(1)
    return builder.as_markup()


# ══════════════════════════════════════════════════════════════════════════════
# USER — QIDIRUV
# ══════════════════════════════════════════════════════════════════════════════

def search_result_kb(works: list[dict]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for w in works:
        builder.button(text=f"📚 {w['title']} (ID: {w['id']})",
                       callback_data=f"work:{w['id']}")
    builder.button(text="⬅️ Orqaga", callback_data="nav:main")
    builder.adjust(1)
    return builder.as_markup()


def search_top_kb(works: list[dict], title: str = "Natijalar") -> InlineKeyboardMarkup:
    """Eng ko'p sotib olingan/o'qilgan ro'yxat."""
    builder = InlineKeyboardBuilder()
    for i, w in enumerate(works, 1):
        builder.button(text=f"{i}. {w['title']}", callback_data=f"work:{w['id']}")
    builder.button(text="⬅️ Orqaga", callback_data="nav:main")
    builder.adjust(1)
    return builder.as_markup()


# ══════════════════════════════════════════════════════════════════════════════
# USER — YORDAM
# ══════════════════════════════════════════════════════════════════════════════

def support_type_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="😠 Shikoyat",         callback_data="support:complaint")
    builder.button(text="💡 Taklif",            callback_data="support:suggestion")
    builder.button(text="📚 Asar so'rovi",      callback_data="support:add_work")
    builder.button(text="⬅️ Orqaga",           callback_data="nav:main")
    builder.adjust(1)
    return builder.as_markup()


def support_request_kb(req_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✍️ Javob berish", callback_data=f"adm:support_reply:{req_id}")
    builder.adjust(1)
    return builder.as_markup()


def admin_support_categories_kb(counts: dict[str, int]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    c1 = counts.get("complaint", 0)
    c2 = counts.get("suggestion", 0)
    c3 = counts.get("add_work", 0)
    builder.button(text=f"😠 Shikoyatlar ({c1})", callback_data="adm:support_type:complaint")
    builder.button(text=f"💡 Takliflar ({c2})", callback_data="adm:support_type:suggestion")
    builder.button(text=f"📚 Asar so'rovi ({c3})", callback_data="adm:support_type:add_work")
    builder.button(text="⬅️ Orqaga", callback_data="adm:main")
    builder.adjust(1)
    return builder.as_markup()


# ══════════════════════════════════════════════════════════════════════════════
# USER — LIKE / COMMENT
# ══════════════════════════════════════════════════════════════════════════════

def comments_kb(work_id: int, page: int, total: int,
                per_page: int = 5) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Izoh yozish", callback_data=f"comment_write:{work_id}")
    total_pages = max(1, (total + per_page - 1) // per_page)
    if page > 0:
        builder.button(text="◀️", callback_data=f"comments:{work_id}:{page-1}")
    if page < total_pages - 1:
        builder.button(text="▶️", callback_data=f"comments:{work_id}:{page+1}")
    builder.button(text="⬅️ Orqaga", callback_data=f"work:{work_id}")
    builder.adjust(1)
    return builder.as_markup()


# ══════════════════════════════════════════════════════════════════════════════
# ADMIN — ASOSIY PANEL
# ══════════════════════════════════════════════════════════════════════════════

def admin_main_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    buttons = [
        ("📦 Yangi asar qo'shish",      "adm:chan_add"),
        ("📂 Kutubxona",                 "adm:library"),
        ("🧪 Diagnostika",               "adm:diagnose"),
        ("➕ Bob qo'shish",              "adm:add_chapter"),
        ("📤 Fayllar yuklash (OCR)",     "adm:bulk_upload"),
        ("✍️ Qo'lda raqam kiritish",    "adm:manual_upload"),
        ("📂 Draft qo'shish",            "adm:draft_attach"),
        ("💳 Kartalar",                  "adm:cards"),
        ("💳 To'lov so'rovlari",         "adm:requests"),
        ("🔄 Tarjima",                   "adm:translate"),
        ("📩 Yordam so'rovlari",         "adm:support_list"),
        ("📣 Xabar (broadcast)",         "adm:broadcast"),
        ("📊 Statistika",                "adm:stats"),
        ("👤 Profil",                    "adm:profile"),
        ("👥 Foydalanuvchilar",          "adm:users"),
        ("💰 Narxni o'zgartirish",       "adm:prices"),
        ("⬅️ Chiqish",                  "nav:main"),
    ]
    for text, cb in buttons:
        builder.button(text=text, callback_data=cb)
    builder.adjust(2)
    return builder.as_markup()


def admin_manual_collect_kb() -> InlineKeyboardMarkup:
    """Qo'lda yuklash jarayonida — tugatish tugmasi."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tugatish",      callback_data="adm:manual_finish")
    builder.button(text="❌ Bekor qilish",  callback_data="adm:manual_cancel")
    builder.adjust(1)
    return builder.as_markup()


def back_to_admin_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Admin paneliga", callback_data="adm:main")
    builder.adjust(1)
    return builder.as_markup()


# ══════════════════════════════════════════════════════════════════════════════
# ADMIN — ASARLAR
# ══════════════════════════════════════════════════════════════════════════════

def admin_works_kb(works: list[dict], back_cb: str = "adm:library",
                   action_prefix: str = "adm:work_detail") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for w in works:
        builder.button(text=w["title"], callback_data=f"{action_prefix}:{w['id']}")
    builder.button(text="⬅️ Orqaga", callback_data=back_cb)
    builder.adjust(1)
    return builder.as_markup()


def admin_works_paged_kb(works: list[dict], page: int = 0, per_page: int = 20,
                         back_cb: str = "adm:main",
                         action_prefix: str = "adm:work_detail",
                         page_cb_prefix: str = "adm:lib_page") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    start = page * per_page
    end = start + per_page
    slice_ = works[start:end]
    for w in slice_:
        builder.button(text=w["title"], callback_data=f"{action_prefix}:{w['id']}")
    builder.adjust(1)
    total_pages = (len(works) + per_page - 1) // per_page
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="◀️ Oldingi", callback_data=f"{page_cb_prefix}:{page-1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(text="Keyingi ▶️", callback_data=f"{page_cb_prefix}:{page+1}"))
    if nav_row:
        builder.row(*nav_row)
    builder.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data=back_cb))
    return builder.as_markup()


def admin_work_detail_kb(work_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    buttons = [
        ("➕ Bob qo'shish",          f"adm:add_chapter_work:{work_id}"),
        ("🏷 Janr o'zgartirish",     f"adm:work_genre_edit:{work_id}"),
        ("🔢 Bob raqamlar tuzatish", f"adm:renumber_work:{work_id}"),
        ("🗑 Bob o'chirish",          f"adm:del_chapter_list:{work_id}"),
        ("❌ Asarni o'chirish",       f"adm:del_work_confirm:{work_id}"),
        ("⬅️ Orqaga",               "adm:library"),
    ]
    for text, cb in buttons:
        builder.button(text=text, callback_data=cb)
    builder.adjust(1)
    return builder.as_markup()


def admin_genre_edit_kb(work_id: int, all_genres: list[str],
                        selected: list[str]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for g in all_genres:
        icon = "✅" if g in selected else "⬜"
        builder.button(text=f"{icon} {g}",
                       callback_data=f"adm:work_genre_toggle:{work_id}:{g}")
    builder.button(text="💾 Saqlash",  callback_data=f"adm:work_genre_done:{work_id}")
    builder.button(text="⬅️ Orqaga", callback_data=f"adm:work_detail:{work_id}")
    builder.adjust(2)
    return builder.as_markup()


def admin_manual_action_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🆕 Yangi asar qo'shish", callback_data="adm_mu_action:new")
    builder.button(text="📚 Mavjud asarga davom etish", callback_data="adm_mu_action:existing")
    builder.button(text="⬅️ Bekor qilish", callback_data="adm:main")
    builder.adjust(1)
    return builder.as_markup()

def admin_type_select_kb(prefix: str = "adm_type",
                         back_cb: str = "adm:main") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for t in TYPE_OPTIONS:
        builder.button(text=t, callback_data=f"{prefix}:{t}")
    builder.button(text="⬅️ Orqaga", callback_data=back_cb)
    builder.adjust(2)
    return builder.as_markup()


def admin_genre_multiselect_kb(prefix: str, selected: list[str],
                                back_cb: str = "adm:main") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for i, g in enumerate(GENRE_OPTIONS):
        icon = "✅" if g in selected else "⬜"
        # Janr nomi o'rniga indeksini yuboramiz (xatoliklar oldini olish uchun)
        builder.button(text=f"{icon} {g}", callback_data=f"{prefix}:{i}")
    builder.button(text="✔️ Tayyor", callback_data=f"{prefix}:DONE")
    builder.button(text="⬅️ Orqaga", callback_data=back_cb)
    builder.adjust(2)
    return builder.as_markup()


def admin_chapter_upload_kb(back_cb: str = "adm:library") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tugatish",       callback_data="adm:chapter_done")
    builder.button(text="⬅️ Bekor qilish",  callback_data=back_cb)
    builder.adjust(1)
    return builder.as_markup()


def admin_bulk_upload_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tugatish",       callback_data="adm:bku_finish")
    builder.button(text="❌ Bekor qilish",   callback_data="adm:bku_cancel")
    builder.adjust(1)
    return builder.as_markup()


def bulk_confirm_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💾 Saqlash",        callback_data="adm:bku_commit")
    builder.button(text="❌ Bekor qilish",   callback_data="adm:bku_cancel")
    builder.adjust(1)
    return builder.as_markup()


def admin_cards_kb(cards: list[dict]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for c in cards:
        name = f" ({c['owner_name']})" if c.get("owner_name") else ""
        builder.button(
            text=f"💳 {c['card_number']}{name}  ❌",
            callback_data=f"adm:card_del:{c['id']}"
        )
    builder.button(text="➕ Karta qo'shish", callback_data="adm:card_add")
    builder.button(text="⬅️ Orqaga",        callback_data="adm:main")
    builder.adjust(1)
    return builder.as_markup()


def admin_topup_request_kb(req_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash", callback_data=f"adm:topup_approve:{req_id}")
    builder.button(text="❌ Rad etish",  callback_data=f"adm:topup_reject:{req_id}")
    builder.adjust(2)
    return builder.as_markup()


def admin_users_kb(users: list[dict], page: int, total: int,
                   per_page: int = 20) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for u in users:
        name = u.get("first_name") or u.get("username") or str(u["user_id"])
        builder.button(text=name, callback_data=f"adm:user_profile:{u['user_id']}")
    builder.adjust(2)
    total_pages = (total + per_page - 1) // per_page
    if page > 0:
        builder.button(text="◀️", callback_data=f"adm:users_page:{page-1}")
    if page < total_pages - 1:
        builder.button(text="▶️", callback_data=f"adm:users_page:{page+1}")
    builder.button(text="⬅️ Orqaga", callback_data="adm:main")
    builder.adjust(2)
    return builder.as_markup()


def admin_del_chapters_kb(work_id: int, chapters: list[dict], page: int = 0, per_page: int = 50) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    
    start = page * per_page
    end = start + per_page
    page_chapters = chapters[start:end]
    
    for ch in page_chapters:
        num = ch["chapter_number"]
        label = str(int(num)) if num == int(num) else str(num)
        builder.button(
            text=f"🗑 Bob {label}",
            callback_data=f"adm:del_chapter:{work_id}:{num}:{page}"
        )
    builder.adjust(3)  # Qatorga 3 tadan sig'dirish
    
    # Sahifalash tugmalari
    total_pages = (len(chapters) + per_page - 1) // per_page
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="◀️ Oldingi", callback_data=f"adm:del_chapter_page:{work_id}:{page-1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton(text="Keyingi ▶️", callback_data=f"adm:del_chapter_page:{work_id}:{page+1}"))
        
    if nav_row:
        builder.row(*nav_row)
        
    builder.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"adm:work_detail:{work_id}"))
    return builder.as_markup()


def prices_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Narx o'zgartirish", callback_data="adm:price_set:ordinary")
    builder.button(text="⬅️ Orqaga",            callback_data="adm:main")
    builder.adjust(1)
    return builder.as_markup()
