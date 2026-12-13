import ast
import difflib
import operator
import sys
import threading

from antlr4.tree.Tree import TerminalNode

from .analisis_estatico import analyze_program, build_parse_tree
from .analizador import parse_expression, parse_program
from .entorno import BreakSignal, ContinueSignal, Environment, Frame, ReturnSignal, UserFunction
from .errores import ExecutionError, PythonSyntaxError, TracerError, UnsupportedError, unsupported_message
from .generado.Python3Parser import Python3Parser
from .generado.Python3ParserVisitor import Python3ParserVisitor
from .subconjunto import DICT_METHODS, LIST_METHODS, PYTHON_BUILTINS, STRING_METHODS, SUPPORTED_METHODS, unsupported_builtin_feature
from .traza import Tracer, describe_value

MAX_EXPONENT = 10000
MAX_CALL_DEPTH = 200
INTERPRETER_STACK_BYTES = 128 * 1024 * 1024
INTERPRETER_RECURSION_LIMIT = 200000

TYPE_NAMES = {
    bool: "bool",
    int: "int",
    float: "float",
    str: "str",
    list: "list",
    tuple: "tuple",
    dict: "dict",
    range: "range",
    type(None): "NoneType",
    UserFunction: "function",
}

BINARY_OPERATIONS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "//": operator.floordiv,
    "%": operator.mod,
    "**": operator.pow,
    "/": operator.truediv,
}

AUGMENTED_OPERATIONS = {
    "+=": ("+", operator.iadd),
    "-=": ("-", operator.sub),
    "*=": ("*", operator.imul),
    "//=": ("//", operator.floordiv),
    "%=": ("%", operator.mod),
    "**=": ("**", operator.pow),
    "/=": ("/", operator.truediv),
}

UNBOUND = object()
QUOTES = ("'", '"')
TRIPLE_QUOTES = ('"""', "'''")
INDEXABLE_TYPES = (list, str, range, tuple)
DICT_VIEW_TYPES = (type({}.keys()), type({}.values()), type({}.items()))
ITERABLE_TYPES = (list, str, range, tuple, dict) + DICT_VIEW_TYPES
SLICEABLE_TYPES = (list, str, tuple)
NUMBER_TYPES = (int, float)

CONTAINER_DESCRIPTIONS = {
    list: "la lista",
    str: "el str",
    range: "el range",
    tuple: "la tupla",
}

LIST_METHOD_ARITY = {
    "append": (1, 1), "pop": (0, 1), "insert": (2, 2), "remove": (1, 1), "index": (1, 1),
    "count": (1, 1), "reverse": (0, 0), "extend": (1, 1),
}
STRING_METHOD_ARITY = {
    "upper": (0, 0), "lower": (0, 0), "title": (0, 0), "isdigit": (0, 0), "strip": (0, 1), "split": (0, 1),
    "join": (1, 1), "replace": (2, 2), "find": (1, 1), "count": (1, 1), "startswith": (1, 1), "endswith": (1, 1),
}
DICT_METHOD_ARITY = {"get": (1, 2), "keys": (0, 0), "values": (0, 0), "items": (0, 0), "pop": (1, 2)}

COMPARISONS = {
    "<": operator.lt,
    ">": operator.gt,
    "==": operator.eq,
    ">=": operator.ge,
    "<=": operator.le,
    "!=": operator.ne,
    "is": operator.is_,
    "isnot": operator.is_not,
}


def type_name(value):
    return TYPE_NAMES.get(type(value), type(value).__name__)


def is_token(node, text=None):
    return isinstance(node, TerminalNode) and (text is None or node.getText() == text)


def has_comma(ctx):
    return any(is_token(child, ",") for child in ctx.getChildren())


def expression_items(ctx):
    return [child for child in ctx.getChildren() if not is_token(child)]


