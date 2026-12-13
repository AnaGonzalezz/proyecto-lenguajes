import textwrap
import unittest

from pruebas.utilidades import final_error, final_output, trace_of


def program(text):
    return textwrap.dedent(text).lstrip("\n")


class FunctionTests(unittest.TestCase):
    def test_recursive_factorial_grows_and_shrinks_the_stack(self):
        trace = trace_of(program("""
            def factorial(n):
                if n <= 1:
                    return 1
                return n * factorial(n - 1)
            print(factorial(3))
        """))
        self.assertEqual(final_output(trace), "6\n")
        depths = [len(step["stack"]) for step in trace["steps"]]
        self.assertEqual(max(depths), 3)
        self.assertEqual(depths[-1], 0)
        calls = [step for step in trace["steps"] if step["event"] == "call"]
        self.assertEqual([call["stack"][-1]["locals"]["n"]["value"] for call in calls], [3, 2, 1])
        returns = [step for step in trace["steps"] if step["event"] == "return" and step["stack"]]
        self.assertEqual([step["stack"][-1]["returnValue"]["value"] for step in returns], [1, 2, 6])

    def test_call_frames_keep_the_line_of_the_caller(self):
        trace = trace_of(program("""
            def doble(x):
                return x * 2
            def cuadruple(x):
                return doble(doble(x))
            print(cuadruple(3))
        """))
        deepest = max(trace["steps"], key=lambda step: len(step["stack"]))
        self.assertEqual([frame["function"] for frame in deepest["stack"]], ["cuadruple", "doble"])
        self.assertEqual(deepest["stack"][0]["line"], 4)
        self.assertEqual(final_output(trace), "12\n")

    def test_function_without_return_gives_none(self):
        trace = trace_of("def nada():\n    pass\nprint(nada())\n")
        self.assertEqual(final_output(trace), "None\n")

    def test_functions_read_globals_and_assign_locals(self):
        trace = trace_of(program("""
            base = 10
            def sumar(x):
                base = base + x
                return base
            print(sumar(5), base)
        """))
        self.assertEqual(final_output(trace), "15 10\n")

    def test_functions_appear_in_globals(self):
        trace = trace_of("def f(a, b):\n    return a\n")
        self.assertEqual(trace["steps"][-1]["globals"]["f"], {"type": "function", "value": "f(a, b)"})


class ListAndLoopTests(unittest.TestCase):
    def test_list_operations(self):
        trace = trace_of(program("""
            a = [3, 1, 2]
            a[0] = a[-1] * 10
            a.append(len(a))
            b = a
            b[1] += 5
            print(a, a + [9], [0] * 2, 2 in a, len("hola"))
        """))
        self.assertEqual(final_output(trace), "[20, 6, 2, 3] [20, 6, 2, 3, 9] [0, 0] True 4\n")

    def test_swap_and_multiple_assignment(self):
        trace = trace_of("a, b = 1, 2\na, b = b, a\nx = y = 0\nprint(a, b, x, y)\n")
        self.assertEqual(final_output(trace), "2 1 0 0\n")

    def test_for_over_range_list_and_string_with_break_and_continue(self):
        trace = trace_of(program("""
            for i in range(10, 0, -3):
                print(i, end=" ")
            for letra in "abc":
                if letra == "b":
                    continue
                print(letra, end="")
            for x in [1, 2, 3, 4]:
                if x == 3:
                    break
                print(x, end="")
            print()
        """))
        self.assertEqual(final_output(trace), "10 7 4 1 ac12\n")

    def test_for_header_is_recorded_before_each_iteration_and_at_the_end(self):
        trace = trace_of("for i in range(2):\n    x = i\n")
        lines = [step["line"] for step in trace["steps"] if step["event"] == "line"]
        self.assertEqual(lines, [1, 2, 1, 2, 1])

    def test_str_and_int_conversions(self):
        trace = trace_of('print(str(12) + "3", int("40") + 2, int(True))\n')
        self.assertEqual(final_output(trace), "123 42 1\n")

    def test_lists_are_serialized_with_their_items(self):
        trace = trace_of("a = [1, [True, 'x']]\n")
        self.assertEqual(
            trace["steps"][-1]["globals"]["a"],
            {"type": "list", "id": 1, "value": [
                {"type": "int", "value": 1},
                {"type": "list", "id": 2, "value": [{"type": "bool", "value": True}, {"type": "str", "value": "x"}]},
            ]},
        )


