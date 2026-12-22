"""Captura gráfica de la estructura de mercado en el momento de una entrada OKX Demo.

Se genera en el servidor como SVG puro (sin navegador ni dependencias externas) para que
quede inmutable aunque el móvil esté apagado. El SVG se guarda en SQLite junto al trade.
"""
from __future__ import annotations

from datetime import datetime
from html import escape
import math
from typing import Any, Sequence

from .timeutil import CARACAS_TZ


def _caracas(ms: int, fmt: str = "%Y-%m-%d %H:%M:%S GMT-4") -> str:
    try: return datetime.fromtimestamp(int(ms) / 1000, CARACAS_TZ).strftime(fmt)
    except Exception: return "—"


def _price(v: float) -> str:
    return f"{v:,.2f}" if abs(v) >= 100 else f"{v:,.4f}"


def render_entry_snapshot(bars: Sequence[Any], *, inst_id: str, timeframe: str, side: int, entry: float, stop: float, take: float, signal_time: int, opened_at: int | None = None, config_version: int | None = None) -> bytes:
    """Dibuja las velas previas y los niveles reales de la entrada confirmada.

    ``bars`` debe contener velas cerradas en orden cronológico e incluir la vela que
    originó la señal. Lanza ValueError si no hay datos válidos; el llamador decide.
    """
    if not bars: raise ValueError("No hay velas para la captura de entrada.")
    ordered = sorted((b for b in bars if float(b.h) >= float(b.l) and float(b.h) > 0), key=lambda b: int(b.t))
    signal_idx = next((i for i, b in enumerate(ordered) if int(b.t) >= int(signal_time)), len(ordered) - 1)
    window = ordered[max(0, signal_idx - 95): signal_idx + 1]
    if len(window) < 2: raise ValueError("Se necesitan al menos dos velas para la captura.")
    entry, stop, take = float(entry), float(stop), float(take)
    lows = [float(b.l) for b in window] + [stop, take, entry]
    highs = [float(b.h) for b in window] + [stop, take, entry]
    lo0, hi0 = min(lows), max(highs)
    if not (hi0 > lo0 and entry > 0): raise ValueError("Niveles de precio inválidos para la captura.")
    pad = (hi0 - lo0) * 0.055; lo, hi = lo0 - pad, hi0 + pad
    W, H = 1200, 720; x0, x1 = 64.0, 1058.0; top, bottom = 112.0, 506.0; vtop, vbottom = 548.0, 625.0
    def y(v: float) -> float: return top + (hi - float(v)) / (hi - lo) * (bottom - top)
    def esc(v: Any) -> str: return escape(str(v), quote=True)
    step = (x1 - x0) / len(window); body = max(2.0, min(13.0, step * 0.62))
    volume_max = max([float(getattr(b, "v", 0) or 0) for b in window] + [1e-9])
    parts: list[str] = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Captura de entrada {esc(inst_id)}">')
    parts.append('<defs><linearGradient id="db-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#07140f"/><stop offset="1" stop-color="#0c1c17"/></linearGradient></defs>')
    parts.append(f'<rect width="{W}" height="{H}" rx="18" fill="url(#db-bg)"/>')
    parts.append(f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="none" stroke="#1d3b31" stroke-width="2"/>')
    side_long = int(side) > 0; side_txt = "LARGO" if side_long else "CORTO"; side_col = "#35d6a4" if side_long else "#ff7185"
    parts.append('<text x="64" y="45" fill="#e9f7f1" font-family="Segoe UI,Arial,sans-serif" font-size="27" font-weight="700">DesDiBot · Captura de entrada</text>')
    parts.append(f'<text x="64" y="72" fill="#39d8b0" font-family="Segoe UI,Arial,sans-serif" font-size="13" font-weight="700" letter-spacing="1.3">{esc(inst_id)} · {esc(timeframe)} · SWAP USDT · DATOS OKX PÚBLICOS</text>')
    pill = "#12392e" if side_long else "#3a1e27"
    parts.append(f'<rect x="1012" y="24" width="124" height="36" rx="18" fill="{pill}" stroke="{side_col}"/>')
    parts.append(f'<text x="1074" y="48" text-anchor="middle" fill="{side_col}" font-family="Segoe UI,Arial,sans-serif" font-size="15" font-weight="700">{side_txt}</text>')
    parts.append(f'<text x="64" y="94" fill="#a8c8bc" font-family="Segoe UI,Arial,sans-serif" font-size="12">Vela de señal {esc(_caracas(signal_time, "%Y-%m-%d %H:%M GMT-4"))}' + (f' · Entrada confirmada {esc(_caracas(int(opened_at), "%H:%M:%S GMT-4"))}' if opened_at else '') + (f' · Config v{int(config_version)}' if config_version else '') + '</text>')
    # Cuadrícula y eje de precios
    for n in range(6):
        v = lo + (hi - lo) * n / 5; yy = y(v)
        parts.append(f'<line x1="{x0}" y1="{yy:.2f}" x2="{x1}" y2="{yy:.2f}" stroke="#1b332b" stroke-width="1"/>')
        parts.append(f'<text x="{x1+9:.1f}" y="{yy+4:.2f}" fill="#86aa9d" font-family="Consolas,monospace" font-size="11">{esc(_price(v))}</text>')
    # Zonas de riesgo y beneficio
    ye, ys, yt = y(entry), y(stop), y(take)
    parts.append(f'<rect x="{x0}" y="{min(ye,ys):.2f}" width="{x1-x0}" height="{abs(ys-ye):.2f}" fill="#ff6474" opacity="0.075"/>')
    parts.append(f'<rect x="{x0}" y="{min(ye,yt):.2f}" width="{x1-x0}" height="{abs(yt-ye):.2f}" fill="#35d6a4" opacity="0.065"/>')
    # Volumen
    parts.append(f'<line x1="{x0}" y1="{vbottom}" x2="{x1}" y2="{vbottom}" stroke="#22443a" stroke-width="1"/>')
    parts.append(f'<text x="{x0}" y="{vtop-10}" fill="#688d80" font-family="Segoe UI,Arial,sans-serif" font-size="10" letter-spacing="1">VOLUMEN</text>')
    for i, b in enumerate(window):
        cx = x0 + (i + 0.5) * step; o, h, l, c = float(b.o), float(b.h), float(b.l), float(b.c); up = c >= o
        col = "#32d3a1" if up else "#ff677c"
        parts.append(f'<line x1="{cx:.2f}" y1="{y(h):.2f}" x2="{cx:.2f}" y2="{y(l):.2f}" stroke="{col}" stroke-width="1.25"/>')
        yt_, yb_ = y(max(o, c)), y(min(o, c)); bh = max(1.0, yb_ - yt_)
        parts.append(f'<rect x="{cx-body/2:.2f}" y="{yt_:.2f}" width="{body:.2f}" height="{bh:.2f}" rx="0.7" fill="{col}" opacity="{0.96 if up else 0.88}"/>')
        v = float(getattr(b, "v", 0) or 0) / volume_max; vh = max(0.0, v * (vbottom - vtop))
        parts.append(f'<rect x="{cx-body/2:.2f}" y="{vbottom-vh:.2f}" width="{body:.2f}" height="{vh:.2f}" fill="{col}" opacity="0.30"/>')
    # Línea vertical de la vela de señal
    sx = x0 + (len(window) - 0.5) * step
    parts.append(f'<line x1="{sx:.2f}" y1="{top}" x2="{sx:.2f}" y2="{vbottom}" stroke="#f4cc5b" stroke-width="1" stroke-dasharray="4 5" opacity="0.65"/>')
    parts.append(f'<text x="{sx-6:.2f}" y="{top-9}" text-anchor="end" fill="#f4cc5b" font-family="Segoe UI,Arial,sans-serif" font-size="10" font-weight="700">SEÑAL</text>')
    # Niveles: beneficio, pérdida y entrada (van encima para leerse bien)
    def level(value: float, yy: float, color: str, label: str, dash: str = "") -> None:
        parts.append(f'<line x1="{x0}" y1="{yy:.2f}" x2="{x1}" y2="{yy:.2f}" stroke="{color}" stroke-width="1.6"' + (f' stroke-dasharray="{dash}"' if dash else '') + '/>')
        parts.append(f'<rect x="{x1+6:.1f}" y="{yy-11:.2f}" width="124" height="22" rx="5" fill="#0b211b" stroke="{color}" stroke-opacity="0.65"/>')
        parts.append(f'<text x="{x1+14:.1f}" y="{yy+4:.2f}" fill="{color}" font-family="Consolas,monospace" font-size="10.5" font-weight="700">{esc(label)} {esc(_price(value))}</text>')
    level(take, yt, "#35d6a4", "TP", "8 5")
    level(stop, ys, "#ff7185", "SL", "8 5")
    level(entry, ye, "#58dcff", "ENTRADA", "")
    # Etiqueta de R:R real
    risk = abs(entry - stop); rr = abs(take - entry) / risk if risk > 0 else 0
    parts.append(f'<rect x="{x0+10}" y="{top+10}" width="238" height="29" rx="7" fill="#0b201a" stroke="#21473b"/>')
    parts.append(f'<text x="{x0+21}" y="{top+29}" fill="#d6eee5" font-family="Consolas,monospace" font-size="12">Riesgo 1R · Objetivo {rr:.2f}R</text>')
    # Etiquetas de tiempo
    for frac, anchor in ((0, "start"), (0.5, "middle"), (1, "end")):
        ii = min(len(window)-1, int(frac * (len(window)-1)))
        tx = x0 + (ii + 0.5) * step
        label = datetime.fromtimestamp(int(window[ii].t)/1000, CARACAS_TZ).strftime("%d/%m %H:%M")
        parts.append(f'<text x="{tx:.2f}" y="{vbottom+23}" text-anchor="{anchor}" fill="#7fa699" font-family="Consolas,monospace" font-size="11">{esc(label)} GMT-4</text>')
    parts.append(f'<text x="64" y="682" fill="#a6c7ba" font-family="Segoe UI,Arial,sans-serif" font-size="12">Últimas {len(window)} velas cerradas antes de la entrada · zonas sombreadas = riesgo (rojo) y beneficio (verde) · horas de Caracas (GMT-4).</text>')
    parts.append(f'<text x="64" y="702" fill="#587b6f" font-family="Segoe UI,Arial,sans-serif" font-size="11">Foto inmutable generada al confirmar la orden y su OCO en OKX Demo (dinero ficticio). No modifica la operación.</text>')
    parts.append('</svg>')
    return ("\n".join(parts) + "\n").encode("utf-8")


REVIEW_INTERVALS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


def review_plan(entry_ts: int, exit_ts: int) -> tuple[str, int, int]:
    """Elige una temporalidad suficientemente fina para ver el desarrollo y devuelve [inicio, fin] en ms."""
    start, end = int(min(entry_ts, exit_ts)), int(max(entry_ts, exit_ts))
    timeframe, pre = "4h", 40
    for candidate in ("1m", "5m", "15m", "1h", "4h"):
        step = REVIEW_INTERVALS[candidate]
        if math.ceil(max(1, end - start) / step) + pre + 2 <= 260:
            timeframe = candidate
            break
    step = REVIEW_INTERVALS[timeframe]
    first_bar = (start // step) * step
    last_bar = (end // step) * step
    return timeframe, int(first_bar - pre * step), int(last_bar)


def _duration_text(ms: int) -> str:
    secs = max(0, int(round(ms / 1000)))
    if secs < 60: return f"{secs} s"
    hours, rem = divmod(secs, 3600); minutes, seconds = divmod(rem, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days} d {hours} h {minutes} min"
    pieces = []
    if hours: pieces.append(f"{hours} h")
    if minutes or hours: pieces.append(f"{minutes} min")
    if seconds or not pieces: pieces.append(f"{seconds} s")
    return " ".join(pieces)


def _exit_style(reason: str, trigger_kind: str | None, exit_price: float, stop: float, take: float) -> tuple[str, str, float | None]:
    kind = str(trigger_kind or "").lower()
    reason_l = str(reason or "").lower()
    if kind not in ("sl", "tp") and "sl/tp" in reason_l:
        kind = "sl" if abs(exit_price - stop) <= abs(exit_price - take) else "tp"
    if kind == "sl": return "STOP LOSS EJECUTADO", "#ff7185", stop
    if kind == "tp": return "TAKE PROFIT EJECUTADO", "#35d6a4", take
    if "manual" in reason_l: return "CIERRE MANUAL", "#ffce66", None
    if "tiempo" in reason_l: return "CIERRE POR TIEMPO MÁXIMO", "#ffce66", None
    if "protección ausente" in reason_l or "proteccion ausente" in reason_l: return "CIERRE DE EMERGENCIA", "#ffce66", None
    if "externo" in reason_l: return "CIERRE EXTERNO", "#ffce66", None
    return "CIERRE", "#ffce66", None


def render_trade_review(bars: Sequence[Any], *, inst_id: str, timeframe: str, side: int, entry: float, stop: float, take: float,
                        exit_price: float, entry_ts: int, exit_ts: int, reason: str = "SL/TP OKX", trigger_kind: str | None = None,
                        pnl: float | None = None, r_multiple: float | None = None, config_version: int | None = None,
                        exit_verified: bool = True) -> bytes:
    """SVG de revisión posterior al cierre: desarrollo de velas, instantes reales y niveles ejecutados.

    No es una captura de entrada retocada: se genera al registrar el cierre y usa la ventana
    pública desde antes de abrir hasta la vela que contiene la salida. No ejecuta órdenes.
    """
    if not bars: raise ValueError("No hay velas para la revisión al cierre.")
    ordered = sorted((b for b in bars if float(b.h) >= float(b.l) and float(b.h) > 0), key=lambda b: int(b.t))
    entry, stop, take, exit_price = float(entry), float(stop), float(take), float(exit_price)
    entry_ts, exit_ts = int(entry_ts), int(exit_ts)
    if len(ordered) < 2 or not (entry > 0 and exit_price > 0 and stop > 0 and take > 0): raise ValueError("Datos insuficientes para la revisión.")
    step_ms = REVIEW_INTERVALS.get(str(timeframe), 60_000)
    first_t, last_t = int(ordered[0].t), int(ordered[-1].t)
    exit_label, exit_color, trigger_level = _exit_style(reason, trigger_kind, exit_price, stop, take)
    side_long = int(side) > 0; side_txt = "LARGO" if side_long else "CORTO"; side_col = "#35d6a4" if side_long else "#ff7185"; pill = "#12392e" if side_long else "#3a1e27"
    W, H, x0, x1, top, bottom, vtop, vbottom = 1200, 720, 64.0, 1058.0, 158.0, 504.0, 548.0, 623.0
    lows = [float(b.l) for b in ordered] + [entry, exit_price]
    highs = [float(b.h) for b in ordered] + [entry, exit_price]
    if trigger_level is not None:
        lows.append(trigger_level); highs.append(trigger_level)
    lo0, hi0 = min(lows), max(highs)
    if not hi0 > lo0: hi0 = lo0 + max(1.0, abs(lo0) * 0.001)
    pad = (hi0 - lo0) * 0.065; lo, hi = lo0 - pad, hi0 + pad
    def y(v: float) -> float: return top + (hi - float(v)) / (hi - lo) * (bottom - top)
    def esc(v: Any) -> str: return escape(str(v), quote=True)
    def hm(ms: int) -> str: return _caracas(int(ms), "%H:%M:%S")
    def x_at(ms: int) -> float:
        return max(x0, min(x1, x0 + ((int(ms) - first_t) / step_ms + 0.5) / max(1, len(ordered)) * (x1 - x0)))
    def signed_num(v: float | None, suffix: str = "") -> str:
        if v is None or not isinstance(v, (int, float)) or math.isnan(float(v)): return "—"
        sign = "+" if v > 0 else "−" if v < 0 else ""
        return sign + f"{abs(v):,.2f}".replace(",", "§").replace(".", ",").replace("§", ".") + suffix
    parts: list[str] = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Revisión al cierre {esc(inst_id)}">')
    parts.append('<defs><linearGradient id="db-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#07140f"/><stop offset="1" stop-color="#0c1c17"/></linearGradient></defs>')
    parts.append(f'<rect width="{W}" height="{H}" rx="18" fill="url(#db-bg)"/><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="none" stroke="#1d3b31" stroke-width="2"/>')
    parts.append('<text x="64" y="45" fill="#e9f7f1" font-family="Segoe UI,Arial,sans-serif" font-size="27" font-weight="700">DesDiBot · Revisión al cierre</text>')
    parts.append(f'<text x="64" y="72" fill="#39d8b0" font-family="Segoe UI,Arial,sans-serif" font-size="13" font-weight="700" letter-spacing="1.15">{esc(inst_id)} · {esc(timeframe)} · {side_txt} · {esc(exit_label)} · VELAS PÚBLICAS OKX</text>')
    parts.append(f'<rect x="1012" y="24" width="124" height="36" rx="18" fill="{pill}" stroke="{side_col}"/><text x="1074" y="48" text-anchor="middle" fill="{side_col}" font-family="Segoe UI,Arial,sans-serif" font-size="15" font-weight="700">{side_txt}</text>')
    # Resumen de la operación cerrada
    pnl_color = "#35d6a4" if (pnl is not None and pnl >= 0) else "#ff7185" if pnl is not None else "#c9d9d2"
    parts.append(f'<rect x="{x0:.0f}" y="84" width="{x1-x0:.0f}" height="45" rx="9" fill="#0a1f19" stroke="#21473b"/>')
    cols = [
        (f"ENTRADA · {hm(entry_ts)} GMT-4", f"{_price(entry)} USDT", "#58dcff"),
        (f"{exit_label} · {hm(exit_ts)} GMT-4", f"{_price(exit_price)} USDT", exit_color),
        ("RESULTADO", (signed_num(pnl, " USDT") if pnl is not None else "—") + (f" · {signed_num(r_multiple)}R" if r_multiple is not None else ""), pnl_color),
        ("DURACIÓN", _duration_text(exit_ts - entry_ts) + (f" · Config v{int(config_version)}" if config_version else ""), "#c9d9d2"),
    ]
    colw = (x1 - x0) / 4
    for i, (lab, val, col) in enumerate(cols):
        cx = x0 + 15 + i * colw
        if i: parts.append(f'<line x1="{x0+i*colw:.1f}" y1="92" x2="{x0+i*colw:.1f}" y2="121" stroke="#1b3a30" stroke-width="1"/>')
        parts.append(f'<text x="{cx:.1f}" y="100" fill="#7da598" font-family="Consolas,monospace" font-size="8.5" letter-spacing="0.4">{esc(lab)}</text>')
        parts.append(f'<text x="{cx:.1f}" y="119" fill="{col}" font-family="Consolas,monospace" font-size="13" font-weight="700">{esc(val)}</text>')
    # Cuadrícula y eje de precios
    for n in range(6):
        v = lo + (hi - lo) * n / 5; yy = y(v)
        parts.append(f'<line x1="{x0}" y1="{yy:.2f}" x2="{x1}" y2="{yy:.2f}" stroke="#1b332b" stroke-width="1"/>')
        parts.append(f'<text x="{x1+9:.1f}" y="{yy+4:.2f}" fill="#73998b" font-family="Consolas,monospace" font-size="10.5">{esc(_price(v))}</text>')
    # Zona recorrida entre ejecución real y salida real
    pnl_fill = "#35d6a4" if exit_price * int(side) >= entry * int(side) else "#ff6474"
    parts.append(f'<rect x="{x0}" y="{min(y(entry),y(exit_price)):.2f}" width="{x1-x0}" height="{abs(y(exit_price)-y(entry)):.2f}" fill="{pnl_fill}" opacity="0.07"/>')
    parts.append(f'<text x="{x0:.0f}" y="{vtop-10:.0f}" fill="#688d80" font-family="Segoe UI,Arial,sans-serif" font-size="10" letter-spacing="1">VOLUMEN</text>')
    # Velas y volumen
    nbars = len(ordered); chart_w = x1 - x0; step = chart_w / nbars; body = max(1.5, min(13.0, step * 0.64))
    volume_max = max([float(getattr(b, "v", 0) or 0) for b in ordered] + [1e-9])
    for i, b in enumerate(ordered):
        cx = x0 + (i + 0.5) * step; o, h, l, c = float(b.o), float(b.h), float(b.l), float(b.c); up = c >= o
        col = "#32d3a1" if up else "#ff677c"
        parts.append(f'<line x1="{cx:.2f}" y1="{y(h):.2f}" x2="{cx:.2f}" y2="{y(l):.2f}" stroke="{col}" stroke-width="1.05"/>')
        yt_, yb_ = y(max(o, c)), y(min(o, c)); bh = max(1.0, yb_ - yt_)
        parts.append(f'<rect x="{cx-body/2:.2f}" y="{yt_:.2f}" width="{body:.2f}" height="{bh:.2f}" rx="0.6" fill="{col}" opacity="{0.96 if up else 0.88}"/>')
        frac = float(getattr(b, "v", 0) or 0) / volume_max; vh = max(0.0, frac * (vbottom - vtop))
        parts.append(f'<rect x="{cx-body/2:.2f}" y="{vbottom-vh:.2f}" width="{body:.2f}" height="{vh:.2f}" fill="{col}" opacity="0.30"/>')
    parts.append(f'<line x1="{x0}" y1="{vbottom}" x2="{x1}" y2="{vbottom}" stroke="#22443a" stroke-width="1"/>')
    # Instantes reales de entrada y salida (pueden estar dentro de la misma vela)
    xe, xx = x_at(entry_ts), x_at(exit_ts)
    parts.append(f'<line x1="{xe:.2f}" y1="{top}" x2="{xe:.2f}" y2="{vbottom}" stroke="#58dcff" stroke-width="1.35" stroke-dasharray="5 4" opacity="0.88"/>')
    parts.append(f'<line x1="{xx:.2f}" y1="{top}" x2="{xx:.2f}" y2="{vbottom}" stroke="{exit_color}" stroke-width="1.45" stroke-dasharray="5 4" opacity="0.95"/>')
    def event_tag(x: float, text: str, color: str, align: str, tag_y: float) -> str:
        w = len(text) * 6.15 + 18; tx = x + 6 if align == "left" else x - 6 - w; tx = max(x0 + 2, min(x1 - w - 2, tx))
        return f'<rect x="{tx:.1f}" y="{tag_y:.1f}" width="{w:.1f}" height="20" rx="5" fill="#0b211b" stroke="{color}" stroke-opacity="0.78"/><text x="{tx+9:.1f}" y="{tag_y+14:.1f}" fill="{color}" font-family="Consolas,monospace" font-size="10.5" font-weight="700">{esc(text)}</text>'
    close_tags = abs(xx - xe) < 270
    parts.append(event_tag(xe, f"ENTRADA {hm(entry_ts)} GMT-4", "#58dcff", "left", top + 7))
    parts.append(event_tag(xx, f"{exit_label} {hm(exit_ts)} GMT-4", exit_color, "right" if not close_tags else "left", top + (30 if close_tags else 7)))
    # Niveles horizontales y etiquetas en el eje derecho (apiladas si están próximas)
    levels: list[dict[str, Any]] = [
        {"value": exit_price, "color": "#ffce66", "label": "SALIDA", "dash": ""},
        {"value": entry, "color": "#58dcff", "label": "ENTRADA", "dash": ""},
    ]
    if trigger_level is not None and abs(trigger_level - exit_price) > 1e-9:
        levels.append({"value": trigger_level, "color": "#ff7185" if trigger_kind == "sl" else "#35d6a4" if trigger_kind == "tp" else exit_color, "label": "SL" if trigger_kind == "sl" else "TP", "dash": "6 4"})
    else:
        planned = [("SL", stop, "#ff7185"), ("TP", take, "#35d6a4")]
        for lab, val, col in planned:
            if lo0 <= val <= hi0 and abs(val - exit_price) > 1e-9: levels.append({"value": val, "color": col, "label": lab, "dash": "6 4"})
    for lv in levels:
        yy = y(lv["value"]); dash = f' stroke-dasharray="{lv["dash"]}"' if lv["dash"] else ''
        parts.append(f'<line x1="{x0}" y1="{yy:.2f}" x2="{x1}" y2="{yy:.2f}" stroke="{lv["color"]}" stroke-width="1.4"{dash} opacity="0.95"/>')
    labels = [dict(lv, yy=y(lv["value"])) for lv in levels]; labels.sort(key=lambda a: a["yy"])
    lw, lh = 135.0, 19.0
    tops = [max(top + 2, min(vbottom - lh - 2, lv["yy"] - lh / 2)) for lv in labels]
    for i in range(1, len(tops)):
        if tops[i] < tops[i - 1] + lh + 2: tops[i] = tops[i - 1] + lh + 2
    max_top = vbottom - lh - 2
    if tops and tops[-1] > max_top:
        tops[-1] = max_top
        for i in range(len(tops) - 2, -1, -1):
            if tops[i] > tops[i + 1] - (lh + 2): tops[i] = tops[i + 1] - (lh + 2)
    for lv, ltop in zip(labels, tops):
        parts.append(f'<rect x="{x1+5:.1f}" y="{ltop:.2f}" width="{lw}" height="{lh}" rx="5" fill="#0b211b" stroke="{lv["color"]}" stroke-opacity="0.70"/>')
        parts.append(f'<text x="{x1+13:.1f}" y="{ltop+13.2:.2f}" fill="{lv["color"]}" font-family="Consolas,monospace" font-size="10.5" font-weight="700">{esc(lv["label"])} {esc(_price(lv["value"]))}</text>')
    # Puntos exactos del fill
    parts.append(f'<circle cx="{xe:.2f}" cy="{y(entry):.2f}" r="4.2" fill="#58dcff" stroke="#07140f" stroke-width="1.5"/>')
    parts.append(f'<circle cx="{xx:.2f}" cy="{y(exit_price):.2f}" r="4.2" fill="{exit_color}" stroke="#07140f" stroke-width="1.5"/>')
    # Eje temporal
    for frac, anchor in ((0, "start"), (0.25, "start"), (0.5, "middle"), (0.75, "end"), (1, "end")):
        ii = min(nbars - 1, int(round(frac * (nbars - 1)))); tx = x0 + (ii + 0.5) * step
        label = datetime.fromtimestamp(int(ordered[ii].t) / 1000, CARACAS_TZ).strftime("%d/%m %H:%M")
        parts.append(f'<text x="{tx:.2f}" y="{vbottom+23}" text-anchor="{anchor}" fill="#7fa699" font-family="Consolas,monospace" font-size="10.5">{esc(label)} GMT-4</text>')
    # Pie explicativo
    pre_count = sum(1 for b in ordered if int(b.t) < (entry_ts // step_ms) * step_ms)
    first_line = f"Desde {pre_count} velas previas a la entrada hasta la vela que contiene el cierre · {nbars} velas {timeframe} · azul=entrada, rojo/verde=nivel OCO, ámbar=salida."
    second_line = ("Horas de Caracas (GMT-4). Entrada y salida usan las horas reales del fill de OKX, no solo el borde de la vela; la vela del cierre puede estar en curso." if exit_verified
                   else "Horas de Caracas (GMT-4). No se pudo leer el fill real de la salida: precio y hora son la mejor estimación disponible.")
    parts.append(f'<text x="64" y="664" fill="#a6c7ba" font-family="Segoe UI,Arial,sans-serif" font-size="11.5">{esc(first_line)}</text>')
    parts.append(f'<text x="64" y="685" fill="#79a092" font-family="Segoe UI,Arial,sans-serif" font-size="10.5">{esc(second_line)}</text>')
    parts.append(f'<text x="64" y="705" fill="#587b6f" font-family="Segoe UI,Arial,sans-serif" font-size="10.5">Revisión inmutable generada por DesDiBot al registrar el cierre · no modifica la operación ni el historial.</text>')
    parts.append('</svg>')
    return ("\n".join(parts) + "\n").encode("utf-8")
