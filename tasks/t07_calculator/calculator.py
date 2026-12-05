"""Калькулятор в командной строке: выражения, логика, convert, matrix, precision, history, save."""
import re
import sys

import calc_convert
import calc_logic
import calc_math
import calc_matrix


class InputError(Exception):
    """Ошибка в строке ввода (разбор «где», команды)."""


ERRORS = (calc_math.MathError, calc_convert.ConvertError, calc_matrix.MatrixError, calc_logic.LogicError,
          InputError)

HELP = """\
Команды:
  <выражение>                 2 + 2 * 2, sqrt(16) + 3^2, x * 2, где x=5
  <логическое выражение>      true AND (false OR true), NOT (x > 5), где x=7
  convert 5 km to miles       конвертер величин (длина, масса, время, температура)
  matrix A + B                матрицы: + - *, det A, transpose A (или t A)
  precision [N]               показать или задать число знаков после запятой (0-15)
  history                     история вычислений
  save ФАЙЛ                   сохранить историю в файл
  help                        эта справка
  exit, quit                  выход из программы"""

_WHERE = re.compile(r"(?:,\s*)?(?<!\w)где(?!\w)", re.IGNORECASE)
_ASSIGN = re.compile(r"\s*([^\W\d]\w*)\s*=\s*(\S.*?)\s*")
_VALUE = re.compile(r"([+-]?)((?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")


def split_where(text):
    """'x * 2, где x=5' -> ('x * 2', {'x': 5})."""
    match = _WHERE.search(text)
    if not match:
        return text, {}
    expression, rest = text[:match.start()].strip(), text[match.end():].strip()
    if not expression:
        raise InputError("пустое выражение перед «где»")
    if not rest:
        raise InputError("после «где» нужно указать значения переменных, например: где x=5")
    variables = {}
    for item in rest.split(","):
        assign = _ASSIGN.fullmatch(item)
        if not assign:
            raise InputError(f"после «где» ожидается имя=значение, а не «{item.strip()}»")
        name, raw = assign.groups()
        variables[name] = parse_value(raw)
    return expression, variables


def parse_value(raw):
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    match = _VALUE.fullmatch(raw)
    if not match:
        raise InputError(f"некорректное значение «{raw}»: нужно число, true или false")
    number = calc_math.parse_number(match.group(2))
    return -number if match.group(1) == "-" else number


def digits_word(n):
    if n % 10 == 1 and n % 100 != 11:
        return "знак"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "знака"
    return "знаков"


class Session:
    def __init__(self):
        self.precision = 10
        self.history = []

    def execute(self, line):
        text = line.strip()
        parts = text.split(None, 1)
        command = parts[0].lower()
        rest = parts[1].strip() if len(parts) > 1 else ""
        if command == "help" and not rest:
            return HELP.splitlines()
        if command == "history" and not rest:
            return self.show_history()
        if command == "precision":
            return self.set_precision(rest)
        if command == "save":
            return self.save(rest)
        return self.calculate(text, command, rest)

    def show_history(self):
        if not self.history:
            return ["История пуста"]
        return ["  " + entry for entry in self.entries()]

    def entries(self):
        return [f"{i}. {text} " + (f"= {result}" if result is not None else "→ ОШИБКА")
                for i, (text, result) in enumerate(self.history, 1)]

    def set_precision(self, rest):
        if not rest:
            return [f"Текущая точность: {self.precision} {digits_word(self.precision)} после запятой"]
        if not (rest.isascii() and rest.isdigit()) or int(rest) > 15:
            return ["ОШИБКА: точность - целое число от 0 до 15"]
        self.precision = int(rest)
        return [f"Точность установлена: {self.precision} {digits_word(self.precision)} после запятой"]

    def save(self, path):
        if not path:
            return ["ОШИБКА: укажите имя файла: save ФАЙЛ"]
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as file:
                file.write("".join(entry + "\n" for entry in self.entries()))
        except OSError as error:
            return [f"ОШИБКА: не удалось сохранить файл {path}: {error.strerror or error}"]
        return [f"История сохранена: {path}"]

    def calculate(self, text, command, rest):
        try:
            lines, short = self.evaluate(text, command, rest)
        except ERRORS as error:
            message = str(error)
        except Exception as error:  # программа не должна падать, что бы ни ввели
            message = f"не удалось вычислить ({type(error).__name__})"
        else:
            self.history.append((text, short))
            return lines
        self.history.append((text, None))
        return ["ОШИБКА: " + " ".join(message.split())]

    def evaluate(self, text, command, rest):
        if command == "convert":
            answer = calc_convert.convert(rest)
            return [f"= {answer}"], answer
        if command == "matrix":
            kind, value = calc_matrix.run(rest)
            if kind == "number":
                answer = calc_math.format_number(value, self.precision)
                return [f"= {answer}"], answer

            def element(x):
                return calc_math.format_number(x, self.precision, plain=True)
            shown = calc_matrix.format_matrix(value, element, True)
            return ("= " + shown).split("\n"), calc_matrix.format_matrix(value, element, False)
        expression, variables = split_where(text)
        if calc_logic.is_logical(expression):
            answer = "true" if calc_logic.evaluate(expression, variables, calc_math) else "false"
        else:
            answer = calc_math.format_number(calc_math.evaluate(expression, variables), self.precision)
        return [f"= {answer}"], answer


def main(argv):
    for stream, kwargs in ((sys.stdout, {}), (sys.stderr, {}), (sys.stdin, {"errors": "replace"})):
        try:
            stream.reconfigure(encoding="utf-8", **kwargs)
        except (AttributeError, ValueError):
            pass
    session = Session()
    if argv:
        text = " ".join(argv).strip()
        if not text:
            return 0
        lines = session.execute(text)
        print("\n".join(lines))
        return 1 if lines[0].startswith("ОШИБКА") else 0
    for raw in sys.stdin:
        text = raw.strip()
        if not text:
            continue
        if text.lower() in ("exit", "quit"):
            break
        print("\n".join(session.execute(text)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
