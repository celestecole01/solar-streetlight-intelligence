import logging
from dataclasses import dataclass

from . import ast as A
from . import semantics
from .errors import DslError, DslSyntaxError
from .parser import MAX_DEPTH, parse


log = logging.getLogger(__name__)


@dataclass
class CompiledRule:
    rule: A.Rule | None
    errors: list[DslError]

    @property
    def valid(self) -> bool:
        return self.rule is not None and not self.errors


def compile_rule(source: str) -> CompiledRule:
    try:
        return _compile(source)
    except Exception:                                   # a defect in the compiler must not become an HTTP 500
        log.exception("unexpected DSL compiler failure")
        return CompiledRule(None, [DslError("internal compiler error; the rule was not accepted", 1, 1)])


def _compile(source: str) -> CompiledRule:
    try:
        rule = parse(source)
    except DslSyntaxError as e:
        return CompiledRule(None, [e.error])
    if A.depth(rule) > MAX_DEPTH + 2:                 # before type checking, which recurses over the tree
        return CompiledRule(None, [DslError(f"expression tree deeper than {MAX_DEPTH}", rule.pos.line, rule.pos.col)])
    errs = semantics.check(rule)
    return CompiledRule(rule if not errs else None, errs)


def validate_source(source: str) -> dict:
    c = compile_rule(source)
    out = {"valid": c.valid, "errors": [e.to_dict() for e in c.errors], "ast_summary": None}
    if c.rule is not None:
        nodes = list(A.walk(c.rule))
        out["ast_summary"] = {
            "fault_type": c.rule.fault_type, "severity": c.rule.severity, "for_sec": c.rule.for_sec,
            "node_count": len(nodes), "depth": A.depth(c.rule),
            "fields_used": sorted({n.name for n in nodes if isinstance(n, A.Ident)}),
            "ast": A.node_to_dict(c.rule)}
    return out
