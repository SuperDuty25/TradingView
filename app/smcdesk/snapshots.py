"""Captura gráfica de la estructura de mercado en el momento de una entrada OKX Demo.

Se genera en el servidor como SVG puro (sin navegador ni dependencias externas) para que
quede inmutable aunque el móvil esté apagado. El SVG se guarda en SQLite junto al trade.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Any, Sequence


def _utc(ms: int, fmt: str = "%Y-%m-%d %H:%M:%S UTC") -> str:
    try: return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime(fmt)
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
    parts.append(f'<text x="64" y="94" fill="#a8c8bc" font-family="Segoe UI,Arial,sans-serif" font-size="12">Vela de señal {esc(_utc(signal_time, "%Y-%m-%d %H:%M UTC"))}' + (f' · Entrada confirmada {esc(_utc(int(opened_at), "%H:%M:%S UTC"))}' if opened_at else '') + (f' · Config v{int(config_version)}' if config_version else '') + '</text>')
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
        label = datetime.fromtimestamp(int(window[ii].t)/1000, timezone.utc).strftime("%d/%m %H:%M" if frac != 0.5 else "%d/%m %H:%M")
        parts.append(f'<text x="{tx:.2f}" y="{vbottom+23}" text-anchor="{anchor}" fill="#7fa699" font-family="Consolas,monospace" font-size="11">{esc(label)} UTC</text>')
    parts.append(f'<text x="64" y="682" fill="#a6c7ba" font-family="Segoe UI,Arial,sans-serif" font-size="12">Últimas {len(window)} velas cerradas antes de la entrada · zonas sombreadas = riesgo (rojo) y beneficio (verde).</text>')
    parts.append(f'<text x="64" y="702" fill="#587b6f" font-family="Segoe UI,Arial,sans-serif" font-size="11">Foto inmutable generada al confirmar la orden y su OCO en OKX Demo (dinero ficticio). No modifica la operación.</text>')
    parts.append('</svg>')
    return ("\n".join(parts) + "\n").encode("utf-8")