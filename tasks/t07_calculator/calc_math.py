from decimal import Decimal, ROUND_HALF_UP, localcontext
import math
import re

LIMIT_INT = 10 ** 1000

TOKEN_RE = re.compile(
    r"\s*(?:"
    r"(\*\*|\^|\+|\-|\*|/|\(|\)|,)"
    r"|([0-9]+(?:\.[0-9]*)?(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)"
    r"|([A-Za-z_][A-Za-z0-9_]*)"
    r"|(\S)"
    r")"
)

def check_bounds(val: int | float) -> int | float:
    if isinstance(val, int):
        if abs(val) >= LIMIT_INT:
            raise ValueError("число превышает допустимый предел 10^1000")
        return val
    if not math.isfinite(val) or abs(val) >= 1e300:
        raise ValueError("число превышает допустимый предел")
    return val

def format_number(val: int | float, precision: int) -> str:
    if isinstance(val, int):
        return str(val)
    if val == 0.0:
        return "0.0"
    with localcontext() as ctx:
        ctx.prec = 80
        abs_val = abs(val)
        d = Decimal(str(val))
        if abs_val >= 1e15 or abs_val < 1e-6:
            exp = d.adjusted()
            mant = d / (Decimal(10) ** exp)
            q_mant = Decimal(10) ** (-precision) if precision > 0 else Decimal("1")
            rounded_mant = mant.quantize(q_mant, rounding=ROUND_HALF_UP)
            if abs(rounded_mant) >= Decimal("10"):
                rounded_mant /= Decimal("10")
                exp += 1
            mant_str = format(rounded_mant, "f")
            if "." in mant_str:
                mant_str = mant_str.rstrip("0").rstrip(".")
            if mant_str == "-0":
                mant_str = "0"
            sign = "+" if exp >= 0 else "-"
            return f"{mant_str}e{sign}{abs(exp)}"
        q = Decimal(10) ** (-precision) if precision > 0 else Decimal("1")
        rounded = d.quantize(q, rounding=ROUND_HALF_UP)
        if rounded == 0:
            return "0.0"
        s = format(rounded, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        if "." not in s:
            s += ".0"
        return "0.0" if s == "-0.0" else s

def parse_where_math(where_part: str) -> dict[str, int | float]:
    env: dict[str, int | float] = {}
    if not where_part.strip():
        raise ValueError("пустой блок 'где'")
    for item in where_part.split(","):
        item = item.strip()
        if "=" not in item:
            raise ValueError(f"некорректное присваивание: {item!r}")
        name, raw_val = item.split("=", 1)
        name, raw_val = name.strip(), raw_val.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"недопустимое имя переменной: {name!r}")
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", raw_val):
            raise ValueError(f"некорректное значение переменной {name}: {raw_val!r}")
        if "." in raw_val or "e" in raw_val.lower():
            f_val = float(raw_val)
            check_bounds(f_val)
            env[name] = f_val
        else:
            i_val = int(raw_val)
            check_bounds(i_val)
            env[name] = i_val
    return env

def tokenize_math(text: str) -> list[tuple[str, str]]:
    tokens = []
    pos = 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            break
        pos = m.end()
        op, num, ident, bad = m.groups()
        if bad is not None:
            raise ValueError(f"недопустимый символ: {bad!r}")
        if op is not None:
            tokens.append(("OP", "^" if op == "**" else op))
        elif num is not None:
            tokens.append(("NUM", num))
        elif ident is not None:
            tokens.append(("ID", ident))
    return tokens
