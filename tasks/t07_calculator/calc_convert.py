import re
from fractions import Fraction
from decimal import Decimal, Context, ROUND_HALF_UP

CTX = Context(prec=120, rounding=ROUND_HALF_UP)
NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")

# множители к базовой единице группы (м, кг, с)
FACTORS = {
    "length": {"m": "1", "km": "1000", "cm": "0.01", "mm": "0.001", "mi": "1609.344",
               "ft": "0.3048", "in": "0.0254", "yd": "0.9144"},
    "mass": {"kg": "1", "g": "0.001", "mg": "0.000001", "t": "1000",
             "lb": "0.45359237", "oz": "0.028349523125"},
    "time": {"s": "1", "min": "60", "h": "3600", "day": "86400"},
    "temp": {"c": "1", "f": "1", "k": "1"},
}
NAMES = {
    "length": {"m": ["m"], "km": ["km"], "cm": ["cm"], "mm": ["mm"], "mi": ["mi", "mile", "miles"],
               "ft": ["ft", "foot", "feet"], "in": ["in", "inch", "inches"], "yd": ["yd", "yard", "yards"]},
    "mass": {"kg": ["kg"], "g": ["g"], "mg": ["mg"], "t": ["t", "ton", "tons", "tonne", "tonnes"],
             "lb": ["lb", "lbs", "pound", "pounds"], "oz": ["oz", "ounce", "ounces"]},
    "time": {"s": ["s", "sec"], "min": ["min"], "h": ["h", "hr", "hour", "hours"], "day": ["day", "days"]},
    "temp": {"c": ["c", "°c", "celsius"], "f": ["f", "°f", "fahrenheit"], "k": ["k", "kelvin"]},
}
UNITS = {}
for group in NAMES:
    for key in NAMES[group]:
        for name in NAMES[group][key]:
            UNITS[name] = (group, key)

KELVIN = Fraction("273.15")


def sixdigits(value):
    if value == 0:
        return "0"
    d = CTX.divide(Decimal(value.numerator), Decimal(value.denominator))
    e = d.adjusted()
    q = d.quantize(Decimal(1).scaleb(e - 5), rounding=ROUND_HALF_UP, context=CTX)
    if abs(d) >= Decimal("1e15") or abs(d) < Decimal("1e-6"):
        m = q.scaleb(-q.adjusted())
        s = format(m, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s + "e" + format(q.adjusted(), "+d")
    s = format(q, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def convert(line):
    words = line.split()
    if len(words) != 5 or words[3].lower() not in ("to", "in"):
        raise ValueError("формат команды: convert ЧИСЛО ЕДИНИЦА to ЕДИНИЦА")
    if NUMBER.fullmatch(words[1]) is None:
        raise ValueError("«" + words[1] + "» - не число")
    d = Decimal(words[1])
    if abs(d.adjusted()) > 400:
        raise ValueError("число слишком большое или слишком маленькое")
    value = Fraction(d)
    src = UNITS.get(words[2].lower())
    dst = UNITS.get(words[4].lower())
    if src is None:
        raise ValueError("неизвестная единица «" + words[2] + "»")
    if dst is None:
        raise ValueError("неизвестная единица «" + words[4] + "»")
    if src[0] != dst[0]:
        raise ValueError("нельзя перевести " + words[2] + " в " + words[4] + ": разные типы величин")
    group = src[0]
    if group == "temp":
        if src[1] == "c":
            kelvin = value + KELVIN
        elif src[1] == "f":
            kelvin = (value - 32) * Fraction(5, 9) + KELVIN
        else:
            kelvin = value
        if kelvin < 0:
            raise ValueError("температура ниже абсолютного нуля")
        if dst[1] == "c":
            result = kelvin - KELVIN
        elif dst[1] == "f":
            result = (kelvin - KELVIN) * Fraction(9, 5) + 32
        else:
            result = kelvin
    else:
        result = value * Fraction(FACTORS[group][src[1]]) / Fraction(FACTORS[group][dst[1]])
    return sixdigits(result) + " " + words[4]
