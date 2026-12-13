import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from trazador.exportar_html import export_html
from trazador.interprete import generate_trace

EXAMPLES_DIRECTORY = PROJECT_ROOT / "ejemplos"
OUTPUT_DIRECTORY = EXAMPLES_DIRECTORY / "salidas"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUTPUT_DIRECTORY.mkdir(exist_ok=True)
    for program_path in sorted(EXAMPLES_DIRECTORY.glob("*.py")):
        trace = generate_trace(program_path.read_text(encoding="utf-8"))
        trace["file"] = program_path.name
        json_path = OUTPUT_DIRECTORY / f"{program_path.stem}.json"
        json_path.write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
        export_html(trace, OUTPUT_DIRECTORY / f"{program_path.stem}.html")
        last_event = trace["steps"][-1]["event"] if trace["steps"] else "vacío"
        print(f"{program_path.name}: {len(trace['steps'])} pasos, último evento: {last_event}")


if __name__ == "__main__":
    main()
