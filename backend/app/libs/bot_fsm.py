from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, Dict, Any
from datetime import datetime, timedelta, timezone
import json
import asyncio

import asyncpg

# States for FSM
STATE_START = "start"
STATE_WAIT_EMAIL = "wait_email"
STATE_EXISTING_MENU = "existing_menu"
STATE_WAIT_PLAN = "wait_plan"
STATE_WAIT_SUBSCR = "wait_subscr"  # subscriber type (non-pro / pro)
STATE_WAIT_TERM_ITEM = "wait_term_item"  # term for currently selected plan
STATE_WAIT_PAYTYPE = "wait_paytype"
STATE_CONFIRM = "confirm"
STATE_STATUS = "status"
STATE_ADD_MORE = "add_more"  # ask to add another subscription
STATE_WAIT_EMAIL_LINK = "wait_email_link"  # explicit email linking

PAY_TYPES = [
    {"code": "card", "title": "Банковская карта"},
    {"code": "sbp", "title": "СБП"},
    {"code": "invoice", "title": "Счет на оплату"},
]

# Catalog with monthly fees in USD for non-pro and pro subscribers
PLANS = [
    {
        "code": "nasdaq_tv",
        "name": "Nasdaq TotalView Market Depth",
        "prices_usd": {"nonpro": 53, "pro": 227},
    },
    {
        "code": "cboe_edgx_md",
        "name": "Cboe EDGX Market Depth",
        "prices_usd": {"nonpro": 32, "pro": 108},
    },
    {
        "code": "cta_utp",
        "name": "CTA/UTP",
        "prices_usd": {"nonpro": 53, "pro": 161},
    },
]

SUBSCRIBER_TYPES = [
    {"code": "nonpro", "title": "Непрофессиональный"},
    {"code": "pro", "title": "Профессиональный"},
]

TERMS = [
    {"code": "1m", "name": "1 месяц", "months": 1},
    {"code": "2m", "name": "2 месяца", "months": 2},
    {"code": "3m", "name": "3 месяца", "months": 3},
    {"code": "4m", "name": "4 месяца", "months": 4},
    {"code": "5m", "name": "5 месяцев", "months": 5},
]


@dataclass
class MessageOut:
    chat_id: str
    text: str
    keyboard: Optional[list[list[str]]] = None  # simple text keyboard for placeholder


def _is_digit_choice(text: str, max_n: int) -> Optional[int]:
    t = text.strip()
    if t.isdigit():
        i = int(t)
        if 1 <= i <= max_n:
            return i
    return None


