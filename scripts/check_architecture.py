"""Architecture checks that import-linter cannot express (docs/architecture.md).

* No import cycles between modules at module level.
* No new function-level imports of cold_orbit modules (they usually hide a cycle).
* No clock, global randomness or salted hashing where rules or bots run.
* Size and complexity budgets for functions and modules.

Debt that predates a rule is listed in scripts/architecture_baseline.json. The
baseline is a ratchet: an entry may not grow, nothing new may join it, and when an
entry shrinks or goes the check fails until the baseline is rewritten to match, so
the limits only ever tighten.

Usage:
  uv run python scripts/check_architecture.py           # check, exit 1 on problems
  uv run python scripts/check_architecture.py --update  # rewrite the baseline
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
PACKAGE = "cold_orbit"
BASELINE = ROOT / "scripts" / "architecture_baseline.json"
METRICS = ("complexity", "function_lines", "parameters", "module_lines")

# Calls that read the clock, the OS entropy pool or the global random generator.
# random.Random(seed) is how chance is meant to enter, so it is allowed.
BANNED_CALLS = {
    ("time", "time"): "reads the wall clock",
    ("time", "time_ns"): "reads the wall clock",
    ("time", "localtime"): "reads the wall clock",
    ("time", "gmtime"): "reads the wall clock",
    ("time", "strftime"): "reads the wall clock",
    ("datetime", "now"): "reads the wall clock",
    ("datetime", "utcnow"): "reads the wall clock",
    ("datetime", "today"): "reads the wall clock",
    ("date", "today"): "reads the wall clock",
    ("uuid", "uuid1"): "is not reproducible",
    ("uuid", "uuid4"): "is not reproducible",
    ("os", "urandom"): "is not reproducible",
}
RANDOM_ALLOWED = {"Random"}
# Where wall-clock time and terminal I/O belong: run names, timings, replay stamps.
NONDETERMINISM_EXEMPT = ("cold_orbit.cli", "cold_orbit.ui", "cold_orbit.analysis")
# Python's hash() is salted per process, so it must never feed rules or state.
HASH_BANNED_IN = ("cold_orbit.engine", "cold_orbit.campaign")
# Entry points defer heavy subsystems until a command or browser call needs them.
LAZY_IMPORTS_ALLOWED_IN = ("cold_orbit.cli", "cold_orbit.web_api")


@dataclass(frozen=True)
class Limits:
    complexity: int
    function_lines: int
    parameters: int
    module_lines: int

    @classmethod
    def from_pyproject(cls, path: Path = ROOT / "pyproject.toml") -> Limits:
        conf = tomllib.loads(path.read_text(encoding="utf-8"))["tool"]["cold_orbit"]["architecture"]
        return cls(**{k: int(conf[k]) for k in METRICS})


@dataclass(frozen=True)
class Import:
    target: str
    line: int
    top_level: bool


@dataclass
class Module:
    name: str
    path: Path
    tree: ast.Module
    lines: int
    imports: list[Import] = field(default_factory=list)


# ----- reading modules -----------------------------------------------------------


def module_name(path: Path, src: Path = SRC) -> str:
    parts = list(path.relative_to(src).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _is_type_checking(node: ast.If) -> bool:
    t = node.test
    return (isinstance(t, ast.Name) and t.id == "TYPE_CHECKING") or (isinstance(t, ast.Attribute) and t.attr == "TYPE_CHECKING")


def _resolve(node: ast.ImportFrom, name: str, is_package: bool) -> str:
    """The absolute module an `from ... import` names."""
    if not node.level:
        return node.module or ""
    base = name.split(".") if is_package else name.split(".")[:-1]
    base = base[: len(base) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def _first_party(candidates: list[str], known: set[str]) -> str | None:
    """The most specific known module among `pkg.mod` and `pkg.mod.name` forms."""
    hits = [c for c in candidates if c in known]
    return max(hits, key=len) if hits else None


def collect_imports(mod: Module, known: set[str]) -> list[Import]:
    """First-party imports, marking those made at module level (outside TYPE_CHECKING)."""
    is_package = mod.path.name == "__init__.py"
    out: list[Import] = []

    def visit(nodes: list[ast.stmt | ast.ExceptHandler], top: bool) -> None:
        for node in nodes:
            if isinstance(node, ast.If) and _is_type_checking(node):
                continue
            if isinstance(node, ast.Import):
                for a in node.names:
                    hit = _first_party([a.name], known)
                    if hit:
                        out.append(Import(hit, node.lineno, top))
            elif isinstance(node, ast.ImportFrom):
                base = _resolve(node, mod.name, is_package)
                for a in node.names:
                    hit = _first_party([base, f"{base}.{a.name}"], known)
                    if hit and hit != mod.name:
                        out.append(Import(hit, node.lineno, top))
            inner_top = top and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            for child_field in ("body", "orelse", "finalbody", "handlers"):
                children = getattr(node, child_field, None)
                if isinstance(children, list):
                    visit([c for c in children if isinstance(c, (ast.stmt, ast.ExceptHandler))], inner_top)

    visit(list(mod.tree.body), True)
    return out


def load_modules(src: Path = SRC, package: str = PACKAGE) -> dict[str, Module]:
    mods: dict[str, Module] = {}
    for path in sorted((src / package).rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        name = module_name(path, src)
        mods[name] = Module(name, path, ast.parse(text, filename=str(path)), len(text.splitlines()))
    known = set(mods)
    for m in mods.values():
        m.imports = collect_imports(m, known)
    return mods


# ----- import cycles and lazy imports ---------------------------------------------


def import_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected components with more than one module (Tarjan), sorted."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    out: list[list[str]] = []
    counter = 0

    def strongconnect(v: str) -> None:
        nonlocal counter
        index[v] = low[v] = counter
        counter += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph.get(v, ())):
            if w not in index:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))

    for v in sorted(graph):
        if v not in index:
            strongconnect(v)
    return sorted(out)


def module_graph(mods: dict[str, Module]) -> dict[str, set[str]]:
    return {m.name: {i.target for i in m.imports if i.top_level} for m in mods.values()}


def lazy_imports(mods: dict[str, Module]) -> set[str]:
    """Function-level first-party imports outside the entry points, as "module -> target"."""
    return {
        f"{m.name} -> {i.target}"
        for m in mods.values()
        if not _within(m.name, LAZY_IMPORTS_ALLOWED_IN)
        for i in m.imports
        if not i.top_level
    }


# ----- nondeterminism -------------------------------------------------------------


def _within(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == p or name.startswith(p + ".") for p in prefixes)


def nondeterminism(name: str, tree: ast.Module) -> list[str]:
    """Calls that make a run depend on the clock, the OS or process-salted hashing."""
    if _within(name, NONDETERMINISM_EXEMPT):
        return []
    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "random" and not node.level:
            for a in node.names:
                if a.name not in RANDOM_ALLOWED:
                    problems.append(
                        f"{name}:{node.lineno}: `from random import {a.name}` uses the global generator; take a seeded random.Random"
                    )
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            owner, attr = f.value.id, f.attr
            if owner == "random" and attr not in RANDOM_ALLOWED:
                problems.append(f"{name}:{node.lineno}: random.{attr}() uses the global generator; take a seeded random.Random")
            elif (owner, attr) in BANNED_CALLS:
                problems.append(f"{name}:{node.lineno}: {owner}.{attr}() {BANNED_CALLS[owner, attr]}")
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Attribute) and f.value.attr == "datetime":
            if (f.value.attr, f.attr) in BANNED_CALLS:
                problems.append(f"{name}:{node.lineno}: datetime.{f.attr}() reads the wall clock")
        elif isinstance(f, ast.Name) and f.id == "hash" and _within(name, HASH_BANNED_IN):
            problems.append(f"{name}:{node.lineno}: hash() is salted per process; use engine.dice or campaign.rng")
    return problems


# ----- size and complexity --------------------------------------------------------

_BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)


def _is_wildcard(case: ast.match_case) -> bool:
    return isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None and case.guard is None


def complexity(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Cyclomatic complexity, counted as ruff's C901 counts it so the numbers agree:
    one, plus each if, loop, except and non-wildcard case, plus one for each nested
    function along with its own branches. Boolean operators do not count."""
    total = 1
    todo: list[ast.AST] = list(ast.iter_child_nodes(fn))
    while todo:
        node = todo.pop()
        if isinstance(node, ast.ClassDef):
            continue
        if isinstance(node, (*_BRANCHES, ast.FunctionDef, ast.AsyncFunctionDef)) or (
            isinstance(node, ast.match_case) and not _is_wildcard(node)
        ):
            total += 1
        todo.extend(ast.iter_child_nodes(node))
    return total


