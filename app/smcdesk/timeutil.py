"""Zona horaria operativa de DesDiBot: Caracas, Distrito Capital (GMT-4)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

APP_TIMEZONE = "America/Caracas"
APP_UTC_OFFSET = "-04:00"
CARACAS_TZ = timezone(timedelta(hours=-4), name="GMT-4")


def caracas_datetime(ms: int | float) -> datetime:
    return datetime.fromtimestamp(float(ms) / 1000, CARACAS_TZ)


def caracas_day_start_ms(ms: int | float) -> int:
    """Instante UTC en milisegundos de la medianoche de Caracas (04:00 UTC)."""
    local = caracas_datetime(ms)
    return int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
