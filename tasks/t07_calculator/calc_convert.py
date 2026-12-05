"""Конвертер величин: длина, масса, время, температура (точные вычисления на дробях)."""
import re
from fractions import Fraction


class ConvertError(Exception):
    """Ошибка конвертации."""


_UNITS = {}


def _register(kind, factor, *names):
    for name in names:
        _UNITS[name] = (kind, Fraction(factor) if factor is not None else None)


for _args in [
    ("length", "1", "m"), ("length", "1000", "km"), ("length", "0.01", "cm"), ("length", "0.001", "mm"),
    ("length", "1609.344", "mi", "mile", "miles"), ("length", "0.3048", "ft", "foot", "feet"),
    ("length", "0.0254", "in", "inch", "inches"), ("length", "0.9144", "yd", "yard", "yards"),
    ("mass", "1", "kg"), ("mass", "0.001", "g"), ("mass", "0.000001", "mg"),
    ("mass", "1000", "t", "ton", "tonne", "tonnes"), ("mass", "0.45359237", "lb", "lbs", "pound", "pounds"),
    ("mass", "0.028349523125", "oz", "ounce", "ounces"),
    ("time", "1", "s", "sec"), ("time", "60", "min"), ("time", "3600", "h", "hr", "hour", "hours"),
    ("time", "86400", "day", "days"),
    ("temperature", None, "c", "°c", "celsius"), ("temperature", None, "f", "°f", "fahrenheit"),
    ("temperature", None, "k", "kelvin"),
]:
    _register(*_args)

_VALUE = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE]([+-]?[0-9]+))?")
_KELVIN = Fraction("273.15")


def _unit(name):
    try:
        return _UNITS[name.lower()]
    except KeyError:
        raise ConvertError(f"неизвестная единица измерения «{name}»") from None


def _to_kelvin(value, unit):
    letter = unit.lower().lstrip("°")[:1]
    if letter == "c":
        return value + _KELVIN
    if letter == "f":
        return (value - 32) * 5 / 9 + _KELVIN
    return value


def _from_kelvin(value, unit):
    letter = unit.lower().lstrip("°")[:1]
    if letter == "c":
        return value - _KELVIN
    if letter == "f":
        return (value - _KELVIN) * 9 / 5 + 32
    return value


def _floor_log10(r):
    estimate = int((r.numerator.bit_length() - r.denominator.bit_length()) * 0.30103)
    while Fraction(10) ** estimate > r:
        estimate -= 1
    while Fraction(10) ** (estimate + 1) <= r:
        estimate += 1
    return estimate


def format_significant(r, digits=6):
    """Не больше digits значащих цифр, половина - от нуля; без лишних нулей."""
    if r == 0:
        return "0"
    sign = "-" if r < 0 else ""
    r = abs(r)
    exponent = _floor_log10(r)
    scaled = r / Fraction(10) ** (exponent - digits + 1)
    n = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    if n >= 10 ** digits:
        n //= 10
        exponent += 1
    if exponent >= 15 or exponent < -6:
        mantissa = str(n).rstrip("0")
        if len(mantissa) > 1:
            mantissa = mantissa[0] + "." + mantissa[1:]
        return f"{sign}{mantissa}e{'+' if exponent >= 0 else '-'}{abs(exponent)}"
    shift = exponent - digits + 1
    if shift >= 0:
        return f"{sign}{n * 10 ** shift}"
    text = str(n).rjust(-shift + 1, "0")
    text = text[:shift] + "." + text[shift:]
    return sign + text.rstrip("0").rstrip(".")


def convert(text):
    """'5 km to miles' -> '3.10686 miles' (единица печатается, как её ввели)."""
    parts = text.split()
    if len(parts) != 4 or parts[2].lower() not in ("to", "in"):
        raise ConvertError("ожидается: convert ЧИСЛО ЕДИНИЦА to ЕДИНИЦА (например, convert 5 km to miles)")
    number, source, _, target = parts
    match = _VALUE.fullmatch(number)
    if not match or (match.group(1) and abs(int(match.group(1))) > 400) or len(number) > 400:
        raise ConvertError(f"некорректное число «{number}»")
    value = Fraction(number)
    source_kind, source_factor = _unit(source)
    target_kind, target_factor = _unit(target)
    if source_kind != target_kind:
        raise ConvertError(f"нельзя перевести «{source}» в «{target}»: разные физические величины")
    if source_kind == "temperature":
        kelvin = _to_kelvin(value, source)
        if kelvin < 0:
            raise ConvertError("температура ниже абсолютного нуля")
        result = _from_kelvin(kelvin, target)
    else:
        result = value * source_factor / target_factor
    return f"{format_significant(result)} {target}"
