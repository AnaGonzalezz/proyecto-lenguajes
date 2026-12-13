import json
import os
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .analisis_estatico import analyze_source
from .exportar_html import TEMPLATE_PATH
from .interprete import generate_trace

EXAMPLES_DIRECTORY = Path(__file__).resolve().parent.parent / "ejemplos"
LANDING_PATH = TEMPLATE_PATH.parent / "inicio.html"
MAX_BODY_BYTES = 200_000
MAX_FILE_NAME_LENGTH = 80
LOCAL_HOSTS = ("127.0.0.1", "localhost")
LANDING_ROUTES = ("/", "/index.html", "/inicio")
APP_ROUTES = ("/app", "/app/", "/visor.html")

EXAMPLE_DESCRIPTIONS = {
    "01_euclides.py": ("Máximo común divisor", "El algoritmo de Euclides con un ciclo while y decisiones if/elif/else."),
    "02_factorial.py": ("Factorial recursivo", "Mira cómo crece y se vacía la pila de llamadas en una recursión."),
    "03_fibonacci.py": ("Fibonacci", "La recursión doble se despliega como un árbol de llamadas."),
    "04_burbuja.py": ("Ordenamiento burbuja", "Observa cómo se intercambian los elementos de la lista hasta quedar ordenada."),
    "05_busqueda_binaria.py": ("Búsqueda binaria", "Los índices izquierda, medio y derecha acorralan al valor buscado."),
    "06_suma_lista.py": ("Suma de una lista", "Recorrido con for, append y una función acumuladora."),
    "07_for_range.py": ("Recorridos con range", "range con inicio, fin y paso negativo, y construcción de cadenas."),
    "08_error_indice.py": ("Error de índice", "Un error típico: acceder a una posición que no existe en la lista."),
    "09_advertencias.py": ("Análisis estático", "Recursión mutua, código inalcanzable y nombres mal escritos detectados sin ejecutar."),
}


def list_examples():
    examples = []
    for path in sorted(EXAMPLES_DIRECTORY.glob("*.py")):
        title, description = EXAMPLE_DESCRIPTIONS.get(path.name, (path.stem.replace("_", " "), ""))
        examples.append({
            "nombre": path.name,
            "titulo": title,
            "descripcion": description,
            "codigo": path.read_text(encoding="utf-8"),
        })
    return examples


class InvalidRequest(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class TracerRequestHandler(BaseHTTPRequestHandler):
    server_version = "VisualizadorPython"

    def log_message(self, format, *args):
        return

    def send_bytes(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_bytes(status, body, "application/json; charset=utf-8")

    def send_page(self, path):
        self.send_bytes(HTTPStatus.OK, path.read_bytes(), "text/html; charset=utf-8")

    def host_allowed(self):
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in {f"{host}:{port}" for host in LOCAL_HOSTS}

    def origin_allowed(self):
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        port = self.server.server_address[1]
        return origin in {f"http://{host}:{port}" for host in LOCAL_HOSTS}

    def path_only(self):
        return self.path.split("?", 1)[0]

    def do_GET(self):
        if not self.host_allowed():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Solo se aceptan peticiones locales."})
            return
        path = self.path_only()
        if path in LANDING_ROUTES:
            self.send_page(LANDING_PATH)
        elif path in APP_ROUTES:
            self.send_page(TEMPLATE_PATH)
        elif path == "/api/ejemplos":
            self.send_json(HTTPStatus.OK, list_examples())
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Recurso no encontrado."})

    def read_code_request(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY_BYTES:
            raise InvalidRequest(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "El programa es demasiado grande.")
        try:
            request = json.loads(self.rfile.read(length).decode("utf-8"))
            code = request["codigo"]
            if not isinstance(code, str):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise InvalidRequest(
                HTTPStatus.BAD_REQUEST, "La petición debe ser un JSON con el campo 'codigo' de tipo texto."
            )
        return request, code

    def do_POST(self):
        if not self.host_allowed() or not self.origin_allowed():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Solo se aceptan peticiones locales."})
            return
        path = self.path_only()
        if path not in ("/api/trazar", "/api/analizar"):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Recurso no encontrado."})
            return
        try:
            request, code = self.read_code_request()
        except InvalidRequest as error:
            self.send_json(error.status, {"error": error.message})
            return
        if path == "/api/analizar":
            self.send_json(HTTPStatus.OK, analyze_source(code))
            return
        name = request.get("nombre")
        trace = generate_trace(code)
        trace["file"] = name[:MAX_FILE_NAME_LENGTH] if isinstance(name, str) and name else "programa.py"
        self.send_json(HTTPStatus.OK, trace)


class LocalServer(HTTPServer):
    allow_reuse_address = os.name != "nt"


def create_server(port):
    return LocalServer(("127.0.0.1", port), TracerRequestHandler)


def serve(port, open_browser):
    try:
        server = create_server(port)
    except OSError:
        print(f"No se pudo abrir el puerto {port}. Pruebe con otro, por ejemplo: --puerto {port + 1}", flush=True)
        return 2
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Visualizador disponible en {url}", flush=True)
    print("Pulse Ctrl+C para detener el servidor.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Servidor detenido.", flush=True)
    finally:
        server.server_close()
    return 0
