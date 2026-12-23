import math
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext


class ConvertError(Exception):
    pass

CONVERSION_FACTORS: dict[str, tuple[str, float]] = {

    "m": ("length", 1.0),
    "km": ("length", 1000.0),
    "cm": ("length", 0.01),
    "mm": ("length", 0.001),
    "mi": ("length", 1609.344),
    "mile": ("length", 1609.344),
    "miles": ("length", 1609.344),
    "ft": ("length", 0.3048),
    "foot": ("length", 0.3048),
    "feet": ("length", 0.3048),
    "in": ("length", 0.0254),
    "inch": ("length", 0.0254),
    "inches": ("length", 0.0254),
    "yd": ("length", 0.9144),
    "yard": ("length", 0.9144),
    "yards": ("length", 0.9144),
    "kg": ("mass", 1.0),
    "g": ("mass", 0.001),
    "mg": ("mass", 1e-6),
    "t": ("mass", 1000.0),
    "ton": ("mass", 1000.0),
    "tonne": ("mass", 1000.0),
    "tonnes": ("mass", 1000.0),
    "lb": ("mass", 0.45359237),
    "lbs": ("mass", 0.45359237),
    "pound": ("mass", 0.45359237),
    "pounds": ("mass", 0.45359237),
    "oz": ("mass", 0.028349523125),
    "ounce": ("mass", 0.028349523125),
    "ounces": ("mass", 0.028349523125),
    "s": ("time", 1.0),
    "sec": ("time", 1.0),
    "min": ("time", 60.0),
    "h": ("time", 3600.0),
    "hr": ("time", 3600.0),
    "hour": ("time", 3600.0),
    "hours": ("time", 3600.0),
    "day": ("time", 86400.0),
    "days": ("time", 86400.0),
    "c": ("temp", 0.0),
    "°c": ("temp", 0.0),
    "celsius": ("temp", 0.0),
    "f": ("temp", 0.0),
    "°f": ("temp", 0.0),
    "fahrenheit": ("temp", 0.0),
    "k": ("temp", 0.0),
    "kelvin": ("temp", 0.0),
}

TEMP_SCALE_MAP = {
    "c": "C",
    "°c": "C",
    "celsius": "C",
    "f": "F",
    "°f": "F",
    "fahrenheit": "F",
    "k": "K",
    "kelvin": "K",
}

CMD_PATTERN = re.compile(
    r"^\s*convert\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s+(\S+)\s+(?:to|in)\s+(\S+)\s*$",
    re.IGNORECASE,
)


def format_significant(number: float) -> str:
    if math.isnan(number) or math.isinf(number):
        raise ConvertError("переполнение при конвертации")
    if number == 0.0:
        return "0"

    magnitude = abs(number)
    scientific_mode = magnitude >= 1e15 or (0 < magnitude < 1e-6)

    with localcontext() as context:
        context.prec = 50
        dec_num = Decimal(str(number))
        exponent = dec_num.adjusted()
        offset = 5 - exponent
        rounded_int = dec_num.scaleb(offset).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        if rounded_int == 0:
            return "0"

        if abs(rounded_int) >= Decimal(10**6):
            rounded_int = (rounded_int / Decimal(10)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
            exponent += 1
            offset -= 1

        rounded_dec = rounded_int.scaleb(-offset)
        if rounded_dec == 0:
            return "0"

        checked_abs = abs(float(rounded_dec))
        if checked_abs >= 1e15 or (0 < checked_abs < 1e-6):
            scientific_mode = True

        if scientific_mode:
            significand = rounded_dec.scaleb(-exponent)
            sig_text = format(significand, "f")
            if "." in sig_text:
                sig_text = sig_text.rstrip("0").rstrip(".")
            if sig_text == "-0":
                sig_text = "0"
            exp_sign = "+" if exponent >= 0 else "-"
            return f"{sig_text}e{exp_sign}{abs(exponent)}"
        else:
            plain_text = format(rounded_dec, "f")
            if "." in plain_text:
                plain_text = plain_text.rstrip("0").rstrip(".")
            if plain_text == "-0":
                plain_text = "0"
            return plain_text


def _convert_temperature(amount: float, from_unit: str, to_unit: str) -> float:
    from_scale = TEMP_SCALE_MAP[from_unit]
    to_scale = TEMP_SCALE_MAP[to_unit]
    if from_scale == "C":
        celsius_val = amount
    elif from_scale == "F":
        celsius_val = (amount - 32.0) * 5.0 / 9.0
    else:
        celsius_val = amount - 273.15

    if celsius_val < -273.15 - 1e-9:
        raise ConvertError("температура ниже абсолютного нуля")

    if to_scale == "C":
        return celsius_val
    elif to_scale == "F":
        return celsius_val * 9.0 / 5.0 + 32.0
    else:
        return celsius_val + 273.15


def run_conversion(command: str) -> str:
    matched = CMD_PATTERN.match(command)
    if not matched:
        raise ConvertError("неверный синтаксис команды convert")

    raw_amount, raw_from, raw_to = matched.group(1), matched.group(2), matched.group(3)
    try:
        amount = float(raw_amount)
    except ValueError:
        raise ConvertError(f"некорректное число: {raw_amount}")

    if math.isnan(amount) or math.isinf(amount):
        raise ConvertError("некорректное числовое значение")

    from_key = raw_from.lower()
    to_key = raw_to.lower()

    if from_key not in CONVERSION_FACTORS:
        raise ConvertError(f"неизвестная единица измерения: {raw_from}")
    if to_key not in CONVERSION_FACTORS:
        raise ConvertError(f"неизвестная единица измерения: {raw_to}")

    from_category, from_multiplier = CONVERSION_FACTORS[from_key]
    to_category, to_multiplier = CONVERSION_FACTORS[to_key]

    if from_category != to_category:
        raise ConvertError(f"несовместимые единицы измерения: {raw_from} и {raw_to}")

    if from_category == "temp":
        converted = _convert_temperature(amount, from_key, to_key)
    else:
        converted = amount * from_multiplier / to_multiplier

    output_num = format_significant(converted)
    return f"{output_num} {raw_to}"