"""
admin.py — Admin panel handlerlari (to'liq versiya).

Oqimlar:
  📦 Yangi asar qo'shish → tur → janr → nom → darhol saqlash
  📤 Fayllar yuklash    → asar nomi yoziladi → fayllar → OCR → tasdiqlash → kutubxona
  🔄 Tarjima            → fayl yuboriladi → MangaTranslate API → natija qaytariladi
  ➕ Bob qo'shish       → asar tanlanadi → fayl → OCR → raqam

Xavfsizlik:
  - Har bir handler boshida is_admin() tekshiruvi
  - Fayllar faqat adminga yuboriladi, foydalanuvchiga chiqmaydi
  - Bulk upload: vaqtincha (pending_bulk) saqlanadi, tasdiqlashdan keyin kutubxonaga o'tadi
"""

import asyncio
import io
import logging
import uuid
from typing import Any

from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import InlineKeyboardMarkup

import app.db as db
from app.states import (
    AdminAddChapter, AdminAddWorkFromChannel, AdminBulkUpload,
    AdminSmartScan, AdminTranslate, AdminCardAdd, AdminPriceEdit,
    AdminBroadcast, AdminSupportReply, AdminAddChannel, AdminDraftAttach, AdminManualUpload,
)
from app.keyboards import (
    admin_main_kb, admin_works_kb, admin_work_detail_kb,
    admin_genre_edit_kb, admin_type_select_kb, admin_genre_multiselect_kb,
    admin_chapter_upload_kb, admin_bulk_upload_kb, bulk_confirm_kb,
    admin_cards_kb, admin_topup_request_kb, admin_users_kb,
    admin_del_chapters_kb, prices_kb, back_to_admin_kb,
    admin_manual_collect_kb, admin_manual_action_kb, support_request_kb,
    admin_support_categories_kb,
    admin_works_paged_kb
)
from app.config import ADMIN_IDS
from app.constants import TYPE_OPTIONS, GENRE_OPTIONS
from app.utils import format_chapter_num
from app.mangatranslate import translate_file
from app.pdf_processor import PdfProcessor, BatchResult

logger = logging.getLogger(__name__)
router = Router()
USERS_PER_PAGE = 20


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


# ══════════════════════════════════════════════════════════════════════════════
# KIRISH
# ══════════════════════════════════════════════════════════════════════════════

