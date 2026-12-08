from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MAX_INT_ABS = 10**1000
SCALAR_RE = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$"
)


class CalcMatrixError(Exception):
    pass


MatrixData = list[list[int | float]]


def _check_num(val: int | float) -> int | float:
    if isinstance(val, int):
        if abs(val) >= MAX_INT_ABS:
            raise CalcMatrixError("переполнение целого числа в матрице")
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            raise CalcMatrixError("переполнение вещественного числа в матрице")
        return val
    raise CalcMatrixError("некорректное число в матрице")


def _parse_num_token(raw: str) -> int | float:
    s = raw.strip()
    if not SCALAR_RE.match(s):
        raise CalcMatrixError(f"некорректный элемент матрицы '{raw}'")
    if "." not in s and "e" not in s and "E" not in s:
        return _check_num(int(s))
    try:
        return _check_num(float(s))
    except ValueError as exc:
        raise CalcMatrixError(f"некорректный элемент '{raw}'") from exc


def parse_matrix_literal(raw_text: str) -> tuple[MatrixData, int]:
    text = raw_text.strip()
    if not text.startswith("["):
        raise CalcMatrixError("матрица должна начинаться с '['")

    depth = 0
    end_pos = -1
    for idx, ch in enumerate(text):
        if ch == "[":
            depth += 1
            if depth > 2:
                raise CalcMatrixError("вложенность скобок матрицы не должна превышать 2")
        elif ch == "]":
            depth -= 1
            if depth < 0:
                raise CalcMatrixError("лишняя закрывающая скобка ']' в матрице")
            if depth == 0:
                end_pos = idx
                break

    if end_pos == -1:
        raise CalcMatrixError("не закрыта скобка '[' в матрице")

    inner = text[1:end_pos].strip()
    if not inner:
        raise CalcMatrixError("пустая матрица не допускается")

    rows: MatrixData = []
    pos = 0
    length = len(inner)

    while pos < length:
        while pos < length and inner[pos].isspace():
            pos += 1
        if pos >= length:
            break
        if inner[pos] != "[":
            raise CalcMatrixError("ожидалась строка матрицы в квадратных скобках [...]")

        close_row = inner.find("]", pos + 1)
        if close_row == -1:
            raise CalcMatrixError("не закрыта строка матрицы ']'")

        row_content = inner[pos + 1 : close_row].strip()
        if not row_content:
            raise CalcMatrixError("пустая строка в матрице")

        raw_items = row_content.split(",")
        row_vals: list[int | float] = []
        for item in raw_items:
            t_item = item.strip()
            if not t_item:
                raise CalcMatrixError("пустой элемент в строке матрицы")
            row_vals.append(_parse_num_token(t_item))

        rows.append(row_vals)
        pos = close_row + 1

        while pos < length and inner[pos].isspace():
            pos += 1
        if pos < length:
            if inner[pos] != ",":
                raise CalcMatrixError("ожидалась запятая между строками матрицы")
            pos += 1
            while pos < length and inner[pos].isspace():
                pos += 1
            if pos >= length:
                raise CalcMatrixError("лишняя запятая после последней строки матрицы")

    if not rows:
        raise CalcMatrixError("пустая матрица")

    expected_cols = len(next(iter(rows)))
    for row in rows:
        if len(row) != expected_cols:
            raise CalcMatrixError("строки матрицы имеют разную длину")

    return rows, end_pos + 1


def matrix_shape(m: MatrixData) -> tuple[int, int]:
    r_cnt = len(m)
    c_cnt = len(next(iter(m))) if r_cnt > 0 else 0
    return r_cnt, c_cnt


def format_matrix_element(val: int | float, precision: int = 10) -> str:
    if isinstance(val, int):
        return str(val)
    if val == 0.0:
        return "0.0"

    try:
        d_val = Decimal(str(val))
    except InvalidOperation:
        d_val = Decimal.from_float(val)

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


