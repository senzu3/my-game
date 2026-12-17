# 漢字の部屋: いただいた イラスト（tools/kanji_src/art/）から 相棒と ボスを 切り出して kanji/img/ に 書き出す
#
# つかいかた:
#   .venv-art/bin/python tools/cut_kanji_art.py            # 相棒5段階・ボス18枚
#   .venv-art/bin/python tools/make_kanji_brush_art.py evolve   # そのあと 進化の 動画を つくりなおす
#
# 切り抜きかた:
#   紙（明るい ところ）ほど 透明に、墨（暗い ところ）ほど 不透明に する。さらに まわりを だ円で ぼかす。
#   こうすると 墨の 形に そって 切れて、和紙の 背景に そのまま なじむ。
import math, os, random, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'tools', 'kanji_src', 'art')
OUT = os.path.join(ROOT, 'kanji', 'img')
SIZE = 512
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 切り出す 場所（左, 上, 右, 下）と だ円ぼかしの 強さ
BOSS_BOX = {
    1: (50, 878, 208, 1006),     # すみだま
    2: (655, 826, 832, 958),     # かみくいむし
    3: (228, 868, 452, 1066),    # すずりがに
    4: (440, 812, 692, 1122),    # まきものへび
    5: (92, 56, 762, 802),       # すみおに
    6: (628, 598, 858, 808),     # やみがらす
}
PARTNER_BOX = (88, 196, 822, 972)
# 進化の 資料（5形態が 横に ならんだ 1まい）から 切り出す 場所。下の 文字（第一形態 など）は 入れない
SHEET = 'partner-evo-sheet.webp'
SHEET_BOX = [
    (14, 398, 222, 642),     # 第一形態（幼獣）
    (196, 250, 508, 642),    # 第二形態（成獣）
    (462, 165, 792, 642),    # 第三形態（霊獣）
    (748, 126, 1044, 642),   # 第四形態（半龍）
    (1012, 36, 1336, 642),   # 第五形態（龍）
]

def cutout(img, box, lo=28, hi=95, feather=0.16):
    """box を 切り出し、紙を 透明に、ふちを だ円で ぼかす"""
    im = img.crop(box).convert('RGBA')
    w, h = im.size
    lum = ImageOps.grayscale(im)
    dark = lum.point(lambda v: max(0, min(255, int((255 - v - lo) * 255 / (hi - lo)))))
    # 朱・金の 色の ところは 明るくても のこす
    r, g, b, _ = im.split()
    sat = ImageChops.subtract(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 45 else 0).filter(ImageFilter.GaussianBlur(1))
    a = ImageChops.lighter(dark, sat)
    # まわりを だ円で ぼかす
    m = Image.new('L', (w, h), 0)
    fx, fy = w * feather, h * feather
    ImageDraw.Draw(m).ellipse((fx * 0.3, fy * 0.3, w - fx * 0.3, h - fy * 0.1), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(min(w, h) * feather * 0.5))
    a = ImageChops.multiply(a, m)
    im.putalpha(a)
    return im

