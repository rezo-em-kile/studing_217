from __future__ import annotations

import math
import re

MAX_INT_ABS = 10**1000
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NUM_RE = re.compile(r"^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


class CalcLogicError(Exception):
    pass


def _check_num(val: int | float) -> int | float:
    if isinstance(val, bool):
        raise CalcLogicError("ожидалось число, получено логическое значение")
    if isinstance(val, int):
        if abs(val) >= MAX_INT_ABS:
            raise CalcLogicError("переполнение целого числа")
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            raise CalcLogicError("переполнение вещественного числа")
        return val
    raise CalcLogicError("некорректный числовой операнд")


def _split_where(line: str) -> tuple[str, str | None]:
    parts = re.split(r"(?:,\s*|\s+)где(?:\s+|$)", line, flags=re.IGNORECASE)
    if len(parts) == 1:
        if re.match(r"^\s*где(?:\s+|$)", line, flags=re.IGNORECASE):
            raise CalcLogicError("пустое логическое выражение")
        return line.strip(), None
    if len(parts) > 2:
        raise CalcLogicError("повторное ключевое слово 'где'")
    iter_p = iter(parts)
    expr_part = next(iter_p).strip().rstrip(",").strip()
    where_part = next(iter_p).strip()
    if not expr_part:
        raise CalcLogicError("пустое логическое выражение")
    if not where_part:
        raise CalcLogicError("не указаны переменные после 'где'")
    return expr_part, where_part


def _parse_where_env(where_part: str) -> dict[str, int | float | bool]:
    env: dict[str, int | float | bool] = {}
    for item in where_part.split(","):
        part = item.strip()
        if not part or "=" not in part:
            raise CalcLogicError("некорректное присваивание после 'где'")
        eq_parts = part.split("=")
        if len(eq_parts) != 2:
            raise CalcLogicError("некорректное присваивание после 'где'")
        iter_eq = iter(eq_parts)
        var_name = next(iter_eq).strip()
        val_str = next(iter_eq).strip()
        if not IDENT_RE.match(var_name):
            raise CalcLogicError(f"некорректное имя переменной '{var_name}'")
        if var_name.lower() in ("true", "false", "and", "or", "not", "где"):
            raise CalcLogicError(f"недопустимое имя переменной '{var_name}'")
        if not val_str:
            raise CalcLogicError(f"не указано значение переменной '{var_name}'")

        low = val_str.lower()
        if low in ("true", "false"):
            env[var_name] = low == "true"
            continue

        s = val_str
        sign = 1
        if s.startswith("+"):
            s = s[1:].strip()
        elif s.startswith("-"):
            sign = -1
            s = s[1:].strip()
        m = NUM_RE.match(s)
        if not m or m.end() != len(s):
            raise CalcLogicError(f"некорректное значение переменной '{var_name}'")
        if "." not in s and "e" not in s and "E" not in s:
            env[var_name] = _check_num(sign * int(s))
        else:
            try:
                env[var_name] = _check_num(sign * float(s))
            except ValueError as exc:
                raise CalcLogicError(f"некорректное число '{val_str}'") from exc
    return env


def _tokenize_logic(expr: str) -> list[tuple[str, str]]:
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
                raise CalcLogicError("некорректное число")
            num_str = m.group(0)
            after = pos + len(num_str)
            if after < length and (expr[after].isalpha() or expr[after] in ("_", ".")):
                raise CalcLogicError(f"некорректный токен рядом с '{num_str}'")
            tokens.append(("NUM", num_str))
            pos = after
            continue

        if ch.isalpha() or ch == "_":
            start = pos
            while pos < length and (expr[pos].isalnum() or expr[pos] == "_"):
                pos += 1
            word = expr[start:pos]
            low = word.lower()
            if low == "and":
                tokens.append(("AND", "AND"))
            elif low == "or":
                tokens.append(("OR", "OR"))
            elif low == "not":
                tokens.append(("NOT", "NOT"))
            elif low == "true":
                tokens.append(("BOOL", "true"))
            elif low == "false":
                tokens.append(("BOOL", "false"))
            else:
                tokens.append(("ID", word))
            continue

        if pos + 1 < length and expr[pos : pos + 2] in ("<=", ">=", "==", "!="):
            tokens.append(("CMP", expr[pos : pos + 2]))
            pos += 2
            continue

        if ch in ("<", ">"):
            tokens.append(("CMP", ch))
            pos += 1
            continue

        if ch == "*" and pos + 1 < length and expr[pos + 1] == "*":
            tokens.append(("OP", "^"))
            pos += 2
            continue

        if ch in "+-*/^()":
            tokens.append(("OP", ch))
            pos += 1
            continue

        raise CalcLogicError(f"недопустимый символ '{ch}'")

    return tokens
class _LogicParser:
    def __init__(
        self,
        tokens: list[tuple[str, str]],
        env: dict[str, int | float | bool],
    ) -> None:
        self.tokens = tokens
        self.pos = 0
        self.env = env
        self.used_vars: set[str] = set()

    def peek(self) -> tuple[str, str] | None:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def consume(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> bool:
        if not self.tokens:
            raise CalcLogicError("пустое логическое выражение")
        res = self.parse_or()
        if self.peek() is not None:
            raise CalcLogicError("лишние элементы в логическом выражении")
        if not isinstance(res, bool):
            raise CalcLogicError("выражение не является логическим")
        for var_name in self.env:
            if var_name not in self.used_vars:
                raise CalcLogicError(f"лишняя переменная '{var_name}' в условии 'где'")
        return res

    def _require_bool(self, val: int | float | bool) -> bool:
        if not isinstance(val, bool):
            raise CalcLogicError("ожидалось логическое значение (true/false)")
        return val

    def _require_number(self, val: int | float | bool) -> int | float:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise CalcLogicError("ожидалось числовое значение")
        return _check_num(val)

    def parse_or(self) -> int | float | bool:
        left = self.parse_and()
        while self.peek() is not None and next(iter(self.peek() or ())) == "OR":
            self.consume()
            b_left = self._require_bool(left)
            b_right = self._require_bool(self.parse_and())
            left = b_left or b_right
        return left

    def parse_and(self) -> int | float | bool:
        left = self.parse_not()
        while self.peek() is not None and next(iter(self.peek() or ())) == "AND":
            self.consume()
            b_left = self._require_bool(left)
            b_right = self._require_bool(self.parse_not())
            left = b_left and b_right
        return left

    def parse_not(self) -> int | float | bool:
        tok = self.peek()
        if tok is not None and next(iter(tok)) == "NOT":
            self.consume()
            operand = self._require_bool(self.parse_not())
            return not operand
        return self.parse_comparison()

    def parse_comparison(self) -> int | float | bool:
        left = self.parse_add_sub()
        tok = self.peek()
        if tok is not None and next(iter(tok)) == "CMP":
            _, op = self.consume()
            right = self.parse_add_sub()
            if self.peek() is not None and next(iter(self.peek() or ())) == "CMP":
                raise CalcLogicError("цепочки сравнений не поддерживаются")

            if op in ("==", "!="):
                if isinstance(left, bool) != isinstance(right, bool):
                    raise CalcLogicError("нельзя сравнивать число и логическое значение")
                eq = left == right
                return eq if op == "==" else not eq

            n_left = self._require_number(left)
            n_right = self._require_number(right)
            if op == "<":
                return n_left < n_right
            if op == "<=":
                return n_left <= n_right
            if op == ">":
                return n_left > n_right
            if op == ">=":
                return n_left >= n_right
        return left

    def parse_add_sub(self) -> int | float | bool:
        left = self.parse_mul_div()
        while self.peek() in (("OP", "+"), ("OP", "-")):
            _, op = self.consume()
            n_left = self._require_number(left)
            n_right = self._require_number(self.parse_mul_div())
            left = _check_num(n_left + n_right if op == "+" else n_left - n_right)
        return left

    def parse_mul_div(self) -> int | float | bool:
        left = self.parse_unary()
        while self.peek() in (("OP", "*"), ("OP", "/")):
            _, op = self.consume()
            n_left = self._require_number(left)
            n_right = self._require_number(self.parse_unary())
            if op == "*":
                left = _check_num(n_left * n_right)
            else:
                if n_right == 0:
                    raise CalcLogicError("деление на ноль")
                left = _check_num(float(n_left) / float(n_right))
        return left

    def parse_unary(self) -> int | float | bool:
        tok = self.peek()
        if tok == ("OP", "+"):
            self.consume()
            return self._require_number(self.parse_unary())
        if tok == ("OP", "-"):
            self.consume()
            return _check_num(-self._require_number(self.parse_unary()))
        return self.parse_power()

    def parse_power(self) -> int | float | bool:
        base = self.parse_primary()
        if self.peek() == ("OP", "^"):
            self.consume()
            b_num = self._require_number(base)
            e_num = self._require_number(self.parse_unary())
            if b_num == 0 and e_num <= 0:
                raise CalcLogicError("недопустимое возведение 0 в степень")
            try:
                res = b_num ** e_num
            except OverflowError as exc:
                raise CalcLogicError("переполнение при возведении в степень") from exc
            if isinstance(res, complex):
                raise CalcLogicError("комплексный результат не поддерживается")
            return _check_num(res)
        return base

    def parse_primary(self) -> int | float | bool:
        tok = self.peek()
        if tok is None:
            raise CalcLogicError("неожиданный конец выражения")

        kind, text = tok
        if kind == "BOOL":
            self.consume()
            return text == "true"

        if kind == "NUM":
            self.consume()
            if "." not in text and "e" not in text and "E" not in text:
                return _check_num(int(text))
            return _check_num(float(text))

        if kind == "ID":
            self.consume()
            if text not in self.env:
                raise CalcLogicError(f"не задано значение переменной '{text}'")
            self.used_vars.add(text)
            return self.env[text]

        if kind == "OP" and text == "(":
            self.consume()
            val = self.parse_or()
            if self.peek() != ("OP", ")"):
                raise CalcLogicError("ожидалась закрывающая скобка ')'")
            self.consume()
            return val

        raise CalcLogicError(f"неожиданный элемент '{text}'")


def evaluate_logic(line: str) -> str:
    expr_part, where_part = _split_where(line)
    env = _parse_where_env(where_part) if where_part is not None else {}
    tokens = _tokenize_logic(expr_part)
    parser = _LogicParser(tokens, env)
    result = parser.parse()
    return "true" if result else "false"