@router.message(F.text == "Admin")
@router.message(Command("admin"))
async def admin_entry(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer("🛠 Admin panel:", reply_markup=admin_main_kb())


@router.callback_query(F.data == "adm:main")
async def adm_main(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q", show_alert=True)
        return
    await callback.answer()
    await state.clear()
    try:
        await callback.message.edit_text("🛠 Admin panel:", reply_markup=admin_main_kb())
    except Exception:
        await callback.message.answer("🛠 Admin panel:", reply_markup=admin_main_kb())


@router.callback_query(F.data == "adm:draft_attach")
async def adm_draft_attach(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await callback.message.edit_text(
        "ℹ️ Draft qo'shish hozircha tayyor emas.",
        reply_markup=back_to_admin_kb(),
    )


@router.callback_query(F.data == "adm:diagnose")
async def adm_diagnose(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    try:
        await callback.answer()
    except Exception:
        pass
    errors = []
    try:
        total_works = await db.count_works()
        total_chapters = await db.count_chapters_total()
    except Exception as e:
        errors.append(f"DB xatosi: {e}")
        total_works = total_chapters = 0
    try:
        p1 = await db.get_setting("price_ordinary", "2000")
    except Exception as e:
        errors.append(f"Narx sozlamasi: {e}")
        p1 = "?"
    try:
        _ = admin_main_kb()
        _ = prices_kb()
    except Exception as e:
        errors.append(f"Tugma generatsiya: {e}")
    text = (
        "🧪 <b>Diagnostika</b>\n\n"
        f"📚 Asarlar: <b>{total_works}</b>\n"
        f"📖 Boblar: <b>{total_chapters}</b>\n"
        f"💵 Standart narx: <b>{p1}</b>\n"
    )
    if errors:
        text += "\n⚠️ Topilgan muammolar:\n" + "\n".join(f"• {e}" for e in errors)
    else:
        text += "\n✅ Hammasi joyida."
    await callback.message.edit_text(text, reply_markup=back_to_admin_kb(), parse_mode="HTML")


# ══════════════════════════════════════════════════════════════════════════════
# PROFIL
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:profile")
async def adm_profile(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    u = callback.from_user
    name = u.first_name or "—"
    username = f"@{u.username}" if u.username else "—"
    text = (
        f"👤 <b>Admin profil</b>\n\n"
        f"Ism: <b>{name}</b>\n"
        f"Username: {username}\n"
        f"ID: <code>{u.id}</code>"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Orqaga", callback_data="adm:main")
    await callback.message.edit_text(text, reply_markup=builder.as_markup(),
                                     parse_mode="HTML")





# ══════════════════════════════════════════════════════════════════════════════
# FOYDALANUVCHILAR
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:users")
async def adm_users(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await _show_users_page(callback, 0)


@router.callback_query(F.data.startswith("adm:users_page:"))
async def adm_users_page(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        page = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return
    if page < 0:
        page = 0
    await _show_users_page(callback, page)


async def _show_users_page(callback: CallbackQuery, page: int):
    all_users = await db.get_all_users()
    total = len(all_users)
    start = page * USERS_PER_PAGE
    page_users = all_users[start: start + USERS_PER_PAGE]
    await callback.message.edit_text(
        f"👥 <b>Foydalanuvchilar</b> ({total} ta):",
        reply_markup=admin_users_kb(page_users, page, total, USERS_PER_PAGE),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:user_profile:"))
async def adm_user_profile(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        user_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri ID", show_alert=True)
        return
    user = await db.get_user(user_id)
    if not user:
        await callback.answer("User topilmadi", show_alert=True)
        return
    name = user.get("first_name") or user.get("username") or str(user_id)
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Orqaga", callback_data="adm:users")
    await callback.message.edit_text(
        f"👤 <b>{name}</b>\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"💰 Balans: <b>{user['balance']:,.0f} so'm</b>\n"
        f"📅 Oxirgi faollik: {user.get('last_seen', '—')}",
        reply_markup=builder.as_markup(),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# KUTUBXONA (ADMIN KO'RISHI)
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:library")
async def adm_library(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    works = await db.get_works(is_adult=False)
    if not works:
        await callback.message.edit_text("📭 Hali asar yo'q.",
                                         reply_markup=back_to_admin_kb())
        return
    await callback.message.edit_text(
        f"📂 <b>Kutubxona</b> ({len(works)} ta asar):",
        reply_markup=admin_works_paged_kb(
            works, page=0, per_page=20, back_cb="adm:main",
            action_prefix="adm:work_detail", page_cb_prefix="adm:lib_page"
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm:library_adult")
async def adm_library_adult(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    works = await db.get_works(is_adult=True)
    if not works:
        await callback.message.edit_text("📭 18+ asar yo'q.",
                                         reply_markup=back_to_admin_kb())
        return
    await callback.message.edit_text(
        f"🔞 <b>18+ Kutubxona</b> ({len(works)} ta asar):",
        reply_markup=admin_works_paged_kb(
            works, page=0, per_page=20, back_cb="adm:main",
            action_prefix="adm:work_detail", page_cb_prefix="adm:lib_page_adult"
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:lib_page:"))
async def adm_lib_page(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        page = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return
    if page < 0:
        page = 0
    works = await db.get_works(is_adult=False)
    await callback.message.edit_text(
        f"📂 <b>Kutubxona</b> ({len(works)} ta asar):",
        reply_markup=admin_works_paged_kb(
            works, page=page, per_page=20, back_cb="adm:main",
            action_prefix="adm:work_detail", page_cb_prefix="adm:lib_page"
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:lib_page_adult:"))
async def adm_lib_page_adult(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        page = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return
    if page < 0:
        page = 0
    works = await db.get_works(is_adult=True)
    await callback.message.edit_text(
        f"🔞 <b>18+ Kutubxona</b> ({len(works)} ta asar):",
        reply_markup=admin_works_paged_kb(
            works, page=page, per_page=20, back_cb="adm:main",
            action_prefix="adm:work_detail", page_cb_prefix="adm:lib_page_adult"
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:work_detail:"))
async def adm_work_detail(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        work_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri ID", show_alert=True)
        return
    work = await db.get_work(work_id)
    if not work:
        await callback.answer("Topilmadi", show_alert=True)
        return
    genres = await db.get_work_genres(work_id)
    chapters = await db.get_chapters(work_id)
    adult_str = "🔞 Ha" if work["is_adult"] else "Yo'q"
    await callback.message.edit_text(
        f"📚 <b>{work['title']}</b>\n"
        f"🆔 ID: <code>{work_id}</code>\n\n"
        f"🏷 Tur: {work.get('type', '—')}\n"
        f"🏷 Janrlar: {', '.join(genres) or '—'}\n"
        f"📖 Boblar: <b>{len(chapters)}</b> ta\n"
        f"💵 Narx: <b>{work['price_per_chapter']:,.0f} so'm</b> / bob\n"
        f"🔞 18+: {adult_str}",
        reply_markup=admin_work_detail_kb(work_id),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:renumber_work:"))
async def adm_renumber_work(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        _ = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri ID", show_alert=True)
        return
    await callback.message.edit_text(
        "ℹ️ Bu funksiya vaqtincha o'chirilgan.",
        reply_markup=back_to_admin_kb(),
    )


# ══════════════════════════════════════════════════════════════════════════════
# YANGI ASAR QO'SHISH: tur → janr → nom → darhol saqlash
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.in_({"adm:chan_add", "adm:chan_add_adult"}))
async def adm_chan_add(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    is_adult = (callback.data == "adm:chan_add_adult")
    await state.set_state(AdminAddWorkFromChannel.picking_type)
    await state.update_data(is_adult=is_adult, selected_genres=[])
    await callback.message.edit_text(
        "📦 <b>Yangi asar</b>\n\n1️⃣ Turni tanlang:",
        reply_markup=admin_type_select_kb("adm_nw_type", back_cb="adm:main"),
        parse_mode="HTML",
    )


@router.callback_query(AdminAddWorkFromChannel.picking_type,
                       F.data.startswith("adm_nw_type:"))
async def adm_nw_type(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_type = callback.data.split(":")[1]
    await state.update_data(work_type=work_type)
    await state.set_state(AdminAddWorkFromChannel.picking_genres)
    data = await state.get_data()
    await callback.message.edit_text(
        f"📦 <b>Yangi asar</b>\n✅ Tur: <b>{work_type}</b>\n\n"
        f"2️⃣ Janrlarni tanlang (bir yoki ko'p):",
        reply_markup=admin_genre_multiselect_kb(
            "adm_nw_genre", data.get("selected_genres", []), back_cb="adm:chan_add"),
        parse_mode="HTML",
    )


@router.callback_query(AdminAddWorkFromChannel.picking_genres,
                       F.data.startswith("adm_nw_genre:"))
async def adm_nw_genre(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    part = callback.data.split(":")[1]
    data = await state.get_data()
    selected = data.get("selected_genres", [])

    if part == "DONE":
        if not selected:
            await callback.answer("⚠️ Kamida 1 ta janr tanlang!", show_alert=True)
            return
        await callback.answer()
        await state.set_state(AdminAddWorkFromChannel.entering_title)
        await callback.message.edit_text(
            f"📦 <b>Yangi asar</b>\n"
            f"✅ Tur: <b>{data.get('work_type')}</b>\n"
            f"✅ Janrlar: <b>{', '.join(selected)}</b>\n\n"
            f"3️⃣ Asar nomini yozing:",
            parse_mode="HTML",
        )
        return

    try:
        idx = int(part)
        genre = GENRE_OPTIONS[idx]
    except (ValueError, IndexError):
        genre = part

    # Toggle janr
    if genre in selected:
        selected.remove(genre)
    else:
        selected.append(genre)
    await state.update_data(selected_genres=selected)
    await callback.answer()
    await callback.message.edit_reply_markup(
        reply_markup=admin_genre_multiselect_kb(
            "adm_nw_genre", selected, back_cb="adm:chan_add")
    )


@router.message(AdminAddWorkFromChannel.entering_title)
async def adm_nw_title(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    title = message.text.strip()
    if not title:
        await message.answer("❌ Nom bo'sh bo'lmasin. Qayta yozing:")
        return
    data = await state.get_data()
    is_adult = data.get("is_adult", False)
    work_type = data.get("work_type", "Manhwa")
    genres = data.get("selected_genres", [])
    price = float(await db.get_setting(
        "price_adult" if is_adult else "price_ordinary", "2000"))
    work_id = await db.create_work(title, work_type, genres, is_adult=is_adult,
                                   price=price)
    await state.clear()
    adult_mark = " 🔞" if is_adult else ""
    await message.answer(
        f"✅ <b>{title}</b>{adult_mark} qo'shildi!\n"
        f"🆔 Asar ID: <code>{work_id}</code>\n"
        f"🏷 Tur: {work_type}\n"
        f"🏷 Janrlar: {', '.join(genres)}\n"
        f"💵 Narx: {price:,.0f} so'm / bob",
        reply_markup=admin_work_detail_kb(work_id),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# ASARNI O'CHIRISH / TOGGLE 18+
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("adm:del_work_confirm:"))
async def adm_del_work_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[2])
    work = await db.get_work(work_id)
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Ha, o'chirish", callback_data=f"adm:del_work:{work_id}")
    builder.button(text="❌ Yo'q", callback_data=f"adm:work_detail:{work_id}")
    builder.adjust(2)
    await callback.message.edit_text(
        f"❌ <b>{work['title']}</b> ni o'chirmoqchimisiz?\n"
        f"Barcha boblar ham o'chadi!",
        reply_markup=builder.as_markup(),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:del_work:"))
async def adm_del_work(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[2])
    await db.delete_work(work_id)
    await callback.message.edit_text("✅ Asar o'chirildi.",
                                     reply_markup=back_to_admin_kb())


@router.callback_query(F.data.startswith("adm:work_toggle_adult:"))
async def adm_toggle_adult(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[2])
    work = await db.get_work(work_id)
    new_val = 0 if work["is_adult"] else 1
    await db.update_work_adult(work_id, new_val)
    status = "🔞 18+ belgilandi" if new_val else "✅ Oddiy belgilandi"
    await callback.answer(status, show_alert=True)
    # Refresh
    work = await db.get_work(work_id)
    genres = await db.get_work_genres(work_id)
    chapters = await db.get_chapters(work_id)
    yes = 'Ha'
    no = 'Yo\'q'
    await callback.message.edit_text(
        f"📚 <b>{work['title']}</b>\n\n"
        f"🏷 Tur: {work.get('type', '—')}\n"
        f"🏷 Janrlar: {', '.join(genres) or '—'}\n"
        f"📖 Boblar: <b>{len(chapters)}</b> ta\n"
        f"💵 Narx: <b>{work['price_per_chapter']:,.0f} so'm</b>\n"
        f"🔞 18+: {yes if work['is_adult'] else no}",
        reply_markup=admin_work_detail_kb(work_id),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# JANR TAHRIRLASH
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("adm:work_genre_edit:"))
async def adm_work_genre_edit(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[2])
    selected = await db.get_work_genres(work_id)
    await callback.message.edit_text(
        "🏷 Janrlarni tahrirlang:",
        reply_markup=admin_genre_edit_kb(work_id, GENRE_OPTIONS, selected),
    )


@router.callback_query(F.data.startswith("adm:work_genre_toggle:"))
async def adm_work_genre_toggle(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    parts = callback.data.split(":")
    work_id = int(parts[2])
    genre = parts[3]
    selected = await db.get_work_genres(work_id)
    if genre in selected:
        selected.remove(genre)
    else:
        selected.append(genre)
    await db.set_work_genres(work_id, selected)
    await callback.answer()
    await callback.message.edit_reply_markup(
        reply_markup=admin_genre_edit_kb(work_id, GENRE_OPTIONS, selected)
    )


@router.callback_query(F.data.startswith("adm:work_genre_done:"))
async def adm_work_genre_done(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer("✅ Janrlar saqlandi", show_alert=True)
    work_id = int(callback.data.split(":")[2])
    work = await db.get_work(work_id)
    genres = await db.get_work_genres(work_id)
    chapters = await db.get_chapters(work_id)
    await callback.message.edit_text(
        f"📚 <b>{work['title']}</b>\n"
        f"🏷 Janrlar: {', '.join(genres) or '—'}\n"
        f"📖 Boblar: <b>{len(chapters)}</b> ta",
        reply_markup=admin_work_detail_kb(work_id),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# BOB O'CHIRISH
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data.startswith("adm:del_chapter_list:"))
async def adm_del_chapter_list(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    try:
        work_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("Noto'g'ri ID", show_alert=True)
        return
    chapters = await db.get_chapters(work_id)
    if not chapters:
        await callback.answer("Bob yo'q", show_alert=True)
        return
    await callback.message.edit_text(
        f"🗑 O'chirilsin bo'lgan bobni tanlang:\nJami boblar: {len(chapters)}",
        reply_markup=admin_del_chapters_kb(work_id, chapters, page=0),
    )


@router.callback_query(F.data.startswith("adm:del_chapter_page:"))
async def adm_del_chapter_page(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    parts = callback.data.split(":")
    try:
        work_id = int(parts[2])
        page = int(parts[3])
    except Exception:
        await callback.answer("Noto'g'ri sahifa", show_alert=True)
        return
    if page < 0:
        page = 0
    chapters = await db.get_chapters(work_id)
    
    await callback.message.edit_text(
        f"🗑 O'chirilsin bo'lgan bobni tanlang:\nJami boblar: {len(chapters)}",
        reply_markup=admin_del_chapters_kb(work_id, chapters, page=page),
    )


@router.callback_query(F.data.startswith("adm:del_chapter:"))
async def adm_del_chapter(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    parts = callback.data.split(":")
    work_id = int(parts[2])
    chapter_number = float(parts[3])
    page = int(parts[4]) if len(parts) > 4 else 0
    
    await db.delete_chapter(work_id, chapter_number)
    chapters = await db.get_chapters(work_id)
    if not chapters:
        await callback.message.edit_text(
            "✅ Bob o'chirildi. Boshqa bob yo'q.",
            reply_markup=admin_work_detail_kb(work_id),
        )
        return
    await callback.message.edit_text(
        f"✅ Bob {format_chapter_num(chapter_number)} o'chirildi.\nBoshqa bob tanlang:",
        reply_markup=admin_del_chapters_kb(work_id, chapters, page=page),
    )


# ══════════════════════════════════════════════════════════════════════════════
# BOB QO'SHISH (yakka fayl)
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:add_chapter")
async def adm_add_chapter(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    works = await db.get_works(is_adult=False) + await db.get_works(is_adult=True)
    if not works:
        await callback.message.edit_text("📭 Hali asar yo'q.",
                                         reply_markup=back_to_admin_kb())
        return
    await state.set_state(AdminAddChapter.picking_work)
    await callback.message.edit_text(
        "➕ Qaysi asarga bob qo'shiladi?",
        reply_markup=admin_works_kb(works, back_cb="adm:main"),
    )


@router.callback_query(F.data.startswith("adm:add_chapter_work:"))
async def adm_add_chapter_work(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[2])
    work = await db.get_work(work_id)
    await state.set_state(AdminAddChapter.collecting_pages)
    await state.update_data(work_id=work_id, uploaded_files=[])
    await callback.message.edit_text(
        f"➕ <b>{work['title']}</b>\n\n"
        f"PDF fayl(lar) yuboring.\n"
        f"Tugatgach ✅ Tugatish bosing.",
        reply_markup=admin_chapter_upload_kb(back_cb=f"adm:work_detail:{work_id}"),
        parse_mode="HTML",
    )


@router.callback_query(AdminAddChapter.picking_work, F.data.startswith("adm:work_detail:"))
async def adm_pick_work_for_chapter(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[2])
    work = await db.get_work(work_id)
    await state.set_state(AdminAddChapter.collecting_pages)
    await state.update_data(work_id=work_id, uploaded_files=[])
    await callback.message.edit_text(
        f"➕ <b>{work['title']}</b>\n\nPDF fayllarni yuboring:",
        reply_markup=admin_chapter_upload_kb(back_cb="adm:add_chapter"),
        parse_mode="HTML",
    )


@router.message(AdminAddChapter.collecting_pages, F.document | F.photo)
async def adm_receive_chapter_file(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    files = data.get("uploaded_files", [])
    if message.document:
        files.append({"file_id": message.document.file_id,
                      "file_type": "document",
                      "filename": message.document.file_name or "file.pdf"})
    elif message.photo:
        files.append({"file_id": message.photo[-1].file_id,
                      "file_type": "photo",
                      "filename": "image.jpg"})
    await state.update_data(uploaded_files=files)
    # Faqat har 5 faylda xabar (chat to'lib ketmasin)
    if len(files) == 1 or len(files) % 5 == 0:
        await message.answer(
            f"📥 Qabul qilindi: <b>{len(files)}</b> ta fayl.",
            reply_markup=admin_chapter_upload_kb(),
            parse_mode="HTML",
        )


@router.callback_query(AdminAddChapter.collecting_pages, F.data == "adm:chapter_done")
async def adm_chapter_done(callback: CallbackQuery, state: FSMContext, bot: Bot):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    data = await state.get_data()
    work_id = data.get("work_id")
    files = data.get("uploaded_files", [])
    if not files:
        await callback.message.answer("❌ Hech fayl yuborilmadi.")
        return
        
    # Fayllar sonini tekshiramiz. Agar fayllar ko'p bo'lsa, OCR qilinmasligi kerak.
    # Bu faqat yakka tartibda bob qo'shish uchun.
    # Manual Upload oqimi umuman boshqa joyda (adm_mu_receive_file).
    
    await callback.message.answer(
        f"⏳ <b>{len(files)}</b> ta fayl OCR ga yuborilmoqda...",
        parse_mode="HTML",
    )
    
    # OCR jarayoni...
    # Agar OCR ishlamasa (401 error), demak API kalit yo'q yoki limit tugagan.
    # Bunday holda qo'lda kiritishga o'tkazish kerak.
    
    try:
        undetected = await _process_files_queue(bot, callback.message, work_id, files)
    except Exception as e:
        logger.error(f"OCR Error: {e}")
        # OCR o'xshamasa, shunchaki birinchi faylni olib qo'lda kiritishga o'tamiz
        undetected = []
        for i, f in enumerate(files):
            f['index'] = i
            undetected.append(f)
            
    if undetected:
        await state.update_data(undetected_files=undetected, current_undetected_idx=0)
        await state.set_state(AdminAddChapter.entering_chapter_number)
        f = undetected[0]
        await callback.message.answer(
            f"❓ <b>{f['filename']}</b> — bob raqami aniqlanmadi (OCR xato).\n"
            f"Raqam kiriting yoki <code>skip</code>:",
            parse_mode="HTML",
        )
    else:
        await state.clear()
        await callback.message.answer("✅ Barcha boblar qo'shildi!",
                                      reply_markup=back_to_admin_kb())


@router.message(AdminAddChapter.entering_chapter_number)
async def adm_enter_chapter_number(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = message.text.strip().lower()
    data = await state.get_data()
    undetected = data.get("undetected_files", [])
    idx = data.get("current_undetected_idx", 0)
    work_id = data.get("work_id")
    f = undetected[idx]

    if text != "skip":
        try:
            num = float(text.replace(",", "."))
        except ValueError:
            await message.answer("❌ Raqam yoki <code>skip</code> yozing:",
                                 parse_mode="HTML")
            return
        await db.add_chapter(work_id, num, f["file_id"], f["file_type"])
        await message.answer(
            f"✅ Bob <b>{format_chapter_num(num)}</b> qo'shildi.",
            parse_mode="HTML",
        )
    else:
        await message.answer(f"⏭ O'tkazildi.")

    idx += 1
    if idx < len(undetected):
        await state.update_data(current_undetected_idx=idx)
        nf = undetected[idx]
        await message.answer(
            f"❓ <b>{nf['filename']}</b> — bob raqami aniqlanmadi.\n"
            f"Raqam kiriting yoki <code>skip</code>:",
            parse_mode="HTML",
        )
    else:
        await state.clear()
        await message.answer("✅ Barcha boblar qo'shildi!",
                             reply_markup=back_to_admin_kb())


# ══════════════════════════════════════════════════════════════════════════════
# QO'LDA RAQAM KIRITISH
#
# Oqim:
#   1. Tur → Janr → Nom
#   2. Fayllarni barchasini yuklaydi (50-100 ta)
#   3. "Tugatish" bosiladi
#   4. Bot har bir faylni birin-ketin yuboradi → admin raqam kiritadi
#   5. Hammasi kiritilgach → kutubxonaga qo'shiladi
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:manual_upload")
async def adm_manual_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.clear()
    await state.set_state(AdminManualUpload.picking_action)
    await state.update_data(selected_genres=[], manual_files=[])
    await callback.message.edit_text(
        "✍️ <b>Qo'lda raqam kiritish</b>\n\n"
        "Qanday amalni bajarasiz?",
        reply_markup=admin_manual_action_kb(),
        parse_mode="HTML",
    )


@router.callback_query(AdminManualUpload.picking_action, F.data.startswith("adm_mu_action:"))
async def adm_manual_action_chosen(callback: CallbackQuery, state: FSMContext):
    action = callback.data.split(":")[1]
    await callback.answer()
    if action == "new":
        await state.set_state(AdminManualUpload.picking_type)
        await callback.message.edit_text(
            "✍️ <b>Qo'lda raqam kiritish (Yangi asar)</b>\n\n"
            "1️⃣ Turni tanlang:",
            reply_markup=admin_type_select_kb("adm_mu_type", back_cb="adm:manual_upload"),
            parse_mode="HTML",
        )
    else:
        # Mavjud asarlar ro'yxatini ko'rsatish
        works = await db.get_works(is_adult=False) + await db.get_works(is_adult=True)
        if not works:
            await callback.message.edit_text(
                "📭 Hali asar yo'q. Avval asar qo'shing.",
                reply_markup=back_to_admin_kb()
            )
            return
        await state.set_state(AdminManualUpload.picking_existing_work)
        await callback.message.edit_text(
            "📚 <b>Mavjud asarga davom etish</b>\n\n"
            "Qaysi asarga bob qo'shiladi?",
            reply_markup=admin_works_kb(
                works,
                back_cb="adm:manual_upload",
                action_prefix="adm:mu_existing"
            ),
            parse_mode="HTML"
        )


@router.callback_query(AdminManualUpload.picking_existing_work, F.data.startswith("adm:mu_existing:"))
async def adm_mu_existing_work_chosen(callback: CallbackQuery, state: FSMContext):
    work_id = int(callback.data.split(":")[2])
    work = await db.get_work(work_id)
    await callback.answer()
    
    await state.update_data(
        work_id=work_id,
        work_title=work["title"],
        is_existing=True
    )
    
    manual_upload_cache[callback.from_user.id] = []
    await state.set_state(AdminManualUpload.collecting)
    
    await callback.message.edit_text(
        f"✅ <b>{work['title']}</b> tanlandi.\n\n"
        f"Endi barcha PDF fayllarni yuboring (bir yoki ko'p).\n"
        f"Hammasi yuklanib bo'lgach <b>Tugatish</b> tugmasini bosing.",
        reply_markup=admin_manual_collect_kb(),
        parse_mode="HTML",
    )


@router.callback_query(AdminManualUpload.picking_type, F.data.startswith("adm_mu_type:"))
async def adm_mu_type(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_type = callback.data.split(":")[1]
    await state.update_data(work_type=work_type)
    await state.set_state(AdminManualUpload.picking_genres)
    data = await state.get_data()
    await callback.message.edit_text(
        f"✍️ <b>Qo'lda raqam kiritish</b>\n"
        f"✅ Tur: <b>{work_type}</b>\n\n"
        f"2️⃣ Janrlarni tanlang:",
        reply_markup=admin_genre_multiselect_kb(
            "adm_mu_genre", data.get("selected_genres", []), back_cb="adm:manual_upload"),
        parse_mode="HTML",
    )


@router.callback_query(AdminManualUpload.picking_genres, F.data.startswith("adm_mu_genre:"))
async def adm_mu_genre(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    part = callback.data.split(":")[1]
    data = await state.get_data()
    selected = data.get("selected_genres", [])

    if part == "DONE":
        if not selected:
            await callback.answer("⚠️ Kamida 1 ta janr tanlang!", show_alert=True)
            return
        await callback.answer()
        await state.set_state(AdminManualUpload.entering_title)
        await callback.message.edit_text(
            f"✍️ <b>Qo'lda raqam kiritish</b>\n"
            f"✅ Tur: <b>{data.get('work_type')}</b>\n"
            f"✅ Janrlar: <b>{', '.join(selected)}</b>\n\n"
            f"3️⃣ Asar nomini yozing:",
            parse_mode="HTML",
        )
        return
        
    try:
        idx = int(part)
        genre = GENRE_OPTIONS[idx]
    except (ValueError, IndexError):
        # Agar eski nomli callback bo'lsa yoki xato bo'lsa
        genre = part
        if genre not in GENRE_OPTIONS:
            await callback.answer("❌ Noto'g'ri janr ma'lumoti", show_alert=True)
            return

    if genre in selected:
        selected.remove(genre)
    else:
        selected.append(genre)
    await state.update_data(selected_genres=selected)
    await callback.answer()
    await callback.message.edit_reply_markup(
        reply_markup=admin_genre_multiselect_kb(
            "adm_mu_genre", selected, back_cb="adm:manual_upload")
    )


@router.message(AdminManualUpload.entering_title)
async def adm_mu_title(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    title = message.text.strip()
    if not title:
        await message.answer("❌ Nom bo'sh bo'lmasin. Qayta yozing:")
        return
    await state.update_data(work_title=title)
    
    # Fayllar keshini tozalash (yangi asar uchun)
    manual_upload_cache[message.from_user.id] = []
    
    await state.set_state(AdminManualUpload.collecting)
    await message.answer(
        f"✅ <b>{title}</b>\n\n"
        f"Endi barcha PDF fayllarni yuboring (bir yoki ko'p).\n"
        f"Hammasi yuklanib bo'lgach <b>Tugatish</b> tugmasini bosing.",
        reply_markup=admin_manual_collect_kb(),
        parse_mode="HTML",
    )


# O'ta tezkor keladigan media group fayllarini xotirada xavfsiz yig'ish uchun cache
manual_upload_cache = {}

# Media guruhlarini bitta qilib ushlab qolish uchun lock va timerlar
media_group_locks = {}
media_group_timers = {}

@router.message(AdminManualUpload.collecting, F.document | F.photo)
async def adm_mu_receive_file(message: Message, state: FSMContext, bot: Bot):
    if not is_admin(message.from_user.id):
        return
        
    uid = message.from_user.id
    if uid not in manual_upload_cache:
        manual_upload_cache[uid] = []
        
    if uid not in media_group_locks:
        media_group_locks[uid] = asyncio.Lock()

    async with media_group_locks[uid]:
        if message.document:
            manual_upload_cache[uid].append({
                "file_id":   message.document.file_id,
                "file_type": "document",
                "filename":  message.document.file_name or f"fayl_{len(manual_upload_cache[uid])+1}.pdf",
            })
        else:
            manual_upload_cache[uid].append({
                "file_id":   message.photo[-1].file_id,
                "file_type": "photo",
                "filename":  f"rasm_{len(manual_upload_cache[uid])+1}.jpg",
            })
            
        n = len(manual_upload_cache[uid])
        
        # Eski taymerni bekor qilish
        if uid in media_group_timers:
            try:
                media_group_timers[uid].cancel()
            except Exception:
                pass
            media_group_timers.pop(uid, None)
            
        # Yangi taymer qo'yish (2 soniya ichida boshqa fayl kelmasa, xabar yuboramiz)
        async def send_status():
            await asyncio.sleep(2.0)
            async with media_group_locks[uid]:
                current_n = len(manual_upload_cache.get(uid, []))
                if current_n > 0:
                    await bot.send_message(
                        chat_id=message.chat.id,
                        text=f"📥 <b>{current_n}</b> ta fayl qabul qilindi. Yana yuboring yoki davom eting...",
                        reply_markup=admin_manual_collect_kb(),
                        parse_mode="HTML"
                    )
        
        media_group_timers[uid] = asyncio.create_task(send_status())


async def _mu_send_next(msg, bot: Bot, state: FSMContext):
    """Navbatdagi faylni yuboradi va raqam so'raydi."""
    data = await state.get_data()
    files = data.get("manual_files", [])
    idx = data.get("review_idx", 0)

    if idx >= len(files):
        # Hammasi ko'rildi — saqlash
        await _mu_save_all(msg, state)
        return

    f = files[idx]
    caption = (
        f"📄 <b>{idx+1}/{len(files)}</b> — {f['filename']}\n\n"
        f"Bob raqamini kiriting:\n"
        f"<i>Masalan: 7 yoki 1.5 yoki 0</i>\n\n"
        f"O'tkazish uchun: <code>skip</code>"
    )
    
    try:
        if f["file_type"] == "photo":
            await bot.send_photo(msg.chat.id, f["file_id"],
                                 caption=caption, parse_mode="HTML")
        else:
            await bot.send_document(msg.chat.id, f["file_id"],
                                    caption=caption, parse_mode="HTML")
    except Exception as e:
        # Fayl yuborilmasa — matn bilan davom etamiz
        await msg.answer(
            f"📄 <b>{idx+1}/{len(files)}</b> — {f['filename']}\n"
            f"(Fayl ko'rsatishda xato: {e})\n\n"
            f"Bob raqamini kiriting yoki <code>skip</code>:",
            parse_mode="HTML",
        )


@router.callback_query(AdminManualUpload.collecting, F.data == "adm:manual_finish")
async def adm_mu_finish_collect(callback: CallbackQuery, state: FSMContext, bot: Bot):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    
    uid = callback.from_user.id
    # Keshdan fayllarni olamiz
    files = manual_upload_cache.get(uid, [])

    if not files:
        await callback.message.answer("❌ Hech fayl yuklanmadi. Avval fayl yuboring.")
        return

    # To'plangan fayllarni endi state ga ishonchli tarzda o'tkazamiz
    await state.update_data(manual_files=files, review_idx=0, reviewed_files=[])
    manual_upload_cache.pop(uid, None) # keshni tozalaymiz
    
    await state.set_state(AdminManualUpload.reviewing)

    await callback.message.answer(
        f"✅ <b>{len(files)}</b> ta fayl qabul qilindi.\n\n"
        f"Endi har birini ko'rib raqam kiriting 👇",
        parse_mode="HTML",
    )
    # Birinchi faylni yuborish
    await _mu_send_next(callback.message, bot, state)


@router.message(AdminManualUpload.reviewing)
async def adm_mu_review_num(message: Message, state: FSMContext, bot: Bot):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    files = data.get("manual_files", [])
    idx = data.get("review_idx", 0)
    reviewed = data.get("reviewed_files", [])
    text = message.text.strip().lower()

    if text != "skip":
        try:
            num = float(text.replace(",", "."))
            if num < 0 or num > 9999:
                raise ValueError
        except ValueError:
            await message.answer(
                "❌ Noto'g'ri raqam. Qayta kiriting:\n"
                "<i>Masalan: 7, 1.5, 0</i>\n"
                "O'tkazish: <code>skip</code>",
                parse_mode="HTML",
            )
            return
            
        # Raqam qabul qilindi - Duplikatlarni tekshiramiz
        is_existing = data.get("is_existing", False)
        work_id = data.get("work_id")
        
        # 1. Hozirgi sessiyada kiritilganlar ichida bormi?
        if any(r["chapter"] == num for r in reviewed):
            await message.answer("⚠️ Bu raqamni hozirgina kiritdingiz! Boshqa raqam kiriting:")
            return
            
        # 2. Bazada bormi? (Agar mavjud asarga qo'shilayotgan bo'lsa)
        if is_existing and work_id:
            existing_chapter = await db.get_chapter(work_id, num)
            if existing_chapter:
                await message.answer("⚠️ Bu bob asarda allaqachon mavjud! Boshqa raqam kiriting:")
                return
                
        f = files[idx].copy()
        f["chapter"] = num
        reviewed.append(f)
        label = str(int(num)) if num == int(num) else str(num)
        await message.answer(f"✅ Bob <b>{label}</b> saqlandi.", parse_mode="HTML")
    else:
        await message.answer("⏭ O'tkazildi.")

    # Keyingi faylga o'tish
    await state.update_data(review_idx=idx + 1, reviewed_files=reviewed)
    await _mu_send_next(message, bot, state)


async def _mu_save_all(msg, state: FSMContext):
    """Barcha ko'rilgan fayllarni kutubxonaga saqlaydi."""
    data = await state.get_data()
    reviewed = data.get("reviewed_files", [])
    work_title = data.get("work_title", "Nomsiz")
    work_type = data.get("work_type", "Manhwa")
    genres = data.get("selected_genres", [])
    total_files = len(data.get("manual_files", []))
    is_existing = data.get("is_existing", False)
    work_id = data.get("work_id")

    if not reviewed:
        await state.clear()
        await msg.answer(
            "❌ Hech bir faylga raqam kiritilmadi. Bekor qilindi.",
            reply_markup=back_to_admin_kb(),
        )
        return

    if not is_existing:
        # Yangi asar yaratish
        price = float(await db.get_setting("price_ordinary", "2000"))
        work_id = await db.create_work(work_title, work_type, genres,
                                       is_adult=False, price=price)
    else:
        # Mavjud asarni tekshirish (ixtiyoriy, update qilinadi)
        work = await db.get_work(work_id)
        if work:
            work_type = work.get("type", "Manhwa")
            # janrlarni o'zgartirmaymiz

    # Boblarni saqlash (raqam bo'yicha tartiblab)
    saved = 0
    for f in sorted(reviewed, key=lambda x: x["chapter"]):
        await db.add_chapter(work_id, f["chapter"], f["file_id"], f["file_type"])
        saved += 1

    await state.clear()

    nums = [
        str(int(f["chapter"])) if f["chapter"] == int(f["chapter"]) else str(f["chapter"])
        for f in sorted(reviewed, key=lambda x: x["chapter"])
    ]
    preview = ", ".join(nums[:40])
    if len(nums) > 40:
        preview += f" ... ({len(nums)} ta)"

    skipped = total_files - saved

    action_text = "yangilandi" if is_existing else "kutubxonaga qo'shildi"
    
    text = (
        f"🎉 <b>{work_title}</b> {action_text}!\n\n"
        f"🆔 Asar ID: <code>{work_id}</code>\n"
        f"🏷 Tur: {work_type}\n"
    )
    if not is_existing:
        text += f"🏷 Janrlar: {', '.join(genres)}\n"
        
    text += f"✅ Saqlandi: <b>{saved}</b> ta bob\n"
    
    if skipped:
        text += f"⏭ O'tkazildi: <b>{skipped}</b> ta\n"
    text += f"\n<code>{preview}</code>"

    await msg.answer(
        text,
        reply_markup=admin_work_detail_kb(work_id),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm:manual_cancel")
async def adm_mu_cancel(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.clear()
    await callback.message.edit_text(
        "❌ Bekor qilindi.",
        reply_markup=back_to_admin_kb(),
    )


# ══════════════════════════════════════════════════════════════════════════════
# FAYLLAR YUKLASH (OCR) — YANGI OQIM
#
# Bu yerda FAQAT nom yoziladi (mavjud asarlar ichidan qidiriladi).
# Tur va janr "Yangi asar qo'shish" da kiritiladi.
# Agar asar hali yo'q bo'lsa, avval uni yaratish kerak.
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:bulk_upload")
async def adm_bulk_upload_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.clear()
    await state.set_state(AdminBulkUpload.searching_work)
    await state.update_data(
        session_id=str(uuid.uuid4())[:16],
        bulk_files=[],
    )
    await callback.message.edit_text(
        "📤 <b>Fayllar yuklash (OCR)</b>\n\n"
        "Boblarini yuklash kerak bo'lgan <b>asar nomini yozing</b>:\n"
        "<i>(Asar avval 'Yangi asar qo'shish' orqali yaratilgan bo'lishi kerak)</i>",
        reply_markup=_back_kb("adm:main"),
        parse_mode="HTML",
    )


@router.message(AdminBulkUpload.searching_work)
async def adm_bulk_search_work(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    query = message.text.strip()
    if not query:
        await message.answer("❌ Nom bo'sh bo'lmasin:")
        return
    # Barcha asarlar ichidan qidirish
    all_works = await db.get_works(is_adult=False) + await db.get_works(is_adult=True)
    found = [w for w in all_works
             if query.lower() in w["title"].lower()]
    if not found:
        await message.answer(
            f"❌ <b>{query}</b> topilmadi.\n\n"
            f"Avval asarni yaratish uchun:\n"
            f"Admin panel → 📦 Yangi asar qo'shish",
            reply_markup=_back_kb("adm:main"),
            parse_mode="HTML",
        )
        return
    if len(found) == 1:
        # Bitta topildi — darhol tanlash
        work = found[0]
        await state.update_data(work_id=work["id"], work_title=work["title"])
        await state.set_state(AdminBulkUpload.collecting_files)
        await message.answer(
            f"✅ <b>{work['title']}</b> tanlandi.\n\n"
            f"Endi PDF fayllarni yuboring (60–100 ta).\n"
            f"Hammasi yuklangach <b>FINISH</b> bosing.",
            reply_markup=admin_bulk_upload_kb(),
            parse_mode="HTML",
        )
    else:
        # Bir nechtasi topildi — tanlash
        builder = InlineKeyboardBuilder()
        for w in found[:10]:
            builder.button(text=w["title"],
                           callback_data=f"adm_bku_pick:{w['id']}")
        builder.button(text="⬅️ Orqaga", callback_data="adm:bulk_upload")
        builder.adjust(1)
        await message.answer(
            f"🔍 <b>{len(found)}</b> ta topildi. Tanlang:",
            reply_markup=builder.as_markup(),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm_bku_pick:"))
async def adm_bulk_pick_work(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    work_id = int(callback.data.split(":")[1])
    work = await db.get_work(work_id)
    await state.update_data(work_id=work_id, work_title=work["title"])
    await state.set_state(AdminBulkUpload.collecting_files)
    await callback.message.edit_text(
        f"✅ <b>{work['title']}</b> tanlandi.\n\n"
        f"PDF fayllarni yuboring (60–100 ta).\n"
        f"Hammasi yuklangach <b>FINISH</b> bosing.",
        reply_markup=admin_bulk_upload_kb(),
        parse_mode="HTML",
    )


@router.message(AdminBulkUpload.collecting_files, F.document | F.photo)
async def adm_bulk_receive_file(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    files = data.get("bulk_files", [])
    if message.document:
        files.append({
            "file_id": message.document.file_id,
            "file_type": "document",
            "filename": message.document.file_name or f"fayl_{len(files)+1}.pdf",
        })
    elif message.photo:
        files.append({
            "file_id": message.photo[-1].file_id,
            "file_type": "photo",
            "filename": f"rasm_{len(files)+1}.jpg",
        })
    await state.update_data(bulk_files=files)
    # Chat to'lib ketmasin: faqat 1, 10, 20, 50, 100 chi faylda xabar
    n = len(files)
    if n == 1 or n % 10 == 0:
        await message.answer(
            f"📥 <b>{n}</b> ta fayl navbatda. Davom eting...",
            reply_markup=admin_bulk_upload_kb(),
            parse_mode="HTML",
        )


@router.callback_query(AdminBulkUpload.collecting_files, F.data == "adm:bku_finish")
async def adm_bulk_finish(callback: CallbackQuery, state: FSMContext, bot: Bot):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    data = await state.get_data()
    files = data.get("bulk_files", [])
    work_id = data.get("work_id")
    work_title = data.get("work_title", "")
    session_id = data.get("session_id")

    if not files:
        await callback.message.answer("❌ Hech fayl yuborilmadi.")
        return

    # Barcha fayllarni vaqtincha pending_bulk ga yozish
    for f in files:
        await db.bulk_add_file(session_id, work_id,
                               f["file_id"], f["file_type"], f["filename"])

    total = len(files)
    status_msg = await callback.message.answer(
        f"⏳ <b>{work_title}</b>\n"
        f"{total} ta fayl OCR ga yuborilmoqda... 0/{total}",
        parse_mode="HTML",
    )

    session_rows = await db.bulk_get_session(session_id)
    processor = PdfProcessor()
    detected_count = 0
    unknown_rows = []

    for i, row in enumerate(session_rows):
        fname = row["filename"]
        chapter = None

        if row["file_type"] == "document" and fname.lower().endswith(".pdf"):
            try:
                pdf_bytes = await PdfProcessor._download_file(bot, row["file_id"])
                import aiohttp
                async with aiohttp.ClientSession() as sess:
                    chapter, _, _ = await processor._detect_from_pdf_bytes(
                        pdf_bytes, sess)
            except Exception as e:
                logger.error(f"[Bulk OCR] {fname}: {e}")

        if chapter is not None:
            await db.bulk_set_chapter(row["id"], chapter)
            detected_count += 1
        else:
            unknown_rows.append(row)

        # Progress: har 5 faylda yangilanadi (Telegram limit uchun)
        if (i + 1) % 5 == 0 or (i + 1) == total:
            try:
                await status_msg.edit_text(
                    f"⏳ <b>{work_title}</b>\n"
                    f"OCR: {i+1}/{total} ✅{detected_count} ❓{len(unknown_rows)}",
                    parse_mode="HTML",
                )
            except Exception:
                pass

    # Yakuniy hisobot — bitta xabar
    await callback.message.answer(
        f"📊 <b>OCR yakunlandi</b>\n\n"
        f"📁 Jami: <b>{total}</b>\n"
        f"✅ Aniqlandi: <b>{detected_count}</b>\n"
        f"❓ Aniqlanmadi: <b>{len(unknown_rows)}</b>",
        parse_mode="HTML",
    )

    if unknown_rows:
        await state.update_data(unknown_rows=unknown_rows, unknown_idx=0)
        await state.set_state(AdminBulkUpload.fixing_unknowns)
        first = unknown_rows[0]
        remain = len(unknown_rows)
        await callback.message.answer(
            f"❓ <b>{first['filename']}</b>  (<b>{remain}</b> ta qoldi)\n"
            f"Bob raqamini kiriting yoki <code>skip</code>:",
            parse_mode="HTML",
        )
    else:
        await state.set_state(AdminBulkUpload.confirming)
        await _bulk_confirm_screen(callback.message, state)


@router.message(AdminBulkUpload.fixing_unknowns)
async def adm_bulk_fix_unknown(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    unknown_rows = data.get("unknown_rows", [])
    idx = data.get("unknown_idx", 0)
    current = unknown_rows[idx]
    text = message.text.strip().lower()

    if text != "skip":
        try:
            num = float(text.replace(",", "."))
        except ValueError:
            await message.answer("❌ Raqam yoki <code>skip</code>:",
                                 parse_mode="HTML")
            return
        await db.bulk_set_chapter(current["id"], num)

    idx += 1
    if idx < len(unknown_rows):
        await state.update_data(unknown_idx=idx)
        nxt = unknown_rows[idx]
        remain = len(unknown_rows) - idx
        await message.answer(
            f"❓ <b>{nxt['filename']}</b>  (<b>{remain}</b> ta qoldi)\n"
            f"Bob raqamini kiriting yoki <code>skip</code>:",
            parse_mode="HTML",
        )
    else:
        await state.set_state(AdminBulkUpload.confirming)
        await _bulk_confirm_screen(message, state)


async def _bulk_confirm_screen(msg, state: FSMContext):
    data = await state.get_data()
    session_id = data.get("session_id")
    work_id = data.get("work_id")
    work = await db.get_work(work_id)
    session_rows = await db.bulk_get_session(session_id)

    detected = sorted(
        [r for r in session_rows if r.get("chapter_number") is not None],
        key=lambda r: r["chapter_number"],
    )
    skipped = [r for r in session_rows if r.get("chapter_number") is None]

    nums = []
    for r in detected:
        n = r["chapter_number"]
        nums.append(str(int(n)) if n == int(n) else str(n))
    preview = ", ".join(nums[:40])
    if len(nums) > 40:
        preview += f"... (jami {len(nums)} ta)"

    text = (
        f"📋 <b>Tasdiqlash</b>\n\n"
        f"📚 Asar: <b>{work['title']}</b>\n\n"
        f"✅ Qo'shiladigan boblar: <b>{len(detected)}</b>\n"
        f"<code>{preview}</code>"
    )
    if skipped:
        text += f"\n\n⏭ O'tkazildi: <b>{len(skipped)}</b> ta"

    await msg.answer(text, reply_markup=bulk_confirm_kb(), parse_mode="HTML")


@router.callback_query(AdminBulkUpload.confirming, F.data == "adm:bku_commit")
async def adm_bulk_commit(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    data = await state.get_data()
    session_id = data.get("session_id")
    work_id = data.get("work_id")
    count = await db.bulk_commit_to_library(session_id, work_id)
    work = await db.get_work(work_id)
    await state.clear()
    await callback.message.edit_text(
        f"🎉 <b>{work['title']}</b> kutubxonaga qo'shildi!\n\n"
        f"🆔 Asar ID: <code>{work_id}</code>\n"
        f"✅ <b>{count}</b> ta bob saqlandi.",
        reply_markup=admin_work_detail_kb(work_id),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm:bku_cancel")
async def adm_bulk_cancel(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    data = await state.get_data()
    session_id = data.get("session_id")
    if session_id:
        await db.bulk_clear_session(session_id)
    await state.clear()
    await callback.message.edit_text("❌ Bekor qilindi.",
                                     reply_markup=back_to_admin_kb())


@router.callback_query(F.data == "adm:bku_cancel_mid")
async def adm_bulk_cancel_mid(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    session_id = data.get("session_id")
    if session_id:
        await db.bulk_clear_session(session_id)
    await state.clear()
    await callback.answer("❌ Bekor qilindi", show_alert=True)
    try:
        await callback.message.edit_text("❌ Yuklash bekor qilindi.",
                                         reply_markup=back_to_admin_kb())
    except Exception:
        pass  # Ignore if message is not modified


# ══════════════════════════════════════════════════════════════════════════════
# TARJIMA — MangaTranslate API
# Limit: 120 sahifa max, 30 tadan batch, batchlar orasida 8s pauza
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:translate")
async def adm_translate(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.set_state(AdminTranslate.waiting_file)
    from app.config import (PDF_API_MAX_TOTAL_PAGES, PDF_API_MAX_PAGES_PER_BATCH,
                            PDF_API_DELAY_BETWEEN_BATCHES_SEC)
    await callback.message.edit_text(
        f"🔄 <b>MangaTranslate tarjima</b>\n\n"
        f"Rasm (JPEG/PNG) yoki PDF fayl yuboring.\n\n"
        f"📌 Limitlar:\n"
        f"• Maksimal sahifalar: <b>{PDF_API_MAX_TOTAL_PAGES}</b>\n"
        f"• Bir batchda: <b>{PDF_API_MAX_PAGES_PER_BATCH}</b> sahifa\n"
        f"• Batchlar orasida: <b>{PDF_API_DELAY_BETWEEN_BATCHES_SEC}s</b> pauza\n\n"
        f"<i>Bloklanib qolmasligi uchun katta fayllar bo'lib yuboriladi.</i>",
        reply_markup=_back_kb("adm:main"),
        parse_mode="HTML",
    )


@router.message(AdminTranslate.waiting_file, F.document | F.photo)
async def adm_translate_receive(message: Message, state: FSMContext, bot: Bot):
    if not is_admin(message.from_user.id):
        return
    await state.clear()

    if message.document:
        file_id = message.document.file_id
        fname = message.document.file_name or "file"
        is_pdf = fname.lower().endswith(".pdf")
    elif message.photo:
        file_id = message.photo[-1].file_id
        fname = "image.jpg"
        is_pdf = False
    else:
        await message.answer("❌ Fayl yuboring.")
        return

    status = await message.answer(
        f"⏳ <b>{fname}</b> tarjima qilinmoqda...\n"
        f"Bu bir necha daqiqa olishi mumkin.",
        parse_mode="HTML",
    )

    try:
        tg_file = await bot.get_file(file_id)
        buf = io.BytesIO()
        await bot.download_file(tg_file.file_path, destination=buf)
        file_bytes = buf.getvalue()
    except Exception as e:
        await status.edit_text(f"❌ Fayl yuklab olishda xato: {e}")
        return

    try:
        result_bytes, result_is_pdf = await translate_file(file_bytes, is_pdf)
    except Exception as e:
        await status.edit_text(f"❌ Tarjima xatosi: {e}")
        return

    if not result_bytes:
        await status.edit_text(
            "❌ Tarjima amalga oshmadi. API javob bermadi yoki limit tugadi.\n"
            "Keyinroq qayta urinib ko'ring.",
            reply_markup=_back_kb("adm:main"),
        )
        return

    await status.edit_text("✅ Tarjima tayyor! Yuborilmoqda...")

    ext = "pdf" if result_is_pdf else "jpg"
    out_name = fname.rsplit(".", 1)[0] + f"_uz.{ext}"
    out_file = BufferedInputFile(result_bytes, filename=out_name)

    try:
        if result_is_pdf:
            await message.answer_document(out_file,
                                          caption=f"✅ Tarjima: {out_name}")
        else:
            await message.answer_photo(out_file,
                                       caption=f"✅ Tarjima: {out_name}")
    except Exception as e:
        await message.answer(f"❌ Natijani yuborishda xato: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# KARTALAR
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:cards")
async def adm_cards(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    cards = await db.get_active_cards()
    await callback.message.edit_text(
        f"💳 <b>Kartalar</b> ({len(cards)} ta aktiv):",
        reply_markup=admin_cards_kb(cards),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adm:card_add")
async def adm_card_add(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.set_state(AdminCardAdd.entering_card)
    await callback.message.edit_text(
        "💳 Karta raqami va ism-sharifni yozing:\n"
        "<code>1234 5678 9012 3456 Alisher Valiyev</code>",
        reply_markup=_back_kb("adm:cards"),
        parse_mode="HTML",
    )


@router.message(AdminCardAdd.entering_card)
async def adm_card_entered(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.strip().split(None, 4)
    if len(parts) < 4:
        await message.answer("❌ Format: <code>xxxx xxxx xxxx xxxx Ism Familiya</code>",
                             parse_mode="HTML")
        return
    card_number = " ".join(parts[:4])
    owner = " ".join(parts[4:]) if len(parts) > 4 else ""
    await db.add_card(card_number, owner)
    await state.clear()
    cards = await db.get_active_cards()
    await message.answer(
        f"✅ Karta qo'shildi: <code>{card_number}</code>",
        reply_markup=admin_cards_kb(cards),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:card_del:"))
async def adm_card_del(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    card_id = int(callback.data.split(":")[2])
    await db.deactivate_card(card_id)
    cards = await db.get_active_cards()
    await callback.message.edit_text(
        f"✅ Karta o'chirildi.\n\n💳 Kartalar ({len(cards)} ta):",
        reply_markup=admin_cards_kb(cards),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# TO'LOV SO'ROVLARI
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:requests")
async def adm_requests(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    reqs = await db.get_pending_topup_requests()
    if not reqs:
        await callback.message.edit_text("📭 Kutilayotgan to'lov so'rovlari yo'q.",
                                         reply_markup=back_to_admin_kb())
        return
    await callback.message.edit_text(
        f"💳 <b>To'lov so'rovlari</b> ({len(reqs)} ta):",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML",
    )
    for req in reqs[:10]:
        user = await db.get_user(req["user_id"])
        name = user.get("first_name") or str(req["user_id"]) if user else str(req["user_id"])
        await callback.message.answer(
            f"💳 So'rov <b>#{req['id']}</b>\n"
            f"👤 {name} (<code>{req['user_id']}</code>)\n"
            f"💵 <b>{req['amount']:,.0f} so'm</b>",
            reply_markup=admin_topup_request_kb(req["id"]),
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("adm:topup_approve:"))
async def adm_topup_approve(callback: CallbackQuery, bot: Bot):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    req_id = int(callback.data.split(":")[2])
    req = await db.get_topup_request(req_id)
    if not req:
        await callback.answer("So'rov topilmadi", show_alert=True)
        return
    if req["status"] != "pending":
        await callback.answer("Bu so'rov allaqachon ko'rib chiqilgan", show_alert=True)
        return
    await db.approve_topup(req_id)
    # db.approve_topup o'zi balansni yangilaydi, shuning uchun bu yerda qayta yangilash shart emas!
    # await db.update_balance(req["user_id"], req["amount"]) 
    
    await callback.message.edit_text(
        f"✅ So'rov #{req_id} tasdiqlandi.\n"
        f"Foydalanuvchi balansi +{req['amount']:,.0f} so'm",
    )
    try:
        user = await db.get_user(req["user_id"])
        new_balance = user["balance"]
        await bot.send_message(
            req["user_id"],
            f"✅ Balansiz to'ldirildi!\n"
            f"➕ <b>{req['amount']:,.0f} so'm</b>\n"
            f"💰 Joriy balans: <b>{new_balance:,.0f} so'm</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("adm:topup_reject:"))
async def adm_topup_reject(callback: CallbackQuery, bot: Bot):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    req_id = int(callback.data.split(":")[2])
    req = await db.get_topup_request(req_id)
    if not req:
        await callback.answer("So'rov topilmadi", show_alert=True)
        return
    if req["status"] != "pending":
        await callback.answer("Bu so'rov allaqachon ko'rib chiqilgan", show_alert=True)
        return
    await db.reject_topup(req_id)
    await callback.message.edit_text(f"❌ So'rov #{req_id} rad etildi.")
    try:
        await bot.send_message(
            req["user_id"],
            "❌ Balans to'ldirish so'rovingiz rad etildi.\n"
            "Savol bo'lsa, admin bilan bog'laning.",
        )
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════════════════
# YORDAM SO'ROVLARI
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:support_list")
async def adm_support_list(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    counts = await db.get_support_counts_new()
    total = sum(counts.values())
    if total == 0:
        await callback.message.edit_text(
            "📭 Yangi yordam so'rovlari yo'q.",
            reply_markup=back_to_admin_kb()
        )
        return
    await callback.message.edit_text(
        f"📩 <b>Yordam so'rovlari</b> ({total} ta):\n"
        "Kerakli turini tanlang:",
        reply_markup=admin_support_categories_kb(counts),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:support_type:"))
async def adm_support_type_list(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    req_type = callback.data.split(":")[2]
    type_labels = {
        "complaint": "😠 Shikoyat",
        "suggestion": "💡 Taklif",
        "add_work": "📚 Asar so'rovi",
    }
    label = type_labels.get(req_type, "Yordam")
    reqs = await db.get_support_requests_by_type(req_type, limit=10)
    if not reqs:
        await callback.message.edit_text(
            f"📭 {label} bo'yicha yangi so'rov yo'q.",
            reply_markup=_back_kb("adm:support_list"),
        )
        return
    await callback.message.edit_text(
        f"📩 <b>{label}</b> — yangi so'rovlar:",
        reply_markup=_back_kb("adm:support_list"),
        parse_mode="HTML",
    )
    for req in reqs:
        name = req.get("first_name") or req.get("username") or str(req["user_id"])
        await callback.message.answer(
            f"{label} — <b>{name}</b> (ID: {req['user_id']})\n"
            f"<code>{req['message'][:300]}</code>",
            parse_mode="HTML",
            reply_markup=support_request_kb(req["id"]),
        )


@router.callback_query(F.data.startswith("adm:support_reply:"))
async def adm_support_reply_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    req_id = int(callback.data.split(":")[2])
    req = await db.get_support_request(req_id)
    if not req:
        await callback.answer("So'rov topilmadi", show_alert=True)
        return
    if req["status"] != "new":
        await callback.answer("Bu so'rov allaqachon ko'rib chiqilgan", show_alert=True)
        return
    await state.set_state(AdminSupportReply.entering_message)
    await state.update_data(req_id=req_id)
    await callback.message.edit_text(
        f"✍️ <b>Javob yozing</b>\n\n"
        f"ID: <b>{req['user_id']}</b>\n"
        f"So'rov: <code>{req['message'][:300]}</code>",
        reply_markup=_back_kb("adm:support_list"),
        parse_mode="HTML",
    )


@router.message(AdminSupportReply.entering_message)
async def adm_support_reply_send(message: Message, state: FSMContext, bot: Bot):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    req_id = data.get("req_id")
    if not req_id:
        await state.clear()
        await message.answer("❌ So'rov topilmadi.", reply_markup=back_to_admin_kb())
        return
    req = await db.get_support_request(int(req_id))
    if not req:
        await state.clear()
        await message.answer("❌ So'rov topilmadi.", reply_markup=back_to_admin_kb())
        return
    await state.clear()
    try:
        type_labels = {
            "complaint": "😠 Shikoyat",
            "suggestion": "💡 Taklif",
            "add_work": "📚 Asar so'rovi",
        }
        label = type_labels.get(req.get("req_type"), "Yordam")
        await bot.send_message(
            req["user_id"],
            f"💬 <b>Admin javobi</b> ({label}):\n\n"
            f"{message.text}",
            parse_mode="HTML",
        )
        await db.update_support_status(int(req_id), "replied")
        await message.answer("✅ Javob yuborildi.", reply_markup=back_to_admin_kb())
    except Exception:
        await message.answer(
            "❌ Javob yuborilmadi. Foydalanuvchi botni bloklagan bo'lishi mumkin.",
            reply_markup=back_to_admin_kb(),
        )


# ══════════════════════════════════════════════════════════════════════════════
# NARXLAR
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:prices")
async def adm_prices(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    price_ord = float(await db.get_setting("price_ordinary", "2000"))
    await callback.message.edit_text(
        f"💰 <b>Bob narxi</b>\n\n"
        f"Hozirgi narx: <b>{price_ord:,.0f} so'm</b> / bob",
        reply_markup=prices_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:price_set:"))
async def adm_price_set(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.set_state(AdminPriceEdit.entering_value)
    await state.update_data(price_type="ordinary")
    await callback.message.edit_text(
        "💵 Yangi narxni so'mda kiriting:\n"
        "<i>Masalan: 2000</i>",
        reply_markup=_back_kb("adm:prices"),
        parse_mode="HTML",
    )


@router.message(AdminPriceEdit.entering_value)
async def adm_price_entered(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        val = float(message.text.strip().replace(",", "").replace(" ", ""))
    except ValueError:
        await message.answer("❌ Raqam kiriting:")
        return
        
    await db.set_setting("price_ordinary", str(int(val)))
    
    # Barcha asarlarning narxini ham yangilash (agar kerak bo'lsa)
    # Chunki db.create_work qilganda o'sha vaqtdagi narx asarga yozib qo'yilgan edi
    await db.update_all_works_price(val)
    
    await state.clear()
    await message.answer(
        f"✅ Narx yangilandi: <b>{val:,.0f} so'm</b> / bob\n"
        f"Barcha asarlar narxi ham shunga o'zgartirildi.",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML",
    )


# ══════════════════════════════════════════════════════════════════════════════
# BROADCAST
# ══════════════════════════════════════════════════════════════════════════════

@router.callback_query(F.data == "adm:broadcast")
async def adm_broadcast(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await state.set_state(AdminBroadcast.entering_message)
    await callback.message.edit_text(
        "📣 Barcha foydalanuvchilarga yuboriladigan xabarni yozing:\n"
        "(HTML formatlash ishlaydi)",
        reply_markup=_back_kb("adm:main"),
    )


@router.message(AdminBroadcast.entering_message)
async def adm_broadcast_send(message: Message, state: FSMContext, bot: Bot):
    if not is_admin(message.from_user.id):
        return
    await state.clear()
    users = await db.get_all_users()
    status = await message.answer(f"📣 {len(users)} ta foydalanuvchiga yuborilmoqda...")
    sent, failed = 0, 0
    for i, user in enumerate(users):
        try:
            await bot.send_message(user["user_id"], message.text,
                                   parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        # Rate limit: 30 xabar/s — har 25 ta dan keyin 1s pauza
        if i > 0 and i % 25 == 0:
            await asyncio.sleep(1)
    try:
        await status.edit_text(
            f"✅ Broadcast tugadi!\n"
            f"✉️ Yuborildi: <b>{sent}</b>\n"
            f"❌ Xato: <b>{failed}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.callback_query(F.data == "adm:stats")
async def adm_stats(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    try:
        await callback.answer()
    except Exception:
        pass
    total_works = await db.count_works()
    total_works_adult = await db.count_works(is_adult=True)
    total_chapters = await db.count_chapters_total()
    total_purchases = await db.count_purchases_total()
    revenue = await db.total_revenue()
    top = await db.top_works_by_purchases(10)
    lines = []
    for i, w in enumerate(top, 1):
        lines.append(f"{i}. {w['title']} — {w['purchase_count']} ta (💵 {int(w['revenue']):,} so'm)".replace(",", " "))
    top_str = "\n".join(lines) if lines else "—"
    await callback.message.edit_text(
        "📊 <b>Statistika</b>\n\n"
        f"📚 Asarlar: <b>{total_works}</b> ta (🔞 {total_works_adult} ta)\n"
        f"📖 Boblar: <b>{total_chapters}</b> ta\n"
        f"🛒 Xaridlar: <b>{total_purchases}</b> ta\n"
        f"💵 Jami daromad: <b>{int(revenue):,} so'm</b>\n\n"
        f"🏆 Eng ko'p sotilgan asarlar:\n{top_str}",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML",
    )

# ══════════════════════════════════════════════════════════════════════════════
# OCR NAVBAT — yordamchi funksiya
# ══════════════════════════════════════════════════════════════════════════════

async def _process_files_queue(
    bot: Bot,
    notify_msg,
    work_id: int,
    files: list[dict],
) -> list[dict]:
    """
    Fayllarni ketma-ket OCR qiladi.
    Aniqlangan boblar bazaga yoziladi.
    Aniqlanmaganlar ro'yxati qaytariladi.
    Chat to'lib ketmasin: progress har 5 faylda yangilanadi.
    """
    processor = PdfProcessor()
    total = len(files)
    detected = 0
    undetected = []

    progress_msg = await notify_msg.answer(
        f"⏳ OCR: 0/{total}", parse_mode="HTML"
    )

    for i, f in enumerate(files):
        chapter = None
        fname = f.get("filename", f"fayl {i+1}")

        if f["file_type"] == "document" and fname.lower().endswith(".pdf"):
            try:
                pdf_bytes = await PdfProcessor._download_file(bot, f["file_id"])
                import aiohttp
                async with aiohttp.ClientSession() as sess:
                    chapter, _, _ = await processor._detect_from_pdf_bytes(
                        pdf_bytes, sess)
            except Exception as e:
                logger.error(f"[OCR] {fname}: {e}")

        if chapter is not None:
            await db.add_chapter(work_id, chapter, f["file_id"], f["file_type"])
            detected += 1
        else:
            undetected.append(f)

        # Progress har 5 faylda
        if (i + 1) % 5 == 0 or (i + 1) == total:
            try:
                await progress_msg.edit_text(
                    f"⏳ OCR: {i+1}/{total} ✅{detected} ❓{len(undetected)}",
                )
            except Exception:
                pass

    try:
        await progress_msg.edit_text(
            f"✅ OCR tugadi: {total} ta fayl\n"
            f"✅ Aniqlandi: {detected}  ❓ Aniqlanmadi: {len(undetected)}"
        )
    except Exception:
        pass

    return undetected


# ══════════════════════════════════════════════════════════════════════════════
# YORDAMCHI FUNKSIYALAR
# ══════════════════════════════════════════════════════════════════════════════

def _back_kb(cb: str) -> InlineKeyboardMarkup:
    """Faqat "Orqaga" tugmasi."""
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Orqaga", callback_data=cb)
    return builder.as_markup()
