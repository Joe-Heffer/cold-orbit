"""Gunner (Dag Morrow) — broad-shouldered breacher with Ares ballistic helmet,
oversized recoil-damper left pauldron, diagonal grenade bandolier, and twin-rail carbine."""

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

META = dict(category="character", size=(None, None, 1.84), budget=1800)


def _pack(pal: dict[str, str]) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []
    core = box((0.30, 0.16, 0.34), at=(0, 0.165, 0.20), bevel=0.016, color=pal["slate"])
    plate = box((0.24, 0.05, 0.26), at=(0, 0.245, 0.24), color=pal["steel_dk"])
    opaque.extend([core, plate])
    for sx in (-1, 1):
        fin = box((0.045, 0.12, 0.20), at=(sx * 0.145, 0.21, 0.36), rot=(-18, sx * -15, 0), color=pal["trim"])
        opaque.append(fin)
    cell = box((0.12, 0.04, 0.06), at=(0, 0.26, 0.38), color=pal["trim"])
    trim_glow.append(cell)
    return opaque, [], trim_glow


def _extras(pal: dict[str, str], pose: str) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    if pose == "stand":
        # Heavy tiered recoil-damper left pauldron (+X, prominent toward camera)
        p_base = box((0.19, 0.23, 0.15), at=(0.278, -0.01, 1.32), rot=(0, 22, 0), bevel=0.016, color=pal["slate"])
        p_top = box((0.17, 0.21, 0.07), at=(0.290, -0.01, 1.43), rot=(0, 26, 0), color=pal["trim"])
        p_collar = box((0.09, 0.18, 0.12), at=(0.22, -0.01, 1.42), rot=(0, -14, 0), color=pal["steel"])
        opaque.extend([p_base, p_top, p_collar])
        r_pad = box((0.13, 0.17, 0.10), at=(-0.255, 0.0, 1.34), rot=(0, -18, 0), color=pal["steel_dk"])
        opaque.append(r_pad)
        bandolier = box((0.055, 0.24, 0.42), at=(0.0, -0.02, 1.11), rot=(0, 38, 0), color=pal["dark"])
        opaque.append(bandolier)
        for t in (-0.11, 0.0, 0.11):
            gx = t * 0.78
            gz = 1.21 + t * 0.65
            opaque.extend(make_canister((gx, -0.145, gz), (12, 38, 0), pal["steel"], pal["trim"], radius=0.032, height=0.11))
        cable = tube(
            [
                (0.11, 0.22, 1.12),
                (0.24, 0.14, 1.04),
                (0.26, -0.05, 1.02),
                (0.16, -0.24, 1.06),
            ],
            r=0.018,
            n=6,
            color=pal["steel_dk"],
        )
        opaque.append(cable)
    elif pose == "prone":
        p_top = box((0.15, 0.18, 0.11), at=(0.22, -0.12, 0.25), rot=(12, 24, 0), color=pal["trim"])
        opaque.append(p_top)
    elif pose == "dead":
        p_top = box((0.15, 0.18, 0.10), at=(-0.24, -0.22, 0.16), rot=(-60, 20, 165), color=pal["trim"])
        opaque.append(p_top)
    return opaque, [], []


def build(seed: int = 0, pose: str = "stand") -> list[bpy.types.Object]:
    del seed
    pal = role_palette("gunner", dead=(pose == "dead"))
    name = "crew_gunner" if pose == "stand" else f"crew_gunner_{pose}"

    if pose == "prone":
        op, vg, tg = build_prone_body(pal, "ballistic", "rail_carbine", width=1.12, thick=1.14, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)
    if pose == "dead":
        op, vg, tg = build_dead_body(pal, "ballistic", "rail_carbine", width=1.12, thick=1.14, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)

    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    hip_z = 0.90
    opaque.extend(make_standing_legs(pal, hip_z=hip_z, stance_w=0.178, l_fwd=0.085, r_fwd=-0.065, crouch=0.04, thick=1.14))

    torso = make_torso(pal, width=1.14, depth=1.08, height=1.02, chest_trim=True, collar_height=0.06)
    for o in torso:
        move(o, at=(0, 0, hip_z))
    opaque.extend(torso)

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

    h_op, h_vg, h_tg = make_helmet("ballistic", pal, at=(0, -0.02, 1.50), rot=(3, 0, -3), visor_on=True, scale=1.04)
    opaque.extend(h_op)
    visor_glow.extend(h_vg)
    trim_glow.extend(h_tg)

    hand_r = Vector((-0.17, -0.26, 1.11))
    gun_rot = (-6.0, 5.0, 36.0)
    rot_m = Euler(tuple(math.radians(a) for a in gun_rot), "XYZ").to_matrix()
    hand_l = hand_r + rot_m @ Vector((0.0, -0.28, 0.02))

    opaque.extend(make_arm_chain((-0.26, 0.0, 1.40), (-0.31, -0.10, 1.18), hand_r, pal, thick=1.14))
    opaque.extend(make_arm_chain((0.26, 0.0, 1.40), (0.28, -0.16, 1.19), hand_l, pal, thick=1.14))

    w_op, w_vg, w_tg = make_carbine("rail_carbine", pal, at=hand_r, rot=gun_rot)
    opaque.extend(w_op)
    visor_glow.extend(w_vg)
    trim_glow.extend(w_tg)

    pouch = cyl(0.048, 0.11, n=6, at=(-0.21, 0.0, 0.92), color=pal["steel_dk"])
    opaque.append(pouch)

    return finalize_character(name, opaque, visor_glow, trim_glow, pal)
