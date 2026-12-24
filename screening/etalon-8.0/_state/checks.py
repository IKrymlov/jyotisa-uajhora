"""Автоматичні перевірки еталона: python etalon-8.0/_state/checks.py whole | traced. Код 0 — зелена; останній рядок — підсумок."""
import collections, json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shots

ROOT = HERE.parent
HOW = {'readme': False}


def check_whole():
    return shots.check_whole(ROOT, **HOW)


def untraced():
    """{тека: [файли, що не такі, як у джерелі]}; скільки екранів звідки"""
    bad, n = collections.defaultdict(list), collections.Counter()
    source = {(r['folder'], r['stem']): r['source'] for r in shots.table(ROOT / 'sources.csv')}
    for d in shots.folders(ROOT):
        here = collections.defaultdict(set)
        for f in d.iterdir():
            here[shots.NAME.fullmatch(f.name)[1]].add(f.name)
        for stem, names in sorted(here.items()):
            v = source.pop((d.name, stem), None)
            if not v:
                bad[d.name].append(f'{stem}: джерела не названо'); continue
            n[v] += 1
            at = ROOT.parent / v / d.name
            there = {f.name for f in at.iterdir() if (m := shots.NAME.fullmatch(f.name)) and m[1] == stem} if at.is_dir() else set()
            bad[d.name] += [f'{x}: є лише в одному місці' for x in sorted(names ^ there)]
            bad[d.name] += [f'{x}: не той, що в {v}' for x in sorted(names & there) if (d / x).read_bytes() != (at / x).read_bytes()]
    for d, stem in source:
        bad[d].append(f'{stem}: названо в sources.csv, а файлів немає')
    return {k: v for k, v in bad.items() if v}, n


def check_traced():
    bad, n = untraced()
    for d, why in bad.items():
        print(f'{d}: ' + '\n    '.join(why))
    shots.need(not bad, f'не з джерела: {shots.short(w for v in bad.values() for w in v)}')
    said = json.loads((ROOT / 'etalon.json').read_text('utf-8'))
    png = sum(len(list(d.glob('*.png'))) for d in shots.folders(ROOT))
    shots.need((said['png'], said['txt'], said['screens_from_alt']) == (png, len(shots.screens(ROOT)), n['7.6.6']), 'etalon.json: лічильники не ті')
    for v in ('8.0.0', '7.6.6'):
        for f in (ROOT / '_src' / v).iterdir():
            at = ROOT.parent / v / ('_ini' if f.suffix == '.ini' else '') / f.name
            shots.need(at.is_file() and at.read_bytes() == f.read_bytes(), f'_src/{v}/{f.name} — не той, що в {v}')
    return f'екранів {sum(n.values())}: ' + ', '.join(f'із {v} {c}' for v, c in sorted(n.items(), reverse=True)) + f'; знімків {png}, усі — точні копії'

CHECKS = {n[6:]: f for n, f in list(globals().items()) if n.startswith('check_')}

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
        sys.exit('перевірки: ' + ', '.join(CHECKS))
    try:
        print(CHECKS[sys.argv[1]]())
    except shots.Red as x:
        print(f'ЧЕРВОНА: {x}'); sys.exit(1)
