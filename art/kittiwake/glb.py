"""Procedural hard-surface geometry primitives and glTF 2.0 (.glb) writer.

Coordinates follow glTF right-handed Y-up metres:
  +X  starboard/port lateral axis
  +Y  up (dorsal)
  +Z  forward (bow)
  -Z  aft (stern)
"""

from __future__ import annotations

import json
import math
import random
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]
Axis = Literal["x", "y", "z"]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v: Vec3) -> Vec3:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if ln < 1e-12:
        return (0.0, 1.0, 0.0)
    return (v[0] / ln, v[1] / ln, v[2] / ln)


def _rot_vec(v: Vec3, rx_deg: float, ry_deg: float, rz_deg: float) -> Vec3:
    x, y, z = v
    if rx_deg:
        a = math.radians(rx_deg)
        c, s = math.cos(a), math.sin(a)
        y, z = y * c - z * s, y * s + z * c
    if ry_deg:
        a = math.radians(ry_deg)
        c, s = math.cos(a), math.sin(a)
        x, z = x * c + z * s, -x * s + z * c
    if rz_deg:
        a = math.radians(rz_deg)
        c, s = math.cos(a), math.sin(a)
        x, y = x * c - y * s, x * s + y * c
    return (x, y, z)


def _box_uv(pos: Vec3, nrm: Vec3, uv_scale: float) -> Vec2:
    ax, ay, az = abs(nrm[0]), abs(nrm[1]), abs(nrm[2])
    inv = 1.0 / max(1e-4, uv_scale)
    if ay >= ax and ay >= az:
        return (pos[0] * inv, pos[2] * inv)
    if ax >= ay and ax >= az:
        return (pos[2] * inv, pos[1] * inv)
    return (pos[0] * inv, pos[1] * inv)


def _poly_area_2d(pts: list[Vec2]) -> float:
    s = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return 0.5 * s


def _ensure_ccw_2d(pts: list[Vec2]) -> list[Vec2]:
    return list(pts) if _poly_area_2d(pts) >= 0.0 else list(reversed(pts))


def _point_in_tri_2d(p: Vec2, a: Vec2, b: Vec2, c: Vec2) -> bool:
    def sgn(p1: Vec2, p2: Vec2, p3: Vec2) -> float:
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])

    d1 = sgn(p, a, b)
    d2 = sgn(p, b, c)
    d3 = sgn(p, c, a)
    has_neg = (d1 < -1e-9) or (d2 < -1e-9) or (d3 < -1e-9)
    has_pos = (d1 > 1e-9) or (d2 > 1e-9) or (d3 > 1e-9)
    return not (has_neg and has_pos)


