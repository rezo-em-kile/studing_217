from decimal import Decimal, ROUND_HALF_UP, localcontext
import math

LENGTH_TO_M = {
    "m": Decimal("1"),
    "km": Decimal("1000"),
    "cm": Decimal("0.01"),
    "mm": Decimal("0.001"),
    "mi": Decimal("1609.344"), "mile": Decimal("1609.344"), "miles": Decimal("1609.344"),
    "ft": Decimal("0.3048"), "foot": Decimal("0.3048"), "feet": Decimal("0.3048"),
    "in": Decimal("0.0254"), "inch": Decimal("0.0254"), "inches": Decimal("0.0254"),
    "yd": Decimal("0.9144"), "yard": Decimal("0.9144"), "yards": Decimal("0.9144"),
}

MASS_TO_KG = {
    "kg": Decimal("1"),
    "g": Decimal("0.001"),
    "mg": Decimal("0.000001"),
    "t": Decimal("1000"), "ton": Decimal("1000"), "tonne": Decimal("1000"), "tonnes": Decimal("1000"),
    "lb": Decimal("0.45359237"), "lbs": Decimal("0.45359237"),
    "pound": Decimal("0.45359237"), "pounds": Decimal("0.45359237"),
    "oz": Decimal("0.028349523125"), "ounce": Decimal("0.028349523125"), "ounces": Decimal("0.028349523125"),
}

TIME_TO_S = {
    "s": Decimal("1"), "sec": Decimal("1"),
    "min": Decimal("60"),
    "h": Decimal("3600"), "hr": Decimal("3600"), "hour": Decimal("3600"), "hours": Decimal("3600"),
    "day": Decimal("86400"), "days": Decimal("86400"),
}

TEMP_MAP = {
    "c": "C", "°c": "C", "celsius": "C",
    "f": "F", "°f": "F", "fahrenheit": "F",
    "k": "K", "kelvin": "K",
}

def format_sig6(val: Decimal) -> str:
    if val == 0:
        return "0"
    with localcontext() as ctx:
        ctx.prec = 80
        abs_val = abs(val)
        exp = val.adjusted()
        mant = val / (Decimal(10) ** exp)
        rounded_mant = mant.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
        if abs(rounded_mant) >= Decimal("10"):
            rounded_mant /= Decimal("10")
            exp += 1
        if abs_val >= Decimal("1e15") or abs_val < Decimal("1e-6"):
            mant_str = format(rounded_mant, "f")
            if "." in mant_str:
                mant_str = mant_str.rstrip("0").rstrip(".")
            if mant_str == "-0":
                mant_str = "0"
            sign_e = "+" if exp >= 0 else "-"
            return f"{mant_str}e{sign_e}{abs(exp)}"
        final_val = rounded_mant * (Decimal(10) ** exp)
        res = format(final_val, "f")
        if "." in res:
            res = res.rstrip("0").rstrip(".")
        return "0" if res == "-0" else res

def convert_units(raw_args: str) -> str:
    parts = raw_args.strip().split()
    if len(parts) != 4 or parts[2].lower() not in ("to", "in"):
        raise ValueError("неверный формат команды convert")
    num_str, src_orig, _, dst_orig = parts
    try:
        num_f = float(num_str)
    except ValueError:
        raise ValueError(f"некорректное число: {num_str}")
    if not math.isfinite(num_f):
        raise ValueError(f"недопустимое число: {num_str}")
    with localcontext() as ctx:
        ctx.prec = 80
        val = Decimal(str(num_str))
        src = src_orig.lower()
        dst = dst_orig.lower()

        for table in (LENGTH_TO_M, MASS_TO_KG, TIME_TO_S):
            if src in table and dst in table:
                res = val * table[src] / table[dst]
                return f"{format_sig6(res)} {dst_orig}"

        if src in TEMP_MAP and dst in TEMP_MAP:
            s_t, d_t = TEMP_MAP[src], TEMP_MAP[dst]
            if s_t == "C":
                k = val + Decimal("273.15")
            elif s_t == "F":
                k = (val - Decimal("32")) * Decimal("5") / Decimal("9") + Decimal("273.15")
            else:
                k = val
            if k < 0:
                raise ValueError("температура ниже абсолютного нуля")
            if d_t == "C":
                res = k - Decimal("273.15")
            elif d_t == "F":
                res = (k - Decimal("273.15")) * Decimal("9") / Decimal("5") + Decimal("32")
            else:
                res = k
            return f"{format_sig6(res)} {dst_orig}"

    raise ValueError(f"несовместимые или неизвестные единицы: {src_orig} и {dst_orig}")
