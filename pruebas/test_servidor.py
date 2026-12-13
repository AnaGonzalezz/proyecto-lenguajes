import json
import threading
import unittest
import urllib.error
import urllib.request

from trazador.interprete import generate_trace
from trazador.servidor import CATEGORY_ORDER, create_server


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, path, payload=None, headers=None):
        data = None if payload is None else (payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8"))
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers or {})
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def test_root_serves_the_landing(self):
        status, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("Cómo funciona", body.decode("utf-8"))

    def test_app_serves_the_viewer(self):
        status, body = self.request("/app")
        self.assertEqual(status, 200)
        self.assertIn('id="area-editor"', body.decode("utf-8"))

    def test_examples_are_listed_with_descriptions(self):
        status, body = self.request("/api/ejemplos")
        examples = {example["nombre"]: example for example in json.loads(body)}
        self.assertEqual(status, 200)
        self.assertEqual(examples["02_factorial.py"]["titulo"], "Factorial recursivo")
        self.assertTrue(all(example["descripcion"] for example in examples.values()))

    def test_every_example_has_a_known_category(self):
        _, body = self.request("/api/ejemplos")
        categories = {example["categoria"] for example in json.loads(body)}
        self.assertTrue(categories <= set(CATEGORY_ORDER))
        self.assertIn("Estructuras de datos", categories)

    def test_fonts_are_served_and_paths_are_restricted(self):
        status, body = self.request("/fuentes/archivo-latin.woff2")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 1000)
        status, _ = self.request("/fuentes/..%2Fvisor.html")
        self.assertEqual(status, 404)

    def analyze(self, code):
        status, body = self.request("/api/analizar", {"codigo": code})
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_analysis_reports_syntax_errors(self):
        result = self.analyze("x = 1\nif x = 2:\n    print(x)\n")
        self.assertEqual(result["syntaxError"]["line"], 2)
        self.assertIn("'=='", result["syntaxError"]["message"])

    def test_analysis_reports_unsupported_constructions(self):
        result = self.analyze("x = {1, 2}\nprint(x)\n")
        self.assertIsNone(result["syntaxError"])
        self.assertEqual([problem["line"] for problem in result["problems"]], [1])

    def test_analysis_reports_warnings_without_running(self):
        result = self.analyze("while True:\n    print(totl)\n")
        kinds = {warning["kind"] for warning in result["warnings"]}
        self.assertIn("nombre-sin-definir", kinds)
        self.assertIn("ciclo-infinito", kinds)

    def test_trace_matches_the_interpreter(self):
        code = "def doble(x):\n    return x * 2\nprint(doble(4))\n"
        status, body = self.request("/api/trazar", {"codigo": code, "nombre": "doble.py"})
        trace = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(trace["file"], "doble.py")
        expected = generate_trace(code)
        self.assertEqual(trace["steps"], expected["steps"])
        self.assertEqual(trace["steps"][-1]["output"], "8\n")

    def test_invalid_request_is_rejected(self):
        status, body = self.request("/api/trazar", b"no es json")
        self.assertEqual(status, 400)
        self.assertIn("codigo", json.loads(body)["error"])

    def test_foreign_origin_is_rejected(self):
        status, _ = self.request("/api/trazar", {"codigo": "x = 1\n"}, {"Origin": "http://sitio-malicioso.example"})
        self.assertEqual(status, 403)

    def test_foreign_host_is_rejected(self):
        status, _ = self.request("/", headers={"Host": "sitio-malicioso.example"})
        self.assertEqual(status, 403)

    def test_unknown_path(self):
        status, _ = self.request("/no-existe")
        self.assertEqual(status, 404)

    def transform(self, payload):
        status, body = self.request("/api/transformar", payload)
        return status, json.loads(body)

    def test_transform_corrects_code(self):
        status, result = self.transform({"codigo": "valor = 1\nprint(valr)\n", "accion": "corregir"})
        self.assertEqual(status, 200)
        self.assertEqual(result["codigo"], "valor = 1\nprint(valor)\n")
        self.assertEqual(result["cambios"][0]["linea"], 2)

    def test_transform_renames_a_symbol(self):
        payload = {"codigo": "x = 1\nprint(x)\n", "accion": "renombrar", "nombre": "x", "nuevo": "contador", "linea": 2}
        status, result = self.transform(payload)
        self.assertEqual(status, 200)
        self.assertEqual(result["codigo"], "contador = 1\nprint(contador)\n")

    def test_transform_reports_invalid_requests(self):
        status, result = self.transform({"codigo": "x = 1\n", "accion": "renombrar", "nombre": "x", "nuevo": "if", "linea": 1})
        self.assertEqual(status, 422)
        self.assertIn("palabra reservada", result["error"])
        status, result = self.transform({"codigo": "x = 1\n", "accion": "borrar"})
        self.assertEqual(status, 422)
        status, result = self.transform({"codigo": "x = 1\n", "accion": "renombrar", "nombre": "x"})
        self.assertEqual(status, 422)


if __name__ == "__main__":
    unittest.main()
