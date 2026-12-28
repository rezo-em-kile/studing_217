import re
import sys

from calc_convert import convert_units
from calc_logic import eval_logic
from calc_math import eval_math
from calc_matrix import eval_matrix

LOGIC_DETECT_RE = re.compile(r"\b(AND|OR|NOT|true|false)\b|<=|>=|==|!=|<|>", re.IGNORECASE)

def word_signs(n: int) -> str:
    if 11 <= (n % 100) <= 14:
        return "знаков"
    if (n % 10) == 1:
        return "знак"
    if (n % 10) in (2, 3, 4):
        return "знака"
    return "знаков"

def format_help() -> str:
    return "\n".join([
        "Команды:",
        "  <выражение> [, где x=1, y=2] — арифметика и функции",
        "  <логика> [, где a=true, x=5] — логические выражения и сравнения",
        "  convert <число> <из> to <в> — конвертация величин",
        "  matrix <выражение> — операции над матрицами (+, -, *, det, transpose)",
        "  precision [0..15] — показать или установить точность",
        "  history — история вычислений",
        "  save <файл> — сохранить историю в файл",
        "  help — эта справка",
        "  exit / quit — выход",
    ])

def is_logic_expression(line: str) -> bool:
    m = re.search(r",\s*где\b", line, flags=re.IGNORECASE)
    expr_part = line[:m.start()] if m else line
    return bool(LOGIC_DETECT_RE.search(expr_part))

class CalculatorApp:
    def __init__(self) -> None:
        self.precision = 10
        self.history: list[str] = []

    def process_line(self, raw_line: str) -> tuple[str | None, bool]:
        line = raw_line.strip()
        if not line:
            return None, False
        low = line.lower()
        if low in ("exit", "quit"):
            return "EXIT", False

        if low == "help":
            return format_help(), False

        if low == "history":
            if not self.history:
                return "История пуста", False
            return "\n".join(f"  {entry}" for entry in self.history), False

        if low == "precision" or low.startswith("precision "):
            parts = line.split()
            if len(parts) == 1:
                return f"Текущая точность: {self.precision} {word_signs(self.precision)} после запятой", False
            if len(parts) != 2 or not parts[1].isdigit():
                return "ОШИБКА: точность должна быть целым числом от 0 до 15", True
            val = int(parts[1])
            if not (0 <= val <= 15):
                return "ОШИБКА: точность должна быть от 0 до 15", True
            self.precision = val
            return f"Точность установлена: {self.precision} {word_signs(self.precision)} после запятой", False

        if low == "save" or low.startswith("save "):
            path = line[4:].strip()
            if not path:
                return "ОШИБКА: не указан путь к файлу", True
            try:
                with open(path, "w", encoding="utf-8") as f:
                    for entry in self.history:
                        f.write(entry + "\n")
            except OSError as exc:
                return f"ОШИБКА: не удалось сохранить файл: {exc}", True
            return f"История сохранена: {path}", False

        idx = len(self.history) + 1
        try:
            if low == "convert" or low.startswith("convert "):
                res = convert_units(line[7:])
            elif low == "matrix" or low.startswith("matrix "):
                res = eval_matrix(line[6:], self.precision)
            elif is_logic_expression(line):
                res = eval_logic(line)
            else:
                res = eval_math(line, self.precision)
            one_line = " ".join(res.split())
            self.history.append(f"{idx}. {line} = {one_line}")
            return f"= {res}", False
        except RecursionError:
            self.history.append(f"{idx}. {line} → ОШИБКА")
            return "ОШИБКА: слишком глубокая вложенность в выражении", True
        except Exception as exc:
            self.history.append(f"{idx}. {line} → ОШИБКА")
            return f"ОШИБКА: {exc}", True

def main() -> None:
    app = CalculatorApp()
    if len(sys.argv) > 1:
        expr = " ".join(sys.argv[1:])
        out, is_err = app.process_line(expr)
        if out and out != "EXIT":
            print(out)
        sys.exit(1 if is_err else 0)

    for raw in sys.stdin:
        out, _ = app.process_line(raw)
        if out == "EXIT":
            break
        if out is not None:
            print(out)

if __name__ == "__main__":
    main()