def parameters(fn: ast.FunctionDef | ast.AsyncFunctionDef, is_method: bool) -> int:
    """Named parameters, not counting self or cls (or *args and **kwargs)."""
    a = fn.args
    names = [p.arg for p in (*a.posonlyargs, *a.args, *a.kwonlyargs)]
    if is_method and names and names[0] in ("self", "cls"):
        names = names[1:]
    return len(names)


def function_metrics(name: str, tree: ast.Module) -> dict[str, dict[str, int]]:
    """{metric: {"module:qualname": value}} for every function and method."""
    out: dict[str, dict[str, int]] = {"complexity": {}, "function_lines": {}, "parameters": {}}
    seen: dict[str, int] = {}

    def visit(nodes: list[ast.stmt | ast.ExceptHandler], prefix: str, in_class: bool) -> None:
        for node in nodes:
            if isinstance(node, ast.ClassDef):
                visit(list(node.body), f"{prefix}{node.name}.", True)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{prefix}{node.name}"
                seen[qual] = seen.get(qual, 0) + 1
                key = f"{name}:{qual}" + (f"#{seen[qual]}" if seen[qual] > 1 else "")
                out["complexity"][key] = complexity(node)
                out["function_lines"][key] = (node.end_lineno or node.lineno) - node.lineno + 1
                out["parameters"][key] = parameters(node, in_class)
                visit(list(node.body), f"{qual}.", False)
            else:
                for child_field in ("body", "orelse", "finalbody", "handlers"):
                    children = getattr(node, child_field, None)
                    if isinstance(children, list):
                        visit([c for c in children if isinstance(c, (ast.stmt, ast.ExceptHandler))], prefix, in_class)

    visit(list(tree.body), "", False)
    return out