def triangulate_2d(pts: list[Vec2]) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulation for simple CCW 2D polygons."""
    n = len(pts)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    ccw = _poly_area_2d(pts) >= 0.0
    rem = list(range(n))
    tris: list[tuple[int, int, int]] = []
    guard = 0
    while len(rem) > 3 and guard < n * n + 10:
        guard += 1
        ear_found = False
        m = len(rem)
        for k in range(m):
            i0 = rem[(k - 1) % m]
            i1 = rem[k]
            i2 = rem[(k + 1) % m]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if (cross <= 1e-10) if ccw else (cross >= -1e-10):
                continue
            inside = False
            for j in rem:
                if j in (i0, i1, i2):
                    continue
                if _point_in_tri_2d(pts[j], a, b, c):
                    inside = True
                    break
            if not inside:
                tris.append((i0, i1, i2) if ccw else (i0, i2, i1))
                rem.pop(k)
                ear_found = True
                break
        if not ear_found:
            break
    if len(rem) == 3:
        i0, i1, i2 = rem
        tris.append((i0, i1, i2) if ccw else (i0, i2, i1))
    return tris


@dataclass
class Geometry:
    """Composable triangle soup with positions, normals, UVs, and linear RGBA tints."""

    positions: list[Vec3] = field(default_factory=list)
    normals: list[Vec3] = field(default_factory=list)
    uvs: list[Vec2] = field(default_factory=list)
    colors: list[tuple[float, float, float, float]] = field(default_factory=list)
    tris: list[tuple[int, int, int]] = field(default_factory=list)

    def copy(self) -> Geometry:
        return Geometry(
            positions=list(self.positions),
            normals=list(self.normals),
            uvs=list(self.uvs),
            colors=list(self.colors),
            tris=list(self.tris),
        )

    def merge(self, other: Geometry) -> Geometry:
        off = len(self.positions)
        self.positions.extend(other.positions)
        self.normals.extend(other.normals)
        self.uvs.extend(other.uvs)
        self.colors.extend(other.colors)
        self.tris.extend((a + off, b + off, c + off) for a, b, c in other.tris)
        return self

    def translate(self, dx: float, dy: float, dz: float) -> Geometry:
        self.positions = [(x + dx, y + dy, z + dz) for x, y, z in self.positions]
        return self

    def scale(self, sx: float, sy: float, sz: float, pivot: Vec3 = (0.0, 0.0, 0.0)) -> Geometry:
        px, py, pz = pivot
        self.positions = [
            (px + (x - px) * sx, py + (y - py) * sy, pz + (z - pz) * sz)
            for x, y, z in self.positions
        ]
        inv_sx = 1.0 / sx if abs(sx) > 1e-8 else 1.0
        inv_sy = 1.0 / sy if abs(sy) > 1e-8 else 1.0
        inv_sz = 1.0 / sz if abs(sz) > 1e-8 else 1.0
        self.normals = [_norm((nx * inv_sx, ny * inv_sy, nz * inv_sz)) for nx, ny, nz in self.normals]
        if sx * sy * sz < 0.0:
            self.tris = [(a, c, b) for a, b, c in self.tris]
        return self

    def rotate_deg(self, rx: float, ry: float, rz: float, pivot: Vec3 = (0.0, 0.0, 0.0)) -> Geometry:
        if not (rx or ry or rz):
            return self
        px, py, pz = pivot
        self.positions = [
            _add((px, py, pz), _rot_vec((x - px, y - py, z - pz), rx, ry, rz))
            for x, y, z in self.positions
        ]
        self.normals = [_norm(_rot_vec(n, rx, ry, rz)) for n in self.normals]
        return self

    def mirror_x(self) -> Geometry:
        """Mirror across X=0 while preserving outward triangle winding."""
        self.positions = [(-x, y, z) for x, y, z in self.positions]
        self.normals = [(-nx, ny, nz) for nx, ny, nz in self.normals]
        self.tris = [(a, c, b) for a, b, c in self.tris]
        return self

    def tint(self, r: float, g: float, b: float, a: float = 1.0) -> Geometry:
        self.colors = [(cr * r, cg * g, cb * b, ca * a) for cr, cg, cb, ca in self.colors]
        return self

    def append_face(
        self,
        pts: list[Vec3],
        nrm: Vec3 | None = None,
        uvs: list[Vec2] | None = None,
        uv_scale: float = 8.0,
        color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
    ) -> None:
        if len(pts) < 3:
            return
        if nrm is None:
            nrm = _norm(_cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0])))
        else:
            nrm = _norm(nrm)
        base = len(self.positions)
        for i, p in enumerate(pts):
            self.positions.append(p)
            self.normals.append(nrm)
            self.uvs.append(uvs[i] if uvs is not None else _box_uv(p, nrm, uv_scale))
            self.colors.append(color)
        for i in range(1, len(pts) - 1):
            self.tris.append((base, base + i, base + i + 1))

    def signed_volume(self) -> float:
        vol = 0.0
        pos = self.positions
        for a, b, c in self.tris:
            vol += _dot(pos[a], _cross(pos[b], pos[c])) / 6.0
        return vol

    def ensure_outward_winding(self) -> Geometry:
        if self.tris and self.signed_volume() < 0.0:
            self.tris = [(a, c, b) for a, b, c in self.tris]
            self.normals = [(-nx, -ny, -nz) for nx, ny, nz in self.normals]
        return self

    def bounds(self) -> tuple[Vec3, Vec3]:
        if not self.positions:
            return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        xs = [p[0] for p in self.positions]
        ys = [p[1] for p in self.positions]
        zs = [p[2] for p in self.positions]
        return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def bevel_box(
    size: Vec3,
    centre: Vec3 = (0.0, 0.0, 0.0),
    bevel: float = 0.14,
    rot: Vec3 = (0.0, 0.0, 0.0),
    uv_scale: float = 8.0,
    face_uv_rects: dict[str, tuple[float, float, float, float]] | None = None,
) -> Geometry:
    """Create a chamfered rectangular solid with split face normals and metric UVs."""
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    b = max(0.0, min(bevel, hx * 0.45, hy * 0.45, hz * 0.45))
    g = Geometry()
    if b < 1e-4:
        # Crisp un-bevelled box
        corners = [
            (-hx, -hy, -hz),
            (hx, -hy, -hz),
            (hx, hy, -hz),
            (-hx, hy, -hz),
            (-hx, -hy, hz),
            (hx, -hy, hz),
            (hx, hy, hz),
            (-hx, hy, hz),
        ]
        faces = [
            ("+x", (1, 5, 6, 2), (1.0, 0.0, 0.0)),
            ("-x", (4, 0, 3, 7), (-1.0, 0.0, 0.0)),
            ("+y", (3, 2, 6, 7), (0.0, 1.0, 0.0)),
            ("-y", (4, 5, 1, 0), (0.0, -1.0, 0.0)),
            ("+z", (4, 7, 6, 5), (0.0, 0.0, 1.0)),
            ("-z", (0, 1, 2, 3), (0.0, 0.0, -1.0)),
        ]
        # Verify face winding: +z: (4,7,6,5) -> (-,-,+),(-,+,+),(+,+,+) -> (0,2h,0)x(2h,0,0) = (0,0,-1)! Wait:
        # Let's check exact CCW order from outside for each face!
        faces = [
            ("+x", (5, 1, 2, 6), (1.0, 0.0, 0.0)),
            ("-x", (0, 4, 7, 3), (-1.0, 0.0, 0.0)),
            ("+y", (7, 6, 2, 3), (0.0, 1.0, 0.0)),
            ("-y", (0, 1, 5, 4), (0.0, -1.0, 0.0)),
            ("+z", (4, 5, 6, 7), (0.0, 0.0, 1.0)),
            ("-z", (1, 0, 3, 2), (0.0, 0.0, -1.0)),
        ]
        for fname, idxs, nrm in faces:
            pts = [corners[i] for i in idxs]
            uvs = _rect_face_uvs(fname, face_uv_rects)
            g.append_face(pts, nrm=nrm, uvs=uvs, uv_scale=uv_scale)
    else:
        ix, iy, iz = hx - b, hy - b, hz - b
        # 24 vertices: 4 corners per main face
        px = [(hx, -iy, iz), (hx, -iy, -iz), (hx, iy, -iz), (hx, iy, iz)]
        nx = [(-hx, -iy, -iz), (-hx, -iy, iz), (-hx, iy, iz), (-hx, iy, -iz)]
        py = [(-ix, hy, iz), (ix, hy, iz), (ix, hy, -iz), (-ix, hy, -iz)]
        ny = [(-ix, -hy, -iz), (ix, -hy, -iz), (ix, -hy, iz), (-ix, -hy, iz)]
        pz = [(-ix, -iy, hz), (ix, -iy, hz), (ix, iy, hz), (-ix, iy, hz)]
        nz = [(ix, -iy, -hz), (-ix, -iy, -hz), (-ix, iy, -hz), (ix, iy, -hz)]

        main_faces = [
            ("+x", px, (1.0, 0.0, 0.0)),
            ("-x", nx, (-1.0, 0.0, 0.0)),
            ("+y", py, (0.0, 1.0, 0.0)),
            ("-y", ny, (0.0, -1.0, 0.0)),
            ("+z", pz, (0.0, 0.0, 1.0)),
            ("-z", nz, (0.0, 0.0, -1.0)),
        ]
        for fname, fpts, nrm in main_faces:
            g.append_face(fpts, nrm=nrm, uvs=_rect_face_uvs(fname, face_uv_rects), uv_scale=uv_scale)

        # 12 edge bevel quads (CCW from outside)
        edges = [
            # Top 4 edges (+y)
            [pz[3], pz[2], py[1], py[0]],
            [px[3], px[2], py[2], py[1]],
            [nz[3], nz[2], py[3], py[2]],
            [nx[3], nx[2], py[0], py[3]],
            # Bottom 4 edges (-y)
            [ny[3], ny[2], pz[1], pz[0]],
            [ny[2], ny[1], px[1], px[0]],
            [ny[1], ny[0], nz[1], nz[0]],
            [ny[0], ny[3], nx[1], nx[0]],
            # Vertical 4 edges
            [pz[1], px[0], px[3], pz[2]],
            [px[1], nz[0], nz[3], px[2]],
            [nz[1], nx[0], nx[3], nz[2]],
            [nx[1], pz[0], pz[3], nx[2]],
        ]
        for q in edges:
            g.append_face(q, uv_scale=uv_scale)

        # 8 corner bevel triangles (CCW from outside)
        corners_t = [
            [pz[2], px[3], py[1]],
            [px[2], nz[3], py[2]],
            [nz[2], nx[3], py[3]],
            [nx[2], pz[3], py[0]],
            [pz[1], ny[2], px[0]],
            [px[1], ny[1], nz[0]],
            [nz[1], ny[0], nx[0]],
            [nx[1], ny[3], pz[0]],
        ]
        for t in corners_t:
            g.append_face(t, uv_scale=uv_scale)

    g.ensure_outward_winding()
    if rot != (0.0, 0.0, 0.0):
        g.rotate_deg(*rot)
    if centre != (0.0, 0.0, 0.0):
        g.translate(*centre)
    return g


def _rect_face_uvs(fname: str, rects: dict[str, tuple[float, float, float, float]] | None) -> list[Vec2] | None:
    if not rects or fname not in rects:
        return None
    u0, v0, u1, v1 = rects[fname]
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def _map_axis_pt(u: float, v: float, t: float, axis: Axis) -> Vec3:
    # Maintain right-handed (U, V, T) so U x V = +T on every axis.
    if axis == "z":
        return (u, v, t)
    if axis == "x":
        return (t, u, v)
    return (v, t, u)


def _inset_polygon_2d(pts: list[Vec2], dist: float) -> list[Vec2]:
    n = len(pts)
    out: list[Vec2] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        e1 = (p1[0] - p0[0], p1[1] - p0[1])
        e2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*e1) or 1.0
        l2 = math.hypot(*e2) or 1.0
        # Inward normal for CCW 2D polygon: (-ey, ex)
        n1 = (-e1[1] / l1, e1[0] / l1)
        n2 = (-e2[1] / l2, e2[0] / l2)
        bis = (n1[0] + n2[0], n1[1] + n2[1])
        bl = math.hypot(*bis)
        if bl < 1e-6:
            bis = n1
            bl = 1.0
        bis = (bis[0] / bl, bis[1] / bl)
        cos_half = max(0.35, bis[0] * n1[0] + bis[1] * n1[1])
        step = dist / cos_half
        out.append((p1[0] + bis[0] * step, p1[1] + bis[1] * step))
    return out


def extrude_profile(
    pts_2d: list[Vec2],
    t0: float,
    t1: float,
    axis: Axis = "z",
    bevel: float = 0.0,
    uv_scale: float = 8.0,
) -> Geometry:
    """Extrude a 2D polygon along `axis` from t0 to t1, with optional end chamfers."""
    pts = _ensure_ccw_2d(pts_2d)
    if t1 < t0:
        t0, t1 = t1, t0
    b = max(0.0, min(bevel, (t1 - t0) * 0.35))
    g = Geometry()

    if b > 1e-4:
        in_pts = _inset_polygon_2d(pts, b)
        rings = [
            (in_pts, t0),
            (pts, t0 + b),
            (pts, t1 - b),
            (in_pts, t1),
        ]
        cap0_pts = in_pts
        cap1_pts = in_pts
    else:
        rings = [(pts, t0), (pts, t1)]
        cap0_pts = pts
        cap1_pts = pts

    tris_2d = triangulate_2d(cap0_pts)
    n = len(pts)

    # Start cap at t0
    cap0_nrm = _map_axis_pt(0.0, 0.0, -1.0, axis)
    base0 = len(g.positions)
    for u, v in cap0_pts:
        p = _map_axis_pt(u, v, t0, axis)
        g.positions.append(p)
        g.normals.append(cap0_nrm)
        g.uvs.append(_box_uv(p, cap0_nrm, uv_scale))
        g.colors.append((1.0, 1.0, 1.0, 1.0))
    for a, c_i, d_i in tris_2d:
        g.tris.append((base0 + a, base0 + d_i, base0 + c_i))

    # End cap at t1
    cap1_nrm = _map_axis_pt(0.0, 0.0, 1.0, axis)
    base1 = len(g.positions)
    for u, v in cap1_pts:
        p = _map_axis_pt(u, v, t1, axis)
        g.positions.append(p)
        g.normals.append(cap1_nrm)
        g.uvs.append(_box_uv(p, cap1_nrm, uv_scale))
        g.colors.append((1.0, 1.0, 1.0, 1.0))
    for a, c_i, d_i in tris_2d:
        g.tris.append((base1 + a, base1 + c_i, base1 + d_i))

    # Side rings
    for r_i in range(len(rings) - 1):
        r0, z0 = rings[r_i]
        r1, z1 = rings[r_i + 1]
        for i in range(n):
            j = (i + 1) % n
            p00 = _map_axis_pt(r0[i][0], r0[i][1], z0, axis)
            p10 = _map_axis_pt(r0[j][0], r0[j][1], z0, axis)
            p11 = _map_axis_pt(r1[j][0], r1[j][1], z1, axis)
            p01 = _map_axis_pt(r1[i][0], r1[i][1], z1, axis)
            g.append_face([p00, p10, p11, p01], uv_scale=uv_scale)

    return g.ensure_outward_winding()


def tapered_prism(
    pts_a: list[Vec2],
    pts_b: list[Vec2],
    t0: float,
    t1: float,
    axis: Axis = "z",
    cap_a: bool = True,
    cap_b: bool = True,
    uv_scale: float = 8.0,
) -> Geometry:
    """Loft between two matching 2D polygons from t0 to t1 along `axis`."""
    assert len(pts_a) == len(pts_b) and len(pts_a) >= 3
    if _poly_area_2d(pts_a) < 0.0:
        pts_a = list(reversed(pts_a))
        pts_b = list(reversed(pts_b))
    if t1 < t0:
        t0, t1 = t1, t0
        pts_a, pts_b = pts_b, pts_a
    n = len(pts_a)
    g = Geometry()

    if cap_a:
        nrm = _map_axis_pt(0.0, 0.0, -1.0, axis)
        base = len(g.positions)
        for u, v in pts_a:
            p = _map_axis_pt(u, v, t0, axis)
            g.positions.append(p)
            g.normals.append(nrm)
            g.uvs.append(_box_uv(p, nrm, uv_scale))
            g.colors.append((1.0, 1.0, 1.0, 1.0))
        for a, b, c in triangulate_2d(pts_a):
            g.tris.append((base + a, base + c, base + b))

    if cap_b:
        nrm = _map_axis_pt(0.0, 0.0, 1.0, axis)
        base = len(g.positions)
        for u, v in pts_b:
            p = _map_axis_pt(u, v, t1, axis)
            g.positions.append(p)
            g.normals.append(nrm)
            g.uvs.append(_box_uv(p, nrm, uv_scale))
            g.colors.append((1.0, 1.0, 1.0, 1.0))
        for a, b, c in triangulate_2d(pts_b):
            g.tris.append((base + a, base + b, base + c))

    for i in range(n):
        j = (i + 1) % n
        p00 = _map_axis_pt(pts_a[i][0], pts_a[i][1], t0, axis)
        p10 = _map_axis_pt(pts_a[j][0], pts_a[j][1], t0, axis)
        p11 = _map_axis_pt(pts_b[j][0], pts_b[j][1], t1, axis)
        p01 = _map_axis_pt(pts_b[i][0], pts_b[i][1], t1, axis)
        g.append_face([p00, p10, p11, p01], uv_scale=uv_scale)

    return g.ensure_outward_winding()


def lathe(
    profile_rl: list[Vec2],
    segments: int = 20,
    axis: Axis = "z",
    centre: Vec3 = (0.0, 0.0, 0.0),
    smooth: bool = True,
    crease_deg: float = 36.0,
    uv_scale: float | None = 6.0,
) -> Geometry:
    """Revolve a 2D (radius, length) profile around `axis` with automatic crease splitting."""
    if len(profile_rl) < 2:
        return Geometry()
    g = Geometry()
    m = len(profile_rl)

    # Arc lengths for V coordinate
    arc = [0.0]
    for i in range(1, m):
        dr = profile_rl[i][0] - profile_rl[i - 1][0]
        dl = profile_rl[i][1] - profile_rl[i - 1][1]
        arc.append(arc[-1] + math.hypot(dr, dl))
    total_arc = max(1e-4, arc[-1])
    mean_r = max(0.2, sum(r for r, _ in profile_rl) / m)
    u_mult = (2.0 * math.pi * mean_r / uv_scale) if uv_scale else 1.0
    v_mult = (1.0 / uv_scale) if uv_scale else (1.0 / total_arc)

    # Compute 2D outward edge normals in (r, l) plane.
    # Determine overall direction along profile so normals point outward (+r on ascending l)
    seg_nrms: list[Vec2] = []
    for i in range(m - 1):
        dr = profile_rl[i + 1][0] - profile_rl[i][0]
        dl = profile_rl[i + 1][1] - profile_rl[i][1]
        ln = math.hypot(dr, dl)
        if ln < 1e-8:
            seg_nrms.append((1.0, 0.0))
        else:
            # Right-hand perpendicular to (dr, dl): (dl, -dr)
            seg_nrms.append((dl / ln, -dr / ln))

    def ring_point(r: float, l_val: float, ang: float) -> Vec3:
        c, s = math.cos(ang), math.sin(ang)
        return _map_axis_pt(r * c, r * s, l_val, axis)

    def ring_nrm(nr: float, nl: float, ang: float) -> Vec3:
        c, s = math.cos(ang), math.sin(ang)
        return _norm(_map_axis_pt(nr * c, nr * s, nl, axis))

    cos_crease = math.cos(math.radians(crease_deg))

    for i in range(m - 1):
        r0, l0 = profile_rl[i]
        r1, l1 = profile_rl[i + 1]
        if abs(r1 - r0) < 1e-7 and abs(l1 - l0) < 1e-7:
            continue
        sn = seg_nrms[i]
        # Compute start/end 2D normals for this segment (smoothed across gentle bends)
        n0 = sn
        if smooth and i > 0:
            prev_n = seg_nrms[i - 1]
            if prev_n[0] * sn[0] + prev_n[1] * sn[1] >= cos_crease:
                bx, by = prev_n[0] + sn[0], prev_n[1] + sn[1]
                bl = math.hypot(bx, by) or 1.0
                n0 = (bx / bl, by / bl)
        n1 = sn
        if smooth and i < m - 2:
            next_n = seg_nrms[i + 1]
            if next_n[0] * sn[0] + next_n[1] * sn[1] >= cos_crease:
                bx, by = next_n[0] + sn[0], next_n[1] + sn[1]
                bl = math.hypot(bx, by) or 1.0
                n1 = (bx / bl, by / bl)

        v0 = arc[i] * v_mult
        v1 = arc[i + 1] * v_mult
        base = len(g.positions)
        cols = segments + 1
        for r_val, l_val, n2d, v_coord in (
            (r0, l0, n0, v0),
            (r1, l1, n1, v1),
        ):
            for s_idx in range(cols):
                frac = s_idx / segments
                ang = frac * 2.0 * math.pi
                p = ring_point(r_val, l_val, ang)
                n3 = ring_nrm(n2d[0], n2d[1], ang)
                g.positions.append(p)
                g.normals.append(n3)
                g.uvs.append((frac * u_mult, v_coord))
                g.colors.append((1.0, 1.0, 1.0, 1.0))

        for s_idx in range(segments):
            a = base + s_idx
            b = base + s_idx + 1
            c = base + cols + s_idx + 1
            d = base + cols + s_idx
            if r0 > 1e-6:
                g.tris.append((a, b, c))
            if r1 > 1e-6:
                g.tris.append((a, c, d))

    # Only auto-flip if profile forms a closed solid (starts and ends at r=0)
    if profile_rl[0][0] < 1e-5 and profile_rl[-1][0] < 1e-5:
        g.ensure_outward_winding()
    if centre != (0.0, 0.0, 0.0):
        g.translate(*centre)
    return g


def cylinder(
    r: float,
    length: float,
    segments: int = 16,
    axis: Axis = "z",
    centre: Vec3 = (0.0, 0.0, 0.0),
    caps: bool = True,
    bevel: float = 0.0,
    uv_mode: Literal["box", "wrap"] = "box",
    uv_scale: float = 6.0,
    dome_ends: float = 0.0,
) -> Geometry:
    """Cylinder (with optional end bevels or hemispherical domes) along `axis`."""
    hl = length * 0.5
    if dome_ends > 0.0:
        # Cylindrical barrel with smooth rounded dome end caps
        prof: list[Vec2] = []
        steps = 6
        for k in range(steps + 1):
            a = -math.pi * 0.5 + (k / steps) * (math.pi * 0.5)
            prof.append((max(0.0, r * math.cos(a)), -hl + dome_ends * math.sin(a)))
        for k in range(steps + 1):
            a = (k / steps) * (math.pi * 0.5)
            prof.append((max(0.0, r * math.cos(a)), hl + dome_ends * math.sin(a)))
        prof[0] = (0.0, -hl - dome_ends)
        prof[-1] = (0.0, hl + dome_ends)
        return lathe(
            prof,
            segments=segments,
            axis=axis,
            centre=centre,
            smooth=True,
            crease_deg=60.0,
            uv_scale=None if uv_mode == "wrap" else uv_scale,
        )

    b = max(0.0, min(bevel, r * 0.4, hl * 0.4))
    prof = []
    if caps:
        prof.append((0.0, -hl))
    if b > 1e-4:
        prof.extend([(r - b, -hl), (r, -hl + b), (r, hl - b), (r - b, hl)])
    else:
        prof.extend([(r, -hl), (r, hl)])
    if caps:
        prof.append((0.0, hl))
    return lathe(
        prof,
        segments=segments,
        axis=axis,
        centre=centre,
        smooth=True,
        crease_deg=35.0,
        uv_scale=None if uv_mode == "wrap" else uv_scale,
    )


def _fillet_polyline(points: list[Vec3], fillet: float, arc_steps: int = 4) -> list[Vec3]:
    if fillet <= 1e-4 or len(points) < 3:
        return list(points)
    out: list[Vec3] = [points[0]]
    for i in range(1, len(points) - 1):
        p_prev, p_cur, p_next = points[i - 1], points[i], points[i + 1]
        v_in = _sub(p_prev, p_cur)
        v_out = _sub(p_next, p_cur)
        l_in = math.sqrt(_dot(v_in, v_in))
        l_out = math.sqrt(_dot(v_out, v_out))
        if l_in < 1e-5 or l_out < 1e-5:
            out.append(p_cur)
            continue
        d = min(fillet, l_in * 0.42, l_out * 0.42)
        a_pt = _add(p_cur, _mul(v_in, d / l_in))
        b_pt = _add(p_cur, _mul(v_out, d / l_out))
        for k in range(arc_steps + 1):
            t = k / arc_steps
            # Quadratic Bezier corner fillet
            s = 1.0 - t
            pt = (
                s * s * a_pt[0] + 2 * s * t * p_cur[0] + t * t * b_pt[0],
                s * s * a_pt[1] + 2 * s * t * p_cur[1] + t * t * b_pt[1],
                s * s * a_pt[2] + 2 * s * t * p_cur[2] + t * t * b_pt[2],
            )
            out.append(pt)
    out.append(points[-1])
    return out


def swept_pipe(
    points: list[Vec3],
    radius: float,
    segments: int = 10,
    fillet: float = 0.0,
    caps: bool = True,
    uv_scale: float = 5.0,
) -> Geometry:
    """Sweep a circular cross-section along a 3D polyline using parallel transport frames."""
    pts = _fillet_polyline(points, fillet)
    if len(pts) < 2:
        return Geometry()

    tangents: list[Vec3] = []
    for i in range(len(pts)):
        if i == 0:
            t = _norm(_sub(pts[1], pts[0]))
        elif i == len(pts) - 1:
            t = _norm(_sub(pts[-1], pts[-2]))
        else:
            t1 = _norm(_sub(pts[i], pts[i - 1]))
            t2 = _norm(_sub(pts[i + 1], pts[i]))
            t = _norm(_add(t1, t2))
        tangents.append(t)

    # Initial frame
    t0 = tangents[0]
    ref = (0.0, 1.0, 0.0) if abs(t0[1]) < 0.9 else (1.0, 0.0, 0.0)
    b0 = _norm(_cross(t0, ref))
    n0 = _norm(_cross(b0, t0))

    frames: list[tuple[Vec3, Vec3]] = [(n0, b0)]
    prev_t = t0
    prev_n = n0
    for i in range(1, len(pts)):
        cur_t = tangents[i]
        axis_rot = _cross(prev_t, cur_t)
        sin_a = math.sqrt(_dot(axis_rot, axis_rot))
        cos_a = max(-1.0, min(1.0, _dot(prev_t, cur_t)))
        if sin_a > 1e-6:
            k = _mul(axis_rot, 1.0 / sin_a)
            # Rodrigues rotation of prev_n around k
            k_cross_n = _cross(k, prev_n)
            k_dot_n = _dot(k, prev_n)
            new_n = _norm(
                (
                    prev_n[0] * cos_a + k_cross_n[0] * sin_a + k[0] * k_dot_n * (1.0 - cos_a),
                    prev_n[1] * cos_a + k_cross_n[1] * sin_a + k[1] * k_dot_n * (1.0 - cos_a),
                    prev_n[2] * cos_a + k_cross_n[2] * sin_a + k[2] * k_dot_n * (1.0 - cos_a),
                )
            )
        else:
            new_n = prev_n
        new_b = _norm(_cross(cur_t, new_n))
        frames.append((new_n, new_b))
        prev_t, prev_n = cur_t, new_n

    g = Geometry()
    arc_len = 0.0
    cols = segments + 1
    circum = 2.0 * math.pi * radius
    base = len(g.positions)

    for i, (pt, (fn, fb)) in enumerate(zip(pts, frames, strict=True)):
        if i > 0:
            arc_len += math.sqrt(_dot(_sub(pt, pts[i - 1]), _sub(pt, pts[i - 1])))
        v_coord = arc_len / max(1e-4, uv_scale)
        for s_idx in range(cols):
            frac = s_idx / segments
            ang = frac * 2.0 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            nrm = _norm((fn[0] * ca + fb[0] * sa, fn[1] * ca + fb[1] * sa, fn[2] * ca + fb[2] * sa))
            pos = _add(pt, _mul(nrm, radius))
            g.positions.append(pos)
            g.normals.append(nrm)
            g.uvs.append((frac * circum / max(1e-4, uv_scale), v_coord))
            g.colors.append((1.0, 1.0, 1.0, 1.0))

    for i in range(len(pts) - 1):
        r0 = base + i * cols
        r1 = base + (i + 1) * cols
        for s_idx in range(segments):
            a = r0 + s_idx
            b = r0 + s_idx + 1
            c = r1 + s_idx + 1
            d = r1 + s_idx
            g.tris.append((a, b, c))
            g.tris.append((a, c, d))

    if caps:
        # Start cap
        ring0 = [
            _add(
                pts[0],
                _mul(
                    _norm(
                        (
                            frames[0][0][0] * math.cos(s / segments * 2 * math.pi)
                            + frames[0][1][0] * math.sin(s / segments * 2 * math.pi),
                            frames[0][0][1] * math.cos(s / segments * 2 * math.pi)
                            + frames[0][1][1] * math.sin(s / segments * 2 * math.pi),
                            frames[0][0][2] * math.cos(s / segments * 2 * math.pi)
                            + frames[0][1][2] * math.sin(s / segments * 2 * math.pi),
                        )
                    ),
                    radius,
                ),
            )
            for s in range(segments)
        ]
        g.append_face(list(reversed(ring0)), nrm=_mul(tangents[0], -1.0), uv_scale=uv_scale)
        # End cap
        fn_e, fb_e = frames[-1]
        ring_e = [
            _add(
                pts[-1],
                _mul(
                    _norm(
                        (
                            fn_e[0] * math.cos(s / segments * 2 * math.pi)
                            + fb_e[0] * math.sin(s / segments * 2 * math.pi),
                            fn_e[1] * math.cos(s / segments * 2 * math.pi)
                            + fb_e[1] * math.sin(s / segments * 2 * math.pi),
                            fn_e[2] * math.cos(s / segments * 2 * math.pi)
                            + fb_e[2] * math.sin(s / segments * 2 * math.pi),
                        )
                    ),
                    radius,
                ),
            )
            for s in range(segments)
        ]
        g.append_face(ring_e, nrm=tangents[-1], uv_scale=uv_scale)

    return g.ensure_outward_winding()


def faceted_rock(
    centre: Vec3,
    radii: Vec3,
    seed: int,
    subdivisions: int = 2,
    sharpness: float = 0.42,
    uv_scale: float = 5.0,
) -> Geometry:
    """Create a jagged flat-faceted crystalline boulder from a displaced icosahedron."""
    phi = (1.0 + math.sqrt(5.0)) * 0.5
    raw_verts: list[Vec3] = [
        _norm((-1, phi, 0)),
        _norm((1, phi, 0)),
        _norm((-1, -phi, 0)),
        _norm((1, -phi, 0)),
        _norm((0, -1, phi)),
        _norm((0, 1, phi)),
        _norm((0, -1, -phi)),
        _norm((0, 1, -phi)),
        _norm((phi, 0, -1)),
        _norm((phi, 0, 1)),
        _norm((-phi, 0, -1)),
        _norm((-phi, 0, 1)),
    ]
    raw_tris = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]

    for _ in range(subdivisions):
        mid_cache: dict[tuple[int, int], int] = {}
        new_tris: list[tuple[int, int, int]] = []

        def midpoint(a: int, b: int, cache: dict[tuple[int, int], int] = mid_cache) -> int:
            key = (a, b) if a < b else (b, a)
            if key in cache:
                return cache[key]
            va, vb = raw_verts[a], raw_verts[b]
            m = _norm(((va[0] + vb[0]) * 0.5, (va[1] + vb[1]) * 0.5, (va[2] + vb[2]) * 0.5))
            idx = len(raw_verts)
            raw_verts.append(m)
            cache[key] = idx
            return idx

        for a, b, c in raw_tris:
            ab = midpoint(a, b)
            bc = midpoint(b, c)
            ca = midpoint(c, a)
            new_tris.extend([(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)])
        raw_tris = new_tris

    prng = random.Random(seed)
    # Deterministic crystalline fracture planes
    planes = [
        (_norm((prng.uniform(-1, 1), prng.uniform(-1, 1), prng.uniform(-1, 1))), prng.uniform(0.0, 6.28))
        for _ in range(6)
    ]
    disp_verts: list[Vec3] = []
    for vx, vy, vz in raw_verts:
        ridge = 0.0
        for (px, py, pz), ph in planes:
            d = vx * px + vy * py + vz * pz
            ridge += abs(math.sin(d * 3.1 + ph)) - 0.5
        jitter = prng.uniform(-0.18, 0.18)
        scale_f = max(0.55, 1.0 + sharpness * (0.28 * ridge + jitter))
        disp_verts.append(
            (
                centre[0] + vx * radii[0] * scale_f,
                centre[1] + vy * radii[1] * scale_f,
                centre[2] + vz * radii[2] * scale_f,
            )
        )

    g = Geometry()
    for a, b, c in raw_tris:
        pa, pb, pc = disp_verts[a], disp_verts[b], disp_verts[c]
        # Subtle tonal crystal variation per facet (cold white-blue)
        f_tint = 0.90 + 0.14 * prng.random()
        g.append_face([pa, pb, pc], uv_scale=uv_scale, color=(f_tint, f_tint, min(1.0, f_tint * 1.03), 1.0))

    return g.ensure_outward_winding()


@dataclass
class MaterialSpec:
    name: str
    base_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    metallic: float = 0.0
    roughness: float = 0.8
    emissive: tuple[float, float, float] = (0.0, 0.0, 0.0)
    occlusion_strength: float = 0.65
    normal_scale: float = 1.0
    double_sided: bool = False
    base_color_tex: bytes | None = None
    base_color_mime: str = "image/jpeg"
    orm_tex: bytes | None = None
    normal_tex: bytes | None = None
    emissive_tex: bytes | None = None
    emissive_mime: str = "image/jpeg"


class ShipBuilder:
    """Collects sub-assembly meshes per node & material and exports a glTF 2.0 GLB."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Geometry]] = {}
        self.materials: dict[str, MaterialSpec] = {}

    def register_material(self, spec: MaterialSpec) -> None:
        self.materials[spec.name] = spec

    def add(self, node: str, material: str, geom: Geometry) -> None:
        if not geom.tris:
            return
        bucket = self.nodes.setdefault(node, {})
        if material not in bucket:
            bucket[material] = Geometry()
        bucket[material].merge(geom)

    def stats(self) -> tuple[int, int]:
        verts = sum(len(g.positions) for d in self.nodes.values() for g in d.values())
        tris = sum(len(g.tris) for d in self.nodes.values() for g in d.values())
        return verts, tris

    def bounds(self) -> tuple[Vec3, Vec3]:
        mins = [1e9, 1e9, 1e9]
        maxs = [-1e9, -1e9, -1e9]
        for d in self.nodes.values():
            for g in d.values():
                for x, y, z in g.positions:
                    if x < mins[0]:
                        mins[0] = x
                    if y < mins[1]:
                        mins[1] = y
                    if z < mins[2]:
                        mins[2] = z
                    if x > maxs[0]:
                        maxs[0] = x
                    if y > maxs[1]:
                        maxs[1] = y
                    if z > maxs[2]:
                        maxs[2] = z
        return ((mins[0], mins[1], mins[2]), (maxs[0], maxs[1], maxs[2]))

    def translate_all(self, dx: float, dy: float, dz: float) -> None:
        for d in self.nodes.values():
            for g in d.values():
                g.translate(dx, dy, dz)

    def bake_ao_and_weathering(self, skip_materials: set[str] | None = None) -> None:
        """Apply fast spatial crevice occlusion, bow frost tinting, and stern exhaust soot."""
        skip = skip_materials or set()
        for node_name, mat_map in self.nodes.items():
            for mat_name, g in mat_map.items():
                if mat_name in skip:
                    continue
                new_colors: list[tuple[float, float, float, float]] = []
                for (x, y, z), (_nx, ny, nz), (cr, cg, cb, ca) in zip(
                    g.positions, g.normals, g.colors, strict=True
                ):
                    ao = 1.0
                    # Ventral underside occlusion (warm bounce still hits it, crevices stay grounded)
                    if y < -4.2 and ny < -0.25:
                        ao *= 0.84
                    # Inside cargo well cavity (x in [-8.3, 8.3], z in [-8.5, 15.5], y < 0.0)
                    if abs(x) < 8.4 and -8.6 < z < 15.6 and y < 0.4:
                        depth = max(0.0, min(1.0, (0.4 - y) / 3.4))
                        ao *= 1.0 - 0.34 * depth
                        if node_name == "CargoIce":
                            # Deep fissures between boulders
                            ao *= 0.88 + 0.12 * max(0.0, ny)
                    # Inside flank machinery trenches (11.5 < |x| < 14.8, -12.5 < z < 10.5)
                    if 11.4 < abs(x) < 14.9 and -12.8 < z < 11.0 and -6.2 < y < 0.2:
                        recess = max(0.0, min(1.0, (14.6 - abs(x)) / 2.8))
                        ao *= 1.0 - 0.36 * recess
                    # Inside bow scoop cavity (|x| < 6.4, z > 18.0, y < -1.0)
                    if abs(x) < 6.5 and z > 17.5 and y < -0.8:
                        in_depth = max(0.0, min(1.0, (29.5 - z) / 11.5))
                        ao *= 1.0 - 0.34 * (1.0 - in_depth * 0.35)
                    # Under bridge deck overhang & aft catwalk
                    if abs(x) < 7.2 and -24.5 < z < -11.5 and 0.6 < y < 3.4 and ny < 0.2:
                        ao *= 0.78
                    # Inside engine shrouds (z < -30.5)
                    if z < -30.2 and 5.8 < abs(x) < 15.5 and -7.5 < y < 0.5:
                        ao *= 0.72
                    # Slight directional ambient term so downward-facing crevices read clearly
                    ao *= 0.84 + 0.16 * max(-0.4, ny)
                    ao = max(0.45, min(1.0, ao))

                    r_out = cr * ao
                    g_out = cg * ao
                    b_out = cb * ao

                    # Subtle cold frost dusting on forward-most bow faces
                    if z > 25.0 and nz > 0.2 and mat_name not in ("RingIce", "Frost"):
                        frost_mix = min(0.16, (z - 25.0) / 5.0 * 0.14)
                        r_out = r_out * (1.0 - frost_mix) + 0.86 * frost_mix
                        g_out = g_out * (1.0 - frost_mix) + 0.93 * frost_mix
                        b_out = b_out * (1.0 - frost_mix) + 1.0 * frost_mix

                    # Subtle exhaust soot around thruster nozzle surrounds
                    if z < -29.8 and 6.0 < abs(x) < 15.6 and mat_name in ("HullRed", "HullCream", "DarkMetal"):
                        soot = min(0.24, (-29.8 - z) / 3.0 * 0.22)
                        r_out *= 1.0 - soot
                        g_out *= 1.0 - soot
                        b_out *= 1.0 - soot

                    new_colors.append((min(1.0, r_out), min(1.0, g_out), min(1.0, b_out), ca))
                g.colors = new_colors

    def export_glb(self, path: str | Path, root_extras: dict | None = None) -> Path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        bin_chunks: list[bytes] = []
        bin_len = 0
        buffer_views: list[dict] = []
        accessors: list[dict] = []
        images: list[dict] = []
        textures: list[dict] = []
        materials_json: list[dict] = []
        meshes_json: list[dict] = []
        nodes_json: list[dict] = []

        def append_bin(data: bytes, target: int | None = None) -> int:
            nonlocal bin_len
            offset = bin_len
            pad = (-len(data)) & 3
            bin_chunks.append(data + b"\x00" * pad)
            bin_len += len(data) + pad
            bv: dict = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
            if target is not None:
                bv["target"] = target
            idx = len(buffer_views)
            buffer_views.append(bv)
            return idx

        samplers = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]

        def add_image_texture(raw: bytes, mime: str) -> int:
            bv_idx = append_bin(raw)
            img_idx = len(images)
            images.append({"bufferView": bv_idx, "mimeType": mime})
            tex_idx = len(textures)
            textures.append({"sampler": 0, "source": img_idx})
            return tex_idx

        mat_index: dict[str, int] = {}
        for mname, spec in self.materials.items():
            pbr: dict = {
                "baseColorFactor": list(spec.base_color),
                "metallicFactor": spec.metallic,
                "roughnessFactor": spec.roughness,
            }
            if spec.base_color_tex is not None:
                pbr["baseColorTexture"] = {"index": add_image_texture(spec.base_color_tex, spec.base_color_mime)}
            if spec.orm_tex is not None:
                orm_idx = add_image_texture(spec.orm_tex, "image/png")
                pbr["metallicRoughnessTexture"] = {"index": orm_idx}
                pbr["metallicFactor"] = 1.0
                pbr["roughnessFactor"] = 1.0
            mat_dict: dict = {
                "name": mname,
                "pbrMetallicRoughness": pbr,
                "doubleSided": spec.double_sided,
            }
            if spec.orm_tex is not None and spec.occlusion_strength > 0.0:
                mat_dict["occlusionTexture"] = {
                    "index": pbr["metallicRoughnessTexture"]["index"],
                    "strength": spec.occlusion_strength,
                }
            if spec.normal_tex is not None:
                mat_dict["normalTexture"] = {
                    "index": add_image_texture(spec.normal_tex, "image/png"),
                    "scale": spec.normal_scale,
                }
            if spec.emissive != (0.0, 0.0, 0.0):
                mat_dict["emissiveFactor"] = list(spec.emissive)
            if spec.emissive_tex is not None:
                mat_dict["emissiveTexture"] = {"index": add_image_texture(spec.emissive_tex, spec.emissive_mime)}
                if "emissiveFactor" not in mat_dict:
                    mat_dict["emissiveFactor"] = [1.0, 1.0, 1.0]

            mat_index[mname] = len(materials_json)
            materials_json.append(mat_dict)

        # Node 0: root "kittiwake"
        root_node: dict = {"name": "kittiwake", "children": []}
        if root_extras:
            root_node["extras"] = root_extras
        nodes_json.append(root_node)

        for node_name, mat_map in self.nodes.items():
            primitives: list[dict] = []
            for mat_name, geom in mat_map.items():
                if not geom.tris:
                    continue
                n_verts = len(geom.positions)
                lo, hi = geom.bounds()

                pos_bytes = b"".join(struct.pack("<3f", *p) for p in geom.positions)
                nrm_bytes = b"".join(struct.pack("<3f", *n) for n in geom.normals)
                uv_bytes = b"".join(struct.pack("<2f", *uv) for uv in geom.uvs)
                col_bytes = b"".join(
                    struct.pack(
                        "<4B",
                        max(0, min(255, int(round(c[0] * 255)))),
                        max(0, min(255, int(round(c[1] * 255)))),
                        max(0, min(255, int(round(c[2] * 255)))),
                        max(0, min(255, int(round(c[3] * 255)))),
                    )
                    for c in geom.colors
                )

                pos_bv = append_bin(pos_bytes, 34962)
                nrm_bv = append_bin(nrm_bytes, 34962)
                uv_bv = append_bin(uv_bytes, 34962)
                col_bv = append_bin(col_bytes, 34962)

                pos_acc = len(accessors)
                accessors.append(
                    {
                        "bufferView": pos_bv,
                        "componentType": 5126,
                        "count": n_verts,
                        "type": "VEC3",
                        "min": [lo[0], lo[1], lo[2]],
                        "max": [hi[0], hi[1], hi[2]],
                    }
                )
                nrm_acc = len(accessors)
                accessors.append(
                    {
                        "bufferView": nrm_bv,
                        "componentType": 5126,
                        "count": n_verts,
                        "type": "VEC3",
                    }
                )
                uv_acc = len(accessors)
                accessors.append(
                    {
                        "bufferView": uv_bv,
                        "componentType": 5126,
                        "count": n_verts,
                        "type": "VEC2",
                    }
                )
                col_acc = len(accessors)
                accessors.append(
                    {
                        "bufferView": col_bv,
                        "componentType": 5121,
                        "normalized": True,
                        "count": n_verts,
                        "type": "VEC4",
                    }
                )

                n_idx = len(geom.tris) * 3
                if n_verts <= 65535:
                    idx_fmt = "<3H"
                    idx_type = 5123
                else:
                    idx_fmt = "<3I"
                    idx_type = 5125
                idx_bytes = b"".join(struct.pack(idx_fmt, *t) for t in geom.tris)
                idx_bv = append_bin(idx_bytes, 34963)
                idx_acc = len(accessors)
                accessors.append(
                    {
                        "bufferView": idx_bv,
                        "componentType": idx_type,
                        "count": n_idx,
                        "type": "SCALAR",
                    }
                )

                primitives.append(
                    {
                        "attributes": {
                            "POSITION": pos_acc,
                            "NORMAL": nrm_acc,
                            "TEXCOORD_0": uv_acc,
                            "COLOR_0": col_acc,
                        },
                        "indices": idx_acc,
                        "material": mat_index[mat_name],
                    }
                )

            if not primitives:
                continue
            mesh_idx = len(meshes_json)
            meshes_json.append({"name": node_name, "primitives": primitives})
            node_idx = len(nodes_json)
            nodes_json.append({"name": node_name, "mesh": mesh_idx})
            root_node["children"].append(node_idx)

        gltf: dict = {
            "asset": {"version": "2.0", "generator": "Cold Orbit art/kittiwake/build.py"},
            "scene": 0,
            "scenes": [{"name": "Scene", "nodes": [0]}],
            "nodes": nodes_json,
            "meshes": meshes_json,
            "materials": materials_json,
            "samplers": samplers,
            "textures": textures,
            "images": images,
            "accessors": accessors,
            "bufferViews": buffer_views,
            "buffers": [{"byteLength": bin_len}],
        }

        json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        json_pad = (-len(json_bytes)) & 3
        json_chunk = json_bytes + b" " * json_pad
        bin_data = b"".join(bin_chunks)
        total_len = 12 + 8 + len(json_chunk) + 8 + len(bin_data)

        with out_path.open("wb") as f:
            f.write(struct.pack("<4sII", b"glTF", 2, total_len))
            f.write(struct.pack("<I4s", len(json_chunk), b"JSON"))
            f.write(json_chunk)
            f.write(struct.pack("<I4s", len(bin_data), b"BIN\x00"))
            f.write(bin_data)

        return out_path
