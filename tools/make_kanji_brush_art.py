# 漢字の部屋: 相棒（凛々しい 黒柴ふうの 犬 → 龍）と 学年ボス（字を 食べる 怪物）を
# 筆で 描いた ような 2D の 絵に して kanji/img/ に 書き出す
#
# つかいかた:
#   python3 -m venv .venv-art && .venv-art/bin/pip install pillow imageio-ffmpeg
#   .venv-art/bin/python tools/make_kanji_brush_art.py partner        # partner-0〜4.webp
#   .venv-art/bin/python tools/make_kanji_brush_art.py boss           # boss-1〜6-{normal,hurt,down}.webp
#   .venv-art/bin/python tools/make_kanji_brush_art.py evolve         # evolve-0〜3.mp4
#   .venv-art/bin/python tools/make_kanji_brush_art.py defeat         # defeat-1〜6.mp4（ボス撃破）
#   （絵は Playwright の Chromium で SVG を 描いて つくる。node と playwright が いる）
#
# 描きかた:
#   - 輪郭は 入り・抜きの ある 筆の 線（太さが なめらかに かわる 多角形）に、かすれ（SVG フィルター）を かける
#   - 毛色や かげは 淡墨の ぼかし（にじみの ある ふち）で ぬる
#   - 差し色は 朱だけ（首の 組みひも・宝珠・ボスの 目）
#   デザインは オリジナル。ほかの 作品の キャラクターには 似せない。
import math, os, random, subprocess, sys, tempfile, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'kanji', 'img')
W = H = 512
INK = '#1d1b19'
SUMI = '#3b3835'      # 黒柴の 背の 墨色
WASH = '#8c8780'      # 淡墨
PAPER = '#f7f2e7'
RED = '#c43d28'
GOLD = '#c9a24a'

