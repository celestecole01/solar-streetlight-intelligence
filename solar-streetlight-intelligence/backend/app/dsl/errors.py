from dataclasses import dataclass


@dataclass(frozen=True)
class DslError:
    message: str
    line: int
    column: int
    length: int = 1

    def to_dict(self) -> dict:
        return {"message": self.message, "line": self.line, "column": self.column, "length": self.length}


class DslSyntaxError(Exception):
    def __init__(self, error: DslError):
        super().__init__(error.message)
        self.error = error


class EvaluationLimitError(Exception):
    pass
