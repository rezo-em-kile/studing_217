from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction
import math
import re

MatCell = tuple[Fraction, bool]

def format_mat_num(cell: MatCell, precision: int) -> str:
    val, is_float = cell
    if not is_float and val.denominator == 1:
        return str(val.numerator)
    with localcontext() as ctx:
        ctx.prec = 80
        d = Decimal(val.numerator) / Decimal(val.denominator)
        q = Decimal(10) ** (-precision) if precision > 0 else Decimal("1")
        rounded = d.quantize(q, rounding=ROUND_HALF_UP)
        s = format(rounded, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        if "." not in s:
            s += ".0"
        return "0.0" if s in ("-0.0", "-0") else s

def parse_scalar(token: str) -> MatCell:
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token):
        raise ValueError(f"некорректное число: {token!r}")
    f_val = float(token)
    if not math.isfinite(f_val) or abs(f_val) >= 1e300:
        raise ValueError(f"недопустимое числовое значение: {token!r}")
    is_float = ("." in token) or ("e" in token.lower())
    return Fraction(Decimal(token)), is_float

def parse_matrix(text: str) -> list[list[MatCell]]:
    s = text.strip()
    if not (s.startswith("[") and s.endswith("]")):
        raise ValueError("матрица должна быть заключена в квадратные скобки")
    inner = s[1:-1].strip()
    if not inner:
        raise ValueError("пустая матрица")
    rows = []
    i = 0
    n = len(inner)
    while i < n:
        while i < n and inner[i].isspace():
            i += 1
        if i >= n or inner[i] != "[":
            raise ValueError("некорректная структура строк матрицы")
        end = inner.find("]", i)
        if end == -1:
            raise ValueError("незакрытая строка матрицы")
        row_str = inner[i + 1:end].strip()
        if not row_str:
            raise ValueError("пустая строка матрицы")
        row = []
        for p in row_str.split(","):
            p = p.strip()
            if not p:
                raise ValueError("лишняя запятая в строке матрицы")
            row.append(parse_scalar(p))
        rows.append(row)
        i = end + 1
        while i < n and inner[i].isspace():
            i += 1
        if i < n:
            if inner[i] != ",":
                raise ValueError("ожидалась запятая между строками матрицы")
            i += 1
            if i >= n or not inner[i:].strip():
                raise ValueError("лишняя запятая после последней строки матрицы")
    cols = len(rows[0])
    if any(len(r) != cols for r in rows):
        raise ValueError("строки матрицы имеют разную длину")
    return rows

def format_matrix(mat: list[list[MatCell]], precision: int) -> str:
    formatted_rows = [
        "[" + ", ".join(format_mat_num(x, precision) for x in row) + "]"
        for row in mat
    ]
    return "[" + ",\n   ".join(formatted_rows) + "]"

def determinant(mat: list[list[MatCell]]) -> MatCell:
    n = len(mat)
    if n != len(mat[0]):
        raise ValueError(f"определитель определён только для квадратной матрицы ({n}×{len(mat[0])})")
    any_float = any(cell[1] for row in mat for cell in row)
    a = [[cell[0] for cell in row] for row in mat]
    sign = 1
    for col in range(n):
        pivot = None
        for r in range(col, n):
            if a[r][col] != 0:
                pivot = r
                break
        if pivot is None:
            return Fraction(0), any_float
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
            sign = -sign
        for r in range(col + 1, n):
            if a[r][col] != 0:
                factor = a[r][col] / a[col][col]
                for c in range(col, n):
                    a[r][c] -= factor * a[col][c]
    det = Fraction(sign)
    for i in range(n):
        det *= a[i][i]
    return det, any_float

def eval_matrix(raw_args: str, precision: int) -> str:
    s = raw_args.strip()
    if not s:
        raise ValueError("пустая команда matrix")
    low = s.lower()
    if low.startswith("det ") or low == "det":
        rest = s[3:].strip()
        if not rest:
            raise ValueError("не указана матрица для det")
        return format_mat_num(determinant(parse_matrix(rest)), precision)
    if low.startswith("transpose ") or low == "transpose" or low.startswith("t ") or low == "t":
        rest = s[9:].strip() if low.startswith("transpose") else s[1:].strip()
        if not rest:
            raise ValueError("не указана матрица для транспонирования")
        mat = parse_matrix(rest)
        transposed = [[mat[r][c] for r in range(len(mat))] for c in range(len(mat[0]))]
        return format_matrix(transposed, precision)

    if "[" not in s:
        raise ValueError("в команде matrix отсутствует матрица")

    if s.startswith("["):
        depth = 0
        end1 = -1
        for idx, ch in enumerate(s):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end1 = idx
                    break
        if end1 == -1:
            raise ValueError("незакрытая скобка матрицы")
        mat1 = parse_matrix(s[:end1 + 1])
        rest = s[end1 + 1:].strip()
        if not rest:
            return format_matrix(mat1, precision)
        op = rest[0]
        right_str = rest[1:].strip()
        if op not in ("+", "-", "*") or not right_str:
            raise ValueError("некорректная операция над матрицей")
        if right_str.startswith("["):
            mat2 = parse_matrix(right_str)
            r1, c1, r2, c2 = len(mat1), len(mat1[0]), len(mat2), len(mat2[0])
            if op in ("+", "-"):
                if (r1, c1) != (r2, c2):
                    raise ValueError(f"несовместимые размеры матриц ({r1}×{c1} и {r2}×{c2})")
                res = []
                for i in range(r1):
                    row = []
                    for j in range(c1):
                        v1, f1 = mat1[i][j]
                        v2, f2 = mat2[i][j]
                        row.append((v1 + v2 if op == "+" else v1 - v2, f1 or f2))
                    res.append(row)
                return format_matrix(res, precision)
            if c1 != r2:
                raise ValueError(f"несовместимые размеры матриц ({r1}×{c1} и {r2}×{c2})")
            res = []
            for i in range(r1):
                row = []
                for j in range(c2):
                    total = Fraction(0)
                    fl = False
                    for k in range(c1):
                        v1, f1 = mat1[i][k]
                        v2, f2 = mat2[k][j]
                        total += v1 * v2
                        fl = fl or f1 or f2
                    row.append((total, fl))
                res.append(row)
            return format_matrix(res, precision)
        if op != "*":
            raise ValueError("матрицу можно складывать и вычитать только с матрицей")
        sc_val, sc_fl = parse_scalar(right_str)
        res = [[(v * sc_val, fl or sc_fl) for v, fl in row] for row in mat1]
        return format_matrix(res, precision)

    star = s.find("*")
    if star == -1:
        raise ValueError("некорректное выражение с матрицей")
    sc_val, sc_fl = parse_scalar(s[:star].strip())
    mat2 = parse_matrix(s[star + 1:].strip())
    res = [[(sc_val * v, sc_fl or fl) for v, fl in row] for row in mat2]
    return format_matrix(res, precision)
