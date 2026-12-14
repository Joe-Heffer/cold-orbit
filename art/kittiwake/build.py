"""Procedural high-detail 3D model builder for the Kittiwake ice-hauler barge.

Run:
    uv run --group art python art/kittiwake/build.py

Outputs `web/models/kittiwake.glb` by default. Built natively in glTF Y-up metres
(+Y up, +Z bow, -Z stern) and centred on the origin, preserving the `engines` extra
in Blender's Z-up frame for `web/js/shippreview.js`.
"""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .glb import (
        Geometry,
        MaterialSpec,
        ShipBuilder,
        Vec3,
        bevel_box,
        cylinder,
        extrude_profile,
        faceted_rock,
        lathe,
        swept_pipe,
        tapered_prism,
    )
    from .textures import build_all_textures
elif __package__:
    from .glb import (
        Geometry,
        MaterialSpec,
        ShipBuilder,
        Vec3,
        bevel_box,
        cylinder,
        extrude_profile,
        faceted_rock,
        lathe,
        swept_pipe,
        tapered_prism,
    )
    from .textures import build_all_textures
else:  # Allow running directly as a script: python art/kittiwake/build.py
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from art.kittiwake.glb import (
        Geometry,
        MaterialSpec,
        ShipBuilder,
        Vec3,
        bevel_box,
        cylinder,
        extrude_profile,
        faceted_rock,
        lathe,
        swept_pipe,
        tapered_prism,
    )
    from art.kittiwake.textures import build_all_textures


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "web" / "models" / "kittiwake.glb"

# Core dimensions in build coordinates (Y up, Z bow, before final centring)
DECK_Y = 8.5
FLOOR_Y = 6.2
WELL_X = 8.0
WELL_Z_AFT = -8.5
WELL_Z_BOW = 15.0


