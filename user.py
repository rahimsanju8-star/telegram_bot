"""
user.py — foydalanuvchi handlerlari.
18+ olib tashlandi.
Like/comment qo'shildi.
Hamyon: tez summa tugmalari.
Qidiruv: user ham ishlatadi (ID/nom).
Xavfsizlik: bob sotib olish atomic transaction.
"""

import asyncio
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.filters import CommandStart

import app.db as db
from app.states import UserTopup, LibrarySearch, UserSupport, UserComment
from app.keyboards import (
    main_menu_kb, type_select_kb, genre_select_kb, works_list_kb,
    chapters_kb, buy_chapter_kb, work_detail_kb,
    wallet_kb, topup_amount_kb, topup_confirm_kb,
    support_type_kb, search_result_kb, search_top_kb,
    my_library_kb, comments_kb, buy_bulk_confirm_kb, chapter_nav_kb
)
from app.constants import (
    MAIN_MENU_LIBRARY, MAIN_MENU_CONTINUE, MAIN_MENU_MY_LIBRARY,
    MAIN_MENU_WALLET, MAIN_MENU_GUIDE, MAIN_MENU_SEARCH,
    MAIN_MENU_SUPPORT, GUIDE_TEXT, MIN_TOPUP,
)
from app.utils import format_chapter_num

router = Router()
CHAPTERS_PER_PAGE = 10
COMMENTS_PER_PAGE = 5


# ══════════════════════════════════════════════════════════════════════════════
# START
# ══════════════════════════════════════════════════════════════════════════════

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await db.upsert_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
    )
    await message.answer(
        f"Salom, <b>{message.from_user.first_name}</b>! 📚 Kutubxonaga xush kelibsiz!\n\n"
        f"Quyidagi menyudan kerakli bo'limni tanlang 👇",
        reply_markup=main_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# QO'LLANMA
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_GUIDE)
async def show_guide(message: Message):
    await message.answer(GUIDE_TEXT, parse_mode="HTML")


# ══════════════════════════════════════════════════════════════════════════════
# QIDIRUV — ID yoki nom (user ham, admin ham)
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_SEARCH)
async def start_search(message: Message, state: FSMContext):
    await state.set_state(LibrarySearch.entering_query)
    top = await db.get_top_purchased_works(5)
    text = "🔍 <b>Qidiruv</b>\n\nAsar nomini yoki ID sini yozing:\n"
    if top:
        text += "\n🔥 <b>Eng ko'p sotib olingan:</b>\n"
        for i, w in enumerate(top, 1):
            text += f"  {i}. {w['title']}\n"
    await message.answer(text, parse_mode="HTML")


@router.message(LibrarySearch.entering_query)
async def process_search(message: Message, state: FSMContext):
    await state.clear()
    query = message.text.strip()
    works = await db.search_works_all(query)
    if not works:
        await message.answer(
            "❌ Hech narsa topilmadi.",
            reply_markup=main_menu_kb(message.from_user.id),
        )
        return
    await message.answer(
        f"🔍 <b>{len(works)}</b> ta natija:",
        reply_markup=search_result_kb(works),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# KUTUBXONA
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_LIBRARY)
async def show_library(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📚 <b>Kutubxona</b>\n\nTur tanlang:",
        reply_markup=type_select_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "nav:types")
async def nav_types(callback: CallbackQuery):
    await callback.answer()
    await callback.message.edit_text(
        "📚 <b>Kutubxona</b>\n\nTur tanlang:",
        reply_markup=type_select_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "lib:top_read")
async def lib_top_read(callback: CallbackQuery):
    await callback.answer()
    works = await db.get_top_read_works(10)
    if not works:
        await callback.message.edit_text(
            "📭 Hali o'qilgan asar yo'q.",
            reply_markup=type_select_kb(),
        )
        return
    await callback.message.edit_text(
        "🔥 <b>Eng ko'p o'qilgan asarlar:</b>",
        reply_markup=works_list_kb(works, back_cb="nav:types"),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "lib:top_liked")
