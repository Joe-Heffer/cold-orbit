"""Shared low-poly vac-suit sculpting helpers built on gabogrid's g3d toolkit.

Conventions match gabogrid and Cold Orbit:
- Units in metres, +Z up, model front faces -Y, character's left is +X, feet sit on z = 0.
- Opaque parts share g3d's vertex-coloured "Palette" material ("Col" attribute).
- Emissive accents (visors, oculars, weapon coils, holo-displays) use lightweight
  "Glow_<name>" materials that keep the "Col" vertex colour attribute intact so
  both Blender Workbench contact sheets and glTF export render them cleanly.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import bpy
from g3d import ball, bend, bevel, box, cyl, flat, join, lathe, move, paint, prism, rgb
from mathutils import Euler, Vector

# Shared Cold Orbit crew vac-suit palette (sRGB hex, matching web/js/render.js)
CREW_SUIT = "#3fb6d6"
CREW_SUIT_HI = "#62cae6"
CREW_SUIT_DK = "#2a8da8"
CREW_UNDER = "#1b3644"
CREW_SLATE = "#2d3945"
CREW_STEEL = "#73808f"
CREW_STEEL_DK = "#48525e"
CREW_DARK = "#1a2029"
CREW_GUN = "#212731"
CREW_GUN_HI = "#4a5566"
CREW_HELMET = "#dce4ec"
CREW_HELMET_DK = "#aeb9c6"
CREW_VISOR = "#8fe8ff"
CREW_VISOR_OFF = "#273542"
CREW_COPPER = "#c87442"

ROLE_TRIM = {
    "engineer": "#f2a541",
    "gunner": "#b18cff",
    "scout": "#5fe0a0",
    "leader": "#ffd84d",
}


def hex_to_srgb(hex_str: str) -> tuple[float, float, float]:
    h = hex_str.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def scale_hex(hex_str: str, factor: float) -> str:
    r, g, b = hex_to_srgb(hex_str)
    clamp = lambda v: max(0, min(255, round(v * factor * 255)))  # noqa: E731
    return f"#{clamp(r):02x}{clamp(g):02x}{clamp(b):02x}"


def transform_point(
    pt: tuple[float, float, float] | Vector,
    at: tuple[float, float, float] | Vector,
    rot: tuple[float, float, float],
) -> Vector:
    """Apply the same Euler XYZ rotation + translation as g3d.ops.move."""
    m = Euler(tuple(math.radians(a) for a in rot), "XYZ").to_matrix()
    return Vector(at) + m @ Vector(pt)


def role_palette(role: str, dead: bool = False) -> dict[str, str]:
    trim = ROLE_TRIM[role]
    pal = {
        "suit": CREW_SUIT,
        "suit_hi": CREW_SUIT_HI,
        "suit_dk": CREW_SUIT_DK,
        "under": CREW_UNDER,
        "slate": CREW_SLATE,
        "steel": CREW_STEEL,
        "steel_dk": CREW_STEEL_DK,
        "dark": CREW_DARK,
        "gun": CREW_GUN,
        "gun_hi": CREW_GUN_HI,
        "helmet": CREW_HELMET,
        "helmet_dk": CREW_HELMET_DK,
        "trim": trim,
        "trim_dk": scale_hex(trim, 0.68),
        "visor": CREW_VISOR_OFF if dead else CREW_VISOR,
        "copper": CREW_COPPER,
    }
    if not dead:
        return pal
    return {
        k: (CREW_VISOR_OFF if k == "visor" else scale_hex(v, 0.70))
        for k, v in pal.items()
    }


def glow_material(name: str, color: str, strength: float = 0.90) -> bpy.types.Material:
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    lin = rgb(color)
    bsdf.inputs["Emission Color"].default_value = lin
    bsdf.inputs["Emission Strength"].default_value = strength
    bsdf.inputs["Roughness"].default_value = 0.22
    return mat


def make_emissive(
    obj: bpy.types.Object,
    mat_name: str,
    color: str,
    strength: float = 0.90,
) -> bpy.types.Object:
    paint(obj, color)
    flat(obj)
    mat = glow_material(mat_name, color, strength=strength)
    me = obj.data
    me.materials.clear()
    me.materials.append(mat)
    for p in me.polygons:
        p.material_index = 0
    return obj


def _dir_rot_deg(vec: Vector) -> tuple[float, float, float]:
    d = vec.normalized()
    quat = Vector((0, 0, 1)).rotation_difference(d)
    e = quat.to_euler("XYZ")
    return (math.degrees(e.x), math.degrees(e.y), math.degrees(e.z))


def limb(
    p0: tuple[float, float, float] | Vector,
    p1: tuple[float, float, float] | Vector,
    r0: float,
    r1: float,
    n: int = 6,
    color: str = CREW_SUIT,
    cap_start: bool = True,
    cap_end: bool = False,
) -> list[bpy.types.Object]:
    """Create a watertight tapered limb segment from p0 to p1 with optional joint caps."""
    a, b = Vector(p0), Vector(p1)
    delta = b - a
    length = delta.length
    if length < 1e-4:
        return []
    parts = [cyl(r0, length, n=n, at=a, rot=_dir_rot_deg(delta), r2=r1, color=color)]
    if cap_start:
        parts.append(ball(r0 * 1.02, at=a, sub=1, color=color))
    if cap_end:
        parts.append(ball(r1 * 1.02, at=b, sub=1, color=color))
    return parts


def make_boot(
    at: tuple[float, float, float] | Vector,
    yaw: float = 0.0,
    pitch: float = 0.0,
    roll: float = 0.0,
    scale: float = 1.0,
    pal: dict[str, str] | None = None,
) -> bpy.types.Object:
    """Sculpted low-poly mag-boot sitting on z = 0 in local space, front toward -Y."""
    p = pal or role_palette("engineer")
    sole = box(
        (0.124 * scale, 0.255 * scale, 0.036 * scale),
        at=(0, -0.045 * scale, 0),
        color=p["dark"],
    )
    upper = prism(
        [
            (-0.068 * scale, 0.032 * scale),
            (0.165 * scale, 0.032 * scale),
            (0.160 * scale, 0.072 * scale),
            (0.074 * scale, 0.122 * scale),
            (-0.054 * scale, 0.124 * scale),
        ],
        depth=0.110 * scale,
        at=(0, 0, 0),
        rot=(0, 0, -90),
        color=p["slate"],
    )
    toe = box(
        (0.104 * scale, 0.082 * scale, 0.048 * scale),
        at=(0, -0.124 * scale, 0.032 * scale),
        color=p["dark"],
    )
    collar = cyl(
        0.060 * scale,
        0.036 * scale,
        n=6,
        at=(0, 0.004 * scale, 0.114 * scale),
        r2=0.056 * scale,
        color=p["trim"],
    )
    boot = join(sole, upper, toe, collar)
    move(boot, at=at, rot=(pitch, roll, yaw))
    return boot


def make_torso(
    pal: dict[str, str],
    width: float = 1.0,
    depth: float = 1.0,
    height: float = 1.0,
    chest_trim: bool = True,
    collar_height: float = 0.055,
) -> list[bpy.types.Object]:
    """Heroic tapered vac-suit torso centred at hip origin z=0..0.58*height."""
    parts = []
    pelvis = prism(
        [
            (-0.068 * width, 0.0),
            (0.068 * width, 0.0),
            (0.145 * width, 0.095 * height),
            (0.145 * width, 0.140 * height),
            (-0.145 * width, 0.140 * height),
            (-0.145 * width, 0.095 * height),
        ],
        depth=0.180 * depth,
        at=(0, 0, 0),
        color=pal["under"],
    )
    parts.append(pelvis)
    for sx in (-1, 1):
        hip_plate = box(
            (0.044 * width, 0.132 * depth, 0.080 * height),
            at=(sx * 0.122 * width, 0.0, 0.022 * height),
            rot=(0, sx * -10, 0),
            color=pal["slate"],
        )
        parts.append(hip_plate)
    belt = box(
        (0.305 * width, 0.205 * depth, 0.062 * height),
        at=(0, 0, 0.11 * height),
        color=pal["dark"],
    )
    buckle = box(
        (0.082 * width, 0.032, 0.052 * height),
        at=(0, -0.105 * depth, 0.115 * height),
        color=pal["steel"],
    )
    parts.extend([belt, buckle])
    waist = cyl(
        0.140 * width,
        0.18 * height,
        n=6,
        at=(0, 0, 0.15 * height),
        r2=0.162 * width,
        color=pal["under"],
    )
    move(waist, scale=(1.0, 0.72 * depth / width, 1.0))
    parts.append(waist)
    chest_w = 0.215 * width
    waist_w = 0.152 * width
    chest = prism(
        [
            (-waist_w, 0.27 * height),
            (waist_w, 0.27 * height),
            (chest_w, 0.51 * height),
            (0.142 * width, 0.575 * height),
            (-0.142 * width, 0.575 * height),
            (-chest_w, 0.51 * height),
        ],
        depth=0.22 * depth,
        at=(0, 0, 0),
        color=pal["suit"],
    )
    bevel(chest, width=0.020, segments=1)
    paint(chest, pal["suit"], vary_amt=0.035, seed=11)
    parts.append(chest)
    plate = box(
        (0.275 * width, 0.070 * depth, 0.205 * height),
        at=(0, -0.092 * depth, 0.325 * height),
        bevel=0.015,
        color=pal["suit_hi"],
    )
    parts.append(plate)
    if chest_trim:
        stripe = box(
            (0.21 * width, 0.036, 0.054 * height),
            at=(0, -0.124 * depth, 0.43 * height),
            color=pal["trim"],
        )
        parts.append(stripe)
    back = box(
        (0.24 * width, 0.065 * depth, 0.23 * height),
        at=(0, 0.092 * depth, 0.31 * height),
        color=pal["slate"],
    )
    parts.append(back)
    collar = cyl(0.092, collar_height, n=6, at=(0, -0.005, 0.56 * height), r2=0.082, color=pal["slate"])
    trim_ring = cyl(0.096, 0.020, n=6, at=(0, -0.005, 0.562 * height), r2=0.092, color=pal["trim"])
    parts.extend([collar, trim_ring])
    return parts


def make_helmet(
    style: str,
    pal: dict[str, str],
    at: tuple[float, float, float] | Vector = (0, 0, 1.54),
    rot: tuple[float, float, float] = (0, 0, 0),
    visor_on: bool = True,
    scale: float = 1.0,
) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    """Sculpted role-distinct low-poly vac-helmet.

    Returns (opaque_parts, visor_glow_parts, trim_glow_parts) in world space.
    """
    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    opaque.append(
        cyl(0.070 * scale, 0.055 * scale, n=6, at=(0, 0, -0.02 * scale), r2=0.066 * scale, color=pal["dark"])
    )

    def _aero_dome(w_scale: float = 0.96, d_scale: float = 1.08, h_scale: float = 1.0) -> bpy.types.Object:
        dome = lathe(
            [
                (0.0, 0.01 * scale),
                (0.092 * scale, 0.025 * scale),
                (0.132 * scale, 0.070 * scale),
                (0.146 * scale, 0.135 * scale),
                (0.144 * scale, 0.195 * scale),
                (0.112 * scale, 0.248 * scale),
                (0.052 * scale, 0.278 * scale),
                (0.0, 0.288 * scale),
            ],
            n=8,
            at=(0, 0, 0),
            rot=(0, 0, 22.5),
            color=pal["helmet"],
        )
        move(dome, at=(0, 0.012 * scale, 0), scale=(w_scale, d_scale, h_scale))
        return dome

    if style == "industrial":
        shell = _aero_dome(w_scale=0.98, d_scale=1.08, h_scale=1.0)
        brow = box(
            (0.245 * scale, 0.125 * scale, 0.044 * scale),
            at=(0, -0.072 * scale, 0.228 * scale),
            rot=(14, 0, 0),
            color=pal["trim"],
        )
        chin = cyl(
            0.136 * scale,
            0.068 * scale,
            n=8,
            at=(0, -0.008 * scale, 0.032 * scale),
            rot=(0, 0, 22.5),
            r2=0.142 * scale,
            color=pal["helmet_dk"],
        )
        move(chin, scale=(0.98, 1.04, 1.0))
        opaque.extend([shell, brow, chin])
        for sx in (-1, 1):
            ear = cyl(
                0.052 * scale,
                0.042 * scale,
                n=6,
                at=(sx * 0.132 * scale, 0.012 * scale, 0.142 * scale),
                rot=(0, sx * 90, 0),
                color=pal["slate"],
            )
            opaque.append(ear)
        visor = cyl(
            0.144 * scale,
            0.088 * scale,
            n=8,
            at=(0, -0.014 * scale, 0.104 * scale),
            rot=(0, 0, 22.5),
            r2=0.140 * scale,
            color=pal["visor"],
        )
        move(visor, scale=(0.94, 1.04, 1.0))
        (visor_glow if visor_on else opaque).append(visor)
        # Prominent salvaged amber ocular rig pod on right brow (-X side)
        pod = cyl(
            0.046 * scale,
            0.082 * scale,
            n=6,
            at=(-0.102 * scale, -0.078 * scale, 0.192 * scale),
            rot=(90, 0, 0),
            color=pal["slate"],
        )
        rim = cyl(
            0.052 * scale,
            0.022 * scale,
            n=6,
            at=(-0.102 * scale, -0.128 * scale, 0.192 * scale),
            rot=(90, 0, 0),
            color=pal["trim"],
        )
        lens = cyl(
            0.034 * scale,
            0.018 * scale,
            n=6,
            at=(-0.102 * scale, -0.142 * scale, 0.192 * scale),
            rot=(90, 0, 0),
            color=pal["trim"] if visor_on else pal["visor"],
        )
        opaque.extend([pod, rim])
        (trim_glow if visor_on else opaque).append(lens)

    elif style == "ballistic":
        shell = _aero_dome(w_scale=1.02, d_scale=1.12, h_scale=1.02)
        crest = prism(
            [(-0.11 * scale, 0.23 * scale), (0.12 * scale, 0.23 * scale), (0.09 * scale, 0.295 * scale), (-0.13 * scale, 0.285 * scale)],
            depth=0.072 * scale,
            at=(0, 0.01 * scale, 0),
            rot=(0, 0, -90),
            color=pal["trim"],
        )
        jaw = cyl(
            0.142 * scale,
            0.085 * scale,
            n=8,
            at=(0, -0.012 * scale, 0.024 * scale),
            rot=(0, 0, 22.5),
            r2=0.146 * scale,
            color=pal["slate"],
        )
        move(jaw, scale=(1.0, 1.06, 1.0))
        opaque.extend([shell, crest, jaw])
        for sx in (-1, 1):
            cheek = box(
                (0.054 * scale, 0.145 * scale, 0.120 * scale),
                at=(sx * 0.118 * scale, -0.042 * scale, 0.068 * scale),
                color=pal["helmet_dk"],
            )
            brow_plate = box(
                (0.125 * scale, 0.062 * scale, 0.046 * scale),
                at=(sx * 0.056 * scale, -0.122 * scale, 0.196 * scale),
                rot=(10, sx * -12, 0),
                color=pal["helmet_dk"],
            )
            opaque.extend([cheek, brow_plate])
        visor = cyl(
            0.148 * scale,
            0.056 * scale,
            n=8,
            at=(0, -0.016 * scale, 0.136 * scale),
            rot=(0, 0, 22.5),
            r2=0.144 * scale,
            color=pal["visor"],
        )
        move(visor, scale=(0.95, 1.05, 1.0))
        (visor_glow if visor_on else opaque).append(visor)

    elif style == "recon":
        # Sleek aero-helmet nestled inside a sculpted tapered vac-hood cowl
        shell = _aero_dome(w_scale=0.86, d_scale=0.96, h_scale=0.96)
        jaw = cyl(
            0.120 * scale,
            0.062 * scale,
            n=8,
            at=(0, -0.012 * scale, 0.024 * scale),
            rot=(0, 0, 22.5),
            r2=0.124 * scale,
            color=pal["slate"],
        )
        cowl = prism(
            [
                (-0.148 * scale, 0.01 * scale),
                (-0.020 * scale, 0.01 * scale),
                (-0.020 * scale, 0.205 * scale),
                (0.145 * scale, 0.212 * scale),
                (0.174 * scale, 0.244 * scale),
                (0.025 * scale, 0.296 * scale),
                (-0.145 * scale, 0.252 * scale),
                (-0.170 * scale, 0.115 * scale),
            ],
            depth=0.280 * scale,
            at=(0, 0.015 * scale, 0),
            rot=(0, 0, -90),
            color=pal["suit_dk"],
        )
        bend(cowl, lambda v: (v.x * (1.0 - max(0.0, -v.y / (0.18 * scale)) * 0.20), v.y, v.z))
        hood_lip = box(
            (0.228 * scale, 0.044 * scale, 0.032 * scale),
            at=(0, -0.142 * scale, 0.222 * scale),
            rot=(16, 0, 0),
            color=pal["trim"],
        )
        opaque.extend([shell, jaw, cowl, hood_lip])
        for sx in (-1, 1):
            cheek_hood = box(
                (0.036 * scale, 0.135 * scale, 0.190 * scale),
                at=(sx * 0.120 * scale, -0.015 * scale, 0.022 * scale),
                rot=(0, sx * -6, sx * -10),
                color=pal["suit_dk"],
            )
            opaque.append(cheek_hood)
        fin = prism(
            [(0, 0.08 * scale), (0.062 * scale, 0.12 * scale), (0.092 * scale, 0.25 * scale), (0.015 * scale, 0.22 * scale)],
            depth=0.028 * scale,
            at=(0.132 * scale, 0.018 * scale, 0),
            color=pal["trim"],
        )
        opaque.append(fin)
        visor = cyl(
            0.128 * scale,
            0.086 * scale,
            n=8,
            at=(0, -0.024 * scale, 0.102 * scale),
            rot=(0, 0, 22.5),
            r2=0.124 * scale,
            color=pal["visor"],
        )
        move(visor, scale=(0.94, 1.00, 1.0))
        (visor_glow if visor_on else opaque).append(visor)

    else:  # "commander"
        shell = _aero_dome(w_scale=0.95, d_scale=1.06, h_scale=1.00)
        crest = prism(
            [(-0.10 * scale, 0.23 * scale), (0.11 * scale, 0.22 * scale), (0.08 * scale, 0.292 * scale), (-0.11 * scale, 0.280 * scale)],
            depth=0.056 * scale,
            at=(0, 0.01 * scale, 0),
            rot=(0, 0, -90),
            color=pal["trim"],
        )
        brow = box(
            (0.215 * scale, 0.055 * scale, 0.034 * scale),
            at=(0, -0.108 * scale, 0.212 * scale),
            rot=(10, 0, 0),
            color=pal["trim"],
        )
        chin = cyl(
            0.132 * scale,
            0.068 * scale,
            n=8,
            at=(0, -0.008 * scale, 0.028 * scale),
            rot=(0, 0, 22.5),
            r2=0.136 * scale,
            color=pal["helmet_dk"],
        )
        move(chin, scale=(0.96, 1.02, 1.0))
        opaque.extend([shell, crest, brow, chin])
        for sx in (-1, 1):
            comm = box(
                (0.038 * scale, 0.088 * scale, 0.092 * scale),
                at=(sx * 0.130 * scale, 0.015 * scale, 0.102 * scale),
                color=pal["slate"],
            )
            opaque.append(comm)
        visor = cyl(
            0.140 * scale,
            0.090 * scale,
            n=8,
            at=(0, -0.012 * scale, 0.106 * scale),
            rot=(0, 0, 22.5),
            r2=0.136 * scale,
            color=pal["visor"],
        )
        move(visor, scale=(0.94, 1.02, 1.0))
        (visor_glow if visor_on else opaque).append(visor)

    for grp in (opaque, visor_glow, trim_glow):
        for o in grp:
            move(o, at=at, rot=rot)
    return opaque, visor_glow, trim_glow


def make_carbine(
    kind: str,
    pal: dict[str, str],
    at: tuple[float, float, float] | Vector,
    rot: tuple[float, float, float],
) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    """Build a crisp low-poly role weapon centred near grip origin (0,0,0), pointing -Y.

    Returns (opaque_parts, visor_glow_parts, trim_glow_parts).
    """
    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    if kind == "arc_cutter":
        body = box((0.074, 0.42, 0.105), at=(0, -0.12, 0.02), color=pal["gun"])
        cell = box((0.084, 0.14, 0.072), at=(0, -0.10, -0.02), color=pal["trim"])
        barrel = cyl(0.026, 0.24, n=6, at=(0, -0.32, 0.085), rot=(90, 0, 0), color=pal["steel"])
        shroud = box((0.080, 0.18, 0.052), at=(0, -0.31, 0.045), color=pal["slate"])
        grip = box((0.046, 0.056, 0.105), at=(0, 0.02, -0.075), rot=(-12, 0, 0), color=pal["dark"])
        stock = box((0.056, 0.16, 0.092), at=(0, 0.14, 0.015), color=pal["slate"])
        tip = box((0.050, 0.078, 0.050), at=(0, -0.52, 0.065), color=pal["trim"])
        opaque.extend([body, cell, barrel, shroud, grip, stock])
        trim_glow.append(tip)

    elif kind == "rail_carbine":
        body = box((0.084, 0.50, 0.120), at=(0, -0.15, 0.02), color=pal["gun"])
        rail_top = box((0.050, 0.42, 0.038), at=(0, -0.46, 0.105), color=pal["steel"])
        rail_bot = box((0.050, 0.38, 0.038), at=(0, -0.44, 0.03), color=pal["steel_dk"])
        mag = box((0.056, 0.10, 0.130), at=(0, -0.18, -0.085), rot=(10, 0, 0), color=pal["trim_dk"])
        grip = box((0.046, 0.058, 0.105), at=(0, 0.02, -0.075), rot=(-12, 0, 0), color=pal["dark"])
        stock = box((0.062, 0.18, 0.105), at=(0, 0.16, 0.01), color=pal["slate"])
        coil = box((0.038, 0.36, 0.034), at=(0, -0.45, 0.07), color=pal["trim"])
        opaque.extend([body, rail_top, rail_bot, mag, grip, stock])
        trim_glow.append(coil)

    elif kind == "recon_carbine":
        body = box((0.056, 0.38, 0.092), at=(0, -0.10, 0.02), color=pal["gun"])
        supp = cyl(0.028, 0.28, n=6, at=(0, -0.28, 0.075), rot=(90, 0, 0), color=pal["dark"])
        optic = box((0.040, 0.10, 0.040), at=(0, -0.10, 0.110), color=pal["slate"])
        grip = box((0.042, 0.050, 0.10), at=(0, 0.02, -0.07), rot=(-14, 0, 0), color=pal["dark"])
        stock = box((0.046, 0.15, 0.072), at=(0, 0.13, 0.02), color=pal["slate"])
        dot = box((0.026, 0.030, 0.026), at=(0, -0.14, 0.125), color=pal["trim"])
        opaque.extend([body, supp, optic, grip, stock])
        trim_glow.append(dot)

    else:  # "compact_carbine"
        body = box((0.060, 0.38, 0.096), at=(0, -0.11, 0.02), color=pal["gun"])
        barrel = cyl(0.020, 0.18, n=6, at=(0, -0.29, 0.075), rot=(90, 0, 0), color=pal["steel"])
        shroud = box((0.056, 0.14, 0.050), at=(0, -0.25, 0.048), color=pal["trim_dk"])
        grip = box((0.042, 0.052, 0.095), at=(0, 0.02, -0.07), rot=(-12, 0, 0), color=pal["dark"])
        stock = box((0.048, 0.14, 0.082), at=(0, 0.12, 0.015), color=pal["slate"])
        sight = box((0.028, 0.045, 0.028), at=(0, -0.12, 0.118), color=pal["visor"])
        opaque.extend([body, barrel, shroud, grip, stock])
        visor_glow.append(sight)

    for grp in (opaque, visor_glow, trim_glow):
        for o in grp:
            move(o, at=at, rot=rot)
    return opaque, visor_glow, trim_glow


def make_canister(
    at: tuple[float, float, float] | Vector,
    rot: tuple[float, float, float],
    body_col: str,
    band_col: str,
    radius: float = 0.038,
    height: float = 0.14,
) -> list[bpy.types.Object]:
    """Low-poly tactical grenade / flashbang / breach canister."""
    c = cyl(radius, height, n=6, at=(0, 0, 0), color=body_col)
    band = cyl(radius * 1.12, height * 0.28, n=6, at=(0, 0, height * 0.42), color=band_col)
    cap = cyl(radius * 0.72, height * 0.16, n=6, at=(0, 0, height), color=CREW_STEEL)
    parts = [c, band, cap]
    for o in parts:
        move(o, at=at, rot=rot)
    return parts


def make_standing_legs(
    pal: dict[str, str],
    hip_z: float = 0.88,
    stance_w: float = 0.160,
    l_fwd: float = 0.075,
    r_fwd: float = -0.055,
    crouch: float = 0.0,
    thick: float = 1.0,
) -> list[bpy.types.Object]:
    """Articulated standing legs grounded cleanly on z = 0."""
    parts = []
    boot_scale = 0.96 + 0.08 * (thick - 1.0)
    for sx, fwd, yaw in ((1, l_fwd, 18.0), (-1, r_fwd, -20.0)):
        foot_at = (sx * stance_w, -fwd, 0.0)
        ankle = Vector((sx * stance_w, -fwd + 0.008, 0.105 * boot_scale))
        knee_y = -fwd * 0.55 - 0.08 * crouch - 0.035
        knee_z = hip_z * (0.52 - 0.05 * crouch)
        knee = Vector((sx * (stance_w * 0.94), knee_y, knee_z))
        hip = Vector((sx * (stance_w * 0.68), 0.01, hip_z))
        parts.append(make_boot(foot_at, yaw=yaw, scale=boot_scale, pal=pal))
        parts.extend(limb(ankle, knee, 0.062 * thick, 0.080 * thick, n=6, color=pal["suit_dk"], cap_start=False, cap_end=True))
        parts.append(
            box(
                (0.098 * thick, 0.068 * thick, 0.102 * thick),
                at=knee + Vector((0, -0.058 * thick, -0.048 * thick)),
                color=pal["slate"],
            )
        )
        parts.extend(limb(knee, hip, 0.082 * thick, 0.098 * thick, n=6, color=pal["under"], cap_start=False, cap_end=False))
        thigh_mid = (knee + hip) * 0.5
        thigh_rot = _dir_rot_deg(hip - knee)
        parts.append(
            cyl(
                0.088 * thick,
                0.20,
                n=6,
                at=thigh_mid + Vector((sx * 0.014 * thick, -0.008, -0.09)),
                rot=thigh_rot,
                r2=0.096 * thick,
                color=pal["suit"],
            )
        )
    return parts


def make_arm_chain(
    shoulder: tuple[float, float, float] | Vector,
    elbow: tuple[float, float, float] | Vector,
    hand: tuple[float, float, float] | Vector,
    pal: dict[str, str],
    thick: float = 1.0,
    gauntlet_col: str | None = None,
) -> list[bpy.types.Object]:
    """Articulated shoulder -> elbow -> hand with bevelled forearm gauntlet."""
    s, e, h = Vector(shoulder), Vector(elbow), Vector(hand)
    parts = []
    parts.extend(limb(s, e, 0.064 * thick, 0.055 * thick, n=6, color=pal["suit"], cap_start=True, cap_end=True))
    parts.extend(limb(e, h, 0.056 * thick, 0.060 * thick, n=6, color=gauntlet_col or pal["slate"], cap_start=False, cap_end=False))
    parts.append(ball(0.052 * thick, at=h, sub=1, scale=(1.0, 1.0, 0.9), color=pal["dark"]))
    return parts


def build_prone_body(
    pal: dict[str, str],
    helmet_style: str,
    weapon_kind: str,
    width: float = 1.0,
    thick: float = 1.0,
    pack_fn: Callable[[dict[str, str]], tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]] | None = None,
    extra_fn: Callable[[dict[str, str], str], tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]] | None = None,
) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    """Build a low-profile horizontal prone stance sighting toward -Y, grounded on z = 0."""
    opaque: list[bpy.types.Object] = []
    visor_glow: list[bpy.types.Object] = []
    trim_glow: list[bpy.types.Object] = []

    t_at = (0.0, 0.34, 0.14)
    t_rot = (76.0, 0.0, 0.0)
    torso = make_torso(pal, width=width, depth=0.95, height=0.96, chest_trim=True)
    for o in torso:
        move(o, at=t_at, rot=t_rot)
    opaque.extend(torso)

    for sx, yaw in ((1, 24.0), (-1, -24.0)):
        hip = transform_point((sx * 0.11 * width, 0.0, 0.04), t_at, t_rot)
        knee = Vector((sx * 0.16, 0.70, 0.10))
        ankle = Vector((sx * 0.18, 1.02, 0.08))
        opaque.extend(limb(hip, knee, 0.088 * thick, 0.072 * thick, n=6, color=pal["under"], cap_start=False, cap_end=True))
        opaque.extend(limb(knee, ankle, 0.070 * thick, 0.056 * thick, n=6, color=pal["suit_dk"], cap_start=False, cap_end=True))
        boot = make_boot((sx * 0.19, 1.06, 0.04), yaw=yaw, pitch=-80.0, roll=sx * 16.0, scale=0.96, pal=pal)
        opaque.append(boot)

    head_at = transform_point((0.0, -0.02, 0.59), t_at, t_rot)
    h_op, h_vg, h_tg = make_helmet(helmet_style, pal, at=head_at, rot=(-6, 0, 0), visor_on=True, scale=1.0)
    opaque.extend(h_op)
    visor_glow.extend(h_vg)
    trim_glow.extend(h_tg)

    sh_r = transform_point((-0.20 * width, 0.0, 0.48), t_at, t_rot)
    sh_l = transform_point((0.20 * width, 0.0, 0.48), t_at, t_rot)
    hand_r = Vector((-0.07, -0.44, 0.18))
    hand_l = Vector((0.06, -0.58, 0.20))
    opaque.extend(make_arm_chain(sh_r, (-0.25 * width, -0.26, 0.07), hand_r, pal, thick=thick))
    opaque.extend(make_arm_chain(sh_l, (0.22 * width, -0.32, 0.07), hand_l, pal, thick=thick))

    w_op, w_vg, w_tg = make_carbine(weapon_kind, pal, at=hand_r + Vector((0.01, -0.04, 0.01)), rot=(0, 8, 14))
    opaque.extend(w_op)
    visor_glow.extend(w_vg)
    trim_glow.extend(w_tg)

    if pack_fn:
        p_op, p_vg, p_tg = pack_fn(pal)
        for grp in (p_op, p_vg, p_tg):
            for o in grp:
                move(o, at=t_at, rot=t_rot)
        opaque.extend(p_op)
        visor_glow.extend(p_vg)
        trim_glow.extend(p_tg)

    if extra_fn:
        e_op, e_vg, e_tg = extra_fn(pal, "prone")
        opaque.extend(e_op)
        visor_glow.extend(e_vg)
        trim_glow.extend(e_tg)

    return opaque, visor_glow, trim_glow


def build_dead_body(
    pal: dict[str, str],
    helmet_style: str,
    weapon_kind: str,
    width: float = 1.0,
    thick: float = 1.0,
    pack_fn: Callable[[dict[str, str]], tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]] | None = None,
    extra_fn: Callable[[dict[str, str], str], tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]] | None = None,
) -> tuple[list[bpy.types.Object], list[bpy.types.Object], list[bpy.types.Object]]:
    """Build a natural slumped fallen pose on the floor with visor switched off."""
    opaque: list[bpy.types.Object] = []

    t_at = (0.04, 0.22, 0.14)
    t_rot = (-86.0, 18.0, 168.0)
    torso = make_torso(pal, width=width, depth=0.95, height=0.96, chest_trim=True)
    for o in torso:
        move(o, at=t_at, rot=t_rot)
    opaque.extend(torso)

    # Under Z=168 deg, local -X maps to world +X (left leg on screen), local +X maps to world -X
    l_hip = transform_point((-0.11 * width, 0.0, 0.04), t_at, t_rot)
    r_hip = transform_point((0.11 * width, 0.0, 0.04), t_at, t_rot)
    l_knee, r_knee = Vector((0.25, 0.56, 0.12)), Vector((-0.14, 0.54, 0.09))
    l_ank, r_ank = Vector((0.20, 0.90, 0.08)), Vector((-0.24, 0.86, 0.08))
    opaque.extend(limb(l_hip, l_knee, 0.086 * thick, 0.070 * thick, n=6, color=pal["under"], cap_start=False, cap_end=True))
    opaque.extend(limb(l_knee, l_ank, 0.068 * thick, 0.055 * thick, n=6, color=pal["suit_dk"], cap_start=False, cap_end=True))
    opaque.extend(limb(r_hip, r_knee, 0.086 * thick, 0.070 * thick, n=6, color=pal["under"], cap_start=False, cap_end=True))
    opaque.extend(limb(r_knee, r_ank, 0.068 * thick, 0.055 * thick, n=6, color=pal["suit_dk"], cap_start=False, cap_end=True))
    opaque.append(make_boot((0.20, 0.93, 0.04), yaw=-28, pitch=-82, roll=35, scale=0.95, pal=pal))
    opaque.append(make_boot((-0.25, 0.89, 0.04), yaw=22, pitch=-84, roll=-42, scale=0.95, pal=pal))

    head_at = transform_point((0.0, -0.02, 0.56), t_at, t_rot)
    h_op, h_vg, h_tg = make_helmet(helmet_style, pal, at=head_at, rot=(-66, 28, 148), visor_on=False, scale=1.0)
    opaque.extend(h_op)
    opaque.extend(h_vg)
    opaque.extend(h_tg)

    sh_l = transform_point((0.18 * width, 0.0, 0.48), t_at, t_rot)
    sh_r = transform_point((-0.18 * width, 0.0, 0.48), t_at, t_rot)
    # Wait: under rot Z=168, local +X (sh_l) maps to -X world! So sh_l goes to the -X arm, sh_r goes to +X arm:
    opaque.extend(make_arm_chain(sh_r, (0.34, -0.10, 0.11), (0.42, 0.08, 0.08), pal, thick=thick))
    opaque.extend(make_arm_chain(sh_l, (-0.32, -0.30, 0.07), (-0.42, -0.48, 0.07), pal, thick=thick))

    w_op, w_vg, w_tg = make_carbine(weapon_kind, pal, at=(-0.44, -0.35, 0.06), rot=(4, 88, 38))
    opaque.extend(w_op)
    opaque.extend(w_vg)
    opaque.extend(w_tg)

    if pack_fn:
        p_op, p_vg, p_tg = pack_fn(pal)
        for grp in (p_op, p_vg, p_tg):
            for o in grp:
                move(o, at=t_at, rot=t_rot)
        opaque.extend(p_op)
        opaque.extend(p_vg)
        opaque.extend(p_tg)

    if extra_fn:
        e_op, e_vg, e_tg = extra_fn(pal, "dead")
        opaque.extend(e_op)
        opaque.extend(e_vg)
        opaque.extend(e_tg)

    return opaque, [], []


def finalize_character(
    name: str,
    opaque: list[bpy.types.Object],
    visor_glow: list[bpy.types.Object],
    trim_glow: list[bpy.types.Object],
    pal: dict[str, str],
) -> list[bpy.types.Object]:
    """Join opaque geometry into Palette mesh and separate emissive meshes by colour."""
    body = join(*opaque, name=f"{name}_body")
    flat(body)
    out = [body]
    if visor_glow:
        vg = join(*visor_glow, name=f"{name}_visor")
        make_emissive(vg, f"Glow_{name}_visor", pal["visor"], strength=0.95)
        out.append(vg)
    if trim_glow:
        tg = join(*trim_glow, name=f"{name}_accent")
        make_emissive(tg, f"Glow_{name}_accent", pal["trim"], strength=0.90)
        out.append(tg)
    return out
