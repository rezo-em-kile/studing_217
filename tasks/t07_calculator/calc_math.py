"""Числа и выражения: разбор, безопасное вычисление, форматирование результата."""
import math
import re
from decimal import ROUND_HALF_UP, Context, Decimal

LIMIT = 10 ** 1000
MAX_DIGITS = 1000


class MathError(Exception):
    """Ошибка разбора или вычисления выражения."""


_TOKEN = re.compile(
    r"\s*(?:(?P<num>[0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[^\W\d]\w*)"
    r"|(?P<op>\*\*|[-+*/^(),]))")


def tokenize(text):
    tokens, pos = [], 0
    while True:
        match = _TOKEN.match(text, pos)
        if not match:
            rest = text[pos:].strip()
            if rest:
                raise MathError(f"недопустимый символ «{rest[0]}»")
            return tokens
        pos = match.end()
        kind = match.lastgroup
        value = match.group(kind)
        tokens.append((kind, "^" if value == "**" else value))


def parse_number(text):
    """Число из записи 12, 3.5, .5, 5., 1e3: целое остаётся целым."""
    if text.isascii() and text.isdigit():
        if len(text.lstrip("0")) > MAX_DIGITS:
            raise MathError("число слишком велико: по модулю оно должно быть меньше 10^1000")
        return int(text)
    try:
        value = float(text)
    except ValueError:
        raise MathError(f"некорректное число «{text}»") from None
    if not math.isfinite(value):
        raise MathError("число слишком велико")
    return value


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MathError("логическое значение нельзя использовать в арифметике")
    return value


