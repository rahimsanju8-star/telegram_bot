import aiosqlite
import asyncio
from app.config import DB_PATH


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA synchronous=NORMAL")
        await db.execute("PRAGMA temp_store=MEMORY")
        await db.execute("PRAGMA cache_size=-20000")
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            username    TEXT,
            first_name  TEXT,
            balance     REAL    DEFAULT 0,
            last_seen   TEXT,
            is_banned   INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS works (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            title               TEXT NOT NULL,
            type                TEXT,
            description         TEXT DEFAULT '',
            price_per_chapter   REAL DEFAULT 0.5,
            status              TEXT DEFAULT 'active',
            is_adult            INTEGER DEFAULT 0,
            season              INTEGER DEFAULT 1,
            created_at          TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS work_genres (
            work_id     INTEGER,
            genre       TEXT,
            PRIMARY KEY (work_id, genre),
            FOREIGN KEY (work_id) REFERENCES works(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS chapters (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            work_id         INTEGER NOT NULL,
            chapter_number  REAL NOT NULL,
            file_id         TEXT,
            file_type       TEXT DEFAULT 'document',
            title           TEXT DEFAULT '',
            channel         TEXT DEFAULT '',
            created_at      TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (work_id) REFERENCES works(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS chapter_pages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            chapter_id      INTEGER NOT NULL,
            page_number     INTEGER NOT NULL,
            file_id         TEXT NOT NULL,
            file_type       TEXT DEFAULT 'photo',
            FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS purchases (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            work_id         INTEGER NOT NULL,
            chapter_number  REAL NOT NULL,
            price_paid      REAL DEFAULT 0,
            purchased_at    TEXT DEFAULT (datetime('now')),
            UNIQUE(user_id, work_id, chapter_number)
        );

        CREATE TABLE IF NOT EXISTS progress (
            user_id         INTEGER,
            work_id         INTEGER,
            chapter_number  REAL,
            updated_at      TEXT DEFAULT (datetime('now')),
            PRIMARY KEY (user_id, work_id),
            FOREIGN KEY (work_id) REFERENCES works(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS reads (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            work_id         INTEGER NOT NULL,
            chapter_number  REAL NOT NULL,
            read_at         TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS user_access (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            work_id         INTEGER NOT NULL,
            chapter_number  REAL NOT NULL,
            activated_at    TEXT DEFAULT (datetime('now')),
            expires_at      TEXT
        );

        CREATE TABLE IF NOT EXISTS topup_requests (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            amount          REAL NOT NULL,
            status          TEXT DEFAULT 'pending',
            proof_file_id   TEXT,
            created_at      TEXT DEFAULT (datetime('now')),
            reviewed_at     TEXT
        );

        CREATE TABLE IF NOT EXISTS cards (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            card_number TEXT NOT NULL,
            owner_name  TEXT DEFAULT '',
            is_active   INTEGER DEFAULT 1,
            added_at    TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS channels (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id  TEXT NOT NULL UNIQUE,
            title       TEXT DEFAULT '',
            added_at    TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS channel_index (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id      TEXT NOT NULL,
            work_id         INTEGER,
            chapter_number  REAL,
            message_id      INTEGER
        );

        CREATE TABLE IF NOT EXISTS uploaded_files (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            file_id     TEXT NOT NULL,
            file_type   TEXT DEFAULT 'document',
            uploaded_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS draft_chapters (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            work_id     INTEGER NOT NULL,
            file_id     TEXT NOT NULL,
            file_type   TEXT DEFAULT 'document',
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS pending_bulk (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id      TEXT NOT NULL,
            work_id         INTEGER NOT NULL,
            file_id         TEXT NOT NULL,
            file_type       TEXT DEFAULT 'document',
            filename        TEXT DEFAULT '',
            chapter_number  REAL,
            status          TEXT DEFAULT 'pending',
            created_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS support_requests (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            req_type    TEXT,
            message     TEXT,
            status      TEXT DEFAULT 'new',
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS settings (
            key     TEXT PRIMARY KEY,
            value   TEXT
        );

        CREATE TABLE IF NOT EXISTS work_likes (
            user_id     INTEGER NOT NULL,
            work_id     INTEGER NOT NULL,
            liked_at    TEXT DEFAULT (datetime('now')),
            PRIMARY KEY (user_id, work_id),
            FOREIGN KEY (work_id) REFERENCES works(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS work_comments (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            work_id     INTEGER NOT NULL,
            text        TEXT NOT NULL,
            created_at  TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (work_id) REFERENCES works(id) ON DELETE CASCADE
        );

        INSERT OR IGNORE INTO settings (key, value) VALUES ('price_ordinary', '2000');
        INSERT OR IGNORE INTO settings (key, value) VALUES ('price_adult', '5000');
        """)
        await db.commit()


# ─── USERS ────────────────────────────────────────────────────────────────────

async def upsert_user(user_id: int, username: str | None, first_name: str | None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO users (user_id, username, first_name, last_seen)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(user_id) DO UPDATE SET
                username   = excluded.username,
                first_name = excluded.first_name,
                last_seen  = excluded.last_seen
        """, (user_id, username, first_name))
        await db.commit()


async def get_user(user_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_balance(user_id: int) -> float:
    user = await get_user(user_id)
    return user["balance"] if user else 0.0


async def update_balance(user_id: int, delta: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?",
            (delta, user_id)
        )
        await db.commit()


async def get_all_users() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users ORDER BY last_seen DESC") as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def count_users() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


# ─── SETTINGS ─────────────────────────────────────────────────────────────────

async def get_setting(key: str, default: str = "") -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key=?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else default


async def set_setting(key: str, value: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value)
        )
        await db.commit()


# ─── WORKS ────────────────────────────────────────────────────────────────────

async def create_work(title: str, work_type: str, genres: list[str],
                      is_adult: bool = False, price: float | None = None) -> int:
    if price is None:
        price_str = await get_setting("price_adult" if is_adult else "price_ordinary", "0.5")
        price = float(price_str)
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT INTO works (title, type, is_adult, price_per_chapter) VALUES (?,?,?,?)",
            (title, work_type, int(is_adult), price)
        ) as cur:
            work_id = cur.lastrowid
        for genre in genres:
            await db.execute(
                "INSERT OR IGNORE INTO work_genres (work_id, genre) VALUES (?,?)",
                (work_id, genre)
            )
        await db.commit()
        return work_id


async def get_work(work_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM works WHERE id=?", (work_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_works(work_type: str | None = None, genre: str | None = None,
                    is_adult: bool = False) -> list[dict]:
    query = "SELECT w.* FROM works w"
    params: list = []
    conditions = ["w.status='active'", f"w.is_adult={int(is_adult)}"]
    if work_type:
        conditions.append("w.type=?")
        params.append(work_type)
    if genre:
        query += " JOIN work_genres wg ON wg.work_id=w.id"
        conditions.append("wg.genre=?")
        params.append(genre)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY w.id DESC"
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_work_genres(work_id: int) -> list[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT genre FROM work_genres WHERE work_id=?", (work_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [r[0] for r in rows]


async def set_work_genres(work_id: int, genres: list[str]):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM work_genres WHERE work_id=?", (work_id,))
        for g in genres:
            await db.execute(
                "INSERT OR IGNORE INTO work_genres (work_id, genre) VALUES (?,?)",
                (work_id, g)
            )
        await db.commit()


async def toggle_adult(work_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE works SET is_adult = 1 - is_adult WHERE id=?", (work_id,)
        )
        await db.commit()


async def update_all_works_price(price: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE works SET price_per_chapter = ?", (price,))
        await db.commit()


async def delete_work(work_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM works WHERE id=?", (work_id,))
        await db.commit()


async def search_works(query: str, is_adult: bool = False) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        try:
            work_id = int(query)
            async with db.execute(
                "SELECT * FROM works WHERE id=? AND is_adult=?", (work_id, int(is_adult))
            ) as cur:
                rows = await cur.fetchall()
                if rows:
                    return [dict(r) for r in rows]
        except ValueError:
            pass
        async with db.execute(
            "SELECT * FROM works WHERE title LIKE ? AND is_adult=? AND status='active' ORDER BY id DESC",
            (f"%{query}%", int(is_adult))
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


# ─── CHAPTERS ─────────────────────────────────────────────────────────────────

async def add_chapter(work_id: int, chapter_number: float,
                      file_id: str, file_type: str = "document", title: str = "") -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT OR REPLACE INTO chapters (work_id, chapter_number, file_id, file_type, title) VALUES (?,?,?,?,?)",
            (work_id, chapter_number, file_id, file_type, title)
        ) as cur:
            chapter_id = cur.lastrowid
        await db.commit()
        return chapter_id


async def get_chapters(work_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM chapters WHERE work_id=? ORDER BY chapter_number ASC", (work_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_chapter(work_id: int, chapter_number: float) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM chapters WHERE work_id=? AND chapter_number=?",
            (work_id, chapter_number)
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def delete_chapter(work_id: int, chapter_number: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM chapters WHERE work_id=? AND chapter_number=?",
            (work_id, chapter_number)
        )
        await db.commit()


async def renumber_chapters(work_id: int):
    """Renumber chapters starting from 1 sequentially."""
    chapters = await get_chapters(work_id)
    async with aiosqlite.connect(DB_PATH) as db:
        for i, ch in enumerate(chapters, 1):
            await db.execute(
                "UPDATE chapters SET chapter_number=? WHERE id=?", (i, ch["id"])
            )
        await db.commit()


# ─── PURCHASES ────────────────────────────────────────────────────────────────

async def has_purchased(user_id: int, work_id: int, chapter_number: float) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT 1 FROM purchases WHERE user_id=? AND work_id=? AND chapter_number=?",
            (user_id, work_id, chapter_number)
        ) as cur:
            return await cur.fetchone() is not None


async def add_purchase(user_id: int, work_id: int, chapter_number: float, price_paid: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO purchases (user_id, work_id, chapter_number, price_paid) VALUES (?,?,?,?)",
            (user_id, work_id, chapter_number, price_paid)
        )
        await db.commit()


async def get_purchased_chapters(user_id: int, work_id: int) -> list[float]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT chapter_number FROM purchases WHERE user_id=? AND work_id=? ORDER BY chapter_number",
            (user_id, work_id)
        ) as cur:
            rows = await cur.fetchall()
            return [r[0] for r in rows]


async def get_purchased_works(user_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT DISTINCT w.* FROM works w
            JOIN purchases p ON p.work_id = w.id
            WHERE p.user_id = ?
            ORDER BY w.id DESC
        """, (user_id,)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


# ─── PROGRESS ─────────────────────────────────────────────────────────────────

async def update_progress(user_id: int, work_id: int, chapter_number: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO progress (user_id, work_id, chapter_number, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(user_id, work_id) DO UPDATE SET
                chapter_number = excluded.chapter_number,
                updated_at     = excluded.updated_at
        """, (user_id, work_id, chapter_number))
        await db.commit()


async def get_last_progress(user_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT p.*, w.title as work_title
            FROM progress p
            JOIN works w ON w.id = p.work_id
            WHERE p.user_id = ?
            ORDER BY p.updated_at DESC
            LIMIT 1
        """, (user_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


# ─── TOPUP REQUESTS ───────────────────────────────────────────────────────────

async def create_topup_request(user_id: int, amount: float, proof_file_id: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT INTO topup_requests (user_id, amount, proof_file_id) VALUES (?,?,?)",
            (user_id, amount, proof_file_id)
        ) as cur:
            req_id = cur.lastrowid
        await db.commit()
        return req_id


async def get_pending_topup_requests() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT tr.*, u.username, u.first_name
            FROM topup_requests tr
            JOIN users u ON u.user_id = tr.user_id
            WHERE tr.status = 'pending'
            ORDER BY tr.created_at ASC
        """) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_topup_request(req_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM topup_requests WHERE id=?", (req_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def approve_topup(req_id: int):
    req = await get_topup_request(req_id)
    if not req or req["status"] != "pending":
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE topup_requests SET status='approved', reviewed_at=datetime('now') WHERE id=?",
            (req_id,)
        )
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?",
            (req["amount"], req["user_id"])
        )
        await db.commit()


async def reject_topup(req_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE topup_requests SET status='rejected', reviewed_at=datetime('now') WHERE id=?",
            (req_id,)
        )
        await db.commit()


async def count_pending_topup() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM topup_requests WHERE status='pending'"
        ) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


# ─── CARDS ────────────────────────────────────────────────────────────────────

async def get_active_cards() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM cards WHERE is_active=1 ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def add_card(card_number: str, owner_name: str = "") -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT INTO cards (card_number, owner_name) VALUES (?,?)",
            (card_number, owner_name)
        ) as cur:
            card_id = cur.lastrowid
        await db.commit()
        return card_id


async def deactivate_card(card_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE cards SET is_active=0 WHERE id=?", (card_id,))
        await db.commit()


# ─── SUPPORT REQUESTS ─────────────────────────────────────────────────────────

async def create_support_request(user_id: int, req_type: str, message: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT INTO support_requests (user_id, req_type, message) VALUES (?,?,?)",
            (user_id, req_type, message)
        ) as cur:
            req_id = cur.lastrowid
        await db.commit()
        return req_id


async def get_new_support_requests() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT sr.*, u.username, u.first_name
            FROM support_requests sr
            JOIN users u ON u.user_id = sr.user_id
            WHERE sr.status = 'new'
            ORDER BY sr.created_at ASC
        """) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_support_request(req_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT sr.*, u.username, u.first_name
            FROM support_requests sr
            JOIN users u ON u.user_id = sr.user_id
            WHERE sr.id = ?
        """, (req_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def update_support_status(req_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE support_requests SET status=? WHERE id=?",
            (status, req_id)
        )
        await db.commit()


async def get_support_counts_new() -> dict[str, int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT req_type, COUNT(*) as cnt
            FROM support_requests
            WHERE status = 'new'
            GROUP BY req_type
        """) as cur:
            rows = await cur.fetchall()
            counts = {r[0]: r[1] for r in rows}
            return counts


async def get_support_requests_by_type(req_type: str, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT sr.*, u.username, u.first_name
            FROM support_requests sr
            JOIN users u ON u.user_id = sr.user_id
            WHERE sr.status = 'new' AND sr.req_type = ?
            ORDER BY sr.created_at ASC
            LIMIT ?
        """, (req_type, limit)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


# ─── PENDING BULK ─────────────────────────────────────────────────────────────
# Vaqtincha saqlash: admin fayllar yuklaydi → OCR aniqlanadi →
# Keyin admin "Kutubxonaga qo'shish" bosganda rasmiy chapters ga ko'chiriladi.

async def bulk_add_file(
    session_id: str,
    work_id: int,
    file_id: str,
    file_type: str,
    filename: str,
) -> int:
    """Bitta faylni vaqtincha pending_bulk ga qo'shadi."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            """INSERT INTO pending_bulk
               (session_id, work_id, file_id, file_type, filename)
               VALUES (?,?,?,?,?)""",
            (session_id, work_id, file_id, file_type, filename)
        ) as cur:
            row_id = cur.lastrowid
        await db.commit()
        return row_id


async def bulk_set_chapter(row_id: int, chapter_number: float):
    """OCR aniqlagandan keyin chapter_number ni yozadi."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE pending_bulk SET chapter_number=?, status='detected' WHERE id=?",
            (chapter_number, row_id)
        )
        await db.commit()


async def bulk_get_session(session_id: str) -> list[dict]:
    """Session bo'yicha barcha fayllarni qaytaradi."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM pending_bulk WHERE session_id=? ORDER BY id",
            (session_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def bulk_get_unknown(session_id: str) -> list[dict]:
    """Bob raqami aniqlanmagan fayllar."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM pending_bulk WHERE session_id=? AND chapter_number IS NULL ORDER BY id",
            (session_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def bulk_commit_to_library(session_id: str, work_id: int) -> int:
    """
    Barcha aniqlangan fayllarni pending_bulk dan rasmiy chapters ga ko'chiradi.
    Faqat chapter_number bor bo'lganlari ko'chiriladi.
    Ko'chirilganlar soni qaytariladi.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT * FROM pending_bulk
               WHERE session_id=? AND chapter_number IS NOT NULL
               ORDER BY chapter_number""",
            (session_id,)
        ) as cur:
            rows = await cur.fetchall()
            items = [dict(r) for r in rows]

        count = 0
        for item in items:
            # Takroriy bob bormi tekshirish
            async with db.execute(
                "SELECT id FROM chapters WHERE work_id=? AND chapter_number=?",
                (work_id, item["chapter_number"])
            ) as chk:
                existing = await chk.fetchone()
            if existing:
                continue  # Takroriy — o'tkazib yuborish
            await db.execute(
                """INSERT INTO chapters (work_id, chapter_number, file_id, file_type)
                   VALUES (?,?,?,?)""",
                (work_id, item["chapter_number"], item["file_id"], item["file_type"])
            )
            count += 1

        # Sessiyani tozalash
        await db.execute(
            "DELETE FROM pending_bulk WHERE session_id=?", (session_id,)
        )
        await db.commit()
        return count


async def bulk_clear_session(session_id: str):
    """Sessiyani to'liq o'chiradi (bekor qilish uchun)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM pending_bulk WHERE session_id=?", (session_id,)
        )
        await db.commit()


async def update_work_adult(work_id: int, is_adult: int):
    """18+ holatini aniq qiymat bilan o'rnatish (0 yoki 1)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE works SET is_adult=? WHERE id=?", (is_adult, work_id)
        )
        await db.commit()


async def get_user_purchased_works(user_id: int) -> list[dict]:
    """Foydalanuvchi sotib olgan asarlar ro'yxati."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT DISTINCT w.* FROM works w
               JOIN purchases p ON p.work_id = w.id
               WHERE p.user_id=?
               ORDER BY w.title""",
            (user_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_progress(user_id: int) -> dict | None:
    """Oxirgi o'qish joyi — get_last_progress uchun alias."""
    return await get_last_progress(user_id)

# ─── LIKES ────────────────────────────────────────────────────────────────────

async def toggle_like(user_id: int, work_id: int) -> bool:
    """Like qo'shadi yoki olib tashlaydi. True = like qo'shildi."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT 1 FROM work_likes WHERE user_id=? AND work_id=?",
            (user_id, work_id)
        ) as cur:
            exists = await cur.fetchone()
        if exists:
            await db.execute(
                "DELETE FROM work_likes WHERE user_id=? AND work_id=?",
                (user_id, work_id)
            )
            await db.commit()
            return False
        else:
            await db.execute(
                "INSERT INTO work_likes (user_id, work_id) VALUES (?,?)",
                (user_id, work_id)
            )
            await db.commit()
            return True


async def get_like_count(work_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM work_likes WHERE work_id=?", (work_id,)
        ) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def has_liked(user_id: int, work_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT 1 FROM work_likes WHERE user_id=? AND work_id=?",
            (user_id, work_id)
        ) as cur:
            return await cur.fetchone() is not None


# ─── COMMENTS ─────────────────────────────────────────────────────────────────

async def add_comment(user_id: int, work_id: int, text: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT INTO work_comments (user_id, work_id, text) VALUES (?,?,?)",
            (user_id, work_id, text)
        ) as cur:
            cid = cur.lastrowid
        await db.commit()
        return cid


async def get_comments(work_id: int, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT wc.*, u.first_name, u.username
            FROM work_comments wc
            JOIN users u ON u.user_id = wc.user_id
            WHERE wc.work_id=?
            ORDER BY wc.created_at DESC
            LIMIT ?
        """, (work_id, limit)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_comment_count(work_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM work_comments WHERE work_id=?", (work_id,)
        ) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


# ─── TOP / STATS ──────────────────────────────────────────────────────────────

async def get_top_read_works(limit: int = 5) -> list[dict]:
    """Eng ko'p o'qilgan asarlar."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT w.*, COUNT(r.id) as read_count
            FROM works w
            JOIN reads r ON r.work_id = w.id
            WHERE w.status='active'
            GROUP BY w.id
            ORDER BY read_count DESC
            LIMIT ?
        """, (limit,)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_top_liked_works(limit: int = 5) -> list[dict]:
    """Eng ko'p like olgan asarlar."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT w.*, COUNT(wl.user_id) as like_count
            FROM works w
            JOIN work_likes wl ON wl.work_id = w.id
            WHERE w.status='active'
            GROUP BY w.id
            ORDER BY like_count DESC
            LIMIT ?
        """, (limit,)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_top_purchased_works(limit: int = 5) -> list[dict]:
    """Eng ko'p sotib olingan asarlar."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT w.*, COUNT(DISTINCT p.user_id) as buyer_count
            FROM works w
            JOIN purchases p ON p.work_id = w.id
            WHERE w.status='active'
            GROUP BY w.id
            ORDER BY buyer_count DESC
            LIMIT ?
        """, (limit,)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_work_stats(work_id: int) -> dict:
    """Bitta asar uchun to'liq statistika."""
    likes = await get_like_count(work_id)
    comments = await get_comment_count(work_id)
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM reads WHERE work_id=?", (work_id,)
        ) as cur:
            reads = (await cur.fetchone())[0]
        async with db.execute(
            "SELECT COUNT(DISTINCT user_id) FROM purchases WHERE work_id=?", (work_id,)
        ) as cur:
            buyers = (await cur.fetchone())[0]
    return {"likes": likes, "comments": comments, "reads": reads, "buyers": buyers}


# ─── SEARCH (user + admin) ────────────────────────────────────────────────────

async def search_works_all(query: str) -> list[dict]:
    """ID yoki nom bo'yicha qidiruv — barcha asarlar (18+ ham)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        try:
            work_id = int(query)
            async with db.execute(
                "SELECT * FROM works WHERE id=? AND status='active'", (work_id,)
            ) as cur:
                rows = await cur.fetchall()
                if rows:
                    return [dict(r) for r in rows]
        except ValueError:
            pass
        async with db.execute(
            "SELECT * FROM works WHERE title LIKE ? AND status='active' ORDER BY id DESC",
            (f"%{query}%",)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def purchase_chapter_safe(
    user_id: int, work_id: int, chapter_number: float, price: float
) -> tuple[bool, str]:
    """
    Bob sotib olish — atomic transaction (race condition yo'q).
    Returns: (True,"ok") | (True,"already") | (False,"no_balance")
    """
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT 1 FROM purchases WHERE user_id=? AND work_id=? AND chapter_number=?",
                (user_id, work_id, chapter_number)
            ) as cur:
                if await cur.fetchone():
                    await db.execute("ROLLBACK")
                    return True, "already"
            async with db.execute(
                "SELECT balance FROM users WHERE user_id=?", (user_id,)
            ) as cur:
                row = await cur.fetchone()
                balance = row[0] if row else 0.0
            if balance < price:
                await db.execute("ROLLBACK")
                return False, "no_balance"
            await db.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id=?", (price, user_id)
            )
            await db.execute(
                "INSERT OR IGNORE INTO purchases (user_id, work_id, chapter_number, price_paid) VALUES (?,?,?,?)",
                (user_id, work_id, chapter_number, price)
            )
            await db.execute("COMMIT")
            return True, "ok"
        except Exception:
            await db.execute("ROLLBACK")
            raise


# ─── STATS ────────────────────────────────────────────────────────────────────

async def count_works(is_adult: bool | None = None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        if is_adult is None:
            query = "SELECT COUNT(*) FROM works WHERE status='active'"
            params = ()
        else:
            query = "SELECT COUNT(*) FROM works WHERE status='active' AND is_adult=?"
            params = (1 if is_adult else 0,)
        async with db.execute(query, params) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def count_chapters_total() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM chapters") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def count_purchases_total() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM purchases") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def total_revenue() -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COALESCE(SUM(price_paid),0) FROM purchases") as cur:
            row = await cur.fetchone()
            return float(row[0] or 0)


async def top_works_by_purchases(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT w.id, w.title, COUNT(p.chapter_number) as purchase_count,
                   COALESCE(SUM(p.price_paid),0) as revenue
            FROM works w
            LEFT JOIN purchases p ON p.work_id = w.id
            WHERE w.status='active'
            GROUP BY w.id
            ORDER BY purchase_count DESC, w.id DESC
            LIMIT ?
        """, (limit,)) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def bulk_add_file_draft(session_id: str, file_id: str, file_type: str, filename: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "INSERT INTO pending_bulk (session_id, work_id, file_id, file_type, filename) VALUES (?,0,?,?,?)",
            (session_id, file_id, file_type, filename)
        ) as cur:
            row_id = cur.lastrowid
        await db.commit()
        return row_id


async def bulk_assign_work(session_id: str, work_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE pending_bulk SET work_id=? WHERE session_id=?", (work_id, session_id)
        )
        await db.commit()


async def bulk_get_draft_sessions() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT session_id, COUNT(*) as file_count, MIN(created_at) as created_at,
                   SUM(CASE WHEN chapter_number IS NOT NULL THEN 1 ELSE 0 END) as detected_count
            FROM pending_bulk WHERE work_id=0
            GROUP BY session_id ORDER BY MIN(created_at) DESC
        """) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]
