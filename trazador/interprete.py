import ast
import operator
import sys
import threading

from antlr4.tree.Tree import TerminalNode

from .analizador import parse_program
from .entorno import BreakSignal, ContinueSignal, Environment, ReturnSignal, UserFunction
from .errores import ExecutionError, TracerError, UnsupportedError
from .generado.Python3Parser import Python3Parser
from .generado.Python3ParserVisitor import Python3ParserVisitor
from .traza import Tracer

MAX_EXPONENT = 10000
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
        }

    def unsupported(self, ctx, feature):
        raise UnsupportedError(f"{feature} no forma parte del subconjunto de Python soportado", ctx.start.line)

    def fail(self, ctx, message):
        raise ExecutionError(message, ctx.start.line)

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
            self.tracer.record("return", self.environment.global_frame.line, self.environment)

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
        self.unsupported(ctx, "La sentencia 'return'")

    def visitFuncdef(self, ctx):
        self.unsupported(ctx, "La definición de funciones")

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
            if self.visit(condition):
                self.execute_block(blocks[index])
                return
        if len(blocks) > len(conditions):
            self.execute_block(blocks[-1])

    def visitWhile_stmt(self, ctx):
        if len(ctx.block()) > 1:
            self.unsupported(ctx, "El 'else' de un ciclo")
        condition = ctx.test()
        body = ctx.block(0)
        while True:
            self.record_line(ctx.start.line)
            if not self.visit(condition):
                break
            try:
                self.execute_block(body)
            except BreakSignal:
                break
            except ContinueSignal:
                continue

    def visitExpr_stmt(self, ctx):
        if ctx.annassign() is not None:
            self.unsupported(ctx, "Las anotaciones de tipo")
        if ctx.yield_expr():
            self.unsupported(ctx, "La expresión 'yield'")
        if ctx.augassign() is not None:
            self.unsupported(ctx, "La asignación aumentada")
        sides = ctx.testlist_star_expr()
        if len(sides) == 1:
            self.evaluate_expression_list(sides[0])
            return
        value = self.evaluate_expression_list(sides[-1])
        for target in sides[:-1]:
            self.assign_target(target, value)

    def evaluate_expression_list(self, ctx):
        items = expression_items(ctx)
        for item in items:
            if isinstance(item, Python3Parser.Star_exprContext):
                self.unsupported(item, "El operador de desempaquetado '*'")
        if has_comma(ctx):
            self.unsupported(ctx, "Las tuplas")
        return self.visit(items[0])

    def assign_target(self, target_ctx, value):
        items = expression_items(target_ctx)
        if has_comma(target_ctx) or len(items) != 1:
            self.unsupported(target_ctx, "La asignación múltiple")
        atom_expr = self.single_atom_expr(items[0])
        if atom_expr is None or atom_expr.trailer() or atom_expr.atom().name() is None:
            self.fail(target_ctx, f"no se puede asignar un valor a '{target_ctx.getText()}'")
        self.environment.assign(atom_expr.atom().name().getText(), value)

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

    def apply_binary(self, ctx, symbol, left, right):
        if symbol == "/":
            self.unsupported(ctx, "El operador '/' (produce números decimales; use '//' para la división entera)")
        if symbol not in BINARY_OPERATIONS:
            self.unsupported(ctx, f"El operador '{symbol}'")
        if symbol == "%" and not (isinstance(left, int) and isinstance(right, int)):
            self.fail(ctx, f"no se puede aplicar '%' entre {type_name(left)} y {type_name(right)}")
        if symbol == "**" and isinstance(right, int) and right > MAX_EXPONENT:
            self.fail(ctx, f"el exponente {right} es demasiado grande (máximo {MAX_EXPONENT})")
        try:
            result = BINARY_OPERATIONS[symbol](left, right)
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
        atom = ctx.atom()
        trailers = ctx.trailer()
        if trailers and atom.name() is not None and self.is_call(trailers[0]):
            value = self.call_by_name(atom.name().getText(), trailers[0])
            trailers = trailers[1:]
        else:
            value = self.visit(atom)
        for trailer in trailers:
            value = self.apply_trailer(value, trailer)
        return value

    def is_call(self, trailer):
        return is_token(trailer.getChild(0), "(")

    def apply_trailer(self, value, trailer):
        self.unsupported(trailer, "Los índices, atributos y llamadas sobre expresiones")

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
        if name in self.builtins and not self.environment.is_defined(name):
            return self.builtins[name](trailer, positional, keywords)
        if not self.environment.is_defined(name):
            self.fail(trailer, f"la función '{name}' no está definida")
        self.fail(trailer, f"'{name}' no es una función")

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
            self.unsupported(ctx, "Las listas")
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
            self.fail(name_ctx, f"la variable '{name}' no está definida")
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


def build_trace(source):
    tracer = Tracer(source)
    interpreter = Interpreter(tracer)
    try:
        tree = parse_program(source)
        interpreter.run(tree)
    except TracerError as error:
        tracer.record("error", error.line, interpreter.environment, error.describe())
    return tracer.to_dict()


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
