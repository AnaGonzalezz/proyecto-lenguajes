import textwrap
import unittest

from pruebas.utilidades import final_error, final_output, trace_of


def program(text):
    return textwrap.dedent(text).lstrip("\n")


class ExpressionTests(unittest.TestCase):
    def test_arithmetic_follows_python_semantics(self):
        trace = trace_of("print(2 ** 3 ** 2, -2 ** 2, 7 // 2, -7 // 2, 7 % -3, (1 + 2) * 3)\n")
        self.assertEqual(final_output(trace), "512 -4 3 -4 -2 9\n")

    def test_logic_comparisons_and_strings(self):
        trace = trace_of('print(1 < 2 <= 2, 3 < 2 < 5, not 0, 0 or "x", 1 and 2, "ab" * 2 + "c")\n')
        self.assertEqual(final_output(trace), "True False True x 2 ababc\n")

    def test_print_with_sep_and_end(self):
        trace = trace_of('print(1, 2, sep="-", end="!")\nprint("fin")\n')
        self.assertEqual(final_output(trace), "1-2!fin\n")

    def test_big_integers_are_kept_exact(self):
        trace = trace_of("x = 2 ** 70\nprint(x)\n")
        self.assertEqual(final_output(trace), f"{2 ** 70}\n")
        self.assertEqual(trace["steps"][-1]["globals"]["x"], {"type": "int", "value": str(2 ** 70)})


class ControlFlowTests(unittest.TestCase):
    def test_if_elif_else_chooses_one_branch(self):
        source = program("""
            n = 0
            while n < 3:
                if n == 0:
                    print("cero")
                elif n == 1:
                    print("uno")
                else:
                    print("otro")
                n = n + 1
        """)
        self.assertEqual(final_output(trace_of(source)), "cero\nuno\notro\n")

    def test_while_records_the_header_each_time(self):
        trace = trace_of("i = 0\nwhile i < 2:\n    i = i + 1\n")
        lines = [step["line"] for step in trace["steps"] if step["event"] == "line"]
        self.assertEqual(lines, [1, 2, 3, 2, 3, 2])

    def test_steps_have_all_fields_and_end_with_return(self):
        trace = trace_of("x = 1\nprint(x)\n")
        for number, step in enumerate(trace["steps"], start=1):
            self.assertEqual(step["step"], number)
            self.assertEqual(set(step), {"step", "line", "event", "globals", "stack", "output", "error", "detail"})
        self.assertEqual([step["event"] for step in trace["steps"]], ["line", "line", "print", "return"])
        self.assertEqual(trace["steps"][-1]["globals"], {"x": {"type": "int", "value": 1}})


class ErrorTests(unittest.TestCase):
    def assert_error(self, source, expected_start, expected_fragment):
        error = final_error(trace_of(source))
        self.assertIsNotNone(error)
        self.assertTrue(error.startswith(expected_start), error)
        self.assertIn(expected_fragment, error)

    def test_syntax_error_reports_line(self):
        self.assert_error("x = 1\nif x > :\n    x = 2\n", "Error de sintaxis en la línea 2", "falta un valor después de '>'")

    def test_unsupported_class_reports_line(self):
        self.assert_error("x = 1\nclass A:\n    pass\n", "Construcción no soportada en la línea 2", "clases")

    def test_undefined_variable(self):
        self.assert_error("x = 1\nprint(y)\n", "Error de ejecución en la línea 2", "'y' no está definida")

    def test_division_by_zero(self):
        self.assert_error("a = 0\nb = 5 // a\n", "Error de ejecución en la línea 2", "división por cero")

    def test_complex_numbers_are_rejected(self):
        self.assert_error("x = (-8) ** 0.5\n", "Construcción no soportada en la línea 1", "complejos")

    def test_incompatible_types(self):
        self.assert_error('x = "a" + 1\n', "Error de ejecución en la línea 1", "str y int")

    def test_infinite_loop_hits_step_limit(self):
        self.assert_error("while True:\n    pass\n", "Error de ejecución en la línea", "límite de")

    def test_input_is_explained(self):
        self.assert_error("n = input()\n", "Construcción no soportada en la línea 1", "teclado")

    def test_output_is_kept_until_the_error(self):
        trace = trace_of('print("antes")\nx = 1 // 0\n')
        self.assertEqual(final_output(trace), "antes\n")
        self.assertEqual(trace["steps"][-1]["line"], 2)


if __name__ == "__main__":
    unittest.main()
