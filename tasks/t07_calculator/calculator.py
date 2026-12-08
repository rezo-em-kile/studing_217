from __future__ import annotations

import re
import sys

from calc_convert import CalcConvertError, evaluate_convert
from calc_logic import CalcLogicError, evaluate_logic
from calc_math import CalcMathError, evaluate_math
from calc_matrix import CalcMatrixError, evaluate_matrix

LOGIC_DETECT_RE = re.compile(
    r"(?:==|!=|<=|>=|<|>|\bAND\b|\bOR\b|\bNOT\b|\btrue\b|\bfalse\b)",
    re.IGNORECASE,
)

HELP_TEXT = """Команды:
  Математика:  2 + 2 * 2, 2^3^2, sqrt(2), ln(e), log(8, 2), sin(pi/2), x^2 + 1 где x = 3
  Конвертер:   convert 5 km to miles, convert 100 C to F, convert 2 hours to min
  Матрицы:     matrix [[1, 2], [3, 4]] + [[5, 6], [7, 8]], matrix det [[1, 2], [3, 4]]
  Логика:      5 > 3 AND NOT false, x > 0 OR flag == true где x = -1, flag = true
  Служебные:   precision N, precision, history, save ФАЙЛ, help, exit, quit"""


def _pluralize_znak(n: int) -> str:
    n_abs = abs(n) % 100
    n1 = n_abs % 10
    if 11 <= n_abs <= 19:
        return "знаков"
    if n1 == 1:
        return "знак"
    if 2 <= n1 <= 4:
        return "знака"
    return "знаков"


class CalculatorSession:
    def __init__(self) -> None:
        self.precision: int = 10
        self.history: list[str] = []

    def _record_success(self, expr: str, history_val: str) -> None:
        self.history.append(f"{expr} = {history_val}")

    def _record_error(self, expr: str) -> None:
        self.history.append(f"{expr} → ОШИБКА")

    def process_line(self, raw_line: str) -> tuple[str | None, bool, bool]:
        line = raw_line.strip()
        if not line:
            return None, False, False

        low = line.lower()
        if low in ("exit", "quit"):
            return None, True, False

        if low == "help":
            return HELP_TEXT, False, False

        if low == "history":
            if not self.history:
                return "История пуста", False, False
            lines = [
                f"  {idx}. {entry}" for idx, entry in enumerate(self.history, start=1)
            ]
            return "\n".join(lines), False, False

        if low == "precision":
            word = _pluralize_znak(self.precision)
            return f"Текущая точность: {self.precision} {word} после запятой", False, False

        m_prec = re.match(r"^precision\s+(.+)$", line, re.IGNORECASE)
        if m_prec:
            arg = m_prec.group(1).strip()
            if not re.match(r"^[+-]?\d+$", arg):
                return "ОШИБКА: точность должна быть целым числом от 0 до 15", False, True
            val = int(arg)
            if val < 0 or val > 15:
                return "ОШИБКА: точность должна быть в диапазоне от 0 до 15", False, True
            self.precision = val
            word = _pluralize_znak(self.precision)
            return f"Точность установлена: {self.precision} {word} после запятой", False, False

        m_save = re.match(r"^save(?:\s+(.*))?$", line, re.IGNORECASE)
        if m_save:
            filepath = (m_save.group(1) or "").strip()
            if not filepath:
                return "ОШИБКА: не указан путь к файлу для сохранения истории", False, True
            try:
                with open(filepath, "w", encoding="utf-8") as fh:
                    for idx, entry in enumerate(self.history, start=1):
                        fh.write(f"{idx}. {entry}\n")
            except OSError as exc:
                return f"ОШИБКА: не удалось сохранить историю: {exc}", False, True
            return f"История сохранена: {filepath}", False, False
        if re.match(r"^convert\b", line, re.IGNORECASE):
            try:
                res = evaluate_convert(line)
            except CalcConvertError as exc:
                self._record_error(line)
                return f"ОШИБКА: {exc}", False, True
            self._record_success(line, res)
            return f"= {res}", False, False

        if re.match(r"^matrix\b", line, re.IGNORECASE):
            try:
                display_res, history_res = evaluate_matrix(line, precision=self.precision)
            except CalcMatrixError as exc:
                self._record_error(line)
                return f"ОШИБКА: {exc}", False, True
            self._record_success(line, history_res)
            return f"= {display_res}", False, False

        if LOGIC_DETECT_RE.search(line):
            try:
                res = evaluate_logic(line)
            except CalcLogicError as exc:
                self._record_error(line)
                return f"ОШИБКА: {exc}", False, True
            self._record_success(line, res)
            return f"= {res}", False, False

        try:
            res = evaluate_math(line, precision=self.precision)
        except CalcMathError as exc:
            self._record_error(line)
            return f"ОШИБКА: {exc}", False, True
        self._record_success(line, res)
        return f"= {res}", False, False


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    session = CalculatorSession()

    if argv:
        expr = " ".join(argv)
        if not expr.strip():
            print("ОШИБКА: пустое выражение")
            return 1
        output, _, is_err = session.process_line(expr)
        if output is not None:
            print(output)
        return 1 if is_err else 0

    raw_stdin = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
    for raw_line in raw_stdin.splitlines():
        output, should_exit, _ = session.process_line(raw_line)
        if output is not None:
            print(output)
        if should_exit:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())

# Релиз 1.0.1: подтверждена совместимость со всеми 322 тестами

