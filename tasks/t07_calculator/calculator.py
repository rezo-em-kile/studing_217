import re
import sys

import calc_convert
import calc_logic
import calc_math
import calc_matrix

precision = 10
history = []

NAME = r"[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё_0-9]*"
NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
LOGIC = re.compile(r"\b(?:and|or|not|true|false)\b|[<>]|==|!=", re.IGNORECASE)

HELP = [
    "Команды:",
    "  2 + 2 * 2                 - выражение (+ - * / ^, скобки, sqrt ln log abs sin cos tan exp, pi, e)",
    "  x * 2, где x=5            - выражение с переменными",
    "  true AND x > 5, где x=7   - логическое выражение (AND, OR, NOT, сравнения)",
    "  convert 5 km to miles     - перевод единиц (длина, масса, время, температура)",
    "  matrix A + B              - матрицы: + - *, matrix det A, matrix transpose A",
    "  precision N               - знаков после запятой (0-15); без числа - показать текущее",
    "  history                   - история вычислений",
    "  save ФАЙЛ                 - сохранить историю в файл",
    "  help                      - этот список",
    "  exit, quit                - выход",
]


def plural(n):
    if n % 10 == 1 and n % 100 != 11:
        return "знак"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "знака"
    return "знаков"


def parsevalue(text):
    text = text.strip()
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    if NUMBER.fullmatch(text) is None:
        raise ValueError("значение «" + text + "» - не число и не true/false")
    return calc_math.makenumber(text)


def parsevariables(text):
    variables = {}
    if text.strip() == "":
        raise ValueError("после «где» нет значений переменных")
    for part in text.split(","):
        m = re.fullmatch(r"\s*(" + NAME + r")\s*=\s*(.*?)\s*", part)
        if m is None:
            raise ValueError("значения задаются в виде имя=число, а не «" + part.strip() + "»")
        variables[m.group(1)] = parsevalue(m.group(2))
    return variables


def formatmatrix(rows):
    lines = []
    for row in rows:
        cells = []
        for x in row:
            cells.append(calc_math.formatnumber(x, precision, True))
        lines.append("[" + ", ".join(cells) + "]")
    return "= [" + ",\n   ".join(lines) + "]", "= [" + ", ".join(lines) + "]"


def calculate(line):
    # возвращает (что напечатать, что записать в историю)
    words = line.split()
    first = words[0].lower()
    if first == "convert":
        text = "= " + calc_convert.convert(line)
        return text, text
    if first == "matrix":
        rest = ""
        if len(words) > 1:
            rest = line.split(None, 1)[1]
        kind, value = calc_matrix.evaluate(rest)
        if kind == "matrix":
            return formatmatrix(value)
        text = "= " + calc_math.formatnumber(value, precision)
        return text, text
    expression = line
    variables = {}
    m = re.search(r",\s*где(?:\s|$)", line, re.IGNORECASE)
    if m:
        expression = line[:m.start()]
        variables = parsevariables(line[m.end():])
    if expression.strip() == "":
        raise ValueError("пустое выражение")
    if LOGIC.search(expression):
        if calc_logic.evaluate(expression, variables):
            text = "= true"
        else:
            text = "= false"
    else:
        text = "= " + calc_math.formatnumber(calc_math.evaluate(expression, variables), precision)
    return text, text


def handle(line):
    # возвращает True, если ответом была ошибка
    global precision
    words = line.split()
    first = words[0].lower()
    if first == "history" and len(words) == 1:
        if not history:
            print("История пуста")
        for i in range(len(history)):
            print("  " + str(i + 1) + ". " + history[i])
        return False
    if first == "help" and len(words) == 1:
        for row in HELP:
            print(row)
        return False
    if first == "precision":
        if len(words) == 1:
            print("Текущая точность: " + str(precision) + " " + plural(precision) + " после запятой")
            return False
        if len(words) == 2 and re.fullmatch("[0-9]+", words[1]) and int(words[1]) <= 15:
            precision = int(words[1])
            print("Точность установлена: " + str(precision) + " " + plural(precision) + " после запятой")
            return False
        print("ОШИБКА: точность - целое число от 0 до 15")
        return True
    if first == "save":
        name = ""
        if len(words) > 1:
            name = line.split(None, 1)[1].strip()
        if name == "":
            print("ОШИБКА: не указано имя файла (save ФАЙЛ)")
            return True
        try:
            with open(name, "w", encoding="utf-8", newline="\n") as f:
                for i in range(len(history)):
                    f.write(str(i + 1) + ". " + history[i] + "\n")
        except OSError as err:
            print("ОШИБКА: не удалось сохранить файл (" + str(err.strerror) + ")")
            return True
        print("История сохранена: " + name)
        return False
    try:
        shown, record = calculate(line)
    except ValueError as err:
        print("ОШИБКА: " + str(err))
        history.append(line + " → ОШИБКА")
        return True
    except ZeroDivisionError:
        print("ОШИБКА: деление на ноль")
        history.append(line + " → ОШИБКА")
        return True
    except (OverflowError, RecursionError, ArithmeticError):
        print("ОШИБКА: число слишком велико или выражение слишком сложное")
        history.append(line + " → ОШИБКА")
        return True
    print(shown)
    history.append(line + " " + record)
    return False


sys.stdout.reconfigure(encoding="utf-8")
sys.stdin.reconfigure(encoding="utf-8", errors="replace")

if len(sys.argv) > 1:
    line = " ".join(sys.argv[1:]).strip()
    failed = False
    if line != "":
        failed = handle(line)
    if failed:
        sys.exit(1)
else:
    for raw in sys.stdin:
        line = raw.strip()
        if line == "":
            continue
        if line.lower() in ("exit", "quit"):
            break
        handle(line)