class MathParser:
    def __init__(self, tokens: list[tuple[str, str]], env: dict[str, int | float]):
        self.tokens = tokens
        self.env = env
        self.pos = 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, expected_op: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise ValueError("неожиданный конец выражения")
        if expected_op is not None and (tok[0] != "OP" or tok[1] != expected_op):
            raise ValueError(f"ожидалось {expected_op!r}, получено {tok[1]!r}")
        self.pos += 1
        return tok

    def parse(self) -> int | float:
        res = self.parse_add()
        if self.peek() is not None:
            raise ValueError(f"лишний элемент в выражении: {self.peek()[1]!r}")
        return check_bounds(res)

    def parse_add(self) -> int | float:
        left = self.parse_mul()
        while self.peek() and self.peek()[0] == "OP" and self.peek()[1] in ("+", "-"):
            op = self.consume()[1]
            right = self.parse_mul()
            left = check_bounds(left + right if op == "+" else left - right)
        return left

    def parse_mul(self) -> int | float:
        left = self.parse_unary()
        while self.peek() and self.peek()[0] == "OP" and self.peek()[1] in ("*", "/"):
            op = self.consume()[1]
            right = self.parse_unary()
            if op == "*":
                left = check_bounds(left * right)
            else:
                if right == 0:
                    raise ValueError("деление на ноль")
                left = check_bounds(left / right)
        return left

    def parse_unary(self) -> int | float:
        if self.peek() and self.peek()[0] == "OP" and self.peek()[1] in ("+", "-"):
            op = self.consume()[1]
            val = self.parse_unary()
            return val if op == "+" else check_bounds(-val)
        return self.parse_pow()

    def parse_pow(self) -> int | float:
        base = self.parse_atom()
        if self.peek() and self.peek()[0] == "OP" and self.peek()[1] == "^":
            self.consume("^")
            exp = self.parse_unary()
            if base == 0 and exp <= 0:
                raise ValueError("некорректное возведение нуля в степень")
            if isinstance(base, int) and isinstance(exp, int) and exp >= 0:
                if abs(base) > 1 and exp > 3500:
                    raise ValueError("слишком большая степень")
                return check_bounds(base ** exp)
            if base < 0 and not (isinstance(exp, int) or exp.is_integer()):
                raise ValueError("отрицательное число в дробной степени")
            try:
                res = float(base) ** float(exp)
            except OverflowError:
                raise ValueError("переполнение при возведении в степень")
            return check_bounds(res)
        return base

    def parse_atom(self) -> int | float:
        tok = self.peek()
        if tok is None:
            raise ValueError("ожидался операнд")
        if tok[0] == "OP" and tok[1] == "(":
            self.consume("(")
            val = self.parse_add()
            self.consume(")")
            return val
        if tok[0] == "NUM":
            raw = self.consume()[1]
            if "." in raw or "e" in raw.lower():
                return check_bounds(float(raw))
            if len(raw) > 1000:
                raise ValueError("слишком длинное целое число")
            return check_bounds(int(raw))
        if tok[0] == "ID":
            name = self.consume()[1]
            if self.peek() and self.peek()[0] == "OP" and self.peek()[1] == "(":
                self.consume("(")
                args = []
                if not (self.peek() and self.peek()[0] == "OP" and self.peek()[1] == ")"):
                    args.append(self.parse_add())
                    while self.peek() and self.peek()[0] == "OP" and self.peek()[1] == ",":
                        self.consume(",")
                        args.append(self.parse_add())
                self.consume(")")
                return self.call_func(name, args)
            if name in self.env:
                return self.env[name]
            if name == "pi":
                return math.pi
            if name == "e":
                return math.e
            raise ValueError(f"неизвестная переменная: {name}")
        raise ValueError(f"неожиданный токен: {tok[1]!r}")

    def call_func(self, name: str, args: list[int | float]) -> int | float:
        if name == "abs":
            if len(args) != 1:
                raise ValueError("abs принимает ровно 1 аргумент")
            return abs(args[0])
        if name == "sqrt":
            if len(args) != 1:
                raise ValueError("sqrt принимает ровно 1 аргумент")
            if args[0] < 0:
                raise ValueError("квадратный корень из отрицательного числа")
            return math.sqrt(args[0])
        if name == "ln":
            if len(args) != 1:
                raise ValueError("ln принимает ровно 1 аргумент")
            if args[0] <= 0:
                raise ValueError("логарифм определён только для положительных чисел")
            return math.log(args[0])
        if name == "log":
            if len(args) not in (1, 2):
                raise ValueError("log принимает 1 или 2 аргумента")
            if args[0] <= 0:
                raise ValueError("логарифм определён только для положительных чисел")
            if len(args) == 1:
                return math.log10(args[0])
            if args[1] <= 0 or args[1] == 1:
                raise ValueError("некорректное основание логарифма")
            return math.log(args[0], args[1])
        if name == "exp":
            if len(args) != 1:
                raise ValueError("exp принимает ровно 1 аргумент")
            try:
                return check_bounds(math.exp(args[0]))
            except OverflowError:
                raise ValueError("переполнение в exp")
        if name in ("sin", "cos", "tan"):
            if len(args) != 1:
                raise ValueError(f"{name} принимает ровно 1 аргумент")
            if name == "tan" and abs(math.cos(args[0])) < 1e-12:
                raise ValueError("тангенс не определён")
            val = getattr(math, name)(args[0])
            return 0.0 if abs(val) < 1e-12 else check_bounds(val)
        raise ValueError(f"неизвестная функция: {name}")

def eval_math(line: str, precision: int) -> str:
    m = re.search(r",\s*где\b", line, flags=re.IGNORECASE)
    if m:
        expr_part = line[:m.start()]
        env = parse_where_math(line[m.end():])
    else:
        expr_part = line
        env = {}
    tokens = tokenize_math(expr_part)
    if not tokens:
        raise ValueError("пустое выражение")
    try:
        val = MathParser(tokens, env).parse()
    except RecursionError:
        raise ValueError("слишком глубокая вложенность скобок в выражении")
    return format_number(val, precision)

