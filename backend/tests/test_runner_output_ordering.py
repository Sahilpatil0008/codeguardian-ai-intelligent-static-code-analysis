"""Phase 1, P0 bug #1: stdin is a pipe, not a TTY, so nothing the user
"typed" is echoed, and input()'s own prompt never ends with a newline -
the reported bug was the prompt and the program's own output running
together on one line ("Enter a number: The square root of 7.0 is ...").
The runner must show: the prompt, the supplied input line, then program
output on its own line."""
from app.api.runner import run_isolated

SQRT_CODE = (
    "import math\n"
    "num = float(input(\"Enter a number: \"))\n"
    "result = math.sqrt(num)\n"
    "print(f\"The square root of {num} is {result}\")\n"
)


def test_square_root_program_runs_with_input_7():
    r = run_isolated(SQRT_CODE, stdin_data="7\n")
    assert r["status"] == "success"
    assert "2.6457513110645907" in r["stdout"]


def test_prompt_input_and_output_are_on_separate_lines():
    r = run_isolated(SQRT_CODE, stdin_data="7\n")
    lines = r["stdout"].splitlines()
    assert lines[0] == "Enter a number: "
    assert lines[1] == "7"
    assert lines[2] == "The square root of 7.0 is 2.6457513110645907"
    # the original bug: prompt and output concatenated on one line
    assert "Enter a number: The square root" not in r["stdout"]


def test_bare_input_with_no_prompt_does_not_add_a_stray_blank_line():
    r = run_isolated('name = input()\nprint("Hi", name)\n', stdin_data="Ved\n")
    assert r["status"] == "success"
    assert r["stdout"] == "Ved\nHi Ved\n"


def test_multiple_prompts_each_echoed_in_order():
    code = 'a = int(input("First: "))\nb = int(input("Second: "))\nprint("Sum =", a + b)\n'
    r = run_isolated(code, stdin_data="10\n20\n")
    assert r["stdout"] == "First: \n10\nSecond: \n20\nSum = 30\n"