class BotFSM:
    """FSM manager backed by Postgres sessions & confirmations tables."""

    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def log(self, chat_id: str, user_id: Optional[str], action: str, details: Dict[str, Any] | None = None):
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO audit_logs (user_id, chat_id, action, details) VALUES ($1, $2, $3, $4::jsonb)",
                    user_id,
                    chat_id,
                    action,
                    json.dumps(details or {}),
                )
        except Exception as e:
            print("[bot][audit] failed:", e)

    async def get_session(self, chat_id: str) -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT id, user_id, state, context FROM sessions WHERE chat_id=$1", chat_id)
            if row:
                ctx_val = row[3]
                # Decode JSON string to dict if needed
                if isinstance(ctx_val, str):
                    try:
                        ctx_val = json.loads(ctx_val)
                    except Exception:
                        ctx_val = {}
                return {"id": row[0], "user_id": row[1], "state": row[2], "context": ctx_val}
            # create new session
            ctx: dict[str, Any] = {}
            row = await conn.fetchrow(
                "INSERT INTO sessions (chat_id, state, context) VALUES ($1, $2, $3) RETURNING id, user_id, state, context",
                chat_id,
                STATE_START,
                json.dumps(ctx),
            )
            await self.log(chat_id, None, "session_created", {"state": STATE_START})
            # newly created context may come back as string; normalize
            ctx_val = row[3]
            if isinstance(ctx_val, str):
                try:
                    ctx_val = json.loads(ctx_val)
                except Exception:
                    ctx_val = {}
            return {"id": row[0], "user_id": row[1], "state": row[2], "context": ctx_val}

    async def update_session(self, chat_id: str, state: str, context: dict):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE sessions SET state=$1, context=$2, updated_at=now() WHERE chat_id=$3",
                state,
                json.dumps(context),
                chat_id,
            )

    async def set_session_user(self, chat_id: str, user_id: str):
        """Persist mapping from this Telegram chat to the user id for future status/notifications."""
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    "UPDATE sessions SET user_id=$1, updated_at=now() WHERE chat_id=$2",
                    user_id,
                    chat_id,
                )
        except Exception as e:
            print("[bot][audit] failed:", e)

    async def ensure_user(self, alpha_email: str) -> str:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT id FROM users WHERE alpha_email=$1", alpha_email)
            if row:
                return str(row[0])
            row = await conn.fetchrow("INSERT INTO users (alpha_email) VALUES ($1) RETURNING id", alpha_email)
            return str(row[0])

    async def get_last_subscription(self, user_id: str) -> Optional[asyncpg.Record]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT plan_code, term_code, status, started_at, ends_at
                FROM subscriptions
                WHERE user_id=$1
                ORDER BY created_at DESC
                LIMIT 1
                """,
                user_id,
            )
            return row

    async def get_active_subscriptions(self, user_id: str) -> list[asyncpg.Record]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT plan_code, term_code, status, started_at, ends_at
                FROM subscriptions
                WHERE user_id=$1 AND status='active'
                ORDER BY ends_at DESC
                """,
                user_id,
            )
            return list(rows)

    async def create_confirmation(self, user_id: Optional[str], chat_id: str, payload: dict) -> dict:
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=20)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO confirmations (user_id, chat_id, type, payload, expires_at)
                VALUES ($1, $2, 'payment', $3::jsonb, $4)
                RETURNING id, status, expires_at
                """,
                user_id,
                chat_id,
                json.dumps(payload),
                expires_at,
            )
            return {"id": str(row[0]), "status": row[1], "expires_at": row[2]}

    async def expire_old_confirmations(self):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE confirmations SET status='expired' WHERE status='pending' AND expires_at < now()"
            )

    # Dialog handlers
    async def handle_start(self, chat_id: str) -> MessageOut:
        await self.update_session(chat_id, STATE_WAIT_EMAIL, {})
        await self.log(chat_id, None, "start", {})
        return MessageOut(
            chat_id,
            "Добро пожаловать в Market Data! Укажите ваш email для регистрации или продолжения.",
        )

    async def handle_email(self, chat_id: str, text: str) -> MessageOut:
        from app.libs.beta_utils import validate_email_basic

        if not validate_email_basic(text):
            return MessageOut(chat_id, "Некорректный email, попробуйте снова.")
        # ensure user
        user_id = await self.ensure_user(text)
        last = await self.get_last_subscription(user_id)
        ctx = {"alpha_email": text, "user_id": user_id}
        if last:
            await self.update_session(chat_id, STATE_EXISTING_MENU, ctx)
            await self.log(chat_id, user_id, "email_existing", {"alpha_email": text})
            return MessageOut(
                chat_id,
                "Найдена история подписок. Выберите действие (введите номер):\n1 - Продлить\n2 - Изменить тариф\n3 - Отменить после периода",
            )
        # New flow: ask subscriber type first
        await self.update_session(chat_id, STATE_WAIT_SUBSCR, ctx)
        await self.log(chat_id, user_id, "email_ok", {"alpha_email": text})
        subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
        return MessageOut(chat_id, f"Уточните тип подписчика (введите номер):\n{subs_text}")

    async def handle_existing_menu(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        cmd = text.strip().lower()
        # Numeric handling first
        num = _is_digit_choice(cmd, 3)
        if num == 1 or cmd in ("продлить", "+"):
            # Renew currently active set as-is (plans+terms); ask for subscriber type, then pay type, then confirm.
            actives = await self.get_active_subscriptions(ctx["user_id"]) if ctx.get("user_id") else []
            if actives:
                selected: list[dict] = []
                for r in actives:
                    p = next((pp for pp in PLANS if pp["code"] == r[0]), None)
                    t = next((tt for tt in TERMS if tt["code"] == r[1]), None)
                    if p and t:
                        selected.append({"plan": p, "term": t})
                new_ctx = {**ctx, "selected": selected, "renew_mode": True}
                await self.update_session(chat_id, STATE_WAIT_SUBSCR, new_ctx)
                subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
                return MessageOut(chat_id, f"Подтвердим продление. Уточните тип подписчика (введите номер):\n{subs_text}")
            # No active subs -> fallback to new flow
            await self.update_session(chat_id, STATE_WAIT_SUBSCR, {**ctx, "selected": [], "renew_mode": False})
            subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
            return MessageOut(chat_id, f"Активных подписок нет. Начнем заново. Уточните тип подписчика (введите номер):\n{subs_text}")
        if num == 2 or cmd == "изменить":
            # Start new flow with subscriber type first
            await self.update_session(chat_id, STATE_WAIT_SUBSCR, {**ctx, "selected": [], "renew_mode": False})
            subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
            return MessageOut(chat_id, f"Уточните тип подписчика (введите номер):\n{subs_text}")
        if num == 3 or cmd == "отменить":
            await self.log(chat_id, ctx.get("user_id"), "cancel_requested", {})
            # Soft ack
            await self.update_session(chat_id, STATE_START, {})
            return MessageOut(chat_id, "Ок, отменим после окончания текущего периода.")
        return MessageOut(chat_id, "Не понял. Напишите: продлить / изменить / отменить")

    def _selected_codes(self, ctx: dict) -> list[str]:
        return [it["plan"]["code"] for it in ctx.get("selected", [])]

    def _available_plans(self, ctx: dict) -> list[dict]:
        selected = set(self._selected_codes(ctx))
        return [p for p in PLANS if p["code"] not in selected]

    def _plans_text(self, plans: list[dict], subscr_code: Optional[str] = None) -> str:
        # Show only names. If subscriber type is known, show only its price (no dual pricing, no codes).
        if subscr_code:
            return "\n".join([
                f"{i+1} - {p['name']} — ${p['prices_usd'][subscr_code]}"
                for i, p in enumerate(plans)
            ])
        # Fallback (subscriber type unknown): show names only, no prices, no codes
        return "\n".join([f"{i+1} - {p['name']}" for i, p in enumerate(plans)])

    async def handle_plan(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        # choose a plan from available (exclude already picked)
        available = self._available_plans(ctx)
        idx = _is_digit_choice(text, len(available))
        if idx is not None:
            plan = available[idx - 1]
        else:
            plan = next((p for p in available if p["code"].lower() == text.strip().lower()), None)
        if not plan:
            plans_text = self._plans_text(available, (ctx.get("subscr") or {}).get("code"))
            return MessageOut(chat_id, f"Неверный выбор. Повторите (номер или код):\n{plans_text}")
        # store as current_plan awaiting term
        new_ctx = {**ctx, "current_plan": plan}
        await self.update_session(chat_id, STATE_WAIT_TERM_ITEM, new_ctx)
        await self.log(chat_id, ctx.get("user_id"), "plan_selected", {"plan": plan})
        terms_text = "\n".join([f"{i+1} - {t['name']}" for i, t in enumerate(TERMS)])
        return MessageOut(chat_id, f"Выберите срок для тарифа “{plan['name']}” (введите номер):\n{terms_text}")

    async def handle_add_more(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        # Option 1: Нет -> go to paytype
        choice = _is_digit_choice(text, 3)
        available = self._available_plans(ctx)
        if choice == 1:
            await self.update_session(chat_id, STATE_WAIT_PAYTYPE, ctx)
            pays_text = "\n".join([f"{i+1} - {p['title']}" for i, p in enumerate(PAY_TYPES)])
            return MessageOut(chat_id, f"Выберите тип оплаты для всей корзины (введите номер):\n{pays_text}")
        # Option 2/3: pick one of remaining plans
        if choice in (2, 3):
            idx = choice - 2
            if 0 <= idx < len(available):
                plan = available[idx]
                new_ctx = {**ctx, "current_plan": plan}
                await self.update_session(chat_id, STATE_WAIT_TERM_ITEM, new_ctx)
                terms_text = "\n".join([f"{i+1} - {t['name']}" for i, t in enumerate(TERMS)])
                return MessageOut(chat_id, f"Выберите срок для тарифа “{plan['name']}” (введите номер):\n{terms_text}")
        # Fallback
        # Reprint prompt
        base = "Добавить еще?\n1 - Нет"
        for i, p in enumerate(available[:2]):
            base += f"\n{2+i} - {p['name']}"
        return MessageOut(chat_id, base)

    async def handle_subscr(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        # Accept numeric index or code
        idx = _is_digit_choice(text, len(SUBSCRIBER_TYPES))
        subscr = None
        if idx is not None:
            subscr = SUBSCRIBER_TYPES[idx - 1]
        else:
            subscr = next((s for s in SUBSCRIBER_TYPES if s["code"].lower() == text.strip().lower()), None)
        if not subscr:
            subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
            return MessageOut(chat_id, f"Неверный выбор типа подписчика. Повторите (номер или код):\n{subs_text}")
        ctx = {**ctx, "subscr": subscr}
        # If we are in renew mode and items already selected, skip to pay type
        if ctx.get("renew_mode") and ctx.get("selected"):
            await self.update_session(chat_id, STATE_WAIT_PAYTYPE, ctx)
            pays_text = "\n".join([f"{i+1} - {p['title']}" for i, p in enumerate(PAY_TYPES)])
            return MessageOut(chat_id, f"Выберите тип оплаты для всей корзины (введите номер):\n{pays_text}")
        # Otherwise go pick the first plan
        await self.update_session(chat_id, STATE_WAIT_PLAN, ctx)
        plans_text = self._plans_text(self._available_plans(ctx), subscr.get("code"))
        return MessageOut(chat_id, f"Выберите тариф (введите номер):\n{plans_text}")

    async def handle_term_item(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        # Choose term for the currently selected plan
        idx = _is_digit_choice(text, len(TERMS))
        if idx is not None:
            term = TERMS[idx - 1]
        else:
            term = next((t for t in TERMS if t["code"].lower() == text.strip().lower()), None)
        if not term:
            terms_text = "\n".join([f"{i+1} - {t['name']}" for i, t in enumerate(TERMS)])
            return MessageOut(chat_id, f"Неверный выбор срока. Повторите (номер или код):\n{terms_text}")
        selected = list(ctx.get("selected", []))
        current_plan = ctx.get("current_plan")
        if not current_plan:
            # safety: go back to plan selection
            await self.update_session(chat_id, STATE_WAIT_PLAN, ctx)
            plans_text = self._plans_text(self._available_plans(ctx), (ctx.get("subscr") or {}).get("code"))
            return MessageOut(chat_id, f"Выберите тариф (введите номер):\n{plans_text}")
        selected.append({"plan": current_plan, "term": term})
        new_ctx = {**ctx, "selected": selected}
        # Decide whether to add more
        available = self._available_plans(new_ctx)
        if len(selected) >= 3 or not available:
            await self.update_session(chat_id, STATE_WAIT_PAYTYPE, new_ctx)
            pays_text = "\n".join([f"{i+1} - {p['title']}" for i, p in enumerate(PAY_TYPES)])
            return MessageOut(chat_id, f"Выберите тип оплаты для всей корзины (введите номер):\n{pays_text}")
        await self.update_session(chat_id, STATE_ADD_MORE, new_ctx)
        # Build add-more prompt dynamically based on remaining count (avoid index errors)
        prompt = [
            f"Тариф “{current_plan['name']}” на {term['name']} добавлен в корзину. Добавить еще?",
            "1 - Нет",
        ]
        for i, p in enumerate(available[:2]):
            prompt.append(f"{2+i} - {p['name']}")
        return MessageOut(chat_id, "\n".join(prompt))

    async def handle_paytype(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        # Accept numeric index or code
        idx = _is_digit_choice(text, len(PAY_TYPES))
        pay = None
        if idx is not None:
            pay = PAY_TYPES[idx - 1]
        else:
            pay = next((p for p in PAY_TYPES if p["code"].lower() == text.strip().lower()), None)
        if not pay:
            pays_text = "\n".join([f"{i+1} - {p['title']}" for i, p in enumerate(PAY_TYPES)])
            return MessageOut(chat_id, f"Неверный тип оплаты. Повторите (номер или код):\n{pays_text}")
        if not ctx.get("subscr"):
            # Safety: ask subscriber type first
            subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
            await self.update_session(chat_id, STATE_WAIT_SUBSCR, ctx)
            return MessageOut(chat_id, f"Уточните тип подписчика (введите номер):\n{subs_text}")
        # Build itemized confirmation for the whole cart
        ctx = {**ctx, "pay": pay}
        items = ctx.get("selected", [])
        if not items:
            # If user reached here without items (should not happen), redirect to plan
            await self.update_session(chat_id, STATE_WAIT_PLAN, ctx)
            plans_text = self._plans_text(self._available_plans(ctx), (ctx.get("subscr") or {}).get("code"))
            return MessageOut(chat_id, f"Корзина пуста. Выберите тариф (введите номер):\n{plans_text}")
        subscr_code = ctx["subscr"]["code"]
        lines = []
        total = 0
        for it in items:
            unit = it["plan"]["prices_usd"][subscr_code]
            months = it["term"]["months"]
            subtotal = unit * months
            total += subtotal
            lines.append(f"• {it['plan']['name']} — {it['term']['name']}: ${unit}/мес × {months} = ${subtotal}")
        renew_note = " (продление с конца текущего периода)" if ctx.get("renew_mode") else ""
        confirm_text = (
            "Проверьте корзину" + renew_note + ":\n" +
            "\n".join(lines) +
            f"\nОплата: {pay['title']}\nИтого: ${total} USD\n\nПодтвердить? Введите 'да', 'нет' или 'изменить'."
        )
        await self.update_session(chat_id, STATE_CONFIRM, ctx)
        return MessageOut(chat_id, confirm_text)

    async def handle_confirm(self, chat_id: str, text: str, ctx: dict) -> MessageOut:
        # Special command: switch to modify flow directly from confirmation
        if text.strip().lower() in ("изменить", "change", "edit"):
            new_ctx = {**ctx}
            new_ctx.pop("current_plan", None)
            new_ctx["selected"] = []
            new_ctx["renew_mode"] = False
            await self.update_session(chat_id, STATE_WAIT_SUBSCR, new_ctx)
            subs_text = "\n".join([f"{i+1} - {s['title']}" for i, s in enumerate(SUBSCRIBER_TYPES)])
            return MessageOut(chat_id, f"Ок, изменим. Уточните тип подписчика (введите номер):\n{subs_text}")
        if text.strip().lower() not in ("да", "yes", "y"):
            # As per spec: if user declines at renew confirm, restart flow
            await self.update_session(chat_id, STATE_START, {})
            return MessageOut(chat_id, "Ок, не подтверждено. Введите /menu для начала заново.")
        # create pending confirmation and pseudo payment link (for whole cart)
        await self.expire_old_confirmations()
        subscr_code = ctx.get("subscr", {}).get("code")
        items = ctx.get("selected", [])
        total_usd = 0
        payload_items = []
        for it in items:
            unit = it["plan"]["prices_usd"].get(subscr_code) if subscr_code else None
            months = it["term"]["months"]
            subtotal = (unit * months) if unit is not None else None
            if subtotal is not None:
                total_usd += subtotal
            payload_items.append({
                "plan_code": it["plan"]["code"],
                "term_code": it["term"]["code"],
                "months": months,
                "unit_usd": unit,
                "subtotal_usd": subtotal,
            })
        payload = {
            "items": payload_items,
            "subscriber_type": ctx.get("subscr"),
            "pay": ctx.get("pay"),
            "total_usd": total_usd,
            "renew_mode": bool(ctx.get("renew_mode")),
        }
        conf = await self.create_confirmation(ctx.get("user_id"), chat_id, payload)
        payment_link = f"https://pay.example.com/i/{conf['id']}"
        exp_local = conf["expires_at"].astimezone(timezone(timedelta(hours=3)))
        text_out = (
            "Счет создан. Ссылка на оплату (тест): "
            f"{payment_link}\n"
            f"Итого: ${total_usd} USD\n"
            f"Действует до: {exp_local.strftime('%d.%m.%Y %H:%M')} (МСК)."
        )
        await self.log(chat_id, ctx.get("user_id"), "invoice_created", {"confirmation_id": conf["id"]})
        await self.update_session(chat_id, STATE_START, {})
        return MessageOut(chat_id, text_out)

    async def handle_status(self, chat_id: str, user_id: Optional[str]) -> MessageOut:
        # Provide placeholder subscription status
        if not user_id:
            return MessageOut(chat_id, "Пока не знаем пользователя. Начните с /start")
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT plan_code, term_code, ends_at
                FROM subscriptions
                WHERE user_id=$1 AND status='active'
                ORDER BY ends_at DESC
                LIMIT 1
                """,
                user_id,
            )
        if not row:
            return MessageOut(chat_id, "Активная подписка не найдена.")
        ends_at = row[2]
        days_left = max(0, (ends_at.date() - datetime.now(timezone.utc).date()).days)
        return MessageOut(chat_id, f"Подписка активна. Осталось дней: {days_left}.")

    async def route(self, chat_id: str, text: str) -> MessageOut:
        # housekeeping
        await self.expire_old_confirmations()

        sess = await self.get_session(chat_id)
        state = sess["state"]
        ctx = sess["context"] or {}

        # commands
        if text.strip().lower() in ("/start",):
            return await self.handle_start(chat_id)
        if text.strip().lower() in ("/menu", "меню"):
            return MessageOut(
                chat_id,
                "Выберите действие:\n"
                "/start - Начать оформление подписки\n"
                "/status - Проверить статус подписки\n"
                "оператор: <текст> - Связаться с оператором\n"
                "/help - Помощь",
            )
        if text.strip().lower() in ("/status", "статус", "статус подписки"):
            return await self.handle_status(chat_id, ctx.get("user_id"))

        # state routing
        if state == STATE_WAIT_EMAIL:
            return await self.handle_email(chat_id, text)
        elif state == STATE_EXISTING_MENU:
            return await self.handle_existing_menu(chat_id, text, ctx)
        elif state == STATE_WAIT_PLAN:
            return await self.handle_plan(chat_id, text, ctx)
        elif state == STATE_WAIT_SUBSCR:
            return await self.handle_subscr(chat_id, text, ctx)
        elif state == STATE_WAIT_TERM_ITEM:
            return await self.handle_term_item(chat_id, text, ctx)
        elif state == STATE_ADD_MORE:
            return await self.handle_add_more(chat_id, text, ctx)
        elif state == STATE_WAIT_PAYTYPE:
            return await self.handle_paytype(chat_id, text, ctx)
        elif state == STATE_CONFIRM:
            return await self.handle_confirm(chat_id, text, ctx)
        elif state == STATE_STATUS:
            return await self.handle_status(chat_id, ctx.get("user_id"))
        else:
            # default
            return MessageOut(
                chat_id,
                "Команда не распознана. Введите /menu для доступных действий.",
            )
