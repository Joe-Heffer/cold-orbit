"""Scout (Mika Sorel) — agile, slightly crouched recon operative with faceted vac-hood,
acoustic ear fin, winged zero-g thruster pack, clipped decoy puck, and suppressed carbine."""

from __future__ import annotations

import math

import bpy
from g3d import box, cone, cyl, move, prism
from mathutils import Euler, Vector

from .common import (
    build_dead_body,
    build_prone_body,
    finalize_character,
    make_arm_chain,
    make_carbine,
    make_helmet,
    make_standing_legs,
    make_torso,
    role_palette,
    transform_point,
)

META = dict(category="character", size=(None, None, 1.72), budget=1800)


def _pack(pal: dict[str, str]) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []
    core = box((0.22, 0.10, 0.28), at=(0, 0.14, 0.22), bevel=0.012, color=pal["slate"])
    top = box((0.18, 0.09, 0.055), at=(0, 0.14, 0.49), color=pal["trim"])
    opaque.extend([core, top])
    for sx in (-1, 1):
        wing = prism(
            [(0, 0.26), (sx * 0.14, 0.35), (sx * 0.11, 0.49), (0, 0.44)],
            depth=0.025,
            at=(sx * 0.075, 0.19, 0),
            rot=(0, 0, sx * -16),
            color=pal["suit_dk"],
        )
        # Thruster nozzles attached cleanly to bottom of pack pointing down and back (+Y)
        nozzle = cone(0.036, 0.075, n=6, at=(sx * 0.068, 0.16, 0.22), rot=(-145, 0, 0), color=pal["dark"])
        opaque.extend([wing, nozzle])
    # Micro swept sensor antenna on left (+X) side of thruster pack with exact tip attachment
    ant_at = (0.095, 0.17, 0.48)
    ant_rot = (-16.0, 10.0, 0.0)
    ant_len = 0.26
    ant = cyl(0.010, ant_len, n=5, at=ant_at, rot=ant_rot, color=pal["steel"])
    tip_pos = transform_point((0, 0, ant_len), ant_at, ant_rot)
    tip = box((0.026, 0.026, 0.030), at=tip_pos, color=pal["trim"])
    opaque.append(ant)
    trim_glow.append(tip)
    return opaque, [], trim_glow


def _extras(pal: dict[str, str], pose: str) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    opaque: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []
    if pose == "stand":
        shawl = cyl(0.185, 0.085, n=6, at=(0, 0.01, 1.32), r2=0.145, color=pal["suit_dk"])
        move(shawl, scale=(1.15, 0.85, 1.0))
        opaque.append(shawl)
        puck = cyl(0.045, 0.032, n=6, at=(0.125, -0.105, 1.02), rot=(78, 0, -18), color=pal["slate"])
        ring = cyl(0.030, 0.015, n=6, at=(0.130, -0.128, 1.025), rot=(78, 0, -18), color=pal["trim"])
        opaque.append(puck)
        trim_glow.append(ring)
    return opaque, [], trim_glow


def build(seed: int = 0, pose: str = "stand") -> list[bpy.types.Object]:
    del seed
    pal = role_palette("scout", dead=(pose == "dead"))
    name = "crew_scout" if pose == "stand" else f"crew_scout_{pose}"

    if pose == "prone":
        op, vg, tg = build_prone_body(pal, "recon", "recon_carbine", width=0.92, thick=0.90, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)
    if pose == "dead":
        op, vg, tg = build_dead_body(pal, "recon", "recon_carbine", width=0.92, thick=0.90, pack_fn=_pack, extra_fn=_extras)
        return finalize_character(name, op, vg, tg, pal)

    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    hip_z = 0.82
    opaque.extend(make_standing_legs(pal, hip_z=hip_z, stance_w=0.155, l_fwd=0.115, r_fwd=-0.085, crouch=0.22, thick=0.90))

    torso = make_torso(pal, width=0.92, depth=0.92, height=0.95, chest_trim=True)
    for o in torso:
        move(o, at=(0, -0.01, hip_z), rot=(8, 0, 0))
    opaque.extend(torso)

    for sx in (-1, 1):
        cap = box((0.105, 0.135, 0.08), at=(sx * 0.21, -0.05, 1.29), rot=(8, sx * 16, 0), color=pal["suit_dk"])
        opaque.append(cap)

    p_op, p_vg, p_tg = _pack(pal)
    for grp in (p_op, p_vg, p_tg):
        for o in grp:
            move(o, at=(0, -0.01, hip_z), rot=(8, 0, 0))
    opaque.extend(p_op)
    visor_glow.extend(p_vg)
    trim_glow.extend(p_tg)

    e_op, e_vg, e_tg = _extras(pal, "stand")
    opaque.extend(e_op)
    visor_glow.extend(e_vg)
    trim_glow.extend(e_tg)

    h_op, h_vg, h_tg = make_helmet("recon", pal, at=(0, -0.08, 1.38), rot=(-4, 0, -6), visor_on=True, scale=0.98)
    opaque.extend(h_op)
    visor_glow.extend(h_vg)
    trim_glow.extend(h_tg)

    hand_r = Vector((-0.14, -0.28, 1.01))
    gun_rot = (-14.0, 6.0, 48.0)
    rot_m = Euler(tuple(math.radians(a) for a in gun_rot), "XYZ").to_matrix()
    hand_l = hand_r + rot_m @ Vector((0.0, -0.24, 0.02))

    opaque.extend(make_arm_chain((-0.21, -0.05, 1.29), (-0.25, -0.14, 1.09), hand_r, pal, thick=0.90))
    opaque.extend(make_arm_chain((0.21, -0.05, 1.29), (0.21, -0.20, 1.10), hand_l, pal, thick=0.90))

    w_op, w_vg, w_tg = make_carbine("recon_carbine", pal, at=hand_r, rot=gun_rot)
    opaque.extend(w_op)
    visor_glow.extend(w_vg)
    trim_glow.extend(w_tg)

    return finalize_character(name, opaque, visor_glow, trim_glow, pal)
