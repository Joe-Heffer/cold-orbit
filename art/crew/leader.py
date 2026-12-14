"""Leader (Oriel Kane) — tall poised Compact captain with gold-crested officer helmet,
dorsal comm antenna, command shoulder mantle, flashbang canisters, and wrist holo-lattice."""

from __future__ import annotations

import bpy
from g3d import box, cyl, move
from mathutils import Vector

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
    transform_point,
)

META = dict(category="character", size=(None, None, 1.88), budget=1800)


def _pack(pal: dict[str, str]) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    core = box((0.24, 0.11, 0.31), at=(0, 0.145, 0.21), bevel=0.012, color=pal["slate"])
    bar = box((0.22, 0.04, 0.055), at=(0, 0.20, 0.42), color=pal["trim"])
    mast_base = cyl(0.024, 0.08, n=6, at=(-0.09, 0.17, 0.49), color=pal["dark"])
    mast_at = (-0.09, 0.17, 0.56)
    mast_rot = (-8.0, -4.0, 0.0)
    mast_len = 0.32
    mast = cyl(0.012, mast_len, n=5, at=mast_at, rot=mast_rot, color=pal["steel"])
    tip_pos = transform_point((0, 0, mast_len), mast_at, mast_rot)
    tip = box((0.028, 0.028, 0.032), at=tip_pos, color=pal["visor"])
    opaque.extend([core, bar, mast_base, mast])
    visor_glow.append(tip)
    return opaque, visor_glow, []


def _extras(pal: dict[str, str], pose: str) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    if pose == "stand":
        gorget = cyl(0.128, 0.065, n=6, at=(0, -0.01, 1.40), r2=0.115, color=pal["slate"])
        gorget_rim = cyl(0.132, 0.022, n=6, at=(0, -0.01, 1.45), r2=0.125, color=pal["trim"])
        opaque.extend([gorget, gorget_rim])
        for sx in (-1, 1):
            pad = box((0.135, 0.175, 0.095), at=(sx * 0.235, 0.0, 1.35), rot=(0, sx * 14, 0), bevel=0.012, color=pal["suit_dk"])
            trim = box((0.140, 0.180, 0.030), at=(sx * 0.235, 0.0, 1.41), rot=(0, sx * 14, 0), color=pal["trim"])
            opaque.extend([pad, trim])
        # Tailored diagonal command sash & dorsal mantle hugging torso cleanly
        sash = box((0.055, 0.235, 0.38), at=(0.0, -0.01, 1.15), rot=(0, -34, 0), color=pal["trim_dk"])
        mantle = box((0.20, 0.06, 0.30), at=(0.06, 0.11, 1.10), rot=(12, 0, 8), color=pal["trim_dk"])
        opaque.extend([sash, mantle])
        opaque.extend(make_canister((-0.175, -0.07, 0.89), (8, -10, 0), pal["steel"], pal["trim"], radius=0.030, height=0.12))
        opaque.extend(make_canister((0.155, -0.10, 0.90), (8, 10, 0), pal["steel"], pal["trim"], radius=0.030, height=0.12))
    return opaque, [], []


def build(seed: int = 0, pose: str = "stand") -> list[bpy.types.Object]:
    del seed
    pal = role_palette("leader", dead=(pose == "dead"))
    name = "crew_leader" if pose == "stand" else f"crew_leader_{pose}"

    if pose == "prone":
        op, vg, tg = build_prone_body(pal, "commander", "compact_carbine", width=0.98, thick=0.96, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)
    if pose == "dead":
        op, vg, tg = build_dead_body(pal, "commander", "compact_carbine", width=0.98, thick=0.96, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)

    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    hip_z = 0.89
    opaque.extend(make_standing_legs(pal, hip_z=hip_z, stance_w=0.152, l_fwd=0.055, r_fwd=-0.045, crouch=0.0, thick=0.96))

    torso = make_torso(pal, width=0.98, depth=0.98, height=1.01, chest_trim=True, collar_height=0.07)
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

    h_op, h_vg, h_tg = make_helmet("commander", pal, at=(0, -0.01, 1.49), rot=(0, 0, -4), visor_on=True, scale=1.00)
    opaque.extend(h_op)
    visor_glow.extend(h_vg)
    trim_glow.extend(h_tg)

    hand_r = Vector((-0.24, -0.15, 0.96))
    opaque.extend(make_arm_chain((-0.23, 0.0, 1.38), (-0.27, 0.01, 1.15), hand_r, pal, thick=0.96))
    w_op, w_vg, w_tg = make_carbine("compact_carbine", pal, at=hand_r, rot=(-36, 4, 8))
    opaque.extend(w_op)
    visor_glow.extend(w_vg)
    trim_glow.extend(w_tg)

    hand_l = Vector((0.18, -0.34, 1.24))
    opaque.extend(make_arm_chain((0.23, 0.0, 1.38), (0.28, -0.14, 1.15), hand_l, pal, thick=0.96, gauntlet_col=pal["slate"]))
    cuff = box((0.082, 0.090, 0.052), at=hand_l + Vector((0.0, 0.03, -0.02)), rot=(-18, 0, 12), color=pal["trim"])
    holo_main = box((0.155, 0.105, 0.016), at=hand_l + Vector((-0.02, -0.05, 0.068)), rot=(36, -16, 26), color=pal["visor"])
    holo_bar = box((0.095, 0.038, 0.016), at=hand_l + Vector((-0.01, -0.05, 0.112)), rot=(36, -16, 26), color=pal["trim"])
    opaque.append(cuff)
    visor_glow.append(holo_main)
    trim_glow.append(holo_bar)

    return finalize_character(name, opaque, visor_glow, trim_glow, pal)
