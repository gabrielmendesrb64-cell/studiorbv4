"""Utilitários: fuso horário, validações, dinheiro, telefone e erros da API."""
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")

MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
             "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


class ApiError(Exception):
    def __init__(self, message, status=400, field=None, code=None, extra=None):
        super().__init__(message)
        self.message, self.status, self.field, self.code, self.extra = message, status, field, code, extra or {}


def now_sp():
    return datetime.now(TZ)


def today_sp():
    return now_sp().date()


def now_iso():
    return now_sp().isoformat(timespec="seconds")


# ---------- validações ----------
def clean_str(value, field, label, required=False, max_len=200):
    value = (value or "").strip() if isinstance(value, str) or value is None else str(value).strip()
    if required and not value:
        raise ApiError(f"Informe {label}.", 400, field)
    if len(value) > max_len:
        raise ApiError(f"{label[0].upper() + label[1:]} deve ter no máximo {max_len} caracteres.", 400, field)
    return value or None


def parse_date(value, field="date", label="a data"):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ApiError(f"Informe {label} válida.", 400, field)


def parse_time(value, field="time", label="o horário"):
    if not isinstance(value, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ApiError(f"Informe {label} válido (HH:MM).", 400, field)
    return value


def time_to_min(t):
    return int(t[:2]) * 60 + int(t[3:])


def parse_int(value, field, label, minimum=0, maximum=10_000_000, required=True):
    if value is None or value == "":
        if required:
            raise ApiError(f"Informe {label}.", 400, field)
        return None
    if isinstance(value, bool):
        raise ApiError(f"{label[0].upper() + label[1:]} inválido.", 400, field)
    try:
        n = int(value)
        if isinstance(value, float) and value != n:
            raise ValueError
    except (ValueError, TypeError):
        raise ApiError(f"{label[0].upper() + label[1:]} inválido.", 400, field)
    if n < minimum or n > maximum:
        raise ApiError(f"{label[0].upper() + label[1:]} fora do intervalo permitido.", 400, field)
    return n


def parse_cents(value, field, label, required=True):
    """Aceita inteiro em centavos."""
    return parse_int(value, field, label, 0, 99_999_999, required)


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def clean_email(value, field="email", required=False):
    value = clean_str(value, field, "o e-mail", required, 254)
    if value and not EMAIL_RE.match(value):
        raise ApiError("Informe um e-mail válido.", 400, field)
    return value.lower() if value else None


def normalize_phone(value, field="phone"):
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    if len(digits) not in (10, 11):
        raise ApiError("Informe um telefone válido com DDD (10 ou 11 dígitos).", 400, field)
    return digits


def valid_password(pw, field="password"):
    if not isinstance(pw, str) or len(pw) < 8:
        raise ApiError("A senha deve ter pelo menos 8 caracteres.", 400, field)
    if len(pw) > 200:
        raise ApiError("Senha muito longa.", 400, field)
    if not (re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw)):
        raise ApiError("A senha deve conter letras e números.", 400, field)
    return pw


# ---------- períodos do financeiro ----------
def period_bounds(mode, ref):
    """ref = 'YYYY-MM'. Retorna (inicio, fim, rótulo, meses[(YYYY-MM, rótulo)])."""
    try:
        year, month = int(ref[:4]), int(ref[5:7])
        date(year, month, 1)
        if len(ref) != 7 or ref[4] != "-":
            raise ValueError
    except (ValueError, TypeError, IndexError):
        raise ApiError("Referência inválida (use AAAA-MM).", 400, "ref")
    if mode == "monthly":
        first, last = month, month
        label = f"{MONTHS_PT[month - 1].capitalize()} de {year}"
        short = f"{month:02d}/{year}"
    elif mode == "quarterly":
        q = (month - 1) // 3
        first, last = q * 3 + 1, q * 3 + 3
        label = f"{q + 1}º trimestre de {year}"
        short = f"{q + 1}º tri/{year}"
    elif mode == "annual":
        first, last = 1, 12
        label = str(year)
        short = str(year)
    else:
        raise ApiError("Visualização inválida.", 400, "mode")
    nxt = date(year + (last // 12), last % 12 + 1, 1)
    start = date(year, first, 1)
    end = date.fromordinal(nxt.toordinal() - 1)
    months = [(f"{year}-{m:02d}", f"{MONTHS_PT[m - 1][:3].capitalize()}/{str(year)[2:]}") for m in range(first, last + 1)]
    detail = (f"{MONTHS_PT[first - 1][:3]}–{MONTHS_PT[last - 1][:3]}" if first != last else MONTHS_PT[first - 1])
    return start.isoformat(), end.isoformat(), label, short, detail, months
