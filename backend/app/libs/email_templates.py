from typing import Dict
from datetime import datetime

BRAND = "Market Data"
SUPPORT_EMAIL = "support@lime-prime.com"
# Alias for compatibility
SUPPORT_ADDRESS = SUPPORT_EMAIL


def render_payment_ready_email(context: Dict) -> Dict[str, str]:
    """
    Render email notifying user that payment link is ready (placeholder).
    Returns {"subject", "html", "text"}
    """
    plan = context.get("plan_name", "Ваш план")
    price = context.get("price", "—")
    term = context.get("term", "—")
    link = context.get("payment_link", "#")
    exp_at: datetime | None = context.get("expires_at")
    exp_str = exp_at.strftime("%d.%m.%Y %H:%M") if isinstance(exp_at, datetime) else ""

    subject = f"{BRAND}: Счет к оплате — {plan} ({term})"
    html = f"""
    <div style='font-family:Inter,system-ui,sans-serif;color:#e5e7eb;background:#111827;padding:20px'>
      <h2 style='color:#34d399;margin:0 0 12px'>{BRAND}</h2>
      <p>Подготовили счет к оплате:</p>
      <ul>
        <li>Тариф: <b>{plan}</b></li>
        <li>Срок: <b>{term}</b></li>
        <li>Стоимость: <b>{price}</b></li>
      </ul>
      <p>Ссылка на оплату действует до: <b>{exp_str}</b></p>
      <p><a href='{link}' style='color:#f59e0b'>Перейти к оплате</a></p>
      <hr style='border-color:#374151' />
      <p style='color:#9ca3af'>Если возникли вопросы, напишите на {SUPPORT_EMAIL}</p>
    </div>
    """
    text = (
        f"{BRAND}: Счет к оплате — {plan} ({term})\n"
        f"Стоимость: {price}\n"
        f"Ссылка: {link}\n"
        f"Действует до: {exp_str}\n"
        f"Поддержка: {SUPPORT_EMAIL}\n"
    )
    return {"subject": subject, "html": html, "text": text}


def render_activation_email(context: Dict) -> Dict[str, str]:
    plan = context.get("plan_name", "Ваш план")
    term = context.get("term", "—")
    until = context.get("until")
    until_str = until.strftime("%d.%m.%Y") if isinstance(until, datetime) else "—"
    subject = f"{BRAND}: Подписка активирована — {plan} ({term})"
    html = f"""
    <div style='font-family:Inter,system-ui,sans-serif;color:#e5e7eb;background:#111827;padding:20px'>
      <h2 style='color:#34d399;margin:0 0 12px'>{BRAND}</h2>
      <p>Ваша подписка активирована до <b>{until_str}</b>.</p>
      <p>Тариф: <b>{plan}</b> — период: <b>{term}</b>.</p>
      <p>Инструкции по входу будут направлены отдельно.</p>
      <p style='color:#9ca3af'>Поддержка: {SUPPORT_EMAIL}</p>
    </div>
    """
    text = (
        f"{BRAND}: Подписка активирована — {plan} ({term})\n"
        f"Действует до: {until_str}\n"
        f"Поддержка: {SUPPORT_EMAIL}\n"
    )
    return {"subject": subject, "html": html, "text": text}


def render_expiry_warning_email(context: Dict) -> Dict[str, str]:
    days = context.get("days", 1)
    subject = f"{BRAND}: Подписка заканчивается через {days} дн."
    html = (
        f"<p>Ваша подписка заканчивается через {days} день(дней). Вы можете продлить в личном кабинете.</p>"
        f"<p>Поддержка: {SUPPORT_EMAIL}</p>"
    )
    text = (
        f"{BRAND}: Подписка заканчивается через {days} дн.\n"
        f"Поддержка: {SUPPORT_EMAIL}\n"
    )
    return {"subject": subject, "html": html, "text": text}


def render_expired_email(context: Dict) -> Dict[str, str]:
    subject = f"{BRAND}: Подписка закончилась"
    html = (
        f"<p>Срок действия вашей подписки истек. Будем рады видеть вас снова.</p>"
        f"<p>Поддержка: {SUPPORT_EMAIL}</p>"
    )
    text = (
        f"{BRAND}: Подписка закончилась\n"
        f"Поддержка: {SUPPORT_EMAIL}\n"
    )
    return {"subject": subject, "html": html, "text": text}


# Support email helpers for operator handoff

def render_support_subject(chat_id: str) -> str:
    return f"Telegram: обращение #{chat_id}"


def render_support_html(chat_id: str, text: str) -> str:
    return (
        f"<h3>Обращение из Telegram</h3>"
        f"<p><b>Чат:</b> {chat_id}</p>"
        f"<p><b>Текст:</b></p>"
        f"<pre>{text}</pre>"
    )


def render_support_plain(chat_id: str, text: str) -> str:
    return f"Обращение из Telegram\nЧат: {chat_id}\n\n{text}"
