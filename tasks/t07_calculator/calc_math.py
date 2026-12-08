from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MAX_INT_ABS = 10**1000
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NUM_RE = re.compile(r"^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")

class CalcMathError(Exception):
    pass

def _check_number(val: int | float) -> int | float:
    if isinstance(val, bool):
        raise CalcMathError("некорректное числовое значение")
    if isinstance(val, int):
        if abs(val) >= MAX_INT_ABS:
            raise CalcMathError("переполнение целого числа (модуль >= 10^1000)")
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            raise CalcMathError("переполнение вещественного числа")
        return val
    raise CalcMathError("неподдерживаемый тип операнда")

def parse_where_clause(
    where_part: str,
    allow_bool: bool = False,
) -> dict[str, int | float | bool]:
    raw = where_part.strip()
    if not raw:
        raise CalcMathError("не указаны переменные после 'где'")
    assignments = raw.split(",")
    env: dict[str, int | float | bool] = {}
    for item in assignments:
        part = item.strip()
        if not part or "=" not in part:
            raise CalcMathError("некорректное присваивание после 'где'")
        eq_parts = part.split("=")
        if len(eq_parts) != 2:
            raise CalcMathError("некорректное присваивание после 'где'")
        iter_eq = iter(eq_parts)
        var_name = next(iter_eq).strip()
        val_str = next(iter_eq).strip()
        if not IDENT_RE.match(var_name):
            raise CalcMathError(f"некорректное имя переменной '{var_name}'")
        if var_name.lower() in ("true", "false", "and", "or", "not", "где"):
            raise CalcMathError(f"зарезервированное имя '{var_name}'")
        if not val_str:
            raise CalcMathError(f"не задано значение переменной '{var_name}'")

        low = val_str.lower()
        if low in ("true", "false"):
            if not allow_bool:
                raise CalcMathError(
                    f"переменная '{var_name}' не может быть логической в численном выражении"
                )
            env[var_name] = low == "true"
            continue

        val = _parse_literal_number(val_str)
        env[var_name] = val
    return env

def _parse_literal_number(raw_num: str) -> int | float:
    s = raw_num.strip()
    sign = 1
    if s.startswith("+"):
        s = s[1:].strip()
    elif s.startswith("-"):
        sign = -1
        s = s[1:].strip()

    m = NUM_RE.match(s)
    if not m or m.end() != len(s):
        raise CalcMathError(f"некорректное число '{raw_num}'")

    if "." not in s and "e" not in s and "E" not in s:
        val_int = sign * int(s)
        return _check_number(val_int)
    try:
        val_float = sign * float(s)
    except ValueError as exc:
        raise CalcMathError(f"некорректное число '{raw_num}'") from exc
    return _check_number(val_float)

def split_expression_and_where(line: str) -> tuple[str, str | None]:
    parts = re.split(r"(?:,\s*|\s+)где(?:\s+|$)", line, flags=re.IGNORECASE)
    if len(parts) == 1:
        if re.match(r"^\s*где(?:\s+|$)", line, flags=re.IGNORECASE):
            raise CalcMathError("пустое выражение перед 'где'")
        return line.strip(), None
    if len(parts) > 2:
        raise CalcMathError("повторное ключевое слово 'где'")
    iter_p = iter(parts)
    expr_part = next(iter_p).strip().rstrip(",").strip()
    where_part = next(iter_p).strip()
    if not expr_part:
        raise CalcMathError("пустое выражение перед 'где'")
    if not where_part:
        raise CalcMathError("не указаны значения переменных после 'где'")
    return expr_part, where_part
