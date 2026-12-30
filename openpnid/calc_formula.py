"""0.15.26 — the formula of a calculated variable (CALC), written as in a spreadsheet (point 12 of the list).

    MO = (W_IN - W_OUT) / W_IN * 100
    DENS = if(T > 60; RHO_HOT; RHO_COLD)

One assignment: the alias of the output, '=', an expression. Numbers (3, 0.5, 1e-3, a decimal comma too: 0,5), the aliases of the
inputs and parameters (letters, digits, _; not starting with a digit), + - * / ^ (power), parentheses, the comparisons
< <= > >= = <> inside if(), and the functions sqrt exp ln log10 min max abs if — arguments separated by ';' (as in LibreOffice)
or ','. A parser of our own (no eval): parse() returns the tree and the names used, or a FormulaError with the position;
evaluate() computes it, for the tests and a check by hand.
"""
from __future__ import annotations

import math
import re

from .i18n import _

FUNCTIONS = {"sqrt": (1, 1), "exp": (1, 1), "ln": (1, 1), "log10": (1, 1), "abs": (1, 1), "min": (1, 99), "max": (1, 99), "if": (3, 3)}
ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?)|(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<op><=|>=|<>|[-+*/^()<>=;,]))")


class FormulaError(ValueError):
    def __init__(self, message: str, pos: int):
        super().__init__(message)
        self.pos = pos


def _tokens(text: str) -> list[tuple[str, str, int]]:
    out, i = [], 0
    while i < len(text):
        if text[i:].strip() == "":
            break
        m = TOKEN.match(text, i)
        if not m or m.end() == i:
            j = len(text) - len(text[i:].lstrip())
            raise FormulaError(_("'{char}' is not allowed at position {pos}").format(char=text[j], pos=j + 1), j)
        kind = m.lastgroup
        out.append((kind, m.group(kind), m.start(kind)))
        i = m.end()
    out.append(("end", "", len(text)))
    return out


class _Parser:
    def __init__(self, text: str):
        self.t = _tokens(text)
        self.k = 0
        self.names: set[str] = set()

    def peek(self):
        return self.t[self.k]

    def take(self, value=None):
        tok = self.t[self.k]
        if value is not None and tok[1] != value:
            want = value if value else _("the end")
            got = tok[1] or _("the end")
            raise FormulaError(_("'{want}' expected at position {pos}, found '{got}'").format(want=want, pos=tok[2] + 1, got=got), tok[2])
        self.k += 1
        return tok

    def comparison(self):
        left = self.expr()
        if self.peek()[1] in ("<", "<=", ">", ">=", "=", "<>"):
            op = self.take()[1]
            return ("cmp", op, left, self.expr())
        return left

    def expr(self):
        node = self.term()
        while self.peek()[1] in ("+", "-"):
            node = ("bin", self.take()[1], node, self.term())
        return node

    def term(self):
        node = self.unary()
        while self.peek()[1] in ("*", "/"):
            node = ("bin", self.take()[1], node, self.unary())
        return node

    def unary(self):
        if self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            return ("neg", self.unary()) if op == "-" else self.unary()
        return self.power()

    def power(self):
        base = self.atom()
        if self.peek()[1] == "^":
            self.take()
            return ("bin", "^", base, self.unary())          # right-associative, as in a spreadsheet: 2^3^2 = 2^9
        return base

    def atom(self):
        kind, val, pos = self.peek()
        if kind == "num":
            self.take()
            return ("num", float(val.replace(",", ".")))
        if kind == "name":
            self.take()
            if self.peek()[1] == "(":
                fn = val.lower()
                if fn not in FUNCTIONS:
                    raise FormulaError(_("'{name}' is not a function (sqrt, exp, ln, log10, min, max, abs, if)").format(name=val), pos)
                self.take("(")
                args = [self.comparison()]
                while self.peek()[1] in (";", ","):
                    self.take()
                    args.append(self.comparison())
                self.take(")")
                lo, hi = FUNCTIONS[fn]
                if not lo <= len(args) <= hi:
                    raise FormulaError(_("{fn}() takes {n} argument(s), {m} given").format(fn=fn, n=lo if lo == hi else f"{lo}+", m=len(args)), pos)
                return ("fn", fn, args)
            self.names.add(val)
            return ("var", val)
        if val == "(":
            self.take()
            node = self.comparison()
            self.take(")")
            return node
        raise FormulaError(_("a number, an alias or '(' expected at position {pos}, found '{got}'").format(pos=pos + 1, got=val or _("the end")), pos)