def _check(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            raise MathError("результат слишком велик")
    elif abs(value) >= LIMIT:
        raise MathError("число слишком велико: по модулю оно должно быть меньше 10^1000")
    return value


def _binary(func):
    def wrapper(a, b):
        a, b = _num(a), _num(b)
        try:
            return _check(func(a, b))
        except OverflowError:
            raise MathError("число слишком велико") from None
    return wrapper


def _divide(a, b):
    if b == 0:
        raise MathError("деление на ноль")
    return a / b


def _power(a, b):
    if a == 0 and b == 0:
        raise MathError("выражение 0^0 не определено")
    if a == 0 and b < 0:
        raise MathError("деление на ноль (0 в отрицательной степени)")
    if isinstance(a, int) and isinstance(b, int) and b >= 0:
        if abs(a) > 1 and (abs(a).bit_length() - 1) * b >= 3330:
            raise MathError("число слишком велико: по модулю оно должно быть меньше 10^1000")
        return a ** b
    try:
        return math.pow(float(a), float(b))
    except ValueError:
        raise MathError("результат не определён среди вещественных чисел") from None


add = _binary(lambda a, b: a + b)
sub = _binary(lambda a, b: a - b)
mul = _binary(lambda a, b: a * b)
div = _binary(_divide)
power = _binary(_power)


def neg(a):
    return _check(-_num(a))


def pos(a):
    return _num(a)


def _snap(value):
    return 0.0 if abs(value) < 1e-12 else value


def _f_sqrt(x):
    if x < 0:
        raise MathError("квадратный корень определён только для неотрицательных чисел")
    return math.sqrt(x)


def _f_ln(x):
    if x <= 0:
        raise MathError("логарифм определён только для положительных чисел")
    return math.log(x)


def _f_log(x, base=None):
    if x <= 0:
        raise MathError("логарифм определён только для положительных чисел")
    if base is None:
        return math.log10(x)
    if base <= 0:
        raise MathError("основание логарифма должно быть положительным")
    if base == 1:
        raise MathError("основание логарифма не может быть равно 1")
    return math.log(x) / math.log(base)


def _f_tan(x):
    if abs(math.cos(x)) < 1e-12:
        raise MathError("тангенс не определён для этого значения")
    return _snap(math.tan(x))


_FUNCTION_TABLE = {
    "sqrt": (_f_sqrt, 1, 1), "ln": (_f_ln, 1, 1), "log": (_f_log, 1, 2), "abs": (abs, 1, 1),
    "sin": (lambda x: _snap(math.sin(x)), 1, 1), "cos": (lambda x: _snap(math.cos(x)), 1, 1),
    "tan": (_f_tan, 1, 1), "exp": (math.exp, 1, 1),
}


def _make_function(name, func, low, high):
    def call(args):
        if not low <= len(args) <= high:
            raise MathError(f"неверное число аргументов у функции {name}: ожидается "
                            f"{low if low == high else f'от {low} до {high}'}, получено {len(args)}")
        try:
            return _check(func(*[_num(a) for a in args]))
        except OverflowError:
            raise MathError(f"результат функции {name} слишком велик") from None
        except ValueError:
            raise MathError(f"функция {name} не определена для этих значений") from None
    return call


FUNCTIONS = {name: _make_function(name, *spec) for name, spec in _FUNCTION_TABLE.items()}
CONSTANTS = {"pi": math.pi, "e": math.e}


class _Parser:
    def __init__(self, tokens, variables):
        self.tokens, self.pos, self.variables = tokens, 0, variables

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        if token is None:
            raise MathError("выражение оборвано: ожидалось число, переменная или скобка")
        self.pos += 1
        return token

    def expect(self, op):
        token = self.peek()
        if token != ("op", op):
            raise MathError(f"ожидалась «{op}»")
        self.pos += 1

    def sum(self):
        left = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            right = self.term()
            left = add(left, right) if op == "+" else sub(left, right)
        return left

    def term(self):
        left = self.unary()
        while self.peek() in (("op", "*"), ("op", "/")):
            op = self.take()[1]
            right = self.unary()
            left = mul(left, right) if op == "*" else div(left, right)
        return left

    def unary(self):
        if self.peek() == ("op", "-"):
            self.take()
            return neg(self.unary())
        if self.peek() == ("op", "+"):
            self.take()
            return pos(self.unary())
        return self.power()

    def power(self):
        base = self.primary()
        if self.peek() == ("op", "^"):
            self.take()
            return globals()["power"](base, self.unary())
        return base

    def primary(self):
        kind, value = self.take()
        if kind == "num":
            return parse_number(value)
        if kind == "name":
            if self.peek() == ("op", "("):
                if value not in FUNCTIONS:
                    raise MathError(f"неизвестная функция «{value}»")
                self.take()
                args = []
                if self.peek() == ("op", ")"):
                    self.take()
                else:
                    while True:
                        args.append(self.sum())
                        token = self.take()
                        if token == ("op", ")"):
                            break
                        if token != ("op", ","):
                            raise MathError("ожидалась «,» или «)»")
                return FUNCTIONS[value](args)
            if value in self.variables:
                found = self.variables[value]
                if isinstance(found, bool):
                    raise MathError(f"переменная {value} логическая, в арифметике она не используется")
                return found
            if value in CONSTANTS:
                return CONSTANTS[value]
            if value in FUNCTIONS:
                raise MathError(f"у функции {value} нет аргументов: нужны скобки")
            raise MathError(f"неизвестная переменная «{value}» (значения задаются после «где»)")
        if value == "(":
            inner = self.sum()
            self.expect(")")
            return inner
        raise MathError(f"неожиданный элемент «{value}»")


def evaluate(text, variables=None):
    tokens = tokenize(text)
    if not tokens:
        raise MathError("пустое выражение")
    parser = _Parser(tokens, variables or {})
    try:
        value = parser.sum()
    except RecursionError:
        raise MathError("слишком глубокая вложенность скобок") from None
    if parser.pos != len(tokens):
        raise MathError(f"неожиданный элемент «{tokens[parser.pos][1]}»")
    return value


_CONTEXT = Context(prec=400)


def format_number(value, precision, plain=False):
    """Целое - как есть; дробное - до precision знаков (половина от нуля, по десятичной записи)."""
    if isinstance(value, int):
        return str(value)
    if value == 0:
        return "0.0"
    absolute = abs(value)
    digits = Decimal(repr(absolute))
    sign = "-" if value < 0 else ""
    if not plain and (absolute >= 1e15 or absolute < 1e-6):
        exponent = digits.adjusted()
        mantissa = digits.scaleb(-exponent, _CONTEXT).quantize(
            Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP, context=_CONTEXT)
        if mantissa >= 10:
            mantissa, exponent = Decimal(1), exponent + 1
        text = format(mantissa, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return f"{sign}{text}e{'+' if exponent >= 0 else '-'}{abs(exponent)}"
    rounded = digits.quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP, context=_CONTEXT)
    if rounded == 0:
        return "0.0"
    text = format(rounded, "f")
    if "." in text:
        text = text.rstrip("0")
        if text.endswith("."):
            text += "0"
    else:
        text += ".0"
    return sign + text
