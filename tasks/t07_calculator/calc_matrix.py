import math
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext


class MatrixError(Exception):
    pass


NUM_LITERAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def _format_cell(entry: int | float, digits: int = 10) -> str:
    if isinstance(entry, int) and not isinstance(entry, bool):
        return str(entry)
    as_float = float(entry)
    if math.isnan(as_float) or math.isinf(as_float):
        raise MatrixError("числовое переполнение в матрице")
    if as_float == 0.0:
        return "0.0"

    with localcontext() as ctx:
        ctx.prec = 60
        dec_val = Decimal(str(as_float))
        step = Decimal(10) ** (-digits) if digits > 0 else Decimal(1)
        rounded = dec_val.quantize(step, rounding=ROUND_HALF_UP)
        if rounded == 0:
            return "0.0"
        out_str = format(rounded, "f")
        if "." in out_str:
            out_str = out_str.rstrip("0")
            if out_str.endswith("."):
                out_str += "0"
        else:
            out_str += ".0"
        if out_str == "-0.0":
            out_str = "0.0"
        return out_str


def _convert_number(lexeme: str) -> int | float:
    lexeme = lexeme.strip()
    if not NUM_LITERAL_RE.match(lexeme):
        raise MatrixError(f"некорректное число: {lexeme}")
    if "." not in lexeme and "e" not in lexeme.lower():
        return int(lexeme)
    as_float = float(lexeme)
    if math.isnan(as_float) or math.isinf(as_float):
        raise MatrixError("числовое переполнение")
    return as_float


def read_matrix(source: str) -> list[list[int | float]]:
    cleaned = source.strip()
    if not (cleaned.startswith("[[") and cleaned.endswith("]]")):
        raise MatrixError("матрица должна быть в формате [[...], [...]]")

    body = cleaned[1:-1].strip()
    if not body:
        raise MatrixError("пустая матрица")

    grid: list[list[int | float]] = []
    idx = 0
    total_len = len(body)

    while idx < total_len:
        while idx < total_len and body[idx].isspace():
            idx += 1
        if idx >= total_len:
            break
        if body[idx] != "[":
            raise MatrixError("ожидалась '[' в описании строки матрицы")
        close_idx = body.find("]", idx + 1)
        if close_idx == -1:
            raise MatrixError("незакрытая скобка '[' в строке матрицы")

        row_str = body[idx + 1 : close_idx].strip()
        if not row_str:
            raise MatrixError("пустая строка матрицы")

        parts = [part.strip() for part in row_str.split(",")]
        if any(part == "" for part in parts):
            raise MatrixError("пустой элемент в строке матрицы")

        line = [_convert_number(part) for part in parts]
        grid.append(line)

        idx = close_idx + 1
        while idx < total_len and body[idx].isspace():
            idx += 1
        if idx < total_len:
            if body[idx] != ",":
                raise MatrixError("ожидалась ',' между строками матрицы")
            idx += 1
            while idx < total_len and body[idx].isspace():
                idx += 1
            if idx >= total_len:
                raise MatrixError("лишняя запятая после последней строки матрицы")

    if not grid:
        raise MatrixError("пустая матрица")

    width = len(grid[0])
    for line in grid:
        if len(line) != width:
            raise MatrixError("строки матрицы имеют разную длину")

    return grid


def render_matrix(grid: list[list[int | float]], digits: int = 10) -> str:
    rendered_rows = []
    for line in grid:
        cells = [_format_cell(entry, digits=digits) for entry in line]
        rendered_rows.append("[" + ", ".join(cells) + "]")

    if len(rendered_rows) == 1:
        return "[" + rendered_rows[0] + "]"

    output_lines = ["[" + rendered_rows[0] + ","]
    for row_text in rendered_rows[1:-1]:
        output_lines.append("   " + row_text + ",")
    output_lines.append("   " + rendered_rows[-1] + "]")
    return "\n".join(output_lines)


def _extract_binary_op(formula: str) -> tuple[str, str, str] | None:
    nesting = 0
    found_idx = -1
    found_op = ""
    for pos, char in enumerate(formula):
        if char == "[":
            nesting += 1
        elif char == "]":
            nesting -= 1
            if nesting < 0:
                raise MatrixError("несбалансированные скобки в матричном выражении")
        elif nesting == 0 and char in "+-*":
            if char in "+-" and pos == 0:
                continue
            if (
                char in "+-"
                and found_idx != -1
                and found_op == "*"
                and formula[found_idx + 1 : pos].strip() == ""
            ):
                continue
            if found_idx != -1:
                raise MatrixError(
                    "поддерживается только одна матричная операция за раз"
                )
            found_idx = pos
            found_op = char

    if nesting != 0:
        raise MatrixError("несбалансированные скобки в матричном выражении")
    if found_idx == -1:
        return None
    return formula[:found_idx].strip(), found_op, formula[found_idx + 1 :].strip()


def _matrix_add_sub(
    lhs: list[list[int | float]], rhs: list[list[int | float]], add_mode: bool
) -> list[list[int | float]]:
    rows_l, cols_l = len(lhs), len(lhs[0])
    rows_r, cols_r = len(rhs), len(rhs[0])
    if (rows_l, cols_l) != (rows_r, cols_r):
        raise MatrixError(f"несовместимые размеры матриц ({rows_l}×{cols_l} и {rows_r}×{cols_r})")
    result = []
    for r_idx in range(rows_l):
        line = []
        for c_idx in range(cols_l):
            entry = lhs[r_idx][c_idx] + rhs[r_idx][c_idx] if add_mode else lhs[r_idx][c_idx] - rhs[r_idx][c_idx]
            line.append(entry)
        result.append(line)
    return result