def parse(text: str) -> tuple[str, tuple, set[str]]:
    """'OUT = expression' -> (the alias of the output, the tree, the names used on the right). FormulaError when it is not right."""
    text = (text or "").strip()
    if not text:
        raise FormulaError(_("the formula is empty: write OUTPUT = expression"), 0)
    m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(?![=<>])", text)
    if not m:
        raise FormulaError(_("the formula starts with the alias of the output and '=': OUTPUT = expression"), 0)
    p = _Parser(" " * m.end() + text[m.end():])            # positions counted in the whole formula
    tree = p.comparison()
    tok = p.peek()
    if tok[0] != "end":
        raise FormulaError(_("'{got}' at position {pos} is left over").format(got=tok[1], pos=tok[2] + 1), tok[2])
    return m[1], tree, p.names


def evaluate(tree, values: dict) -> float:
    kind = tree[0]
    if kind == "num":
        return tree[1]
    if kind == "var":
        if tree[1] not in values:
            raise KeyError(tree[1])
        return float(values[tree[1]])
    if kind == "neg":
        return -evaluate(tree[1], values)
    if kind == "bin":
        a, b = evaluate(tree[2], values), evaluate(tree[3], values)
        op = tree[1]                                 # 0.16.31 (issue #21): only this operator (all five computed, P/1000 did P ** 1000)
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b if b else math.nan
        if op == "^":
            if a < 0 and not float(b).is_integer():
                return math.nan
            try:
                return a ** b
            except OverflowError:                    # too large: not a number, like a division by zero
                return math.nan
        raise ValueError(op)
    if kind == "cmp":
        a, b = evaluate(tree[2], values), evaluate(tree[3], values)
        return float({"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "=": a == b, "<>": a != b}[tree[1]])
    if kind == "fn":
        fn, args = tree[1], tree[2]
        if fn == "if":
            return evaluate(args[1], values) if evaluate(args[0], values) else evaluate(args[2], values)
        xs = [evaluate(a, values) for a in args]
        f = {"sqrt": lambda: math.sqrt(xs[0]) if xs[0] >= 0 else math.nan, "exp": lambda: math.exp(xs[0]),
             "ln": lambda: math.log(xs[0]) if xs[0] > 0 else math.nan, "log10": lambda: math.log10(xs[0]) if xs[0] > 0 else math.nan,
             "abs": lambda: abs(xs[0]), "min": lambda: min(xs), "max": lambda: max(xs)}[fn]
        return f()
    raise ValueError(kind)


def check(text: str, output: str, inputs: list[str]) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the formula of a CALC with the alias of its output and the aliases of its inputs and parameters:
    the output on the left, every name on the right defined; an input not used is a warning."""
    try:
        left, _tree, names = parse(text)
    except FormulaError as e:
        return [_("formula: {message}").format(message=e)], []
    errors, warnings = [], []
    if output and left != output:
        errors.append(_("formula: the left of '=' is {left}, the alias of the output is {output}").format(left=left, output=output))
    if not output:
        errors.append(_("formula: give the output its alias ({left}, the left of '=')").format(left=left))
    undefined = sorted(names - set(inputs))
    if undefined:
        errors.append(_("formula: {names} not defined — add them to the inputs (a signal or a parameter)").format(names=", ".join(undefined)))
    unused = [a for a in inputs if a not in names]
    if unused:
        warnings.append(_("formula: input(s) not used: {names}").format(names=", ".join(unused)))
    return errors, warnings