def to_square(im, scale=1.0, margin=0.04):
    w, h = im.size
    side = int(max(w, h) / scale * (1 + margin * 2))
    sq = Image.new('RGBA', (side, side), (0, 0, 0, 0))
    sq.alpha_composite(im, ((side - w) // 2, side - h - int(side * margin)))
    return sq.resize((SIZE, SIZE), Image.LANCZOS)

def save(im, name):
    path = os.path.join(OUT, name)
    im.save(path, 'WEBP', quality=88)
    print('wrote', path)

# ---------- ボス ----------
def splatter(size, seed, n=9):
    rnd = random.Random(seed)
    lay = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    w, h = size
    for _ in range(n):
        x, y = rnd.random() * w, rnd.random() * h * 0.6
        r = (0.01 + 0.025 * rnd.random()) * w
        d.ellipse((x - r, y - r, x + r, y + r), fill=(29, 27, 25, 230))
    return lay.filter(ImageFilter.GaussianBlur(1))

def hurt(im, seed):
    """ダメージ: かたむいて、赤く 光り、墨が 飛ぶ"""
    w, h = im.size
    big = Image.new('RGBA', (int(w * 1.3), int(h * 1.2)), (0, 0, 0, 0))
    big.alpha_composite(im.rotate(-10, resample=Image.BICUBIC, expand=False), (int(w * 0.15), int(h * 0.2)))
    red = Image.new('RGBA', big.size, (196, 61, 40, 0))
    red.putalpha(big.getchannel('A').point(lambda v: int(v * 0.14)))
    big.alpha_composite(red)
    big.alpha_composite(splatter(big.size, seed))
    return big

def down(im):
    """倒れた: つぶれて 色が ぬけ、墨だまりに しずむ"""
    w, h = im.size
    sq = ImageOps.grayscale(im.convert('RGB')).convert('RGBA')
    sq.putalpha(im.getchannel('A'))
    sq = sq.resize((int(w * 1.15), int(h * 0.48)), Image.LANCZOS)
    big = Image.new('RGBA', (int(w * 1.4), int(h * 0.8)), (0, 0, 0, 0))
    pud = Image.new('L', big.size, 0)
    ImageDraw.Draw(pud).ellipse((big.width * 0.05, big.height * 0.62, big.width * 0.95, big.height * 0.98), fill=200)
    pud = pud.filter(ImageFilter.GaussianBlur(big.width * 0.02))
    ink = Image.new('RGBA', big.size, (29, 27, 25, 0))
    ink.putalpha(pud)
    big.alpha_composite(ink)
    big.alpha_composite(sq, ((big.width - sq.width) // 2, big.height - sq.height - int(big.height * 0.1)))
    return big

def do_boss():
    src = Image.open(os.path.join(SRC, 'bosses-ref.webp')).convert('RGB')
    for g, box in BOSS_BOX.items():
        im = cutout(src, box, feather=0.12 if g != 5 else 0.1)
        save(to_square(im), f'boss-{g}-normal.webp')
        save(to_square(hurt(im, g)), f'boss-{g}-hurt.webp')
        save(to_square(down(im)), f'boss-{g}-down.webp')

# ---------- 相棒 ----------
# いまは 1まいの 絵から 5段階を つくる（大きさと、うしろの 円相・雲・宝珠で 見わける）。
# 段階ごとの 絵が できたら tools/kanji_src/art/partner-<段階>.webp を おけば そちらを つかう。
PARTNER_SCALE = [0.62, 0.78, 0.88, 0.94, 1.0]

def partner_extras(stage):
    """段階の かざり（筆の 絵）を PNG で つくる。なければ None"""
    if stage < 2:
        return None
    import make_kanji_brush_art as B
    a = B.Art(seed=90 + stage)
    if stage >= 2:   # 円相
        pts = [(256 + math.cos(t) * 226, 250 + math.sin(t) * 214) for t in [math.radians(-110 + k * 21) for k in range(17)]]
        a.stroke(pts, 22, B.INK, head=0.03, tail=0.35, op=0.55)
    if stage >= 3:   # 足もとの 雲
        B.cloud(a, 120, 470, 0.9, op=0.8)
        B.cloud(a, 400, 474, 0.95, op=0.8)
    if stage >= 4:   # 朱の 宝珠と 金の 火の粉
        a.dot(70, 80, 26, B.RED, filt='edge')
        for k in range(7):
            ang = -2.2 + k * 0.45
            a.stroke([(70 + math.cos(ang) * 28, 80 + math.sin(ang) * 28), (70 + math.cos(ang) * 52, 80 + math.sin(ang) * 52 - 10)], 5, B.RED, dry=False)
        rnd = random.Random(4)
        for _ in range(16):
            a.dot(30 + rnd.random() * 450, 30 + rnd.random() * 300, 3 + rnd.random() * 4, B.GOLD)
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), f'ex{stage}.png')
    B.render([(a, p)])
    return Image.open(p).convert('RGBA')

def do_partner():
    sheet = os.path.join(SRC, SHEET)
    if os.path.exists(sheet):   # 進化の 資料が あれば、5形態を そこから 切り出す
        src = Image.open(sheet).convert('RGB')
        for st, box in enumerate(SHEET_BOX):
            im = cutout(src, box, feather=0.1)
            save(to_square(im, PARTNER_SCALE[st]), f'partner-{st}.webp')
        return
    base = None
    for st in range(5):
        own = os.path.join(SRC, f'partner-{st}.webp')
        if os.path.exists(own):   # 段階ごとの 絵が あれば それを つかう
            im = cutout(Image.open(own).convert('RGB'), (0, 0) + Image.open(own).size)
            save(to_square(im, PARTNER_SCALE[st]), f'partner-{st}.webp')
            continue
        if base is None:
            base = cutout(Image.open(os.path.join(SRC, 'partner-ref.webp')).convert('RGB'), PARTNER_BOX, feather=0.14)
        dog = to_square(base, PARTNER_SCALE[st])
        ex = partner_extras(st)
        if ex is not None:
            out = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
            out.alpha_composite(ex.resize((SIZE, SIZE), Image.LANCZOS))
            out.alpha_composite(dog)
            dog = out
        save(dog, f'partner-{st}.webp')


if __name__ == '__main__':
    what = sys.argv[1:] or ['boss', 'partner']
    if 'boss' in what:
        do_boss()
    if 'partner' in what:
        do_partner()