class FunctionAndListErrorTests(unittest.TestCase):
    def assert_error(self, source, expected_start, expected_fragment):
        error = final_error(trace_of(source))
        self.assertIsNotNone(error)
        self.assertTrue(error.startswith(expected_start), error)
        self.assertIn(expected_fragment, error)

    def test_index_out_of_range_inside_a_function_keeps_the_stack(self):
        trace = trace_of("def f(a):\n    return a[5]\nf([1, 2])\n")
        last_step = trace["steps"][-1]
        self.assertEqual(last_step["event"], "error")
        self.assertEqual(last_step["line"], 2)
        self.assertEqual(last_step["stack"][0]["function"], "f")
        self.assertIn("índices válidos de 0 a 1", last_step["error"])

    def test_wrong_number_of_arguments(self):
        self.assert_error("def f(a, b):\n    return a\nf(1)\n", "Error de ejecución en la línea 3", "espera 2")

    def test_infinite_recursion_is_stopped(self):
        self.assert_error("def f(n):\n    return f(n + 1)\nf(0)\n", "Error de ejecución en la línea 2", "recursión")

    def test_return_outside_function(self):
        self.assert_error("x = 1\nreturn x\n", "Error de ejecución en la línea 2", "dentro de una función")

    def test_break_outside_loop(self):
        self.assert_error("x = 1\nbreak\n", "Error de ejecución en la línea 2", "dentro de un ciclo")

    def test_unsupported_list_features(self):
        self.assert_error("a = [x for x in range(3)]\n", "Construcción no soportada en la línea 1", "comprensiones")
        self.assert_error("a = [1, 2]\nb = a[0:1]\n", "Construcción no soportada en la línea 2", "slices")
        self.assert_error("a = [1, 2]\na.sort()\n", "Construcción no soportada en la línea 2", ".sort()")
        self.assert_error("a = (1, 2)\n", "Construcción no soportada en la línea 1", "tuplas")
        self.assert_error("d = {}\n", "Construcción no soportada en la línea 1", "diccionarios")
        self.assert_error("f = lambda x: x\n", "Construcción no soportada en la línea 1", "lambda")
        self.assert_error("import math\n", "Construcción no soportada en la línea 1", "import")

    def test_string_items_cannot_be_assigned(self):
        self.assert_error('s = "hola"\ns[0] = "H"\n', "Error de ejecución en la línea 2", "no se pueden modificar")

    def test_unpacking_with_wrong_size(self):
        self.assert_error("a, b = [1, 2, 3]\n", "Error de ejecución en la línea 1", "se esperaban 2")

    def test_calling_an_undefined_function(self):
        self.assert_error("x = maximo(3, 4)\n", "Error de ejecución en la línea 1", "'maximo' no está definida")


class PopTests(unittest.TestCase):
    def test_pop_removes_from_the_end_or_from_an_index(self):
        trace = trace_of(program("""
            pila = [1, 2, 3]
            tope = pila.pop()
            frente = pila.pop(0)
            print(tope, frente, pila)
        """))
        self.assertEqual(final_output(trace), "3 1 [2]\n")

    def test_pop_on_an_empty_list_is_a_runtime_error(self):
        trace = trace_of("vacia = []\nvacia.pop()\n")
        self.assertIn("lista vacía", final_error(trace))

    def test_pop_with_an_invalid_index_is_a_runtime_error(self):
        trace = trace_of("datos = [1]\ndatos.pop(3)\n")
        self.assertIn("fuera de rango", final_error(trace))


class KeywordArgumentAnalysisTests(unittest.TestCase):
    def test_keyword_names_are_not_reported_as_undefined(self):
        trace = trace_of('print(1, end="")\nprint(2, sep="-")\n')
        kinds = [warning["kind"] for warning in trace["analysis"]["warnings"]]
        self.assertNotIn("nombre-sin-definir", kinds)

if __name__ == "__main__":
    unittest.main()
