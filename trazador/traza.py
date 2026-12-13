from .entorno import UserFunction
from .errores import ExecutionError

MAX_STEPS = 10000
MAX_SAFE_JSON_INTEGER = 2 ** 53


def serialize_value(value, visiting=None):
    visiting = visiting if visiting is not None else set()
    if value is None:
        return {"type": "none", "value": None}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int):
        if abs(value) < MAX_SAFE_JSON_INTEGER:
            return {"type": "int", "value": value}
        return {"type": "int", "value": str(value)}
    if isinstance(value, str):
        return {"type": "str", "value": value}
    if isinstance(value, range):
        return {"type": "range", "value": str(value)}
    if isinstance(value, UserFunction):
        return {"type": "function", "value": value.signature()}
    if isinstance(value, list):
        if id(value) in visiting:
            return {"type": "cycle", "value": "[...]"}
        visiting.add(id(value))
        items = [serialize_value(item, visiting) for item in value]
        visiting.discard(id(value))
        return {"type": "list", "value": items}
    return {"type": "unknown", "value": repr(value)}


def serialize_variables(variables):
    return {name: serialize_value(value) for name, value in variables.items()}


def serialize_frame(frame):
    return {
        "function": frame.function_name,
        "line": frame.line,
        "locals": serialize_variables(frame.variables),
        "returnValue": serialize_value(frame.return_value) if frame.has_returned else None,
    }


class Tracer:
    def __init__(self, source):
        self.source = source
        self.steps = []
        self.output_parts = []

    def write_output(self, text):
        self.output_parts.append(text)

    def output(self):
        return "".join(self.output_parts)

    def record(self, event, line, environment, error=None):
        if error is None and len(self.steps) >= MAX_STEPS:
            raise ExecutionError(
                f"se superó el límite de {MAX_STEPS} pasos; revise si hay un ciclo infinito", line
            )
        environment.current_frame().line = line
        self.steps.append({
            "step": len(self.steps) + 1,
            "line": line,
            "event": event,
            "globals": serialize_variables(environment.global_frame.variables),
            "stack": [serialize_frame(frame) for frame in environment.call_stack],
            "output": self.output(),
            "error": error,
        })

    def to_dict(self):
        return {"source": self.source, "steps": self.steps}
