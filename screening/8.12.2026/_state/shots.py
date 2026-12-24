r"""Знімки екранів одного проходу: чи вони цілі й чим відрізняються від іншого проходу. Програма не запускається, файли лише читаються.

whole(root)       {тека: [вади]}; порожньо — кожна виконана команда має знімок і текст, зайвого немає, README каже правду, налаштування не змінилися
numbers(a, b)     різні мови: порівнюються самі числа екрана, без порядку
pairs(a, b)       та сама мова: рядок із рядком; де текст той самий — ще й знімок, точка в точку
explained(...)    кожна різниця має причину в explained.toml, а кожна причина — свою різницю"""
import collections, concurrent.futures, csv, difflib, fnmatch, hashlib, json, pathlib, re, tomllib

NAME = re.compile(r'(.*?)(\.dlg[^.]*|\.bottom)?\.(png|txt)', re.I)
NUM = re.compile(r'(?<![^\W_])[-+]?\d+(?:[.,]\d+)?(?!-?[^\W\d_])')          # не з частини слова: «D-9», «1-й» — підписи
SIGNS = 'Ar Ta Ge Cn Le Vi Li Sc Sg Cp Aq Pi'.split()
VALUE = re.compile(rf"(\d+) ({'|'.join(SIGNS)}) (\d+)' (\d+(?:\.\d+)?)\"|(\d{{1,3}}):(\d\d):(\d\d(?:\.\d+)?)|\d+(?:\.\d+)?")
BUILD = re.compile(r'(?i)[a-z]:\\Screening\\[^\\\t]+')                      # тека збірки у вікні: у кожного проходу своя, не різниця


