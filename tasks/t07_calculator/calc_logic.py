import re

TOKEN = re.compile(
    r"(?P<num>(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё_0-9]*)"
    r"|(?P<op><=|>=|==|!=|<|>|\(|\)|-|\+)"
)
COMPARE = ("<", "<=", ">", ">=", "==", "!=")


def makenumber(text):
    if "." in text or "e" in text or "E" in text:
        x = float(text)
        if x == float("inf"):
            raise ValueError("число слишком большое")
        return x
    if len(text) > 1100:
        raise ValueError("число слишком большое")
    return int(text)


def tokenize(text):
    tokens = []
    pos = 0
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        m = TOKEN.match(text, pos)
        if m is None:
            raise ValueError("недопустимый символ «" + text[pos] + "»")
        if m.group("num") is not None:
            tokens.append(("num", m.group("num")))
        elif m.group("name") is not None:
            word = m.group("name")
            if word.lower() in ("and", "or", "not", "true", "false"):
                tokens.append(("kw", word.lower()))
            else:
                tokens.append(("name", word))
        else:
            tokens.append(("op", m.group("op")))
        pos = m.end()
    return tokens


class Parser:
    def __init__(self, tokens, variables):
        self.tokens = tokens
        self.variables = variables
        self.pos = 0

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return ("end", "")

    def needbool(self, x):
        if type(x) is not bool:
            raise ValueError("AND, OR и NOT работают только с логическими значениями")
        return x

    def orexpr(self):
        left = self.andexpr()
        while self.peek() == ("kw", "or"):
            self.pos += 1
            right = self.andexpr()
            left = self.needbool(left) or self.needbool(right)
        return left

    def andexpr(self):
        left = self.notexpr()
        while self.peek() == ("kw", "and"):
            self.pos += 1
            right = self.notexpr()
            left = self.needbool(left) and self.needbool(right)
        return left

    def notexpr(self):
        if self.peek() == ("kw", "not"):
            self.pos += 1
            return not self.needbool(self.notexpr())
        return self.compare()

    def compare(self):
        left = self.primary()
        kind, value = self.peek()
        if kind == "op" and value in COMPARE:
            self.pos += 1
            right = self.primary()
            leftbool = type(left) is bool
            rightbool = type(right) is bool
            if leftbool != rightbool:
                raise ValueError("нельзя сравнивать число с логическим значением")
            if leftbool and value not in ("==", "!="):
                raise ValueError("логические значения сравниваются только через == и !=")
            if value == "<":
                return left < right
            if value == "<=":
                return left <= right
            if value == ">":
                return left > right
            if value == ">=":
                return left >= right
            if value == "==":
                return left == right
            return left != right
        return left

    def primary(self):
        kind, value = self.peek()
        if kind == "op" and (value == "-" or value == "+"):
            self.pos += 1
            x = self.primary()
            if type(x) is bool:
                raise ValueError("знак можно ставить только перед числом")
            if value == "-":
                return -x
            return x
        if kind == "op" and value == "(":
            self.pos += 1
            x = self.orexpr()
            if self.peek() != ("op", ")"):
                raise ValueError("не хватает закрывающей скобки")
            self.pos += 1
            return x
        if kind == "num":
            self.pos += 1
            return makenumber(value)
        if kind == "kw" and value == "true":
            self.pos += 1
            return True
        if kind == "kw" and value == "false":
            self.pos += 1
            return False
        if kind == "name":
            self.pos += 1
            if value not in self.variables:
                raise ValueError("не задано значение переменной «" + value + "» (после «где»)")
            return self.variables[value]
        raise ValueError("ожидалось число, true/false, переменная или скобка")


def evaluate(text, variables):
    tokens = tokenize(text)
    parser = Parser(tokens, variables)
    result = parser.orexpr()
    if parser.pos < len(tokens):
        raise ValueError("лишние символы в логическом выражении")
    if type(result) is not bool:
        raise ValueError("результат не является логическим значением")
    return result