async def lib_top_liked(callback: CallbackQuery):
    await callback.answer()
    works = await db.get_top_liked_works(10)
    if not works:
        await callback.message.edit_text(
            "📭 Hali like bosilgan asar yo'q.",
            reply_markup=type_select_kb(),
        )
        return
    await callback.message.edit_text(
        "❤️ <b>Eng ko'p like olgan asarlar:</b>",
        reply_markup=works_list_kb(works, back_cb="nav:types"),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("lib_type:"))
async def lib_type_chosen(callback: CallbackQuery):
    await callback.answer()
    work_type = callback.data.split(":")[1]
    await callback.message.edit_text(
        f"📚 <b>{work_type}</b> — Janr tanlang:",
        reply_markup=genre_select_kb(work_type),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("lib_genre:"))
async def lib_genre_chosen(callback: CallbackQuery):
    await callback.answer()
    parts = callback.data.split(":")
    work_type = parts[1]
    
    # "all" bo'lsa - barchasi
    if parts[2] == "all":
        genre = None
    else:
        # Indeks orqali janr nomini olamiz
        try:
            idx = int(parts[2])
            from app.constants import GENRE_OPTIONS
            genre = GENRE_OPTIONS[idx]
        except (ValueError, IndexError) as e:
            # Agar eski formatda bo'lsa yoki xato bo'lsa
            genre = parts[2]
            
    works = await db.get_works(
        work_type=work_type,
        genre=genre,
        is_adult=False,
    )
    
    back_cb = f"lib_type:{work_type}"
    if not works:
        await callback.message.edit_text(
            "📭 Bu janrda hali asar yo'q.",
            reply_markup=genre_select_kb(work_type),
        )
        return
    
    label = genre if genre else "Barchasi"
    await callback.message.edit_text(
        f"📚 <b>{work_type} / {label}</b>:",
        reply_markup=works_list_kb(works, back_cb=back_cb),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# ASAR SAHIFASI — like, comment, boblar
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("work:"))
async def work_detail(callback: CallbackQuery):
    await callback.answer()
    work_id = int(callback.data.split(":")[1])
    work = await db.get_work(work_id)
    if not work:
        await callback.message.edit_text("❌ Asar topilmadi.")
        return
    genres = await db.get_work_genres(work_id)
    stats = await db.get_work_stats(work_id)
    liked = await db.has_liked(callback.from_user.id, work_id)
    chapters = await db.get_chapters(work_id)
    price = float(work.get("price_per_chapter", 0))

    text = (
        f"📚 <b>{work['title']}</b>\n\n"
        f"🏷 Tur: {work.get('type', '—')}\n"
        f"🏷 Janr: {', '.join(genres) or '—'}\n"
        f"📖 Boblar: <b>{len(chapters)}</b> ta\n"
        f"💵 Narx: <b>{price:,.0f} so'm</b> / bob\n\n"
        f"❤️ {stats['likes']}  💬 {stats['comments']}  👁 {stats['reads']}"
    )
    await callback.message.edit_text(
        text,
        reply_markup=work_detail_kb(work_id, liked, stats["comments"]),
        parse_mode="HTML",
    )


# ── LIKE ─────────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("like:"))
async def toggle_like(callback: CallbackQuery):
    work_id = int(callback.data.split(":")[1])
    liked = await db.toggle_like(callback.from_user.id, work_id)
    icon = "❤️ Like qo'yildi!" if liked else "🤍 Like olib tashlandi"
    await callback.answer(icon, show_alert=False)
    # Sahifani yangilash
    work = await db.get_work(work_id)
    if not work:
        return
    genres = await db.get_work_genres(work_id)
    stats = await db.get_work_stats(work_id)
    chapters = await db.get_chapters(work_id)
    price = float(work.get("price_per_chapter", 0))
    text = (
        f"📚 <b>{work['title']}</b>\n\n"
        f"🏷 Tur: {work.get('type', '—')}\n"
        f"🏷 Janr: {', '.join(genres) or '—'}\n"
        f"📖 Boblar: <b>{len(chapters)}</b> ta\n"
        f"💵 Narx: <b>{price:,.0f} so'm</b> / bob\n\n"
        f"❤️ {stats['likes']}  💬 {stats['comments']}  👁 {stats['reads']}"
    )
    try:
        await callback.message.edit_text(
            text,
            reply_markup=work_detail_kb(work_id, liked, stats["comments"]),
            parse_mode="HTML",
        )
    except Exception:
        pass


