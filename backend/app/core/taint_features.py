"""
CodeGuardian AI - cheap, structural "taint-style" features for the
CVEfixes-trained models (Phase 7b).

These are NOT a real dataflow/taint analysis - just three pattern-based
signals computed in a single AST walk, deliberately kept cheap:

  * dangerous_sink_calls       - count of calls to a known-dangerous sink
                                  (eval/exec/os.system/subprocess/pickle/
                                  yaml.load for Python; eval/Function/
                                  child_process exec family for JS), same
                                  sink names the rule engine already uses
                                  (app.analysis.security_rules / rules_js).
  * param_reaches_sink         - 1 if a call to one of those sinks has an
                                  argument that is (or contains, one level
                                  of string-concat deep) an identifier
                                  matching one of the function's own
                                  parameter names, else 0. A structural
                                  proxy for "parameter flows into a sink",
                                  not a real reaching-definitions analysis.
  * string_concat_into_call    - count of call arguments built directly by
                                  string concatenation (`+`) at the call
                                  site, e.g. `run("cmd " + user_input)`.
  * input_to_conversion        - Python only: count of `int(input(...))` /
                                  `eval(input(...))`-shaped nested calls
                                  (input() feeding straight into int/eval).
                                  Always 0 for JavaScript.

These are offered to app/ml/train_cvefixes.py as EXTRA candidate columns on
top of each language's existing structural feature set - train_cvefixes.py
keeps each one only if it improves validation PR-AUC (see
`_ablate_taint_features` there), so a feature that turns out not to help is
dropped rather than shipped unconditionally.
"""
from __future__ import annotations

from tree_sitter import Node

from .ast_parser import walk, node_text, call_name

TAINT_FEATURE_ORDER = [
    "dangerous_sink_calls",
    "param_reaches_sink",
    "string_concat_into_call",
    "input_to_conversion",
]

PY_SINKS = {
    "eval", "exec", "compile",
    "os.system", "os.popen",
    "subprocess.call", "subprocess.run", "subprocess.Popen",
    "subprocess.check_output", "subprocess.check_call",
    "pickle.load", "pickle.loads",
    "yaml.load",
}
JS_SINKS = {"eval", "Function", "exec", "execSync", "spawn", "spawnSync"}

PY_CALL_TYPES = {"call"}
JS_CALL_TYPES = {"call_expression"}


def _param_names_python(fn_node: Node, source: bytes) -> set[str]:
    params = fn_node.child_by_field_name("parameters")
    if params is None:
        return set()
    names = set()
    for child in params.children:
        if child.type == "identifier":
            names.add(node_text(child, source))
        else:
            # typed_parameter / default_parameter / etc. - the plain name is
            # nested one level down as its own "identifier" child
            for n, _ in walk(child):
                if n.type == "identifier":
                    names.add(node_text(n, source))
                    break
    return names


def _param_names_js(fn_node: Node, source: bytes) -> set[str]:
    params = fn_node.child_by_field_name("parameters")
    if params is None:
        single = fn_node.child_by_field_name("parameter")   # bare `x => ...`
        return {node_text(single, source)} if single is not None else set()
    names = set()
    for child in params.children:
        if child.type == "identifier":
            names.add(node_text(child, source))
        elif child.type not in ("(", ")", ","):
            for n, _ in walk(child):
                if n.type == "identifier":
                    names.add(node_text(n, source))
                    break
    return names


def _args_text(call_node: Node, source: bytes) -> list[Node]:
    args = call_node.child_by_field_name("arguments")
    if args is None:
        return []
    return [c for c in args.children if c.type not in ("(", ")", ",")]


def _arg_mentions_param(arg: Node, source: bytes, param_names: set[str]) -> bool:
    for n, _ in walk(arg):
        if n.type == "identifier" and node_text(n, source) in param_names:
            return True
    return False


def _extract_taint_features(fn_node: Node, source: bytes, *, sinks: set[str],
                            call_types: set[str], param_names: set[str],
                            python_input_check: bool) -> dict:
    dangerous_sink_calls = 0
    param_reaches_sink = 0
    string_concat_into_call = 0
    input_to_conversion = 0

    for n, _ in walk(fn_node):
        if n.type not in call_types:
            continue
        name = call_name(n, source)
        base = name.rsplit(".", 1)[-1] if name else ""
        is_sink = name in sinks or base in sinks
        args = _args_text(n, source)

        if is_sink:
            dangerous_sink_calls += 1
            if param_names and any(_arg_mentions_param(a, source, param_names) for a in args):
                param_reaches_sink = 1

        for a in args:
            if a.type in ("binary_expression", "binary_operator"):
                op = a.child_by_field_name("operator")
                op_text = node_text(op, source) if op is not None else ""
                if op_text == "+":
                    string_concat_into_call += 1
                    break

        if python_input_check and base in {"int", "eval", "float"}:
            if any(a.type == "call" and call_name(a, source) == "input" for a in args):
                input_to_conversion += 1

    return {
        "dangerous_sink_calls": dangerous_sink_calls,
        "param_reaches_sink": param_reaches_sink,
        "string_concat_into_call": string_concat_into_call,
        "input_to_conversion": input_to_conversion,
    }


def extract_python_taint_features(fn_node: Node, source: bytes) -> dict:
    params = _param_names_python(fn_node, source)
    return _extract_taint_features(fn_node, source, sinks=PY_SINKS, call_types=PY_CALL_TYPES,
                                    param_names=params, python_input_check=True)


def extract_js_taint_features(fn_node: Node, source: bytes) -> dict:
    params = _param_names_js(fn_node, source)
    feats = _extract_taint_features(fn_node, source, sinks=JS_SINKS, call_types=JS_CALL_TYPES,
                                     param_names=params, python_input_check=False)
    # also count `new Function(...)` - JS's other dynamic-code-construction
    # sink, which is a new_expression, not a call_expression
    for n, _ in walk(fn_node):
        if n.type == "new_expression":
            ctor = n.child_by_field_name("constructor")
            if ctor is not None and node_text(ctor, source) == "Function":
                feats["dangerous_sink_calls"] += 1
    return feats