def _register_materials(builder: ShipBuilder) -> None:
    texs = build_all_textures()

    def register_textured(
        name: str,
        base_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
        occlusion: float = 0.70,
        normal_scale: float = 1.0,
        emissive: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> None:
        b = texs[name]
        builder.register_material(
            MaterialSpec(
                name=name,
                base_color=base_color,
                metallic=0.0,
                roughness=0.8,
                emissive=emissive,
                occlusion_strength=occlusion,
                normal_scale=normal_scale,
                double_sided=False,
                base_color_tex=b.albedo,
                base_color_mime=b.albedo_mime,
                orm_tex=b.orm,
                normal_tex=b.normal,
                emissive_tex=b.emissive,
                emissive_mime=b.emissive_mime,
            )
        )

    register_textured("HullCream", occlusion=0.70, normal_scale=1.0)
    register_textured("HullRed", occlusion=0.70, normal_scale=1.0)
    register_textured("BowLivery", occlusion=0.72, normal_scale=1.1)
    register_textured("DarkMetal", occlusion=0.75, normal_scale=1.15)
    register_textured("CopperPipes", occlusion=0.60, normal_scale=0.9)
    register_textured("RadiatorLouvers", occlusion=0.85, normal_scale=1.4, emissive=(0.45, 0.25, 0.12))
    register_textured("PropellantTank", occlusion=0.65, normal_scale=0.9)
    register_textured("RingIce", occlusion=0.40, normal_scale=1.25, emissive=(0.04, 0.09, 0.13))
    register_textured("Frost", occlusion=0.35, normal_scale=0.9, emissive=(0.05, 0.08, 0.10))
    register_textured("BridgeGlass", occlusion=0.25, normal_scale=0.5, emissive=(1.0, 1.0, 1.0))
    register_textured("CargoNet", occlusion=0.60, normal_scale=1.1)

    builder.register_material(
        MaterialSpec(
            name="EngineCore",
            base_color=(0.45, 0.92, 1.0, 1.0),
            metallic=0.0,
            roughness=0.2,
            emissive=(0.35, 0.88, 1.0),
        )
    )
    builder.register_material(
        MaterialSpec(
            name="LightRed",
            base_color=(1.0, 0.28, 0.22, 1.0),
            metallic=0.0,
            roughness=0.2,
            emissive=(1.0, 0.24, 0.16),
        )
    )
    builder.register_material(
        MaterialSpec(
            name="LightGreen",
            base_color=(0.28, 1.0, 0.48, 1.0),
            metallic=0.0,
            roughness=0.2,
            emissive=(0.24, 1.0, 0.45),
        )
    )
    builder.register_material(
        MaterialSpec(
            name="LightWarm",
            base_color=(1.0, 0.92, 0.74, 1.0),
            metallic=0.0,
            roughness=0.2,
            emissive=(1.0, 0.88, 0.65),
        )
    )


def _add_mirrored(builder: ShipBuilder, node: str, mat: str, geom: Geometry) -> None:
    builder.add(node, mat, geom)
    builder.add(node, mat, geom.copy().mirror_x())


def build_hull(b: ShipBuilder) -> None:
    node = "Hull"

    # Lower hull platform (bevelled octagon cross-section along Z)
    low_pts = [(-11.8, 0.3), (11.8, 0.3), (15.0, 2.0), (15.0, 3.0), (-15.0, 3.0), (-15.0, 2.0)]
    b.add(node, "HullCream", extrude_profile(low_pts, -24.0, 18.0, axis="z", bevel=0.35, uv_scale=9.5))

    # Inner core structural box (recessed laterally so flank channels exist)
    core_pts = [(-12.1, 2.4), (12.1, 2.4), (12.1, FLOOR_Y + 0.1), (-12.1, FLOOR_Y + 0.1)]
    b.add(node, "DarkMetal", extrude_profile(core_pts, -23.5, 17.8, axis="z", bevel=0.15, uv_scale=8.0))

    # Side decks flanking the cargo well
    for s in (-1, 1):
        cx = s * (WELL_X + 2.2)
        b.add(node, "HullCream", bevel_box((4.4, 2.3, 30.0), centre=(cx, 7.35, 3.0), bevel=0.20, uv_scale=9.0))
        # Forward flank armour shoulder ahead of the radiator trench
        b.add(node, "HullCream", bevel_box((2.7, 4.7, 8.8), centre=(s * 13.65, 5.25, 13.6), bevel=0.22, uv_scale=8.5))
        b.add(
            node,
            "HullRed",
            bevel_box((0.45, 3.6, 5.2), centre=(s * 14.92, 4.9, 15.2), bevel=0.12, uv_scale=7.5),
        )
        # Raised perimeter bumper/coaming rail along outer deck edge
        b.add(
            node,
            "DarkMetal",
            bevel_box((0.55, 0.35, 25.0), centre=(s * 12.1, DECK_Y + 0.18, 2.8), bevel=0.07, uv_scale=6.0),
        )
        # Deck bolted inspection hatches along the side walkways
        for z_h in (-5.5, 2.0, 9.5):
            b.add(
                node,
                "DarkMetal",
                bevel_box((1.9, 0.16, 3.2), centre=(s * 10.2, DECK_Y + 0.05, z_h), bevel=0.05, uv_scale=6.0),
            )

    # Fore and aft dorsal deck aprons framing the cargo well
    b.add(node, "HullCream", bevel_box((16.2, 2.3, 3.2), centre=(0.0, 7.35, 16.5), bevel=0.18, uv_scale=8.5))
    b.add(node, "HullCream", bevel_box((16.2, 2.3, 3.6), centre=(0.0, 7.35, -10.3), bevel=0.18, uv_scale=8.5))

    # Recessed dark cargo well floor & structural ribs
    b.add(node, "DarkMetal", bevel_box((16.2, 0.4, 23.8), centre=(0.0, FLOOR_Y - 0.1, 3.25), bevel=0.08, uv_scale=7.5))
    for z_rib in (-6.5, -2.5, 1.5, 5.5, 9.5, 13.0):
        b.add(node, "DarkMetal", bevel_box((15.8, 0.45, 0.45), centre=(0.0, FLOOR_Y + 0.18, z_rib), bevel=0.06))

    # Aft superstructure block (broad shoulder block behind the flanks)
    aft_pts = [(-15.1, 1.0), (15.1, 1.0), (15.1, 9.0), (13.4, 10.6), (-13.4, 10.6), (-15.1, 9.0)]
    b.add(node, "HullCream", extrude_profile(aft_pts, -22.8, -12.0, axis="z", bevel=0.30, uv_scale=9.5))

    # Sleek chamfered aft shoulder panels & upper-aft rust-red trim plate (engine pods stay the primary red anchor)
    _add_mirrored(
        b,
        node,
        "HullCream",
        bevel_box((1.2, 6.2, 9.2), centre=(14.65, 5.0, -17.4), bevel=0.22, uv_scale=8.5),
    )
    _add_mirrored(
        b,
        node,
        "HullRed",
        bevel_box((0.95, 2.1, 4.6), centre=(14.72, 7.2, -19.8), bevel=0.16, uv_scale=7.5),
    )
    # Recessed expansion seam collar between midship and aft block (sits tucked inside chamfer)
    b.add(node, "DarkMetal", bevel_box((29.4, 7.6, 0.45), centre=(0.0, 4.9, -12.1), bevel=0.08))

    # Ventral keel, underside service bays, landing skids, and docking collar
    keel_pts = [(-8.2, -0.95), (8.2, -0.95), (10.4, 0.45), (-10.4, 0.45)]
    b.add(node, "HullCream", extrude_profile(keel_pts, -20.5, 16.5, axis="z", bevel=0.25, uv_scale=9.0))
    _add_mirrored(
        b,
        node,
        "DarkMetal",
        bevel_box((1.1, 0.55, 34.0), centre=(6.2, -1.12, -2.0), bevel=0.10, uv_scale=7.0),
    )
    for z_k in (-16.0, -9.0, 4.0, 11.5):
        b.add(node, "DarkMetal", bevel_box((11.6, 0.25, 2.2), centre=(0.0, -1.0, z_k), bevel=0.06, uv_scale=6.0))
    # Ventral grappling/docking collar ring at z = -2.5
    collar_prof = [
        (2.4, 0.0),
        (3.4, 0.0),
        (3.4, 0.55),
        (2.9, 0.55),
        (2.9, 0.22),
        (2.2, 0.22),
    ]
    b.add(
        node,
        "DarkMetal",
        lathe(collar_prof, segments=20, axis="y", centre=(0.0, -1.38, -2.5), crease_deg=35.0),
    )
    b.add(node, "HullCream", cylinder(2.25, 0.24, segments=20, axis="y", centre=(0.0, -1.16, -2.5), bevel=0.04))


def build_bow(b: ShipBuilder) -> None:
    node = "Bow"

    # Twin tapered chamfered bow pontoons (port and starboard)
    aft_sec = [(6.6, 1.0), (14.8, 1.0), (14.8, 7.6), (13.4, 8.2), (6.6, 8.2)]
    bow_sec = [(6.6, 1.2), (12.2, 1.2), (12.2, 5.0), (11.2, 5.7), (6.6, 5.7)]
    _add_mirrored(b, node, "HullCream", tapered_prism(aft_sec, bow_sec, 17.0, 30.0, axis="z", uv_scale=8.5))

    # Sloped top & outer cheek BowLivery plates wrapping continuously across top, chamfer, and outer cheek
    def pontoon_livery_top() -> Geometry:
        g = Geometry()
        p_al = (6.7, 8.24, 17.4)
        p_ar = (13.4, 8.24, 17.4)
        p_bl = (6.7, 5.74, 29.8)
        p_br = (11.2, 5.74, 29.8)
        g.append_face(
            [p_al, p_bl, p_br, p_ar],
            uvs=[(0.02, 0.04), (0.02, 0.98), (0.34, 0.98), (0.34, 0.04)],
        )
        p_ao = (14.84, 7.58, 17.4)
        p_bo = (12.24, 4.98, 29.8)
        g.append_face(
            [p_ar, p_br, p_bo, p_ao],
            uvs=[(0.34, 0.04), (0.34, 0.98), (0.41, 0.98), (0.41, 0.04)],
        )
        p_ao_d = (14.84, 1.15, 17.4)
        p_bo_d = (12.24, 1.25, 29.8)
        g.append_face(
            [p_ao, p_bo, p_bo_d, p_ao_d],
            uvs=[(0.41, 0.04), (0.41, 0.98), (0.49, 0.98), (0.49, 0.04)],
        )
        return g

    _add_mirrored(b, node, "BowLivery", pontoon_livery_top())

    # Recessed front radiator grilles on both pontoon faces (z = 29.8..30.3)
    def front_grille() -> Geometry:
        parts = Geometry()
        parts.merge(bevel_box((4.4, 3.2, 0.65), centre=(9.4, 3.3, 29.9), bevel=0.10))
        for k in range(9):
            gx = 7.75 + k * 0.41
            parts.merge(bevel_box((0.14, 2.55, 0.45), centre=(gx, 3.3, 30.12), bevel=0.03))
        parts.merge(bevel_box((3.9, 0.18, 0.30), centre=(9.4, 3.3, 30.22), bevel=0.03))
        return parts

    _add_mirrored(b, node, "DarkMetal", front_grille())

    # Sloped inner armour cheeks framing the scoop mouth (drops cleanly from brow to pontoon nose)
    cheek_pts = [(0.8, 17.5), (0.8, 30.8), (5.5, 30.8), (8.3, 25.8), (8.3, 17.5)]
    _add_mirrored(
        b,
        node,
        "HullCream",
        extrude_profile(cheek_pts, 5.85, 6.75, axis="x", bevel=0.14, uv_scale=8.0),
    )
    # Ribbed dark bumper strips along the lower inner cheeks
    for z_chk in (21.0, 25.0, 28.8):
        _add_mirrored(
            b,
            node,
            "DarkMetal",
            bevel_box((0.28, 3.4, 0.65), centre=(5.78, 3.5, z_chk), bevel=0.05),
        )

    # Outer pontoon twin RCS thruster pods (x = ±14.2, y = 4.2, z = 15.6)
    def rcs_pod() -> Geometry:
        g = Geometry()
        g.merge(bevel_box((0.95, 2.0, 2.6), centre=(13.85, 4.2, 15.6), bevel=0.12))
        rcs_bell = [(0.18, 0.0), (0.36, 0.48), (0.28, 0.48), (0.14, 0.08)]
        for dy in (-0.48, 0.48):
            g.merge(lathe(rcs_bell, segments=12, axis="x", centre=(14.25, 4.2 + dy, 15.6)))
        g.merge(lathe(rcs_bell, segments=12, axis="z", centre=(13.85, 4.2, 16.85)))
        return g

    _add_mirrored(b, node, "DarkMetal", rcs_pod())

    # Sloped industrial scoop floor ramp (dropping from y=2.0 inside to y=0.85 at lip)
    ramp_l = [(-6.0, 0.6), (6.0, 0.6), (6.0, 2.1), (-6.0, 2.1)]
    ramp_f = [(-6.0, 0.55), (6.0, 0.55), (6.0, 1.35), (-6.0, 1.35)]
    b.add(node, "HullCream", tapered_prism(ramp_l, ramp_f, 18.0, 31.2, axis="z", uv_scale=8.0))

    # 3 recessed dark vented grates on the scoop floor + longitudinal wear runners
    for kx in (-3.6, 0.0, 3.6):
        b.add(node, "DarkMetal", bevel_box((2.4, 0.16, 2.2), centre=(kx, 1.62, 26.2), bevel=0.04, rot=(3.3, 0, 0)))
        for sl in (-0.8, 0.0, 0.8):
            b.add(node, "HullCream", bevel_box((0.18, 0.12, 1.9), centre=(kx + sl, 1.70, 26.2), bevel=0.02, rot=(3.3, 0, 0)))
    for rx in (-5.1, -1.8, 1.8, 5.1):
        b.add(node, "DarkMetal", bevel_box((0.26, 0.20, 10.5), centre=(rx, 1.78, 24.4), bevel=0.04, rot=(3.3, 0, 0)))

    # Corrugated blast shutter at the back of the bow intake (z = 18.0)
    b.add(node, "DarkMetal", bevel_box((11.6, 5.3, 0.8), centre=(0.0, 4.5, 18.0), bevel=0.10))
    for iy in (2.6, 3.5, 4.4, 5.3, 6.2):
        b.add(node, "DarkMetal", bevel_box((11.0, 0.38, 0.55), centre=(0.0, iy, 18.38), bevel=0.06))

    # 6 broad chisel-bladed mining teeth in DarkMetal mounting clevises + slim leading frost lip
    tooth_sec_a = [(-0.52, -0.34), (0.52, -0.34), (0.44, 0.30), (-0.44, 0.30)]
    tooth_sec_b = [(-0.34, -0.10), (0.34, -0.10), (0.28, 0.06), (-0.28, 0.06)]
    for k in range(6):
        tx = -4.9 + k * 1.96
        b.add(node, "DarkMetal", bevel_box((1.12, 0.86, 1.05), centre=(tx, 1.02, 30.85), bevel=0.10))
        tooth = tapered_prism(tooth_sec_a, tooth_sec_b, 31.1, 32.95, axis="z", uv_scale=4.0).translate(tx, 1.00, 0.0)
        b.add(node, "HullCream", tooth)
    # Slim frosted lip strip along the jaw edge
    b.add(node, "Frost", bevel_box((11.2, 0.16, 0.9), centre=(0.0, 0.52, 30.4), bevel=0.05))
    for k, ix in enumerate((-4.6, -2.5, -0.4, 1.8, 4.3)):
        ilen = 0.48 + 0.28 * (k % 2)
        iz = 30.35 - (k % 2) * 0.55
        icicle = lathe([(0.0, 0.0), (0.14, 0.0), (0.015, ilen)], segments=8, axis="y", centre=(ix, 0.45 - ilen, iz))
        b.add(node, "Frost", icicle)

    # Visible jagged ice chunks wedged inside the bow scoop mouth (matches Front View)
    scoop_ice_specs = [
        ((-3.8, 2.45, 22.8), (1.35, 1.10, 1.55), 201),
        ((-1.4, 2.65, 21.8), (1.55, 1.25, 1.65), 202),
        ((1.2, 2.50, 22.4), (1.50, 1.15, 1.50), 203),
        ((3.7, 2.40, 23.0), (1.30, 1.05, 1.45), 204),
        ((-2.4, 2.25, 25.0), (1.15, 0.90, 1.25), 205),
        ((0.4, 2.20, 25.4), (1.20, 0.85, 1.20), 206),
        ((2.8, 2.15, 25.1), (1.05, 0.82, 1.15), 207),
    ]
    for c_pos, rad, sd in scoop_ice_specs:
        b.add(node, "RingIce", faceted_rock(c_pos, rad, seed=sd, subdivisions=1, sharpness=0.44))

    # Overhanging bow brow hood + BowLivery chevron plate + 5 comb tines
    b.add(node, "HullCream", bevel_box((12.4, 1.55, 8.4), centre=(0.0, 7.72, 22.2), bevel=0.18, uv_scale=8.5))
    brow_plate = Geometry()
    brow_plate.append_face(
        [(-5.9, 8.53, 18.2), (-5.9, 8.53, 26.2), (5.9, 8.53, 26.2), (5.9, 8.53, 18.2)],
        nrm=(0.0, 1.0, 0.0),
        uvs=[(0.52, 0.04), (0.52, 0.98), (0.98, 0.98), (0.98, 0.04)],
    )
    b.add(node, "BowLivery", brow_plate)
    for k in range(5):
        kx = -4.4 + k * 2.2
        b.add(node, "DarkMetal", bevel_box((0.68, 0.56, 2.45), centre=(kx, 7.45, 26.95), bevel=0.10))

    # Twin recessed bow worklights under the brow cheeks
    for s in (-1, 1):
        b.add(node, "DarkMetal", bevel_box((0.65, 0.45, 0.85), centre=(s * 5.6, 6.65, 25.2), bevel=0.06))
        b.add(node, "LightWarm", bevel_box((0.45, 0.25, 0.35), centre=(s * 5.55, 6.45, 25.35), bevel=0.03))


def build_cargo_ice(b: ShipBuilder) -> None:
    node = "CargoIce"
    prng = random.Random(42)

    # 28 packed faceted crystalline ice boulders mounding cleanly inside the cargo well
    cols, rows = 4, 7
    dx = (2.0 * (WELL_X - 0.7)) / cols
    dz = ((WELL_Z_BOW - 0.6) - (WELL_Z_AFT + 0.6)) / rows
    for i in range(cols):
        for j in range(rows):
            cx = -(WELL_X - 0.7) + (i + 0.5) * dx + prng.uniform(-0.35, 0.35)
            cz = (WELL_Z_AFT + 0.6) + (j + 0.5) * dz + prng.uniform(-0.25, 0.25)
            in_centre = 1.0 if i in (1, 2) else 0.35
            mid_z = 1.0 - abs(j - (rows - 1) * 0.5) / (rows * 0.5)
            rx = prng.uniform(1.85, 2.45)
            ry = prng.uniform(1.35, 1.85) + 0.45 * in_centre * (0.4 + 0.6 * mid_z)
            rz = prng.uniform(1.65, 2.25)
            cy = FLOOR_Y + ry * 0.65 + 0.35 * in_centre
            sub = 2 if (i in (1, 2) and 1 <= j <= 5 and (i + j) % 2 == 0) else 1
            rock = faceted_rock((cx, cy, cz), (rx, ry, rz), seed=1000 + i * 31 + j * 13, subdivisions=sub, sharpness=0.40)
            b.add(node, "RingIce", rock)

    # Helper matching the dome surface of the packed ice mound for the heavy braided cargo net
    def dome_y(x: float, z: float) -> float:
        u = x / (WELL_X + 0.35)
        v = (2.0 * z - (WELL_Z_AFT + WELL_Z_BOW)) / (WELL_Z_BOW - WELL_Z_AFT + 0.6)
        bulge = max(0.0, 1.0 - u * u) * (max(0.0, 1.0 - v * v) ** 0.55)
        return DECK_Y + 0.28 + 1.85 * bulge

    # Longitudinal net strands (5) and transverse net strands (7)
    xs_long = (-5.8, -2.9, 0.0, 2.9, 5.8)
    zs_trans = (-6.8, -3.5, -0.2, 3.1, 6.4, 9.7, 13.0)

    for x in xs_long:
        pts: list[Vec3] = []
        steps = 14
        for k in range(steps + 1):
            t = k / steps
            z = (WELL_Z_AFT - 0.5) + t * ((WELL_Z_BOW + 0.5) - (WELL_Z_AFT - 0.5))
            pts.append((x, dome_y(x, z), z))
        b.add(node, "CargoNet", swept_pipe(pts, radius=0.10, segments=6, uv_scale=2.5))

    for z in zs_trans:
        pts = []
        steps = 10
        for k in range(steps + 1):
            t = k / steps
            x = -(WELL_X + 0.5) + t * (2.0 * (WELL_X + 0.5))
            pts.append((x, dome_y(x, z), z))
        b.add(node, "CargoNet", swept_pipe(pts, radius=0.10, segments=6, uv_scale=2.5))

    # Crossing shackle clamps on the net intersections
    for x in xs_long:
        for z in zs_trans[::2]:
            b.add(node, "DarkMetal", bevel_box((0.28, 0.18, 0.28), centre=(x, dome_y(x, z), z), bevel=0.04))

    # Heavy tie-down winch cleats/bollards along all 4 sides of the well rim
    for x in xs_long:
        for z in (WELL_Z_AFT - 0.65, WELL_Z_BOW + 0.65):
            b.add(node, "DarkMetal", bevel_box((0.78, 0.52, 0.78), centre=(x, DECK_Y + 0.16, z), bevel=0.08))
    for z in zs_trans:
        for s in (-1, 1):
            b.add(
                node,
                "DarkMetal",
                bevel_box((0.78, 0.52, 0.78), centre=(s * (WELL_X + 0.65), DECK_Y + 0.16, z), bevel=0.08),
            )


def build_propellant_rack(b: ShipBuilder) -> None:
    """Build the dorsal truss cradle and 4 orange-banded propellant tanks above the cargo well."""
    node = "PropellantRack"

    rail_y = 11.40
    spine_y = 11.45

    # End A-frame gantry arches bolted onto fore & aft deck aprons
    for z_end in (-9.1, 15.6):
        _add_mirrored(b, node, "DarkMetal", bevel_box((0.75, 0.38, 0.75), centre=(3.8, DECK_Y + 0.19, z_end), bevel=0.06))
        _add_mirrored(
            b,
            node,
            "DarkMetal",
            swept_pipe([(3.8, DECK_Y + 0.30, z_end), (3.3, rail_y, z_end)], radius=0.15, segments=6),
        )
        b.add(node, "DarkMetal", swept_pipe([(-3.45, rail_y, z_end), (3.45, rail_y, z_end)], radius=0.16, segments=6))

    # Central saddle arches anchored cleanly onto the cargo-well side coamings (clear of ice boulders)
    for z_s in (-4.2, 3.2, 10.6):
        _add_mirrored(b, node, "DarkMetal", bevel_box((0.65, 0.36, 0.65), centre=(8.35, DECK_Y + 0.18, z_s), bevel=0.06))
        _add_mirrored(
            b,
            node,
            "DarkMetal",
            swept_pipe([(8.35, DECK_Y + 0.28, z_s), (3.35, rail_y, z_s)], radius=0.14, segments=6),
        )
        b.add(node, "DarkMetal", swept_pipe([(-3.45, rail_y, z_s), (3.45, rail_y, z_s)], radius=0.15, segments=6))

    # Twin longitudinal upper spine rails & diagonal truss struts
    for x_rail in (-0.38, 0.38):
        b.add(node, "DarkMetal", swept_pipe([(x_rail, spine_y, -9.2), (x_rail, spine_y, 15.7)], radius=0.13, segments=6))
    for x_side in (-3.35, 3.35):
        b.add(node, "DarkMetal", swept_pipe([(x_side, rail_y, -9.2), (x_side, rail_y, 15.7)], radius=0.13, segments=6))
    z_steps = (-9.1, -4.2, 3.2, 10.6, 15.6)
    for za, zb in zip(z_steps, z_steps[1:], strict=False):
        b.add(node, "DarkMetal", swept_pipe([(-0.38, spine_y, za), (3.35, rail_y, zb)], radius=0.09, segments=6))
        b.add(node, "DarkMetal", swept_pipe([(0.38, spine_y, za), (-3.35, rail_y, zb)], radius=0.09, segments=6))

    # 4 horizontal cylindrical propellant tanks with domed end-caps & orange hazard bands
    tank_y = 10.15
    for tx in (-1.92, 1.92):
        for tz in (-1.6, 8.2):
            tank = cylinder(
                r=1.15,
                length=6.3,
                segments=18,
                axis="z",
                centre=(tx, tank_y, tz),
                uv_mode="wrap",
                dome_ends=0.80,
            )
            b.add(node, "PropellantTank", tank)
            for cz in (tz - 2.05, tz + 2.05):
                collar = cylinder(r=1.20, length=0.26, segments=18, axis="z", centre=(tx, tank_y, cz), bevel=0.04)
                b.add(node, "DarkMetal", collar)
                b.add(
                    node,
                    "DarkMetal",
                    swept_pipe([(tx, tank_y + 1.15, cz), (tx, rail_y, cz)], radius=0.09, segments=6),
                )

    for tx in (-1.92, 1.92):
        b.add(
            node,
            "CopperPipes",
            swept_pipe(
                [(tx, tank_y + 1.05, 8.2), (tx, spine_y + 0.18, 8.2), (tx, spine_y + 0.18, -12.3), (tx, 9.5, -12.3)],
                radius=0.12,
                segments=6,
                fillet=0.4,
            ),
        )


def build_flanks(b: ShipBuilder) -> None:
    node = "Flanks"

    # Build starboard (+X) trench detail and mirror to port (-X)
    def build_one_side() -> None:
        # Vertical structural ribs inside the recessed flank trench
        for z_rib in (-9.6, -5.8, -2.0, 1.8, 5.6, 9.2):
            _add_mirrored(
                b,
                node,
                "DarkMetal",
                bevel_box((1.35, 3.8, 0.55), centre=(12.75, 4.5, z_rib), bevel=0.06),
            )

        # 5 tilted framed radiator panels along the upper flank bevel
        for k in range(5):
            rz = -7.6 + k * 3.9
            frame = bevel_box((3.0, 0.34, 3.55), centre=(0.0, 0.0, 0.0), bevel=0.08)
            frame.rotate_deg(0.0, 0.0, -20.0).translate(13.68, 7.02, rz)
            _add_mirrored(b, node, "DarkMetal", frame)

            core = bevel_box((2.45, 0.24, 3.05), centre=(0.0, 0.08, 0.0), bevel=0.03, uv_scale=3.2)
            core.rotate_deg(0.0, 0.0, -20.0).translate(13.68, 7.02, rz)
            _add_mirrored(b, node, "RadiatorLouvers", core)

            strap = bevel_box((2.65, 0.16, 0.24), centre=(0.0, 0.20, 0.0), bevel=0.03)
            strap.rotate_deg(0.0, 0.0, -20.0).translate(13.68, 7.02, rz)
            _add_mirrored(b, node, "DarkMetal", strap)
            for hz in (-1.1, 1.1):
                _add_mirrored(
                    b,
                    node,
                    "DarkMetal",
                    bevel_box((0.6, 0.35, 0.35), centre=(12.25, 7.55, rz + hz), bevel=0.05),
                )

        # Parallel multi-tier coolant pipe runs along the channel
        pipe_specs = [
            (13.35, 5.75, 0.32, "DarkMetal"),
            (13.75, 4.92, 0.24, "CopperPipes"),
            (13.28, 4.10, 0.30, "DarkMetal"),
            (13.78, 3.25, 0.28, "CopperPipes"),
        ]
        for px, py, rad, mat in pipe_specs:
            pts: list[Vec3] = [
                (px - 1.2, py, -12.3),
                (px, py, -11.4),
                (px, py, 8.8),
                (px - 1.2, py, 9.7),
            ]
            _add_mirrored(b, node, mat, swept_pipe(pts, radius=rad, segments=8, fillet=0.55, uv_scale=4.5))
            for fz in (-8.5, -2.5, 3.5, 7.5):
                _add_mirrored(
                    b,
                    node,
                    "DarkMetal",
                    cylinder(rad * 1.28, 0.28, segments=8, axis="z", centre=(px, py, fz), bevel=0.03),
                )

        # Horizontal ribbed coolant accumulator canisters tucked into the aft channel (matches 1797095319462.jpg)
        for tz in (-7.2, -3.0):
            _add_mirrored(
                b,
                node,
                "DarkMetal",
                cylinder(0.66, 3.1, segments=14, axis="z", centre=(14.05, 4.4, tz), dome_ends=0.35),
            )
            for cz in (tz - 1.1, tz + 1.1):
                _add_mirrored(
                    b,
                    node,
                    "HullCream",
                    cylinder(0.71, 0.22, segments=14, axis="z", centre=(14.05, 4.4, cz), bevel=0.03),
                )

        # Manifold junction boxes
        for jz in (0.6, 5.8):
            _add_mirrored(
                b,
                node,
                "HullCream",
                bevel_box((1.05, 1.45, 1.55), centre=(14.18, 3.85, jz), bevel=0.10, uv_scale=7.0),
            )

    build_one_side()


def build_engines(b: ShipBuilder) -> list[list[float]]:
    node = "Engines"
    exits_blender: list[list[float]] = []

    pod_x = 11.3
    # Chamfered octagonal cross-section of engine nacelle (x, y)
    oct_pts = [
        (-3.6, 1.2),
        (3.6, 1.2),
        (4.6, 2.2),
        (4.6, 8.2),
        (3.6, 9.2),
        (-3.6, 9.2),
        (-4.6, 8.2),
        (-4.6, 2.2),
    ]
    shroud_pts = [(x * 0.90, 5.2 + (y - 5.2) * 0.88) for x, y in oct_pts]

    for s in (-1, 1):
        px = s * pod_x
        pod_shift = [(px + x, y) for x, y in oct_pts]
        # Forward cream collar + main rust-red engine nacelle
        b.add(node, "HullCream", extrude_profile(pod_shift, -23.2, -21.3, axis="z", bevel=0.18, uv_scale=8.5))
        b.add(node, "HullRed", extrude_profile(pod_shift, -31.6, -23.2, axis="z", bevel=0.25, uv_scale=8.5))

        # Outer-flank recessed radiator vent louver on the outboard pod cheek (matches Rear View)
        out_x = px + s * 4.46
        b.add(node, "DarkMetal", bevel_box((0.40, 3.6, 4.8), centre=(out_x, 5.2, -27.2), bevel=0.08))
        b.add(node, "RadiatorLouvers", bevel_box((0.24, 3.0, 4.1), centre=(out_x + s * 0.12, 5.2, -27.2), bevel=0.03, uv_scale=3.0))

        # Recessed dark rear mounting bulkhead & internal baffle cross inside nozzle bay
        shroud_shift = [(px + x, y) for x, y in shroud_pts]
        b.add(node, "DarkMetal", extrude_profile(shroud_shift, -31.85, -31.2, axis="z", bevel=0.08))
        b.add(node, "DarkMetal", bevel_box((7.2, 0.35, 1.1), centre=(px, 5.2, -31.65), bevel=0.05))
        b.add(node, "DarkMetal", bevel_box((0.35, 6.2, 1.1), centre=(px, 5.2, -31.65), bevel=0.05))

        # 2x2 multi-ring revolved thruster bells per pod
        for dx in (-1.9, 1.9):
            for ny in (3.55, 6.95):
                nx = px + dx
                bell_prof = [
                    (0.82, 0.0),
                    (1.12, 0.0),
                    (1.18, 0.45),
                    (1.30, 0.45),
                    (1.30, 0.68),
                    (1.25, 0.68),
                    (1.42, 1.15),
                    (1.50, 1.15),
                    (1.50, 1.32),
                    (1.46, 1.32),
                    (1.64, 1.85),
                    (1.50, 1.92),
                    (1.42, 1.85),
                    (1.12, 0.85),
                    (0.72, 0.15),
                ]
                bell = lathe(bell_prof, segments=16, axis="z", smooth=True, crease_deg=34.0, uv_scale=4.0)
                bell.rotate_deg(0.0, 180.0, 0.0).translate(nx, ny, -31.65)
                b.add(node, "DarkMetal", bell)

                core = cylinder(0.88, 0.12, segments=16, axis="z", centre=(nx, ny, -32.42))
                b.add(node, "EngineCore", core)

                exits_blender.append([nx, ny, -33.6])

    # Central armoured aft hatch block (x in [-6.8, 6.8], z in [-30.2, -21.5])
    hb_pts = [(-6.8, 1.6), (6.8, 1.6), (6.8, 8.8), (5.5, 10.0), (-5.5, 10.0), (-6.8, 8.8)]
    b.add(node, "HullCream", extrude_profile(hb_pts, -30.1, -21.5, axis="z", bevel=0.25, uv_scale=8.5))
    _add_mirrored(
        b,
        node,
        "HullRed",
        bevel_box((3.2, 1.55, 6.8), centre=(11.2, 9.7, -26.2), bevel=0.18, uv_scale=7.5),
    )

    # Recessed industrial aft airlock door + locking bar + flanking exhaust vents
    b.add(node, "DarkMetal", bevel_box((5.2, 4.9, 0.55), centre=(0.0, 5.1, -30.15), bevel=0.10))
    b.add(node, "HullCream", bevel_box((4.4, 4.1, 0.45), centre=(0.0, 5.1, -30.30), bevel=0.08, uv_scale=6.5))
    b.add(node, "DarkMetal", bevel_box((0.35, 3.8, 0.28), centre=(0.0, 5.1, -30.50), bevel=0.04))
    b.add(node, "DarkMetal", bevel_box((1.35, 0.28, 0.25), centre=(0.0, 5.1, -30.58), bevel=0.04))
    _add_mirrored(b, node, "DarkMetal", bevel_box((0.95, 1.85, 0.45), centre=(3.85, 4.5, -30.22), bevel=0.05))

    # Twin smooth-elbowed U-bend rear coolant manifolds curving down beside the airlock (Rear View)
    _add_mirrored(
        b,
        node,
        "DarkMetal",
        swept_pipe(
            [
                (6.8, 8.6, -26.8),
                (6.8, 8.6, -30.65),
                (3.6, 8.6, -30.65),
                (3.6, 5.2, -30.65),
                (1.75, 5.2, -30.65),
            ],
            radius=0.38,
            segments=10,
            fillet=0.80,
            uv_scale=4.5,
        ),
    )
    _add_mirrored(b, node, "CopperPipes", cylinder(0.46, 0.35, segments=10, axis="y", centre=(3.6, 6.9, -30.65), bevel=0.04))
    _add_mirrored(b, node, "DarkMetal", bevel_box((2.4, 0.75, 3.2), centre=(10.8, 9.6, -25.8), bevel=0.10))

    return exits_blender


def build_bridge(b: ShipBuilder) -> list[dict]:
    node = "Bridge"
    nav_lights: list[dict] = []

    # Raised bridge platform & dark catwalk grating trim (y = 10.4..11.45)
    b.add(node, "HullCream", bevel_box((15.4, 1.05, 11.4), centre=(0.0, 10.92, -17.2), bevel=0.18, uv_scale=8.5))
    b.add(node, "DarkMetal", bevel_box((14.6, 0.14, 10.6), centre=(0.0, 11.44, -17.2), bevel=0.04, uv_scale=6.0))

    # Forward-raked octagonal bridge cab
    # Note: tapered_prism(..., axis="y") expects 2D (u=z, v=x) because _map_axis_pt maps (u,v,t) -> (v,t,u)
    def xz_to_uv(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [(z, x) for x, z in pts]

    cab_base = [(-2.6, -12.6), (2.6, -12.6), (4.6, -14.6), (4.6, -19.8), (-4.6, -19.8), (-4.6, -14.6)]
    cab_mid = [(-2.5, -12.5), (2.5, -12.5), (4.5, -14.5), (4.5, -19.8), (-4.5, -19.8), (-4.5, -14.5)]
    b.add(node, "HullCream", tapered_prism(xz_to_uv(cab_base), xz_to_uv(cab_mid), 11.45, 13.35, axis="y", uv_scale=7.5))

    win_bot = [(-2.45, -12.55), (2.45, -12.55), (4.38, -14.52), (4.38, -19.8), (-4.38, -19.8), (-4.38, -14.52)]
    win_top = [(-2.75, -12.18), (2.75, -12.18), (4.72, -14.32), (4.72, -19.8), (-4.72, -19.8), (-4.72, -14.32)]
    b.add(node, "DarkMetal", tapered_prism(xz_to_uv(win_bot), xz_to_uv(win_top), 13.35, 14.88, axis="y", uv_scale=6.0))

    # Panoramic glass viewport panes (front + angled corner + side windows) with upright console UVs
    glass = Geometry()
    pane_edges = [
        (5, 0, 0.08, 0.38),
        (0, 1, 0.15, 0.85),
        (1, 2, 0.62, 0.92),
        (2, 3, 0.12, 0.88),
        (4, 5, 0.12, 0.88),
    ]
    for i0, i1, u0, u1 in pane_edges:
        b0 = (win_bot[i0][0], 13.42, win_bot[i0][1])
        b1 = (win_bot[i1][0], 13.42, win_bot[i1][1])
        t1 = (win_top[i1][0], 14.80, win_top[i1][1])
        t0 = (win_top[i0][0], 14.80, win_top[i0][1])
        ex, ez = b1[0] - b0[0], b1[2] - b0[2]
        elen = math.hypot(ex, ez) or 1.0
        ox, oz = -ez / elen * 0.08, ex / elen * 0.08
        sb0 = (b0[0] + ox + ex * 0.04, b0[1], b0[2] + oz + ez * 0.04)
        sb1 = (b1[0] + ox - ex * 0.04, b1[1], b1[2] + oz - ez * 0.04)
        st1 = (t1[0] + ox - ex * 0.04, t1[1], t1[2] + oz - ez * 0.04)
        st0 = (t0[0] + ox + ex * 0.04, t0[1], t0[2] + oz + ez * 0.04)
        glass.append_face(
            [sb0, sb1, st1, st0],
            uvs=[(u0, 0.95), (u1, 0.95), (u1, 0.05), (u0, 0.05)],
        )
    b.add(node, "BridgeGlass", glass)

    # Physical 3D metallic window mullions
    mullion_pts = [
        (win_bot[5], win_top[5]),
        (win_bot[0], win_top[0]),
        ((-0.82, -12.55), (-0.92, -12.18)),
        ((0.82, -12.55), (0.92, -12.18)),
        (win_bot[1], win_top[1]),
        (win_bot[2], win_top[2]),
        ((4.38, -17.2), (4.72, -17.2)),
        ((-4.38, -17.2), (-4.72, -17.2)),
    ]
    for mb, mt in mullion_pts:
        b.add(
            node,
            "DarkMetal",
            swept_pipe([(mb[0], 13.30, mb[1]), (mt[0], 14.95, mt[1])], radius=0.14, segments=6),
        )

    # Overhanging chamfered bridge roof cap (y = 14.88..15.75)
    roof_a = [(-2.9, -11.95), (2.9, -11.95), (4.95, -14.2), (4.95, -19.8), (-4.95, -19.8), (-4.95, -14.2)]
    roof_b = [(-2.45, -12.45), (2.45, -12.45), (4.35, -14.5), (4.35, -19.8), (-4.35, -19.8), (-4.35, -14.5)]
    b.add(node, "HullCream", tapered_prism(xz_to_uv(roof_a), xz_to_uv(roof_b), 14.88, 15.75, axis="y", uv_scale=7.5))

    # Aft bridge equipment & airlock housing (behind cab, z = -22.5..-19.8, y = 11.45..15.1)
    b.add(node, "HullCream", bevel_box((7.8, 3.65, 2.8), centre=(0.0, 13.28, -21.15), bevel=0.18, uv_scale=7.5))
    b.add(node, "HullRed", bevel_box((8.0, 0.55, 1.9), centre=(0.0, 14.82, -21.25), bevel=0.10, uv_scale=7.0))
    # Rear airlock door + handle + status light + side louver vents
    b.add(node, "DarkMetal", bevel_box((1.55, 2.45, 0.35), centre=(-0.85, 12.75, -22.52), bevel=0.05))
    b.add(node, "HullCream", bevel_box((1.18, 2.15, 0.25), centre=(-0.85, 12.75, -22.62), bevel=0.04))
    b.add(node, "LightWarm", bevel_box((0.28, 0.14, 0.16), centre=(-0.85, 14.15, -22.58), bevel=0.02))
    _add_mirrored(b, node, "DarkMetal", bevel_box((0.35, 1.4, 1.5), centre=(3.88, 13.4, -21.15), bevel=0.04))

    # Bridge roof fittings: escape hatch, radar dome, spotlight turret, comms mast & whip antennas
    b.add(node, "DarkMetal", cylinder(0.95, 0.26, segments=12, axis="y", centre=(0.2, 15.86, -16.8), bevel=0.05))
    # Radar dome + pedestal
    b.add(node, "DarkMetal", cylinder(0.18, 0.65, segments=10, axis="y", centre=(-1.35, 16.05, -14.8)))
    dome_prof = [(0.0, 0.0), (0.62, 0.0), (0.68, 0.22), (0.48, 0.44), (0.0, 0.52)]
    b.add(node, "HullCream", lathe(dome_prof, segments=14, axis="y", centre=(-1.35, 16.35, -14.8), crease_deg=45.0))
    # Front-starboard searchlight turret
    b.add(node, "DarkMetal", cylinder(0.32, 0.55, segments=12, axis="z", centre=(1.65, 16.02, -14.4), bevel=0.06))
    b.add(node, "LightWarm", cylinder(0.24, 0.14, segments=12, axis="z", centre=(1.65, 16.02, -14.10)))
    nav_lights.append({"pos": [1.65, 16.02, -13.98], "color": "#fff0c8", "size": 0.75, "blink": False})

    # Comms mast with twin cross-bars and top beacon + 2 whip antennas
    b.add(node, "DarkMetal", cylinder(0.11, 3.8, segments=8, axis="y", centre=(1.8, 17.0, -21.0)))
    b.add(node, "DarkMetal", bevel_box((1.35, 0.12, 0.14), centre=(1.8, 18.2, -21.0), bevel=0.02))
    b.add(node, "DarkMetal", bevel_box((0.95, 0.12, 0.14), centre=(1.8, 17.6, -21.0), bevel=0.02))
    b.add(node, "LightRed", cylinder(0.16, 0.22, segments=10, axis="y", centre=(1.8, 18.96, -21.0)))
    nav_lights.append({"pos": [1.8, 19.05, -21.0], "color": "#ff4838", "size": 1.05, "blink": True})

    b.add(node, "DarkMetal", cylinder(0.08, 2.8, segments=8, axis="y", centre=(2.85, 16.5, -20.5)))
    b.add(node, "DarkMetal", cylinder(0.08, 3.1, segments=8, axis="y", centre=(-2.25, 16.6, -18.8)))

    # Industrial two-rail safety railing around the bridge catwalk (with gap for forward ladder at x=+6.3)
    top_y, mid_y, base_y = 12.62, 12.02, 11.44
    rail_segments = [
        # Port side -> front-port -> front-centre (stopping before starboard ladder gap at x=5.3)
        [(7.45, -11.75), (7.45, -22.65), (-7.45, -22.65), (-7.45, -11.75), (5.2, -11.75)],
        # Short rail closing starboard corner after ladder
        [(6.8, -11.75), (7.45, -11.75)],
    ]
    for seg in rail_segments:
        for ry in (top_y, mid_y):
            pts3 = [(x, ry, z) for x, z in seg]
            b.add(node, "DarkMetal", swept_pipe(pts3, radius=0.06, segments=6, fillet=0.2))
        for x, z in seg:
            b.add(node, "DarkMetal", cylinder(0.06, top_y - base_y, segments=6, axis="y", centre=(x, (top_y + base_y) * 0.5, z)))
    # Intermediate stanchion posts
    for sx, sz in [(-7.45, -17.2), (7.45, -17.2), (-2.5, -11.75), (1.8, -11.75), (-2.5, -22.65), (2.5, -22.65)]:
        b.add(node, "DarkMetal", cylinder(0.06, top_y - base_y, segments=6, axis="y", centre=(sx, (top_y + base_y) * 0.5, sz)))

    # Forward starboard ladder (deck y=8.5 up to bridge platform y=11.45)
    for sx in (-0.42, 0.42):
        b.add(node, "DarkMetal", cylinder(0.065, 3.15, segments=6, axis="y", centre=(6.0 + sx, 9.95, -11.45)))
    for k in range(6):
        b.add(node, "DarkMetal", bevel_box((0.88, 0.08, 0.08), centre=(6.0, 8.85 + k * 0.48, -11.45), bevel=0.02))

    # Rear roof access ladder (platform y=11.45 up to equipment house roof y=15.1, matches Rear View)
    for sx in (-0.36, 0.36):
        b.add(node, "DarkMetal", cylinder(0.06, 3.7, segments=6, axis="y", centre=(1.65 + sx, 13.3, -22.6)))
    for k in range(7):
        b.add(node, "DarkMetal", bevel_box((0.76, 0.08, 0.08), centre=(1.65, 11.8 + k * 0.50, -22.6), bevel=0.02))

    return nav_lights


def build_nav_lights(b: ShipBuilder, bridge_lights: list[dict]) -> list[dict]:
    node = "NavLights"
    lights = list(bridge_lights)

    specs = [
        ((14.85, 6.25, 18.2), "LightRed", "#ff3b2e", 1.05, False),
        ((-14.85, 6.25, 18.2), "LightGreen", "#36f275", 1.05, False),
        ((15.75, 8.2, -29.2), "LightRed", "#ff3b2e", 0.95, False),
        ((-15.75, 8.2, -29.2), "LightGreen", "#36f275", 0.95, False),
        ((5.55, 6.45, 25.35), "LightWarm", "#ffe8b8", 1.25, False),
        ((-5.55, 6.45, 25.35), "LightWarm", "#ffe8b8", 1.25, False),
    ]
    for pos, mat, hex_c, sz, blink in specs:
        b.add(node, "DarkMetal", bevel_box((0.44, 0.36, 0.52), centre=pos, bevel=0.06))
        b.add(node, mat, bevel_box((0.28, 0.24, 0.28), centre=(pos[0] + (0.14 if pos[0] > 0 else -0.14), pos[1], pos[2]), bevel=0.04))
        lights.append({"pos": list(pos), "color": hex_c, "size": sz, "blink": blink})

    return lights


def build(out_path: Path = DEFAULT_OUT) -> Path:
    b = ShipBuilder()
    _register_materials(b)

    build_hull(b)
    build_bow(b)
    build_cargo_ice(b)
    build_propellant_rack(b)
    build_flanks(b)
    exits_raw = build_engines(b)
    bridge_lights = build_bridge(b)
    nav_lights = build_nav_lights(b, bridge_lights)

    # Centre ship cleanly on origin
    lo, hi = b.bounds()
    cx = (lo[0] + hi[0]) * 0.5
    cy = (lo[1] + hi[1]) * 0.5
    cz = (lo[2] + hi[2]) * 0.5
    b.translate_all(-cx, -cy, -cz)

    # Bake crevice AO + bow frost + exhaust soot into COLOR_0 (skip pure emissives)
    b.bake_ao_and_weathering(skip_materials={"EngineCore", "LightRed", "LightGreen", "LightWarm"})

    # Convert nozzle exits to Blender Z-up frame [gx, -gz, gy] so shippreview.js converts back to (gx, gy, gz)
    engines_blender = [[x - cx, -(z - cz), y - cy] for x, y, z in exits_raw]
    nav_shifted = [
        {
            "pos": [round(p["pos"][0] - cx, 3), round(p["pos"][1] - cy, 3), round(p["pos"][2] - cz, 3)],
            "color": p["color"],
            "size": p["size"],
            "blink": p["blink"],
        }
        for p in nav_lights
    ]

    out = b.export_glb(out_path, root_extras={"engines": engines_blender, "navLights": nav_shifted})
    verts, tris = b.stats()
    b_lo, b_hi = b.bounds()
    kb = out.stat().st_size / 1024.0
    print(
        f"Built {out}: {verts:,} verts, {tris:,} tris, {len(b.materials)} mats, "
        f"size=({b_hi[0]-b_lo[0]:.1f} x {b_hi[1]-b_lo[1]:.1f} x {b_hi[2]-b_lo[2]:.1f} m), {kb:.1f} KB"
    )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the procedural PBR GLB model for the Kittiwake.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output GLB path")
    args = parser.parse_args()
    build(args.out)


if __name__ == "__main__":
    main()
