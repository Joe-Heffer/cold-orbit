"""Deterministic procedural PBR texture synthesis for the Kittiwake (Pillow only)."""

from __future__ import annotations

import io
import random
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _encode_jpeg(img: Image.Image, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _encode_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def fbm_noise(w: int, h: int, seed: int, octaves: tuple[tuple[int, float], ...] | None = None) -> Image.Image:
    """Fast seamlessly-tileable multi-octave value noise in mode 'L'."""
    if octaves is None:
        octaves = ((6, 0.44), (12, 0.28), (24, 0.17), (48, 0.11))
    prng = random.Random(seed)
    acc = Image.new("L", (w, h), 0)
    total_w = sum(weight for _, weight in octaves) or 1.0

    for cells, weight in octaves:
        gw = max(2, cells)
        gh = max(2, int(round(cells * (h / w))))
        raw = [prng.randrange(256) for _ in range(gw * gh)]
        pad = 2
        pw, ph = gw + 2 * pad, gh + 2 * pad
        padded = bytearray(pw * ph)
        for py in range(ph):
            sy = (py - pad) % gh
            for px in range(pw):
                sx = (px - pad) % gw
                padded[py * pw + px] = raw[sy * gw + sx]
        grid_img = Image.frombytes("L", (pw, ph), bytes(padded))
        scale_x = w / gw
        scale_y = h / gh
        up_w = int(round(pw * scale_x))
        up_h = int(round(ph * scale_y))
        up = grid_img.resize((up_w, up_h), Image.Resampling.BICUBIC)
        crop_x = int(round(pad * scale_x))
        crop_y = int(round(pad * scale_y))
        layer = up.crop((crop_x, crop_y, crop_x + w, crop_y + h))
        if layer.size != (w, h):
            layer = layer.resize((w, h), Image.Resampling.BILINEAR)
        frac = weight / total_w
        layer = layer.point(lambda v, f=frac: int(v * f))
        acc = ImageChops.add(acc, layer)
    return acc


def height_to_normal(height: Image.Image, strength: float = 2.0) -> Image.Image:
    """Convert an 'L' heightmap into an OpenGL/glTF tangent-space normal map."""
    w, h = height.size
    padded = Image.new("L", (w + 2, h + 2))
    padded.paste(height, (1, 1))
    padded.paste(height.crop((w - 1, 0, w, h)), (0, 1))
    padded.paste(height.crop((0, 0, 1, h)), (w + 1, 1))
    padded.paste(height.crop((0, h - 1, w, h)), (1, 0))
    padded.paste(height.crop((0, 0, w, 1)), (1, h + 1))

    scale = max(0.25, 8.0 / strength)
    sobel_x = ImageFilter.Kernel((3, 3), (1, 0, -1, 2, 0, -2, 1, 0, -1), scale=scale, offset=128)
    sobel_y = ImageFilter.Kernel((3, 3), (1, 2, 1, 0, 0, 0, -1, -2, -1), scale=scale, offset=128)
    nx_img = padded.filter(sobel_x).crop((1, 1, w + 1, h + 1))
    ny_img = padded.filter(sobel_y).crop((1, 1, w + 1, h + 1))
    dx_abs = nx_img.point(lambda v: abs(v - 128))
    dy_abs = ny_img.point(lambda v: abs(v - 128))
    slope = ImageChops.add(dx_abs, dy_abs)
    nz_img = slope.point(lambda s: max(150, 255 - (s * s) // 180))
    return Image.merge("RGB", (nx_img, ny_img, nz_img))


def pack_orm(ao: Image.Image, rough: Image.Image, metal: Image.Image) -> Image.Image:
    """Pack R=AO, G=Roughness, B=Metallic into one RGB texture."""
    return Image.merge("RGB", (ao.convert("L"), rough.convert("L"), metal.convert("L")))


def _mix_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(a[0] + (b[0] - a[0]) * t))),
        max(0, min(255, int(a[1] + (b[1] - a[1]) * t))),
        max(0, min(255, int(a[2] + (b[2] - a[2]) * t))),
    )