# ── IZOHLAR ──────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("comments:"))
async def show_comments(callback: CallbackQuery):
    await callback.answer()
    parts = callback.data.split(":")
    try:
        work_id = int(parts[1])
        page = int(parts[2]) if len(parts) > 2 else 0
    except Exception:
        await callback.answer("Noto'g'ri ma'lumot", show_alert=True)
        return
    if page < 0:
        page = 0
    work = await db.get_work(work_id)
    if not work:
        await callback.message.edit_text("❌ Asar topilmadi.")
        return
    all_comments = await db.get_comments(work_id, limit=100)
    total = len(all_comments)
    start = page * COMMENTS_PER_PAGE
    page_comments = all_comments[start: start + COMMENTS_PER_PAGE]

    if not all_comments:
        text = f"💬 <b>{work['title']}</b> — izohlar\n\nHali izoh yo'q. Birinchi bo'ling!"
    else:
        text = f"💬 <b>{work['title']}</b> — izohlar ({total} ta)\n\n"
        for c in page_comments:
            name = c.get("first_name") or c.get("username") or "Anonim"
            date = c["created_at"][:10] if c.get("created_at") else ""
            text += f"👤 <b>{name}</b> <i>{date}</i>\n{c['text']}\n\n"

    await callback.message.edit_text(
        text,
        reply_markup=comments_kb(work_id, page, total, COMMENTS_PER_PAGE),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("comment_write:"))
async def comment_write_start(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    try:
        work_id = int(callback.data.split(":")[1])
    except Exception:
        await callback.answer("Noto'g'ri ma'lumot", show_alert=True)
        return
    await state.set_state(UserComment.entering_text)
    await state.update_data(work_id=work_id)
    await callback.message.answer(
        "✏️ Izohingizni yozing (max 500 belgi):"
    )


@router.message(UserComment.entering_text)
async def comment_write_done(message: Message, state: FSMContext):
    data = await state.get_data()
    work_id = data.get("work_id")
    await state.clear()
    text = message.text.strip()
    if not text:
        await message.answer("❌ Izoh bo'sh bo'lmasin.")
        return
    if len(text) > 500:
        text = text[:500]
    await db.add_comment(message.from_user.id, work_id, text)
    await message.answer(
        "✅ Izohingiz qo'shildi!",
        reply_markup=main_menu_kb(message.from_user.id),
    )


# ══════════════════════════════════════════════════════════════════════════════
# BOBLAR RO'YXATI
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("nav:chapters:"))
async def nav_chapters(callback: CallbackQuery, bot: Bot):
    await callback.answer()
    try:
        work_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri ma'lumot", show_alert=True)
        return
    # Agar fayl (PDF/Rasm) ko'rilayotgan bo'lsa, uni o'chirib yangi xabar yuboramiz
    if callback.message.document or callback.message.photo:
        await callback.message.delete()
        await _show_work_chapters(callback, work_id, 0, force_new=True, bot=bot)
    else:
        await _show_work_chapters(callback, work_id, 0)


@router.callback_query(F.data.startswith("chpage:"))
async def chapter_page(callback: CallbackQuery):
    await callback.answer()
    parts = callback.data.split(":")
    try:
        work_id = int(parts[1])
        page = int(parts[2])
    except Exception:
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return
    if page < 0:
        page = 0
    await _show_work_chapters(callback, work_id, page)


