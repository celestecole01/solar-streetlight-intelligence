"""Recursive-descent parser.

  rule   := WHEN expr [FOR duration] THEN IDENT ',' SEVERITY
  expr   := and (OR and)*          and := not (AND not)*
  not    := (NOT | '!') not | cmp  cmp := add [(< <= > >= == !=) add]     (non-associative)
  add    := mul (('+'|'-') mul)*   mul := unary (('*'|'/'|'%') unary)*
  unary  := '-' unary | primary    primary := NUMBER | STRING | TRUE | FALSE | IDENT | '(' expr ')'
"""
from . import ast as A
from .errors import DslError, DslSyntaxError
from .lexer import Token, tokenize

MAX_DEPTH = 24
SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
CMP_OPS = {"<", "<=", ">", ">=", "==", "!="}


class Parser:
    def __init__(self, tokens: list[Token]):
        self.t, self.i, self.depth = tokens, 0, 0

    @property
    def cur(self) -> Token:
        return self.t[self.i]

    def fail(self, msg: str, tok: Token | None = None):
        tok = tok or self.cur
        raise DslSyntaxError(DslError(msg, tok.line, tok.col, max(tok.length, 1)))

    def is_kw(self, kw: str) -> bool:
        return self.cur.kind == "KW" and self.cur.value == kw

    def is_op(self, *ops: str) -> bool:
        return self.cur.kind == "OP" and self.cur.value in ops

    def advance(self) -> Token:
        tok = self.cur
        self.i += 1
        return tok

    def enter(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            self.fail(f"expression nesting deeper than {MAX_DEPTH}")

    def parse_rule(self) -> A.Rule:
        first = self.cur
        if not self.is_kw("WHEN"):
            self.fail("a rule must start with WHEN")
        self.advance()
        cond = self.expr()
        for_sec = 0.0
        if self.is_kw("FOR"):
            self.advance()
            if self.cur.kind != "DURATION":
                self.fail("expected a duration such as 15m after FOR")
            for_sec = float(self.advance().value)
        if not self.is_kw("THEN"):
            self.fail("expected THEN after the condition")
        self.advance()
        if self.cur.kind != "IDENT":
            self.fail("expected a fault name after THEN, e.g. FAULT_LOW_BATTERY")
        fault = self.advance().value.upper()
        if self.cur.kind != "COMMA":
            self.fail("expected ',' followed by a severity (LOW, MEDIUM, HIGH or CRITICAL)")
        self.advance()
        if self.cur.kind != "IDENT" or self.cur.value.upper() not in SEVERITIES:
            self.fail("severity must be LOW, MEDIUM, HIGH or CRITICAL")
        sev = self.advance().value.upper()
        if self.cur.kind != "EOF":
            self.fail("unexpected input after the severity")
        return A.Rule(cond, for_sec, fault, sev, A.Pos(first.line, first.col))

    def pos(self, tok: Token) -> A.Pos:
        return A.Pos(tok.line, tok.col, max(tok.length, 1))

    def expr(self):
        self.enter()
        left = self.and_()
        while self.is_kw("OR"):
            tok = self.advance()
            left = A.Binary("OR", left, self.and_(), self.pos(tok))
        self.depth -= 1
        return left

    def and_(self):
        left = self.not_()
        while self.is_kw("AND"):
            tok = self.advance()
            left = A.Binary("AND", left, self.not_(), self.pos(tok))
        return left

    def not_(self):
        if self.is_kw("NOT") or self.is_op("!"):
            tok = self.advance()
            self.enter()
            node = A.Unary("NOT", self.not_(), self.pos(tok))
            self.depth -= 1
            return node
        return self.cmp()

    def cmp(self):
        left = self.add()
        if self.is_op(*CMP_OPS):
            tok = self.advance()
            right = self.add()
            if self.is_op(*CMP_OPS):
                self.fail("comparisons cannot be chained; combine them with AND")
            return A.Binary(tok.value, left, right, self.pos(tok))
        return left

    def add(self):
        left = self.mul()
        while self.is_op("+", "-"):
            tok = self.advance()
            left = A.Binary(tok.value, left, self.mul(), self.pos(tok))
        return left

    def mul(self):
        left = self.unary()
        while self.is_op("*", "/", "%"):
            tok = self.advance()
            left = A.Binary(tok.value, left, self.unary(), self.pos(tok))
        return left

    def unary(self):
        if self.is_op("-"):
            tok = self.advance()
            self.enter()
            node = A.Unary("-", self.unary(), self.pos(tok))
            self.depth -= 1
            return node
        return self.primary()

    def primary(self):
        tok = self.cur
        if tok.kind == "NUMBER":
            self.advance(); return A.Num(tok.value, self.pos(tok))
        if tok.kind == "STRING":
            self.advance(); return A.Str(tok.value, self.pos(tok))
        if tok.kind == "KW" and tok.value in ("TRUE", "FALSE"):
            self.advance(); return A.Bool(tok.value == "TRUE", self.pos(tok))
        if tok.kind == "IDENT":
            self.advance()
            if self.cur.kind == "LPAREN":
                self.fail("function calls are not allowed in rules", self.cur)
            return A.Ident(tok.value.lower(), self.pos(tok))
        if tok.kind == "LPAREN":
            self.advance()
            self.enter()
            inner = self.expr()
            self.depth -= 1
            if self.cur.kind != "RPAREN":
                self.fail("missing closing ')'")
            self.advance()
            return inner
        if tok.kind == "DURATION":
            self.fail("duration literals are only allowed after FOR")
        if tok.kind == "EOF":
            self.fail("unexpected end of rule; expected a value or field")
        self.fail(f"unexpected {tok.value!r}")


def parse(src: str) -> A.Rule:
    return Parser(tokenize(src)).parse_rule()