# ---------- 線を なめらかに ----------
def catmull(pts, n=10, closed=False):
    if len(pts) < 3:
        return list(pts)
    P = list(pts)
    if closed:
        P = [P[-1]] + P + [P[0], P[1]]
    else:
        P = [P[0]] + P + [P[-1]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    if not closed:
        out.append(P[-2])
    return out

def fmt(pts):
    return 'M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in pts) + ' Z'

class Art:
    def __init__(self, seed=1):
        self.parts = []
        self.rnd = random.Random(seed)

    # 筆の 線: 入りは 細く、まんなかで 太く、抜きは すっと 細く
    def stroke(self, pts, w=8, color=INK, head=0.25, tail=0.45, dry=True, minw=0.15, op=1.0):
        """筆の 線。dry=True なら 線の おわりで 毛先が 割れて かすれる（飛白）"""
        line = catmull(pts, 12)
        n = len(line)
        frame = []   # 各点の (x, y, 法線x, 法線y, 半分の太さ)
        for i, (x, y) in enumerate(line):
            a = line[max(i - 1, 0)]
            b = line[min(i + 1, n - 1)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            d = math.hypot(dx, dy) or 1
            t = i / (n - 1)
            f = min(1.0, t / head if head else 1, (1 - t) / tail if tail else 1)
            f = max(minw, f) ** 0.7
            frame.append((x, y, -dy / d, dx / d, w * f * (0.94 + 0.12 * self.rnd.random()) / 2, t))
        cut = 0.62 if dry and n > 6 else 1.0          # かすれる ところから 先は 毛先に わける
        body = [f for f in frame if f[5] <= cut + 1e-9]
        L = [(x + nx * ww, y + ny * ww) for x, y, nx, ny, ww, t in body]
        R = [(x - nx * ww, y - ny * ww) for x, y, nx, ny, ww, t in body]
        self.parts.append(f'<path d="{fmt(L + R[::-1])}" fill="{color}" opacity="{op}" filter="url(#edge)"/>')
        if cut >= 1.0:
            return
        # 毛先: 太さの 中で ならんだ 細い 線が、それぞれ ちがう 長さで のびる
        k0 = max(0, len(body) - 2)
        hairs = 6
        for h in range(hairs):
            o = -0.85 + 1.7 * h / (hairs - 1)
            end = cut + (1 - cut) * (0.55 + 0.45 * self.rnd.random())
            seg = [f for f in frame[k0:] if f[5] <= end]
            if len(seg) < 2:
                continue
            hw = w * 0.13 * (0.8 + 0.5 * self.rnd.random())
            HL, HR = [], []
            m = len(seg)
            for q, (x, y, nx, ny, ww, t) in enumerate(seg):
                px, py = x + nx * ww * o, y + ny * ww * o
                g = hw * (1 - q / (m - 1)) ** 0.6 / 2 + 0.25
                HL.append((px + nx * g, py + ny * g))
                HR.append((px - nx * g, py - ny * g))
            self.parts.append(f'<path d="{fmt(HL + HR[::-1])}" fill="{color}" opacity="{op * (0.75 + 0.25 * self.rnd.random()):.2f}"/>')

    # 面を ぬる（紙の 白で うしろを かくす / 墨で ぬる）
    def fill(self, pts, color=PAPER, smooth=True, op=1.0, filt='edge'):
        p = catmull(pts, 8, closed=True) if smooth else pts
        self.parts.append(f'<path d="{fmt(p)}" fill="{color}" opacity="{op}" filter="url(#{filt})"/>')

    # 淡墨の ぼかし（にじみ）
    def wash(self, pts, color=WASH, op=0.55, smooth=True):
        p = catmull(pts, 8, closed=True) if smooth else pts
        self.parts.append(f'<path d="{fmt(p)}" fill="{color}" opacity="{op}" filter="url(#wash)"/>')

    def dot(self, x, y, r, color=INK, op=1.0, filt='edge'):
        self.parts.append(f'<ellipse cx="{x}" cy="{y}" rx="{r}" ry="{r * 0.9}" fill="{color}" opacity="{op}" filter="url(#{filt})"/>')

    def raw(self, s):
        self.parts.append(s)

    def group(self, transform, fn):
        self.parts.append(f'<g transform="{transform}">')
        fn()
        self.parts.append('</g>')

    def svg(self, seed=3):
        return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<defs>
 <filter id="dry" x="-5%" y="-5%" width="110%" height="110%">
  <feTurbulence type="fractalNoise" baseFrequency="0.045 0.11" numOctaves="3" seed="{seed}" result="n"/>
  <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -4.5 3.35" result="m"/>
  <feComposite in="SourceGraphic" in2="m" operator="in" result="s"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.06" numOctaves="2" seed="{seed + 5}" result="n2"/>
  <feDisplacementMap in="s" in2="n2" scale="2.5" xChannelSelector="R" yChannelSelector="G"/>
 </filter>
 <filter id="edge" x="-5%" y="-5%" width="110%" height="110%">
  <feTurbulence type="fractalNoise" baseFrequency="0.05" numOctaves="2" seed="{seed + 2}" result="n"/>
  <feDisplacementMap in="SourceGraphic" in2="n" scale="3" xChannelSelector="R" yChannelSelector="G"/>
 </filter>
 <filter id="wash" x="-10%" y="-10%" width="120%" height="120%">
  <feTurbulence type="fractalNoise" baseFrequency="0.025" numOctaves="3" seed="{seed + 9}" result="n"/>
  <feDisplacementMap in="SourceGraphic" in2="n" scale="14" xChannelSelector="R" yChannelSelector="G" result="d"/>
  <feGaussianBlur in="d" stdDeviation="2.2" result="b"/>
  <feTurbulence type="fractalNoise" baseFrequency="0.08" numOctaves="2" seed="{seed + 11}" result="n3"/>
  <feColorMatrix in="n3" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.9 0.5" result="m"/>
  <feComposite in="b" in2="m" operator="in"/>
 </filter>
</defs>
{chr(10).join(self.parts)}
</svg>'''

# ---------- 描き出し（Chromium で SVG → PNG）----------
RENDER_JS = r'''
const { chromium } = require('playwright');
(async () => {
  const jobs = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: %d, height: %d } });
  for (const [svg, png] of jobs) {
    await p.setContent(`<html><body style="margin:0;background:transparent">${require('fs').readFileSync(svg, 'utf8')}</body></html>`);
    await p.waitForTimeout(30);
    await p.screenshot({ path: png, omitBackground: true, clip: { x: 0, y: 0, width: %d, height: %d } });
  }
  await b.close();
})();
''' % (W, H, W, H)

def render(arts, finish=True):
    """arts: [(Art, 出力パス), ...]"""
    tmp = tempfile.mkdtemp()
    jobs = []
    for i, (art, dst) in enumerate(arts):
        svg = os.path.join(tmp, f'{i}.svg')
        open(svg, 'w').write(art.svg())
        jobs.append([svg, dst if dst.endswith('.png') else os.path.join(tmp, f'{i}.png')])
    jf = os.path.join(tmp, 'jobs.json')
    json.dump(jobs, open(jf, 'w'))
    js = os.path.join(tmp, 'r.js')
    open(js, 'w').write(RENDER_JS)
    subprocess.run(['node', js, jf], check=True, cwd=tmp)
    for (art, dst), (svg, png) in zip(arts, jobs):
        if not dst.endswith('.png'):
            finish_png(png, dst, finish)

def finish_png(png, dst, trim=True, scale=1.0):
    from PIL import Image
    im = Image.open(png).convert('RGBA')
    if trim:
        bb = im.getchannel('A').point(lambda v: 255 if v > 12 else 0).getbbox()
        if bb:
            im = im.crop(bb)
        w, h = im.size
        side = int(max(w, h) / scale * 1.08)
        sq = Image.new('RGBA', (side, side), (0, 0, 0, 0))
        sq.alpha_composite(im, ((side - w) // 2, side - h - int(side * 0.03)))
        im = sq.resize((W, H), Image.LANCZOS)
    im.save(dst, 'WEBP', quality=90)
    print('wrote', dst)


# =========================================================
# 相棒: 凛々しい 黒柴ふうの 犬（左むき）。0 子犬 → 1 若犬 → 2 筆を 背負う → 3 雲を まとう → 4 龍
# =========================================================
def ground_shadow(a, x0, x1, y):
    a.wash([(x0, y - 6), ((x0 + x1) / 2, y - 12), (x1, y - 6), (x1 - 10, y + 6), ((x0 + x1) / 2, y + 9), (x0 + 10, y + 6)], WASH, 0.35)

def cloud(a, cx, cy, s=1.0, op=0.9):
    """渦まく 雲（淡墨の 面 ＋ 筆の 渦）"""
    pts = [(cx - 70 * s, cy + 10 * s), (cx - 55 * s, cy - 18 * s), (cx - 20 * s, cy - 22 * s), (cx + 5 * s, cy - 38 * s),
           (cx + 40 * s, cy - 30 * s), (cx + 60 * s, cy - 8 * s), (cx + 75 * s, cy + 12 * s), (cx, cy + 18 * s)]
    a.fill(pts, PAPER)
    a.wash(pts, WASH, 0.35)
    for (x, y, r, d) in [(cx - 40 * s, cy - 5 * s, 16 * s, 1), (cx + 8 * s, cy - 18 * s, 20 * s, -1), (cx + 50 * s, cy - 2 * s, 14 * s, 1)]:
        sp = [(x + math.cos(t) * r * (1 - t / 9), y + math.sin(t) * r * d * (1 - t / 9)) for t in [k * 0.6 for k in range(11)]]
        a.stroke(sp, 4 * s, INK, op=op)
    a.stroke([(cx - 72 * s, cy + 12 * s), (cx - 20 * s, cy + 20 * s), (cx + 40 * s, cy + 18 * s), (cx + 78 * s, cy + 12 * s)], 5 * s, INK, op=op)

def brush_item(a, x0, y0, x1, y1, w=9, tuft=0.3):
    """筆: 竹の 柄（2本の 線）＋ 墨の 穂先（x0,y0 が 穂先）＋ 朱の 房"""
    mx, my = x0 + (x1 - x0) * tuft, y0 + (y1 - y0) * tuft
    dx, dy = x1 - x0, y1 - y0
    d = math.hypot(dx, dy)
    nx, ny = -dy / d, dx / d
    a.fill([(mx + nx * w / 2, my + ny * w / 2), (x1 + nx * w / 2, y1 + ny * w / 2), (x1 - nx * w / 2, y1 - ny * w / 2), (mx - nx * w / 2, my - ny * w / 2)], '#e9dcc0', smooth=False)
    a.stroke([(mx + nx * w / 2, my + ny * w / 2), (x1 + nx * w / 2, y1 + ny * w / 2)], 3, INK, head=0.05, tail=0.05)
    a.stroke([(mx - nx * w / 2, my - ny * w / 2), (x1 - nx * w / 2, y1 - ny * w / 2)], 3, INK, head=0.05, tail=0.05)
    for k in (0.45, 0.7):   # 竹の 節
        px, py = mx + (x1 - mx) * k, my + (y1 - my) * k
        a.stroke([(px + nx * w / 2, py + ny * w / 2), (px - nx * w / 2, py - ny * w / 2)], 3, INK, head=0.1, tail=0.1, dry=False)
    # 穂先（筆の 形の 墨）
    a.stroke([(mx, my), (mx + (x0 - mx) * 0.5 + nx * 2, my + (y0 - my) * 0.5 + ny * 2), (x0, y0)], w * 2.1, INK, head=0.05, tail=0.9, dry=True)
    # 朱の 房
    a.stroke([(x1, y1), (x1 + dx / d * 6 + ny * 14, y1 + dy / d * 6 - nx * 14), (x1 + dx / d * 2 + ny * 26, y1 + dy / d * 2 - nx * 26)], 5, RED, dry=False)

def dog(a, stage):
    """左むきに 立つ 凛々しい 犬。stage で 角・たてがみ・雲・龍の しっぽなどを たす"""
    S = SUMI
    # ---- うしろ側の あし（墨で 一段 こく）----
    far_f = [(228, 318), (226, 400), (230, 455), (248, 462), (252, 400), (250, 330)]
    far_h = [(350, 300), (366, 360), (362, 420), (356, 458), (376, 462), (384, 410), (392, 330)]
    for p in (far_f, far_h):
        a.fill(p, PAPER)
        a.wash(p, S, 0.55)
        a.stroke(p[:3], 5, INK)
    # ---- しっぽ（巻き尾。龍は うねる 長い 尾）----
    if stage < 4:
        tail = [(418, 230), (452, 205), (470, 168), (458, 136), (430, 132), (418, 152), (428, 176), (446, 182)]
        a.fill([(410, 240), (450, 214), (476, 170), (462, 128), (424, 124), (410, 152), (420, 184), (444, 196), (430, 236)], PAPER)
        a.wash([(412, 236), (452, 208), (472, 168), (460, 132), (428, 128), (414, 152), (426, 172), (445, 180), (440, 200)], S, 0.8)
        a.stroke(tail, 9, INK, head=0.1, tail=0.3)
        a.stroke([(426, 236), (446, 214), (452, 196)], 5, INK)
    else:
        tail = [(418, 232), (462, 210), (488, 160), (470, 108), (430, 92), (400, 70), (412, 40)]
        a.fill([(408, 246), (466, 220), (498, 160), (478, 100), (430, 80), (396, 60), (414, 34), (440, 74), (480, 92), (500, 150), (476, 230)], PAPER)
        a.wash([(412, 240), (462, 214), (490, 160), (472, 104), (432, 88), (404, 64), (416, 42)], S, 0.75)
        a.stroke(tail, 12, INK, head=0.08, tail=0.4)
        for k in range(1, 6):   # 尾の ひれ（炎の ような 筆）
            i = k / 6
            p = catmull(tail, 6)[int(i * (len(catmull(tail, 6)) - 1))]
            a.stroke([p, (p[0] + 26, p[1] - 6), (p[0] + 40, p[1] - 22)], 7, INK, head=0.1, tail=0.8)
    # ---- 胴の 下地（紙の 白）----
    body = [(170, 210), (236, 158), (268, 190), (320, 206), (390, 208), (430, 224), (446, 262), (450, 306), (438, 336),
            (420, 360), (412, 404), (420, 458), (396, 464), (390, 410), (378, 340), (352, 316), (300, 324), (230, 332),
            (212, 340), (210, 420), (214, 458), (174, 464), (178, 420), (176, 330), (162, 290)]
    a.fill(body, PAPER)
    # ---- 黒柴の 墨色（背・首・もも）----
    a.wash([(236, 160), (266, 192), (322, 210), (392, 212), (430, 228), (444, 262), (448, 304), (430, 300), (410, 262),
            (370, 248), (310, 246), (262, 232), (222, 214), (200, 196)], S, 0.85)
    a.wash([(388, 250), (430, 262), (444, 310), (428, 340), (400, 332), (384, 296)], S, 0.6)
    # ---- 輪郭（筆）----
    a.stroke([(236, 158), (268, 190), (322, 206), (392, 210), (430, 226), (448, 266)], 10, INK, head=0.12, tail=0.25)  # 背
    a.stroke([(448, 266), (450, 306), (436, 340), (420, 364), (412, 404), (416, 448)], 9, INK, head=0.15, tail=0.3)    # もも〜うしろあし
    a.stroke([(420, 462), (398, 466), (392, 455)], 6, INK, dry=False)                                                # うしろ足先
    a.stroke([(392, 452), (388, 410), (378, 344), (352, 318)], 7, INK, head=0.3, tail=0.2)                           # うしろあしの まえ
    a.stroke([(352, 316), (300, 326), (232, 332)], 6, INK, head=0.2, tail=0.3)                                       # はら
    a.stroke([(212, 342), (210, 420), (214, 452)], 7, INK, head=0.2, tail=0.3)                                       # まえあし うしろ
    a.stroke([(214, 462), (192, 466), (172, 464)], 6, INK, dry=False)                                                # まえ足先
    a.stroke([(170, 212), (160, 250), (164, 296), (176, 332), (178, 420), (176, 456)], 9, INK, head=0.1, tail=0.3)   # むね〜まえあし
    # 胸の 白い 毛並み（短い 筆）
    for (x, y) in [(186, 250), (196, 280), (188, 305)]:
        a.stroke([(x, y), (x + 10, y + 12), (x + 6, y + 24)], 3, INK, op=0.6)
    # ---- 頭 ----
    head = [(120, 150), (136, 116), (176, 104), (216, 116), (238, 152), (232, 180), (206, 206), (172, 214), (130, 200),
            (92, 194), (60, 182), (56, 166), (86, 158)]
    a.fill(head, PAPER)
    a.wash([(124, 146), (140, 116), (178, 104), (216, 116), (238, 152), (232, 178), (214, 170), (200, 150), (170, 142), (146, 150)], S, 0.85)
    # 耳（ぴんと 立つ）
    for (b0, tip, b1) in [((150, 118), (158, 52), (188, 108)), ((196, 112), (226, 58), (232, 130))]:
        a.fill([b0, tip, b1], PAPER, smooth=False)
        a.wash([b0, tip, b1, ((b0[0] + b1[0]) / 2, b0[1] + 6)], S, 0.9, smooth=False)
        a.stroke([b0, ((b0[0] + tip[0]) / 2 - 3, (b0[1] + tip[1]) / 2), tip], 7, INK, head=0.2, tail=0.15)
        a.stroke([tip, ((b1[0] + tip[0]) / 2 + 3, (b1[1] + tip[1]) / 2), b1], 6, INK, head=0.15, tail=0.4)
        a.stroke([((b0[0] + b1[0]) / 2 - 4, b0[1] - 4), (tip[0] + 2, tip[1] + 26)], 3, WASH, op=0.8)   # 耳の 中
    a.stroke([(120, 150), (138, 116), (178, 103), (216, 116), (238, 150)], 9, INK, head=0.1, tail=0.3)   # 頭の 上
    a.stroke([(122, 150), (90, 158), (60, 164)], 8, INK, head=0.3, tail=0.3)                             # 鼻すじ
    a.dot(58, 170, 10)                                                                                   # 鼻
    a.stroke([(60, 182), (90, 192), (128, 200), (170, 214)], 7, INK, head=0.2, tail=0.4)                  # あご
    a.stroke([(238, 154), (232, 184), (206, 206)], 7, INK, head=0.3, tail=0.4)                            # ほお
    a.stroke([(64, 184), (88, 186), (106, 182)], 3, INK, dry=False)                                       # 口
    # 目（きりっと）と 白い 麻呂眉
    a.stroke([(118, 140), (132, 134), (150, 138)], 7, INK, head=0.15, tail=0.6, dry=False)
    a.dot(136, 142, 4.5)
    a.dot(128, 124, 6, '#d9cfbe', 0.95)
    a.stroke([(108, 132), (124, 124), (152, 126)], 4, INK, head=0.3, tail=0.6)                             # まゆの 線
    # ---- 首の 朱の 組みひも ----
    a.stroke([(176, 214), (204, 208), (232, 190), (248, 172)], 9, RED, head=0.05, tail=0.05, dry=False)
    a.stroke([(180, 222), (206, 216), (236, 198)], 3, '#8f2a1b', dry=False)
    a.dot(178, 226, 7, RED, filt='edge')
    a.stroke([(178, 230), (172, 250), (176, 268)], 4, RED, dry=False)
    a.stroke([(182, 230), (186, 252), (192, 266)], 4, RED, dry=False)
    # ---- 段階ごとの かざり ----
    if stage in (0, 1):
        brush_item(a, 20, 196, 150, 178, 8 + stage * 2)      # 口に くわえた 筆
    if stage >= 2:
        # 背負った 大筆と 朱の たすき
        brush_item(a, 430, 72 if stage < 4 else 50, 250, 250, 12 + stage * 2, tuft=0.28)
        a.stroke([(244, 196), (226, 236), (206, 290), (196, 320)], 8, RED, head=0.05, tail=0.05, dry=False)
    if stage >= 3:
        # 角（墨の 枝）と たてがみ
        for (bx, by, s2) in [(176, 106, 1.0), (206, 110, 1.1)]:
            a.stroke([(bx, by), (bx + 4 * s2, by - 30 * s2), (bx + 14 * s2, by - 58 * s2), (bx + 30 * s2, by - 76 * s2)], 7, INK, head=0.1, tail=0.6)
            a.stroke([(bx + 10 * s2, by - 44 * s2), (bx - 8 * s2, by - 62 * s2)], 5, INK, head=0.1, tail=0.7)
        # たてがみ: 首の うしろに 炎の ように なびく 墨
        mane(a, 238, 150, 4 if stage == 3 else 7, 1.0 if stage == 3 else 1.35)
        cloud(a, 190, 470, 0.9)
        cloud(a, 405, 474, 0.8)
    if stage == 4:
        # あしの ツメ
        for (x, y) in [(172, 466), (184, 468), (196, 468), (392, 466), (404, 468), (416, 468)]:
            a.stroke([(x, y - 6), (x - 6, y + 4), (x - 12, y + 6)], 4, INK, head=0.1, tail=0.8, dry=False)
        # 龍の ひげ・うろこ・宝珠
        a.stroke([(66, 176), (36, 200), (24, 250), (44, 300), (70, 318)], 5, INK, head=0.1, tail=0.85)
        a.stroke([(80, 160), (54, 128), (56, 92), (86, 70), (110, 74)], 5, INK, head=0.1, tail=0.85)
        for (x, y) in [(190, 360), (190, 390), (196, 420), (400, 380), (404, 410), (260, 290), (290, 300), (320, 296), (350, 300), (275, 270), (305, 276), (335, 272)]:
            a.stroke([(x - 8, y), (x, y + 8), (x + 8, y)], 3, INK, op=0.7, dry=False)
        a.dot(66, 66, 20, RED, filt='edge')
        a.stroke([(52, 60), (62, 50), (78, 56)], 3, PAPER, dry=False)
        for k in range(5):   # 宝珠の 炎
            ang = -1.9 + k * 0.45
            a.stroke([(66 + math.cos(ang) * 22, 66 + math.sin(ang) * 22), (66 + math.cos(ang) * 40, 66 + math.sin(ang) * 40 - 8)], 4, RED, dry=False)
    ground_shadow(a, 140, 470, 470)

def mane(a, x0, y0, n, s):
    """首から 背へ、うしろに なびく 炎の ような たてがみ（淡墨の 面 ＋ 太い 筆）"""
    pts = [(x0 - 4, y0 + 10)]
    for k in range(n):
        x, y = x0 + k * 26 * s, y0 + 12 + k * 7
        pts += [(x + 22 * s, y - 34 * s - 6 * (k % 2)), (x + 30 * s, y - 6)]
    pts += [(x0 + n * 26 * s + 10, y0 + 40 + n * 6), (x0, y0 + 46)]
    a.wash(pts, SUMI, 0.8)
    for k in range(n):
        x, y = x0 + k * 26 * s, y0 + 14 + k * 7
        a.stroke([(x, y), (x + 8 * s, y - 22 * s), (x + 26 * s, y - 38 * s - 6 * (k % 2)), (x + 44 * s, y - 34 * s)], (12 - k) * s, INK, head=0.1, tail=0.7)

PARTNER_SCALE = [0.7, 0.8, 0.88, 0.95, 1.0]   # 進化で 大きく 見えるように、絵の 中の 大きさを かえる

def do_partner(stages):
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp()
    arts = []
    for st in stages:
        a = Art(seed=10 + st)
        dog(a, st)
        arts.append((a, os.path.join(tmp, f'p{st}.png')))
    render(arts)
    for st in stages:
        finish_png(os.path.join(tmp, f'p{st}.png'), os.path.join(OUT, f'partner-{st}.webp'), True, PARTNER_SCALE[st])


# =========================================================
# 学年ボス: 字を 食べる 怪物（正面むき）。state: normal / hurt / down
# =========================================================
BOSS_NAMES = {1: 'すみだま', 2: 'かみくいむし', 3: 'すずりがに', 4: 'まきものへび', 5: 'すみおに', 6: 'やみがらす'}

def blob(a, pts, tone=0.92, outline=9):
    a.fill(pts, PAPER)
    a.wash(pts, SUMI, tone)
    a.wash(pts, INK, tone * 0.35)
    a.stroke(pts + pts[:2], outline, INK, head=0.04, tail=0.08)

def ellipse_pts(cx, cy, rx, ry, n=14, wob=0.04, rnd=None):
    rnd = rnd or random.Random(int(cx * 7 + cy))
    return [(cx + math.cos(t) * rx * (1 + wob * (rnd.random() - 0.5)), cy + math.sin(t) * ry * (1 + wob * (rnd.random() - 0.5)))
            for t in [k / n * math.tau for k in range(n)]]

def monster_eyes(a, pts, r, state):
    for (x, y) in pts:
        if state == 'normal':
            a.fill(ellipse_pts(x, y, r, r * 0.85, 12, 0.06), '#f3ecdd')
            a.dot(x + r * 0.1, y + r * 0.1, r * 0.55, RED)
            a.dot(x + r * 0.15, y + r * 0.15, r * 0.22, INK)
            a.stroke(ellipse_pts(x, y, r, r * 0.85, 10, 0.05) + [ellipse_pts(x, y, r, r * 0.85, 10, 0.05)[0]], 4, INK, head=0.05, tail=0.1, dry=False)
            a.stroke([(x - r * 1.1, y - r * 1.2), (x, y - r * 0.9), (x + r * 1.1, y - r * 1.25)], 6, INK, head=0.2, tail=0.4)  # いかり眉
        elif state == 'hurt':   # ぎゅっと つぶった 目「＞＜」
            sgn = 1 if x < 256 else -1
            a.stroke([(x - r * sgn, y - r * 0.7), (x + r * 0.6 * sgn, y), (x - r * sgn, y + r * 0.7)], 7, INK, head=0.1, tail=0.3)
        else:                   # 目を まわしている「＠」
            sp = [(x + math.cos(t) * r * 0.9 * (1 - t / 14), y + math.sin(t) * r * 0.9 * (1 - t / 14)) for t in [k * 0.5 for k in range(22)]]
            a.stroke(sp, 4, INK, head=0.05, tail=0.3, dry=False)

def monster_mouth(a, cx, cy, w, h, n=6, state='normal'):
    if state == 'down':
        a.stroke([(cx - w * 0.7, cy), (cx - w * 0.3, cy + h * 0.3), (cx, cy), (cx + w * 0.35, cy + h * 0.3), (cx + w * 0.7, cy)], 5, INK, dry=False)
        return
    pts = [(cx - w, cy - h * 0.2), (cx - w * 0.5, cy - h * 0.5), (cx, cy - h * 0.55), (cx + w * 0.5, cy - h * 0.5), (cx + w, cy - h * 0.2),
           (cx + w * 0.7, cy + h * 0.6), (cx, cy + h), (cx - w * 0.7, cy + h * 0.6)]
    a.fill(pts, '#2a0f0b')
    a.wash(pts, RED, 0.35)
    for i in range(n):   # ギザギザの 歯
        x = cx - w * 0.85 + i * (1.7 * w / (n - 1))
        yt = cy - h * 0.5 + abs(x - cx) / w * h * 0.3
        a.fill([(x - w / n * 0.6, yt - 2), (x + w / n * 0.6, yt - 2), (x, yt + h * 0.38)], '#f3ecdd', smooth=False)
        yb = cy + h * 0.85 - abs(x - cx) / w * h * 0.3
        a.fill([(x - w / n * 0.5 + w / n * 0.5, yb + 2), (x + w / n * 0.5 + w / n * 0.5, yb + 2), (x + w / n * 0.5, yb - h * 0.3)], '#f3ecdd', smooth=False)
    a.stroke(pts + pts[:2], 5, INK, head=0.05, tail=0.1, dry=False)

def boss_body(a, g, state):
    """学年ごとの 怪物。目と 口は state で かわる"""
    if g == 1:     # すみだま: まるい 墨の かたまり
        for (x, y, r) in [(160, 440, 26), (220, 455, 22), (300, 455, 24), (360, 440, 26)]:
            blob(a, ellipse_pts(x, y, r, r * 1.2, 10, 0.1), 0.9, 6)
        for sx in (-1, 1):
            a.stroke([(256 + sx * 150, 300), (256 + sx * 205, 270), (256 + sx * 225, 230)], 22, INK, head=0.1, tail=0.6)
        blob(a, ellipse_pts(256, 300, 165, 150, 16, 0.08), 0.9, 12)
        monster_eyes(a, [(196, 250), (316, 250)], 36, state)
        monster_mouth(a, 256, 345, 100, 50, 7, state)
    elif g == 2:   # かみくいむし: 体節の イモムシ
        for k in range(5, 0, -1):
            x, y, r = 256 + k * 46, 380 - k * 10 + (12 if k % 2 else 0), 72 - k * 7
            blob(a, ellipse_pts(x, y, r, r * 0.9, 12, 0.06), 0.8 if k % 2 else 0.55, 7)
            for sx in (-12, 12):
                a.stroke([(x + sx, y + r * 0.8), (x + sx - 6, y + r * 0.8 + 26)], 6, INK)
        blob(a, ellipse_pts(220, 330, 120, 110, 14, 0.06), 0.9, 10)
        for sx in (-1, 1):
            a.stroke([(220 + sx * 40, 230), (220 + sx * 70, 170), (220 + sx * 110, 140)], 7, INK, head=0.1, tail=0.3)
            a.dot(220 + sx * 112, 138, 13, RED)
        monster_eyes(a, [(180, 300), (262, 300)], 28, state)
        monster_mouth(a, 220, 372, 70, 38, 6, state)
        if state != 'down':   # 食べかけの 紙
            a.fill([(160, 395), (205, 380), (225, 430), (175, 445)], '#fbf7ee', smooth=False)
            a.stroke([(172, 405), (205, 397)], 3, INK, dry=False)
            a.stroke([(178, 420), (210, 412)], 3, INK, dry=False)
    elif g == 3:   # すずりがに: 硯の こうらの カニ
        for sx in (-1, 1):
            for k in range(3):
                a.stroke([(256 + sx * 120, 380 + k * 18), (256 + sx * (190 + k * 12), 360 + k * 25), (256 + sx * (215 + k * 10), 455)], 9, INK, head=0.1, tail=0.5)
            a.stroke([(256 + sx * 130, 330), (256 + sx * 175, 270), (256 + sx * 185, 215)], 18, INK, head=0.1, tail=0.2)
            claw = [(256 + sx * 150, 215), (256 + sx * 140, 160), (256 + sx * 175, 125), (256 + sx * 215, 140), (256 + sx * 225, 190), (256 + sx * 200, 225)]
            blob(a, claw, 0.85, 8)
            a.stroke([(256 + sx * 182, 140), (256 + sx * 172, 180)], 8, PAPER, dry=False)   # はさみの すきま
            a.stroke([(256 + sx * 45, 300), (256 + sx * 55, 235)], 9, INK)
        shell = ellipse_pts(256, 360, 175, 90, 16, 0.05)
        blob(a, shell, 1.0, 12)
        a.wash(ellipse_pts(256, 340, 110, 38, 12, 0.08), INK, 0.9)   # 硯の 海（墨だまり）
        a.stroke([(170, 330), (256, 318), (342, 330)], 3, '#cfc6b6', dry=False)
        monster_eyes(a, [(201, 228), (311, 228)], 26, state)
        monster_mouth(a, 256, 405, 70, 26, 6, state)
    elif g == 4:   # まきものへび: とぐろを まく ヘビ（白い 紙の 帯の もよう）
        coil = [(256 + math.cos(t) * (170 - 12 * t), 400 + math.sin(t) * (55 - 4 * t) - 18 * t) for t in [k * 0.55 for k in range(16)]]
        a.stroke(coil, 62, SUMI, head=0.05, tail=0.2, dry=False)
        a.stroke(coil, 64, INK, head=0.05, tail=0.2, op=0.35)
        for k in range(2, 15, 3):
            x, y = coil[k]
            a.stroke([(x - 8, y - 26), (x + 8, y + 26)], 12, '#efe6d2', head=0.1, tail=0.1, dry=False)
        neck = [(270, 300), (240, 240), (250, 180)]
        a.stroke(neck, 56, SUMI, head=0.2, tail=0.05, dry=False)
        head = ellipse_pts(256, 150, 95, 72, 14, 0.05)
        blob(a, head, 0.95, 10)
        monster_eyes(a, [(215, 130), (297, 130)], 24, state)
        monster_mouth(a, 256, 185, 60, 26, 5, state)
        if state != 'down':
            a.stroke([(256, 205), (250, 250), (236, 268)], 6, RED, dry=False)
            a.stroke([(250, 250), (264, 270)], 6, RED, dry=False)
    elif g == 5:   # すみおに: 角と 金棒の 鬼
        for sx in (-1, 1):
            a.stroke([(256 + sx * 60, 420), (256 + sx * 70, 462)], 40, SUMI, head=0.1, tail=0.1, dry=False)
            a.fill([(256 + sx * 70, 108), (256 + sx * 95, 30), (256 + sx * 115, 112)], '#efe6d2', smooth=False)
            a.stroke([(256 + sx * 70, 108), (256 + sx * 95, 30), (256 + sx * 115, 112)], 6, INK, head=0.1, tail=0.1)
        # 金棒
        a.stroke([(420, 470), (440, 300), (452, 150)], 46, INK, head=0.1, tail=0.02, dry=False)
        for k in range(6):
            a.dot(444 + (8 if k % 2 else -12), 180 + k * 40, 6, '#d9cfbe')
        body = ellipse_pts(256, 260, 150, 175, 16, 0.06)
        blob(a, body, 0.95, 12)
        a.stroke([(390, 260), (425, 230), (440, 215)], 30, INK, head=0.2, tail=0.1)   # 金棒を もつ うで
        # 虎の 腰まき
        belt = [(118, 330), (394, 330), (380, 410), (132, 410)]
        a.fill(belt, '#e6d3a5', smooth=False)
        for k in range(6):
            x = 140 + k * 46
            a.stroke([(x, 336), (x + 10, 368), (x - 4, 400)], 9, INK, head=0.2, tail=0.5)
        a.stroke(belt + belt[:1], 6, INK, head=0.02, tail=0.02, dry=False)
        monster_eyes(a, [(206, 200), (306, 200)], 32, state)
        monster_mouth(a, 256, 275, 85, 40, 7, state)
    else:          # やみがらす: 翼を ひろげた 大ガラス
        for sx in (-1, 1):
            for k in range(6):
                a0 = math.radians(-20 + k * 16)
                x0, y0 = 256 + sx * 60, 230
                x1, y1 = 256 + sx * (60 + math.cos(a0) * (220 - k * 14)), 230 - math.sin(a0) * (190 - k * 18) + 40
                a.stroke([(x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2 - 20), (x1, y1)], 34 - k * 3, INK if k % 2 else SUMI, head=0.1, tail=0.6)
            a.stroke([(256 + sx * 25, 400), (256 + sx * 30, 455)], 7, '#6d665d', dry=False)
            for c in (-1, 0, 1):
                a.stroke([(256 + sx * 30, 455), (256 + sx * 30 + c * 18, 470)], 5, '#6d665d', dry=False)
        a.stroke([(256, 330), (230, 420), (282, 420)], 50, INK, head=0.3, tail=0.2)   # 尾
        body = ellipse_pts(256, 300, 90, 120, 14, 0.06)
        blob(a, body, 1.0, 10)
        head = ellipse_pts(256, 175, 75, 68, 12, 0.05)
        blob(a, head, 1.0, 10)
        beak = [(226, 200), (286, 200), (256, 268)]
        a.fill(beak, '#8a8277', smooth=False)
        a.stroke(beak + beak[:1], 5, INK, head=0.05, tail=0.05)
        monster_eyes(a, [(222, 160), (290, 160)], 20, state)

def boss_art(g, state):
    a = Art(seed=40 + g)
    if state == 'down':   # 墨に とけて つぶれた
        a.wash(ellipse_pts(256, 455, 230, 40, 16, 0.25), INK, 0.85)
        for k in range(8):
            t = k / 8 * math.tau
            a.dot(256 + math.cos(t) * 245, 452 + math.sin(t) * 46, 8 + (k % 3) * 4, INK, 0.9)
        a.group('translate(256 470) scale(1.15 0.5) translate(-256 -470)', lambda: boss_body(a, g, state))
    elif state == 'hurt':
        a.group('rotate(-9 256 470)', lambda: boss_body(a, g, state))
        for (x, y, r) in [(80, 120, 10), (420, 90, 14), (460, 210, 8), (60, 260, 7), (110, 60, 6)]:   # 墨の しぶき
            a.dot(x, y, r, INK, 0.9)
    else:
        boss_body(a, g, state)
    a.wash([(60, 468), (256, 458), (452, 468), (256, 482)], WASH, 0.3)
    return a

def do_boss(grades):
    os.makedirs(OUT, exist_ok=True)
    arts = []
    for g in grades:
        for state in ('normal', 'hurt', 'down'):
            arts.append((boss_art(g, state), os.path.join(OUT, f'boss-{g}-{state}.webp')))
    render(arts)


# =========================================================
# 進化の 動画: 筆で 円相（えんそう）が 描かれ、今の すがたが 消え、墨の しぶきと ともに 次の すがたが あらわれる
# =========================================================
def enso_art():
    a = Art(seed=77)
    pts = [(256 + math.cos(t) * 215, 256 + math.sin(t) * 205) for t in [math.radians(-100 + k * 22) for k in range(17)]]
    a.stroke(pts, 30, INK, head=0.03, tail=0.35)
    return a

def burst_art():
    a = Art(seed=78)
    rnd = random.Random(5)
    for k in range(14):
        t = k / 14 * math.tau + rnd.random() * 0.2
        r0, r1 = 70, 170 + rnd.random() * 70
        a.stroke([(256 + math.cos(t) * r0, 256 + math.sin(t) * r0), (256 + math.cos(t) * r1, 256 + math.sin(t) * r1)], 14 + rnd.random() * 10, INK, head=0.6, tail=0.3)
    for k in range(12):
        t = rnd.random() * math.tau
        r = 120 + rnd.random() * 120
        a.dot(256 + math.cos(t) * r, 256 + math.sin(t) * r, 5 + rnd.random() * 9, RED if k % 3 == 0 else INK)
    return a

def do_evolve(stages, size=384, fps=24):
    from PIL import Image, ImageDraw, ImageFilter
    import imageio_ffmpeg
    tmp = tempfile.mkdtemp()
    ep, bp = os.path.join(tmp, 'enso.png'), os.path.join(tmp, 'burst.png')
    render([(enso_art(), ep), (burst_art(), bp)])
    enso = Image.open(ep).convert('RGBA').resize((size, size), Image.LANCZOS)
    burst = Image.open(bp).convert('RGBA').resize((size, size), Image.LANCZOS)
    paper = Image.new('RGBA', (size, size), (244, 239, 227, 255))
    # 和紙の ざらつき
    grain = Image.effect_noise((size, size), 18).convert('L').point(lambda v: int(v * 0.18))
    paper.putalpha(255)
    paper = Image.composite(Image.new('RGBA', (size, size), (225, 218, 202, 255)), paper, grain)

    def place(canvas, im, scale, rot=0, alpha=1.0, dy=0):
        if scale <= 0.01 or alpha <= 0.01:
            return
        s = int(size * 0.8 * scale)
        x = im.resize((s, s), Image.LANCZOS)
        if rot:
            x = x.rotate(rot, resample=Image.BICUBIC)
        if alpha < 1:
            x.putalpha(x.getchannel('A').point(lambda v: int(v * alpha)))
        canvas.alpha_composite(x, ((size - s) // 2, (size - s) // 2 + int(size * 0.04) + dy))

    def ease(t):
        return t * t * (3 - 2 * t)

    for n in stages:
        A = Image.open(os.path.join(OUT, f'partner-{n}.webp')).convert('RGBA')
        B = Image.open(os.path.join(OUT, f'partner-{n + 1}.webp')).convert('RGBA')
        fd = tempfile.mkdtemp()
        T = 84
        for f in range(T):
            c = paper.copy()
            # 円相: 18〜44 で 描かれ、66〜78 で うすれる
            if f >= 18:
                prog = min(1, (f - 18) / 26)
                m = Image.new('L', (size, size), 0)
                ImageDraw.Draw(m).pieslice((-size, -size, size * 2, size * 2), -100, -100 + 360 * ease(prog), fill=255)
                e = enso.copy()
                fade = 1 - max(0, (f - 66) / 12)
                e.putalpha(Image.composite(e.getchannel('A'), Image.new('L', (size, size), 0), m).point(lambda v: int(v * max(0, fade))))
                c.alpha_composite(e)
            # A: はずんで → 小さく 消える
            if f < 46:
                bob = int(4 * math.sin(f / 3)) if f < 18 else 0
                sc = 1.0 if f < 24 else 1 - ease(min(1, (f - 24) / 22))
                place(c, A, sc, rot=0, alpha=1.0 if f < 34 else max(0, 1 - (f - 34) / 12), dy=bob)
            # しぶき: 44〜60
            if 44 <= f < 62:
                k = (f - 44) / 18
                b = burst.resize((int(size * (0.6 + 0.6 * k)),) * 2, Image.LANCZOS)
                b.putalpha(b.getchannel('A').point(lambda v: int(v * (1 - k))))
                c.alpha_composite(b, ((size - b.width) // 2, (size - b.height) // 2))
            # B: 48〜66 で 大きく（すこし ゆれて はずむ）
            if f >= 48:
                k = min(1, (f - 48) / 18)
                sc = 0.3 + 0.82 * ease(k) if f < 66 else 1.12 - 0.12 * min(1, (f - 66) / 6)
                place(c, B, sc, rot=(1 - ease(k)) * -12)
            c.convert('RGB').save(os.path.join(fd, f'f{f:03d}.png'))
        dst = os.path.join(OUT, f'evolve-{n}.mp4')
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-framerate', str(fps),
                        '-i', os.path.join(fd, 'f%03d.png'), '-vf', 'tpad=stop_mode=clone:stop_duration=1',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '26', '-movflags', '+faststart', dst], check=True)
        print('wrote', dst)


# =========================================================
# ボス撃破の 動画: 覚えた 字が 飛んで 当たり → 筆の ひとふりで ボスが 墨に とけ → 字が 金に かがやいて 空へ もどる
# =========================================================
FONT_CANDIDATES = ['/usr/share/fonts/opentype/ipafont-mincho/ipam.ttf', '/usr/share/fonts/truetype/ipafont-mincho/ipam.ttf',
                   '/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc']

def slash_art():
    a = Art(seed=88)
    a.stroke([(40, 420), (180, 300), (330, 180), (470, 70)], 46, INK, head=0.08, tail=0.4)
    return a

def do_defeat(grades, size=384, fps=24):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
    import imageio_ffmpeg
    font_path = next(p for p in FONT_CANDIDATES if os.path.exists(p))
    tmp = tempfile.mkdtemp()
    sp = os.path.join(tmp, 'slash.png')
    render([(slash_art(), sp)])
    slash = Image.open(sp).convert('RGBA').resize((size, size), Image.LANCZOS)
    paper = Image.new('RGBA', (size, size), (244, 239, 227, 255))
    grain = Image.effect_noise((size, size), 18).convert('L').point(lambda v: int(v * 0.18))
    paper = Image.composite(Image.new('RGBA', (size, size), (225, 218, 202, 255)), paper, grain)

    def glyph(ch, px, color):
        f = ImageFont.truetype(font_path, px)
        im = Image.new('RGBA', (int(px * 1.3), int(px * 1.3)), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((px * 0.15, px * 0.05), ch, font=f, fill=color)
        return im.filter(ImageFilter.GaussianBlur(0.6))   # すこし にじませる

    def ease(t):
        return t * t * (3 - 2 * t)

    for g in grades:
        data = json.load(open(os.path.join(ROOT, 'kanji', 'data', f'g{g}.json'), encoding='utf-8'))['kanji']
        rnd = random.Random(g)
        chars = [e['k'] for e in rnd.sample(data, 14)]
        boss = Image.open(os.path.join(OUT, f'boss-{g}-normal.webp')).convert('RGBA')
        bs = int(size * 0.78)
        boss = boss.resize((bs, bs), Image.LANCZOS)
        gray = ImageOps.grayscale(boss.convert('RGB')).convert('RGBA')
        gray.putalpha(boss.getchannel('A'))
        bx, by = (size - bs) // 2 + 20, size - bs - 10
        fd = tempfile.mkdtemp()
        T = 112
        hits = [22 + k * 6 for k in range(6)]       # 字が 当たる フレーム
        for f in range(T):
            c = paper.copy()
            # 墨だまり（とけはじめてから ひろがる）
            if f >= 60:
                k = min(1, (f - 60) / 24)
                pud = Image.new('L', (size, size), 0)
                cx, cy = bx + bs // 2, size - 26
                ImageDraw.Draw(pud).ellipse((cx - 150 * k, cy - 18 * k, cx + 150 * k, cy + 18 * k), fill=int(210 * (1 - max(0, (f - 96) / 16))))
                pud = pud.filter(ImageFilter.GaussianBlur(5))
                ink = Image.new('RGBA', (size, size), (29, 27, 25, 0)); ink.putalpha(pud)
                c.alpha_composite(ink)
            # ボス
            if f < 84:
                shake = 0
                for h in hits:
                    if 0 <= f - h < 4:
                        shake = (6 if (f - h) % 2 == 0 else -6)
                im = boss
                if f >= 60:   # 墨に とける: 色が ぬけ、下へ のびて うすく なる
                    k = (f - 60) / 24
                    im = Image.blend(boss, gray, min(1, k * 2))
                    hh = max(1, int(bs * (1 - 0.75 * ease(k))))
                    im = im.resize((int(bs * (1 + 0.25 * k)), hh), Image.LANCZOS)
                    im.putalpha(im.getchannel('A').point(lambda v: int(v * (1 - ease(k)))))
                    c.alpha_composite(im, (bx + (bs - im.width) // 2, by + bs - hh))
                else:
                    c.alpha_composite(im, (bx + shake, by + int(3 * math.sin(f / 4))))
                    if any(0 <= f - h < 3 for h in hits):   # 当たった ときに 朱く 光る
                        red = Image.new('RGBA', (bs, bs), (196, 61, 40, 0))
                        red.putalpha(boss.getchannel('A').point(lambda v: int(v * 0.35)))
                        c.alpha_composite(red, (bx + shake, by))
            # 飛んでくる 字（左から 右の ボスへ）
            for i, h in enumerate(hits):
                t0 = h - 10
                if t0 <= f < h:
                    k = (f - t0) / 10
                    gl = glyph(chars[i], 56, (29, 27, 25, 255))
                    x = int(-40 + (bx + bs * 0.45 + 40) * ease(k))
                    y = int(size * 0.5 - 60 * math.sin(k * math.pi) + (i % 3 - 1) * 30)
                    c.alpha_composite(gl, (x, y))
            # 筆の ひとふり（52〜60 で 左下から 右上へ 描かれ、70 まで のこる）
            if 52 <= f < 72:
                k = min(1, (f - 52) / 8)
                m = Image.new('L', (size, size), 0)
                ImageDraw.Draw(m).rectangle((0, int(size * (1 - k)), int(size * k), size), fill=255)
                s2 = slash.copy()
                fade = 1 - max(0, (f - 62) / 10)
                s2.putalpha(Image.composite(s2.getchannel('A'), Image.new('L', (size, size), 0), m).point(lambda v: int(v * fade)))
                c.alpha_composite(s2)
            # 字が 金に かがやいて 空へ もどる（72〜）
            if f >= 72:
                for i, ch in enumerate(chars[6:]):
                    t0 = 72 + i * 3
                    if f < t0:
                        continue
                    k = min(1, (f - t0) / 30)
                    gl = glyph(ch, 40 + (i % 3) * 8, (201, 162, 74, 255))
                    gl.putalpha(gl.getchannel('A').point(lambda v: int(v * (1 - max(0, (k - 0.7) / 0.3)))))
                    x = int(size * (0.06 + 0.11 * i) + 14 * math.sin(f / 5 + i))
                    y = int(size - 70 - (size - 40) * ease(k) - (i % 2) * 24)
                    c.alpha_composite(gl, (x, y))
                rs = random.Random(f)
                d = ImageDraw.Draw(c)
                for _ in range(10):   # 金の 火の粉
                    x, y = rs.random() * size, rs.random() * size * 0.8
                    r = 1.5 + rs.random() * 2.5
                    d.ellipse((x - r, y - r, x + r, y + r), fill=(201, 162, 74, 220))
            c.convert('RGB').save(os.path.join(fd, f'f{f:03d}.png'))
        dst = os.path.join(OUT, f'defeat-{g}.mp4')
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-framerate', str(fps),
                        '-i', os.path.join(fd, 'f%03d.png'), '-vf', 'tpad=stop_mode=clone:stop_duration=0.5',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '26', '-movflags', '+faststart', dst], check=True)
        print('wrote', dst)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    nums = [int(x) for x in sys.argv[2:]]
    if cmd == 'partner':
        do_partner(nums or range(5))
    elif cmd == 'boss':
        do_boss(nums or range(1, 7))
    elif cmd == 'evolve':
        do_evolve(nums or range(4))
    elif cmd == 'defeat':
        do_defeat(nums or range(1, 7))
    else:
        print(__doc__ or 'usage: partner | boss | evolve')