def format_matrix_multiline(m: MatrixData, precision: int = 10) -> str:
    formatted_rows = [
        "[" + ", ".join(format_matrix_element(x, precision) for x in row) + "]"
        for row in m
    ]
    if len(formatted_rows) == 1:
        return f"[{next(iter(formatted_rows))}]"

    iter_r = iter(formatted_rows)
    first_row = next(iter_r)
    rest_rows = list(iter_r)
    lines = [f"[{first_row},"]
    for idx, r_str in enumerate(rest_rows):
        suffix = "]" if idx == len(rest_rows) - 1 else ","
        lines.append(f"   {r_str}{suffix}")
    return "\n".join(lines)


def format_matrix_singleline(m: MatrixData, precision: int = 10) -> str:
    formatted_rows = [
        "[" + ", ".join(format_matrix_element(x, precision) for x in row) + "]"
        for row in m
    ]
    return "[" + ", ".join(formatted_rows) + "]"
def _add_sub_matrices(a: MatrixData, b: MatrixData, sign: int) -> MatrixData:
    ra, ca = matrix_shape(a)
    rb, cb = matrix_shape(b)
    if (ra, ca) != (rb, cb):
        raise CalcMatrixError(
            f"несовместимые размеры матриц ({ra}×{ca} и {rb}×{cb})"
        )
    res: MatrixData = []
    for row_a, row_b in zip(a, b):
        new_row: list[int | float] = []
        for va, vb in zip(row_a, row_b):
            val = va + vb if sign > 0 else va - vb
            new_row.append(_check_num(val))
        res.append(new_row)
    return res


def _mul_matrices(a: MatrixData, b: MatrixData) -> MatrixData:
    ra, ca = matrix_shape(a)
    rb, cb = matrix_shape(b)
    if ca != rb:
        raise CalcMatrixError(
            f"несовместимые размеры матриц ({ra}×{ca} и {rb}×{cb})"
        )
    b_cols = list(zip(*b))
    res: MatrixData = []
    for row_a in a:
        new_row: list[int | float] = []
        for col_b in b_cols:
            acc: int | float = 0
            for va, vb in zip(row_a, col_b):
                acc = _check_num(acc + _check_num(va * vb))
            new_row.append(acc)
        res.append(new_row)
    return res


def _scale_matrix(m: MatrixData, scalar: int | float) -> MatrixData:
    res: MatrixData = []
    for row in m:
        new_row: list[int | float] = []
        for val in row:
            new_row.append(_check_num(val * scalar))
        res.append(new_row)
    return res


def _transpose_matrix(m: MatrixData) -> MatrixData:
    return [list(col) for col in zip(*m)]


def _det_exact_int(m: list[list[int]]) -> int:
    n = len(m)
    if n == 1:
        return next(iter(next(iter(m))))
    a = [list(row) for row in m]
    sign = 1
    prev_pivot = 1
    for k in range(n - 1):
        pivot_row = -1
        for i in range(k, n):
            if a[i][k] != 0:
                pivot_row = i
                break
        if pivot_row == -1:
            return 0
        if pivot_row != k:
            a[k], a[pivot_row] = a[pivot_row], a[k]
            sign = -sign
        pivot = a[k][k]
        for i in range(k + 1, n):
            for j in range(k + 1, n):
                num = a[i][j] * pivot - a[i][k] * a[k][j]
                a[i][j] = num // prev_pivot
        prev_pivot = pivot
    det_val = sign * a[n - 1][n - 1]
    _check_num(det_val)
    return det_val


