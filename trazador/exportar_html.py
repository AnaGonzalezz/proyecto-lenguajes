import json
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "visor" / "visor.html"
EMBEDDED_TRACE_PLACEHOLDER = '<script id="traza-embebida" type="application/json">null</script>'


def export_html(trace, destination):
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if EMBEDDED_TRACE_PLACEHOLDER not in template:
        raise ValueError(f"La plantilla {TEMPLATE_PATH} no tiene el espacio para la traza embebida.")
    payload = json.dumps(trace, ensure_ascii=False).replace("<", "\\u003c")
    embedded = f'<script id="traza-embebida" type="application/json">{payload}</script>'
    Path(destination).write_text(template.replace(EMBEDDED_TRACE_PLACEHOLDER, embedded), encoding="utf-8")
