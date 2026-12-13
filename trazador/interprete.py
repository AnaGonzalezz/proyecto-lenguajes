import ast
import difflib
import operator
import sys
import threading

from antlr4.tree.Tree import TerminalNode

from .analisis_estatico import analyze_program, build_parse_tree
from .analizador import parse_program
from .entorno import BreakSignal, ContinueSignal, Environment, Frame, ReturnSignal, UserFunction
from .errores import ExecutionError, TracerError, UnsupportedError
from .generado.Python3Parser import Python3Parser
from .generado.Python3ParserVisitor import Python3ParserVisitor
from .traza import Tracer, describe_value

MAX_EXPONENT = 10000
MAX_CALL_DEPTH = 200
INTERPRETER_STACK_BYTES = 128 * 1024 * 1024
INTERPRETER_RECURSION_LIMIT = 200000

TYPE_NAMES = {
    bool: "bool",
    int: "int",
    str: "str",
    list: "list",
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
}

AUGMENTED_OPERATIONS = {
    "+=": ("+", operator.iadd),
    "-=": ("-", operator.sub),
    "*=": ("*", operator.imul),
    "//=": ("//", operator.floordiv),
    "%=": ("%", operator.mod),
    "**=": ("**", operator.pow),
    "/=": ("/", None),
}

INDEXABLE_TYPES = (list, str, range)

CONTAINER_DESCRIPTIONS = {
    list: "la lista",
    str: "el str",
    range: "el range",
}