async def _show_work_chapters(callback: CallbackQuery, work_id: int, page: int, force_new: bool = False, bot: Bot = None):
    work = await db.get_work(work_id)
    if not work:
        if force_new and bot:
             await bot.send_message(callback.message.chat.id, "❌ Asar topilmadi.")
        else:
             await callback.message.edit_text("❌ Asar topilmadi.")
        return
    chapters = await db.get_chapters(work_id)
    purchased = await db.get_purchased_chapters(callback.from_user.id, work_id)
    genres = await db.get_work_genres(work_id)
    
    price = float(work.get("price_per_chapter", 0))
    genre_str = ", ".join(genres) if genres else "—"
    text = (
        f"📚 <b>{work['title']}</b>\n"
        f"🏷 Janr: {genre_str}\n"
        f"📖 Boblar: {len(chapters)} ta  |  💵 {price:,.0f} so'm / bob\n\n"
        f"Kerakli bobni tanlang:"
    )
    if not chapters:
        text = f"📭 <b>{work['title']}</b> da hali bob yo'q."

    markup = chapters_kb(
            work_id, chapters, purchased, page, CHAPTERS_PER_PAGE,
            back_cb=f"work:{work_id}",
    )
    
    if force_new and bot:
        await bot.send_message(callback.message.chat.id, text, reply_markup=markup, parse_mode="HTML")
    else:
        await callback.message.edit_text(text, reply_markup=markup, parse_mode="HTML")


import asyncio
from collections import defaultdict

user_buy_locks = defaultdict(asyncio.Lock)

# ══════════════════════════════════════════════════════════════════════════════
# SOTIB OLISH — atomic transaction
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("buy_one:"))
async def buy_one(callback: CallbackQuery, bot: Bot):
    uid = callback.from_user.id
    
    # 2 marta bosilishdan himoya (Lock orqali)
    if user_buy_locks[uid].locked():
        await callback.answer("⏳ Iltimos, ozgina kuting...", show_alert=True)
        return
        
    async with user_buy_locks[uid]:
        await callback.answer()
        # Bosishlarni ozgina sekinlashtiramiz (vizual barqarorlik uchun)
        await asyncio.sleep(0.3)
        parts = callback.data.split(":")
        work_id = int(parts[1])
        chapter_number = float(parts[2])
        work = await db.get_work(work_id)
        price = float(work["price_per_chapter"])

        ok, reason = await db.purchase_chapter_safe(
            uid, work_id, chapter_number, price
        )

        if reason == "already":
            await callback.answer("✅ Bu bob allaqachon sotib olingan!", show_alert=True)
            await _send_chapter(bot, uid, callback.message.chat.id, work_id, chapter_number)
            
            # Sahifani yangilab qo'yamiz (qulfni ochish uchun)
            try:
                # Mavjud sahifani topib yangilash
                chapters_all = await db.get_chapters(work_id)
                idx = next((i for i, ch in enumerate(chapters_all) if ch["chapter_number"] == chapter_number), 0)
                page_cur = idx // CHAPTERS_PER_PAGE
                await _show_work_chapters(callback, work_id, page_cur)
            except Exception:
                pass
            return

        if not ok and reason == "no_balance":
            user = await db.get_user(uid)
            balance = user["balance"] if user else 0
            await callback.message.answer(
                f"❌ <b>Balans yetarli emas!</b>\n"
                f"💵 Narx: <b>{price:,.0f} so'm</b>\n"
                f"💰 Balans: <b>{balance:,.0f} so'm</b>\n\n"
                f"Balansni to'ldirish uchun:",
                reply_markup=wallet_kb(),
                parse_mode="HTML",
            )
            return

        user = await db.get_user(uid)
        new_balance = user["balance"] if user else 0
        
        await callback.answer("✅ Muvaffaqiyatli sotib olindi!", show_alert=True)
        
        await callback.message.answer(
            f"✅ Bob <b>{format_chapter_num(chapter_number)}</b> sotib olindi!\n"
            f"💰 Qolgan balans: <b>{new_balance:,.0f} so'm</b>",
            parse_mode="HTML",
        )
        await _send_chapter(bot, uid, callback.message.chat.id, work_id, chapter_number)
        
        # Sahifani yangilash
        try:
            # Chapterni sotib olgandan keyin klaviaturani yangilash
            chapters_all = await db.get_chapters(work_id)
            idx = next((i for i, ch in enumerate(chapters_all) if ch["chapter_number"] == chapter_number), 0)
            page_cur = idx // CHAPTERS_PER_PAGE
            await _show_work_chapters(callback, work_id, page_cur)
        except Exception:
            pass


