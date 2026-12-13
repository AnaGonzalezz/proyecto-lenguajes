import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from pruebas.utilidades import final_error, final_output, trace_of
from trazador.analisis_estatico import analyze_source
from trazador.analizador import parse_program
from trazador.errores import PythonSyntaxError

PROGRAMS_LIKE_PYTHON = {
    "decimales": """
        a = 7 / 2
        b = 10 / 5
        c = 2 ** -1
        d = 7.5 % 2
        e = -3.25
        print(a, b, c, d, e, 0.1 + 0.2, 1e3, abs(e), round(3.14159, 2), int(3.9), float("2.5"))
        a /= 2
        print(a)
    """,
    "tuplas": """
        punto = (3, 4)
        x, y = punto
        vacia = ()
        uno = (5,)
        def dividir(a, b):
            return a // b, a % b
        cociente, resto = dividir(17, 5)
        print(punto, x + y, vacia, uno, len(punto), 4 in punto, punto[-1], cociente, resto, dividir(9, 2))
    """,
    "diccionarios": """
        edades = {"ana": 20, "luis": 31}
        edades["eva"] = 25
        edades["ana"] += 1
        print(edades, len(edades), "luis" in edades, edades.get("x", 0), edades.get("eva"))
        for nombre in edades:
            print(nombre, edades[nombre])
        print(edades.keys(), edades.values(), edades.items(), edades.pop("luis"), edades, {})
    """,
    "rebanadas": """
        texto = "programacion"
        numeros = [0, 1, 2, 3, 4, 5]
        print(texto[0:4], texto[::-1], texto[-3:], numeros[1:5:2], numeros[:], (1, 2, 3)[1:])
    """,
    "expresiones": """
        n = 7
        tipo = "par" if n % 2 == 0 else "impar"
        cuadrados = [i * i for i in range(6) if i % 2 == 1]
        pares = [(i, j) for i in range(3) for j in range(i)]
        matriz = [[i * j for j in range(3)] for i in range(3)]
        print(tipo, cuadrados, pares, matriz, sum(v for v in range(5)), None is None, n is not None)
    """,
    "fstrings": """
        nombre = "Ana"
        nota = 4.567
        lista = [1, 2]
        print(f"{nombre} tiene {nota:.2f} {{llaves}} {lista[0] + 1} {nombre!r} {nombre:>6}|{7:03d}|{nota=:.1f}")
        print(f"{'si' if nota > 3 else 'no'} {len(lista)=}")
    """,
    "funciones_integradas": """
        datos = [5, 3, 8, 1]
        print(max(datos), min(datos), max(2, 9, 4), sum(datos), sum(datos, 10), sorted(datos), sorted(datos, reverse=True))
        print(list(enumerate("ab")), list(enumerate(datos, 1)), list(zip(datos, "xyzw")), list(reversed(datos)))
        print(list("hola"), list(range(3)), tuple(datos), bool(0), bool([1]), str(2.5), int("42"))
    """,
    "metodos": """
        a = [3, 1, 2]
        a.insert(0, 9)
        a.remove(1)
        a.extend([7, 7])
        a.sort()
        print(a, a.index(7), a.count(7))
        a.reverse()
        print(a, a.pop(), a.pop(0), a)
        s = "  Hola Mundo  "
        print(s.strip(), s.upper(), s.lower(), s.split(), "a,b,c".split(","), "-".join(["x", "y"]))
        print(s.replace("o", "0"), s.find("M"), s.count("o"), s.strip().startswith("Hola"), "123".isdigit(), "ab cd".title())
    """,
}

MESSAGES = {
    "t = (1, 2)\nt[0] = 5\n": "las tuplas no se pueden modificar",
    "d = {'a': 1}\nprint(d['b'])\n": "la clave 'b' no existe en el diccionario",
    "d = {}\nd[[1]] = 2\n": "un valor de tipo list no puede ser clave",
    "print([1, 2][::0])\n": "el paso de una rebanada no puede ser 0",
    "print(max([]))\n": "secuencia vacía",
    "print(sorted([1, 'a']))\n": "tipos distintos",
    "x = [1]\nx.remove(5)\n": "no está en la lista",
    "print(1.5 / 0)\n": "división por cero",
    "print(open('archivo'))\n": "La función integrada 'open()' no forma parte",
    "n = int(input())\n": "no puede leer del teclado",
    "x = [i for i in range(3)]\nprint(i)\n": "la variable 'i' no está definida",
    "print(f'{1 +}')\n": "de la f-string no es válida",
    "print('%d' % 3)\n": "use f-strings",
}


def program(text):
    return textwrap.dedent(text).lstrip("\n")


