import importlib.util
import textwrap
import unittest
from pathlib import Path

from pruebas.utilidades import final_output, trace_of
from trazador.transformaciones import TransformationError, correct_source, rename_symbol

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_example_generator():
    specification = importlib.util.spec_from_file_location("generar_ejemplos", PROJECT_ROOT / "scripts" / "generar_ejemplos.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module

PROGRAM = textwrap.dedent("""\
    total = 0
    datos = [3, 4]

    def sumar(lista):
        total = 0
        for x in lista:
            total += x
        return total
        print("nunca")

    def mostrar():
        print(f"total={total}", sumar(datos), sep=" ")

    for i in range(2):
        total = total + i
    print(totl, sumar(datos))
    mostrar()
""")


class CorrectionTests(unittest.TestCase):
    def test_correction_fixes_typos_and_removes_unreachable_code(self):
        result = correct_source(PROGRAM)
        self.assertNotIn("totl", result["codigo"])
        self.assertNotIn("nunca", result["codigo"])
        self.assertIn("print(total, sumar(datos))", result["codigo"])
        self.assertEqual([change["linea"] for change in result["cambios"]], [9, 16])
        self.assertEqual(final_output(trace_of(result["codigo"])), "1 7\ntotal=1 7\n")

    def test_correct_program_is_left_untouched(self):
        source = "x = 1\nprint(x)\n"
        self.assertEqual(correct_source(source), {"codigo": source, "cambios": []})

    def test_comments_and_spacing_are_kept(self):
        source = "valor = 2  # dato\n\nprint(valr ,  valor)\n"
        self.assertEqual(correct_source(source)["codigo"], "valor = 2  # dato\n\nprint(valor ,  valor)\n")

    def test_programs_with_syntax_errors_are_rejected(self):
        with self.assertRaises(TransformationError):
            correct_source("print(1 +)\n")


class RenameTests(unittest.TestCase):
    def test_local_variable_is_renamed_only_inside_its_function(self):
        code = rename_symbol(PROGRAM, "total", "suma", 5)["codigo"]
        self.assertIn("    suma = 0\n", code)
        self.assertIn("    return suma\n", code)
        self.assertTrue(code.startswith("total = 0\n"))
        self.assertIn('print(f"total={total}"', code)

    def test_global_variable_is_renamed_everywhere_it_is_visible(self):
        code = rename_symbol(PROGRAM, "total", "acumulado")["codigo"]
        self.assertTrue(code.startswith("acumulado = 0\n"))
        self.assertIn('print(f"total={acumulado}"', code)
        self.assertIn("    total = 0\n", code)
        self.assertIn("acumulado = acumulado + i", code)

    def test_function_rename_keeps_keyword_arguments(self):
        code = rename_symbol(PROGRAM, "sumar", "agregar")["codigo"]
        self.assertIn("def agregar(lista):", code)
        self.assertIn("print(f\"total={total}\", agregar(datos), sep=\" \")", code)
        self.assertIn("print(totl, agregar(datos))", code)

    def test_keyword_argument_names_are_not_renamed(self):
        code = rename_symbol("sep = '-'\nprint(1, 2, sep=sep)\n", "sep", "guion")["codigo"]
        self.assertEqual(code, "guion = '-'\nprint(1, 2, sep=guion)\n")

    def test_parameter_rename_changes_the_function_only(self):
        code = rename_symbol(PROGRAM, "lista", "valores", 4)["codigo"]
        self.assertIn("def sumar(valores):", code)
        self.assertIn("for x in valores:", code)
        self.assertIn("sumar(datos), sep", code)

    def test_undefined_name_can_take_an_existing_name(self):
        result = rename_symbol(PROGRAM, "totl", "total", 16)
        self.assertIn("print(total, sumar(datos))", result["codigo"])
        self.assertIn("nunca se definía", result["cambios"][0]["descripcion"])

    def test_invalid_renames_are_explained(self):
        cases = {
            ("total", "datos", None): "ya se usa",
            ("total", "x", 5): "ya se usa",
            ("total", "for", None): "palabra reservada",
            ("total", "1a", None): "no es un nombre válido",
            ("nada", "b", None): "no se encontró",
            ("total", "len", None): "función integrada",
            ("total", "total", None): "igual",
        }
        for (old, new, line), expected in cases.items():
            with self.subTest(viejo=old, nuevo=new):
                with self.assertRaises(TransformationError) as context:
                    rename_symbol(PROGRAM, old, new, line)
                self.assertIn(expected, context.exception.message)


class StoredTransformationExampleTests(unittest.TestCase):
    def test_stored_outputs_are_up_to_date_and_run(self):
        generator = load_example_generator()
        for transformation in generator.TRANSFORMATIONS:
            with self.subTest(entrada=transformation["entrada"], salida=transformation["salida"]):
                source = (generator.EXAMPLES_DIRECTORY / transformation["entrada"]).read_text(encoding="utf-8")
                if transformation["salida"] is None:
                    with self.assertRaises(TransformationError):
                        generator.apply_transformation(source, transformation["accion"])
                    continue
                stored = (generator.TRANSFORMATIONS_DIRECTORY / transformation["salida"]).read_text(encoding="utf-8")
                result = generator.apply_transformation(source, transformation["accion"])
                self.assertEqual(result["codigo"], stored)
                self.assertIsNone(final_error_of(stored))


def final_error_of(source):
    last_step = trace_of(source)["steps"][-1]
    return last_step["error"] if last_step["event"] == "error" else None


if __name__ == "__main__":
    unittest.main()
