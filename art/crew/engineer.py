"""Engineer (Ines Varga) — industrial rig-mechanic with twin-cylinder copper-piped pack,
amber ocular brow pod, cross-chest tool harness, breach-charge satchel, and arc-cutter."""

from __future__ import annotations

import math

import bpy
from g3d import box, cyl, move, tube
from mathutils import Euler, Vector

from .common import (
    build_dead_body,
    build_prone_body,
    finalize_character,
    make_arm_chain,
    make_canister,
    make_carbine,
    make_helmet,
    make_standing_legs,
    make_torso,
    role_palette,
)

META = dict(category="character", size=(None, None, 1.78), budget=1800)


def _pack(pal: dict[str, str]) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []
    frame = box((0.28, 0.13, 0.34), at=(0, 0.155, 0.18), color=pal["slate"])
    strap_top = box((0.29, 0.15, 0.045), at=(0, 0.155, 0.44), color=pal["trim"])
    opaque.extend([frame, strap_top])
    for sx in (-1, 1):
        tank = cyl(0.056, 0.30, n=6, at=(sx * 0.075, 0.215, 0.16), color=pal["steel_dk"])
        cap = cyl(0.058, 0.042, n=6, at=(sx * 0.075, 0.215, 0.46), r2=0.036, color=pal["steel"])
        band = cyl(0.060, 0.045, n=6, at=(sx * 0.075, 0.215, 0.28), color=pal["trim"])
        opaque.extend([tank, cap, band])
    pipe = tube(
        [
            (-0.075, 0.215, 0.48),
            (-0.065, 0.225, 0.59),
            (0.0, 0.225, 0.63),
            (0.065, 0.225, 0.59),
            (0.075, 0.215, 0.48),
        ],
        r=0.022,
        n=6,
        color=pal["copper"],
    )
    opaque.append(pipe)
    beacon = box((0.055, 0.045, 0.045), at=(0, 0.235, 0.51), color=pal["trim"])
    trim_glow.append(beacon)
    return opaque, [], trim_glow


def _extras(pal: dict[str, str], pose: str) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []
    if pose == "stand":
        for sx in (-1, 1):
            strap = box((0.046, 0.22, 0.23), at=(sx * 0.105, 0.0, 1.13), rot=(0, sx * -14, 0), color=pal["trim"])
            opaque.append(strap)
        satchel = box((0.095, 0.15, 0.14), at=(-0.185, -0.02, 0.88), color=pal["slate"])
        latch = box((0.055, 0.08, 0.032), at=(-0.225, -0.02, 0.99), color=pal["trim"])
        led = box((0.028, 0.028, 0.028), at=(-0.232, -0.05, 0.94), color=pal["trim"])
        opaque.extend([satchel, latch])
        trim_glow.append(led)
        opaque.extend(make_canister((0.185, 0.01, 0.87), (10, -8, 0), pal["steel"], pal["trim"], radius=0.036, height=0.14))
    elif pose == "prone":
        satchel = box((0.085, 0.14, 0.11), at=(-0.19, 0.24, 0.13), color=pal["slate"])
        opaque.append(satchel)
    return opaque, [], trim_glow


def build(seed: int = 0, pose: str = "stand") -> list[bpy.types.Object]:
    del seed
    pal = role_palette("engineer", dead=(pose == "dead"))
    name = "crew_engineer" if pose == "stand" else f"crew_engineer_{pose}"

    if pose == "prone":
        op, vg, tg = build_prone_body(pal, "industrial", "arc_cutter", width=1.03, thick=1.06, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)
    if pose == "dead":
        op, vg, tg = build_dead_body(pal, "industrial", "arc_cutter", width=1.03, thick=1.06, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)

    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    hip_z = 0.86
    opaque.extend(make_standing_legs(pal, hip_z=hip_z, stance_w=0.160, l_fwd=0.075, r_fwd=-0.045, crouch=0.05, thick=1.06))

    torso = make_torso(pal, width=1.03, depth=1.04, height=0.98, chest_trim=True)
    for o in torso:
        move(o, at=(0, 0, hip_z))
    opaque.extend(torso)

    for sx in (-1, 1):
        pad = box((0.13, 0.16, 0.10), at=(sx * 0.24, 0.0, 1.32), rot=(0, sx * 16, 0), bevel=0.012, color=pal["slate"])
        rim = box((0.135, 0.165, 0.030), at=(sx * 0.24, 0.0, 1.385), rot=(0, sx * 16, 0), color=pal["trim"])
        opaque.extend([pad, rim])

    p_op, p_vg, p_tg = _pack(pal)
    for grp in (p_op, p_vg, p_tg):
        for o in grp:
            move(o, at=(0, 0, hip_z))
    opaque.extend(p_op)
    visor_glow.extend(p_vg)
    trim_glow.extend(p_tg)

    e_op, e_vg, e_tg = _extras(pal, "stand")
    opaque.extend(e_op)
    visor_glow.extend(e_vg)
    trim_glow.extend(e_tg)

    h_op, h_vg, h_tg = make_helmet("industrial", pal, at=(0, -0.02, 1.44), rot=(4, 0, -4), visor_on=True, scale=1.02)
    opaque.extend(h_op)
    visor_glow.extend(h_vg)
    trim_glow.extend(h_tg)

    hand_r = Vector((-0.15, -0.25, 1.07))
    gun_rot = (-10.0, 8.0, 40.0)
    rot_m = Euler(tuple(math.radians(a) for a in gun_rot), "XYZ").to_matrix()
    hand_l = hand_r + rot_m @ Vector((0.0, -0.26, 0.02))

    opaque.extend(make_arm_chain((-0.24, 0.0, 1.34), (-0.28, -0.09, 1.13), hand_r, pal, thick=1.06, gauntlet_col=pal["trim_dk"]))
    opaque.extend(make_arm_chain((0.24, 0.0, 1.34), (0.25, -0.16, 1.14), hand_l, pal, thick=1.06, gauntlet_col=pal["trim_dk"]))

    w_op, w_vg, w_tg = make_carbine("arc_cutter", pal, at=hand_r, rot=gun_rot)
    opaque.extend(w_op)
    visor_glow.extend(w_vg)
    trim_glow.extend(w_tg)

    return finalize_character(name, opaque, visor_glow, trim_glow, pal)
