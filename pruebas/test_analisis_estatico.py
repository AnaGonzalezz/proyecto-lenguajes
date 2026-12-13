import textwrap
import unittest
from pathlib import Path

from pruebas.utilidades import final_error, final_output, trace_of

EXAMPLES_DIRECTORY = Path(__file__).resolve().parent.parent / "ejemplos"


def program(text):
    return textwrap.dedent(text).lstrip("\n")


def warnings_of(source):
    return [(warning["line"], warning["kind"]) for warning in trace_of(source)["analysis"]["warnings"]]


class UnsupportedDetectionTests(unittest.TestCase):
    def test_unsupported_code_in_a_branch_that_never_runs_is_reported(self):
        trace = trace_of(program("""
            x = 1
            if x > 5:
                import math
            print(x)
        """))
        self.assertEqual(len(trace["steps"]), 1)
        self.assertTrue(final_error(trace).startswith("Construcción no soportada en la línea 3"))

    def test_all_unsupported_constructs_are_listed(self):
        trace = trace_of(program("""
            a = lambda x: x
            b = {1, 2}
            class C:
                pass
        """))
        problems = trace["analysis"]["problems"]
        self.assertEqual([problem["line"] for problem in problems], [1, 2, 3])
        self.assertIn("2 construcción(es) no soportada(s) más en la(s) línea(s) 2, 3", final_error(trace))

    def test_supported_programs_have_no_problems(self):
        for program_path in sorted(path for path in EXAMPLES_DIRECTORY.glob("*.py") if "no_soportado" not in path.stem and "sintaxis" not in path.stem):
            with self.subTest(ejemplo=program_path.name):
                analysis = trace_of(program_path.read_text(encoding="utf-8"))["analysis"]
                self.assertEqual(analysis["problems"], [])


class MetricsTests(unittest.TestCase):
    def test_metrics_and_function_summary(self):
        analysis = trace_of(program("""
            def factorial(n):
                if n <= 1 and n >= 0:
                    return 1
                return n * factorial(n - 1)

            for i in range(3):
                while i > 0:
                    i -= 1
            print(factorial(5))
        """))["analysis"]
        metrics = analysis["metrics"]
        self.assertEqual(metrics["functions"], 1)
        self.assertEqual(metrics["loops"], 2)
        self.assertEqual(metrics["conditionals"], 1)
        self.assertEqual(metrics["maxNesting"], 2)
        self.assertEqual(metrics["codeLines"], 8)
        summary = analysis["functions"][0]
        self.assertEqual(summary["name"], "factorial")
        self.assertEqual(summary["parameters"], ["n"])
        self.assertEqual(summary["complexity"], 3)
        self.assertEqual(summary["recursion"], "directa")
        self.assertEqual((summary["line"], summary["endLine"]), (1, 4))

    def test_mutual_recursion_is_indirect(self):
        analysis = trace_of((EXAMPLES_DIRECTORY / "09_advertencias.py").read_text(encoding="utf-8"))["analysis"]
        kinds = {summary["name"]: summary["recursion"] for summary in analysis["functions"]}
        self.assertEqual(kinds, {"es_par": "indirecta", "es_impar": "indirecta", "sin_usar": None})


class WarningTests(unittest.TestCase):
    def test_warnings_of_the_example(self):
        trace = trace_of((EXAMPLES_DIRECTORY / "09_advertencias.py").read_text(encoding="utf-8"))
        warnings = {(warning["line"], warning["kind"]) for warning in trace["analysis"]["warnings"]}
        self.assertEqual(warnings, {
            (11, "funcion-sin-uso"),
            (13, "codigo-inalcanzable"),
            (16, "variable-sin-uso"),
            (21, "nombre-sin-definir"),
        })
        typo = next(warning for warning in trace["analysis"]["warnings"] if warning["kind"] == "nombre-sin-definir")
        self.assertIn("¿quiso decir 'total'?", typo["message"])
        self.assertEqual(final_output(trace), "Suma de los pares: 12\n")

    def test_infinite_while_without_break(self):
        self.assertIn((1, "ciclo-infinito"), warnings_of("while True:\n    pass\n"))
        self.assertNotIn((1, "ciclo-infinito"), warnings_of("while True:\n    break\n"))

    def test_unused_local_variable(self):
        self.assertIn((2, "variable-sin-uso"), warnings_of("def f(a):\n    basura = 1\n    return a\nf(1)\n"))

    def test_globals_used_inside_functions_are_not_unused(self):
        self.assertEqual(warnings_of("limite = 3\ndef f():\n    return limite\nprint(f())\n"), [])


class ParseTreeTests(unittest.TestCase):
    def test_parse_tree_is_compacted(self):
        tree = trace_of("x = 1 + 2\n")["parseTree"]
        self.assertEqual(tree["rule"], "file_input")
        statement = tree["children"][0]
        self.assertEqual(statement["rule"], "expr_stmt")
        self.assertEqual(statement["chain"], ["stmt", "simple_stmts", "simple_stmt", "expr_stmt"])
        texts = []

        def collect(node):
            if "token" in node:
                texts.append(node["text"])
            for child in node.get("children", []):
                collect(child)

        collect(tree)
        self.assertEqual(texts, ["x", "=", "1", "+", "2"])

    def test_syntax_error_has_no_analysis(self):
        trace = trace_of("if x\n")
        self.assertIsNone(trace["analysis"])
        self.assertIsNone(trace["parseTree"])


if __name__ == "__main__":
    unittest.main()
