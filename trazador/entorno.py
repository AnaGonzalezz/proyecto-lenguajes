MODULE_NAME = "<módulo>"


class Frame:
    def __init__(self, function_name, variables, line):
        self.function_name = function_name
        self.variables = variables
        self.line = line
        self.return_value = None
        self.has_returned = False


class UserFunction:
    def __init__(self, name, parameters, body, line):
        self.name = name
        self.parameters = parameters
        self.body = body
        self.line = line

    def signature(self):
        return f"{self.name}({', '.join(self.parameters)})"

    def __repr__(self):
        return f"<function {self.name}>"


class ReturnSignal(Exception):
    def __init__(self, value, line):
        super().__init__()
        self.value = value
        self.line = line


class BreakSignal(Exception):
    def __init__(self, line):
        super().__init__()
        self.line = line


class ContinueSignal(Exception):
    def __init__(self, line):
        super().__init__()
        self.line = line


class Environment:
    def __init__(self):
        self.global_frame = Frame(MODULE_NAME, {}, 1)
        self.call_stack = []

    def current_frame(self):
        return self.call_stack[-1] if self.call_stack else self.global_frame

    def is_defined(self, name):
        return name in self.current_frame().variables or name in self.global_frame.variables

    def lookup(self, name):
        frame = self.current_frame()
        if name in frame.variables:
            return frame.variables[name]
        return self.global_frame.variables[name]

    def assign(self, name, value):
        self.current_frame().variables[name] = value
