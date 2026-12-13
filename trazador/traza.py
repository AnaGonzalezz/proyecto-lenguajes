import math
from collections import Counter

from .entorno import UserFunction
from .errores import ExecutionError

DICT_VIEW_TYPES = (type({}.keys()), type({}.values()), type({}.items()))
MAX_STEPS = 10000
MAX_SAFE_JSON_INTEGER = 2 ** 53
MAX_DETAIL_VALUE_LENGTH = 60


def describe_value(value):
    text = repr(value)
    if len(text) > MAX_DETAIL_VALUE_LENGTH:
        return text[:MAX_DETAIL_VALUE_LENGTH - 3] + "..."
    return text


class Tracer:
    def __init__(self, source):
        self.source = source
        self.steps = []
        self.output_parts = []
        self.list_identities = {}
        self.pending_detail = None
        self.line_counts = Counter()
        self.call_counts = Counter()
        self.max_stack_depth = 0

    def write_output(self, text):
        self.output_parts.append(text)

    def output(self):
        return "".join(self.output_parts)

    def explain_next_step(self, detail):
        self.pending_detail = detail

    def list_identity(self, value):
        key = id(value)
        if key not in self.list_identities:
            self.list_identities[key] = (value, len(self.list_identities) + 1)
        return self.list_identities[key][1]

    def serialize_value(self, value, visiting=None):
        visiting = visiting if visiting is not None else set()
        if value is None:
            return {"type": "none", "value": None}
        if isinstance(value, bool):
            return {"type": "bool", "value": value}
        if isinstance(value, int):
            if abs(value) < MAX_SAFE_JSON_INTEGER:
                return {"type": "int", "value": value}
            return {"type": "int", "value": str(value)}
        if isinstance(value, float):
            text = repr(value)
            return {"type": "float", "value": value if math.isfinite(value) else text, "text": text}
        if isinstance(value, str):
            return {"type": "str", "value": value}
        if isinstance(value, tuple):
            return {"type": "tuple", "value": [self.serialize_value(item, visiting) for item in value]}
        if isinstance(value, range):
            return {"type": "range", "value": str(value)}
        if isinstance(value, UserFunction):
            return {"type": "function", "value": value.signature()}
        if isinstance(value, list):
            identity = self.list_identity(value)
            if id(value) in visiting:
                return {"type": "cycle", "value": "[...]", "id": identity}
            visiting.add(id(value))
            items = [self.serialize_value(item, visiting) for item in value]
            visiting.discard(id(value))
            return {"type": "list", "value": items, "id": identity}
        if isinstance(value, DICT_VIEW_TYPES):
            return {"type": "view", "name": type(value).__name__, "value": [self.serialize_value(item, visiting) for item in value]}
        if isinstance(value, dict):
            identity = self.list_identity(value)
            if id(value) in visiting:
                return {"type": "cycle", "value": "{...}", "id": identity}
            visiting.add(id(value))
            pairs = [[self.serialize_value(key, visiting), self.serialize_value(item, visiting)] for key, item in value.items()]
            visiting.discard(id(value))
            return {"type": "dict", "value": pairs, "id": identity}
        return {"type": "unknown", "value": repr(value)}

    def serialize_variables(self, variables):
        return {name: self.serialize_value(value) for name, value in variables.items()}

    def serialize_frame(self, frame):
        return {
            "function": frame.function_name,
            "line": frame.line,
            "locals": self.serialize_variables(frame.variables),
            "returnValue": self.serialize_value(frame.return_value) if frame.has_returned else None,
        }

    def record(self, event, line, environment, error=None, detail=None, column=None):
        if error is None and len(self.steps) >= MAX_STEPS:
            raise ExecutionError(
                f"se superó el límite de {MAX_STEPS} pasos; revise si hay un ciclo infinito", line
            )
        if error is None and self.pending_detail is not None:
            detail = self.pending_detail if detail is None else f"{self.pending_detail}. {detail}"
        self.pending_detail = None
        environment.current_frame().line = line
        if event == "line":
            self.line_counts[line] += 1
        if event == "call":
            self.call_counts[environment.current_frame().function_name] += 1
        self.max_stack_depth = max(self.max_stack_depth, len(environment.call_stack))
        step = {
            "step": len(self.steps) + 1,
            "line": line,
            "event": event,
            "globals": self.serialize_variables(environment.global_frame.variables),
            "stack": [self.serialize_frame(frame) for frame in environment.call_stack],
            "output": self.output(),
            "error": error,
            "detail": detail,
        }
        if column is not None:
            step["column"] = column
        self.steps.append(step)

    def profile(self):
        return {
            "totalSteps": len(self.steps),
            "lineCounts": {str(line): count for line, count in sorted(self.line_counts.items())},
            "callCounts": dict(self.call_counts),
            "maxStackDepth": self.max_stack_depth,
        }

    def to_dict(self):
        return {"source": self.source, "steps": self.steps, "profile": self.profile()}
