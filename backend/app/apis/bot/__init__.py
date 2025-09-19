
from __future__ import annotations
from fastapi import APIRouter, Header, Query, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

import databutton as db
import asyncio
import asyncpg

from app.libs.bot_fsm import BotFSM, MessageOut
from app.libs.email_templates import (
    render_support_subject,
    render_support_html,
    render_support_plain,
    SUPPORT_ADDRESS,
)

router = APIRouter()

# Async pool cache
_pool: Optional[asyncpg.Pool] = None
_pool_lock = asyncio.Lock()


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is not None:
        return _pool
    async with _pool_lock:
        if _pool is None:
            dsn = db.secrets.get("DATABASE_URL_DEV")
            if not dsn:
                raise HTTPException(status_code=500, detail="Database secret not configured")
            _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
    return _pool


def _check_secret(x_tg_secret: Optional[str], secret_q: Optional[str]):
    required = db.secrets.get("TELEGRAM_WEBHOOK_SECRET")
    supplied = x_tg_secret or secret_q
    if required:
        if not supplied or supplied != required:
            raise HTTPException(status_code=401, detail="Invalid webhook secret")
    else:
        print("[bot] WEBHOOK SECRET not configured — dev/dry-run")


# Telegram payload models (pydantic v2 style, alias for 'from')
class TgChat(BaseModel):
    id: int


class TgFrom(BaseModel):
    id: int
    is_bot: Optional[bool] = None
    first_name: Optional[str] = None
    username: Optional[str] = None


class TgMessage(BaseModel):
    message_id: int
    date: int
    chat: TgChat
    text: Optional[str] = None
    from_: Optional[TgFrom] = Field(default=None, alias="from")

    model_config = dict(populate_by_name=True)


class TgUpdate(BaseModel):
    update_id: int
    message: Optional[TgMessage] = None


class WebhookReply(BaseModel):
    ok: bool
    chat_id: Optional[str] = None
    text: Optional[str] = None
    logged_at: datetime


async def send_support_email(chat_id: str, text: str):
    # Dry-run if server secret is missing
    server_key = db.secrets.get("STACK_SECRET_SERVER_KEY")
    subject = render_support_subject(chat_id)
    html = render_support_html(chat_id, text)
    plain = render_support_plain(chat_id, text)
    if server_key:
        print("[bot] Sending email via db.notify.email")
        db.notify.email(
            to=SUPPORT_ADDRESS,
            subject=subject,
            content_html=html,
            content_text=plain,
        )
    else:
        print("[bot] DRY-RUN email ->", SUPPORT_ADDRESS, "\nSubject:", subject, "\n", plain)


@router.post("/bot/telegram/webhook")
async def telegram_webhook(
    update: TgUpdate,
    x_tg_secret: Optional[str] = Header(default=None, alias="X-TG-SECRET"),
    secret_q: Optional[str] = Query(default=None, alias="secret"),
) -> WebhookReply:
    _check_secret(x_tg_secret, secret_q)

    msg = update.message
    if not msg or not msg.chat:
        raise HTTPException(status_code=400, detail="Unsupported update")

    chat_id = str(msg.chat.id)
    text = (msg.text or "").strip()

    # Operator handoff: "оператор: <вопрос>" or /support
    low = text.lower()
    if low.startswith("оператор:") or low.startswith("/support"):
        payload = text.split(":", 1)[1].strip() if ":" in text else text
        await send_support_email(chat_id, payload or "(пустое сообщение)")
        return WebhookReply(
            ok=True,
            chat_id=chat_id,
            text="Обращение сформировано и отправлено (dry-run)",
            logged_at=datetime.now(),
        )

    pool = await get_pool()
    fsm = BotFSM(pool)

    out: MessageOut = await fsm.route(chat_id, text)
    print(f"[bot] -> chat {out.chat_id}: {out.text}")

    return WebhookReply(ok=True, chat_id=out.chat_id, text=out.text, logged_at=datetime.now())


@router.post("/bot/telegram/test")
async def telegram_test(chat_id: str, text: str) -> WebhookReply:
    # Mirror operator handoff for playground convenience
    low = (text or "").lower().strip()
    if low.startswith("оператор:") or low.startswith("/support"):
        payload = text.split(":", 1)[1].strip() if ":" in text else text
        await send_support_email(chat_id, payload or "(пустое сообщение)")
        return WebhookReply(
            ok=True,
            chat_id=chat_id,
            text="Обращение сформировано и отправлено (dry-run)",
            logged_at=datetime.now(),
        )

    pool = await get_pool()
    fsm = BotFSM(pool)
    out: MessageOut = await fsm.route(chat_id, text)
    print(f"[bot][test] -> chat {out.chat_id}: {out.text}")
    return WebhookReply(ok=True, chat_id=out.chat_id, text=out.text, logged_at=datetime.now())
