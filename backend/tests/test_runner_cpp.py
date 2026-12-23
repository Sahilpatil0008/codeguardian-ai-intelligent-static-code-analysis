"""
Phase 15 Part B: Run Code for C and C++ - compile with gcc/g++ into an
isolated temp binary, then execute it, under the same sandbox (timeout,
memory cap, no network, scrubbed env) as the existing Python path. Skipped
entirely if this machine has no gcc/g++ (CI-safe - never assumes a compiler
toolchain is present).
"""
import os
import shutil
import tempfile

os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t15cpp.db"))

import pytest
from fastapi.testclient import TestClient

from app.api import runner
from app.main import app

client = TestClient(app)

HAS_GCC = shutil.which("gcc") is not None
HAS_GPP = shutil.which("g++") is not None

pytestmark = pytest.mark.skipif(not (HAS_GCC and HAS_GPP), reason="gcc/g++ not installed on this machine")


def run(code, language, stdin=None, timeout=5):
    payload = {"code": code, "language": language, "timeout": timeout}
    if stdin is not None:
        payload["stdin"] = stdin
    return client.post("/api/code/run", json=payload).json()


BUBBLE_SORT_C = """
#include <stdio.h>
void bubble_sort(int arr[], int n) {
    for (int i = 0; i < n - 1; i++)
        for (int j = 0; j < n - i - 1; j++)
            if (arr[j] > arr[j+1]) { int t = arr[j]; arr[j] = arr[j+1]; arr[j+1] = t; }
}
int main() {
    int n;
    scanf("%d", &n);
    int arr[100];
    for (int i = 0; i < n; i++) scanf("%d", &arr[i]);
    bubble_sort(arr, n);
    for (int i = 0; i < n; i++) printf("%d ", arr[i]);
    printf("\\n");
    return 0;
}
"""

GREETER_CPP = """
#include <iostream>
class Greeter {
public:
    Greeter(std::string name) : name_(name) {}
    void greet() { std::cout << "Hello, " << name_ << "!" << std::endl; }
private:
    std::string name_;
};
int main() {
    Greeter g("CodeGuardian");
    g.greet();
    return 0;
}
"""


def test_compilers_available_reports_true_on_this_machine():
    avail = runner.compilers_available()
    assert avail["c"] is True
    assert avail["cpp"] is True


def test_c_bubble_sort_round_trip_with_stdin():
    r = run(BUBBLE_SORT_C, "c", stdin="5\n3 1 4 1 5\n")
    assert r["status"] == "success"
    assert r["exit_code"] == 0
    assert r["stdout"].split() == ["1", "1", "3", "4", "5"]


def test_cpp_class_and_cout_round_trip():
    r = run(GREETER_CPP, "cpp")
    assert r["status"] == "success"
    assert r["exit_code"] == 0
    assert "Hello, CodeGuardian!" in r["stdout"]


def test_c_compile_error_surfaces_real_compiler_message_not_generic_failure():
    r = run("int main() { int x = ; return 0; }", "c")
    assert r["status"] == "compile_error"
    assert r["stage"] == "compile"
    assert "error" in r["stderr"].lower()
    assert r["stdout"] == ""


def test_cpp_compile_error_surfaces_real_compiler_message():
    r = run("int main() { std::cout << \"missing include\"; }", "cpp")
    assert r["status"] == "compile_error"
    assert r["stage"] == "compile"
    assert r["stderr"]


def test_c_runtime_nonzero_exit_distinct_from_compile_error():
    r = run("int main() { return 7; }", "c")
    assert r["status"] == "runtime_error"
    assert r["exit_code"] == 7


def test_c_segfault_reported_as_runtime_error_with_signal():
    r = run("int main() { int *p = 0; return *p; }", "c")
    assert r["status"] == "runtime_error"
    assert r["exit_code"] == -11


def test_c_infinite_loop_times_out_does_not_hang():
    r = run("int main() { while(1) {} return 0; }", "c", timeout=3)
    assert r["status"] in ("timeout",)
    assert r["duration_s"] < 6  # bounded, never hangs the test/server


def test_c_blocked_system_call_is_sandboxed():
    r = run('#include <stdlib.h>\nint main() { system("ls"); return 0; }', "c")
    assert r["status"] == "sandbox_error"
    assert r.get("blocked") is True
    assert any("system" in reason for reason in r.get("reasons", []))


def test_cpp_blocked_network_header_is_sandboxed():
    r = run('#include <sys/socket.h>\nint main() { return 0; }', "cpp")
    assert r["status"] == "sandbox_error"
    assert r.get("blocked") is True


def test_c_style_in_cpp_file_still_compiles_and_runs():
    """A .cpp file using plain C-style arrays/printf (no classes) must still
    compile and run - cpp is a strict superset for this purpose."""
    r = run('#include <cstdio>\nint main() { printf("plain c-style in cpp\\n"); return 0; }', "cpp")
    assert r["status"] == "success"
    assert "plain c-style in cpp" in r["stdout"]
