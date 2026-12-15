# 漢字の部屋: 相棒（筆をもった子犬 → 龍）と 学年ボス（字を食べる怪物）を
# Blender で組み立て、水墨画ふうの 絵と 動画に して kanji/img/ に 書き出す
#
# つかいかた（Blender を Python から 使う bpy で うごく。GPU は いらない）:
#   python3 -m venv bl && bl/bin/pip install bpy pillow imageio-ffmpeg
#   bl/bin/python tools/make_kanji_characters.py partner 0 1 2 3 4
#   bl/bin/python tools/make_kanji_characters.py boss 1 2 3 4 5 6
#   bl/bin/python tools/make_kanji_characters.py evolve 0 1 2 3      # n → n+1 の 進化の 動画
#
# 絵の しくみ:
#   1. Cycles で 白っぽい 形を 描き、Freestyle で 筆の ような 太さの 変わる 輪郭線を 引く
#   2. PIL で 明るさを 墨の こさ（淡墨・中墨・濃墨）に 分け、にじみと 和紙の ざらつきを たす
#   3. 朱色（しゅいろ）の 部分だけは 色を のこす（首の ひも・筆の 房・ボスの 目 など）
import bpy, bmesh, math, os, sys, random, subprocess, tempfile
from mathutils import Vector, Quaternion, Euler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'kanji', 'img')
SIZE = 512
CAM_ANGLE = 40   # 正面から どれだけ よこに まわって 見るか（度）

