"""Матричный калькулятор: сложение, вычитание, умножение, определитель, транспонирование."""
import math
import re
from fractions import Fraction

LIMIT = 10 ** 1000


class MatrixError(Exception):
    """Ошибка разбора или вычисления с матрицами."""


_TOKEN = re.compile(
    r"\s*(?:(?P<num>[0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<word>[^\W\d]\w*)|(?P<op>[-+*/\[\],]))")


def _tokenize(text):
    tokens, pos = [], 0
    while True:
        match = _TOKEN.match(text, pos)
        if not match:
            rest = text[pos:].strip()
            if rest:
                raise MatrixError(f"недопустимый символ «{rest[0]}»")
            return tokens
        pos = match.end()
        tokens.append((match.lastgroup, match.group(match.lastgroup)))


def _number(text):
    if text.isascii() and text.isdigit():
        if len(text.lstrip("0")) > 1000:
            raise MatrixError("число слишком велико")
        return int(text)
    value = float(text)
    if not math.isfinite(value):
        raise MatrixError("число слишком велико")
    return value


def _ok(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            raise MatrixError("результат слишком велик")
    elif abs(value) >= LIMIT:
        raise MatrixError("число слишком велико: по модулю оно должно быть меньше 10^1000")
    return value


class _Reader:
    def __init__(self, tokens):
        self.tokens, self.pos = tokens, 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        if token is None:
            raise MatrixError("выражение оборвано")
        self.pos += 1
        return token

    def end(self):
        return self.pos >= len(self.tokens)

    def expect(self, op):
        if self.take() != ("op", op):
            raise MatrixError(f"в записи матрицы ожидалась «{op}»")

    def signed_number(self):
        sign = 1
        if self.peek() in (("op", "-"), ("op", "+")):
            sign = -1 if self.take()[1] == "-" else 1
        kind, value = self.take()
        if kind != "num":
            raise MatrixError(f"ожидалось число, а не «{value}»")
        number = _number(value)
        return -number if sign < 0 else number

    def matrix(self):
        self.expect("[")
        rows = []
        while True:
            self.expect("[")
            row = [self.signed_number()]
            while True:
                token = self.take()
                if token == ("op", "]"):
                    break
                if token != ("op", ","):
                    raise MatrixError("в строке матрицы ожидалась «,» или «]»")
                row.append(self.signed_number())
            rows.append(row)
            token = self.take()
            if token == ("op", "]"):
                break
            if token != ("op", ","):
                raise MatrixError("между строками матрицы ожидалась «,» или «]»")
        if any(len(row) != len(rows[0]) for row in rows):
            raise MatrixError("строки матрицы имеют разную длину")
        return rows

    def operand(self):
        if self.peek() == ("op", "["):
            return self.matrix()
        return self.signed_number()


def _size(m):
    return f"{len(m)}×{len(m[0])}"


def _mismatch(a, b):
    return MatrixError(f"несовместимые размеры матриц ({_size(a)} и {_size(b)})")


def _determinant(m):
    n = len(m)
    if n != len(m[0]):
        raise MatrixError("определитель определён только для квадратных матриц")
    if all(type(x) is int for row in m for x in row):
        a, sign, prev = [row[:] for row in m], 1, 1
        for k in range(n - 1):
            if a[k][k] == 0:
                for i in range(k + 1, n):
                    if a[i][k] != 0:
                        a[k], a[i] = a[i], a[k]
                        sign = -sign
                        break
                else:
                    return 0
            for i in range(k + 1, n):
                for j in range(k + 1, n):
                    a[i][j] = (a[i][j] * a[k][k] - a[i][k] * a[k][j]) // prev
            prev = a[k][k]
        return _ok(sign * a[n - 1][n - 1])
    a = [[Fraction(repr(x)) if isinstance(x, float) else Fraction(x) for x in row] for row in m]
    det = Fraction(1)
    for k in range(n):
        pivot = next((i for i in range(k, n) if a[i][k] != 0), None)
        if pivot is None:
            return 0.0
        if pivot != k:
            a[k], a[pivot] = a[pivot], a[k]
            det = -det
        det *= a[k][k]
        for i in range(k + 1, n):
            factor = a[i][k] / a[k][k]
            for j in range(k, n):
                a[i][j] -= factor * a[k][j]
    try:
        return _ok(float(det))
    except OverflowError:
        raise MatrixError("результат слишком велик") from None


def run(text):
    """Возвращает ('matrix', строки) или ('number', значение)."""
    reader = _Reader(_tokenize(text))
    if reader.end():
        raise MatrixError("после matrix нужно выражение, например: matrix [[1, 2]] + [[3, 4]]")
    first = reader.peek()
    word = first[1].lower() if first[0] == "word" else None
    if word in ("det", "transpose", "t"):
        reader.take()
        m = reader.matrix()
        if not reader.end():
            raise MatrixError("после матрицы лишние символы")
        if word == "det":
            return "number", _determinant(m)
        return "matrix", [list(col) for col in zip(*m)]
    left = reader.operand()
    if reader.end():
        if isinstance(left, list):
            return "matrix", left
        raise MatrixError("нужна матрица, например [[1, 2], [3, 4]]")
    kind, op = reader.take()
    if kind != "op" or op not in "+-*" or len(op) != 1:
        raise MatrixError(f"неподдерживаемая операция «{op}»: доступны + - * det transpose")
    right = reader.operand()
    if not reader.end():
        raise MatrixError("поддерживается одна операция над двумя операндами")
    a_is, b_is = isinstance(left, list), isinstance(right, list)
    if op in "+-":
        if not (a_is and b_is):
            raise MatrixError("складывать и вычитать можно только матрицы одного размера")
        if (len(left), len(left[0])) != (len(right), len(right[0])):
            raise _mismatch(left, right)
        sign = 1 if op == "+" else -1
        return "matrix", [[_ok(x + sign * y) for x, y in zip(r1, r2)] for r1, r2 in zip(left, right)]
    if not a_is and not b_is:
        raise MatrixError("для умножения нужна хотя бы одна матрица (числа считаются без matrix)")
    if a_is != b_is:
        m, s = (left, right) if a_is else (right, left)
        return "matrix", [[_ok(x * s) for x in row] for row in m]
    if len(left[0]) != len(right):
        raise _mismatch(left, right)
    return "matrix", [[_ok(sum(left[i][k] * right[k][j] for k in range(len(right)))) for j in range(len(right[0]))]
                      for i in range(len(left))]


def format_matrix(rows, fmt, multiline=True):
    """[[6, 8],\\n   [10, 12]] (под первой строкой) или в одну строку; fmt печатает один элемент."""
    texts = ["[" + ", ".join(fmt(x) for x in row) + "]" for row in rows]
    return "[" + (",\n   " if multiline else ", ").join(texts) + "]"
