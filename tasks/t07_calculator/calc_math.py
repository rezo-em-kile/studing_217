import math
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext

MATH_CONSTANTS = {
    "pi": math.pi,
    "e": math.e,
}

BUILTIN_FUNCS = {"sqrt", "ln", "log", "abs", "sin", "cos", "tan", "exp"}

FLOAT_PATTERN = re.compile(r"^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
SYMBOL_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*")

INT_BOUND = 10**1000


class MathError(Exception):
    pass


def format_result(number, digits: int = 10, plain_only: bool = False) -> str:
    if isinstance(number, int) and not isinstance(number, bool):
        if abs(number) >= INT_BOUND:
            raise MathError("слишком большое число")
        return str(number)

    as_float = float(number)
    if math.isnan(as_float) or math.isinf(as_float):
        raise MathError("числовое переполнение или неопределённость")
    if abs(as_float) >= 1e308:
        raise MathError("слишком большое число")

    if as_float == 0.0:
        return "0.0"

    magnitude = abs(as_float)
    exp_mode = (not plain_only) and (magnitude >= 1e15 or (0 < magnitude < 1e-6))

    with localcontext() as ctx:
        ctx.prec = 60
        dec_val = Decimal(str(as_float))

        if exp_mode:
            power = dec_val.adjusted()
            significand = dec_val.scaleb(-power)
            step = Decimal(10) ** (-digits) if digits > 0 else Decimal(1)
            rounded_sig = significand.quantize(step, rounding=ROUND_HALF_UP)
            if abs(rounded_sig) >= Decimal(10):
                rounded_sig = (rounded_sig / Decimal(10)).quantize(
                    step, rounding=ROUND_HALF_UP
                )
                power += 1
            if rounded_sig == 0:
                return "0.0"

            sig_str = format(rounded_sig, "f")
            if "." in sig_str:
                sig_str = sig_str.rstrip("0").rstrip(".")
            if sig_str == "-0":
                sig_str = "0"
            power_sign = "+" if power >= 0 else "-"
            return f"{sig_str}e{power_sign}{abs(power)}"
        else:
            step = Decimal(10) ** (-digits) if digits > 0 else Decimal(1)
            rounded_dec = dec_val.quantize(step, rounding=ROUND_HALF_UP)
            if rounded_dec == 0:
                return "0.0"
            out_str = format(rounded_dec, "f")
            if "." in out_str:
                out_str = out_str.rstrip("0")
                if out_str.endswith("."):
                    out_str += "0"
            else:
                out_str += ".0"
            if out_str == "-0.0":
                out_str = "0.0"
            return out_str


def extract_where_bindings(source: str) -> tuple[str, dict[str, int | float]]:
    segments = re.split(
        r"(?<![A-Za-zА-Яа-я0-9_])где(?![A-Za-zА-Яа-я0-9_])", source, flags=re.IGNORECASE
    )
    if len(segments) == 1:
        return source.strip(), {}
    if len(segments) > 2:
        raise MathError("некорректное использование «где»")

    formula_str = segments[0].strip().rstrip(",").strip()
    bindings_str = segments[1].strip()
    if not bindings_str:
        raise MathError("не указаны значения переменных после «где»")

    scope: dict[str, int | float] = {}
    for entry in bindings_str.split(","):
        entry = entry.strip()
        if "=" not in entry:
            raise MathError(f"некорректное присваивание: {entry}")
        var_name, raw_num = entry.split("=", 1)
        var_name = var_name.strip()
        raw_num = raw_num.strip()
        if not SYMBOL_PATTERN.match(var_name):
            raise MathError(f"некорректное имя переменной: {var_name}")
        if var_name in BUILTIN_FUNCS:
            raise MathError(f"нельзя переопределить функцию: {var_name}")
        parsed_num = convert_numeric_literal(raw_num)
        scope[var_name] = parsed_num

    return formula_str, scope


def convert_numeric_literal(literal: str) -> int | float:
    literal = literal.strip()
    polarity = 1
    if literal.startswith("-"):
        polarity = -1
        literal = literal[1:].strip()
    elif literal.startswith("+"):
        literal = literal[1:].strip()

    matched = FLOAT_PATTERN.match(literal)
    if not matched or matched.end() != len(literal):
        raise MathError(f"ожидалось число, получено: {literal}")

    digits_str = matched.group(0)
    if "." not in digits_str and "e" not in digits_str.lower():
        int_val = polarity * int(digits_str)
        if abs(int_val) >= INT_BOUND:
            raise MathError("слишком большое число")
        return int_val
    float_val = polarity * float(digits_str)
    if math.isinf(float_val) or math.isnan(float_val):
        raise MathError("числовое переполнение")
    return float_val


def lex_math_expression(formula: str) -> list[tuple[str, str]]:
    lexemes = []
    idx = 0
    length = len(formula)
    while idx < length:
        char = formula[idx]
        if char.isspace():
            idx += 1
            continue
        if formula[idx : idx + 2] == "**":
            lexemes.append(("OP", "^"))
            idx += 2
            continue
        if char in "+-*/^(),":
            lexemes.append(("OP", char))
            idx += 1
            continue
        num_match = FLOAT_PATTERN.match(formula[idx:])
        if num_match:
            lexemes.append(("NUM", num_match.group(0)))
            idx += num_match.end()
            continue
        id_match = SYMBOL_PATTERN.match(formula[idx:])
        if id_match:
            lexemes.append(("ID", id_match.group(0)))
            idx += id_match.end()
            continue
        raise MathError(f"неожиданный символ: {char}")
    return lexemes


def _as_safe_float(number: int | float) -> float:
    try:
        as_float = float(number)
    except OverflowError:
        raise MathError("числовое переполнение")
    if math.isinf(as_float) or math.isnan(as_float):
        raise MathError("числовое переполнение")
    return as_float


def _compute_exponentiation(base_val: int | float, power_val: int | float) -> int | float:
    if base_val == 0 and power_val == 0:
        raise MathError("неопределённость 0^0")

    if isinstance(base_val, int) and isinstance(power_val, int):
        if power_val >= 0:
            if base_val == 0:
                return 0
            if abs(base_val) == 1:
                return base_val**power_val
            if power_val * math.log10(abs(base_val)) >= 1000:
                raise MathError("слишком большое число")
            outcome = base_val**power_val
            if abs(outcome) >= INT_BOUND:
                raise MathError("слишком большое число")
            return outcome
        else:
            if base_val == 0:
                raise MathError(
                    "деление на ноль при возведении в отрицательную степень"
                )
            return _as_safe_float(base_val) ** power_val

    base_float = _as_safe_float(base_val)
    power_float = _as_safe_float(power_val)
    if base_float == 0.0 and power_float == 0.0:
        raise MathError("неопределённость 0^0")
    if base_float == 0.0 and power_float < 0:
        raise MathError("деление на ноль")
    if base_float < 0 and not power_float.is_integer():
        raise MathError("возведение отрицательного числа в дробную степень")
    try:
        outcome = base_float**power_float
    except OverflowError:
        raise MathError("числовое переполнение")
    if math.isnan(outcome) or math.isinf(outcome):
        raise MathError("числовое переполнение")
    return outcome


def _invoke_builtin(func_name: str, params: list[int | float]) -> float:
    if func_name == "log":
        if len(params) not in (1, 2):
            raise MathError("функция log принимает 1 или 2 аргумента")
        arg_x = _as_safe_float(params[0])
        if arg_x <= 0:
            raise MathError("логарифм определён только для положительных чисел")
        if len(params) == 1:
            return math.log10(arg_x)
        log_base = _as_safe_float(params[1])
        if log_base <= 0 or log_base == 1:
            raise MathError(
                "основание логарифма должно быть положительным и не равным 1"
            )
        return math.log(arg_x, log_base)

    if len(params) != 1:
        raise MathError(f"функция {func_name} принимает ровно 1 аргумент")
    arg_x = _as_safe_float(params[0])

    if func_name == "sqrt":
        if arg_x < 0:
            raise MathError("корень из отрицательного числа")
        return math.sqrt(arg_x)
    if func_name == "ln":
        if arg_x <= 0:
            raise MathError("логарифм определён только для положительных чисел")
        return math.log(arg_x)
    if func_name == "abs":
        return abs(params[0])
    if func_name == "sin":
        trig_val = math.sin(arg_x)
        return 0.0 if abs(trig_val) < 1e-12 else trig_val
    if func_name == "cos":
        trig_val = math.cos(arg_x)
        return 0.0 if abs(trig_val) < 1e-12 else trig_val
    if func_name == "tan":
        cos_val = math.cos(arg_x)
        if abs(cos_val) < 1e-12:
            raise MathError("тангенс не определён")
        trig_val = math.tan(arg_x)
        return 0.0 if abs(trig_val) < 1e-12 else trig_val
    if func_name == "exp":
        try:
            exp_val = math.exp(arg_x)
        except OverflowError:
            raise MathError("числовое переполнение в exp")
        if math.isinf(exp_val):
            raise MathError("числовое переполнение в exp")
        return exp_val

    raise MathError(f"неизвестная функция: {func_name}")


class _MathEvaluator:
    def __init__(self, lexemes: list[tuple[str, str]], scope: dict[str, int | float]):
        self.lexemes = lexemes
        self.cursor = 0
        self.scope = scope

    def current_token(self) -> tuple[str, str] | None:
        return self.lexemes[self.cursor] if self.cursor < len(self.lexemes) else None

    def next_token(self) -> tuple[str, str]:
        item = self.lexemes[self.cursor]
        self.cursor += 1
        return item

    def run(self) -> int | float:
        if not self.lexemes:
            raise MathError("пустое выражение")
        result = self.eval_addition()
        if self.current_token() is not None:
            raise MathError(f"лишний токен: {self.current_token()[1]}")
        return result

    def eval_addition(self) -> int | float:
        lhs = self.eval_multiplication()
        while (item := self.current_token()) in (("OP", "+"), ("OP", "-")):
            arith_op = self.next_token()[1]
            rhs = self.eval_multiplication()
            try:
                lhs = lhs + rhs if arith_op == "+" else lhs - rhs
            except OverflowError:
                raise MathError("числовое переполнение")
            if isinstance(lhs, int) and abs(lhs) >= INT_BOUND:
                raise MathError("слишком большое число")
            if isinstance(lhs, float) and (math.isinf(lhs) or math.isnan(lhs)):
                raise MathError("числовое переполнение")
        return lhs

    def eval_multiplication(self) -> int | float:
        lhs = self.eval_signed()
        while (item := self.current_token()) in (("OP", "*"), ("OP", "/")):
            arith_op = self.next_token()[1]
            rhs = self.eval_signed()
            if arith_op == "*":
                try:
                    lhs = lhs * rhs
                except OverflowError:
                    raise MathError("числовое переполнение")
                if isinstance(lhs, int) and abs(lhs) >= INT_BOUND:
                    raise MathError("слишком большое число")
                if isinstance(lhs, float) and (math.isinf(lhs) or math.isnan(lhs)):
                    raise MathError("числовое переполнение")
            else:
                if rhs == 0:
                    raise MathError("деление на ноль")
                lhs = _as_safe_float(lhs) / _as_safe_float(rhs)
                if math.isinf(lhs) or math.isnan(lhs):
                    raise MathError("числовое переполнение")
        return lhs

    def eval_signed(self) -> int | float:
        item = self.current_token()
        if item == ("OP", "+"):
            self.next_token()
            return +self.eval_signed()
        if item == ("OP", "-"):
            self.next_token()
            return -self.eval_signed()
        return self.eval_exponent()

    def eval_exponent(self) -> int | float:
        base_val = self.eval_primary()
        if self.current_token() == ("OP", "^"):
            self.next_token()
            power_val = self.eval_signed()
            return _compute_exponentiation(base_val, power_val)
        return base_val

    def eval_primary(self) -> int | float:
        item = self.current_token()
        if item is None:
            raise MathError("неожиданный конец выражения")

        kind, lexeme = item
        if kind == "NUM":
            self.next_token()
            if "." not in lexeme and "e" not in lexeme.lower():
                int_val = int(lexeme)
                if abs(int_val) >= INT_BOUND:
                    raise MathError("слишком большое число")
                return int_val
            float_val = float(lexeme)
            if math.isinf(float_val):
                raise MathError("числовое переполнение")
            return float_val

        if kind == "ID":
            self.next_token()
            if self.current_token() == ("OP", "("):
                if lexeme not in BUILTIN_FUNCS:
                    raise MathError(f"неизвестная функция: {lexeme}")
                self.next_token()
                params = []
                if self.current_token() == ("OP", ")"):
                    raise MathError(f"функция {lexeme} вызвана без аргументов")
                params.append(self.eval_addition())
                while self.current_token() == ("OP", ","):
                    self.next_token()
                    params.append(self.eval_addition())
                if self.current_token() != ("OP", ")"):
                    raise MathError("ожидалась закрывающая скобка ')'")
                self.next_token()
                return _invoke_builtin(lexeme, params)

            if lexeme in self.scope:
                return self.scope[lexeme]
            if lexeme in MATH_CONSTANTS:
                return MATH_CONSTANTS[lexeme]
            raise MathError(f"неизвестная переменная: {lexeme}")

        if item == ("OP", "("):
            self.next_token()
            result = self.eval_addition()
            if self.current_token() != ("OP", ")"):
                raise MathError("ожидалась закрывающая скобка ')'")
            self.next_token()
            return result

        raise MathError(f"неожиданный токен: {lexeme}")


def compute_math_number(
    source: str, extra_scope: dict[str, int | float] | None = None
) -> int | float:
    formula_str, where_scope = extract_where_bindings(source)
    scope = dict(extra_scope) if extra_scope else {}
    scope.update(where_scope)
    lexemes = lex_math_expression(formula_str)
    return _MathEvaluator(lexemes, scope).run()


def compute_math_expression(source: str, digits: int = 10) -> str:
    result = compute_math_number(source)
    return format_result(result, digits=digits)