def measure(mods: dict[str, Module]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {k: {} for k in METRICS}
    for m in mods.values():
        for metric, values in function_metrics(m.name, m.tree).items():
            out[metric].update(values)
        out["module_lines"][m.name] = m.lines
    return out


def over_limit(measured: dict[str, dict[str, int]], limits: Limits) -> dict[str, dict[str, int]]:
    return {k: {n: v for n, v in sorted(measured[k].items()) if v > getattr(limits, k)} for k in METRICS}


# ----- comparing with the baseline ------------------------------------------------


def compare(current: dict[str, dict[str, int]], lazy: set[str], baseline: dict, limits: Limits) -> list[str]:
    problems: list[str] = []
    for metric in METRICS:
        limit = getattr(limits, metric)
        known: dict[str, int] = baseline.get(metric, {})
        for name, value in current[metric].items():
            if name not in known:
                problems.append(f"{name}: {metric} {value} is over the limit of {limit}; split it up")
            elif value > known[name]:
                problems.append(f"{name}: {metric} grew from {known[name]} to {value} (limit {limit}); bring it back down")
        for name, old in known.items():
            new = current[metric].get(name)
            if new is None:
                problems.append(f"{name}: {metric} is now within the limit (was {old}); run --update to lock that in")
            elif new < old:
                problems.append(f"{name}: {metric} fell from {old} to {new}; run --update to lock that in")
    known_lazy = set(baseline.get("lazy_imports", []))
    for imp in sorted(lazy - known_lazy):
        problems.append(f"{imp}: new function-level import; import at module level, or fix the cycle it hides")
    for imp in sorted(known_lazy - lazy):
        problems.append(f"{imp}: function-level import is gone; run --update to lock that in")
    return problems


def snapshot(current: dict[str, dict[str, int]], lazy: set[str]) -> dict:
    return {**{k: dict(sorted(current[k].items())) for k in METRICS}, "lazy_imports": sorted(lazy)}


@dataclass
class Report:
    hard: list[str]  # never baselined: cycles and nondeterminism
    ratchet: list[str]  # differences from the baseline
    snapshot: dict  # the baseline that would describe the code as it stands


def check(src: Path = SRC, baseline_path: Path = BASELINE, limits: Limits | None = None) -> Report:
    limits = limits or Limits.from_pyproject()
    mods = load_modules(src)
    hard = [f"import cycle: {' -> '.join(c)}" for c in import_cycles(module_graph(mods))]
    for m in mods.values():
        hard.extend(nondeterminism(m.name, m.tree))
    current = over_limit(measure(mods), limits)
    lazy = lazy_imports(mods)
    baseline = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.exists() else {}
    return Report(hard, compare(current, lazy, baseline, limits), snapshot(current, lazy))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--update", action="store_true", help="rewrite the baseline to match the code")
    a = ap.parse_args(argv)
    report = check()
    if a.update:
        BASELINE.write_text(json.dumps(report.snapshot, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {BASELINE.relative_to(ROOT)}.")
        problems = report.hard
    else:
        problems = report.hard + report.ratchet
    for p in problems:
        print(p)
    if problems:
        print(f"\n{len(problems)} architecture problem(s). See docs/architecture.md.")
        return 1
    if not a.update:
        print("Architecture checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
