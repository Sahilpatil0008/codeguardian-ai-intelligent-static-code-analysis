"""
Tests for real C++ language support (Phase 15 Part A): tree-sitter-cpp
registration, the generalized C feature extractor, the cpp-specific rule
checks, and the end-to-end pipeline/API wiring. Uses only tiny inline
fixtures - never a real repo or the DiverseVul dataset.
"""
from __future__ import annotations

from app.analysis import rules_cpp
from app.analysis.pipeline import analyze_code
from app.core.ast_parser import walk
from app.core.feature_extractor_c import extract_c_function_features
from app.core.languages import PACKS, detect_language
from app.samples import SAMPLES

REAL_CPP = """
#include <iostream>
#include <stdexcept>
#include <vector>

namespace app {

template <typename T>
class Buffer {
public:
    Buffer(int n) { data_ = new T[n]; size_ = n; }
    ~Buffer() {}
    void grow(int n) {
        T* tmp = new T[n];
        delete tmp;
        data_ = tmp;
    }
private:
    T* data_;
    int size_;
};

class Resource {
public:
    Resource() { ptr_ = new int(5); }
private:
    int* ptr_;
};

void risky(std::vector<int>& v) {
    for (auto& x : v) {
        if (x == 0) v.erase(v.begin());
    }
}

void handle() {
    try {
        throw std::runtime_error("x");
    } catch (std::exception e) {
        std::cout << e.what();
    }
}

int Resource2_compute(int x) {
    return x * 2;
}

}  // namespace app
"""

C_STYLE_IN_CPP = """
#include <cstdio>
#include <cstring>

void greet(char *name) {
    char buf[32];
    gets(buf);
    strcpy(buf, name);
}
"""


# ------------------------------------------------------------- registration

def test_cpp_is_its_own_language_pack_distinct_from_c():
    assert "cpp" in PACKS
    assert PACKS["cpp"].name == "cpp"
    assert PACKS["cpp"].name != PACKS["c"].name


