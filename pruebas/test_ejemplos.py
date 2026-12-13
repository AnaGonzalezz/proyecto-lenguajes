import subprocess
import sys
import unittest
from pathlib import Path

from pruebas.utilidades import final_error, final_output, trace_of

EXAMPLES_DIRECTORY = Path(__file__).resolve().parent.parent / "ejemplos"


def real_python_output(program_path):
    completed = subprocess.run(
        [sys.executable, "-I", str(program_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        env={"PYTHONIOENCODING": "utf-8", "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
    )
    return completed.stdout


class ExampleTests(unittest.TestCase):
    def test_examples_match_real_python(self):
        examples = sorted(path for path in EXAMPLES_DIRECTORY.glob("*.py") if "error" not in path.stem)
        self.assertTrue(examples)
        for program_path in examples:
            with self.subTest(ejemplo=program_path.name):
                trace = trace_of(program_path.read_text(encoding="utf-8"))
                self.assertIsNone(final_error(trace))
                self.assertEqual(final_output(trace), real_python_output(program_path))

    def test_error_examples_end_with_an_error_step(self):
        for program_path in sorted(EXAMPLES_DIRECTORY.glob("*error*.py")):
            with self.subTest(ejemplo=program_path.name):
                trace = trace_of(program_path.read_text(encoding="utf-8"))
                self.assertIsNotNone(final_error(trace))


if __name__ == "__main__":
    unittest.main()
