import math
import re
from decimal import Decimal, getcontext, ROUND_HALF_UP

getcontext().prec = 700

LIMIT = 10 ** 1000
TOKEN = re.compile(
    r"(?P<num>(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"|(?P<name>[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё_0-9]*)"
    r"|(?P<op>\*\*|[-+*/^(),])"
)


def makenumber(text):
    # целое остаётся целым, всё с точкой или e - дробное
    if "." in text or "e" in text or "E" in text:
        x = float(text)
        if math.isinf(x):
            raise ValueError("число слишком большое")
        return x
    if len(text) > 1100:
        raise ValueError("число слишком большое")
    n = int(text)
    if abs(n) >= LIMIT:
        raise ValueError("число слишком большое (должно быть меньше 10^1000)")
    return n


def check(x):
    if type(x) is float:
        if math.isinf(x) or math.isnan(x):
            raise ValueError("результат слишком велик или не определён")
    elif type(x) is int:
        if abs(x) >= LIMIT:
            raise ValueError("число слишком большое (должно быть меньше 10^1000)")
    return x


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
            tokens.append(("name", m.group("name")))
        else:
            op = m.group("op")
            if op == "**":
                op = "^"
            tokens.append(("op", op))
        pos = m.end()
    return tokens


def power(a, b):
    if a == 0 and b == 0:
        raise ValueError("0 в степени 0 не определено")
    if a == 0 and b < 0:
        raise ValueError("деление на ноль (0 в отрицательной степени)")
    if type(a) is int and type(b) is int:
        if a in (0, 1, -1):
            if b >= 0:
                return a ** b
            return 1 / (a ** (-b))
        n = abs(b)
        if n * math.log10(abs(a)) > 1000.01:
            raise ValueError("число слишком большое (должно быть меньше 10^1000)")
        result = a ** n
        if b >= 0:
            return check(result)
        return check(1 / result)
    try:
        result = math.pow(float(a), float(b))
    except (ValueError, OverflowError):
        raise ValueError("степень не определена или результат слишком велик")
    return check(result)


def callfunction(name, args):
    n = len(args)
    if name in ("sqrt", "ln", "abs", "sin", "cos", "tan", "exp"):
        if n != 1:
            raise ValueError("функция " + name + " принимает ровно 1 аргумент")
        x = args[0]
        if name == "sqrt":
            if x < 0:
                raise ValueError("корень извлекается только из неотрицательных чисел")
            return math.sqrt(x)
        if name == "ln":
            if x <= 0:
                raise ValueError("логарифм определён только для положительных чисел")
            return math.log(x)
        if name == "abs":
            return abs(x)
        if name == "exp":
            return math.exp(x)
        if name == "tan" and abs(math.cos(x)) < 1e-12:
            raise ValueError("тангенс в этой точке не определён")
        if name == "sin":
            r = math.sin(x)
        elif name == "cos":
            r = math.cos(x)
        else:
            r = math.tan(x)
        if abs(r) < 1e-12:
            r = 0.0
        return r
    if name == "log":
        if n != 1 and n != 2:
            raise ValueError("log принимает 1 или 2 аргумента")
        x = args[0]
        if x <= 0:
            raise ValueError("логарифм определён только для положительных чисел")
        if n == 1:
            return math.log10(x)
        base = args[1]
        if base <= 0 or base == 1:
            raise ValueError("основание логарифма должно быть положительным и не равным 1")
        return math.log(x) / math.log(base)
    raise ValueError("неизвестная функция " + name)


class Parser:
    def __init__(self, tokens, variables):
        self.tokens = tokens
        self.variables = variables
        self.pos = 0

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return ("end", "")

    def expr(self):
        left = self.term()
        while True:
            kind, value = self.peek()
            if kind == "op" and (value == "+" or value == "-"):
                self.pos += 1
                right = self.term()
                if value == "+":
                    left = check(left + right)
                else:
                    left = check(left - right)
            else:
                return left

    def term(self):
        left = self.unary()
        while True:
            kind, value = self.peek()
            if kind == "op" and (value == "*" or value == "/"):
                self.pos += 1
                right = self.unary()
                if value == "*":
                    left = check(left * right)
                else:
                    if right == 0:
                        raise ValueError("деление на ноль")
                    left = check(left / right)
            else:
                return left

    def unary(self):
        kind, value = self.peek()
        if kind == "op" and (value == "-" or value == "+"):
            self.pos += 1
            x = self.unary()
            if value == "-":
                return check(-x)
            return x
        return self.power()

    def power(self):
        base = self.atom()
        kind, value = self.peek()
        if kind == "op" and value == "^":
            self.pos += 1
            exponent = self.unary()
            return power(base, exponent)
        return base

    def atom(self):
        kind, value = self.peek()
        if kind == "num":
            self.pos += 1
            return makenumber(value)
        if kind == "op" and value == "(":
            self.pos += 1
            x = self.expr()
            k, v = self.peek()
            if not (k == "op" and v == ")"):
                raise ValueError("не хватает закрывающей скобки")
            self.pos += 1
            return x
        if kind == "name":
            self.pos += 1
            k, v = self.peek()
            if k == "op" and v == "(":
                self.pos += 1
                args = []
                k, v = self.peek()
                if k == "op" and v == ")":
                    self.pos += 1
                else:
                    while True:
                        args.append(self.expr())
                        k, v = self.peek()
                        self.pos += 1
                        if k == "op" and v == ",":
                            continue
                        if k == "op" and v == ")":
                            break
                        raise ValueError("в вызове функции ожидалась «,» или «)»")
                return check(callfunction(value, args))
            if value in self.variables:
                return self.variables[value]
            if value == "pi":
                return math.pi
            if value == "e":
                return math.e
            raise ValueError("неизвестная переменная «" + value + "» (значения задаются после «где»)")
        raise ValueError("ожидалось число, переменная или выражение в скобках")


def evaluate(text, variables):
    for name in variables:
        if type(variables[name]) is bool:
            raise ValueError("значение переменной " + name + " должно быть числом")
    tokens = tokenize(text)
    parser = Parser(tokens, variables)
    try:
        result = parser.expr()
        if parser.pos < len(tokens):
            raise ValueError("лишние символы в выражении")
    except OverflowError:
        raise ValueError("число слишком велико")
    except ZeroDivisionError:
        raise ValueError("деление на ноль")
    return result


def formatnumber(x, prec, plain=False):
    if type(x) is int:
        return str(x)
    d = Decimal(repr(x))
    if d == 0:
        return "0.0"
    step = Decimal(1).scaleb(-prec)
    if not plain and (abs(x) >= 1e15 or abs(x) < 1e-6):
        e = d.adjusted()
        m = d.scaleb(-e).quantize(step, rounding=ROUND_HALF_UP)
        if abs(m) >= 10:
            m = m.scaleb(-1)
            e += 1
        s = format(m, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s + "e" + format(e, "+d")
    q = d.quantize(step, rounding=ROUND_HALF_UP)
    if q == 0:
        return "0.0"
    s = format(q, "f")
    if "." in s:
        s = s.rstrip("0")
        if s.endswith("."):
            s += "0"
    else:
        s += ".0"
    return s
