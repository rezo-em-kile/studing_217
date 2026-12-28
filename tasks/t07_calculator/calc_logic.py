import math
import re

TOKEN_RE = re.compile(
    r"\s*(?:"
    r"(<=|>=|==|!=|<|>|\+|\-|\(|\)|,|=)"
    r"|([0-9]+(?:\.[0-9]*)?(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)"
    r"|([A-Za-z_][A-Za-z0-9_]*)"
    r"|(\S)"
    r")"
)

def parse_where(where_part: str) -> dict[str, bool | float]:
    env: dict[str, bool | float] = {}
    if not where_part.strip():
        raise ValueError("пустой блок 'где'")
    for item in where_part.split(","):
        item = item.strip()
        if "=" not in item:
            raise ValueError(f"некорректное присваивание: {item!r}")
        name, raw_val = item.split("=", 1)
        name, raw_val = name.strip(), raw_val.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"недопустимое имя переменной: {name!r}")
        low = raw_val.lower()
        if low == "true":
            env[name] = True
        elif low == "false":
            env[name] = False
        else:
            try:
                num = float(raw_val)
            except ValueError:
                raise ValueError(f"некорректное значение переменной {name}: {raw_val!r}")
            if not math.isfinite(num):
                raise ValueError(f"недопустимое число для {name}: {raw_val!r}")
            env[name] = num
    return env

def tokenize_logic(text: str) -> list[tuple[str, str]]:
    tokens = []
    pos = 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            break
        pos = m.end()
        sym, num, ident, bad = m.groups()
        if bad is not None:
            raise ValueError(f"недопустимый символ: {bad!r}")
        if sym is not None:
            tokens.append(("SYM", sym))
        elif num is not None:
            tokens.append(("NUM", num))
        elif ident is not None:
            up = ident.upper()
            if up in ("AND", "OR", "NOT", "TRUE", "FALSE"):
                tokens.append((up, ident))
            else:
                tokens.append(("ID", ident))
    return tokens

class LogicParser:
    def __init__(self, tokens: list[tuple[str, str]], env: dict[str, bool | float]):
        self.tokens = tokens
        self.env = env
        self.pos = 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, expected_type: str | None = None, expected_val: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise ValueError("неожиданный конец логического выражения")
        if expected_type and tok[0] != expected_type:
            raise ValueError(f"ожидалось {expected_type}, получено {tok[1]!r}")
        if expected_val and tok[1] != expected_val:
            raise ValueError(f"ожидалось {expected_val!r}, получено {tok[1]!r}")
        self.pos += 1
        return tok

    def parse(self) -> bool:
        val = self.parse_or()
        if self.peek() is not None:
            raise ValueError(f"лишний элемент в выражении: {self.peek()[1]!r}")
        if not isinstance(val, bool):
            raise ValueError("результат не является логическим значением")
        return val

    def parse_or(self):
        left = self.parse_and()
        while self.peek() and self.peek()[0] == "OR":
            self.consume("OR")
            right = self.parse_and()
            if not isinstance(left, bool) or not isinstance(right, bool):
                raise ValueError("оператор OR применим только к логическим значениям")
            left = left or right
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.peek() and self.peek()[0] == "AND":
            self.consume("AND")
            right = self.parse_not()
            if not isinstance(left, bool) or not isinstance(right, bool):
                raise ValueError("оператор AND применим только к логическим значениям")
            left = left and right
        return left

    def parse_not(self):
        if self.peek() and self.peek()[0] == "NOT":
            self.consume("NOT")
            val = self.parse_not()
            if not isinstance(val, bool):
                raise ValueError("оператор NOT применим только к логическому значению")
            return not val
        return self.parse_cmp()

    def parse_cmp(self):
        left = self.parse_atom()
        tok = self.peek()
        if tok and tok[0] == "SYM" and tok[1] in ("<", "<=", ">", ">=", "==", "!="):
            op = self.consume("SYM")[1]
            right = self.parse_atom()
            if self.peek() and self.peek()[0] == "SYM" and self.peek()[1] in ("<", "<=", ">", ">=", "==", "!="):
                raise ValueError("цепочки сравнений не поддерживаются")
            if isinstance(left, bool) or isinstance(right, bool):
                if op not in ("==", "!=") or not (isinstance(left, bool) and isinstance(right, bool)):
                    raise ValueError("некорректное сравнение логических значений")
                return (left == right) if op == "==" else (left != right)
            if op == "<":
                return left < right
            if op == "<=":
                return left <= right
            if op == ">":
                return left > right
            if op == ">=":
                return left >= right
            if op == "==":
                return left == right
            return left != right
        return left

    def parse_atom(self):
        tok = self.peek()
        if tok is None:
            raise ValueError("ожидался операнд")
        if tok[0] == "SYM" and tok[1] in ("+", "-"):
            op = self.consume("SYM")[1]
            val = self.parse_atom()
            if isinstance(val, bool):
                raise ValueError("унарный знак неприменим к логическому значению")
            return val if op == "+" else -val
        if tok[0] == "SYM" and tok[1] == "(":
            self.consume("SYM", "(")
            val = self.parse_or()
            self.consume("SYM", ")")
            return val
        if tok[0] == "TRUE":
            self.consume("TRUE")
            return True
        if tok[0] == "FALSE":
            self.consume("FALSE")
            return False
        if tok[0] == "NUM":
            self.consume("NUM")
            return float(tok[1])
        if tok[0] == "ID":
            name = self.consume("ID")[1]
            if name not in self.env:
                raise ValueError(f"неизвестная переменная: {name}")
            return self.env[name]
        raise ValueError(f"неожиданный токен: {tok[1]!r}")

def eval_logic(line: str) -> str:
    m = re.search(r",\s*где\b", line, flags=re.IGNORECASE)
    if m:
        expr_part = line[:m.start()]
        env = parse_where(line[m.end():])
    else:
        expr_part = line
        env = {}
    tokens = tokenize_logic(expr_part)
    if not tokens:
        raise ValueError("пустое логическое выражение")
    res = LogicParser(tokens, env).parse()
    return "true" if res else "false"