@router.callback_query(F.data.startswith("buy_bulk:"))
async def buy_bulk_ask(callback: CallbackQuery):
    await callback.answer()
    parts = callback.data.split(":")
    work_id = int(parts[1])
    page = int(parts[2])
    
    work = await db.get_work(work_id)
    chapters = await db.get_chapters(work_id)
    purchased = await db.get_purchased_chapters(callback.from_user.id, work_id)
    
    start = page * CHAPTERS_PER_PAGE
    page_chapters = chapters[start: start + CHAPTERS_PER_PAGE]
    
    # Faqat sotib olinmaganlarini hisoblaymiz
    to_buy = []
    for ch in page_chapters:
        if ch["chapter_number"] not in purchased:
            to_buy.append(ch["chapter_number"])
            
    if not to_buy:
        await callback.answer("✅ Bu sahifadagi barcha boblar allaqachon sotib olingan!", show_alert=True)
        return
        
    price_per = float(work["price_per_chapter"])
    total_price = price_per * len(to_buy)
    
    user = await db.get_user(callback.from_user.id)
    balance = user["balance"] if user else 0
    
    if balance < total_price:
        await callback.message.answer(
            f"❌ <b>Balans yetarli emas!</b>\n\n"
            f"Siz <b>{len(to_buy)}</b> ta bobni sotib olmoqchisiz.\n"
            f"Kerakli summa: <b>{total_price:,.0f} so'm</b>\n"
            f"Sizning balansingiz: <b>{balance:,.0f} so'm</b>",
            reply_markup=wallet_kb(),
            parse_mode="HTML"
        )
        return

    await callback.message.edit_text(
        f"🛒 <b>Ommaviy xarid</b>\n\n"
        f"📚 Asar: <b>{work['title']}</b>\n"
        f"📄 Boblar soni: <b>{len(to_buy)}</b> ta\n"
        f"💵 Jami narx: <b>{total_price:,.0f} so'm</b>\n\n"
        f"Tasdiqlaysizmi?",
        reply_markup=buy_bulk_confirm_kb(work_id, page),
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("buy_bulk_confirm:"))
async def buy_bulk_confirm(callback: CallbackQuery, bot: Bot):
    uid = callback.from_user.id
    
    if user_buy_locks[uid].locked():
        await callback.answer("⏳ Iltimos, ozgina kuting...", show_alert=True)
        return

    async with user_buy_locks[uid]:
        parts = callback.data.split(":")
        work_id = int(parts[1])
        page = int(parts[2])
        
        work = await db.get_work(work_id)
        chapters = await db.get_chapters(work_id)
        purchased = await db.get_purchased_chapters(uid, work_id)
        
        start = page * CHAPTERS_PER_PAGE
        page_chapters = chapters[start: start + CHAPTERS_PER_PAGE]
        
        to_buy = [ch["chapter_number"] for ch in page_chapters if ch["chapter_number"] not in purchased]
        
        if not to_buy:
             await callback.message.edit_text("✅ Allaqachon sotib olingan.")
             return

        price_per = float(work["price_per_chapter"])
        total_price = price_per * len(to_buy)
        
        # Balansni yana bir bor tekshiramiz (race condition oldini olish uchun)
        user = await db.get_user(uid)
        if (user["balance"] if user else 0) < total_price:
            await callback.answer("❌ Balans yetarli emas!", show_alert=True)
            return

        # Pul yechish va boblarni qo'shish
        success_count = 0
        for num in to_buy:
            ok, _ = await db.purchase_chapter_safe(uid, work_id, num, price_per)
            if ok:
                success_count += 1
                
        user = await db.get_user(uid)
        new_balance = user["balance"] if user else 0
        
        try:
            await callback.message.edit_text(
                f"✅ <b>{success_count}</b> ta bob muvaffaqiyatli sotib olindi!\n"
                f"💰 Qolgan balans: <b>{new_balance:,.0f} so'm</b>\n\n"
                f"Boblar ro'yxati yangilanmoqda...",
                parse_mode="HTML"
            )
        except Exception:
            pass
        
        # Ro'yxatni yangilash (yangi xabar sifatida)
        try:
            await _show_work_chapters(callback, work_id, page, force_new=True, bot=bot)
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# O'QISH
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("read:"))
async def read_chapter(callback: CallbackQuery, bot: Bot):
    await callback.answer()
    parts = callback.data.split(":")
    try:
        work_id = int(parts[1])
        chapter_number = float(parts[2])
    except Exception:
        await callback.answer("Noto'g'ri ma'lumot", show_alert=True)
        return
    purchased = await db.has_purchased(callback.from_user.id, work_id, chapter_number)
    if not purchased:
        await callback.message.answer(
            "🔒 Bu bob sotib olinmagan.",
            reply_markup=buy_chapter_kb(work_id, chapter_number),
        )
        return
        
    # Agar bu avval yuborilgan fayl xabari bo'lsa (ya'ni foydalanuvchi "Keyingi/Oldingi" tugmasini bosgan bo'lsa),
    # chat to'lib ketmasligi uchun eski faylni o'chirib tashlaymiz.
    if callback.message.document or callback.message.photo:
        try:
            await callback.message.delete()
        except:
            pass
            
    await _send_chapter(bot, callback.from_user.id,
                        callback.message.chat.id, work_id, chapter_number)


