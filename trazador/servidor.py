import json
import os
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .analisis_estatico import analyze_source
from .exportar_html import TEMPLATE_PATH
from .interprete import generate_trace
from .transformaciones import TransformationError, correct_source, rename_symbol

EXAMPLES_DIRECTORY = Path(__file__).resolve().parent.parent / "ejemplos"
LANDING_PATH = TEMPLATE_PATH.parent / "inicio.html"
MAX_BODY_BYTES = 200_000
MAX_FILE_NAME_LENGTH = 80
LOCAL_HOSTS = ("127.0.0.1", "localhost")
LANDING_ROUTES = ("/", "/index.html", "/inicio")
APP_ROUTES = ("/app", "/app/", "/visor.html")

FONTS_DIRECTORY = TEMPLATE_PATH.parent / "fuentes"
FONT_PREFIX = "/fuentes/"

CATEGORY_ORDER = ("Fundamentos", "Estructuras de datos", "Ordenamiento", "Búsqueda y recursión", "Errores y análisis")

EXAMPLE_DESCRIPTIONS = {
    "01_euclides.py": ("Fundamentos", "Máximo común divisor (Euclides)", "El algoritmo de Euclides con un ciclo while y decisiones if/elif/else."),
    "02_factorial.py": ("Búsqueda y recursión", "Factorial recursivo", "Mira cómo crece y se vacía la pila de llamadas en una recursión."),
    "03_fibonacci.py": ("Búsqueda y recursión", "Fibonacci recursivo", "La recursión doble se despliega como un árbol de llamadas."),
    "04_burbuja.py": ("Ordenamiento", "Ordenamiento burbuja", "Compara vecinos e intercambia hasta que la lista queda ordenada."),
    "05_busqueda_binaria.py": ("Búsqueda y recursión", "Búsqueda binaria", "Los índices izquierda, medio y derecha acorralan al valor buscado."),
    "06_suma_lista.py": ("Fundamentos", "Suma de una lista", "Recorrido con for, append y una función acumuladora."),
    "07_for_range.py": ("Fundamentos", "Ciclos con range", "range con inicio, fin y paso negativo, y construcción de cadenas."),
    "08_error_indice.py": ("Errores y análisis", "Error: índice fuera de rango", "Un error típico: acceder a una posición que no existe en la lista."),
    "09_advertencias.py": ("Errores y análisis", "Advertencias del análisis estático", "Recursión mutua, código inalcanzable y nombres mal escritos detectados sin ejecutar."),
    "10_seleccion.py": ("Ordenamiento", "Ordenamiento por selección", "En cada vuelta busca el mínimo de lo que falta y lo lleva a su lugar."),
    "11_insercion.py": ("Ordenamiento", "Ordenamiento por inserción", "Desplaza los mayores a la derecha para insertar cada elemento en su sitio."),
    "12_quicksort.py": ("Ordenamiento", "Ordenamiento rápido (quicksort)", "Particiona alrededor de un pivote y ordena cada mitad recursivamente."),
    "13_merge_sort.py": ("Ordenamiento", "Ordenamiento por mezcla (merge sort)", "Divide la lista en mitades, las ordena y las mezcla en una sola."),
    "14_pila_parentesis.py": ("Estructuras de datos", "Pila: paréntesis balanceados", "Una pila con append y pop decide si cada cierre tiene su apertura."),
    "15_cola_turnos.py": ("Estructuras de datos", "Cola: turnos de atención", "Quien llega primero se atiende primero: append al final y pop(0) al frente."),
    "16_matriz.py": ("Estructuras de datos", "Matriz: transponer filas y columnas", "Listas de listas recorridas por filas y columnas."),
    "17_lista_enlazada.py": ("Estructuras de datos", "Lista enlazada con nodos", "Nodos con valor y siguiente; insertar es cambiar un enlace."),
    "18_hanoi.py": ("Búsqueda y recursión", "Torres de Hanoi", "Tres llamadas por disco: la recursión clásica que se resuelve sola."),
    "19_error_sintaxis.py": ("Errores y análisis", "Error de sintaxis: paréntesis sin cerrar", "Entrada inválida: el parser de ANTLR rechaza el programa y señala el '(' que nunca se cerró."),
    "20_error_no_soportado.py": ("Errores y análisis", "Construcción no soportada: import", "Entrada fuera del subconjunto: el análisis estático lista cada construcción no soportada antes de ejecutar."),
    "21_inventario.py": ("Estructuras de datos", "Diccionario: inventario de una tienda", "Diccionarios, tuplas, decimales y f-strings para vender productos y llevar las existencias."),
}


def readable_title(stem):
    words = stem.split("_")
    if words and words[0].isdigit():
        words = words[1:]
    text = " ".join(words) or stem
    return text[:1].upper() + text[1:]


def list_examples():
    examples = []
    for path in sorted(EXAMPLES_DIRECTORY.glob("*.py")):
        category, title, description = EXAMPLE_DESCRIPTIONS.get(
            path.name, ("Fundamentos", readable_title(path.stem), "")
        )
        examples.append({
            "nombre": path.name,
            "categoria": category,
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

    def send_font(self, name):
        allowed = {font.name for font in FONTS_DIRECTORY.glob("*.woff2")}
        if name not in allowed:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Recurso no encontrado."})
            return
        self.send_bytes(HTTPStatus.OK, (FONTS_DIRECTORY / name).read_bytes(), "font/woff2")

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
        elif path.startswith(FONT_PREFIX):
            self.send_font(path[len(FONT_PREFIX):])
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

    def send_transformation(self, request, code):
        action = request.get("accion")
        try:
            if action == "corregir":
                result = correct_source(code)
            elif action == "renombrar":
                name, new_name, line = request.get("nombre"), request.get("nuevo"), request.get("linea")
                if not isinstance(name, str) or not isinstance(new_name, str) or not (line is None or isinstance(line, int)):
                    raise TransformationError("para renombrar se necesitan 'nombre' y 'nuevo' de tipo texto y 'linea' entera")
                result = rename_symbol(code, name, new_name, line)
            else:
                raise TransformationError("la acción debe ser 'corregir' o 'renombrar'")
        except TransformationError as error:
            self.send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": error.message})
            return
        self.send_json(HTTPStatus.OK, result)

    def do_POST(self):
        if not self.host_allowed() or not self.origin_allowed():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Solo se aceptan peticiones locales."})
            return
        path = self.path_only()
        if path not in ("/api/trazar", "/api/analizar", "/api/transformar"):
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
        if path == "/api/transformar":
            self.send_transformation(request, code)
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