def _matrix_multiply(
    lhs: list[list[int | float]], rhs: list[list[int | float]]
) -> list[list[int | float]]:
    rows_l, cols_l = len(lhs), len(lhs[0])
    rows_r, cols_r = len(rhs), len(rhs[0])
    if cols_l != rows_r:
        raise MatrixError(f"несовместимые размеры матриц ({rows_l}×{cols_l} и {rows_r}×{cols_r})")
    result = []
    for r_idx in range(rows_l):
        line = []
        for c_idx in range(cols_r):
            acc: int | float = 0
            for k_idx in range(cols_l):
                acc = acc + lhs[r_idx][k_idx] * rhs[k_idx][c_idx]
            line.append(acc)
        result.append(line)
    return result


def _matrix_scale(
    grid: list[list[int | float]], factor: int | float
) -> list[list[int | float]]:
    return [[entry * factor for entry in line] for line in grid]


def _calc_determinant(grid: list[list[int | float]]) -> int | float:
    rows_cnt = len(grid)
    cols_cnt = len(grid[0])
    if rows_cnt != cols_cnt:
        raise MatrixError(
            f"определитель определён только для квадратных матриц (получена {rows_cnt}×{cols_cnt})"
        )

    only_ints = all(
        isinstance(entry, int) and not isinstance(entry, bool) for line in grid for entry in line
    )
    if only_ints:
        work = [list(line) for line in grid]
        parity = 1
        last_pivot = 1
        for step in range(rows_cnt - 1):
            if work[step][step] == 0:
                target_row = -1
                for cand in range(step + 1, rows_cnt):
                    if work[cand][step] != 0:
                        target_row = cand
                        break
                if target_row == -1:
                    return 0
                work[step], work[target_row] = work[target_row], work[step]
                parity = -parity
            pivot = work[step][step]
            for r_idx in range(step + 1, rows_cnt):
                for c_idx in range(step + 1, rows_cnt):
                    work[r_idx][c_idx] = (work[r_idx][c_idx] * pivot - work[r_idx][step] * work[step][c_idx]) // last_pivot
            last_pivot = pivot
        return parity * work[rows_cnt - 1][rows_cnt - 1]
    else:
        work = [[float(entry) for entry in line] for line in grid]
        det_val = 1.0
        for step in range(rows_cnt):
            best_row = max(range(step, rows_cnt), key=lambda cand: abs(work[cand][step]))
            if abs(work[best_row][step]) < 1e-15:
                return 0.0
            if best_row != step:
                work[step], work[best_row] = work[best_row], work[step]
                det_val = -det_val
            pivot = work[step][step]
            det_val *= pivot
            for r_idx in range(step + 1, rows_cnt):
                ratio = work[r_idx][step] / pivot
                for c_idx in range(step + 1, rows_cnt):
                    work[r_idx][c_idx] -= ratio * work[step][c_idx]
        return det_val


def _transpose_grid(grid: list[list[int | float]]) -> list[list[int | float]]:
    rows_cnt, cols_cnt = len(grid), len(grid[0])
    return [[grid[r_idx][c_idx] for r_idx in range(rows_cnt)] for c_idx in range(cols_cnt)]


def compute_matrix_command(command: str, digits: int = 10) -> str:
    cmd_match = re.match(r"^\s*matrix\s+(.*)$", command, re.IGNORECASE)
    if not cmd_match:
        raise MatrixError("неверный синтаксис команды matrix")
    payload = cmd_match.group(1).strip()
    if not payload:
        raise MatrixError("не указано матричное выражение")

    unary_match = re.match(r"^(det|transpose|t)\s+(.*)$", payload, re.IGNORECASE)
    if unary_match:
        action = unary_match.group(1).lower()
        grid = read_matrix(unary_match.group(2))
        if action == "det":
            det_res = _calc_determinant(grid)
            return _format_cell(det_res, digits=digits)
        else:
            transposed = _transpose_grid(grid)
            return render_matrix(transposed, digits=digits)

    split_parts = _extract_binary_op(payload)
    if split_parts is None:
        grid = read_matrix(payload)
        return render_matrix(grid, digits=digits)

    lhs_str, operator, rhs_str = split_parts
    if not lhs_str or not rhs_str:
        raise MatrixError("неполное матричное выражение")

    lhs_is_matrix = lhs_str.startswith("[")
    rhs_is_matrix = rhs_str.startswith("[")

    if lhs_is_matrix and rhs_is_matrix:
        grid_a = read_matrix(lhs_str)
        grid_b = read_matrix(rhs_str)
        if operator == "+":
            out_grid = _matrix_add_sub(grid_a, grid_b, True)
        elif operator == "-":
            out_grid = _matrix_add_sub(grid_a, grid_b, False)
        else:
            out_grid = _matrix_multiply(grid_a, grid_b)
        return render_matrix(out_grid, digits=digits)

    if operator != "*":
        raise MatrixError("сложение и вычитание возможны только между матрицами")

    if lhs_is_matrix and not rhs_is_matrix:
        grid_a = read_matrix(lhs_str)
        factor = _convert_number(rhs_str)
        return render_matrix(_matrix_scale(grid_a, factor), digits=digits)

    if not lhs_is_matrix and rhs_is_matrix:
        factor = _convert_number(lhs_str)
        grid_b = read_matrix(rhs_str)
        return render_matrix(_matrix_scale(grid_b, factor), digits=digits)

    raise MatrixError("в выражении должна присутствовать хотя бы одна матрица")
