"""Esquema único de configuración del motor paper.

Los valores por defecto replican el baseline original salvo dos decisiones de
producto explícitas: el símbolo es un perpetuo USDT-M y el máximo configurable
de apalancamiento se amplía a 50x, siempre como TOPE y nunca forzando el
tamaño. El baseline de los scripts originales no se modifica.
"""
from __future__ import annotations

import copy
from hashlib import sha256
import json
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

GROUPS = [
    "Mercado y temporalidad",
    "Estructura",
    "Order Blocks e ineficiencias",
    "Zona y sesiones",
    "Sesgo y confirmación",
    "Objetivo y protección",
    "Riesgo y ejecución",
]

INTERVALS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "6h": 21600,
    "8h": 28800,
    "12h": 43200,
    "1d": 86400,
}

_SESSION_RE = re.compile(r"^([01]\d|2[0-3])[0-5]\d-([01]\d|2[0-3])[0-5]\d$")


def _field(name: str, label: str, group: str, typ: str, default: Any, **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"name": name, "label": label, "group": group, "type": typ, "default": default}
    out.update(extra)
    return out


_s = "Selecciona un valor"
FIELDS: list[dict[str, Any]] = [
    _field("symbol", "Par de futuros", GROUPS[0], "select", "BTCUSDT", options_label={"BTCUSDT": "BTCUSDT · Bitcoin", "ETHUSDT": "ETHUSDT · Ethereum"}, help="Par de Binance USDⓈ-M. Solo hay datos públicos configurados para estos dos símbolos."),
    _field("chartTf", "Temporalidad de señal", GROUPS[0], "select", "15m", options_label={"1m": "1 minuto", "5m": "5 minutos", "15m": "15 minutos", "30m": "30 minutos", "1h": "1 hora"}, help="Temporalidad de las velas cerradas que evalúa la estrategia. Debe ser menor que la temporalidad superior. Cambiarla requiere el bot detenido y sin posición."),
    _field("htfTf", "Temporalidad superior", GROUPS[0], "select", "4h", options_label={"5m": "5 minutos", "15m": "15 minutos", "30m": "30 minutos", "1h": "1 hora", "2h": "2 horas", "4h": "4 horas", "6h": "6 horas", "8h": "8 horas", "12h": "12 horas", "1d": "1 día"}, help="Temporalidad de los Order Blocks y del sesgo. Solo se usa la vela ya cerrada."),
    _field("htfLen", "Pivote en temporalidad superior", GROUPS[1], "int", 5, min=2, max=50, help="Velas a cada lado para confirmar un swing en la temporalidad superior."),
    _field("intLen", "Pivote de estructura interna", GROUPS[1], "int", 5, min=2, max=50, help="Velas a cada lado para confirmar un swing en el gráfico."),
    _field("nSlots", "Order Blocks HTF vigilados por dirección", GROUPS[1], "int", 3, min=1, max=3, help="Se revisan los OB válidos más recientes de cada lado."),
    _field("scanMax", "Máximo de velas a escanear para el OB", GROUPS[1], "int", 100, min=10, max=300, help="Ventana hacia atrás para localizar la vela de origen del impulso."),
    _field("reqSweep", "Exigir toma de liquidez previa", GROUPS[2], "bool", True, help="En el código original exige que se haya tomado algún pool del lado contrario desde el swing roto; no exige que el cierre retorne al lado original."),
    _field("reqFvg", "Exigir FVG en el desplazamiento", GROUPS[2], "bool", True, help="La detección del FVG que valida el OB no aplica el tamaño mínimo visual de 0,25 ATR."),
    _field("eqTol", "Tolerancia EQH / EQL (× ATR 14)", GROUPS[2], "float", 0.1, min=0.01, max=10.0, step=0.01, help="Parámetro del motor original. EQH/EQL son solo visuales: se conserva en el esquema por compatibilidad, pero no cambia las señales en este MVP."),
    _field("modoZona", "Filtro de zona del OB", GROUPS[3], "select", "Ninguno", options=["Ninguno", "Premium/Discount", "OTE (62–79%)"], help="Evalúa el 50 % del OB dentro del rango actual de la temporalidad superior."),
    _field("usarKZ", "Operar solo dentro de killzones", GROUPS[3], "bool", False, help="Apagado en el baseline. Si se activa, la confirmación debe caer en alguna sesión habilitada."),
    _field("kzTz", "Zona horaria de las sesiones", GROUPS[3], "select", "America/New_York", options=["America/New_York", "UTC", "Europe/London", "Asia/Tokyo"], help="Las sesiones se evalúan en esta zona horaria IANA."),
    _field("kzLonOn", "Incluir Londres", GROUPS[3], "bool", True, help="Sesión de Londres, activa por defecto en la definición aunque el filtro general esté apagado."),
    _field("kzLon", "Horario de Londres", GROUPS[3], "session", "0200-0500", help="Formato HHMM-HHMM en la zona horaria elegida."),
    _field("kzNyOn", "Incluir Nueva York", GROUPS[3], "bool", True, help="Sesión de Nueva York, activa por defecto en la definición."),
    _field("kzNy", "Horario de Nueva York", GROUPS[3], "session", "0700-1000", help="Formato HHMM-HHMM en la zona horaria elegida."),
    _field("kzAsiaOn", "Incluir Asia", GROUPS[3], "bool", False, help="Desactivada por defecto."),
    _field("kzAsia", "Horario de Asia", GROUPS[3], "session", "2000-2359", help="Formato HHMM-HHMM. El código original no admite horarios que crucen medianoche."),
    _field("usarSesgo", "Operar solo a favor del sesgo HTF", GROUPS[4], "bool", True, help="El último quiebre de la temporalidad superior debe coincidir con la dirección."),
    _field("soloChoch", "Confirmar solo con CHoCH", GROUPS[4], "bool", True, help="Si se desactiva, también confirma un BOS a favor."),
    _field("maxEspera", "Velas máximas desde el toque hasta confirmar", GROUPS[4], "int", 48, min=1, max=1000, help="En 15m, 48 velas son 12 horas. Con diferencia exactamente igual al límite aún puede confirmar."),
    _field("maxUsos", "Operaciones máximas por OB", GROUPS[4], "int", 1, min=1, max=3, help="1 es la regla original. Solo se reutiliza un OB si sigue sin mitigar."),
    _field("toque", "Nivel de toque para armar el setup", GROUPS[4], "select", "50%", options_label={"50%": "50 % del OB", "Borde": "Borde del OB"}, help="El borde no cambia el stop: sigue detrás del OB."),
    _field("slBuf", "Margen del stop detrás del OB (× ATR 14)", GROUPS[5], "float", 0.2, min=0.0, max=10.0, step=0.05, help="Se suma adversamente al borde del OB."),
    _field("rr", "Relación R:B objetivo", GROUPS[5], "float", 3.0, min=1.0, max=20.0, step=0.5, help="Se usa para calcular el TP a rr veces el riesgo."),
    _field("minRR", "R:B mínimo para aceptar la operación", GROUPS[5], "float", 2.0, min=0.5, max=20.0, step=0.5, help="Con rr=3 y minRR=2 el filtro no rechaza nada por R:B con los modos de TP actuales."),
    _field("modoTP", "Modo de objetivo (TP)", GROUPS[5], "select", "Más conservador", options=["Más conservador", "3R fijo", "Siguiente liquidez"], help="Más conservador elige el más cercano entre rr×riesgo y la siguiente liquidez que cumpla el mínimo."),
    _field("usarBE", "Mover stop a break-even", GROUPS[5], "bool", False, help="Apagado en el baseline. Se evalúa al cerrar una vela si el máximo/mínimo alcanzó el umbral."),
    _field("beR", "Activar break-even al alcanzar (R)", GROUPS[5], "float", 1.0, min=0.25, max=20.0, step=0.25, help="Umbral de beneficio favorable en múltiplos del riesgo inicial."),
    _field("beOff", "Colchón del break-even (× riesgo)", GROUPS[5], "float", 0.0, min=0.0, max=10.0, step=0.05, help="0 coloca el stop en la entrada; no cubre comisiones ni huecos."),
    _field("maxHoras", "Duración máxima de la operación (horas)", GROUPS[5], "int", 48, min=0, max=720, help="0 = SIN LÍMITE: la posición solo se cierra por SL, TP o cierre manual. Con 1–720 se cierra a mercado al alcanzar esas horas desde el llenado."),
    _field("dirOp", "Dirección permitida", GROUPS[6], "select", "Ambas", options=["Ambas", "Solo largos", "Solo cortos"], help="Restringe las órdenes paper; no cambia el cálculo de señales."),
    _field("riesgoPct", "Riesgo planificado por operación (% del capital)", GROUPS[6], "float", 1.0, min=0.1, max=10.0, step=0.1, help="El tamaño se calcula para perder aproximadamente este porcentaje si se toca el stop. No multiplica el riesgo por el apalancamiento."),
    _field("apal", "Apalancamiento máximo por posición (x)", GROUPS[6], "int", 5, min=1, max=50, help="Es un TOPE de nocional y un filtro de liquidez, no un nivel efectivo forzado. El baseline original usa 5x; la rejilla 10x–50x se estudia por separado."),
    _field("comision", "Comisión por lado (%)", GROUPS[6], "float", 0.05, min=0.0, max=1.0, step=0.005, help="Taker OKX Demo verificado para BTC-USDT-SWAP: 0,05 % por lado. Entrada y OCO a mercado pagan taker en ambos lados (0,10 % del nocional ida y vuelta)."),
    _field("slipTicks", "Deslizamiento de mercado (ticks)", GROUPS[6], "int", 1, min=0, max=100, help="Ticks adversos por lado. El spread observado en OKX para BTC-USDT-SWAP fue 1 tick (0,1 USDT). Se aplica en entrada, SL, salida manual/tiempo y también al TP a mercado del OCO."),
    _field("tick", "Tamaño de tick del instrumento", GROUPS[6], "float", 0.1, min=0.00000001, max=1000.0, step=0.01, help="Tick oficial OKX: BTC-USDT-SWAP = 0,1 USDT; ETH-USDT-SWAP = 0,01 USDT. Ajusta este campo al instrumento activo al hacer backtest."),
    _field("enteras", "Cantidad en unidades enteras", GROUPS[6], "bool", False, help="Si se activa, redondea la cantidad a la baja; con capital pequeño puede quedar en cero y no abrir."),
    _field("capital", "Capital inicial de la cuenta paper (USDT)", GROUPS[6], "float", 200.0, min=10.0, max=1000000.0, step=10.0, reset_required=True, help="Capital total compartido. Cambiarlo exige reiniciar la cuenta paper desde el botón correspondiente; no se edita en caliente."),
]

