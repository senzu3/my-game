#!/usr/bin/env python3
# 例文の よみ を、形態素解析（MeCab + UniDic）と くらべて、あやしい ものを 一覧にする
#
# じゅんび（いちどだけ）:
#   python3 -m venv .venv-ja && .venv-ja/bin/pip install fugashi unidic-lite
# つかいかた:
#   .venv-ja/bin/python -I tools/check_yomi.py
#
# 出てくる もの:
#   ことばの途中で切れている … 「[密]林」のように 1つの ことばの 途中で [ ] を切っている。
#                              読み上げで「みつ＋はやし」のように 読まれてしまうので、ことば全体を [ ] に入れる。
#   よみがちがう             … MeCab の よみ と ちがう。MeCab の まちがい（「七月」→「なながつ」など）も 多いので、
#                              1つずつ 目で たしかめる。
# エラーで 止めたりは しない（報告だけ）。
import os, re, sys
import fugashi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'tools', 'kanji_src', 'sentences')
KANJI = re.compile(r'[㐀-鿿々]')
tagger = fugashi.Tagger()
k2h = lambda s: ''.join(chr(ord(c) - 0x60) if 'ァ' <= c <= 'ヶ' else c for c in s)


def check_part(part):
    text, _, yy = part.rpartition('=')
    y = yy.partition(':')[0]
    m = re.fullmatch(r'([^\[\]]*)\[([^\[\]]+)\]([^\[\]]*)', text.strip())
    if not m:
        return None
    pre, word, post = m.groups()
    plain = pre + word + post
    a, b = len(pre), len(pre) + len(word)
    pos, reading, split = 0, '', False
    for w in tagger(plain):
        s, e = pos, pos + len(w.surface)
        pos = e
        if e <= a or s >= b:
            continue
        # [ ] の外に はみ出た ぶぶんに 漢字が あれば、ことばの途中で 切れている
        if (s < a and KANJI.search(plain[s:a])) or (e > b and KANJI.search(plain[b:e])):
            split = True
        reading += k2h(w.feature.kana or w.surface)
    if split:
        return 'ことばの途中で切れている'
    if reading != y:
        return f'よみがちがう（MeCab={reading}）'
    return None


def main():
    n = 0
    for g in range(1, 7):
        path = os.path.join(SRC, f'g{g}.txt')
        if not os.path.exists(path):
            continue
        for line in open(path, encoding='utf-8'):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            k, rest = line.split(None, 1)
            for part in rest.split(' / '):
                why = check_part(part.strip())
                if why:
                    n += 1
                    print(f'{g}年\t{k}\t{part.strip()}\t{why}')
    print(f'あやしい もの {n}件（目で たしかめてください）', file=sys.stderr)


if __name__ == '__main__':
    main()
