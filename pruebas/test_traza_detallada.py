import textwrap
import unittest

from pruebas.utilidades import trace_of


def program(text):
    return textwrap.dedent(text).lstrip("\n")


def last_step(trace):
    return trace["steps"][-1]


class ListIdentityTests(unittest.TestCase):
    def test_aliased_lists_share_the_same_id(self):
        trace = trace_of("a = [1, 2]\nb = a\nc = [1, 2]\n")
        variables = last_step(trace)["globals"]
        self.assertEqual(variables["a"]["id"], variables["b"]["id"])
        self.assertNotEqual(variables["a"]["id"], variables["c"]["id"])

    def test_list_id_is_stable_inside_a_function(self):
        trace = trace_of("def f(lista):\n    lista.append(3)\nnumeros = [1]\nf(numeros)\n")
        call_step = next(step for step in trace["steps"] if step["event"] == "call")
        self.assertEqual(call_step["stack"][0]["locals"]["lista"]["id"], call_step["globals"]["numeros"]["id"])


class DetailTests(unittest.TestCase):
    def details(self, source):
        return [step["detail"] for step in trace_of(source)["steps"] if step["detail"]]

    def test_if_conditions_are_explained(self):
        details = self.details(program("""
            n = 1
            if n > 5:
                x = 1
            elif n <= 1:
                x = 2
        """))
        self.assertIn("La condición «n > 5» es falsa", details)
        self.assertIn("La condición «n <= 1» es verdadera", details)

    def test_else_branch_is_explained(self):
        details = self.details("n = 0\nif n:\n    x = 1\nelse:\n    x = 2\n")
        self.assertIn("La condición «n» es falsa (su valor es 0); se ejecuta el bloque else", details)

    def test_while_and_for_are_explained(self):
        details = self.details("i = 0\nwhile i < 1:\n    i += 1\nfor k in [7, 8]:\n    i = k\n")
        self.assertIn("La condición «i < 1» es verdadera; se ejecuta el cuerpo del ciclo", details)
        self.assertIn("La condición «i < 1» es falsa; el ciclo while termina", details)
        self.assertIn("Iteración 2 de 2: k = 8", details)
        self.assertIn("El ciclo for terminó después de 2 iteración(es). Fin del programa", details)

    def test_calls_and_returns_are_explained(self):
        details = self.details("def doble(x):\n    return x * 2\ny = doble(21)\n")
        self.assertIn("Llamada a doble(21)", details)
        self.assertIn("doble(21) retorna 42", details)
        self.assertTrue(details[-1].endswith("Fin del programa"))


class ProfileTests(unittest.TestCase):
    def test_profile_counts_lines_calls_and_depth(self):
        trace = trace_of(program("""
            def f(n):
                if n == 0:
                    return 0
                return f(n - 1)
            f(2)
        """))
        profile = trace["profile"]
        self.assertEqual(profile["callCounts"], {"f": 3})
        self.assertEqual(profile["maxStackDepth"], 3)
        self.assertEqual(profile["lineCounts"]["2"], 3)
        self.assertEqual(profile["totalSteps"], len(trace["steps"]))


class FriendlyErrorTests(unittest.TestCase):
    def error_of(self, source):
        step = last_step(trace_of(source))
        self.assertEqual(step["event"], "error")
        return step

    def test_name_suggestion(self):
        step = self.error_of("contador = 1\nprint(contadr)\n")
        self.assertIn("¿Quiso decir 'contador'?", step["error"])
        self.assertEqual(step["column"], 7)

    def test_function_suggestion(self):
        self.assertIn("¿Quiso decir 'print'?", self.error_of("prin(1)\n")["error"])

    def test_missing_colon(self):
        step = self.error_of("x = 1\nif x > 0\n    x = 2\n")
        self.assertEqual(step["error"], "Error de sintaxis en la línea 2: falta ':' al final de la línea")

    def test_assignment_inside_condition(self):
        self.assertIn("'=='", self.error_of("x = 1\nif x = 1:\n    x = 2\n")["error"])

    def test_unclosed_parenthesis_points_to_its_line(self):
        step = self.error_of("x = (1 + 2\ny = 3\n")
        self.assertEqual(step["line"], 1)
        self.assertIn("no se cerró con ')'", step["error"])

    def test_missing_indentation(self):
        self.assertIn("bloque con sangría", self.error_of("if True:\nprint(1)\n")["error"])

    def test_unexpected_indentation(self):
        self.assertIn("sangría inesperada", self.error_of("x = 1\n    y = 2\n")["error"])

    def test_inconsistent_dedent(self):
        step = self.error_of("if True:\n        x = 1\n    y = 2\n")
        self.assertEqual(step["line"], 3)
        self.assertIn("la sangría no coincide", step["error"])

    def test_unclosed_string_and_strange_character(self):
        self.assertIn("cadena sin cerrar", self.error_of('x = "hola\n')["error"])
        self.assertIn("carácter no reconocido '$'", self.error_of("x = 1 $ 2\n")["error"])


if __name__ == "__main__":
    unittest.main()
