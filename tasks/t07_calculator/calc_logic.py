import math
import re


class LogicError(Exception):
    pass


NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*")
NUM_PATTERN = re.compile(r"^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def contains_logic_tokens(query: str) -> bool:
    head_segment = re.split(
        r"(?<![A-Za-zА-Яа-я0-9_])где(?![A-Za-zА-Яа-я0-9_])",
        query,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    if any(sym in head_segment for sym in ("==", "!=", "<=", ">=", "<", ">")):
        return True
    if re.search(
        r"(?<![A-Za-z0-9_])(?:AND|OR|NOT|true|false)(?![A-Za-z0-9_])",
        head_segment,
        re.IGNORECASE,
    ):
        return True
    return False


def _convert_literal(literal_str: str) -> bool | int | float:
    cleaned = literal_str.strip()
    lowered = cleaned.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False

    polarity = 1
    if cleaned.startswith("-"):
        polarity = -1
        cleaned = cleaned[1:].strip()
    elif cleaned.startswith("+"):
        cleaned = cleaned[1:].strip()

    matched = NUM_PATTERN.match(cleaned)
    if not matched or matched.end() != len(cleaned):
        raise LogicError(f"некорректное значение переменной: {literal_str.strip()}")
    digits = matched.group(0)
    if "." not in digits and "e" not in digits.lower():
        return polarity * int(digits)
    return polarity * float(digits)


def _extract_bindings(query: str) -> tuple[str, dict[str, bool | int | float]]:
    sections = re.split(
        r"(?<![A-Za-zА-Яа-я0-9_])где(?![A-Za-zА-Яа-я0-9_])", query, flags=re.IGNORECASE
    )
    if len(sections) == 1:
        return query.strip(), {}
    if len(sections) > 2:
        raise LogicError("некорректное использование «где»")

    formula_str = sections[0].strip().rstrip(",").strip()
    assign_str = sections[1].strip()
    if not assign_str:
        raise LogicError("не указаны значения переменных после «где»")

    context: dict[str, bool | int | float] = {}
    for entry in assign_str.split(","):
        entry = entry.strip()
        if "=" not in entry:
            raise LogicError(f"некорректное присваивание: {entry}")
        var_name, raw_val = entry.split("=", 1)
        var_name = var_name.strip()
        if not NAME_PATTERN.match(var_name):
            raise LogicError(f"некорректное имя переменной: {var_name}")
        if var_name.lower() in ("and", "or", "not", "true", "false"):
            raise LogicError(f"зарезервированное имя: {var_name}")
        context[var_name] = _convert_literal(raw_val)
    return formula_str, context


def _lex_expression(formula: str) -> list[tuple[str, str]]:
    lexemes = []
    idx = 0
    total_len = len(formula)
    while idx < total_len:
        curr = formula[idx]
        if curr.isspace():
            idx += 1
            continue
        pair = formula[idx : idx + 2]
        if pair in ("==", "!=", "<=", ">="):
            lexemes.append(("CMP", pair))
            idx += 2
            continue
        if curr in "<>":
            lexemes.append(("CMP", curr))
            idx += 1
            continue
        if curr in "+-*/()":
            lexemes.append(("OP", curr))
            idx += 1
            continue
        num_match = NUM_PATTERN.match(formula[idx:])
        if num_match:
            lexemes.append(("NUM", num_match.group(0)))
            idx += num_match.end()
            continue
        id_match = NAME_PATTERN.match(formula[idx:])
        if id_match:
            lexeme_word = id_match.group(0)
            lowered_word = lexeme_word.lower()
            if lowered_word == "and":
                lexemes.append(("LOGIC", "AND"))
            elif lowered_word == "or":
                lexemes.append(("LOGIC", "OR"))
            elif lowered_word == "not":
                lexemes.append(("LOGIC", "NOT"))
            elif lowered_word == "true":
                lexemes.append(("BOOL", "true"))
            elif lowered_word == "false":
                lexemes.append(("BOOL", "false"))
            else:
                lexemes.append(("ID", lexeme_word))
            idx += id_match.end()
            continue
        raise LogicError(f"неожиданный символ в логическом выражении: {curr}")
    return lexemes


class _BooleanEvaluator:
    def __init__(
        self, lexemes: list[tuple[str, str]], context: dict[str, bool | int | float]
    ):
        self.lexemes = lexemes
        self.cursor = 0
        self.context = context

    def current_token(self) -> tuple[str, str] | None:
        return self.lexemes[self.cursor] if self.cursor < len(self.lexemes) else None

    def next_token(self) -> tuple[str, str]:
        item = self.lexemes[self.cursor]
        self.cursor += 1
        return item

    def run(self) -> bool:
        if not self.lexemes:
            raise LogicError("пустое логическое выражение")
        outcome = self.eval_or()
        if self.current_token() is not None:
            raise LogicError(f"неожиданный токен: {self.current_token()[1]}")
        if not isinstance(outcome, bool):
            raise LogicError("результат выражения не является логическим значением")
        return outcome

    def eval_or(self):
        lhs = self.eval_and()
        while self.current_token() == ("LOGIC", "OR"):
            self.next_token()
            rhs = self.eval_and()
            if not isinstance(lhs, bool) or not isinstance(rhs, bool):
                raise LogicError("оператор OR применим только к логическим значениям")
            lhs = lhs or rhs
        return lhs

    def eval_and(self):
        lhs = self.eval_not()
        while self.current_token() == ("LOGIC", "AND"):
            self.next_token()
            rhs = self.eval_not()
            if not isinstance(lhs, bool) or not isinstance(rhs, bool):
                raise LogicError("оператор AND применим только к логическим значениям")
            lhs = lhs and rhs
        return lhs

    def eval_not(self):
        if self.current_token() == ("LOGIC", "NOT"):
            self.next_token()
            operand = self.eval_not()
            if not isinstance(operand, bool):
                raise LogicError("оператор NOT применим только к логическому значению")
            return not operand
        return self.eval_relation()

    def eval_relation(self):
        lhs = self.eval_sum()
        item = self.current_token()
        if item is not None and item[0] == "CMP":
            rel_op = self.next_token()[1]
            rhs = self.eval_sum()
            if self.current_token() is not None and self.current_token()[0] == "CMP":
                raise LogicError("цепочки сравнений не поддерживаются")
            return self._apply_relation(lhs, rel_op, rhs)
        return lhs

    def _apply_relation(self, first, rel_op: str, second) -> bool:
        first_bool = isinstance(first, bool)
        second_bool = isinstance(second, bool)
        if first_bool or second_bool:
            if not (first_bool and second_bool):
                raise LogicError("нельзя сравнивать логическое значение с числом")
            if rel_op == "==":
                return first == second
            if rel_op == "!=":
                return first != second
            raise LogicError(f"оператор {rel_op} не применим к логическим значениям")

        if rel_op == "==":
            return first == second
        if rel_op == "!=":
            return first != second
        if rel_op == "<":
            return first < second
        if rel_op == "<=":
            return first <= second
        if rel_op == ">":
            return first > second
        if rel_op == ">=":
            return first >= second
        raise LogicError(f"неизвестный оператор сравнения: {rel_op}")

    def eval_sum(self):
        lhs = self.eval_product()
        while (item := self.current_token()) in (("OP", "+"), ("OP", "-")):
            arith_op = self.next_token()[1]
            rhs = self.eval_product()
            if isinstance(lhs, bool) or isinstance(rhs, bool):
                raise LogicError("арифметика не применима к логическим значениям")
            lhs = lhs + rhs if arith_op == "+" else lhs - rhs
        return lhs

    def eval_product(self):
        lhs = self.eval_signed()
        while (item := self.current_token()) in (("OP", "*"), ("OP", "/")):
            arith_op = self.next_token()[1]
            rhs = self.eval_signed()
            if isinstance(lhs, bool) or isinstance(rhs, bool):
                raise LogicError("арифметика не применима к логическим значениям")
            if arith_op == "*":
                lhs = lhs * rhs
            else:
                if rhs == 0:
                    raise LogicError("деление на ноль")
                lhs = lhs / rhs
        return lhs

    def eval_signed(self):
        if self.current_token() == ("OP", "+"):
            self.next_token()
            operand = self.eval_signed()
            if isinstance(operand, bool):
                raise LogicError("унарный '+' не применим к логическому значению")
            return +operand
        if self.current_token() == ("OP", "-"):
            self.next_token()
            operand = self.eval_signed()
            if isinstance(operand, bool):
                raise LogicError("унарный '-' не применим к логическому значению")
            return -operand
        return self.eval_primary()

    def eval_primary(self):
        item = self.current_token()
        if item is None:
            raise LogicError("неожиданный конец выражения")
        kind, lexeme = item

        if kind == "BOOL":
            self.next_token()
            return lexeme == "true"

        if kind == "NUM":
            self.next_token()
            if "." not in lexeme and "e" not in lexeme.lower():
                return int(lexeme)
            return float(lexeme)

        if kind == "ID":
            self.next_token()
            if lexeme == "pi":
                return self.context.get("pi", math.pi)
            if lexeme == "e":
                return self.context.get("e", math.e)
            if lexeme not in self.context:
                raise LogicError(f"неизвестная переменная: {lexeme}")
            return self.context[lexeme]

        if item == ("OP", "("):
            self.next_token()
            inner = self.eval_or()
            if self.current_token() != ("OP", ")"):
                raise LogicError("ожидалась закрывающая скобка ')'")
            self.next_token()
            return inner

        raise LogicError(f"неожиданный токен: {lexeme}")


def compute_logic_expression(query: str) -> str:
    formula_str, context = _extract_bindings(query)
    lexemes = _lex_expression(formula_str)
    outcome = _BooleanEvaluator(lexemes, context).run()
    return "true" if outcome else "false"
