from trazador.interprete import generate_trace


def trace_of(source):
    return generate_trace(source)


def final_output(trace):
    return trace["steps"][-1]["output"] if trace["steps"] else ""


def final_error(trace):
    last_step = trace["steps"][-1]
    return last_step["error"] if last_step["event"] == "error" else None