def real_python_output(source):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "programa.py"
        path.write_text(source, encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-W", "ignore", str(path)],
            capture_output=True, encoding="utf-8", timeout=30,
        )
    return completed.stdout


class ExpandedSubsetTests(unittest.TestCase):
    def test_programs_match_real_python(self):
        for name, text in PROGRAMS_LIKE_PYTHON.items():
            with self.subTest(programa=name):
                source = program(text)
                trace = trace_of(source)
                self.assertIsNone(final_error(trace))
                self.assertEqual(final_output(trace), real_python_output(source))

    def test_error_messages_explain_the_problem(self):
        for source, expected in MESSAGES.items():
            with self.subTest(codigo=source):
                error = final_error(trace_of(source))
                self.assertIsNotNone(error)
                self.assertIn(expected, error)

    def test_comprehension_variable_does_not_leak(self):
        trace = trace_of("i = 10\nx = [i for i in range(3)]\nprint(i)\n")
        self.assertEqual(final_output(trace), "10\n")

    def test_new_values_are_serialized(self):
        trace = trace_of("a = 2.5\nb = (1, 'x')\nc = {'k': [1]}\n")
        variables = trace["steps"][-1]["globals"]
        self.assertEqual(variables["a"], {"type": "float", "value": 2.5, "text": "2.5"})
        self.assertEqual(variables["b"]["type"], "tuple")
        self.assertEqual([item["value"] for item in variables["b"]["value"]], [1, "x"])
        self.assertEqual(variables["c"]["type"], "dict")
        self.assertIn("id", variables["c"])
        key, value = variables["c"]["value"][0]
        self.assertEqual(key, {"type": "str", "value": "k"})
        self.assertEqual(value["type"], "list")


class SyntaxDiagnosisTests(unittest.TestCase):
    CASES = {
        "print(1 +)\n": (1, "falta un valor después de '+'"),
        "if x == :\n    pass\n": (1, "falta un valor después de '=='"),
        "print('a' 'b' 3)\n": (1, "falta un operador o una coma entre 'b' y '3'"),
        "print(len(x)\n": (1, "este '(' no se cerró con ')'"),
        "x = [1, 2\ny = 3\n": (1, "este '[' no se cerró con ']'"),
        "x = foo(1,\n    2 3)\n": (2, "falta un operador o una coma entre '2' y '3'"),
        "x = [1, 2,\n    3 +]\n": (2, "falta un valor después de '+'"),
        "notas = [1]\nprint('a', len(notas)\nprint('b')\n": (2, "este '(' no se cerró con ')'"),
        "for i in range(3)\n    print(i)\n": (1, "falta ':'"),
    }

    def test_syntax_errors_point_to_the_cause(self):
        for source, (line, message) in self.CASES.items():
            with self.subTest(codigo=source):
                with self.assertRaises(PythonSyntaxError) as context:
                    parse_program(source)
                self.assertEqual(context.exception.line, line)
                self.assertIn(message, context.exception.message)

    def test_multiline_call_is_valid(self):
        parse_program("total = max(1,\n    2)\n")


class ExpandedAnalysisTests(unittest.TestCase):
    def test_plural_features_use_plural_verb(self):
        problems = analyze_source("f = lambda x: x\n")["problems"]
        self.assertEqual(problems[0]["message"], "Las funciones lambda no forman parte del subconjunto de Python soportado")
        problems = analyze_source("import math\n")["problems"]
        self.assertIn("no forma parte", problems[0]["message"])

    def test_unsupported_builtin_is_a_problem_not_a_misleading_warning(self):
        result = analyze_source("datos = [1, 2]\nprint(divmod(5, 2), datos)\n")
        self.assertEqual([problem["line"] for problem in result["problems"]], [2])
        self.assertIn("'divmod()'", result["problems"][0]["message"])
        self.assertEqual(result["warnings"], [])

    def test_user_function_can_reuse_a_builtin_name(self):
        result = analyze_source("def divmod(a):\n    return a\nprint(divmod(3))\n")
        self.assertEqual(result["problems"], [])

    def test_names_read_in_fstrings_count_as_used(self):
        result = analyze_source("nombre = 'Ana'\nprint(f'hola {nombre}')\n")
        self.assertEqual(result["warnings"], [])
        result = analyze_source("print(f'hola {nombr}')\n")
        self.assertEqual([warning["kind"] for warning in result["warnings"]], ["nombre-sin-definir"])

    def test_local_names_are_suggested_for_typos(self):
        result = analyze_source("def f(total):\n    return totl\nprint(f(1))\n")
        self.assertIn("¿quiso decir 'total'?", result["warnings"][0]["message"])


if __name__ == "__main__":
    unittest.main()