class Interpreter(Python3ParserVisitor):
    def __init__(self, tracer):
        self.tracer = tracer
        self.environment = Environment()
        self.builtins = {
            "print": self.builtin_print,
            "len": self.builtin_len,
            "range": self.builtin_range,
            "str": self.builtin_str,
            "int": self.builtin_int,
            "float": self.builtin_float,
            "bool": self.builtin_bool,
            "abs": self.builtin_abs,
            "max": self.builtin_max,
            "min": self.builtin_min,
            "sum": self.builtin_sum,
            "sorted": self.builtin_sorted,
            "reversed": self.builtin_reversed,
            "enumerate": self.builtin_enumerate,
            "zip": self.builtin_zip,
            "list": self.builtin_list,
            "tuple": self.builtin_tuple,
            "round": self.builtin_round,
        }

    def unsupported(self, ctx, feature):
        raise UnsupportedError(
            unsupported_message(feature), ctx.start.line, ctx.start.column + 1
        )

    def fail(self, ctx, message):
        raise ExecutionError(message, ctx.start.line, ctx.start.column + 1)

    def source_text(self, ctx):
        return self.tracer.source[ctx.start.start:ctx.stop.stop + 1]

    def explain_condition(self, condition, value):
        verdict = "verdadera" if value else "falsa"
        text = f"La condición «{self.source_text(condition)}» es {verdict}"
        if not isinstance(value, bool):
            text += f" (su valor es {describe_value(value)})"
        return text

    def suggest_name(self, name):
        candidates = set(self.environment.current_frame().variables)
        candidates.update(self.environment.global_frame.variables)
        candidates.update(self.builtins)
        matches = difflib.get_close_matches(name, sorted(candidates), n=1, cutoff=0.6)
        return f". ¿Quiso decir '{matches[0]}'?" if matches else ""

    def record_line(self, line):
        self.tracer.record("line", line, self.environment)

    def run(self, tree):
        try:
            self.visit(tree)
        except BreakSignal as signal:
            raise ExecutionError("'break' solo puede usarse dentro de un ciclo", signal.line)
        except ContinueSignal as signal:
            raise ExecutionError("'continue' solo puede usarse dentro de un ciclo", signal.line)
        if self.tracer.steps:
            self.tracer.record(
                "return", self.environment.global_frame.line, self.environment, detail="Fin del programa"
            )

    def visitChildren(self, node):
        self.unsupported(node, "Esta construcción")

    def visitFile_input(self, ctx):
        for statement in ctx.stmt():
            self.visit(statement)

    def visitStmt(self, ctx):
        return self.visit(ctx.getChild(0))

    def visitCompound_stmt(self, ctx):
        return self.visit(ctx.getChild(0))

    def visitSimple_stmts(self, ctx):
        for statement in ctx.simple_stmt():
            self.record_line(statement.start.line)
            self.visit(statement.getChild(0))

    def visitFlow_stmt(self, ctx):
        return self.visit(ctx.getChild(0))

    def visitPass_stmt(self, ctx):
        return None

    def visitBreak_stmt(self, ctx):
        raise BreakSignal(ctx.start.line)

    def visitContinue_stmt(self, ctx):
        raise ContinueSignal(ctx.start.line)

    def visitDel_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'del'")

    def visitImport_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'import'")

    def visitGlobal_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'global'")

    def visitNonlocal_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'nonlocal'")

    def visitAssert_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'assert'")

    def visitRaise_stmt(self, ctx):
        self.unsupported(ctx, "Las excepciones ('raise')")

    def visitYield_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'yield'")

    def visitReturn_stmt(self, ctx):
        if not self.environment.call_stack:
            self.fail(ctx, "'return' solo puede usarse dentro de una función")
        value = self.evaluate_expression_list(ctx.testlist()) if ctx.testlist() is not None else None
        raise ReturnSignal(value, ctx.start.line)

    def visitFuncdef(self, ctx):
        self.record_line(ctx.start.line)
        if self.environment.call_stack:
            self.unsupported(ctx, "Las funciones definidas dentro de otras funciones")
        if ctx.test() is not None:
            self.unsupported(ctx, "Las anotaciones de tipo")
        name = ctx.name().getText()
        parameters = self.parse_parameters(ctx.parameters())
        self.environment.assign(name, UserFunction(name, parameters, ctx.block(), ctx.start.line))

    def parse_parameters(self, ctx):
        arguments = ctx.typedargslist()
        if arguments is None:
            return []
        names = []
        for child in arguments.getChildren():
            if is_token(child, ","):
                continue
            if is_token(child) or not isinstance(child, Python3Parser.TfpdefContext):
                self.unsupported(arguments, "Los parámetros con valores por defecto, '*' o '**'")
            if child.test() is not None:
                self.unsupported(child, "Las anotaciones de tipo")
            name = child.name().getText()
            if name in names:
                self.fail(child, f"el parámetro '{name}' está repetido")
            names.append(name)
        return names

    def call_user_function(self, ctx, function, arguments):
        if len(arguments) != len(function.parameters):
            self.fail(
                ctx,
                f"{function.name}() espera {len(function.parameters)} argumento(s) pero recibió {len(arguments)}",
            )
        if len(self.environment.call_stack) >= MAX_CALL_DEPTH:
            self.fail(ctx, f"recursión demasiado profunda: se superaron {MAX_CALL_DEPTH} llamadas anidadas")
        frame = Frame(function.name, dict(zip(function.parameters, arguments)), function.line)
        call_text = f"{function.name}({', '.join(describe_value(argument) for argument in arguments)})"
        self.environment.call_stack.append(frame)
        self.tracer.record("call", function.line, self.environment, detail=f"Llamada a {call_text}")
        try:
            self.execute_block(function.body)
            value = None
        except ReturnSignal as signal:
            value = signal.value
        except BreakSignal as signal:
            raise ExecutionError("'break' solo puede usarse dentro de un ciclo", signal.line)
        except ContinueSignal as signal:
            raise ExecutionError("'continue' solo puede usarse dentro de un ciclo", signal.line)
        frame.return_value = value
        frame.has_returned = True
        self.tracer.record(
            "return", frame.line, self.environment, detail=f"{call_text} retorna {describe_value(value)}"
        )
        self.environment.call_stack.pop()
        return value

    def visitTry_stmt(self, ctx):
        self.unsupported(ctx, "Las excepciones ('try')")

    def visitWith_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'with'")

    def visitClassdef(self, ctx):
        self.unsupported(ctx, "Las clases")

    def visitDecorated(self, ctx):
        self.unsupported(ctx, "Los decoradores")

    def visitAsync_stmt(self, ctx):
        self.unsupported(ctx, "La palabra 'async'")

    def visitMatch_stmt(self, ctx):
        self.unsupported(ctx, "La sentencia 'match'")

    def execute_block(self, block):
        if block.simple_stmts() is not None:
            self.visit(block.simple_stmts())
            return
        for statement in block.stmt():
            self.visit(statement)

    def visitIf_stmt(self, ctx):
        conditions = ctx.test()
        blocks = ctx.block()
        for index, condition in enumerate(conditions):
            self.record_line(condition.start.line)
            value = self.visit(condition)
            explanation = self.explain_condition(condition, value)
            if value:
                self.tracer.explain_next_step(explanation)
                self.execute_block(blocks[index])
                return
            self.tracer.explain_next_step(explanation)
        if len(blocks) > len(conditions):
            self.tracer.explain_next_step(self.tracer.pending_detail + "; se ejecuta el bloque else")
            self.execute_block(blocks[-1])

    def visitWhile_stmt(self, ctx):
        if len(ctx.block()) > 1:
            self.unsupported(ctx, "El 'else' de un ciclo")
        condition = ctx.test()
        body = ctx.block(0)
        while True:
            self.record_line(ctx.start.line)
            value = self.visit(condition)
            explanation = self.explain_condition(condition, value)
            if not value:
                self.tracer.explain_next_step(explanation + "; el ciclo while termina")
                break
            self.tracer.explain_next_step(explanation + "; se ejecuta el cuerpo del ciclo")
            try:
                self.execute_block(body)
            except BreakSignal:
                break
            except ContinueSignal:
                continue

    def visitFor_stmt(self, ctx):
        if len(ctx.block()) > 1:
            self.unsupported(ctx, "El 'else' de un ciclo")
        line = ctx.start.line
        body = ctx.block(0)
        self.record_line(line)
        iterable = self.evaluate_expression_list(ctx.testlist())
        if not isinstance(iterable, ITERABLE_TYPES):
            self.fail(ctx.testlist(), f"no se puede recorrer con 'for' un valor de tipo {type_name(iterable)}")
        if isinstance(iterable, (dict,) + DICT_VIEW_TYPES):
            iterable = list(iterable)
        target_text = self.source_text(ctx.exprlist())
        total = len(iterable)
        iterations = 0
        for element in iterable:
            if iterations:
                self.record_line(line)
            iterations += 1
            self.assign_target(ctx.exprlist(), element)
            self.tracer.explain_next_step(
                f"Iteración {iterations} de {total}: {target_text} = {describe_value(element)}"
            )
            try:
                self.execute_block(body)
            except BreakSignal:
                return
            except ContinueSignal:
                continue
        if iterations:
            self.record_line(line)
        self.tracer.explain_next_step(f"El ciclo for terminó después de {iterations} iteración(es)")

    def visitExpr_stmt(self, ctx):
        if ctx.annassign() is not None:
            self.unsupported(ctx, "Las anotaciones de tipo")
        if ctx.yield_expr():
            self.unsupported(ctx, "La expresión 'yield'")
        if ctx.augassign() is not None:
            self.execute_augmented_assignment(ctx)
            return
        sides = ctx.testlist_star_expr()
        if len(sides) == 1:
            self.evaluate_expression_list(sides[0])
            return
        value = self.evaluate_assigned_value(sides[-1])
        for target in sides[:-1]:
            self.assign_target(target, value)

    def execute_augmented_assignment(self, ctx):
        symbol = ctx.augassign().getText()
        if symbol not in AUGMENTED_OPERATIONS:
            self.unsupported(ctx.augassign(), f"El operador '{symbol}'")
        target = ctx.testlist_star_expr(0)
        if has_comma(target):
            self.fail(target, "la asignación aumentada solo admite un destino")
        read_value, write_value = self.resolve_target(expression_items(target)[0])
        current = read_value()
        right = self.evaluate_expression_list(ctx.testlist())
        binary_symbol, operation = AUGMENTED_OPERATIONS[symbol]
        write_value(self.apply_binary(ctx, binary_symbol, current, right, operation))

    def check_no_star(self, items):
        for item in items:
            if isinstance(item, Python3Parser.Star_exprContext):
                self.unsupported(item, "El operador de desempaquetado '*'")

    def evaluate_expression_list(self, ctx):
        items = expression_items(ctx)
        self.check_no_star(items)
        if has_comma(ctx):
            return tuple(self.visit(item) for item in items)
        return self.visit(items[0])

    def evaluate_assigned_value(self, ctx):
        return self.evaluate_expression_list(ctx)

    def assign_target(self, target_ctx, value):
        items = expression_items(target_ctx)
        self.check_no_star(items)
        if not has_comma(target_ctx):
            self.resolve_target(items[0])[1](value)
            return
        if isinstance(value, dict):
            value = list(value)
        if not isinstance(value, (tuple, list, str, range)):
            self.fail(target_ctx, f"no se puede desempaquetar un valor de tipo {type_name(value)}")
        if len(value) != len(items):
            self.fail(target_ctx, f"se esperaban {len(items)} valores para desempaquetar pero hay {len(value)}")
        for item, element in zip(items, value):
            self.resolve_target(item)[1](element)

    def resolve_target(self, target_ctx):
        atom_expr = self.single_atom_expr(target_ctx)
        if atom_expr is None or atom_expr.AWAIT() is not None:
            self.fail(target_ctx, f"no se puede asignar un valor a '{target_ctx.getText()}'")
        atom = atom_expr.atom()
        trailers = atom_expr.trailer()
        if not trailers:
            if atom.name() is None:
                self.fail(target_ctx, f"no se puede asignar un valor a '{target_ctx.getText()}'")
            name_ctx = atom.name()
            return (
                lambda: self.lookup_variable(name_ctx),
                lambda value: self.environment.assign(name_ctx.getText(), value),
            )
        last = trailers[-1]
        if not is_token(last.getChild(0), "["):
            self.fail(target_ctx, f"no se puede asignar un valor a '{target_ctx.getText()}'")
        container = self.evaluate_trailers(atom, trailers[:-1])
        index, is_slice = self.evaluate_subscript(last)
        if is_slice:
            self.unsupported(last, "Asignar a una rebanada")
        return (
            lambda: self.read_item(last, container, index),
            lambda value: self.write_item(last, container, index, value),
        )

    def single_atom_expr(self, ctx):
        node = ctx
        while not isinstance(node, Python3Parser.Atom_exprContext):
            if isinstance(node, TerminalNode) or node.getChildCount() != 1:
                return None
            node = node.getChild(0)
        return node

    def visitTest(self, ctx):
        if ctx.lambdef() is not None:
            self.unsupported(ctx, "Las funciones lambda")
        if ctx.getChildCount() > 1:
            if self.visit(ctx.or_test(1)):
                return self.visit(ctx.or_test(0))
            return self.visit(ctx.test())
        return self.visit(ctx.or_test(0))

    def visitTest_nocond(self, ctx):
        if ctx.lambdef_nocond() is not None:
            self.unsupported(ctx, "Las funciones lambda")
        return self.visit(ctx.or_test())

    def visitOr_test(self, ctx):
        operands = ctx.and_test()
        result = self.visit(operands[0])
        for operand in operands[1:]:
            if result:
                return result
            result = self.visit(operand)
        return result

    def visitAnd_test(self, ctx):
        operands = ctx.not_test()
        result = self.visit(operands[0])
        for operand in operands[1:]:
            if not result:
                return result
            result = self.visit(operand)
        return result

    def visitNot_test(self, ctx):
        if ctx.not_test() is not None:
            return not self.visit(ctx.not_test())
        return self.visit(ctx.comparison())

    def visitComparison(self, ctx):
        expressions = ctx.expr()
        operators = ctx.comp_op()
        left = self.visit(expressions[0])
        if not operators:
            return left
        for operator_ctx, right_ctx in zip(operators, expressions[1:]):
            right = self.visit(right_ctx)
            if not self.compare(operator_ctx, left, right):
                return False
            left = right
        return True

    def compare(self, ctx, left, right):
        symbol = ctx.getText()
        if symbol == "<>":
            self.unsupported(ctx, "El operador '<>'")
        if symbol in ("in", "notin"):
            return self.evaluate_membership(ctx, symbol, left, right)
        try:
            return COMPARISONS[symbol](left, right)
        except TypeError:
            self.fail(ctx, f"no se puede comparar {type_name(left)} con {type_name(right)} usando '{symbol}'")

    def evaluate_membership(self, ctx, symbol, left, right):
        if not isinstance(right, ITERABLE_TYPES):
            self.fail(ctx, f"no se puede usar 'in' con un valor de tipo {type_name(right)}")
        if isinstance(right, str) and not isinstance(left, str):
            self.fail(ctx, f"'in' sobre un str requiere un str a la izquierda, no {type_name(left)}")
        try:
            result = left in right
        except TypeError:
            self.fail(ctx, f"un valor de tipo {type_name(left)} no puede ser clave de un diccionario")
        return result if symbol == "in" else not result

    def visitExpr(self, ctx):
        if ctx.atom_expr() is not None:
            return self.visit(ctx.atom_expr())
        children = list(ctx.getChildren())
        if is_token(children[0]):
            value = self.visit(ctx.expr(0))
            for symbol_node in reversed(children[:-1]):
                value = self.apply_unary(ctx, symbol_node.getText(), value)
            return value
        left = self.visit(ctx.expr(0))
        symbol = children[1].getText()
        right = self.visit(ctx.expr(1))
        return self.apply_binary(ctx, symbol, left, right)

    def apply_unary(self, ctx, symbol, value):
        if symbol == "~":
            self.unsupported(ctx, "Los operadores de bits")
        if not isinstance(value, NUMBER_TYPES):
            self.fail(ctx, f"el operador unario '{symbol}' no se puede aplicar a un valor de tipo {type_name(value)}")
        return -value if symbol == "-" else +value

    def apply_binary(self, ctx, symbol, left, right, operation=None):
        if symbol not in BINARY_OPERATIONS:
            self.unsupported(ctx, f"El operador '{symbol}'")
        if symbol == "%" and isinstance(left, str):
            self.unsupported(ctx, "El formato de cadenas con '%' (use f-strings)")
        if symbol == "%" and not (isinstance(left, NUMBER_TYPES) and isinstance(right, NUMBER_TYPES)):
            self.fail(ctx, f"no se puede aplicar '%' entre {type_name(left)} y {type_name(right)}")
        if symbol == "**" and isinstance(right, int) and right > MAX_EXPONENT:
            self.fail(ctx, f"el exponente {right} es demasiado grande (máximo {MAX_EXPONENT})")
        try:
            result = (operation or BINARY_OPERATIONS[symbol])(left, right)
        except ZeroDivisionError:
            self.fail(ctx, "división por cero")
        except OverflowError:
            self.fail(ctx, "el resultado es demasiado grande para representarlo")
        except TypeError:
            self.fail(ctx, f"no se puede aplicar '{symbol}' entre {type_name(left)} y {type_name(right)}")
        if isinstance(result, complex):
            self.unsupported(ctx, "Los números complejos (resultado de una potencia con base negativa)")
        return result

    def visitAtom_expr(self, ctx):
        if ctx.AWAIT() is not None:
            self.unsupported(ctx, "La palabra 'await'")
        return self.evaluate_trailers(ctx.atom(), ctx.trailer())

    def evaluate_trailers(self, atom, trailers):
        if trailers and atom.name() is not None and self.is_call(trailers[0]):
            value = self.call_by_name(atom.name().getText(), trailers[0])
            position = 1
        else:
            value = self.visit(atom)
            position = 0
        while position < len(trailers):
            trailer = trailers[position]
            opening = trailer.getChild(0).getText()
            if opening == "[":
                key, is_slice = self.evaluate_subscript(trailer)
                value = self.read_item(trailer, value, key, is_slice)
                position += 1
            elif opening == ".":
                method_name = trailer.name().getText()
                if position + 1 >= len(trailers) or not self.is_call(trailers[position + 1]):
                    self.unsupported(trailer, f"El acceso al atributo '.{method_name}'")
                value = self.call_method(trailer, value, method_name, trailers[position + 1])
                position += 2
            else:
                self.unsupported(trailer, "Llamar al resultado de una expresión")
        return value

    def is_call(self, trailer):
        return is_token(trailer.getChild(0), "(")

    def evaluate_subscript(self, trailer):
        subscripts = trailer.subscriptlist().subscript_()
        if len(subscripts) != 1 or has_comma(trailer.subscriptlist()):
            self.unsupported(trailer, "Los índices múltiples")
        subscript = subscripts[0]
        if subscript.COLON() is None:
            return self.visit(subscript.test(0)), False
        bounds = {"start": None, "stop": None, "step": None}
        seen_colon = False
        for child in subscript.getChildren():
            if is_token(child, ":"):
                seen_colon = True
            elif isinstance(child, Python3Parser.SliceopContext):
                if child.test() is not None:
                    bounds["step"] = self.visit(child.test())
            else:
                bounds["stop" if seen_colon else "start"] = self.visit(child)
        for value in bounds.values():
            if value is not None and not isinstance(value, int):
                self.fail(trailer, f"los límites de una rebanada deben ser enteros, no {type_name(value)}")
        if bounds["step"] == 0:
            self.fail(trailer, "el paso de una rebanada no puede ser 0")
        return slice(bounds["start"], bounds["stop"], bounds["step"]), True

    def check_index(self, ctx, container, index):
        if not isinstance(container, INDEXABLE_TYPES):
            self.fail(ctx, f"no se pueden usar índices sobre un valor de tipo {type_name(container)}")
        if not isinstance(index, int):
            self.fail(ctx, f"los índices deben ser enteros, no {type_name(index)}")
        size = len(container)
        if not -size <= index < size:
            description = CONTAINER_DESCRIPTIONS[type(container)]
            if size == 0:
                self.fail(ctx, f"el índice {index} está fuera de rango: {description} no tiene elementos")
            self.fail(
                ctx,
                f"el índice {index} está fuera de rango: {description} tiene {size} elemento(s), "
                f"índices válidos de 0 a {size - 1}",
            )

    def check_key(self, ctx, key):
        try:
            hash(key)
        except TypeError:
            self.fail(ctx, f"un valor de tipo {type_name(key)} no puede ser clave de un diccionario")

    def read_item(self, ctx, container, index, is_slice=False):
        if is_slice:
            if not isinstance(container, SLICEABLE_TYPES):
                self.fail(ctx, f"no se pueden tomar rebanadas de un valor de tipo {type_name(container)}")
            return container[index]
        if isinstance(container, dict):
            self.check_key(ctx, index)
            if index not in container:
                self.fail(ctx, f"la clave {describe_value(index)} no existe en el diccionario")
            return container[index]
        self.check_index(ctx, container, index)
        return container[index]

    def write_item(self, ctx, container, index, value):
        if isinstance(container, dict):
            self.check_key(ctx, index)
            container[index] = value
            return
        if isinstance(container, str):
            self.fail(ctx, "los str no se pueden modificar por índice")
        if isinstance(container, tuple):
            self.fail(ctx, "las tuplas no se pueden modificar")
        if not isinstance(container, list):
            self.fail(ctx, f"no se puede asignar por índice en un valor de tipo {type_name(container)}")
        self.check_index(ctx, container, index)
        container[index] = value

    def call_method(self, ctx, receiver, method_name, call_trailer):
        positional, keywords = self.evaluate_arguments(call_trailer)
        if method_name not in SUPPORTED_METHODS:
            self.unsupported(ctx, f"El método '.{method_name}()'")
        if isinstance(receiver, list) and method_name in LIST_METHODS:
            return self.call_list_method(ctx, receiver, method_name, positional, keywords)
        if isinstance(receiver, str) and method_name in STRING_METHODS:
            return self.call_string_method(ctx, receiver, method_name, positional, keywords)
        if isinstance(receiver, dict) and method_name in DICT_METHODS:
            return self.call_dict_method(ctx, receiver, method_name, positional, keywords)
        self.fail(ctx, f"el método .{method_name}() no se puede usar con un valor de tipo {type_name(receiver)}")

    def call_list_method(self, ctx, receiver, method_name, positional, keywords):
        if method_name == "sort":
            reverse = self.sort_order(ctx, "sort", keywords)
            self.expect_arguments(ctx, "sort", positional, {}, 0, 0)
            try:
                receiver.sort(reverse=reverse)
            except TypeError:
                self.fail(ctx, "sort() no puede ordenar valores de tipos distintos")
            return None
        self.expect_arguments(ctx, method_name, positional, keywords, *LIST_METHOD_ARITY[method_name])
        if method_name == "pop":
            if not receiver:
                self.fail(ctx, "pop() no puede sacar elementos de una lista vacía")
            index = positional[0] if positional else -1
            self.check_index(ctx, receiver, index)
            return receiver.pop(index)
        if method_name == "insert" and not isinstance(positional[0], int):
            self.fail(ctx, f"insert() necesita una posición entera, no {type_name(positional[0])}")
        if method_name in ("remove", "index") and positional[0] not in receiver:
            self.fail(ctx, f"{method_name}(): el valor {describe_value(positional[0])} no está en la lista")
        if method_name == "extend":
            positional = [self.iterable_items(ctx, positional[0], "extend")]
        return getattr(receiver, method_name)(*positional)

    def call_string_method(self, ctx, receiver, method_name, positional, keywords):
        self.expect_arguments(ctx, method_name, positional, keywords, *STRING_METHOD_ARITY[method_name])
        if method_name == "join":
            items = self.iterable_items(ctx, positional[0], "join")
            for item in items:
                if not isinstance(item, str):
                    self.fail(ctx, f"join() solo une valores str, pero encontró un {type_name(item)}")
            return receiver.join(items)
        for argument in positional:
            if not isinstance(argument, str):
                self.fail(ctx, f".{method_name}() espera argumentos de tipo str, no {type_name(argument)}")
        if method_name == "split" and positional and positional[0] == "":
            self.fail(ctx, "split() no acepta un separador vacío")
        return getattr(receiver, method_name)(*positional)

    def call_dict_method(self, ctx, receiver, method_name, positional, keywords):
        self.expect_arguments(ctx, method_name, positional, keywords, *DICT_METHOD_ARITY[method_name])
        if method_name in ("keys", "values", "items"):
            return getattr(receiver, method_name)()
        self.check_key(ctx, positional[0])
        if method_name == "pop" and len(positional) == 1 and positional[0] not in receiver:
            self.fail(ctx, f"pop(): la clave {describe_value(positional[0])} no existe en el diccionario")
        return getattr(receiver, method_name)(*positional)

    def sort_order(self, ctx, function_name, keywords):
        for keyword in keywords:
            if keyword != "reverse":
                self.unsupported(ctx, f"El argumento '{keyword}' de {function_name}()")
        reverse = keywords.get("reverse", False)
        if not isinstance(reverse, bool):
            self.fail(ctx, f"el argumento 'reverse' de {function_name}() debe ser True o False")
        return reverse

    def iterable_items(self, ctx, value, function_name):
        if not isinstance(value, ITERABLE_TYPES):
            self.fail(ctx, f"{function_name}() necesita una lista, tupla, str, range o diccionario, no {type_name(value)}")
        return list(value)

    def evaluate_arguments(self, trailer):
        positional = []
        keywords = {}
        arglist = trailer.arglist()
        if arglist is None:
            return positional, keywords
        for argument in arglist.argument():
            if argument.comp_for() is not None:
                if len(arglist.argument()) != 1:
                    self.unsupported(argument, "Un generador junto a otros argumentos")
                positional.append(self.evaluate_comprehension(argument.test(0), argument.comp_for()))
                continue
            if is_token(argument.getChild(0)):
                self.unsupported(argument, "Los argumentos con '*' o '**'")
            tests = argument.test()
            if len(tests) == 2:
                keywords[tests[0].getText()] = self.visit(tests[1])
            else:
                positional.append(self.visit(tests[0]))
        return positional, keywords

    def call_by_name(self, name, trailer):
        positional, keywords = self.evaluate_arguments(trailer)
        if self.environment.is_defined(name):
            function = self.environment.lookup(name)
            if not isinstance(function, UserFunction):
                self.fail(trailer, f"'{name}' es de tipo {type_name(function)} y no se puede llamar")
            if keywords:
                self.unsupported(trailer, "Los argumentos por nombre en funciones definidas por el usuario")
            return self.call_user_function(trailer, function, positional)
        if name in self.builtins:
            return self.builtins[name](trailer, positional, keywords)
        if name in PYTHON_BUILTINS:
            self.unsupported(trailer, unsupported_builtin_feature(name))
        self.fail(trailer, f"la función '{name}' no está definida{self.suggest_name(name)}")

    def expect_arguments(self, ctx, function_name, positional, keywords, minimum, maximum):
        if keywords:
            self.unsupported(ctx, f"Los argumentos por nombre en {function_name}()")
        if not minimum <= len(positional) <= maximum:
            expected = str(minimum) if minimum == maximum else f"entre {minimum} y {maximum}"
            self.fail(ctx, f"{function_name}() espera {expected} argumento(s) pero recibió {len(positional)}")

    def builtin_len(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "len", positional, keywords, 1, 1)
        value = positional[0]
        if not isinstance(value, ITERABLE_TYPES):
            self.fail(ctx, f"len() no se puede aplicar a un valor de tipo {type_name(value)}")
        return len(value)

    def builtin_range(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "range", positional, keywords, 1, 3)
        for value in positional:
            if not isinstance(value, int):
                self.fail(ctx, f"range() solo acepta enteros, no {type_name(value)}")
        if len(positional) == 3 and positional[2] == 0:
            self.fail(ctx, "el paso de range() no puede ser 0")
        return range(*positional)

    def builtin_str(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "str", positional, keywords, 1, 1)
        return str(positional[0])

    def builtin_int(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "int", positional, keywords, 1, 1)
        value = positional[0]
        if isinstance(value, NUMBER_TYPES):
            try:
                return int(value)
            except (OverflowError, ValueError):
                self.fail(ctx, f"no se puede convertir {describe_value(value)} a int")
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                self.fail(ctx, f"no se puede convertir '{value}' a int")
        self.fail(ctx, f"int() no se puede aplicar a un valor de tipo {type_name(value)}")

    def builtin_float(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "float", positional, keywords, 1, 1)
        value = positional[0]
        if isinstance(value, (int, float, str)):
            try:
                return float(value)
            except ValueError:
                self.fail(ctx, f"no se puede convertir '{value}' a float")
        self.fail(ctx, f"float() no se puede aplicar a un valor de tipo {type_name(value)}")

    def builtin_bool(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "bool", positional, keywords, 1, 1)
        return bool(positional[0])

    def builtin_abs(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "abs", positional, keywords, 1, 1)
        if not isinstance(positional[0], NUMBER_TYPES):
            self.fail(ctx, f"abs() necesita un número, no {type_name(positional[0])}")
        return abs(positional[0])

    def builtin_max(self, ctx, positional, keywords):
        return self.extreme(ctx, "max", max, positional, keywords)

    def builtin_min(self, ctx, positional, keywords):
        return self.extreme(ctx, "min", min, positional, keywords)

    def extreme(self, ctx, function_name, function, positional, keywords):
        if keywords:
            self.unsupported(ctx, f"Los argumentos por nombre en {function_name}()")
        if not positional:
            self.fail(ctx, f"{function_name}() espera al menos 1 argumento")
        items = self.iterable_items(ctx, positional[0], function_name) if len(positional) == 1 else positional
        if not items:
            self.fail(ctx, f"{function_name}() no puede trabajar con una secuencia vacía")
        try:
            return function(items)
        except TypeError:
            self.fail(ctx, f"{function_name}() no puede comparar valores de tipos distintos")

    def builtin_sum(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "sum", positional, keywords, 1, 2)
        items = self.iterable_items(ctx, positional[0], "sum")
        total = positional[1] if len(positional) == 2 else 0
        for item in [total] + items:
            if not isinstance(item, NUMBER_TYPES):
                self.fail(ctx, f"sum() solo suma números, pero encontró un {type_name(item)}")
        for item in items:
            total = total + item
        return total

    def builtin_sorted(self, ctx, positional, keywords):
        reverse = self.sort_order(ctx, "sorted", keywords)
        self.expect_arguments(ctx, "sorted", positional, {}, 1, 1)
        try:
            return sorted(self.iterable_items(ctx, positional[0], "sorted"), reverse=reverse)
        except TypeError:
            self.fail(ctx, "sorted() no puede ordenar valores de tipos distintos")

    def builtin_reversed(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "reversed", positional, keywords, 1, 1)
        if isinstance(positional[0], dict):
            self.fail(ctx, "reversed() no se puede aplicar a un diccionario")
        return list(reversed(self.iterable_items(ctx, positional[0], "reversed")))

    def builtin_enumerate(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "enumerate", positional, keywords, 1, 2)
        start = positional[1] if len(positional) == 2 else 0
        if not isinstance(start, int):
            self.fail(ctx, f"enumerate() necesita un inicio entero, no {type_name(start)}")
        return list(enumerate(self.iterable_items(ctx, positional[0], "enumerate"), start))

    def builtin_zip(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "zip", positional, keywords, 1, 10)
        return list(zip(*(self.iterable_items(ctx, value, "zip") for value in positional)))

    def builtin_list(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "list", positional, keywords, 0, 1)
        return self.iterable_items(ctx, positional[0], "list") if positional else []

    def builtin_tuple(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "tuple", positional, keywords, 0, 1)
        return tuple(self.iterable_items(ctx, positional[0], "tuple")) if positional else ()

    def builtin_round(self, ctx, positional, keywords):
        self.expect_arguments(ctx, "round", positional, keywords, 1, 2)
        if not isinstance(positional[0], NUMBER_TYPES):
            self.fail(ctx, f"round() necesita un número, no {type_name(positional[0])}")
        if len(positional) == 2 and not isinstance(positional[1], int):
            self.fail(ctx, f"round() necesita una cantidad de decimales entera, no {type_name(positional[1])}")
        return round(*positional)

    def builtin_print(self, ctx, positional, keywords):
        separator = " "
        ending = "\n"
        for keyword, value in keywords.items():
            if keyword not in ("sep", "end"):
                self.unsupported(ctx, f"El argumento '{keyword}' de print")
            if not isinstance(value, str):
                self.fail(ctx, f"el argumento '{keyword}' de print debe ser un str")
            if keyword == "sep":
                separator = value
            else:
                ending = value
        self.tracer.write_output(separator.join(str(value) for value in positional) + ending)
        self.tracer.record("print", ctx.start.line, self.environment)
        return None

    def visitAtom(self, ctx):
        first = ctx.getChild(0).getText()
        if ctx.name() is not None:
            return self.lookup_variable(ctx.name())
        if ctx.NUMBER() is not None:
            return self.parse_number(ctx)
        if ctx.STRING():
            return self.parse_strings(ctx)
        if first == "True":
            return True
        if first == "False":
            return False
        if first == "None":
            return None
        if first == "(":
            if ctx.yield_expr() is not None:
                self.unsupported(ctx, "La expresión 'yield'")
            if ctx.testlist_comp() is None:
                return ()
            return self.evaluate_parenthesized(ctx.testlist_comp())
        if first == "[":
            content = ctx.testlist_comp()
            if content is None:
                return []
            if content.comp_for() is not None:
                return self.evaluate_comprehension(content.getChild(0), content.comp_for())
            items = expression_items(content)
            self.check_no_star(items)
            return [self.visit(item) for item in items]
        if first == "{":
            return self.evaluate_dictionary(ctx.dictorsetmaker())
        self.unsupported(ctx, f"La expresión '{ctx.getText()}'")

    def evaluate_parenthesized(self, ctx):
        if ctx.comp_for() is not None:
            return self.evaluate_comprehension(ctx.getChild(0), ctx.comp_for())
        return self.evaluate_expression_list(ctx)

    def evaluate_dictionary(self, ctx):
        if ctx is None:
            return {}
        if ctx.comp_for() is not None:
            self.unsupported(ctx, "Las comprensiones de diccionarios y conjuntos")
        if ctx.POWER():
            self.unsupported(ctx, "El desempaquetado '**' en diccionarios")
        if not ctx.COLON():
            self.unsupported(ctx, "Los conjuntos")
        tests = ctx.test()
        result = {}
        for key_ctx, value_ctx in zip(tests[0::2], tests[1::2]):
            key = self.visit(key_ctx)
            self.check_key(key_ctx, key)
            result[key] = self.visit(value_ctx)
        return result

    def evaluate_comprehension(self, element_ctx, comp_for):
        frame = self.environment.current_frame()
        saved = {}
        results = []
        try:
            self.run_comprehension_clause(comp_for, element_ctx, results, frame, saved)
        finally:
            for name, previous in saved.items():
                if previous is UNBOUND:
                    frame.variables.pop(name, None)
                else:
                    frame.variables[name] = previous
        return results

    def run_comprehension_clause(self, clause, element_ctx, results, frame, saved):
        if clause.ASYNC() is not None:
            self.unsupported(clause, "La palabra 'async'")
        items = self.iterable_items(clause, self.visit(clause.or_test()), "for")
        for item in items:
            for name_ctx in expression_items(clause.exprlist()):
                saved.setdefault(name_ctx.getText(), frame.variables.get(name_ctx.getText(), UNBOUND))
            self.assign_target(clause.exprlist(), item)
            self.continue_comprehension(clause.comp_iter(), element_ctx, results, frame, saved)

    def continue_comprehension(self, iteration, element_ctx, results, frame, saved):
        if iteration is None:
            results.append(self.visit(element_ctx))
            return
        if iteration.comp_for() is not None:
            self.run_comprehension_clause(iteration.comp_for(), element_ctx, results, frame, saved)
            return
        condition = iteration.comp_if()
        if self.visit(condition.test_nocond()):
            self.continue_comprehension(condition.comp_iter(), element_ctx, results, frame, saved)

    def lookup_variable(self, name_ctx):
        name = name_ctx.getText()
        if not self.environment.is_defined(name):
            if name in self.builtins:
                self.fail(name_ctx, f"'{name}' es una función y solo puede usarse llamándola con paréntesis")
            if name in PYTHON_BUILTINS:
                self.unsupported(name_ctx, unsupported_builtin_feature(name))
            self.fail(name_ctx, f"la variable '{name}' no está definida{self.suggest_name(name)}")
        return self.environment.lookup(name)

    def parse_number(self, ctx):
        text = ctx.NUMBER().getText()
        try:
            return int(text, 0)
        except ValueError:
            pass
        try:
            return float(text)
        except ValueError:
            self.unsupported(ctx, f"Los números complejos como '{text}'")

    def parse_strings(self, ctx):
        pieces = []
        for token in ctx.STRING():
            text = token.getText()
            quote_position = min(text.find(quote) for quote in QUOTES if quote in text)
            prefix = text[:quote_position].lower()
            if "b" in prefix:
                self.unsupported(ctx, "Los literales de bytes")
            if "f" in prefix:
                pieces.append(self.format_fstring(ctx, token, text, quote_position, prefix))
            else:
                pieces.append(ast.literal_eval(text))
        return "".join(pieces)

    def format_fstring(self, ctx, token, text, quote_position, prefix):
        opening = text[quote_position:quote_position + 3]
        quote = opening if opening in TRIPLE_QUOTES else text[quote_position]
        body = text[quote_position + len(quote):len(text) - len(quote)]
        plain_prefix = prefix.replace("f", "")
        pieces = []
        literal = []
        position = 0
        while position < len(body):
            character = body[position]
            if body[position:position + 2] in ("{{", "}}"):
                literal.append(character)
                position += 2
                continue
            if character == "}":
                self.fail(ctx, "en la f-string hay una '}' sin su '{'")
            if character == "{":
                pieces.append(self.fstring_literal(plain_prefix, quote, "".join(literal)))
                literal = []
                end = self.fstring_field_end(ctx, body, position + 1)
                pieces.append(self.fstring_field(ctx, token, body[position + 1:end]))
                position = end + 1
                continue
            literal.append(character)
            position += 1
        pieces.append(self.fstring_literal(plain_prefix, quote, "".join(literal)))
        return "".join(pieces)

    def fstring_literal(self, prefix, quote, text):
        return ast.literal_eval(prefix + quote + text + quote) if text else ""

    def fstring_field_end(self, ctx, body, start):
        depth = 0
        quote = None
        for position in range(start, len(body)):
            character = body[position]
            if quote:
                if character == quote:
                    quote = None
            elif character in QUOTES:
                quote = character
            elif character in "([{":
                depth += 1
            elif character in ")]}":
                if depth == 0 and character == "}":
                    return position
                depth -= 1
        self.fail(ctx, "en la f-string falta la '}' de cierre")

    def split_fstring_field(self, field):
        depth = 0
        quote = None
        for position, character in enumerate(field):
            if quote:
                if character == quote:
                    quote = None
            elif character in QUOTES:
                quote = character
            elif character in "([{":
                depth += 1
            elif character in ")]}":
                depth -= 1
            elif depth == 0 and character == "!" and field[position + 1:position + 2] != "=":
                conversion, _, specification = field[position + 1:].partition(":")
                return field[:position], conversion, specification
            elif depth == 0 and character == ":":
                return field[:position], "", field[position + 1:]
        return field, "", ""

    def fstring_field(self, ctx, token, field):
        expression, conversion, specification = self.split_fstring_field(field)
        label = ""
        stripped = expression.rstrip()
        if stripped.endswith("=") and not stripped.endswith(("==", "!=", "<=", ">=")):
            label = expression
            expression = stripped[:-1]
            if not conversion and not specification:
                conversion = "r"
        if not expression.strip():
            self.fail(ctx, "en la f-string hay unas llaves vacías {}")
        if "{" in specification:
            self.unsupported(ctx, "Los formatos anidados en f-strings")
        if conversion not in ("", "r", "s"):
            self.unsupported(ctx, f"La conversión '!{conversion}' en f-strings")
        try:
            value = self.evaluate_expression_list(parse_expression(expression))
        except PythonSyntaxError as error:
            raise PythonSyntaxError(
                f"la expresión '{expression.strip()}' de la f-string no es válida: {error.message}",
                token.symbol.line,
                token.symbol.column + 1,
            )
        except TracerError as error:
            raise type(error)(error.message, token.symbol.line, token.symbol.column + 1)
        if conversion == "r":
            value = repr(value)
        elif conversion == "s":
            value = str(value)
        try:
            return label + format(value, specification)
        except (TypeError, ValueError):
            self.fail(ctx, f"el formato ':{specification}' no sirve para un valor de tipo {type_name(value)}")


