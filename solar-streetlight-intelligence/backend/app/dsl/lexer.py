"""Hand-written lexer. No regular-expression parsing: a character-by-character scanner."""
from dataclasses import dataclass

from .errors import DslError, DslSyntaxError

MAX_SOURCE_CHARS = 2000
MAX_TOKENS = 400
KEYWORDS = {"WHEN", "FOR", "THEN", "AND", "OR", "NOT", "TRUE", "FALSE"}
DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
OPS2 = {"<=", ">=", "==", "!="}
OPS1 = set("+-*/%<>!")


def _digit(c: str) -> bool:      # ASCII only: str.isdigit() accepts characters such as '²' that float() rejects
    return "0" <= c <= "9"


def _alpha(c: str) -> bool:
    return "a" <= c <= "z" or "A" <= c <= "Z"


@dataclass(frozen=True)
class Token:
    kind: str          # NUMBER DURATION STRING IDENT KW OP LPAREN RPAREN COMMA EOF
    value: object
    line: int
    col: int
    length: int


def tokenize(src: str) -> list[Token]:
    if len(src) > MAX_SOURCE_CHARS:
        raise DslSyntaxError(DslError(f"rule source exceeds {MAX_SOURCE_CHARS} characters", 1, 1))
    toks: list[Token] = []
    i, line, col, n = 0, 1, 1, len(src)

    def err(msg, ln, cl, ln_len=1):
        raise DslSyntaxError(DslError(msg, ln, cl, ln_len))

    while i < n:
        c = src[i]
        if c == "\n":
            i, line, col = i + 1, line + 1, 1
        elif c in " \t\r":
            i, col = i + 1, col + 1
        elif c == "#":
            while i < n and src[i] != "\n":
                i, col = i + 1, col + 1
        elif _digit(c):
            start, scol = i, col
            while i < n and _digit(src[i]):
                i, col = i + 1, col + 1
            if i < n and src[i] == "." and i + 1 < n and _digit(src[i + 1]):
                i, col = i + 1, col + 1
                while i < n and _digit(src[i]):
                    i, col = i + 1, col + 1
            num = float(src[start:i])
            if num == float("inf"):
                err("numeric literal is too large", line, scol, i - start)
            ustart = i
            while i < n and (_alpha(src[i]) or src[i] == "_"):
                i, col = i + 1, col + 1
            unit = src[ustart:i]
            if unit:
                if unit not in DURATION_UNITS:
                    err(f"unknown unit suffix {unit!r}; durations use s, m, h or d", line, scol, i - start)
                toks.append(Token("DURATION", num * DURATION_UNITS[unit], line, scol, i - start))
            else:
                toks.append(Token("NUMBER", num, line, scol, i - start))
        elif _alpha(c) or c == "_":
            start, scol = i, col
            while i < n and (_alpha(src[i]) or _digit(src[i]) or src[i] == "_"):
                i, col = i + 1, col + 1
            word = src[start:i]
            up = word.upper()
            toks.append(Token("KW", up, line, scol, i - start) if up in KEYWORDS
                        else Token("IDENT", word, line, scol, i - start))
        elif c in "\"\'":
            start, scol, q = i, col, c
            i, col = i + 1, col + 1
            while i < n and src[i] != q and src[i] != "\n":
                i, col = i + 1, col + 1
            if i >= n or src[i] != q:
                err("unterminated string literal", line, scol, i - start)
            toks.append(Token("STRING", src[start + 1:i], line, scol, i - start + 1))
            i, col = i + 1, col + 1
        elif c == "(":
            toks.append(Token("LPAREN", c, line, col, 1)); i, col = i + 1, col + 1
        elif c == ")":
            toks.append(Token("RPAREN", c, line, col, 1)); i, col = i + 1, col + 1
        elif c == ",":
            toks.append(Token("COMMA", c, line, col, 1)); i, col = i + 1, col + 1
        elif src[i:i + 2] in OPS2:
            toks.append(Token("OP", src[i:i + 2], line, col, 2)); i, col = i + 2, col + 2
        elif c == "=":
            err("single '=' is not an operator; use '=='", line, col)
        elif c in OPS1:
            toks.append(Token("OP", c, line, col, 1)); i, col = i + 1, col + 1
        else:
            err(f"unexpected character {c!r}", line, col)
        if len(toks) > MAX_TOKENS:
            err(f"rule exceeds {MAX_TOKENS} tokens", line, col)
    toks.append(Token("EOF", None, line, col, 0))
    return toks