COMPARISONS = {
    "<": operator.lt,
    ">": operator.gt,
    "==": operator.eq,
    ">=": operator.ge,
    "<=": operator.le,
    "!=": operator.ne,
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
        }

    def unsupported(self, ctx, feature):
        raise UnsupportedError(
            f"{feature} no forma parte del subconjunto de Python soportado", ctx.start.line, ctx.start.column + 1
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
        if not isinstance(iterable, INDEXABLE_TYPES):
            self.fail(ctx.testlist(), f"no se puede recorrer con 'for' un valor de tipo {type_name(iterable)}")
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
            self.unsupported(ctx, "Las tuplas")
        return self.visit(items[0])

    def evaluate_assigned_value(self, ctx):
        if not has_comma(ctx):
            return self.evaluate_expression_list(ctx)
        items = expression_items(ctx)
        self.check_no_star(items)
        return tuple(self.visit(item) for item in items)

    def assign_target(self, target_ctx, value):
        items = expression_items(target_ctx)
        self.check_no_star(items)
        if not has_comma(target_ctx):
            if isinstance(value, tuple):
                self.unsupported(target_ctx, "Las tuplas (asigne cada valor a una variable distinta)")
            self.resolve_target(items[0])[1](value)
            return
        if not isinstance(value, (tuple, list, str)):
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
        index = self.visit(self.single_index(last))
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
            self.unsupported(ctx, "La expresión condicional 'x if c else y'")
        return self.visit(ctx.or_test(0))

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
        if symbol in ("is", "isnot"):
            self.unsupported(ctx, "El operador 'is'")
        if symbol == "<>":
            self.unsupported(ctx, "El operador '<>'")
        if symbol in ("in", "notin"):
            return self.evaluate_membership(ctx, symbol, left, right)
        try:
            return COMPARISONS[symbol](left, right)
        except TypeError:
            self.fail(ctx, f"no se puede comparar {type_name(left)} con {type_name(right)} usando '{symbol}'")

    def evaluate_membership(self, ctx, symbol, left, right):
        if not isinstance(right, (list, str, range)):
            self.fail(ctx, f"no se puede usar 'in' con un valor de tipo {type_name(right)}")
        if isinstance(right, str) and not isinstance(left, str):
            self.fail(ctx, f"'in' sobre un str requiere un str a la izquierda, no {type_name(left)}")
        result = left in right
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
        if not isinstance(value, int):
            self.fail(ctx, f"el operador unario '{symbol}' no se puede aplicar a un valor de tipo {type_name(value)}")
        return -value if symbol == "-" else +value

    def apply_binary(self, ctx, symbol, left, right, operation=None):
        if symbol == "/":
            self.unsupported(ctx, "El operador '/' (produce números decimales; use '//' para la división entera)")
        if symbol not in BINARY_OPERATIONS:
            self.unsupported(ctx, f"El operador '{symbol}'")
        if symbol == "%" and not (isinstance(left, int) and isinstance(right, int)):
            self.fail(ctx, f"no se puede aplicar '%' entre {type_name(left)} y {type_name(right)}")
        if symbol == "**" and isinstance(right, int) and right > MAX_EXPONENT:
            self.fail(ctx, f"el exponente {right} es demasiado grande (máximo {MAX_EXPONENT})")
        try:
            result = (operation or BINARY_OPERATIONS[symbol])(left, right)
        except ZeroDivisionError:
            self.fail(ctx, "división por cero")
        except TypeError:
            self.fail(ctx, f"no se puede aplicar '{symbol}' entre {type_name(left)} y {type_name(right)}")
        if isinstance(result, float):
            self.unsupported(ctx, "Los números decimales (resultado de '**' con exponente negativo)")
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
                value = self.read_item(trailer, value, self.visit(self.single_index(trailer)))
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

    def single_index(self, trailer):
        subscripts = trailer.subscriptlist().subscript_()
        if len(subscripts) != 1 or has_comma(trailer.subscriptlist()):
            self.unsupported(trailer, "Los índices múltiples")
        subscript = subscripts[0]
        if subscript.getChildCount() != 1:
            self.unsupported(trailer, "Las rebanadas (slices) como a[1:3]")
        return subscript.test(0)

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

    def read_item(self, ctx, container, index):
        self.check_index(ctx, container, index)
        return container[index]

    def write_item(self, ctx, container, index, value):
        if isinstance(container, str):
            self.fail(ctx, "los str no se pueden modificar por índice")
        if not isinstance(container, list):
            self.fail(ctx, f"no se puede asignar por índice en un valor de tipo {type_name(container)}")
        self.check_index(ctx, container, index)
        container[index] = value

    def call_method(self, ctx, receiver, method_name, call_trailer):
        positional, keywords = self.evaluate_arguments(call_trailer)
        if method_name not in ("append", "pop"):
            self.unsupported(ctx, f"El método '.{method_name}()'")
        if not isinstance(receiver, list):
            self.fail(ctx, f"{method_name}() solo se puede usar con listas, no con {type_name(receiver)}")
        if method_name == "append":
            self.expect_arguments(ctx, "append", positional, keywords, 1, 1)
            receiver.append(positional[0])
            return None
        self.expect_arguments(ctx, "pop", positional, keywords, 0, 1)
        if not receiver:
            self.fail(ctx, "pop() no puede sacar elementos de una lista vacía")
        index = positional[0] if positional else -1
        self.check_index(ctx, receiver, index)
        return receiver.pop(index)

    def evaluate_arguments(self, trailer):
        positional = []
        keywords = {}
        arglist = trailer.arglist()
        if arglist is None:
            return positional, keywords
        for argument in arglist.argument():
            if argument.comp_for() is not None:
                self.unsupported(argument, "Las comprensiones y generadores")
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
        if not isinstance(value, INDEXABLE_TYPES):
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
        if isinstance(value, int):
            return int(value)
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                self.fail(ctx, f"no se puede convertir '{value}' a int")
        self.fail(ctx, f"int() no se puede aplicar a un valor de tipo {type_name(value)}")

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
                self.unsupported(ctx, "Las tuplas")
            return self.evaluate_parenthesized(ctx.testlist_comp())
        if first == "[":
            content = ctx.testlist_comp()
            if content is None:
                return []
            if content.comp_for() is not None:
                self.unsupported(content, "Las comprensiones de listas")
            items = expression_items(content)
            self.check_no_star(items)
            return [self.visit(item) for item in items]
        if first == "{":
            self.unsupported(ctx, "Los diccionarios y conjuntos")
        self.unsupported(ctx, f"La expresión '{ctx.getText()}'")

    def evaluate_parenthesized(self, ctx):
        if ctx.comp_for() is not None:
            self.unsupported(ctx, "Las comprensiones y generadores")
        return self.evaluate_expression_list(ctx)

    def lookup_variable(self, name_ctx):
        name = name_ctx.getText()
        if not self.environment.is_defined(name):
            if name in self.builtins:
                self.fail(name_ctx, f"'{name}' es una función y solo puede usarse llamándola con paréntesis")
            self.fail(name_ctx, f"la variable '{name}' no está definida{self.suggest_name(name)}")
        return self.environment.lookup(name)

    def parse_number(self, ctx):
        text = ctx.NUMBER().getText()
        try:
            return int(text, 0)
        except ValueError:
            self.unsupported(ctx, f"El número '{text}' (solo se admiten enteros)")

    def parse_strings(self, ctx):
        pieces = []
        for token in ctx.STRING():
            text = token.getText()
            prefix = text[:min(text.find(quote) for quote in "'\"" if quote in text)].lower()
            if "f" in prefix:
                self.unsupported(ctx, "Las f-strings")
            if "b" in prefix:
                self.unsupported(ctx, "Los literales de bytes")
            pieces.append(ast.literal_eval(text))
        return "".join(pieces)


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