def _determinant_matrix(m: MatrixData) -> int | float:
    r_cnt, c_cnt = matrix_shape(m)
    if r_cnt != c_cnt:
        raise CalcMatrixError(
            f"определитель определён только для квадратной матрицы ({r_cnt}×{c_cnt})"
        )
    if all(isinstance(x, int) for row in m for x in row):
        int_m = [[int(x) for x in row] for row in m]
        return _det_exact_int(int_m)

    n = r_cnt
    a = [[float(x) for x in row] for row in m]
    det = 1.0
    for k in range(n):
        pivot_row = k
        max_abs = abs(a[k][k])
        for i in range(k + 1, n):
            if abs(a[i][k]) > max_abs:
                max_abs = abs(a[i][k])
                pivot_row = i
        if max_abs < 1e-15:
            return 0.0
        if pivot_row != k:
            a[k], a[pivot_row] = a[pivot_row], a[k]
            det = -det
        pivot = a[k][k]
        det *= pivot
        for i in range(k + 1, n):
            factor = a[i][k] / pivot
            for j in range(k + 1, n):
                a[i][j] -= factor * a[k][j]
    return _check_num(det)


def evaluate_matrix(line: str, precision: int = 10) -> tuple[str, str]:
    stripped = line.strip()
    m_head = re.match(r"^matrix\b(.*)$", stripped, re.IGNORECASE | re.DOTALL)
    if not m_head:
        raise CalcMatrixError("команда должна начинаться с 'matrix'")
    body = m_head.group(1).strip()
    if not body:
        raise CalcMatrixError("не указано матричное выражение")

    m_unary = re.match(r"^(det|transpose|t)\b(.*)$", body, re.IGNORECASE | re.DOTALL)
    if m_unary:
        op_name = m_unary.group(1).lower()
        rest = m_unary.group(2).strip()
        mat, used = parse_matrix_literal(rest)
        if rest[used:].strip():
            raise CalcMatrixError("лишние символы после матрицы")
        if op_name == "det":
            det_val = _determinant_matrix(mat)
            s_val = format_matrix_element(det_val, precision)
            return s_val, s_val
        t_mat = _transpose_matrix(mat)
        return (
            format_matrix_multiline(t_mat, precision),
            format_matrix_singleline(t_mat, precision),
        )

    if body.startswith("["):
        mat_a, used_a = parse_matrix_literal(body)
        after_a = body[used_a:].strip()
        if not after_a:
            return (
                format_matrix_multiline(mat_a, precision),
                format_matrix_singleline(mat_a, precision),
            )
        op_ch = next(iter(after_a))
        if op_ch not in ("+", "-", "*"):
            raise CalcMatrixError(f"неизвестная матричная операция '{op_ch}'")
        right_str = after_a[1:].strip()
        if not right_str:
            raise CalcMatrixError("отсутствует второй операнд после оператора")

        if right_str.startswith("["):
            mat_b, used_b = parse_matrix_literal(right_str)
            if right_str[used_b:].strip():
                raise CalcMatrixError("лишние символы после второй матрицы")
            if op_ch == "+":
                res_m = _add_sub_matrices(mat_a, mat_b, 1)
            elif op_ch == "-":
                res_m = _add_sub_matrices(mat_a, mat_b, -1)
            else:
                res_m = _mul_matrices(mat_a, mat_b)
            return (
                format_matrix_multiline(res_m, precision),
                format_matrix_singleline(res_m, precision),
            )

        if op_ch != "*":
            raise CalcMatrixError("складывать и вычитать можно только две матрицы")
        scalar = _parse_num_token(right_str)
        res_m = _scale_matrix(mat_a, scalar)
        return (
            format_matrix_multiline(res_m, precision),
            format_matrix_singleline(res_m, precision),
        )

    mul_pos = body.find("*")
    if mul_pos == -1:
        raise CalcMatrixError("некорректное матричное выражение")
    left_scalar_str = body[:mul_pos].strip()
    right_mat_str = body[mul_pos + 1 :].strip()
    scalar = _parse_num_token(left_scalar_str)
    mat_b, used_b = parse_matrix_literal(right_mat_str)
    if right_mat_str[used_b:].strip():
        raise CalcMatrixError("лишние символы после матрицы")
    res_m = _scale_matrix(mat_b, scalar)
    return (
        format_matrix_multiline(res_m, precision),
        format_matrix_singleline(res_m, precision),
    )