FIELD_BY_NAME = {f["name"]: f for f in FIELDS}
DEFAULTS: dict[str, Any] = {f["name"]: f["default"] for f in FIELDS}


class ConfigError(ValueError):
    def __init__(self, message: str, field: str | None = None, code: str = "invalid_config"):
        super().__init__(message)
        self.message = message
        self.field = field
        self.code = code


def canonical(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def config_hash(cfg: dict[str, Any]) -> str:
    return sha256(canonical(cfg).encode("utf-8")).hexdigest()


def _check_value(spec: dict[str, Any], value: Any) -> Any:
    name = spec["name"]
    typ = spec["type"]
    label = spec["label"]
    if typ == "bool":
        if type(value) is not bool:
            raise ConfigError(f"«{label}» debe ser verdadero o falso.", name)
        return value
    if typ == "int":
        if type(value) is not int:
            raise ConfigError(f"«{label}» debe ser un número entero.", name)
        if "min" in spec and value < spec["min"] or "max" in spec and value > spec["max"]:
            raise ConfigError(f"«{label}» debe estar entre {spec['min']} y {spec['max']}.", name)
        return value
    if typ == "float":
        if type(value) is bool or not isinstance(value, (int, float)):
            raise ConfigError(f"«{label}» debe ser un número.", name)
        value = float(value)
        if value != value or value in (float("inf"), float("-inf")):
            raise ConfigError(f"«{label}» debe ser un número finito.", name)
        if "min" in spec and value < spec["min"] or "max" in spec and value > spec["max"]:
            raise ConfigError(f"«{label}» debe estar entre {spec['min']} y {spec['max']}.", name)
        return value
    if typ == "select":
        options = spec.get("options") or list(spec.get("options_label", {}).keys())
        if value not in options:
            raise ConfigError(f"Valor no permitido para «{label}».", name)
        return value
    if typ == "session":
        if not isinstance(value, str) or not _SESSION_RE.fullmatch(value):
            raise ConfigError(f"«{label}» debe tener formato HHMM-HHMM, por ejemplo 0200-0500.", name)
        start, end = value.split("-")
        if int(start) >= int(end):
            raise ConfigError(f"«{label}» debe empezar antes de terminar y no puede cruzar medianoche.", name)
        return value
    raise ConfigError(f"Tipo de campo no soportado: {typ}", name)


def validate_config(candidate: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(candidate, dict):
        raise ConfigError("La configuración debe ser un objeto.")
    unknown = sorted(set(candidate) - set(FIELD_BY_NAME))
    if unknown:
        raise ConfigError("Parámetros desconocidos: " + ", ".join(unknown), unknown[0])
    missing = sorted(set(FIELD_BY_NAME) - set(candidate))
    if missing:
        raise ConfigError("Faltan parámetros: " + ", ".join(missing), missing[0])
    clean: dict[str, Any] = {}
    for spec in FIELDS:
        clean[spec["name"]] = _check_value(spec, candidate[spec["name"]])
    if INTERVALS[clean["chartTf"]] >= INTERVALS[clean["htfTf"]]:
        raise ConfigError("La temporalidad de señal debe ser menor que la temporalidad superior.", "chartTf")
    try:
        ZoneInfo(clean["kzTz"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError("Zona horaria no disponible en este entorno.", "kzTz")
    return clean


def merge_config(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(changes, dict):
        raise ConfigError("Los cambios deben ser un objeto de parámetros.")
    unknown = sorted(set(changes) - set(FIELD_BY_NAME))
    if unknown:
        raise ConfigError("Parámetros desconocidos: " + ", ".join(unknown), unknown[0])
    merged = copy.deepcopy(base)
    merged.update(changes)
    return validate_config(merged)


def public_schema() -> dict[str, Any]:
    """Esquema para construir el formulario; no contiene lógica interna."""
    groups = []
    for group in GROUPS:
        fields = []
        for f in FIELDS:
            if f["group"] != group:
                continue
            item = {k: copy.deepcopy(v) for k, v in f.items() if k not in ("group",)}
            if item["type"] == "select":
                if "options_label" in item:
                    item["options"] = [{"value": v, "label": label} for v, label in item.pop("options_label").items()]
                else:
                    item["options"] = [{"value": v, "label": v} for v in item["options"]]
            fields.append(item)
        groups.append({"name": group, "fields": fields})
    return {"version": 1, "groups": groups, "defaults": copy.deepcopy(DEFAULTS), "default_hash": config_hash(DEFAULTS)}


def display_value(name: str, value: Any) -> str:
    spec = FIELD_BY_NAME[name]
    if spec["type"] == "bool":
        return "sí" if value else "no"
    if spec["type"] == "select" and "options_label" in spec:
        return spec["options_label"].get(value, str(value))
    return str(value)