async def _send_chapter(bot: Bot, user_id: int, chat_id: int,
                        work_id: int, chapter_number: float):
    chapter = await db.get_chapter(work_id, chapter_number)
    if not chapter:
        await bot.send_message(chat_id, "❌ Bob topilmadi.")
        return
        
    await db.update_progress(user_id, work_id, chapter_number)
    work = await db.get_work(work_id)
    
    # Oldingi va keyingi boblarni aniqlash
    chapters = await db.get_chapters(work_id)
    prev_ch = None
    next_ch = None
    for i, ch in enumerate(chapters):
        if ch["chapter_number"] == chapter_number:
            if i > 0:
                prev_ch = chapters[i-1]["chapter_number"]
            if i < len(chapters) - 1:
                next_ch = chapters[i+1]["chapter_number"]
            break
            
    label = format_chapter_num(chapter_number)
    caption = f"📚 <b>{work['title']}</b>\n📖 Bob {label}"
    file_id = chapter["file_id"]
    file_type = chapter.get("file_type", "document")
    
    kb = chapter_nav_kb(work_id, prev_ch, next_ch)
    
    try:
        if file_type == "photo":
            await bot.send_photo(chat_id, file_id, caption=caption, parse_mode="HTML", 
                                 reply_markup=kb, protect_content=True)
        else:
            await bot.send_document(chat_id, file_id, caption=caption, parse_mode="HTML", 
                                    reply_markup=kb, protect_content=True)
    except Exception as e:
        await bot.send_message(chat_id, f"❌ Faylni yuborishda xato: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# DAVOM ETISH
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_CONTINUE)
async def continue_reading(message: Message, bot: Bot):
    progress = await db.get_last_progress(message.from_user.id)
    if not progress:
        await message.answer(
            "📭 Hali hech narsa o'qilmagan.\n\n📚 Kutubxonadan boshlang!",
            reply_markup=main_menu_kb(message.from_user.id),
        )
        return
    work_id = progress["work_id"]
    chapter_number = progress["chapter_number"]
    work_title = progress.get("work_title", "")
    await message.answer(
        f"▶️ <b>{work_title}</b> — Bob {format_chapter_num(chapter_number)} dan davom etmoqda...",
        parse_mode="HTML",
    )
    await _send_chapter(bot, message.from_user.id,
                        message.chat.id, work_id, chapter_number)