def describe_problems(problems):
    first = problems[0]["message"]
    if len(problems) == 1:
        return first
    other_lines = ", ".join(str(problem["line"]) for problem in problems[1:])
    return f"{first} (hay {len(problems) - 1} construcción(es) no soportada(s) más en la(s) línea(s) {other_lines})"


def build_trace(source):
    tracer = Tracer(source)
    interpreter = Interpreter(tracer)
    analysis = None
    parse_tree = None
    try:
        tree = parse_program(source)
        analysis = analyze_program(tree, source)
        parse_tree = build_parse_tree(tree)
        problems = analysis["problems"]
        if problems:
            raise UnsupportedError(describe_problems(problems), problems[0]["line"], problems[0]["column"])
        interpreter.run(tree)
    except TracerError as error:
        tracer.record("error", error.line, interpreter.environment, error.describe(), column=error.column)
    trace = tracer.to_dict()
    trace["analysis"] = analysis
    trace["parseTree"] = parse_tree
    return trace


def generate_trace(source):
    outcome = {}

    def work():
        try:
            outcome["trace"] = build_trace(source)
        except BaseException as error:
            outcome["failure"] = error

    previous_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(INTERPRETER_RECURSION_LIMIT)
    threading.stack_size(INTERPRETER_STACK_BYTES)
    try:
        worker = threading.Thread(target=work)
        worker.start()
        worker.join()
    finally:
        threading.stack_size(0)
        sys.setrecursionlimit(previous_limit)
    if "failure" in outcome:
        raise outcome["failure"]
    return outcome["trace"]
