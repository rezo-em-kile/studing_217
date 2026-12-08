from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

class CalcConvertError(Exception):
    pass

CONVERT_RE = re.compile(
    r"^\s*convert\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"\s+([A-Za-z°]+)\s+(?:to|in)\s+([A-Za-z°]+)\s*$",
    re.IGNORECASE,
)

UNIT_ALIASES: dict[str, tuple[str, str]] = {
    "m": ("length", "m"),
    "km": ("length", "km"),
    "cm": ("length", "cm"),
    "mm": ("length", "mm"),
    "mi": ("length", "mi"),
    "mile": ("length", "mi"),
    "miles": ("length", "mi"),
    "ft": ("length", "ft"),
    "foot": ("length", "ft"),
    "feet": ("length", "ft"),
    "in": ("length", "in"),
    "inch": ("length", "in"),
    "inches": ("length", "in"),
    "yd": ("length", "yd"),
    "yard": ("length", "yd"),
    "yards": ("length", "yd"),
    "kg": ("mass", "kg"),
    "g": ("mass", "g"),
    "mg": ("mass", "mg"),
    "t": ("mass", "t"),
    "ton": ("mass", "t"),
    "tonne": ("mass", "t"),
    "tonnes": ("mass", "t"),
    "lb": ("mass", "lb"),
    "lbs": ("mass", "lb"),
    "pound": ("mass", "lb"),
    "pounds": ("mass", "lb"),
    "oz": ("mass", "oz"),
    "ounce": ("mass", "oz"),
    "ounces": ("mass", "oz"),
    "s": ("time", "s"),
    "sec": ("time", "s"),
    "min": ("time", "min"),
    "h": ("time", "h"),
    "hr": ("time", "h"),
    "hour": ("time", "h"),
    "hours": ("time", "h"),
    "day": ("time", "day"),
    "days": ("time", "day"),
    "c": ("temp", "C"),
    "°c": ("temp", "C"),
    "celsius": ("temp", "C"),
    "f": ("temp", "F"),
    "°f": ("temp", "F"),
    "fahrenheit": ("temp", "F"),
    "k": ("temp", "K"),
    "kelvin": ("temp", "K"),
}

TO_BASE_FACTOR: dict[str, Decimal] = {
    "m": Decimal("1"),
    "km": Decimal("1000"),
    "cm": Decimal("0.01"),
    "mm": Decimal("0.001"),
    "mi": Decimal("1609.344"),
    "ft": Decimal("0.3048"),
    "in": Decimal("0.0254"),
    "yd": Decimal("0.9144"),
    "kg": Decimal("1"),
    "g": Decimal("0.001"),
    "mg": Decimal("0.000001"),
    "t": Decimal("1000"),
    "lb": Decimal("0.45359237"),
    "oz": Decimal("0.028349523125"),
    "s": Decimal("1"),
    "min": Decimal("60"),
    "h": Decimal("3600"),
    "day": Decimal("86400"),
}
def _convert_temp(val: Decimal, src: str, dst: str) -> Decimal:
    if src == "C":
        celsius = val
    elif src == "F":
        celsius = (val - Decimal("32")) * Decimal("5") / Decimal("9")
    elif src == "K":
        celsius = val - Decimal("273.15")
    else:
        raise CalcConvertError(f"неизвестная единица температуры '{src}'")

    if celsius < Decimal("-273.15"):
        raise CalcConvertError("температура ниже абсолютного нуля")

    if dst == "C":
        return celsius
    if dst == "F":
        return celsius * Decimal("9") / Decimal("5") + Decimal("32")
    if dst == "K":
        return celsius + Decimal("273.15")
    raise CalcConvertError(f"неизвестная единица температуры '{dst}'")

def format_significant_6(value: Decimal) -> str:
    if value.is_nan() or value.is_infinite():
        raise CalcConvertError("переполнение при конвертации")

    if value == 0:
        return "0"

    sign_str = "-" if value < 0 else ""
    abs_val = abs(value)

    exp = abs_val.adjusted()
    if exp >= 15 or exp < -6:
        mantissa = abs_val.scaleb(-exp)
        rounded_m = mantissa.quantize(Decimal("1.00000"), rounding=ROUND_HALF_UP)
        if rounded_m >= Decimal("10"):
            rounded_m = (rounded_m / Decimal("10")).quantize(
                Decimal("1.00000"), rounding=ROUND_HALF_UP
            )
            exp += 1
        m_str = format(rounded_m, "f").rstrip("0").rstrip(".")
        return f"{sign_str}{m_str}e{exp:+d}"

    shift = 5 - exp
    quant = Decimal(10) ** (-shift)
    rounded = abs_val.quantize(quant, rounding=ROUND_HALF_UP)
    if rounded == 0:
        return "0"

    new_exp = rounded.adjusted()
    if new_exp >= 15:
        return format_significant_6(rounded if not sign_str else -rounded)

    s = format(rounded, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return f"{sign_str}{s}"

def evaluate_convert(line: str) -> str:
    match = CONVERT_RE.match(line)
    if not match:
        raise CalcConvertError(
            "ожидается формат: convert <число> <единица> to <единица>"
        )

    raw_num, raw_src, raw_dst = match.groups()
    try:
        val = Decimal(raw_num)
    except InvalidOperation as exc:
        raise CalcConvertError(f"некорректное число '{raw_num}'") from exc

    if val.is_nan() or val.is_infinite() or abs(float(val)) >= 1e300:
        raise CalcConvertError("значение выходит за допустимые пределы")

    src_key = raw_src.lower()
    dst_key = raw_dst.lower()

    if src_key not in UNIT_ALIASES:
        raise CalcConvertError(f"неизвестная единица измерения '{raw_src}'")
    if dst_key not in UNIT_ALIASES:
        raise CalcConvertError(f"неизвестная единица измерения '{raw_dst}'")

    src_cat, src_canon = UNIT_ALIASES[src_key]
    dst_cat, dst_canon = UNIT_ALIASES[dst_key]

    if src_cat != dst_cat:
        raise CalcConvertError(
            f"несовместимые единицы измерения: '{raw_src}' и '{raw_dst}'"
        )

    if src_cat == "temp":
        converted = _convert_temp(val, src_canon, dst_canon)
    else:
        base_val = val * TO_BASE_FACTOR[src_canon]
        converted = base_val / TO_BASE_FACTOR[dst_canon]

    if not math.isfinite(float(converted)):
        raise CalcConvertError("переполнение при конвертации")

    num_formatted = format_significant_6(converted)
    return f"{num_formatted} {raw_dst}"
