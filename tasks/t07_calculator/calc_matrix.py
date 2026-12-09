import re
from fractions import Fraction

LIMIT = 10 ** 1000
NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def makenumber(text):
    if NUMBER.fullmatch(text) is None:
        raise ValueError("«" + text + "» - не число")
    if "." in text or "e" in text or "E" in text:
        x = float(text)
        if x == float("inf") or x == float("-inf"):
            raise ValueError("число слишком большое")
        return x
    if len(text) > 1100:
        raise ValueError("число слишком большое")
    return int(text)


def parsematrix(text):
    # text - ровно одна матрица вида [[1, 2], [3, 4]]
    if len(text) < 2 or text[0] != "[" or text[-1] != "]":
        raise ValueError("матрица должна иметь вид [[1, 2], [3, 4]]")
    inner = text[1:-1].strip()
    rows = []
    i = 0
    while True:
        while i < len(inner) and inner[i].isspace():
            i += 1
        if i >= len(inner) or inner[i] != "[":
            raise ValueError("матрица должна иметь вид [[1, 2], [3, 4]]")
        end = inner.find("]", i)
        if end == -1 or "[" in inner[i + 1:end]:
            raise ValueError("матрица должна иметь вид [[1, 2], [3, 4]]")
        row = []
        for cell in inner[i + 1:end].split(","):
            row.append(makenumber(cell.strip()))
        rows.append(row)
        i = end + 1
        while i < len(inner) and inner[i].isspace():
            i += 1
        if i >= len(inner):
            break
        if inner[i] != ",":
            raise ValueError("между строками матрицы нужна запятая")
        i += 1
    for row in rows:
        if len(row) != len(rows[0]):
            raise ValueError("строки матрицы имеют разную длину")
    return rows


def readoperand(text, i):
    # возвращает (матрица или число, позиция после операнда)
    while i < len(text) and text[i].isspace():
        i += 1
    if i >= len(text):
        raise ValueError("не хватает операнда")
    if text[i] == "[":
        depth = 0
        j = i
        while j < len(text):
            if text[j] == "[":
                depth += 1
            elif text[j] == "]":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if j >= len(text):
            raise ValueError("не закрыта скобка матрицы")
        return parsematrix(text[i:j + 1]), j + 1
    m = NUMBER.match(text, i)
    if m is None:
        raise ValueError("ожидалась матрица или число")
    return makenumber(m.group(0)), m.end()


def size(rows):
    return str(len(rows)) + "×" + str(len(rows[0]))


def determinant(rows):
    n = len(rows)
    if len(rows[0]) != n:
        raise ValueError("определитель есть только у квадратной матрицы (сейчас " + size(rows) + ")")
    allint = True
    a = []
    for row in rows:
        line = []
        for x in row:
            if type(x) is int:
                line.append(Fraction(x))
            else:
                allint = False
                line.append(Fraction(repr(x)))
        a.append(line)
    det = Fraction(1)
    for col in range(n):
        pivot = -1
        for r in range(col, n):
            if a[r][col] != 0:
                pivot = r
                break
        if pivot == -1:
            det = Fraction(0)
            break
        if pivot != col:
            a[pivot], a[col] = a[col], a[pivot]
            det = -det
        det *= a[col][col]
        for r in range(col + 1, n):
            k = a[r][col] / a[col][col]
            for c in range(col, n):
                a[r][c] -= k * a[col][c]
    if allint:
        return int(det)
    return float(det)


def checkcells(rows):
    for row in rows:
        for x in row:
            if type(x) is float and (x == float("inf") or x == float("-inf") or x != x):
                raise ValueError("результат слишком велик")
            if type(x) is int and abs(x) >= LIMIT:
                raise ValueError("число слишком большое")
    return rows


def evaluate(text):
    # возвращает ("matrix", строки) или ("number", число)
    s = text.strip()
    m = re.match(r"(det|transpose|t)(?=[\s\[])", s, re.IGNORECASE)
    if m:
        word = m.group(1).lower()
        first, i = readoperand(s, m.end())
        if s[i:].strip() != "" or type(first) is not list:
            raise ValueError("после " + word + " должна идти одна матрица")
        if word == "det":
            return "number", determinant(first)
        result = []
        for c in range(len(first[0])):
            result.append([first[r][c] for r in range(len(first))])
        return "matrix", result
    first, i = readoperand(s, 0)
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s):
        if type(first) is list:
            return "matrix", first
        raise ValueError("ожидалась матрица")
    op = s[i]
    if op not in "+-*":
        raise ValueError("допустимые операции над матрицами: + - *")
    second, j = readoperand(s, i + 1)
    if s[j:].strip() != "":
        raise ValueError("лишние символы в команде matrix")
    a = first
    b = second
    if type(a) is not list and type(b) is not list:
        raise ValueError("в команде matrix нужна хотя бы одна матрица")
    if op == "*":
        if type(a) is not list:
            return "matrix", checkcells([[a * x for x in row] for row in b])
        if type(b) is not list:
            return "matrix", checkcells([[x * b for x in row] for row in a])
        if len(a[0]) != len(b):
            raise ValueError("несовместимые размеры матриц (" + size(a) + " и " + size(b) + ")")
        result = []
        for r in range(len(a)):
            line = []
            for c in range(len(b[0])):
                total = 0
                for k in range(len(b)):
                    total += a[r][k] * b[k][c]
                line.append(total)
            result.append(line)
        return "matrix", checkcells(result)
    if type(a) is not list or type(b) is not list:
        raise ValueError("складывать и вычитать можно только две матрицы")
    if len(a) != len(b) or len(a[0]) != len(b[0]):
        raise ValueError("несовместимые размеры матриц (" + size(a) + " и " + size(b) + ")")
    result = []
    for r in range(len(a)):
        line = []
        for c in range(len(a[0])):
            if op == "+":
                line.append(a[r][c] + b[r][c])
            else:
                line.append(a[r][c] - b[r][c])
        result.append(line)
    return "matrix", checkcells(result)
