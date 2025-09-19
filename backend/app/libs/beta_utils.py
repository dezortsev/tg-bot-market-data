from typing import List

# Temporary RU domains list for beta-email routing
RU_DOMAINS: List[str] = [
    "mail.ru",
    "yandex.ru",
    "rambler.ru",
    "bk.ru",
    "list.ru",
    "inbox.ru",
]


def is_ru_domain(email: str) -> bool:
    """Return True if email domain is in temporary RU list."""
    try:
        domain = email.split("@", 1)[1].lower()
    except Exception:
        return False
    return domain in RU_DOMAINS


def validate_email_basic(email: str) -> bool:
    """Very basic email validation: contains one @ and a dot in the domain."""
    if "@" not in email:
        return False
    local, domain = email.split("@", 1)
    if not local or not domain or "." not in domain:
        return False
    return True
