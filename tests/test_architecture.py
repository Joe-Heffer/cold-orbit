"""Architecture checks (docs/architecture.md): the codebase passes them, and each rule
catches what it is meant to catch."""

import ast
import importlib.util
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_architecture", ROOT / "scripts" / "check_architecture.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look their module up by name
    spec.loader.exec_module(mod)
    return mod


ca = _load_checker()
LIMITS = ca.Limits(complexity=10, function_lines=80, parameters=8, module_lines=800)


def _fn(src: str) -> ast.FunctionDef:
    node = ast.parse(textwrap.dedent(src)).body[0]
    assert isinstance(node, ast.FunctionDef)
    return node


def test_the_codebase_passes():
    report = ca.check()
    assert report.hard == [], "\n".join(report.hard)
    assert report.ratchet == [], "\n".join(report.ratchet) + "\n(run: uv run python scripts/check_architecture.py --update)"


def test_limits_come_from_pyproject():
    limits = ca.Limits.from_pyproject()
    assert limits.complexity > 0 and limits.module_lines > limits.function_lines


def test_complexity_counts_branches_as_ruff_does():
    fn = _fn(
        """
        def f(x, y):
            if x and y:            # +1 (the `and` does not count)
                pass
            elif x:                # +1
                pass
            for i in range(3):     # +1
                while i:           # +1
                    i -= 1
            try:
                pass
            except ValueError:     # +1
                pass
            match x:
                case 1:            # +1
                    pass
                case _:            # wildcard: no count
                    pass
            def g():               # +1 for the nested function
                return 1 if x else 2   # conditional expressions do not count
            return [i for i in range(3) if i]  # comprehensions do not count
        """
    )
    assert ca.complexity(fn) == 8


def test_parameters_leave_out_self_and_star_args():
    tree = ast.parse("class C:\n    def m(self, a, b, *args, c, **kw): pass\ndef f(a, /, b, *, c): pass")
    cls = tree.body[0]
    assert isinstance(cls, ast.ClassDef)
    method = cls.body[0]
    assert ca.parameters(method, is_method=True) == 3
    assert ca.parameters(tree.body[1], is_method=False) == 3


def test_function_metrics_name_methods_and_nested_functions():
    tree = ast.parse("class C:\n    def m(self):\n        def inner():\n            pass\ndef f(): pass\ndef f(): pass")
    names = set(ca.function_metrics("pkg.mod", tree)["complexity"])
    assert names == {"pkg.mod:C.m", "pkg.mod:C.m.inner", "pkg.mod:f", "pkg.mod:f#2"}


NONDETERMINISTIC = """
import datetime
import random
import time
from random import choice

rng = random.Random(7)
a = random.random()
b = time.time()
c = datetime.datetime.now()
d = hash("x")
e = time.perf_counter()
"""


def test_nondeterminism_is_caught_in_the_rules():
    problems = ca.nondeterminism("cold_orbit.engine.thing", ast.parse(NONDETERMINISTIC))
    assert len(problems) == 5, problems
    assert any("from random import choice" in p for p in problems)
    assert any("random.random()" in p for p in problems)
    assert any("time.time()" in p for p in problems)
    assert any("datetime.now()" in p for p in problems)
    assert any("hash()" in p for p in problems)


def test_nondeterminism_rules_respect_their_scope():
    assert ca.nondeterminism("cold_orbit.cli", ast.parse(NONDETERMINISTIC)) == []
    assert ca.nondeterminism("cold_orbit.analysis.batch", ast.parse(NONDETERMINISTIC)) == []
    # hash() is only banned where it could feed rules or state.
    ai = ca.nondeterminism("cold_orbit.ai.guards", ast.parse(NONDETERMINISTIC))
    assert len(ai) == 4 and not any("hash()" in p for p in ai)


def test_cycles_are_found():
    graph = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}, "e": set()}
    assert ca.import_cycles(graph) == [["a", "b", "c"]]
    assert ca.import_cycles({"a": {"b"}, "b": set()}) == []


def _package(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        p = tmp_path / "cold_orbit" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text), encoding="utf-8")
    return tmp_path


def test_import_graph_ignores_type_checking_and_marks_lazy_imports(tmp_path):
    src = _package(
        tmp_path,
        {
            "__init__.py": "",
            "a.py": "from . import b\n",
            "b.py": """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    from .a import thing
                def f():
                    from .a import other
                """,
            "sub/__init__.py": "",
            "sub/c.py": "from ..a import x\nfrom . import d\n",
            "sub/d.py": "",
        },
    )
    mods = ca.load_modules(src)
    graph = ca.module_graph(mods)
    assert graph["cold_orbit.a"] == {"cold_orbit.b"}
    assert graph["cold_orbit.b"] == set()
    assert graph["cold_orbit.sub.c"] == {"cold_orbit.a", "cold_orbit.sub.d"}
    assert ca.import_cycles(graph) == []
    assert ca.lazy_imports(mods) == {"cold_orbit.b -> cold_orbit.a"}


def test_top_level_cycles_are_found_in_a_package(tmp_path):
    src = _package(tmp_path, {"__init__.py": "", "a.py": "from .b import y\n", "b.py": "from .a import x\n"})
    assert ca.import_cycles(ca.module_graph(ca.load_modules(src))) == [["cold_orbit.a", "cold_orbit.b"]]


def _current(**complexity: int) -> dict:
    return {"complexity": complexity, "function_lines": {}, "parameters": {}, "module_lines": {}}


def test_the_baseline_is_a_ratchet():
    baseline = {"complexity": {"m:f": 12}, "lazy_imports": ["m -> n"]}
    assert ca.compare(_current(**{"m:f": 12}), {"m -> n"}, baseline, LIMITS) == []
    # Growing, joining or leaving the baseline all fail until it is rewritten.
    assert "grew from 12 to 13" in ca.compare(_current(**{"m:f": 13}), {"m -> n"}, baseline, LIMITS)[0]
    assert "fell from 12 to 11" in ca.compare(_current(**{"m:f": 11}), {"m -> n"}, baseline, LIMITS)[0]
    assert "now within the limit" in ca.compare(_current(), {"m -> n"}, baseline, LIMITS)[0]
    new = ca.compare(_current(**{"m:f": 12, "m:g": 11}), {"m -> n", "m -> o"}, baseline, LIMITS)
    assert len(new) == 2 and "m:g" in new[0] and "m -> o: new function-level import" in new[1]
    gone = ca.compare(_current(**{"m:f": 12}), set(), baseline, LIMITS)
    assert gone == ["m -> n: function-level import is gone; run --update to lock that in"]