def _panel_rectangles(size: int, rows: int, prng: random.Random) -> list[tuple[int, int, int, int]]:
    """Create varied staggered industrial armour plates tiling seamlessly on a square."""
    rects: list[tuple[int, int, int, int]] = []
    rh = size // rows
    for r in range(rows):
        y0 = r * rh
        y1 = (r + 1) * rh if r < rows - 1 else size
        # Stagger column cuts per row for authentic hull plating
        cols = prng.choice((3, 4, 4, 5))
        x = 0
        for c in range(cols):
            if c == cols - 1:
                nx = size
            else:
                base_w = size // cols
                nx = min(size - 24, x + max(size // 8, base_w + prng.randint(-base_w // 4, base_w // 4)))
            rects.append((x, y0, nx, y1))
            x = nx
    return rects


def _make_panel_set(
    size: int,
    base_rgb: tuple[int, int, int],
    alt_rgb: tuple[int, int, int],
    seed: int,
    rows: int = 4,
    chip_color: tuple[int, int, int] = (108, 114, 124),
    under_color: tuple[int, int, int] = (194, 186, 170),
    rust_streak_prob: float = 0.42,
    frost_prob: float = 0.25,
) -> tuple[Image.Image, Image.Image, Image.Image, Image.Image, Image.Image]:
    """Generate weathered industrial hull plating albedo, height, roughness, metallic, and AO."""
    prng = random.Random(seed)
    noise = fbm_noise(size, size, seed=seed + 101)
    fine = fbm_noise(size, size, seed=seed + 202, octaves=((24, 0.5), (48, 0.5)))

    alb = Image.new("RGB", (size, size), base_rgb)
    hgt = Image.new("L", (size, size), 185)
    rgh = Image.new("L", (size, size), 192)
    mtl = Image.new("L", (size, size), 12)

    da = ImageDraw.Draw(alb)
    dh = ImageDraw.Draw(hgt)
    dr = ImageDraw.Draw(rgh)
    dm = ImageDraw.Draw(mtl)

    seam_w = max(1, size // 380)
    inset = max(7, size // 64)
    riv_r = max(1, size // 512)

    for x0, y0, x1, y1 in _panel_rectangles(size, rows, prng):
        pcol = _mix_rgb(base_rgb, alt_rgb, prng.uniform(0.0, 1.0))
        if prng.random() < 0.20:
            # Patched/replaced hull plate
            pcol = _mix_rgb(pcol, (148, 152, 156), prng.uniform(0.12, 0.28))
        da.rectangle((x0 + seam_w, y0 + seam_w, x1 - seam_w - 1, y1 - seam_w - 1), fill=pcol)
        dh.rectangle((x0 + seam_w, y0 + seam_w, x1 - seam_w - 1, y1 - seam_w - 1), fill=182 + prng.randint(-6, 6))
        dr.rectangle((x0 + seam_w, y0 + seam_w, x1 - seam_w - 1, y1 - seam_w - 1), fill=184 + prng.randint(-14, 16))

        # Subtle highlight bevel along top/left edges & recessed dark seam
        hi_col = _mix_rgb(pcol, (255, 252, 245), 0.14)
        da.line((x0 + seam_w, y0 + seam_w, x1 - seam_w - 1, y0 + seam_w), fill=hi_col, width=1)
        da.line((x0 + seam_w, y0 + seam_w, x0 + seam_w, y1 - seam_w - 1), fill=hi_col, width=1)

        seam_col = _mix_rgb(pcol, (46, 42, 38), 0.62)
        da.rectangle((x0, y0, x1 - 1, y1 - 1), outline=seam_col, width=seam_w)
        dh.rectangle((x0, y0, x1 - 1, y1 - 1), outline=74, width=seam_w)
        dr.rectangle((x0, y0, x1 - 1, y1 - 1), outline=232, width=seam_w)

        # Occasional small inset inspection hatch inside larger panels
        pw, ph = x1 - x0, y1 - y0
        if pw > size // 4 and ph > size // 5 and prng.random() < 0.35:
            hx0 = x0 + pw // 4
            hy0 = y0 + ph // 4
            hx1 = x1 - pw // 4
            hy1 = y1 - ph // 4
            hcol = _mix_rgb(pcol, (132, 134, 136), 0.18)
            da.rectangle((hx0, hy0, hx1, hy1), fill=hcol, outline=seam_col, width=1)
            dh.rectangle((hx0, hy0, hx1, hy1), outline=95, width=1)
            dr.rectangle((hx0, hy0, hx1, hy1), fill=165)

        # Edge-concentrated paint wear & subtle metallic chipping along perimeter seams
        for _ in range(prng.randint(3, 7)):
            edge = prng.randrange(4)
            clen = prng.randint(size // 45, size // 16)
            if edge in (0, 1):
                cx = prng.randint(x0 + inset, max(x0 + inset + 1, x1 - inset))
                cy = (y0 + seam_w) if edge == 0 else (y1 - seam_w - 2)
                cbox = (cx - clen // 2, cy - 1, cx + clen // 2, cy + 2)
            else:
                cy = prng.randint(y0 + inset, max(y0 + inset + 1, y1 - inset))
                cx = (x0 + seam_w) if edge == 2 else (x1 - seam_w - 2)
                cbox = (cx - 1, cy - clen // 2, cx + 2, cy + clen // 2)
            da.rectangle(cbox, fill=under_color if prng.random() < 0.5 else chip_color)
            dm.rectangle(cbox, fill=195)
            dr.rectangle(cbox, fill=92)
            dh.rectangle(cbox, fill=152)

        # Corner rivets
        riv_pts = [
            (x0 + inset, y0 + inset),
            (x1 - inset, y0 + inset),
            (x0 + inset, y1 - inset),
            (x1 - inset, y1 - inset),
        ]
        for rx, ry in riv_pts:
            if rx < x1 and ry < y1:
                da.ellipse((rx - riv_r, ry - riv_r, rx + riv_r, ry + riv_r), fill=(86, 88, 92))
                dh.ellipse((rx - riv_r, ry - riv_r, rx + riv_r, ry + riv_r), fill=224)
                dm.ellipse((rx - riv_r, ry - riv_r, rx + riv_r, ry + riv_r), fill=185)
                dr.ellipse((rx - riv_r, ry - riv_r, rx + riv_r, ry + riv_r), fill=98)

        # Soft grime/rust drip streaks from top panel seam
        if prng.random() < rust_streak_prob:
            for _ in range(prng.randint(1, 3)):
                sx = prng.randint(x0 + inset, max(x0 + inset + 1, x1 - inset))
                slen = prng.randint(ph // 4, int(ph * 0.72))
                sw = max(1, size // 280)
                rust_col = _mix_rgb(pcol, (124, 62, 40), prng.uniform(0.28, 0.52))
                da.line((sx, y0 + seam_w, sx + prng.randint(-2, 2), y0 + slen), fill=rust_col, width=sw)
                dr.line((sx, y0 + seam_w, sx, y0 + slen), fill=224, width=sw)

    # Subtle directional fore-aft micro-scuffs (delicate, not pick-up sticks)
    for _ in range(rows * 8):
        cx = prng.randint(12, size - 12)
        cy = prng.randint(12, size - 12)
        dy = prng.randint(size // 28, size // 10)
        dx = prng.randint(-4, 4)
        col = _mix_rgb(base_rgb, chip_color, 0.55)
        da.line((cx, cy, cx + dx, min(size - 2, cy + dy)), fill=col, width=1)
        dh.line((cx, cy, cx + dx, min(size - 2, cy + dy)), fill=158, width=1)
        dm.line((cx, cy, cx + dx, min(size - 2, cy + dy)), fill=165, width=1)

    # Soft weathered grime & subtle frost patches
    grime_blur = noise.filter(ImageFilter.GaussianBlur(max(2, size // 128)))
    n_mod = grime_blur.point(lambda v: int(224 + (v - 128) * 0.26))
    alb = ImageChops.multiply(alb, Image.merge("RGB", (n_mod, n_mod, n_mod)))

    if frost_prob > 0:
        frost_layer = Image.new("L", (size, size), 0)
        df = ImageDraw.Draw(frost_layer)
        for _ in range(rows * 3):
            if prng.random() < frost_prob:
                fx, fy = prng.randint(0, size), prng.randint(0, size)
                fr = prng.randint(size // 14, size // 7)
                df.ellipse((fx - fr, fy - fr, fx + fr, fy + fr), fill=72)
        frost_layer = frost_layer.filter(ImageFilter.GaussianBlur(size // 32))
        frost_layer = ImageChops.multiply(frost_layer, noise)
        alb = Image.composite(Image.new("RGB", (size, size), (224, 236, 246)), alb, frost_layer.point(lambda v: min(125, v)))

    hgt = ImageChops.add(hgt, fine.point(lambda v: max(0, (v - 128) // 12)))
    ao = ImageChops.multiply(
        hgt.point(lambda v: min(255, max(132, int(122 + v * 0.72)))),
        noise.point(lambda v: min(255, 224 + (v - 128) // 5)),
    )
    return alb, hgt, rgh, mtl, ao


@dataclass
class TextureBundle:
    albedo: bytes
    albedo_mime: str
    orm: bytes | None = None
    normal: bytes | None = None
    emissive: bytes | None = None
    emissive_mime: str = "image/jpeg"


def build_all_textures() -> dict[str, TextureBundle]:
    """Generate all procedural PBR texture sets for the Kittiwake."""
    bundles: dict[str, TextureBundle] = {}

    # 1. HullCream (1024x1024 albedo, 384x384 ORM & normal for compact GLB)
    alb, hgt, rgh, mtl, ao = _make_panel_set(
        1024,
        base_rgb=(218, 209, 190),
        alt_rgb=(194, 185, 166),
        seed=11,
        rows=5,
        chip_color=(112, 118, 128),
        under_color=(168, 158, 144),
        rust_streak_prob=0.45,
        frost_prob=0.28,
    )
    orm_hc = pack_orm(ao, rgh, mtl).resize((384, 384), Image.Resampling.BILINEAR)
    nrm_hc = height_to_normal(hgt, strength=2.2).resize((384, 384), Image.Resampling.BILINEAR)
    bundles["HullCream"] = TextureBundle(
        albedo=_encode_jpeg(alb, 85),
        albedo_mime="image/jpeg",
        orm=_encode_png(orm_hc),
        normal=_encode_png(nrm_hc),
    )

    # 2. HullRed (512x512 albedo, 256x256 ORM & normal)
    alb, hgt, rgh, mtl, ao = _make_panel_set(
        512,
        base_rgb=(164, 66, 52),
        alt_rgb=(138, 52, 40),
        seed=23,
        rows=4,
        chip_color=(120, 126, 136),
        under_color=(210, 200, 182),
        rust_streak_prob=0.30,
        frost_prob=0.22,
    )
    bundles["HullRed"] = TextureBundle(
        albedo=_encode_jpeg(alb, 85),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl).resize((256, 256), Image.Resampling.BILINEAR)),
        normal=_encode_png(height_to_normal(hgt, strength=2.0).resize((256, 256), Image.Resampling.BILINEAR)),
    )

    # 3. BowLivery (1024x512 atlas: left u=[0..0.5] rust-red nose cowl with diagonal cream slashes, right u=[0.5..1.0] brow chevron)
    w, h = 1024, 512
    prng = random.Random(37)
    alb = Image.new("RGB", (w, h), (216, 207, 188))
    hgt = Image.new("L", (w, h), 186)
    rgh = Image.new("L", (w, h), 188)
    mtl = Image.new("L", (w, h), 14)
    da = ImageDraw.Draw(alb)
    dh = ImageDraw.Draw(hgt)
    dr = ImageDraw.Draw(rgh)
    dm = ImageDraw.Draw(mtl)

    # Left half (pontoon top/cheek): v=0..1 aft->bow. Aft 42% cream, forward 58% weathered rust-red cowl with twin diagonal cream slashes
    cowl_y = int(h * 0.42)
    da.rectangle((0, cowl_y, 511, h), fill=(156, 62, 46))
    for y_off in (228, 308):
        da.polygon([(0, y_off - 42), (511, y_off + 62), (511, y_off + 96), (0, y_off - 8)], fill=(216, 207, 188))
    # Subtle weathered chipping along the rust-red cowl and cream stripes
    for _ in range(42):
        cx = prng.randint(10, 500)
        cy = prng.randint(80, h - 10)
        cw = prng.randint(6, 24)
        ch = prng.randint(2, 7)
        da.rectangle((cx, cy, cx + cw, cy + ch), fill=prng.choice([(208, 198, 180), (118, 124, 136)]))
        dm.rectangle((cx, cy, cx + cw, cy + ch), fill=150)

    # Right half (bow brow plate, u=512..1023): cream base + wide weathered dark grey central chevron
    da.rectangle((512, 0, 1023, h - 1), fill=(216, 207, 188))
    cx = 768
    chev = [(cx - 150, 145), (cx, 295), (cx + 150, 145), (cx + 150, 225), (cx, 375), (cx - 150, 225)]
    da.polygon(chev, fill=(104, 102, 100))
    da.polygon([(512, 70), (595, 70), (595, 195), (512, 155)], fill=(156, 62, 48))
    da.polygon([(941, 70), (1023, 70), (1023, 155), (941, 195)], fill=(156, 62, 48))

    for sx in (0, 256, 512, 768):
        da.line((sx, 0, sx, h), fill=(58, 52, 48), width=2)
        dh.line((sx, 0, sx, h), fill=72, width=2)
    for sy in (128, 256, 384):
        da.line((0, sy, w, sy), fill=(58, 52, 48), width=2)
        dh.line((0, sy, w, sy), fill=72, width=2)

    for _ in range(48):
        x = prng.randint(12, w - 12)
        y0 = prng.randint(80, h - 50)
        y1 = min(h - 4, y0 + prng.randint(25, 105))
        dx = prng.randint(-5, 5)
        col = (224, 220, 212) if prng.random() < 0.45 else (122, 128, 138)
        da.line((x, y0, x + dx, y1), fill=col, width=prng.randint(1, 2))
        dh.line((x, y0, x + dx, y1), fill=152, width=1)
        dm.line((x, y0, x + dx, y1), fill=185, width=1)
        dr.line((x, y0, x + dx, y1), fill=98, width=1)

    b_noise = fbm_noise(w, h, seed=41)
    frost_grad = Image.new("L", (w, h), 0)
    dg = ImageDraw.Draw(frost_grad)
    for yy in range(int(h * 0.74), h):
        t = max(0.0, (yy - h * 0.74) / (h * 0.26))
        dg.line((0, yy, w, yy), fill=int(255 * (t ** 1.35)))
    frost_mask = ImageChops.multiply(frost_grad, b_noise.point(lambda v: min(255, int(v * 1.5))))
    alb = Image.composite(Image.new("RGB", (w, h), (225, 238, 248)), alb, frost_mask.point(lambda v: min(210, v)))
    rgh = Image.composite(Image.new("L", (w, h), 96), rgh, frost_mask)

    n_mod = b_noise.point(lambda v: int(224 + (v - 128) * 0.25))
    alb = ImageChops.multiply(alb, Image.merge("RGB", (n_mod, n_mod, n_mod)))
    ao = hgt.point(lambda v: min(255, max(125, int(120 + v * 0.72))))
    bundles["BowLivery"] = TextureBundle(
        albedo=_encode_jpeg(alb, 85),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl).resize((384, 192), Image.Resampling.BILINEAR)),
        normal=_encode_png(height_to_normal(hgt, strength=2.2).resize((384, 192), Image.Resampling.BILINEAR)),
    )

    # 4. DarkMetal (512x512 albedo, 256x256 ORM & normal) - machined gunmetal steel
    alb, hgt, rgh, mtl, ao = _make_panel_set(
        512,
        base_rgb=(102, 110, 122),
        alt_rgb=(82, 89, 100),
        seed=53,
        rows=4,
        chip_color=(155, 164, 178),
        under_color=(118, 126, 138),
        rust_streak_prob=0.14,
        frost_prob=0.12,
    )
    mtl = mtl.point(lambda v: max(165, min(205, 165 + v // 6)))
    rgh = rgh.point(lambda v: max(82, min(145, int(v * 0.62))))
    bundles["DarkMetal"] = TextureBundle(
        albedo=_encode_jpeg(alb, 85),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl).resize((256, 256), Image.Resampling.BILINEAR)),
        normal=_encode_png(height_to_normal(hgt, strength=2.0).resize((256, 256), Image.Resampling.BILINEAR)),
    )

    # 5. CopperPipes (256x256)
    sz = 256
    c_noise = fbm_noise(sz, sz, seed=67)
    alb = Image.new("RGB", (sz, sz), (186, 114, 68))
    hgt = Image.new("L", (sz, sz), 160)
    rgh = Image.new("L", (sz, sz), 90)
    mtl = Image.new("L", (sz, sz), 226)
    dc, dh_c = ImageDraw.Draw(alb), ImageDraw.Draw(hgt)
    for y in range(0, sz, 32):
        dc.line((0, y, sz, y), fill=(95, 58, 38), width=3)
        dh_c.line((0, y, sz, y), fill=85, width=3)
        dc.line((0, y + 4, sz, y + 4), fill=(214, 142, 92), width=2)
        dh_c.line((0, y + 4, sz, y + 4), fill=215, width=2)
    alb = ImageChops.multiply(alb, Image.merge("RGB", (c_noise.point(lambda v: 215 + (v - 128) // 4),) * 3))
    ao = hgt.point(lambda v: min(255, 130 + v // 2))
    bundles["CopperPipes"] = TextureBundle(
        albedo=_encode_jpeg(alb, 86),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl)),
        normal=_encode_png(height_to_normal(hgt, strength=2.0)),
    )

    # 6. RadiatorLouvers (512x512)
    sz = 512
    alb = Image.new("RGB", (sz, sz), (24, 28, 34))
    hgt = Image.new("L", (sz, sz), 40)
    rgh = Image.new("L", (sz, sz), 160)
    mtl = Image.new("L", (sz, sz), 120)
    emi = Image.new("RGB", (sz, sz), (0, 0, 0))
    da, dh_r, dr_r, dm_r, de_r = (
        ImageDraw.Draw(alb),
        ImageDraw.Draw(hgt),
        ImageDraw.Draw(rgh),
        ImageDraw.Draw(mtl),
        ImageDraw.Draw(emi),
    )
    pitch = 16
    for y in range(0, sz, pitch):
        da.rectangle((0, y, sz, y + 5), fill=(16, 18, 22))
        dh_r.rectangle((0, y, sz, y + 5), fill=28)
        de_r.rectangle((0, y + 1, sz, y + 4), fill=(68, 24, 7))
        da.rectangle((0, y + 6, sz, y + pitch - 2), fill=(58, 65, 75))
        da.line((0, y + 6, sz, y + 6), fill=(90, 99, 112), width=2)
        dh_r.rectangle((0, y + 6, sz, y + pitch - 2), fill=210)
        dr_r.rectangle((0, y + 6, sz, y + pitch - 2), fill=95)
        dm_r.rectangle((0, y + 6, sz, y + pitch - 2), fill=185)
    for x in (128, 256, 384):
        da.rectangle((x - 5, 0, x + 5, sz), fill=(70, 76, 86))
        dh_r.rectangle((x - 5, 0, x + 5, sz), fill=235)
        de_r.rectangle((x - 5, 0, x + 5, sz), fill=(0, 0, 0))
    ao = hgt.point(lambda v: min(255, 85 + (v * 2) // 3))
    bundles["RadiatorLouvers"] = TextureBundle(
        albedo=_encode_jpeg(alb, 88),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl)),
        normal=_encode_png(height_to_normal(hgt, strength=2.8)),
        emissive=_encode_jpeg(emi, 85),
    )

    # 7. PropellantTank (512x512, UV wrap: u=circumference, v=length)
    sz = 512
    t_noise = fbm_noise(sz, sz, seed=83)
    alb = Image.new("RGB", (sz, sz), (206, 200, 188))
    hgt = Image.new("L", (sz, sz), 180)
    rgh = Image.new("L", (sz, sz), 115)
    mtl = Image.new("L", (sz, sz), 85)
    da, dh_t, dr_t = ImageDraw.Draw(alb), ImageDraw.Draw(hgt), ImageDraw.Draw(rgh)

    da.rectangle((0, 0, sz, 78), fill=(116, 120, 126))
    da.rectangle((0, sz - 78, sz, sz), fill=(116, 120, 126))
    for y0, y1 in ((124, 166), (346, 388)):
        da.rectangle((0, y0, sz, y1), fill=(214, 92, 42))
        da.rectangle((0, y0 - 6, sz, y0 - 1), fill=(46, 48, 52))
        da.rectangle((0, y1 + 1, sz, y1 + 6), fill=(46, 48, 52))
        dr_t.rectangle((0, y0, sz, y1), fill=145)
    for wy in (78, 256, sz - 78):
        da.line((0, wy, sz, wy), fill=(72, 74, 78), width=3)
        dh_t.line((0, wy, sz, wy), fill=228, width=3)
    for sx in (70, 210, 350):
        da.rectangle((sx, 208, sx + 56, 222), fill=(70, 68, 66))
        da.rectangle((sx, 232, sx + 38, 239), fill=(166, 72, 42))
        da.polygon([(sx + 68, 239), (sx + 84, 210), (sx + 100, 239)], fill=(214, 146, 46), outline=(50, 50, 50))
    alb = ImageChops.multiply(alb, Image.merge("RGB", (t_noise.point(lambda v: 224 + (v - 128) // 5),) * 3))
    ao = hgt.point(lambda v: min(255, 130 + v // 2))
    bundles["PropellantTank"] = TextureBundle(
        albedo=_encode_jpeg(alb, 88),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl)),
        normal=_encode_png(height_to_normal(hgt, strength=2.0)),
    )

    # 8. RingIce (512x512 albedo, 256x256 ORM & normal) - smooth glacial crystal facets & fractures
    sz = 512
    n1 = fbm_noise(sz, sz, seed=98, octaves=((5, 0.48), (11, 0.32), (24, 0.20)))
    n2 = fbm_noise(sz, sz, seed=131, octaves=((8, 0.5), (20, 0.3), (40, 0.2)))
    ridge = n2.point(lambda v: max(0, 255 - abs(v - 128) * 3))
    hgt = ImageChops.add(n1.point(lambda v: int(v * 0.72)), ridge.point(lambda v: int(v * 0.28)))

    alb = Image.new("RGB", (sz, sz), (168, 214, 238))
    px_alb = alb.load()
    px_n1 = n1.load()
    px_r = ridge.load()
    assert px_alb is not None and px_n1 is not None and px_r is not None
    for y in range(sz):
        for x in range(sz):
            v_n1 = px_n1[x, y]
            v_r = px_r[x, y]
            t = (v_n1 if isinstance(v_n1, (int, float)) else v_n1[0]) / 255.0
            rt = (v_r if isinstance(v_r, (int, float)) else v_r[0]) / 255.0
            col = _mix_rgb((102, 162, 200), (220, 242, 254), t)
            if rt > 0.72:
                col = _mix_rgb(col, (242, 251, 255), (rt - 0.72) * 2.5)
            elif rt < 0.20:
                col = _mix_rgb(col, (76, 134, 174), 0.35)
            px_alb[x, y] = col

    rgh = ridge.point(lambda v: 36 + (v * 95) // 255)
    mtl = Image.new("L", (sz, sz), 6)
    ao = hgt.point(lambda v: min(255, max(172, 168 + v // 3)))
    bundles["RingIce"] = TextureBundle(
        albedo=_encode_jpeg(alb, 86),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl).resize((256, 256), Image.Resampling.BILINEAR)),
        normal=_encode_png(height_to_normal(hgt, strength=2.6).resize((256, 256), Image.Resampling.BILINEAR)),
    )

    # 9. Frost (256x256 albedo, 128x128 ORM & normal)
    sz = 256
    f_n = fbm_noise(sz, sz, seed=111)
    alb = Image.merge(
        "RGB",
        (
            f_n.point(lambda v: 205 + v // 6),
            f_n.point(lambda v: 222 + v // 8),
            f_n.point(lambda v: 235 + v // 12),
        ),
    )
    rgh = f_n.point(lambda v: 90 + v // 4)
    mtl = Image.new("L", (sz, sz), 10)
    ao = Image.new("L", (sz, sz), 240)
    bundles["Frost"] = TextureBundle(
        albedo=_encode_jpeg(alb, 84),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl).resize((128, 128), Image.Resampling.BILINEAR)),
        normal=_encode_png(height_to_normal(f_n, strength=2.2).resize((128, 128), Image.Resampling.BILINEAR)),
    )

    # 10. BridgeGlass (512x256)
    gw, gh = 512, 256
    alb = Image.new("RGB", (gw, gh), (20, 58, 70))
    da = ImageDraw.Draw(alb)
    # Soft diagonal sheen & frosted edge corners
    da.polygon([(40, 0), (160, 0), (80, gh), (0, gh)], fill=(30, 76, 90))
    da.polygon([(260, 0), (310, 0), (230, gh), (180, gh)], fill=(26, 70, 84))
    da.rectangle((0, 0, gw - 1, gh - 1), outline=(96, 134, 148), width=5)

    emi = Image.new("RGB", (gw, gh), (12, 48, 62))
    de = ImageDraw.Draw(emi)
    for yy in range(gh // 2, gh - 24):
        frac = 1.0 - abs(yy - (gh * 0.72)) / (gh * 0.28)
        c_val = max(0, int(112 * max(0.0, frac)))
        de.line((12, yy, gw - 12, yy), fill=(int(c_val * 0.28), int(c_val * 0.92), c_val))
    for bx in range(44, gw - 44, 48):
        de.rectangle((bx, gh - 74, bx + 20, gh - 58), fill=(72, 224, 245))
        de.rectangle((bx + 24, gh - 66, bx + 30, gh - 60), fill=(245, 165, 64))
    emi = emi.filter(ImageFilter.GaussianBlur(3.0))

    rgh = Image.new("L", (gw, gh), 22)
    mtl = Image.new("L", (gw, gh), 42)
    ao = Image.new("L", (gw, gh), 245)
    bundles["BridgeGlass"] = TextureBundle(
        albedo=_encode_jpeg(alb, 90),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl)),
        emissive=_encode_jpeg(emi, 88),
    )

    # 11. CargoNet (256x256)
    sz = 256
    alb = Image.new("RGB", (sz, sz), (74, 68, 60))
    hgt = Image.new("L", (sz, sz), 128)
    da, dh_n = ImageDraw.Draw(alb), ImageDraw.Draw(hgt)
    for k in range(-sz, sz * 2, 16):
        da.line((k, 0, k + sz, sz), fill=(92, 86, 76), width=5)
        dh_n.line((k, 0, k + sz, sz), fill=215, width=5)
    rgh = Image.new("L", (sz, sz), 210)
    mtl = Image.new("L", (sz, sz), 30)
    ao = Image.new("L", (sz, sz), 220)
    bundles["CargoNet"] = TextureBundle(
        albedo=_encode_jpeg(alb, 85),
        albedo_mime="image/jpeg",
        orm=_encode_png(pack_orm(ao, rgh, mtl)),
        normal=_encode_png(height_to_normal(hgt, strength=2.4)),
    )

    return bundles