# ══════════════════════════════════════════════════════════════════════════════
# MENING KUTUBXONAM
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_MY_LIBRARY)
async def my_library(message: Message):
    works = await db.get_purchased_works(message.from_user.id)
    if not works:
        await message.answer(
            "📭 Siz hali hech narsa sotib olmagansiz.\n\n"
            "📚 Kutubxonadan asar tanlang!",
            reply_markup=main_menu_kb(message.from_user.id),
        )
        return
    await message.answer(
        f"📖 <b>Mening kutubxonam</b> — {len(works)} ta asar:",
        reply_markup=my_library_kb(works),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("mylib_work:"))
async def mylib_work(callback: CallbackQuery):
    await callback.answer()
    work_id = int(callback.data.split(":")[1])
    await _show_work_chapters(callback, work_id, 0)


# ══════════════════════════════════════════════════════════════════════════════
# HAMYON
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_WALLET)
async def show_wallet(message: Message, state: FSMContext):
    await state.clear()
    user = await db.get_user(message.from_user.id)
    balance = user["balance"] if user else 0
    
    price_str = await db.get_setting("price_ordinary", "2000")
    price = float(price_str)
    est_chapters = int(balance / price) if price > 0 else 0
    
    await message.answer(
        f"💰 <b>Hamyon</b>\n\n"
        f"Balansingiz: <b>{balance:,.0f} so'm</b>\n"
        f"<i>Taxminan <b>{est_chapters}</b> ta bob sotib olishga yetadi.</i>",
        reply_markup=wallet_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "topup:start")