# ---------- 色（線形） ----------
def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def hexc(h):
    h = h.lstrip('#')
    return tuple(lin(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (1,)

PAPER = (244, 239, 227)
INK = (28, 26, 24)
VERMILION = (205, 62, 40)

# ---------- シーン ----------
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()
    sc = bpy.context.scene
    r = sc.render
    r.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 24
    sc.cycles.use_denoising = False
    r.film_transparent = True
    r.resolution_x = r.resolution_y = SIZE
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGBA'
    sc.view_settings.view_transform = 'Standard'
    world = bpy.data.worlds.new('w')
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (1, 1, 1, 1)
    bg.inputs['Strength'].default_value = 0.85
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy = 4.5
    sun.data.angle = math.radians(10)
    sun.rotation_euler = Euler((math.radians(40), math.radians(-35), math.radians(-20)))
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    cam.data.type = 'ORTHO'
    sc.collection.objects.link(cam)
    sc.camera = cam
    setup_freestyle(sc)
    return sc

def setup_freestyle(sc):
    r = sc.render
    r.use_freestyle = True
    r.line_thickness_mode = 'RELATIVE'
    vl = sc.view_layers[0]
    vl.use_freestyle = True
    fs = vl.freestyle_settings
    fs.crease_angle = math.radians(120)
    ls = fs.linesets[0] if fs.linesets else fs.linesets.new('ink')
    ls.select_by_visibility = True
    ls.select_silhouette = True
    ls.select_border = True
    ls.select_crease = False
    ls.select_external_contour = True
    st = ls.linestyle
    if st is None:
        st = ls.linestyle = bpy.data.linestyles.new('ink')
    st.color = (0.03, 0.03, 0.03)
    st.thickness = 4.0
    st.caps = 'ROUND'
    # 筆の ように、向きで 太さが かわる
    cal = st.thickness_modifiers.new('cal', 'CALLIGRAPHY')
    cal.orientation = math.radians(50)
    cal.thickness_min = 1.5
    cal.thickness_max = 7.0
    # 線の はじまりと おわりを 細く
    al = st.thickness_modifiers.new('along', 'ALONG_STROKE')
    al.blend = 'MULTIPLY'
    al.mapping = 'CURVE'
    c = al.curve.curves[0]
    c.points[0].location = (0, 0.35)
    c.points[1].location = (1, 0.35)
    c.points.new(0.5, 1.0)
    # 手で 描いた ような ゆらぎ
    st.geometry_modifiers.new('noise', 'PERLIN_NOISE_1D').amplitude = 1.2

def frame(sc, center, size):
    cam = sc.camera
    cam.data.ortho_scale = size
    cam.location = (center[0] + 6 * math.sin(math.radians(CAM_ANGLE)), center[1] - 6 * math.cos(math.radians(CAM_ANGLE)), center[2] + 1.4)
    look_at(cam, Vector(center))

def frame_auto(sc, margin=1.0, pad_bottom=0.0):
    """すべての 形が おさまるように カメラの 向き・大きさを あわせる"""
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for ob in sc.objects:
        if ob.type in ('MESH', 'CURVE'):
            ev = ob.evaluated_get(dg)
            for c in ev.bound_box:
                pts.append(ev.matrix_world @ Vector(c))
    cx = sum(p.x for p in pts) / len(pts); cy = sum(p.y for p in pts) / len(pts); cz = sum(p.z for p in pts) / len(pts)
    frame(sc, (cx, cy, cz), 1)
    bpy.context.view_layer.update()
    inv = sc.camera.matrix_world.inverted()
    loc = [inv @ p for p in pts]
    x0, x1 = min(p.x for p in loc), max(p.x for p in loc)
    y0, y1 = min(p.y for p in loc), max(p.y for p in loc)
    size = max(x1 - x0, y1 - y0) * margin
    cam = sc.camera
    cam.data.ortho_scale = size
    cam.data.shift_x = ((x0 + x1) / 2) / size
    cam.data.shift_y = ((y0 + y1) / 2) / size + pad_bottom

def look_at(ob, target):
    d = target - Vector(ob.location)
    ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()

# ---------- マテリアル ----------
_mats = {}
def mat(name, gray=None, color=None, emit=0.0):
    """gray: 0(黒)〜1(白) の 墨の こさ。color: 朱色など のこしたい 色（hex）"""
    key = (name, gray, color, emit)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes['Principled BSDF']
    c = hexc(color) if color else (lin(gray), lin(gray), lin(gray), 1)
    p.inputs['Base Color'].default_value = c
    p.inputs['Roughness'].default_value = 0.9
    if emit:
        p.inputs['Emission Color'].default_value = c
        p.inputs['Emission Strength'].default_value = emit
    _mats[key] = m
    return m

# ---------- かたち ----------
def link(sc, name, data, material=None):
    ob = bpy.data.objects.new(name, data)
    sc.collection.objects.link(ob)
    if material is not None:
        ob.data.materials.append(material)
    return ob

def sphere_mesh(name, seg=48, ring=24):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=ring, radius=1)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    return me

def ell(sc, name, c, s, m, rot=(0, 0, 0), parent=None):
    ob = link(sc, name, sphere_mesh(name), m)
    ob.location = c
    ob.scale = s
    ob.rotation_euler = Euler([math.radians(a) for a in rot])
    if parent:
        ob.parent = parent
    return ob

def cone(sc, name, base, tip, r, m, r2=0.0, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=r, radius2=r2, depth=1.0)
    for v in bm.verts:
        v.co.z += 0.5
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    ob = link(sc, name, me, m)
    base, tip = Vector(base), Vector(tip)
    d = tip - base
    ob.location = base
    ob.scale = (1, 1, d.length)
    ob.rotation_mode = 'QUATERNION'
    ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    if parent:
        ob.parent = parent
    return ob

def tube(sc, name, pts, radius, m, taper=None, parent=None):
    """pts を とおる 管（しっぽ・龍の からだ）。taper: 先の 太さの 割合"""
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = radius
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new('NURBS')
    sp.points.add(len(pts) - 1)
    n = len(pts)
    for i, (p, q) in enumerate(zip(sp.points, pts)):
        p.co = (q[0], q[1], q[2], 1)
        if taper is not None:
            p.radius = 1 + (taper - 1) * i / (n - 1)
    sp.use_endpoint_u = True
    sp.order_u = 3
    ob = link(sc, name, cu, m)
    if parent:
        ob.parent = parent
    return ob

def brush(sc, name, base, tip, length_tuft, r, parent=None, wood=None):
    """筆: 竹の 柄 ＋ 墨を ふくんだ 穂先 ＋ 朱の 房"""
    base, tip = Vector(base), Vector(tip)
    d = (tip - base).normalized()
    mid = tip - d * length_tuft
    cone(sc, name + '_e', base, mid, r, wood or mat('bamboo', 0.88), r2=r, parent=parent)
    cone(sc, name + '_t', mid, tip, r * 1.5, mat('inktip', 0.08), parent=parent)
    ell(sc, name + '_k', base - d * r * 0.6, (r * 1.2, r * 1.2, r * 1.2), mat('tassel', color='#c8402a'), parent=parent)

# ---------- 墨の 仕上げ ----------
def ink_finish(src, dst, bg=False, ground=True):
    from PIL import Image, ImageFilter, ImageChops
    im = Image.open(src).convert('RGBA')
    w, h = im.size
    r, g, b, a = im.split()
    # 朱色の ところ（赤が つよい）
    red = ImageChops.subtract(r, ImageChops.lighter(g, b)).point(lambda v: 255 if v > 60 else 0).filter(ImageFilter.GaussianBlur(0.6))
    white = Image.new('RGBA', (w, h), (255, 255, 255, 255))
    lum = Image.alpha_composite(white, im).convert('L')   # 透明な ところは 紙の 白として 見る
    # 和紙の ざらつき ＋ にじみの むら
    rnd = random.Random(7)
    noise = Image.effect_noise((w // 4, h // 4), 60).resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(3))
    lum = ImageChops.add(lum, noise.point(lambda v: v - 128 + 128), scale=1.0, offset=-128) if False else Image.blend(lum, noise, 0.12)
    # 明るさを 墨の こさの 段に（にじむように 少しぼかしてから）
    def tone(v):
        if v > 200: return 0          # 紙の白
        if v > 150: return 60         # 淡墨
        if v > 95:  return 130        # 中墨
        if v > 45:  return 190        # 濃いめ
        return 245                    # 濃墨（線）
    ink = lum.filter(ImageFilter.GaussianBlur(0.8)).point(tone)
    ink = ink.filter(ImageFilter.GaussianBlur(0.7))
    # 墨の 色の 層と 朱の 層を かさねる
    base = Image.new('RGBA', (w, h), PAPER + (255,))
    ink_layer = Image.new('RGBA', (w, h), INK + (255,))
    out = Image.composite(ink_layer, base, ink)
    red_layer = Image.new('RGBA', (w, h), VERMILION + (255,))
    out = Image.composite(red_layer, out, red)
    if bg:
        out.putalpha(255)
    else:
        # 足もとに 淡墨の かげ（はけで さっと 塗ったような）
        bbox = a.getbbox()
        if bbox and ground:
            from PIL import ImageDraw
            sh = Image.new('L', (w, h), 0)
            x0, y0, x1, y1 = bbox
            cx, cw = (x0 + x1) / 2, (x1 - x0) * 0.45
            ImageDraw.Draw(sh).ellipse((cx - cw, y1 - 18, cx + cw, y1 + 6), fill=70)
            sh = sh.filter(ImageFilter.GaussianBlur(6))
            shadow = Image.new('RGBA', (w, h), INK + (0,))
            shadow.putalpha(sh)
            a = ImageChops.lighter(a, sh)
            under = Image.new('RGBA', (w, h), (0, 0, 0, 0))
            under.alpha_composite(shadow)
            out.putalpha(a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.8)))
            under.alpha_composite(Image.composite(out, Image.new('RGBA', (w, h), (0, 0, 0, 0)), a.point(lambda v: 255 if v > 80 else 0)))
            under.save(dst, 'WEBP' if dst.endswith('.webp') else 'PNG', quality=90)
            return
        # 形の 外は 透明。ふちは 少し にじませる
        alpha = a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
        out.putalpha(alpha)
    out.save(dst, 'WEBP' if dst.endswith('.webp') else 'PNG', quality=90)

def render_to(sc, dst, bg=False):
    tmp = tempfile.mktemp(suffix='.png')
    sc.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    ink_finish(tmp, dst, bg)
    os.remove(tmp)
    if not bg:
        trim_square(dst)

def trim_square(path, margin=0.05):
    """まわりの 余白を 切り、下 そろえの 正方形に して 大きさを そろえる"""
    from PIL import Image
    im = Image.open(path).convert('RGBA')
    bb = im.getchannel('A').point(lambda v: 255 if v > 20 else 0).getbbox()
    if not bb:
        return
    im = im.crop(bb)
    w, h = im.size
    side = int(max(w, h) * (1 + margin * 2))
    sq = Image.new('RGBA', (side, side), (0, 0, 0, 0))
    sq.alpha_composite(im, ((side - w) // 2, side - h - int(side * margin)))
    sq.resize((SIZE, SIZE), Image.LANCZOS).save(path, 'WEBP' if path.endswith('.webp') else 'PNG', quality=90)


# =========================================================
# 相棒: 筆を もった 子犬（0）→ 若犬（1）→ 筆尾の犬（2）→ 雲をまとう 犬龍（3）→ 龍（4）
# =========================================================
WHITE = lambda: mat('fur', 0.97)
GREY = lambda: mat('fur2', 0.62)
DARK = lambda: mat('dark', 0.06)
RED = lambda: mat('red', color='#c8402a')

def dog_head(sc, c, s, ear='flop', horns=0, mane=False):
    x, y, z = c
    ell(sc, 'head', c, (0.62 * s, 0.58 * s, 0.55 * s), WHITE())
    ell(sc, 'snout', (x, y - 0.5 * s, z - 0.13 * s), (0.3 * s, 0.32 * s, 0.22 * s), WHITE())
    ell(sc, 'nose', (x, y - 0.8 * s, z - 0.05 * s), (0.09 * s, 0.07 * s, 0.07 * s), DARK())
    for sx in (-1, 1):
        ell(sc, 'eye', (x + sx * 0.24 * s, y - 0.47 * s, z + 0.1 * s), (0.08 * s, 0.05 * s, 0.1 * s), DARK())
        ell(sc, 'brow', (x + sx * 0.2 * s, y - 0.47 * s, z + 0.3 * s), (0.055 * s, 0.03 * s, 0.04 * s), DARK())   # 麻呂眉
        if ear == 'flop':
            ell(sc, 'ear', (x + sx * 0.52 * s, y + 0.05 * s, z + 0.05 * s), (0.17 * s, 0.12 * s, 0.38 * s), GREY(), rot=(0, sx * 25, 0))
        else:
            cone(sc, 'ear', (x + sx * 0.36 * s, y, z + 0.35 * s), (x + sx * 0.55 * s, y + 0.05 * s, z + 0.95 * s), 0.17 * s, GREY())
        if horns:
            cone(sc, 'horn', (x + sx * 0.2 * s, y + 0.1 * s, z + 0.45 * s), (x + sx * (0.35 + 0.15 * horns) * s, y + 0.35 * s, z + (0.75 + 0.35 * horns) * s), 0.07 * s, DARK())
    if mane:
        for i in range(7):
            a = math.radians(-90 + i * 30)
            ell(sc, 'mane', (x + math.sin(a) * 0.55 * s, y + 0.35 * s, z + math.cos(a) * 0.5 * s), (0.22 * s, 0.18 * s, 0.3 * s), GREY(), rot=(0, math.degrees(a), 0))

def build_dog(sc, stage):
    s = [1.0, 1.15, 1.25, 1.35, 1.5][stage]
    leg = [0.28, 0.38, 0.42, 0.46, 0.5][stage]
    bz = leg + 0.45 * s
    # 胴
    ell(sc, 'body', (0, 0.35 * s, bz), (0.55 * s, 0.85 * s, 0.5 * s), WHITE(), rot=(8, 0, 0))
    # 脚
    for sx in (-1, 1):
        for sy in (-0.3, 0.95):
            cone(sc, 'leg', (sx * 0.3 * s, sy * s, bz - 0.1), (sx * 0.3 * s, sy * s - 0.05, 0.05), 0.19 * s, WHITE(), r2=0.16 * s)
            ell(sc, 'paw', (sx * 0.3 * s, sy * s - 0.08, 0.07), (0.16 * s, 0.2 * s, 0.09 * s), WHITE())
    # 淡墨の ぶち（水墨画の にじみの ような もよう）
    ell(sc, 'patch', (0.18 * s, 0.55 * s, bz + 0.38 * s), (0.3 * s, 0.45 * s, 0.14 * s), mat('wash', 0.5), rot=(5, 10, 0))
    ell(sc, 'patch2', (-0.25 * s, 0.1 * s, bz + 0.33 * s), (0.2 * s, 0.25 * s, 0.12 * s), mat('wash', 0.5))
    # 頭
    hz = bz + 0.75 * s
    dog_head(sc, (0, -0.55 * s, hz), [1.15, 1.05, 1.0, 1.0, 1.0][stage] * s,
             ear='flop' if stage < 2 else 'up', horns=[0, 0, 1, 2, 3][stage], mane=stage >= 3)
    # 首の 朱の ひも（2段目から 襟まき）
    if stage == 0:
        tube(sc, 'collar', [(math.sin(t) * 0.42 * s, -0.22 * s + math.cos(t) * 0.3 * s, bz + 0.38 * s) for t in [i * math.pi / 6 for i in range(13)]], 0.05 * s, RED())
    else:
        ell(sc, 'scarf', (0, -0.25 * s, bz + 0.4 * s), (0.5 * s, 0.45 * s, 0.14 * s), RED())
        tube(sc, 'scarf_tail', [(0.3 * s, -0.1 * s, bz + 0.38 * s), (0.6 * s, 0.3 * s, bz + 0.3 * s), (0.75 * s, 0.6 * s, bz + 0.45 * s)], 0.07 * s, RED(), taper=0.4)
    # しっぽ（2段目からは 大きな 筆の しっぽ）
    ty = 1.15 * s
    if stage < 2:
        tube(sc, 'tail', [(0, ty, bz + 0.1), (0, ty + 0.3 * s, bz + 0.45 * s), (0, ty + 0.25 * s, bz + 0.8 * s)], 0.1 * s, WHITE(), taper=0.4)
    else:
        k = 1.6 if stage == 4 else 1.0
        tube(sc, 'tail', [(0, ty, bz + 0.1), (0.1, ty + 0.45 * s * k, bz + 0.55 * s), (0.2, ty + 0.4 * s * k, bz + 1.1 * s)], 0.13 * s, WHITE(), taper=1.6)
        cone(sc, 'tail_tip', (0.2, ty + 0.4 * s * k, bz + 1.05 * s), (0.25, ty + 0.25 * s * k, bz + 1.75 * s), 0.24 * s, DARK())
    # 龍（4段目）: 背の ひれ・翼・ひげ・ツメ
    if stage == 4:
        hx, hy = 0, -0.55 * s
        for sx in (-1, 1):
            # 翼: 淡墨の はけの ような 羽を 3まい ずつ
            for k, (ang, ln2) in enumerate([(40, 1.9), (62, 1.6), (84, 1.25)]):
                a = math.radians(ang)
                root = Vector((sx * 0.35 * s, 0.25 * s, bz + 0.45 * s))
                tipp = root + Vector((sx * math.sin(a) * ln2 * s, 0.25 * s * k, math.cos(a) * ln2 * s))
                ell(sc, 'wing', tuple((root + tipp) / 2), (0.16 * s, 0.07 * s, ln2 * 0.55 * s), mat('wing', 0.45 + 0.12 * k), rot=(0, sx * ang, 0))
            # ひげ
            w0 = Vector((hx + sx * 0.2 * s, hy - 0.95 * s, hz - 0.2 * s))
            tube(sc, 'whisker', [tuple(w0), tuple(w0 + Vector((sx * 0.6 * s, -0.2 * s, 0.1 * s))), tuple(w0 + Vector((sx * 1.0 * s, 0.1 * s, -0.4 * s)))], 0.025 * s, DARK(), taper=0.25)
        # 墨の しま（筆で さっと 引いた ような）
        for k in range(5):
            yy = (-0.25 + k * 0.32) * s
            for sx in (-1, 1):
                ell(sc, 'stripe', (sx * 0.42 * s, yy, bz + 0.12 * s), (0.08 * s, 0.07 * s, 0.32 * s), DARK(), rot=(0, sx * 35, 0))
        # 背の ひれ（墨）
        for k in range(6):
            yy = (-0.2 + k * 0.28) * s
            cone(sc, 'fin', (0, yy, bz + 0.42 * s), (0, yy + 0.1 * s, bz + (0.85 - 0.05 * k) * s), 0.1 * s, DARK())
        # あしの ツメ
        for sx2 in (-1, 1):
            for sy in (-0.3, 0.95):
                for c in (-1, 0, 1):
                    cone(sc, 'claw', (sx2 * 0.3 * s + c * 0.07, sy * s - 0.22, 0.06), (sx2 * 0.3 * s + c * 0.1, sy * s - 0.38, 0.02), 0.035 * s, DARK())
        # 朱の 宝珠
        ell(sc, 'pearl', (-1.1 * s, -0.9 * s, hz + 0.6 * s), (0.22 * s, 0.22 * s, 0.22 * s), RED())
    # 雲（3・4段目）: 足もとと 背中に 墨の 雲
    if stage >= 3:
        for i, (cx, cy, cz, r) in enumerate([(-0.6, 0.2, 0.12, 0.35), (0.55, 0.9, 0.1, 0.4), (0.0, 1.4, 0.15, 0.3), (-0.35, -0.6, 0.1, 0.28)]):
            for k in range(3):
                ell(sc, 'cloud', ((cx + k * 0.22) * s, cy * s, cz + 0.05 * k), (r * s, r * 0.8 * s, r * 0.55 * s), mat('cloud', 0.75))
    # 筆（口に よこに くわえる）
    hs = [1.15, 1.05, 1.0, 1.0, 1.0][stage] * s
    my = -0.55 * s - 0.82 * hs          # 口の 前
    mz = hz - 0.3 * hs
    ln = [1.0, 1.2, 1.4, 1.6, 1.9][stage]
    brush(sc, 'brush', (-ln * 0.5, my, mz + 0.05), (ln * 0.55, my, mz - 0.08), 0.3 * ln, 0.055 * ln)
    top = hz + 0.8 * s + (0.5 if stage >= 2 else 0)
    return (0, 0.2 * s, top / 2), max(top + 0.4, 3.0 * s)

def build_dragon(sc):
    """龍: カメラに 向いた 面で S字に うねる 長い からだ。角・ひげ・たてがみ・4本の あし。大筆を もつ"""
    a = math.radians(CAM_ANGLE)
    side = Vector((math.cos(a), math.sin(a), 0))     # カメラから 見た よこ方向
    depth = Vector((-math.sin(a), math.cos(a), 0))   # カメラから 見た おく方向
    P = lambda u, z, d=0.0: tuple(side * u + depth * d + Vector((0, 0, z)))
    pts = []
    for i in range(16):
        t = i / 15
        u = 1.7 * math.sin(t * math.pi * 2.0 + 0.3) * (1 - 0.15 * t)
        pts.append(P(u, 3.0 - 2.7 * t, 0.7 + 0.6 * math.cos(t * math.pi * 2)))
    tube(sc, 'body', pts, 0.6, WHITE(), taper=0.25)
    # 首から 背へ ながれる 墨の たてがみ
    for k in range(5):
        q0 = Vector(pts[k]); q1 = Vector(pts[k + 1])
        tube(sc, 'mane_s', [tuple(q0 + depth * 0.45 + Vector((0, 0, 0.35))), tuple((q0 + q1) / 2 + depth * 0.9 + Vector((0, 0, 0.7))), tuple(q1 + depth * 1.2 + Vector((0, 0, 0.5)))], 0.09, DARK(), taper=0.2)
    # 背の ひれ（墨）
    for i in range(2, 14, 2):
        t = i / 15
        q = Vector(pts[i])
        cone(sc, 'fin', tuple(q + depth * 0.25 + Vector((0, 0, 0.25 * (1 - t)))), tuple(q + depth * 0.5 + Vector((0, 0, 0.7 * (1 - 0.6 * t)))), 0.13 * (1 - t * 0.6), DARK())
    # しっぽの 先は 大きな 筆の 穂
    tip = Vector(pts[-1])
    cone(sc, 'tail_tip', tuple(tip), tuple(tip + side * 0.9 + Vector((0, 0, -0.1))), 0.28, DARK())
    # 頭（犬の 顔の なごり ＋ 長い 鼻先・角・たてがみ）
    h = Vector(pts[0]) + Vector((0, 0, 0.55)) - depth * 0.2
    dog_head(sc, tuple(h), 1.35, ear='up', horns=0, mane=False)
    ell(sc, 'muzzle', tuple(h - depth * 0.95 + Vector((0, 0, -0.22))), (0.42, 0.7, 0.26), WHITE())
    ell(sc, 'nose2', tuple(h - depth * 1.62 + Vector((0, 0, -0.1))), (0.14, 0.09, 0.1), DARK())
    ell(sc, 'mouth', tuple(h - depth * 1.0 + Vector((0, 0, -0.42))), (0.32, 0.55, 0.06), DARK())
    for sx in (-1, 1):
        base = h + side * (sx * 0.25) + Vector((0, 0, 0.5)) + depth * 0.1
        cone(sc, 'antler', tuple(base), tuple(base + side * (sx * 0.5) + Vector((0, 0, 1.0)) + depth * 0.4), 0.08, DARK())
        mid = base + side * (sx * 0.25) + Vector((0, 0, 0.5)) + depth * 0.2
        cone(sc, 'antler2', tuple(mid), tuple(mid + side * (sx * 0.4) + Vector((0, 0, 0.15))), 0.05, DARK())
        w0 = h - depth * 1.1 + side * (sx * 0.25) + Vector((0, 0, -0.2))
        tube(sc, 'whisker', [tuple(w0), tuple(w0 + side * (sx * 0.8) - depth * 0.2), tuple(w0 + side * (sx * 1.5) + Vector((0, 0, -0.6)))], 0.035, DARK(), taper=0.25)
    # 4本の あし（ツメは 墨）
    for k, sx in [(3, -1), (3, 1), (10, -1), (10, 1)]:
        q = Vector(pts[k])
        foot = q + side * (sx * 0.55) - depth * 0.35 + Vector((0, 0, -0.35))
        cone(sc, 'leg', tuple(q), tuple(foot), 0.14, WHITE(), r2=0.1)
        for c in (-1, 0, 1):
            cone(sc, 'claw', tuple(foot), tuple(foot + side * (sx * 0.15) + depth * (c * 0.1) + Vector((0, 0, -0.18))), 0.04, DARK())
    # 前あしで もつ 大筆
    q = Vector(pts[10])
    brush(sc, 'brush', tuple(q - side * 0.3 - depth * 0.6 + Vector((0, 0, 1.3))), tuple(q + side * 0.9 - depth * 0.7 + Vector((0, 0, -0.5))), 0.65, 0.09)
    # 朱の 宝珠
    ell(sc, 'pearl', P(-1.6, 3.4, -0.4), (0.3, 0.3, 0.3), RED())
    # 雲
    for (u, z, r) in [(-1.4, 0.25, 0.5), (1.2, 0.15, 0.55), (0.1, -0.05, 0.45)]:
        for k in range(3):
            ell(sc, 'cloud', P(u + k * 0.35, z + 0.06 * k, 0.4), (r, r * 0.8, r * 0.45), mat('cloud', 0.75))
    return (0, 0, 2.3), 6.6

def build_partner(sc, stage):
    return build_dog(sc, stage)

def do_partner(stages):
    os.makedirs(OUT, exist_ok=True)
    for st in stages:
        sc = reset()
        build_partner(sc, st)
        frame_auto(sc)
        dst = os.path.join(OUT, f'partner-{st}.webp')
        render_to(sc, dst)
        print('wrote', dst)


# =========================================================
# 学年ボス: 字を 食べる 怪物（1〜6年）。state: normal / hurt / down
# =========================================================
BOSS_NAMES = {1: 'すみだま', 2: 'かみくいむし', 3: 'すずりがに', 4: 'まきものへび', 5: 'すみおに', 6: 'やみがらす'}
INKB = lambda: mat('inkbody', 0.33)     # 怪物の からだは 墨っぽく
INKD = lambda: mat('inkdark', 0.12)
TEETH = lambda: mat('teeth', 0.98)

def eyes(sc, c, gap, r, look, squint):
    x, y, z = c
    for sx in (-1, 1):
        ell(sc, 'eyew', (x + sx * gap, y, z), (r, r * 0.6, r * squint), mat('eyew', 0.98))
        if squint > 0.3:
            ell(sc, 'eyer', (x + sx * gap, y - r * 0.5, z), (r * 0.55, r * 0.3, r * 0.55 * squint), RED())
        else:   # つぶった 目は 墨の 線
            ell(sc, 'eyeline', (x + sx * gap, y - r * 0.55, z), (r * 1.05, r * 0.15, r * 0.12), INKD(), rot=(0, sx * 12, 0))

def mouth(sc, c, w, h, teeth=6):
    """大きな 口（字を 食べる）＋ ギザギザの 歯"""
    x, y, z = c
    ell(sc, 'mouth', c, (w, 0.15, h), INKD())
    for i in range(teeth):
        u = -w * 0.8 + i * (1.6 * w / (teeth - 1))
        cone(sc, 'tooth', (x + u, y - 0.12, z + h * 0.75), (x + u, y - 0.16, z + h * 0.2), w / teeth * 0.7, TEETH())
        cone(sc, 'tooth', (x + u + w / teeth * 0.5, y - 0.12, z - h * 0.75), (x + u + w / teeth * 0.5, y - 0.16, z - h * 0.2), w / teeth * 0.6, TEETH())

def build_boss(sc, g, state):
    squint = {'normal': 1.0, 'hurt': 0.45, 'down': 0.1}[state]
    if g == 1:   # すみだま: まるい 墨の かたまり
        ell(sc, 'body', (0, 0, 1.2), (1.3, 1.1, 1.2), INKB())
        for k in range(7):
            a = k / 7 * math.tau
            ell(sc, 'drip', (math.cos(a) * 1.05, math.sin(a) * 0.8, 0.25), (0.28, 0.28, 0.35), INKB())
        eyes(sc, (0, -1.0, 1.6), 0.45, 0.32, 0, squint)
        mouth(sc, (0, -1.02, 0.8), 0.7, 0.32)
        for sx in (-1, 1):
            cone(sc, 'arm', (sx * 1.1, -0.2, 1.1), (sx * 1.8, -0.5, 1.5), 0.15, INKB())
    elif g == 2:  # かみくいむし: 体節の イモムシ
        for k in range(6):
            ell(sc, 'seg', (0.0, 0.55 * k, 0.55 + 0.25 * math.sin(k)), (0.6 - 0.05 * k, 0.45, 0.55 - 0.04 * k), INKB() if k % 2 else mat('seg2', 0.55))
            for sx in (-1, 1):
                cone(sc, 'foot', (sx * 0.4, 0.55 * k, 0.3), (sx * 0.55, 0.55 * k - 0.1, 0.02), 0.08, INKD())
        ell(sc, 'head', (0, -0.5, 1.2), (0.9, 0.8, 0.85), INKB())
        eyes(sc, (0, -1.15, 1.5), 0.35, 0.25, 0, squint)
        mouth(sc, (0, -1.2, 0.95), 0.5, 0.25, 5)
        for sx in (-1, 1):
            tube(sc, 'antenna', [(sx * 0.3, -0.6, 1.9), (sx * 0.6, -0.8, 2.5), (sx * 0.9, -0.6, 2.8)], 0.04, INKD(), taper=0.5)
            ell(sc, 'antball', (sx * 0.9, -0.6, 2.85), (0.1, 0.1, 0.1), RED())
        # 食べかけの 紙
        tube(sc, 'paper', [(-0.4, -1.3, 0.75), (0, -1.5, 0.65), (0.5, -1.35, 0.8)], 0.02, mat('paper', 0.99))
    elif g == 3:  # すずりがに: 硯の こうらの カニ
        ell(sc, 'shell', (0, 0, 0.8), (1.5, 1.1, 0.55), mat('stone', 0.2))
        ell(sc, 'pool', (0, 0.2, 1.3), (0.9, 0.5, 0.06), INKD())
        for sx in (-1, 1):
            for k in range(3):
                tube(sc, 'leg', [(sx * 1.2, -0.3 + 0.4 * k, 0.6), (sx * 1.9, -0.4 + 0.45 * k, 0.8), (sx * 2.2, -0.5 + 0.5 * k, 0.05)], 0.09, INKB())
            # はさみ
            cone(sc, 'arm', (sx * 1.1, -0.8, 0.9), (sx * 1.6, -1.4, 1.4), 0.16, INKB())
            ell(sc, 'claw', (sx * 1.75, -1.55, 1.6), (0.45, 0.3, 0.32), INKB())
            cone(sc, 'pincer', (sx * 1.75, -1.7, 1.75), (sx * 1.5, -2.0, 2.1), 0.12, INKD())
            tube(sc, 'stalk', [(sx * 0.4, -0.8, 1.2), (sx * 0.45, -0.9, 1.75)], 0.07, INKB())
        eyes(sc, (0, -0.95, 1.85), 0.45, 0.22, 0, squint)
        mouth(sc, (0, -1.0, 0.85), 0.5, 0.18, 5)
    elif g == 4:  # まきものへび: うずまく 巻物の ヘビ
        pts = [(math.cos(t) * (1.2 - 0.12 * t), math.sin(t) * (1.0 - 0.1 * t), 0.35 + 0.12 * t) for t in [i * 0.5 for i in range(14)]]
        tube(sc, 'coil', pts, 0.38, INKB(), taper=0.85)
        # 首と 頭
        tube(sc, 'neck', [(0.3, -0.2, 1.5), (0.1, -0.5, 2.2), (0, -0.7, 2.6)], 0.33, INKB())
        ell(sc, 'head', (0, -0.95, 2.75), (0.7, 0.75, 0.5), INKB())
        eyes(sc, (0, -1.45, 3.0), 0.35, 0.22, 0, squint)
        mouth(sc, (0, -1.65, 2.6), 0.45, 0.16, 5)
        tube(sc, 'tongue', [(0, -1.7, 2.55), (0, -2.1, 2.4), (0.12, -2.35, 2.5)], 0.04, RED(), taper=0.4)
        # 巻物の もよう（白い 紙の 帯）
        for k in range(0, 13, 3):
            ell(sc, 'band', pts[k], (0.4, 0.4, 0.12), mat('paper', 0.99))
    elif g == 5:  # すみおに: 角と 金棒の 鬼
        ell(sc, 'body', (0, 0, 1.6), (1.3, 1.0, 1.3), INKB())
        ell(sc, 'belly', (0, -0.65, 1.3), (0.8, 0.5, 0.8), mat('belly', 0.6))
        for sx in (-1, 1):
            cone(sc, 'horn', (sx * 0.5, -0.3, 2.65), (sx * 0.8, -0.4, 3.5), 0.22, mat('hornc', 0.95))
            cone(sc, 'leg', (sx * 0.55, 0, 0.6), (sx * 0.6, -0.1, 0.05), 0.33, INKB(), r2=0.28)
            ell(sc, 'foot', (sx * 0.6, -0.25, 0.08), (0.35, 0.45, 0.12), INKB())
        eyes(sc, (0, -0.95, 2.05), 0.42, 0.3, 0, squint)
        mouth(sc, (0, -1.0, 1.45), 0.65, 0.28)
        ell(sc, 'pants', (0, -0.1, 0.85), (1.15, 0.95, 0.4), mat('tiger', 0.85))
        for k in range(5):
            ell(sc, 'tstripe', (-0.8 + k * 0.4, -0.95, 0.85), (0.08, 0.05, 0.3), INKD())
        # 金棒（右手）
        cone(sc, 'arm', (1.15, -0.2, 1.9), (1.7, -0.7, 1.5), 0.22, INKB())
        cone(sc, 'club', (1.8, -0.8, 0.6), (2.1, -1.0, 3.2), 0.2, INKD(), r2=0.32)
        for k in range(6):
            cone(sc, 'stud', (1.95, -0.9 - 0.2, 1.4 + k * 0.3), (1.95 + 0.15 * math.cos(k * 2), -1.25, 1.45 + k * 0.3), 0.06, mat('hornc', 0.95))
    else:         # やみがらす: 翼を ひろげた 大ガラス
        ell(sc, 'body', (0, 0, 1.4), (0.9, 0.85, 1.2), INKD())
        ell(sc, 'head', (0, -0.55, 2.55), (0.6, 0.6, 0.55), INKD())
        cone(sc, 'beak', (0, -1.05, 2.5), (0, -1.9, 2.35), 0.25, mat('beak', 0.55))
        eyes(sc, (0, -1.0, 2.8), 0.3, 0.17, 0, squint)
        for sx in (-1, 1):
            for k in range(5):
                a = math.radians(10 + k * 14)
                root = Vector((sx * 0.7, 0.1, 1.8))
                tip = root + Vector((sx * math.cos(a) * (2.6 - 0.25 * k), 0.15 * k, math.sin(a) * (1.4 - 0.2 * k) + 0.3))
                ell(sc, 'feather', tuple((root + tip) / 2), ((root - tip).length / 2, 0.08, 0.28), INKD() if k % 2 else INKB(),
                    rot=(0, -sx * math.degrees(math.atan2(tip.z - root.z, abs(tip.x - root.x))), 0))
            cone(sc, 'leg', (sx * 0.3, 0, 0.4), (sx * 0.35, -0.1, 0.05), 0.07, mat('beak', 0.55))
            for c in (-1, 0, 1):
                cone(sc, 'talon', (sx * 0.35, -0.1, 0.05), (sx * 0.35 + c * 0.15, -0.4, 0.0), 0.04, mat('beak', 0.55))
        cone(sc, 'tail', (0, 0.6, 0.9), (0, 1.5, 0.3), 0.5, INKD(), r2=0.1)
    # 状態に あわせて ぜんたいを うごかす
    root = bpy.data.objects.new('rig', None)
    sc.collection.objects.link(root)
    for ob in list(sc.objects):
        if ob.type in ('MESH', 'CURVE') and ob.parent is None:
            ob.parent = root
    if state == 'hurt':
        root.rotation_euler = (0, math.radians(14), 0)
        root.scale = (1.06, 1.06, 0.9)
    elif state == 'down':
        # 墨に とけて つぶれる
        root.rotation_euler = (0, math.radians(-8), 0)
        root.scale = (1.25, 1.15, 0.42)
        puddle = ell(sc, 'puddle', (0, -0.2, 0.0), (2.4, 1.6, 0.06), INKD())
        for k in range(6):
            a = k / 6 * math.tau + 0.3
            ell(sc, 'splash', (math.cos(a) * 2.5, math.sin(a) * 1.7 - 0.2, 0.0), (0.25, 0.2, 0.04), INKD())

def do_boss(grades):
    os.makedirs(OUT, exist_ok=True)
    for g in grades:
        for state in ('normal', 'hurt', 'down'):
            sc = reset()
            build_boss(sc, g, state)
            frame_auto(sc)
            dst = os.path.join(OUT, f'boss-{g}-{state}.webp')
            render_to(sc, dst)
            print('wrote', dst)


# =========================================================
# 進化の 動画: 今の すがたが 回りながら 墨の うずに つつまれ、朱の 火花と ともに 次の すがたが あらわれる
# =========================================================
def group_new(sc, before, name):
    """before の あとに ふえた 形を 1つの 親に まとめる"""
    root = bpy.data.objects.new(name, None)
    sc.collection.objects.link(root)
    for ob in list(sc.objects):
        if ob.name not in before and ob is not root and ob.parent is None and ob.type in ('MESH', 'CURVE'):
            ob.parent = root
    return root

def key(ob, frame, **props):
    for k, v in props.items():
        setattr(ob, k, v)
        ob.keyframe_insert(k, frame=frame)

def do_evolve(stages, size=384, fps=24):
    import imageio_ffmpeg
    os.makedirs(OUT, exist_ok=True)
    for n in stages:
        sc = reset()
        sc.render.resolution_x = sc.render.resolution_y = size
        sc.cycles.samples = 12
        names = set(o.name for o in sc.objects)
        build_partner(sc, n)
        A = group_new(sc, names, 'A')
        names = set(o.name for o in sc.objects)
        build_partner(sc, n + 1)
        B = group_new(sc, names, 'B')
        frame_auto(sc, margin=1.25)
        cam = sc.camera
        # 墨の うず（16この 筆あと）と 朱の 火花
        swirl = bpy.data.objects.new('swirl', None)
        sc.collection.objects.link(swirl)
        swirl.location = (0, 0.3, 1.2)
        for k in range(16):
            a = k / 16 * math.tau
            r = 1.4 + 0.3 * (k % 3)
            ob = ell(sc, 'stroke', (math.cos(a) * r, math.sin(a) * r, 0.25 * math.sin(3 * a)), (0.55, 0.09, 0.07), DARK() if k % 2 else mat('wash', 0.5), rot=(0, 0, math.degrees(a) + 90), parent=swirl)
        sparks = bpy.data.objects.new('sparks', None)
        sc.collection.objects.link(sparks)
        sparks.location = (0, 0.3, 1.3)
        for k in range(14):
            a = k / 14 * math.tau
            ell(sc, 'spark', (math.cos(a) * 1.0, math.sin(a) * 0.6, math.sin(a * 2) * 0.8 + 0.2), (0.09, 0.09, 0.09), mat('sparkm', color='#c8402a', emit=2.0), parent=sparks)
        T = 84   # 3.5秒
        sc.frame_start, sc.frame_end = 1, T
        # A: はねる → 回りながら 小さく
        key(A, 1, scale=(1, 1, 1), rotation_euler=(0, 0, 0))
        key(A, 10, scale=(1, 1, 1.06))
        key(A, 18, scale=(1, 1, 1))
        key(A, 22, rotation_euler=(0, 0, 0))
        key(A, 44, scale=(0.001, 0.001, 0.001), rotation_euler=(0, 0, math.tau * 1.5))
        # B: 回りながら 大きく（はずむ）
        key(B, 1, scale=(0.001, 0.001, 0.001), rotation_euler=(0, 0, -math.tau))
        key(B, 44, scale=(0.001, 0.001, 0.001), rotation_euler=(0, 0, -math.tau))
        key(B, 62, scale=(1.12, 1.12, 1.12), rotation_euler=(0, 0, 0))
        key(B, 68, scale=(0.95, 0.95, 0.95))
        key(B, 72, scale=(1, 1, 1))
        # うず: ひろがって 回り、きえる
        key(swirl, 1, scale=(0.001, 0.001, 0.001), rotation_euler=(0, 0, 0))
        key(swirl, 18, scale=(0.5, 0.5, 0.5))
        key(swirl, 44, scale=(1.1, 1.1, 1.1))
        key(swirl, 62, scale=(1.6, 1.6, 1.6), rotation_euler=(0, 0, math.tau * 2))
        key(swirl, 66, scale=(0.001, 0.001, 0.001))
        # 火花: 入れかわる ときに ぱっと はじける
        key(sparks, 1, scale=(0.001, 0.001, 0.001))
        key(sparks, 42, scale=(0.001, 0.001, 0.001))
        key(sparks, 48, scale=(1.2, 1.2, 1.2))
        key(sparks, 60, scale=(2.6, 2.6, 2.6))
        key(sparks, 64, scale=(0.001, 0.001, 0.001))
        tmpd = tempfile.mkdtemp()
        for f in range(1, T + 1):
            sc.frame_set(f)
            raw = os.path.join(tmpd, f'raw{f:03d}.png')
            sc.render.filepath = raw
            bpy.ops.render.render(write_still=True)
            ink_finish(raw, os.path.join(tmpd, f'f{f:03d}.png'), bg=True)
            os.remove(raw)
        dst = os.path.join(OUT, f'evolve-{n}.mp4')
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-framerate', str(fps),
                        '-i', os.path.join(tmpd, 'f%03d.png'), '-vf', 'tpad=stop_mode=clone:stop_duration=1',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '28', '-movflags', '+faststart', dst], check=True)
        print('wrote', dst)


if __name__ == '__main__':
    argv = sys.argv[1:]
    if not argv:
        print(__doc__ if __doc__ else 'usage: partner|boss|evolve ...')
        sys.exit(1)
    cmd, nums = argv[0], [int(x) for x in argv[1:]]
    if cmd == 'partner':
        do_partner(nums or range(5))
    elif cmd == 'boss':
        do_boss(nums or range(1, 7))
    elif cmd == 'evolve':
        do_evolve(nums or range(4))
    else:
        print('unknown', cmd)
