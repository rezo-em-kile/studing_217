import re
import sys

from calc_convert import ConvertError, run_conversion
from calc_logic import LogicError, compute_logic_expression, contains_logic_tokens
from calc_math import MathError, compute_math_expression
from calc_matrix import MatrixError, compute_matrix_command


def pluralize_digits(count: int) -> str:
    abs_mod = abs(count) % 100
    if 11 <= abs_mod <= 19:
        return "знаков"
    last_digit = abs_mod % 10
    if last_digit == 1:
        return "знак"
    if 2 <= last_digit <= 4:
        return "знака"
    return "знаков"


class CalcSession:
    def __init__(self):
        self.digits: int = 10
        self.records: list[str] = []

    def build_help(self) -> str:
        return (
            "Команды:\n"
            "  <выражение>                - вычислить математическое выражение (поддерживается «где x=1, y=2»)\n"
            "  <логическое выражение>     - вычислить логическое выражение (AND, OR, NOT, сравнения)\n"
            "  convert <число> <из> to <в> - конвертировать единицы измерения (длина, масса, время, температура)\n"
            "  matrix <выражение>         - операции над матрицами (+, -, *, det, transpose / t)\n"
            "  precision [N]              - показать или установить точность (0–15 знаков после запятой)\n"
            "  history                    - показать историю вычислений\n"
            "  save <ФАЙЛ>                - сохранить историю вычислений в файл\n"
            "  help                       - показать эту справку\n"
            "  exit / quit                - выйти из программы"
        )

    def cmd_precision(self, tokens: list[str]) -> str:
        if len(tokens) == 1:
            return f"Текущая точность: {self.digits} {pluralize_digits(self.digits)} после запятой"
        if len(tokens) != 2:
            return "ОШИБКА: команда precision принимает один целый аргумент от 0 до 15"
        raw_val = tokens[1]
        if not re.match(r"^[+-]?\d+$", raw_val):
            return "ОШИБКА: точность должна быть целым числом от 0 до 15"
        val = int(raw_val)
        if not (0 <= val <= 15):
            return "ОШИБКА: точность должна быть в диапазоне от 0 до 15"
        self.digits = val
        return f"Точность установлена: {self.digits} {pluralize_digits(self.digits)} после запятой"

    def cmd_history(self, tokens: list[str]) -> str:
        if len(tokens) != 1:
            return "ОШИБКА: команда history не принимает аргументов"
        if not self.records:
            return "История пуста"
        return "\n".join(
            f"  {num}. {item}" for num, item in enumerate(self.records, start=1)
        )

    def cmd_clear(self, tokens: list[str]) -> str:
        if len(tokens) != 1:
            return "ОШИБКА: команда clear не принимает аргументов"
        self.records.clear()
        return "История очищена"
    def cmd_save(self, input_text: str) -> str:
        match = re.match(r"^\s*save\s+(.*)$", input_text, re.IGNORECASE)
        target_path = match.group(1).strip() if match else ""
        if not target_path:
            return "ОШИБКА: не указано имя файла для сохранения"
        try:
            with open(target_path, "w", encoding="utf-8") as out_file:
                for num, item in enumerate(self.records, start=1):
                    out_file.write(f"{num}. {item}\n")
        except OSError as exc:
            return f"ОШИБКА: не удалось сохранить историю в файл {target_path}: {exc}"
        return f"История сохранена: {target_path}"

    def execute_command(self, input_text: str) -> tuple[bool, str]:
        cleaned = input_text.strip()
        tokens = cleaned.split()
        keyword = tokens[0].lower()

        if keyword == "help":
            if len(tokens) != 1:
                return True, "ОШИБКА: команда help не принимает аргументов"
            return False, self.build_help()

        if keyword == "precision":
            reply = self.cmd_precision(tokens)
            return reply.startswith("ОШИБКА:"), reply

        if keyword == "history":
            reply = self.cmd_history(tokens)
            return reply.startswith("ОШИБКА:"), reply

        if keyword == "save":
            reply = self.cmd_save(cleaned)
            return reply.startswith("ОШИБКА:"), reply

        if keyword == "convert":
            try:
                value_str = run_conversion(cleaned)
                formatted = f"= {value_str}"
                self.records.append(f"{cleaned} = {value_str}")
                return False, formatted
            except ConvertError as exc:
                msg = f"ОШИБКА: {exc}"
                self.records.append(f"{cleaned} → ОШИБКА")
                return True, msg

        if keyword == "matrix":
            try:
                value_str = compute_matrix_command(cleaned, digits=self.digits)
                formatted = f"= {value_str}"
                single_line = re.sub(r"\s*\n\s*", " ", value_str)
                self.records.append(f"{cleaned} = {single_line}")
                return False, formatted
            except MatrixError as exc:
                msg = f"ОШИБКА: {exc}"
                self.records.append(f"{cleaned} → ОШИБКА")
                return True, msg

        if contains_logic_tokens(cleaned):
            try:
                value_str = compute_logic_expression(cleaned)
                formatted = f"= {value_str}"
                self.records.append(f"{cleaned} = {value_str}")
                return False, formatted
            except LogicError as exc:
                msg = f"ОШИБКА: {exc}"
                self.records.append(f"{cleaned} → ОШИБКА")
                return True, msg

        try:
            value_str = compute_math_expression(cleaned, digits=self.digits)
            formatted = f"= {value_str}"
            self.records.append(f"{cleaned} = {value_str}")
            return False, formatted
        except MathError as exc:
            msg = f"ОШИБКА: {exc}"
            self.records.append(f"{cleaned} → ОШИБКА")
            return True, msg


def run_cli() -> None:
    session = CalcSession()

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:]).strip()
        if not query:
            sys.exit(0)
        if query.lower() in ("exit", "quit"):
            sys.exit(0)
        failed, reply = session.execute_command(query)
        print(reply)
        sys.exit(1 if failed else 0)

    for input_text in sys.stdin:
        line_text = input_text.strip()
        if not line_text:
            continue
        if line_text.lower() in ("exit", "quit"):
            break
        _, reply = session.execute_command(line_text)
        print(reply)

if __name__ == "__main__":
    run_cli()