async def topup_start(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.set_state(UserTopup.entering_amount)
    await callback.message.edit_text(
        "💳 <b>Balans to'ldirish</b>\n\nSummani tanlang yoki o'zingiz kiriting:",
        reply_markup=topup_amount_kb(),
        parse_mode="HTML",
    )


@router.callback_query(UserTopup.entering_amount, F.data.startswith("topup_amt:"))
async def topup_amount_chosen(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    val = callback.data.split(":")[1]
    if val == "custom":
        await state.set_state(UserTopup.entering_amount)
        await callback.message.edit_text(
            "✏️ Summani so'mda kiriting (masalan: <code>25000</code>):",
            parse_mode="HTML",
        )
        return
    amount = int(val)
    await state.update_data(topup_amount=amount)
    await state.set_state(UserTopup.confirming)
    await callback.message.edit_text(
        f"💳 <b>{amount:,} so'm</b> to'ldirmoqchisiz?".replace(",", " "),
        reply_markup=topup_confirm_kb(amount),
        parse_mode="HTML",
    )


@router.message(UserTopup.entering_amount)
async def topup_amount_text(message: Message, state: FSMContext):
    try:
        amount = int(message.text.strip().replace(" ", "").replace(",", ""))
        if amount < MIN_TOPUP:
            await message.answer(
                f"❌ Minimal summa: <b>{MIN_TOPUP:,} so'm</b>".replace(",", " "),
                parse_mode="HTML",
            )
            return
    except ValueError:
        await message.answer("❌ Faqat raqam kiriting:")
        return
    await state.update_data(topup_amount=amount)
    await state.set_state(UserTopup.confirming)
    await message.answer(
        f"💳 <b>{amount:,} so'm</b> to'ldirmoqchisiz?".replace(",", " "),
        reply_markup=topup_confirm_kb(amount),
        parse_mode="HTML",
    )


@router.callback_query(UserTopup.confirming, F.data == "topup_confirm")
async def topup_confirmed(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    amount = data.get("topup_amount", 0)
    cards = await db.get_active_cards()
    if not cards:
        await state.clear()
        await callback.message.edit_text(
            "❌ Hozirda karta mavjud emas. Admin bilan bog'laning.",
        )
        return
    card_text = "\n".join([
        f"💳 <code>{c['card_number']}</code>"
        + (f" — {c['owner_name']}" if c.get("owner_name") else "")
        for c in cards
    ])
    await state.set_state(UserTopup.waiting_proof)
    await callback.message.edit_text(
        f"💳 <b>{amount:,} so'm</b> quyidagi kartaga o'tkazing:\n\n".replace(",", " ")
        + card_text
        + "\n\n✅ To'lov cheki yoki skrinshotni yuboring:",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "topup_cancel")
async def topup_cancelled(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await callback.message.edit_text("❌ To'ldirish bekor qilindi.")


@router.message(UserTopup.waiting_proof, F.photo | F.document)
async def topup_proof(message: Message, state: FSMContext, bot: Bot):
    from app.config import ADMIN_IDS
    from app.keyboards import admin_topup_request_kb
    data = await state.get_data()
    amount = data.get("topup_amount", 0)
    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    req_id = await db.create_topup_request(message.from_user.id, amount, file_id)
    await state.clear()
    await message.answer(
        f"✅ Chekingiz yuborildi! Admin tasdiqlashini kuting.\n"
        f"📋 So'rov: <b>#{req_id}</b>",
        reply_markup=main_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )
    user = await db.get_user(message.from_user.id)
    name = user.get("first_name") or user.get("username") or str(message.from_user.id)
    notify = (
        f"💳 <b>Yangi to'lov so'rovi #{req_id}</b>\n\n"
        f"👤 {name} (<code>{message.from_user.id}</code>)\n"
        f"💵 <b>{amount:,} so'm</b>".replace(",", " ")
    )
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, notify,
                                   reply_markup=admin_topup_request_kb(req_id),
                                   parse_mode="HTML")
            if message.photo:
                await bot.send_photo(admin_id, file_id)
            else:
                await bot.send_document(admin_id, file_id)
        except Exception:
            pass


@router.message(UserTopup.waiting_proof)
async def topup_proof_wrong(message: Message):
    await message.answer("⚠️ Iltimos, chek rasmi yoki hujjat yuboring.")


# ══════════════════════════════════════════════════════════════════════════════
# YORDAM
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == MAIN_MENU_SUPPORT)
async def show_support(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("📩 Yordam turi tanlang:", reply_markup=support_type_kb())


@router.callback_query(F.data.startswith("support:"))
async def support_type_chosen(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    req_type = callback.data.split(":")[1]
    type_labels = {
        "complaint": "😠 Shikoyat",
        "suggestion": "💡 Taklif",
        "add_work": "📚 Asar qo'shish so'rovi",
    }
    await state.set_state(UserSupport.entering_message)
    await state.update_data(support_type=req_type)
    label = type_labels.get(req_type, "Yordam")
    await callback.message.edit_text(f"{label}\n\nXabaringizni yozing:")


@router.message(UserSupport.entering_message)
async def support_message(message: Message, state: FSMContext):
    data = await state.get_data()
    req_type = data.get("support_type", "other")
    await db.create_support_request(message.from_user.id, req_type, message.text)
    await state.clear()
    await message.answer(
        "✅ Xabaringiz yuborildi. Tez orada javob beramiz!",
        reply_markup=main_menu_kb(message.from_user.id),
    )


# ══════════════════════════════════════════════════════════════════════════════
# NAVIGATSIYA
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "nav:main")
async def nav_main(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await callback.message.answer(
        "🏠 Asosiy menyu",
        reply_markup=main_menu_kb(callback.from_user.id),
    )
