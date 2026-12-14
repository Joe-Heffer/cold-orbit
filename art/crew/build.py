"""Headless Blender builder for Cold Orbit's low-poly player crew models.

Run inside Blender with gabogrid on PYTHONPATH (or via --gabogrid PATH):

    blender -b --factory-startup --python-exit-code 1 --python art/crew/build.py -- \
        --gabogrid /tmp/gabogrid --sheet
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "art"
OUT_GLB = ART / "models" / "crew"
OUT_PREVIEW = ART / "build" / "crew"

ROLES = ("engineer", "gunner", "scout", "leader")
POSES = ("stand", "prone", "dead")
BUDGETS = {"stand": 1800, "prone": 1600, "dead": 1600}


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(prog="art/crew/build.py")
    p.add_argument("--gabogrid", default=os.environ.get("GABOGRID_PATH", ""), help="Path to gabogrid clone")
    p.add_argument("--sheet", action="store_true", help="Render 2x2 Workbench contact sheets to art/build/crew/")
    p.add_argument("--only", default="", help="Comma-separated roles to build (default: all)")
    return p.parse_args(argv)


def _setup_paths(gabogrid_arg: str) -> None:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    candidates = [
        Path(gabogrid_arg) if gabogrid_arg else None,
        ROOT.parent / "gabogrid",
        Path("/tmp/gabogrid"),
    ]
    for c in candidates:
        if c and (c / "g3d" / "__init__.py").is_file():
            if str(c) not in sys.path:
                sys.path.insert(0, str(c))
            return
    raise FileNotFoundError("Could not find gabogrid (pass --gabogrid PATH or set GABOGRID_PATH)")


def _post_process(group: list, meta: dict) -> None:
    import bpy
    from g3d import color
    from g3d.ops import bounds, objs
    from mathutils import Matrix, Vector

    for o in group:
        if o.type == "MESH":
            if "Col" not in o.data.color_attributes:
                color.paint(o, "grey")
            if not o.data.materials or o.data.materials[0] is None:
                color.setup(o)
            if o.parent is None and o.matrix_basis != Matrix.Identity(4):
                o.data.transform(o.matrix_basis)
                o.matrix_basis = Matrix.Identity(4)

    if meta.get("ground", True):
        lo, hi = bounds(group)
        shift = Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
        for o in objs(group):
            if o.type == "MESH":
                o.data.transform(Matrix.Translation(shift))
                o.data.update()
        bpy.context.view_layer.update()


def main() -> None:
    args = _parse_args()
    _setup_paths(args.gabogrid)

    from g3d import export, render, validate
    from g3d.scene import reset

    from art.crew import engineer, gunner, leader, scout

    builders = {
        "engineer": engineer,
        "gunner": gunner,
        "scout": scout,
        "leader": leader,
    }
    selected = [r.strip() for r in args.only.split(",") if r.strip()] if args.only else list(ROLES)
    for r in selected:
        if r not in builders:
            raise ValueError(f"Unknown role {r!r}; expected one of {ROLES}")

    OUT_GLB.mkdir(parents=True, exist_ok=True)
    if args.sheet:
        OUT_PREVIEW.mkdir(parents=True, exist_ok=True)

    rows = []
    any_warn = False
    for role in selected:
        mod = builders[role]
        for pose in POSES:
            reset()
            name = f"crew_{role}" if pose == "stand" else f"crew_{role}_{pose}"
            budget = BUDGETS[pose]
            meta = {"category": "character", "budget": budget, "ground": True}
            if pose == "stand":
                meta["size"] = getattr(mod, "META", {}).get("size")
            group = mod.build(seed=0, pose=pose)
            _post_process(group, meta)
            rep = validate.check(group, meta)
            glb_path = OUT_GLB / f"{name}.glb"
            export.glb(group, str(glb_path), anims=False)
            info = export.summary(str(glb_path))
            if rep["warn"]:
                any_warn = True
            if args.sheet:
                sheet_path = OUT_PREVIEW / f"{name}.png"
                render.sheet(group, str(sheet_path), tile=320)
            rows.append((name, rep["tris"], budget, info["kb"], rep["dims"], rep["warn"]))

    print("\n=== Crew GLB Summary ===")
    for name, tris, budget, kb, dims, warn in rows:
        status = "WARN" if warn else "OK  "
        print(f"  {status} {name:<20} {tris:>4}/{budget:<4} tris  {kb:>5.1f} KB  dims={dims}" + (f"  warn={warn}" if warn else ""))

    if any_warn:
        raise SystemExit("Validation warnings present; fix geometry before exporting.")


if __name__ == "__main__":
    main()