def test_cpp_extension_detection():
    for ext in (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"):
        assert detect_language(f"thing{ext}").name == "cpp"
    assert detect_language("thing.c").name == "c"


def test_ambiguous_h_extension_sniffs_cpp_content():
    assert detect_language("widget.h", "class Widget { public: Widget(); };").name == "cpp"
    assert detect_language("widget.h", "int add(int a, int b);").name == "c"
    assert detect_language("widget.h").name == "c"  # no content -> default stays C


def test_cpp_loops_include_real_range_for_node_type():
    # regression guard: an earlier version of this pack used the nonexistent
    # "range_based_for_statement" node type, so every range-based for loop
    # was silently invisible to complexity/hotspot counting.
    assert "for_range_loop" in PACKS["cpp"].loops
    assert "range_based_for_statement" not in PACKS["cpp"].loops


# ------------------------------------------------------------- parsing

def test_real_cpp_file_with_classes_templates_namespaces_parses_cleanly():
    result = PACKS["cpp"].parse(REAL_CPP)
    assert result.had_errors is False
    assert result.error_lines == []


def test_feature_extraction_does_not_crash_on_cpp_constructs():
    result = PACKS["cpp"].parse(REAL_CPP)
    fns = [n for n, _ in walk(result.tree.root_node) if n.type == "function_definition"]
    assert len(fns) >= 5
    for fn in fns:
        feats = extract_c_function_features(fn, result.source, pack=PACKS["cpp"])
        assert isinstance(feats["complexity"], int)
        assert feats["complexity"] >= 1


def test_cpp_pack_counts_range_based_for_loop_with_generalized_pack_arg():
    code = "void f(std::vector<int>& v) { for (auto& x : v) { x++; } }"
    result = PACKS["cpp"].parse(code)
    fn = next(n for n, _ in walk(result.tree.root_node) if n.type == "function_definition")
    feats_default = extract_c_function_features(fn, result.source)  # default pack=C
    feats_cpp = extract_c_function_features(fn, result.source, pack=PACKS["cpp"])
    assert feats_default["n_loops"] == 0   # C's node-type set misses it
    assert feats_cpp["n_loops"] == 1       # cpp's node-type set catches it


# ------------------------------------------------------------- cpp-only rules

def test_new_without_delete_flagged():
    result = PACKS["cpp"].parse(REAL_CPP)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    ids = {f.rule_id for f in findings}
    assert "CPP-B301" in ids


def test_new_array_delete_plain_mismatch_flagged():
    result = PACKS["cpp"].parse(REAL_CPP)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    mismatch = [f for f in findings if f.rule_id == "CPP-B302"]
    assert mismatch, "expected a new[]/delete mismatch finding"
    assert "tmp" in mismatch[0].title


def test_raw_owning_pointer_without_destructor_flagged():
    result = PACKS["cpp"].parse(REAL_CPP)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    owning = [f for f in findings if f.rule_id == "CPP-B303"]
    assert owning
    assert "Resource" in owning[0].title
    assert "ptr_" in owning[0].title


def test_class_with_destructor_is_not_flagged_for_owning_pointer():
    code = "class C { public: C(){p_=new int(1);} ~C(){delete p_;} private: int* p_; };"
    result = PACKS["cpp"].parse(code)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    assert not [f for f in findings if f.rule_id == "CPP-B303"]


def test_catch_by_value_flagged():
    result = PACKS["cpp"].parse(REAL_CPP)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    assert any(f.rule_id == "CPP-B304" for f in findings)


def test_catch_by_reference_is_not_flagged():
    code = "void f(){ try{}catch(std::exception& e){} }"
    result = PACKS["cpp"].parse(code)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    assert not [f for f in findings if f.rule_id == "CPP-B304"]


def test_catch_ellipsis_is_not_flagged():
    code = "void f(){ try{}catch(...){} }"
    result = PACKS["cpp"].parse(code)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    assert not [f for f in findings if f.rule_id == "CPP-B304"]


def test_range_for_erase_invalidation_flagged():
    result = PACKS["cpp"].parse(REAL_CPP)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    assert any(f.rule_id == "CPP-B305" for f in findings)


def test_c_style_checks_still_apply_inside_cpp_file():
    """C's rule coverage (strcpy/gets/buffer) must not be lost just because
    the file is classified as C++."""
    result = PACKS["cpp"].parse(C_STYLE_IN_CPP)
    findings = rules_cpp.run_rules(result, PACKS["cpp"])
    ids = {f.rule_id for f in findings}
    assert "C-S101" in ids  # gets()
    assert "C-S102" in ids  # strcpy()


# ------------------------------------------------------------- pipeline / API

def test_analyze_code_reports_cpp_language_not_c():
    report = analyze_code(REAL_CPP, filename="thing.cpp")
    assert report["language"] == "cpp"
    assert report["parse_ok"] is True


def test_analyze_code_cpp_findings_include_cpp_only_rules():
    report = analyze_code(REAL_CPP, filename="thing.cpp")
    ids = {f["rule_id"] for f in report["findings"]}
    assert ids & {"CPP-B301", "CPP-B302", "CPP-B303", "CPP-B304", "CPP-B305"}


def test_analyze_code_cpp_model_block_is_honestly_labeled_no_trained_model():
    report = analyze_code(REAL_CPP, filename="thing.cpp")
    model = report["model"]
    assert model["available"] is True
    assert "no trained model" in model["name"].lower()
    assert model["data_source"] is None


def test_vulnerable_cpp_sample_exists_and_is_cpp():
    sample = next((s for s in SAMPLES if s["id"] == "vulnerable_cpp"), None)
    assert sample is not None
    assert sample["language"] == "cpp"
    assert sample["filename"].endswith(".cpp")
    report = analyze_code(sample["code"], filename=sample["filename"])
    assert report["language"] == "cpp"
    assert report["parse_ok"] is True
    assert len(report["findings"]) >= 4
