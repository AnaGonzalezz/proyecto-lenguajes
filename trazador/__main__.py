import argparse
import json
import sys
from pathlib import Path

from .exportar_html import export_html
from .interprete import generate_trace


class SpanishArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"Error en los argumentos: {message}\n")


def build_argument_parser():
    parser = SpanishArgumentParser(
        prog="python -m trazador",
        description="Ejecuta un programa escrito en un subconjunto de Python y genera su traza paso a paso.",
        add_help=False,
    )
    parser.add_argument("programa", help="archivo .py que se va a ejecutar")
    parser.add_argument("-o", "--json", metavar="TRAZA.json", help="archivo donde se guarda la traza en JSON")
    parser.add_argument("--html", metavar="VISOR.html", help="archivo HTML del visor con la traza embebida")
    parser.add_argument("-h", "--help", action="help", help="muestra esta ayuda y termina")
    return parser


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    arguments = build_argument_parser().parse_args()
    program_path = Path(arguments.programa)
    try:
        source = program_path.read_text(encoding="utf-8")
    except OSError:
        print(f"No se pudo leer el archivo '{program_path}'.", file=sys.stderr)
        return 2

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
    if steps and steps[-1]["event"] == "error":
        print(steps[-1]["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
