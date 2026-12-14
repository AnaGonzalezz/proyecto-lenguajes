import argparse
import json
import sys
from pathlib import Path

from .exportar_html import export_html
from .interprete import generate_trace
from .servidor import serve
from .transformaciones import TransformationError, correct_source, line_ending, rename_symbol


class SpanishHelpFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        return super().add_usage(usage, actions, groups, prefix="uso: ")


class SpanishArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"Error en los argumentos: {message}\n")


def build_argument_parser():
    parser = SpanishArgumentParser(
        prog="python -m trazador",
        description="Ejecuta un programa escrito en un subconjunto de Python y genera su traza paso a paso.",
        add_help=False,
        formatter_class=SpanishHelpFormatter,
    )
    parser._positionals.title = "argumentos"
    parser._optionals.title = "opciones"
    parser.add_argument("programa", nargs="?", help="archivo .py que se va a ejecutar")
    parser.add_argument("-o", "--json", metavar="TRAZA.json", help="archivo donde se guarda la traza en JSON")
    parser.add_argument("--html", metavar="VISOR.html", help="archivo HTML del visor con la traza embebida")
    parser.add_argument("--servir", action="store_true", help="abre el visor con editor en un servidor local")
    parser.add_argument("--puerto", type=int, default=8000, help="puerto del servidor local (por defecto 8000)")
    parser.add_argument("--sin-navegador", action="store_true", help="no abre el navegador al iniciar el servidor")
    parser.add_argument("--corregir", action="store_true", help="corrige nombres mal escritos y quita el código inalcanzable")
    parser.add_argument("--renombrar", nargs=2, metavar=("VIEJO", "NUEVO"), help="renombra una variable o función respetando su ámbito")
    parser.add_argument("--linea", type=int, metavar="N", help="con --renombrar: línea donde está la variable local a renombrar")
    parser.add_argument("--salida-codigo", metavar="ARCHIVO.py", help="archivo donde se guarda el código transformado (por defecto, la salida estándar)")
    parser.add_argument("-h", "--help", action="help", help="muestra esta ayuda y termina")
    return parser


def transform(arguments, source, newline):
    if arguments.corregir and arguments.renombrar:
        print("Use --corregir o --renombrar, no ambas a la vez.", file=sys.stderr)
        return 2
    try:
        if arguments.corregir:
            result = correct_source(source)
        else:
            result = rename_symbol(source, arguments.renombrar[0], arguments.renombrar[1], arguments.linea)
    except TransformationError as error:
        print(f"No se pudo transformar el programa: {error.message}", file=sys.stderr)
        return 1
    if arguments.salida_codigo:
        Path(arguments.salida_codigo).write_text(result["codigo"], encoding="utf-8", newline=newline)
    else:
        sys.stdout.write(result["codigo"])
    if not result["cambios"]:
        print("No hubo nada que cambiar.", file=sys.stderr)
    for change in result["cambios"]:
        print(f"  línea {change['linea']}: {change['descripcion']}", file=sys.stderr)
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    argument_parser = build_argument_parser()
    arguments = argument_parser.parse_args()
    if arguments.servir:
        return serve(arguments.puerto, not arguments.sin_navegador)
    if arguments.programa is None:
        argument_parser.error("indique el archivo .py a ejecutar o use --servir")
    program_path = Path(arguments.programa)
    try:
        source = program_path.read_text(encoding="utf-8")
    except OSError:
        print(f"No se pudo leer el archivo '{program_path}'.", file=sys.stderr)
        return 2

    if arguments.corregir or arguments.renombrar:
        return transform(arguments, source, line_ending(program_path))
    if arguments.linea is not None or arguments.salida_codigo:
        argument_parser.error("--linea y --salida-codigo solo se usan con --corregir o --renombrar")

    trace = generate_trace(source)
    trace["file"] = program_path.name
    if arguments.json:
        Path(arguments.json).write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
    if arguments.html:
        export_html(trace, arguments.html)
    if not arguments.json and not arguments.html:
        print(json.dumps(trace, ensure_ascii=False, indent=1))

    steps = trace["steps"]
    print(f"Traza generada para '{program_path.name}': {len(steps)} pasos.", file=sys.stderr)
    analysis = trace.get("analysis")
    if analysis and analysis["warnings"]:
        print("Advertencias del análisis estático:", file=sys.stderr)
        for warning in analysis["warnings"]:
            print(f"  línea {warning['line']}: {warning['message']}", file=sys.stderr)
    if steps and steps[-1]["event"] == "error":
        print(steps[-1]["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
