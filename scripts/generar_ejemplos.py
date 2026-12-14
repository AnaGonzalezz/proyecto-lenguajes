import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from trazador.exportar_html import export_html
from trazador.interprete import generate_trace
from trazador.transformaciones import TransformationError, correct_source, line_ending, rename_symbol

EXAMPLES_DIRECTORY = PROJECT_ROOT / "ejemplos"
OUTPUT_DIRECTORY = EXAMPLES_DIRECTORY / "salidas"
TRANSFORMATIONS_DIRECTORY = OUTPUT_DIRECTORY / "transformaciones"

TRANSFORMATIONS = [
    {
        "titulo": "Corrección automática",
        "entrada": "09_advertencias.py",
        "salida": "09_advertencias_corregido.py",
        "comando": "python -m trazador ejemplos/09_advertencias.py --corregir",
        "accion": ("corregir",),
    },
    {
        "titulo": "Renombrar una variable local (solo cambia dentro de ordenar)",
        "entrada": "13_merge_sort.py",
        "salida": "13_merge_sort_renombrado.py",
        "comando": "python -m trazador ejemplos/13_merge_sort.py --renombrar izquierda mitad_izquierda --linea 25",
        "accion": ("renombrar", "izquierda", "mitad_izquierda", 25),
    },
    {
        "titulo": "Renombrar una variable global",
        "entrada": "21_inventario.py",
        "salida": "21_inventario_renombrado.py",
        "comando": "python -m trazador ejemplos/21_inventario.py --renombrar total total_vendido",
        "accion": ("renombrar", "total", "total_vendido", None),
    },
    {
        "titulo": "Renombrado rechazado: el nombre nuevo ya existe",
        "entrada": "21_inventario.py",
        "salida": None,
        "comando": "python -m trazador ejemplos/21_inventario.py --renombrar total precios",
        "accion": ("renombrar", "total", "precios", None),
    },
    {
        "titulo": "Corrección rechazada: el programa tiene un error de sintaxis",
        "entrada": "19_error_sintaxis.py",
        "salida": None,
        "comando": "python -m trazador ejemplos/19_error_sintaxis.py --corregir",
        "accion": ("corregir",),
    },
]


def apply_transformation(source, action):
    if action[0] == "corregir":
        return correct_source(source)
    return rename_symbol(source, *action[1:])


def generate_traces():
    for program_path in sorted(EXAMPLES_DIRECTORY.glob("*.py")):
        trace = generate_trace(program_path.read_text(encoding="utf-8"))
        trace["file"] = program_path.name
        json_path = OUTPUT_DIRECTORY / f"{program_path.stem}.json"
        json_path.write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
        export_html(trace, OUTPUT_DIRECTORY / f"{program_path.stem}.html")
        last_event = trace["steps"][-1]["event"] if trace["steps"] else "vacío"
        print(f"{program_path.name}: {len(trace['steps'])} pasos, último evento: {last_event}")


def generate_transformations():
    TRANSFORMATIONS_DIRECTORY.mkdir(exist_ok=True)
    report = ["Ejemplos de manipulación automática de código fuente", "=" * 52, ""]
    for number, transformation in enumerate(TRANSFORMATIONS, start=1):
        input_path = EXAMPLES_DIRECTORY / transformation["entrada"]
        source = input_path.read_text(encoding="utf-8")
        report += [f"{number}. {transformation['titulo']}", f"   Entrada:  ejemplos/{transformation['entrada']}", f"   Comando:  {transformation['comando']}"]
        try:
            result = apply_transformation(source, transformation["accion"])
        except TransformationError as error:
            report += [f"   Resultado: rechazado, {error.message}", ""]
            print(f"{transformation['entrada']}: rechazado")
            continue
        (TRANSFORMATIONS_DIRECTORY / transformation["salida"]).write_text(result["codigo"], encoding="utf-8", newline=line_ending(input_path))
        report.append(f"   Salida:   ejemplos/salidas/transformaciones/{transformation['salida']}")
        report.append("   Cambios:")
        report += [f"     - línea {change['linea']}: {change['descripcion']}" for change in result["cambios"]]
        report.append("")
        print(f"{transformation['entrada']} -> {transformation['salida']}: {len(result['cambios'])} cambio(s)")
    (TRANSFORMATIONS_DIRECTORY / "cambios.txt").write_text("\n".join(report) + "\n", encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUTPUT_DIRECTORY.mkdir(exist_ok=True)
    generate_traces()
    generate_transformations()


if __name__ == "__main__":
    main()