class Red(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Red(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def folders(root):
    return sorted(d for d in root.iterdir() if d.is_dir() and d.name[0] not in '_.')


def screens(root):
    """{(тека, екран): текст екрана}"""
    return {(d.name, f.stem): f for d in folders(root) for f in d.glob('*.txt')}


def text(path):
    return path.read_bytes().decode('utf-8-sig', 'replace').splitlines()


def short(names, n=6):
    names = list(names)
    return ', '.join(map(str, names[:n])) + (f' … і ще {len(names) - n}' if names[n:] else '')


# ---------- цілість
def whole(root, silent=(), readme=True, inis=()):
    """silent — теки, де тексту вікна може не бути; inis — копії ini, свідомо змінені після проходу"""
    bad = collections.defaultdict(list)
    rows = table(root / 'index.csv')
    known = {(r['folder'], r['name']): r['status'] for r in rows} | {('start Початковий екран', 'start'): 'ok'}
    if len(known) != len(rows) + 1:
        bad[''].append('index.csv: одна команда двічі')
    have = collections.defaultdict(set)
    for d in folders(root):
        for f in d.iterdir():
            m = NAME.fullmatch(f.name)
            if not m or (d.name, m[1]) not in known:
                bad[d.name].append(f'зайвий файл {f.name}'); continue
            have[d.name, m[1]].add((m[2] or '') + '.' + m[3].lower())
            if m[3].lower() == 'png':
                with open(f, 'rb') as p:
                    head = p.read(8); p.seek(-min(12, f.stat().st_size), 2); tail = p.read()
                if head != b'\x89PNG\r\n\x1a\n' or tail[4:8] != b'IEND':
                    bad[d.name].append(f'знімок не цілий: {f.name}')
            elif not any(re.match(r'\d+,\d+\t', x) for x in text(f)) and '*' not in silent:
                bad[d.name].append(f'порожній текст: {f.name}')
    for (d, n), status in known.items():
        if status == 'ok' and not {'.png', '.txt'} <= have[d, n]:
            bad[d].append(f'немає знімка або тексту: {n}')
    if readme:
        said = {m[1]: int(m[2]) for m in re.finditer(r'^\| `(.+?)` \| \d+ \| (\d+) \|$', (root / 'README.md').read_text('utf-8-sig'), re.M)}
        for d in folders(root):
            if said.get(d.name) != (n := len(list(d.glob('*.png')))):
                bad[d.name].append(f'README: знімків {said.get(d.name)}, насправді {n}')
        meta = json.loads((root / 'screening.json').read_text('utf-8'))
        if meta.get('capture_code') != 0 or not meta.get('ini_unchanged') or meta.get('ini_before') != meta.get('ini_after'):
            bad[''].append('screening.json: прохід не дійшов кінця або налаштування змінилися')
        for path, s in meta.get('ini_before', {}).items():
            name = path.rsplit('\\', 1)[-1]
            if name not in inis and sha(root / '_ini' / name) != s:
                bad[''].append(f'_ini/{name} — не той, з яким знято')
    return {k: v for k, v in bad.items() if v}


def tally(root):
    n = collections.Counter(r['status'].split(':')[0] for r in table(root / 'index.csv'))
    return (f'тек {len(folders(root))}, знімків {sum(len(list(d.glob("*.png"))) for d in folders(root))}, команд {sum(n.values())}: '
            + ', '.join(f'{k} {v}' for k, v in sorted(n.items())))


def check_whole(root, **how):
    bad = whole(root, **how)
    for d, why in bad.items():
        print(f'{d or "прохід"}: ' + '\n    '.join(why))
    need(not bad, f'вад {sum(map(len, bad.values()))}: {short(w for v in bad.values() for w in v)}')
    return tally(root)


# ---------- порівняння
def counts(path):
    """числа екрана: намальоване у вікні й елементи керування окремо; назви вікон і рядок стану — не розрахунок"""
    out, part = {'gdi': collections.Counter(), 'ctl': collections.Counter()}, None
    for line in text(path):
        if line.startswith('# '):
            part = {'# GDI': 'gdi', '# CONTROLS': 'ctl'}.get(line.strip(), part); continue
        cells = line.split('\t')
        if not part or line.startswith('## ') or len(cells) < 2:
            continue
        if part == 'ctl':
            if cells[1].startswith(('Afx:', 'msctls_statusbar')) or len(cells) < 3:
                continue
            cells = cells[1:]
        if 'Jagannatha Hora' not in (said := '\t'.join(cells[1:])):
            out[part].update(m.replace(',', '.') for m in NUM.findall(said))
    return out


def numbers(a, b):
    """{екран: (клас, подробиця)}: same — числа ті самі; words — зайві лише в новому (числа з перекладу); rows — ті самі списки,
    у вікні видно інший їх шмат; other — решта, потрібна причина"""
    ia, ib, out = screens(a), screens(b), {}
    for k in sorted(ia.keys() | ib.keys()):
        if k not in ia or k not in ib:
            out[k] = 'only', f'лише в {(a if k in ia else b).name}'; continue
        x, y = counts(ia[k]), counts(ib[k])
        lost = {p: x[p] - y[p] for p in x}
        out[k] = ('same', '') if x == y else ('words', '') if not any(lost.values()) else ('rows', '') if x['ctl'] == y['ctl'] else \
            ('other', 'немає: ' + short(sorted(lost['ctl'] + lost['gdi'])))
    return out


def lines(path):
    """рядки без того, що в кожного проходу своє: клас головного вікна й тека збірки"""
    return [BUILD.sub('ЗБІРКА', x) for x in text(path) if '\tAfx:' not in x]


def values(line):
    """рядок без чисел і самі числа: довгота й час — у секундах"""
    out = []

    def take(m):
        out.append(('кут', (SIGNS.index(m[2]) * 30 + int(m[1])) * 3600 + int(m[3]) * 60 + float(m[4])) if m[2] else
                   ('час', int(m[5]) * 3600 + int(m[6]) * 60 + float(m[7])) if m[5] else ('число', float(m[0])))
        return '#'
    return VALUE.sub(take, re.sub(r'^\d+,\d+\t', '', line)), out


def shift(kind, x, y):
    turn = {'кут': 1296000, 'час': 86400}.get(kind)
    return min(abs(x - y), turn - abs(x - y)) if turn else abs(x - y)


def changed(a, b):
    """(пари рядків з іншими числами, рядки лише в a, лише в b)"""
    x, y = lines(a), lines(b)
    if x == y:
        return [], [], []
    mx, my, pairs, gone, new = [values(i) for i in x], [values(i) for i in y], [], [], []
    for tag, i0, i1, j0, j1 in difflib.SequenceMatcher(None, [m[0] for m in mx], [m[0] for m in my], autojunk=False).get_opcodes():
        if tag != 'equal':
            gone += x[i0:i1]; new += y[j0:j1]; continue
        pairs += [(p, q, [(k, u, v) for (k, u), (_, v) in zip(mv[1], nv[1]) if u != v])
                  for p, q, mv, nv in zip(x[i0:i1], y[j0:j1], mx[i0:i1], my[j0:j1]) if mv[1] != nv[1] or p != q]
    return pairs, gone, new


def same_picture(a, b):
    from PIL import Image, ImageChops
    with Image.open(a) as x, Image.open(b) as y:
        return x.size == y.size and ImageChops.difference(x.convert('RGB'), y.convert('RGB')).getbbox() is None


def pairs(a, b, pictures=True):
    """{екран: (клас, подробиця)}: same · values — ті самі рядки, інші числа · text — інші рядки · look — текст той самий, знімок інший · only"""
    ia, ib, out = screens(a), screens(b), {}
    for k in sorted(ia.keys() | ib.keys()):
        if k not in ia or k not in ib:
            out[k] = 'only', f'лише в {(a if k in ia else b).name}'; continue
        num, gone, new = changed(ia[k], ib[k])
        example = (*(f'{p.split(chr(9), 1)[-1]} → {q.split(chr(9), 1)[-1]}' for p, q, _ in num[:1]), *(f'− {x}' for x in gone[:1]), *(f'+ {x}' for x in new[:1]))
        out[k] = ('text', f'рядків зникло {len(gone)}, з\'явилося {len(new)}, інших чисел у рядках {len(num)}: {" | ".join(example)}'[:400]) if gone or new else \
            ('values', f'рядків з іншими числами {len(num)}: {example[0]}'[:400]) if num else ('same', '')
    if pictures:
        def look(k):
            shown = lambda root: {f.name: f for f in (root / k[0]).glob('*.png') if NAME.fullmatch(f.name)[1] == k[1]}
            x, y = shown(a), shown(b)
            return k, sorted(x.keys() ^ y.keys()) + [n for n in x.keys() & y.keys() if not same_picture(x[n], y[n])]
        quiet = [k for k, (c, _) in out.items() if c == 'same' and text(ia[k]) and not any(BUILD.search(x) for x in text(ia[k]))]
        with concurrent.futures.ThreadPoolExecutor(6) as ex:
            out.update({k: ('look', f'текст той самий, знімок інший: {short(n)}') for k, n in ex.map(look, quiet) if n})
    return out


def explained(found, path, quiet=('same',)):
    """{екран: причина} для кожної різниці; причини — [[cause]] screens = «тека/екран» із *, why = «чому»"""
    causes = tomllib.loads(path.read_text('utf-8')).get('cause', [])
    used, out, open_ = set(), {}, []
    for k, (c, what) in found.items():
        if c in quiet:
            continue
        code = f'{k[0].split(" ")[0]}/{k[1]}'
        hit = next((n for n, x in enumerate(causes) if any(fnmatch.fnmatchcase(code, s) for s in x['screens'].split()) and c in x.get('kind', c).split()), None)
        if hit is None:
            open_.append((code, c, what))
        else:
            used.add(hit); out[k] = causes[hit]['why']
    return out, open_, [x['screens'] for n, x in enumerate(causes) if n not in used]
