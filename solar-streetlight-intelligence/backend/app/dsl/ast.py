from dataclasses import dataclass, field


@dataclass(frozen=True)
class Pos:
    line: int
    col: int
    length: int = 1


@dataclass(frozen=True)
class Num:
    value: float
    pos: Pos


@dataclass(frozen=True)
class Str:
    value: str
    pos: Pos


@dataclass(frozen=True)
class Bool:
    value: bool
    pos: Pos


@dataclass(frozen=True)
class Ident:
    name: str
    pos: Pos


@dataclass(frozen=True)
class Unary:
    op: str            # '-', 'NOT'
    operand: object
    pos: Pos


@dataclass(frozen=True)
class Binary:
    op: str
    left: object
    right: object
    pos: Pos


@dataclass(frozen=True)
class Rule:
    condition: object
    for_sec: float
    fault_type: str
    severity: str
    pos: Pos = field(default_factory=lambda: Pos(1, 1))


def node_to_dict(n) -> dict:
    if isinstance(n, Num): return {"type": "num", "value": n.value}
    if isinstance(n, Str): return {"type": "str", "value": n.value}
    if isinstance(n, Bool): return {"type": "bool", "value": n.value}
    if isinstance(n, Ident): return {"type": "field", "name": n.name}
    if isinstance(n, Unary): return {"type": "unary", "op": n.op, "operand": node_to_dict(n.operand)}
    if isinstance(n, Binary):
        return {"type": "binary", "op": n.op, "left": node_to_dict(n.left), "right": node_to_dict(n.right)}
    if isinstance(n, Rule):
        return {"type": "rule", "condition": node_to_dict(n.condition), "for_sec": n.for_sec,
                "fault_type": n.fault_type, "severity": n.severity}
    raise TypeError(type(n).__name__)


def walk(n):
    yield n
    if isinstance(n, Unary):
        yield from walk(n.operand)
    elif isinstance(n, Binary):
        yield from walk(n.left); yield from walk(n.right)
    elif isinstance(n, Rule):
        yield from walk(n.condition)


def depth(n) -> int:
    if isinstance(n, Unary): return 1 + depth(n.operand)
    if isinstance(n, Binary): return 1 + max(depth(n.left), depth(n.right))
    if isinstance(n, Rule): return 1 + depth(n.condition)
    return 1
