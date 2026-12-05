"""Логический калькулятор: AND, OR, NOT, true/false, сравнения.

Арифметика внутри сравнений (+ - * / ^, функции, константы) передаётся извне параметром
`toolkit` (его атрибуты: parse_number, add, sub, mul, div, power, neg, pos, FUNCTIONS, CONSTANTS),
поэтому модуль не импортирует другие модули калькулятора.
"""
import re


class LogicError(Exception):
    """Ошибка разбора или вычисления логического выражения."""


_HINT = re.compile(r"(?<!\w)(?:and|or|not|true|false)(?!\w)|[<>]|==|!=", re.IGNORECASE)
_TOKEN = re.compile(
    r"\s*(?:(?P<num>[0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[^\W\d]\w*)"
    r"|(?P<op>\*\*|<=|>=|==|!=|[-+*/^(),<>]))")
_COMPARE = {
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
}


def is_logical(text):
    """Есть ли в выражении AND/OR/NOT/true/false или сравнение."""
    return bool(_HINT.search(text))


def _tokenize(text):
    tokens, pos = [], 0
    while True:
        match = _TOKEN.match(text, pos)
        if not match:
            rest = text[pos:].strip()
            if rest:
                raise LogicError(f"недопустимый символ «{rest[0]}»")
            return tokens
        pos = match.end()
        kind = match.lastgroup
        value = match.group(kind)
        tokens.append((kind, "^" if value == "**" else value))


def _boolean(value, word):
    if not isinstance(value, bool):
        raise LogicError(f"{word} требует логических значений (true/false или сравнение)")
    return value


class _Parser:
    def __init__(self, tokens, variables, toolkit):
        self.tokens, self.pos, self.variables, self.kit = tokens, 0, variables, toolkit

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        if token is None:
            raise LogicError("выражение оборвано: ожидалось значение")
        self.pos += 1
        return token

    def at_word(self, word):
        token = self.peek()
        return token is not None and token[0] == "name" and token[1].lower() == word

    def expect(self, op):
        if self.peek() != ("op", op):
            raise LogicError(f"ожидалась «{op}»")
        self.pos += 1

    def or_expr(self):
        left = self.and_expr()
        while self.at_word("or"):
            self.take()
            right = self.and_expr()
            left = _boolean(left, "OR") | _boolean(right, "OR")
        return left

    def and_expr(self):
        left = self.not_expr()
        while self.at_word("and"):
            self.take()
            right = self.not_expr()
            left = _boolean(left, "AND") & _boolean(right, "AND")
        return left

    def not_expr(self):
        if self.at_word("not"):
            self.take()
            return not _boolean(self.not_expr(), "NOT")
        return self.comparison()

    def comparison(self):
        left = self.sum()
        token = self.peek()
        if token is not None and token[0] == "op" and token[1] in _COMPARE:
            self.take()
            right = self.sum()
            return self.compare(token[1], left, right)
        return left

    @staticmethod
    def compare(op, a, b):
        if isinstance(a, bool) or isinstance(b, bool):
            if not (isinstance(a, bool) and isinstance(b, bool)):
                raise LogicError("логическое значение нельзя сравнивать с числом")
            if op not in ("==", "!="):
                raise LogicError("true и false сравниваются только через == и !=")
        return _COMPARE[op](a, b)

    def sum(self):
        left = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            right = self.term()
            left = self.kit.add(left, right) if op == "+" else self.kit.sub(left, right)
        return left

    def term(self):
        left = self.unary()
        while self.peek() in (("op", "*"), ("op", "/")):
            op = self.take()[1]
            right = self.unary()
            left = self.kit.mul(left, right) if op == "*" else self.kit.div(left, right)
        return left

    def unary(self):
        if self.peek() == ("op", "-"):
            self.take()
            return self.kit.neg(self.unary())
        if self.peek() == ("op", "+"):
            self.take()
            return self.kit.pos(self.unary())
        return self.power()

    def power(self):
        base = self.primary()
        if self.peek() == ("op", "^"):
            self.take()
            return self.kit.power(base, self.unary())
        return base

    def primary(self):
        kind, value = self.take()
        if kind == "num":
            return self.kit.parse_number(value)
        if kind == "name":
            word = value.lower()
            if word in ("true", "false"):
                return word == "true"
            if word in ("and", "or", "not"):
                raise LogicError(f"неожиданное слово {value.upper()}")
            if self.peek() == ("op", "("):
                if value not in self.kit.FUNCTIONS:
                    raise LogicError(f"неизвестная функция «{value}»")
                self.take()
                args = []
                if self.peek() == ("op", ")"):
                    self.take()
                else:
                    while True:
                        args.append(self.or_expr())
                        token = self.take()
                        if token == ("op", ")"):
                            break
                        if token != ("op", ","):
                            raise LogicError("ожидалась «,» или «)»")
                return self.kit.FUNCTIONS[value](args)
            if value in self.variables:
                return self.variables[value]
            if value in self.kit.CONSTANTS:
                return self.kit.CONSTANTS[value]
            raise LogicError(f"не задано значение переменной «{value}» (значения задаются после «где»)")
        if value == "(":
            inner = self.or_expr()
            self.expect(")")
            return inner
        raise LogicError(f"неожиданный элемент «{value}»")


def evaluate(text, variables, toolkit):
    """Значение логического выражения: True или False."""
    tokens = _tokenize(text)
    if not tokens:
        raise LogicError("пустое выражение")
    parser = _Parser(tokens, variables, toolkit)
    try:
        value = parser.or_expr()
    except RecursionError:
        raise LogicError("слишком глубокая вложенность скобок") from None
    if parser.pos != len(tokens):
        raise LogicError(f"неожиданный элемент «{tokens[parser.pos][1]}»")
    if not isinstance(value, bool):
        raise LogicError("результат выражения не логический (нужны сравнение или true/false)")
    return value