def _tokenize_math(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    length = len(expr)

    while pos < length:
        ch = expr[pos]
        if ch.isspace():
            pos += 1
            continue

        if ("0" <= ch <= "9") or (ch == "." and pos + 1 < length and ("0" <= expr[pos + 1] <= "9")):
            m = NUM_RE.match(expr[pos:])
            if not m:
                raise CalcMathError("некорректная запись числа")
            num_str = m.group(0)
            after_idx = pos + len(num_str)
            if after_idx < length and (
                expr[after_idx].isalpha() or expr[after_idx] in ("_", ".")
            ):
                raise CalcMathError(f"некорректный токен рядом с '{num_str}'")
            tokens.append(("NUM", num_str))
            pos = after_idx
            continue

        if ch == ".":
            raise CalcMathError("некорректная десятичная точка")

        if ch.isalpha() or ch == "_":
            start = pos
            while pos < length and (expr[pos].isalnum() or expr[pos] == "_"):
                pos += 1
            tokens.append(("ID", expr[start:pos]))
            continue

        if ch == "*" and pos + 1 < length and expr[pos + 1] == "*":
            tokens.append(("OP", "^"))
            pos += 2
            continue

        if ch in "+-*/^(),":
            tokens.append(("OP", ch))
            pos += 1
            continue

        raise CalcMathError(f"недопустимый символ '{ch}'")

    return tokens

def _apply_power(base: int | float, exp: int | float) -> int | float:
    _check_number(base)
    _check_number(exp)

    if base == 0:
        if exp == 0:
            raise CalcMathError("неопределённость 0^0")
        if exp < 0:
            raise CalcMathError("деление на ноль при возведении 0 в отрицательную степень")
        if isinstance(base, int) and isinstance(exp, int):
            return 0
        return 0.0

    if isinstance(exp, int) or (isinstance(exp, float) and exp.is_integer()):
        exp_int = int(exp)
        if exp_int == 0:
            return 1 if (isinstance(base, int) and isinstance(exp, int)) else 1.0
        if exp_int > 0:
            if isinstance(base, int):
                if abs(base) > 1 and exp_int > 4000:
                    raise CalcMathError("переполнение целого числа при возведении в степень")
                res_int = base ** exp_int
                _check_number(res_int)
                if isinstance(exp, float):
                    return float(res_int)
                return res_int
            try:
                res_f = math.pow(base, exp_int)
            except OverflowError as exc:
                raise CalcMathError("переполнение при возведении в степень") from exc
            return _check_number(res_f)
        else:
            try:
                res_f = float(base) ** exp_int
            except (OverflowError, ZeroDivisionError) as exc:
                raise CalcMathError("ошибка при возведении в отрицательную степень") from exc
            return _check_number(res_f)

    if base < 0:
        raise CalcMathError("нельзя возвести отрицательное число в дробную степень")

    try:
        res_f = math.pow(float(base), float(exp))
    except (OverflowError, ValueError) as exc:
        raise CalcMathError("переполнение при возведении в степень") from exc
    return _check_number(res_f)

def _call_math_func(name: str, args: list[int | float]) -> float:
    if name == "sqrt":
        if len(args) != 1:
            raise CalcMathError("функция sqrt принимает ровно 1 аргумент")
        x = float(next(iter(args)))
        if x < 0:
            raise CalcMathError("корень из отрицательного числа не определён")
        return _check_number(math.sqrt(x))

    if name == "ln":
        if len(args) != 1:
            raise CalcMathError("функция ln принимает ровно 1 аргумент")
        x = float(next(iter(args)))
        if x <= 0:
            raise CalcMathError("логарифм определён только для положительных чисел")
        return _check_number(math.log(x))

    if name == "log":
        if len(args) == 1:
            x = float(next(iter(args)))
            if x <= 0:
                raise CalcMathError("логарифм определён только для положительных чисел")
            return _check_number(math.log10(x))
        if len(args) == 2:
            iter_a = iter(args)
            x = float(next(iter_a))
            base = float(next(iter_a))
            if x <= 0:
                raise CalcMathError("логарифм определён только для положительных чисел")
            if base <= 0 or base == 1.0:
                raise CalcMathError("основание логарифма должно быть > 0 и != 1")
            return _check_number(math.log(x, base))
        raise CalcMathError("функция log принимает 1 или 2 аргумента")

    if name == "abs":
        if len(args) != 1:
            raise CalcMathError("функция abs принимает ровно 1 аргумент")
        x_raw = next(iter(args))
        return _check_number(abs(x_raw))

    if name == "sin":
        if len(args) != 1:
            raise CalcMathError("функция sin принимает ровно 1 аргумент")
        val = math.sin(float(next(iter(args))))
        return 0.0 if abs(val) < 1e-12 else _check_number(val)

    if name == "cos":
        if len(args) != 1:
            raise CalcMathError("функция cos принимает ровно 1 аргумент")
        val = math.cos(float(next(iter(args))))
        return 0.0 if abs(val) < 1e-12 else _check_number(val)

    if name == "tan":
        if len(args) != 1:
            raise CalcMathError("функция tan принимает ровно 1 аргумент")
        x = float(next(iter(args)))
        if abs(math.cos(x)) < 1e-12:
            raise CalcMathError("тангенс не определён для данного угла")
        val = math.tan(x)
        return 0.0 if abs(val) < 1e-12 else _check_number(val)

    if name == "exp":
        if len(args) != 1:
            raise CalcMathError("функция exp принимает ровно 1 аргумент")
        x = float(next(iter(args)))
        try:
            val = math.exp(x)
        except OverflowError as exc:
            raise CalcMathError("переполнение в функции exp") from exc
        return _check_number(val)

    raise CalcMathError(f"неизвестная функция '{name}'")
class _MathParser:
    def __init__(
        self,
        tokens: list[tuple[str, str]],
        variables: dict[str, int | float],
    ) -> None:
        self.tokens = tokens
        self.pos = 0
        self.variables = variables

    def peek(self) -> tuple[str, str] | None:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def consume(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> int | float:
        if not self.tokens:
            raise CalcMathError("пустое выражение")
        val = self.parse_add_sub()
        if self.peek() is not None:
            raise CalcMathError("лишние токены в выражении")
        return val

    def parse_add_sub(self) -> int | float:
        left = self.parse_mul_div()
        while True:
            tok = self.peek()
            if tok is not None and tok == ("OP", "+"):
                self.consume()
                right = self.parse_mul_div()
                try:
                    left = _check_number(left + right)
                except OverflowError as exc:
                    raise CalcMathError("переполнение при сложении") from exc
            elif tok is not None and tok == ("OP", "-"):
                self.consume()
                right = self.parse_mul_div()
                try:
                    left = _check_number(left - right)
                except OverflowError as exc:
                    raise CalcMathError("переполнение при вычитании") from exc
            else:
                break
        return left

    def parse_mul_div(self) -> int | float:
        left = self.parse_unary()
        while True:
            tok = self.peek()
            if tok is not None and tok == ("OP", "*"):
                self.consume()
                right = self.parse_unary()
                if (
                    isinstance(left, int)
                    and isinstance(right, int)
                    and left != 0
                    and right != 0
                ):
                    if len(str(abs(left))) + len(str(abs(right))) - 1 > 1001:
                        raise CalcMathError("переполнение целого числа при умножении")
                try:
                    left = _check_number(left * right)
                except OverflowError as exc:
                    raise CalcMathError("переполнение при умножении") from exc
            elif tok is not None and tok == ("OP", "/"):
                self.consume()
                right = self.parse_unary()
                if right == 0:
                    raise CalcMathError("деление на ноль")
                try:
                    res = float(left) / float(right)
                except OverflowError as exc:
                    raise CalcMathError("переполнение при делении") from exc
                left = _check_number(res)
            else:
                break
        return left

    def parse_unary(self) -> int | float:
        tok = self.peek()
        if tok is not None and tok == ("OP", "+"):
            self.consume()
            return self.parse_unary()
        if tok is not None and tok == ("OP", "-"):
            self.consume()
            val = self.parse_unary()
            return _check_number(-val)
        return self.parse_power()

    def parse_power(self) -> int | float:
        base = self.parse_primary()
        tok = self.peek()
        if tok is not None and tok == ("OP", "^"):
            self.consume()
            exp = self.parse_unary()
            return _apply_power(base, exp)
        return base

    def parse_primary(self) -> int | float:
        tok = self.peek()
        if tok is None:
            raise CalcMathError("неожиданный конец выражения")

        kind, text = tok
        if kind == "NUM":
            self.consume()
            if "." not in text and "e" not in text and "E" not in text:
                return _check_number(int(text))
            try:
                return _check_number(float(text))
            except ValueError as exc:
                raise CalcMathError(f"некорректное число '{text}'") from exc

        if kind == "OP" and text == "(":
            self.consume()
            val = self.parse_add_sub()
            closing = self.peek()
            if closing != ("OP", ")"):
                raise CalcMathError("ожидалась закрывающая скобка ')'")
            self.consume()
            return val

        if kind == "ID":
            self.consume()
            nxt = self.peek()
            if nxt == ("OP", "("):
                self.consume()
                args: list[int | float] = []
                if self.peek() != ("OP", ")"):
                    args.append(self.parse_add_sub())
                    while self.peek() == ("OP", ","):
                        self.consume()
                        args.append(self.parse_add_sub())
                if self.peek() != ("OP", ")"):
                    raise CalcMathError(f"не закрыта скобка функции '{text}'")
                self.consume()
                return _call_math_func(text, args)

            if text in self.variables:
                return _check_number(self.variables[text])
            if text == "pi":
                return math.pi
            if text == "e":
                return math.e
            raise CalcMathError(f"неизвестная переменная '{text}'")

        raise CalcMathError(f"неожиданный элемент '{text}'")

def format_math_number(value: int | float, precision: int = 10) -> str:
    if isinstance(value, int):
        return str(value)

    if value == 0.0:
        return "0.0"

    abs_val = abs(value)
    if abs_val >= 1e15 or (0 < abs_val < 1e-6):
        sign_str = "-" if value < 0 else ""
        try:
            d = Decimal(str(abs_val))
        except InvalidOperation:
            d = Decimal.from_float(abs_val)
        exp = d.adjusted()
        mantissa = d.scaleb(-exp)
        quant = Decimal("1") if precision == 0 else Decimal("1." + "0" * precision)
        rounded_m = mantissa.quantize(quant, rounding=ROUND_HALF_UP)
        if rounded_m >= Decimal("10"):
            rounded_m = (rounded_m / Decimal("10")).quantize(
                quant, rounding=ROUND_HALF_UP
            )
            exp += 1
        m_str = format(rounded_m, "f")
        if "." in m_str:
            m_str = m_str.rstrip("0").rstrip(".")
        return f"{sign_str}{m_str}e{exp:+d}"

    try:
        d_val = Decimal(str(value))
    except InvalidOperation:
        d_val = Decimal.from_float(value)

    quant = Decimal("1") if precision == 0 else Decimal("1." + "0" * precision)
    rounded = d_val.quantize(quant, rounding=ROUND_HALF_UP)
    if rounded == 0:
        return "0.0"

    s = format(rounded, "f")
    if "." in s:
        int_part, frac_part = s.split(".", 1)
        frac_trimmed = frac_part.rstrip("0")
        if not frac_trimmed:
            frac_trimmed = "0"
        return f"{int_part}.{frac_trimmed}"
    return f"{s}.0"

def evaluate_math(
    line: str,
    precision: int = 10,
    extra_vars: dict[str, int | float] | None = None,
) -> str:
    expr_part, where_part = split_expression_and_where(line)
    variables: dict[str, int | float] = {}
    if extra_vars:
        variables.update(extra_vars)
    if where_part is not None:
        parsed_env = parse_where_clause(where_part, allow_bool=False)
        for k, v in parsed_env.items():
            if not isinstance(v, bool):
                variables[k] = v

    tokens = _tokenize_math(expr_part)
    parser = _MathParser(tokens, variables)
    result = parser.parse()
    return format_math_number(result, precision=precision)

# Константа tau = 2 * pi запланирована для версии 1.1.0

