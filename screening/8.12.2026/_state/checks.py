"""Автоматичні перевірки: python 8.12.2026/_state/checks.py drift | ready | capture | compare. Код 0 — зелена; останній рядок — підсумок."""
import collections, json, os, pathlib, re, stat, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shots

ROOT = HERE.parent
REF, OLD = ROOT.parent / '8.11.2026', ROOT.parent / '8.9.2026'
HOW = {'inis': ('jhora-uk.ini',)}                                          # у копії після проходу прибрано особистий ключ; решту рядків звіряє capture
OTHER_LINES = {'tab-1-0/33296', 'tab-1-0/33297', 'tab-4-2/btn-4-2-1001', 'tab-7/btn-7-1052'}   # значення перейшло межу: «-» → «0.00%», інша накшатра
NOT_SHIPPED = ('bin/jhora.exe.orig-backup', '.gitattributes', '.gitignore')


def homes():
    shots.need('JHORA8UA2026_HOME' in os.environ, 'не задано JHORA8UA2026_HOME — теку програми')
    app = pathlib.Path(os.environ['JHORA8UA2026_HOME'])
    return app, app.parents[2] / 'Screening' / f'JHora_{ROOT.name}'


def check_drift():
    found = shots.pairs(OLD, REF, pictures=False)
    n = collections.Counter(c for c, _ in found.values())
    other = {f'{d.split(" ")[0]}/{s}' for (d, s), (c, _) in found.items() if c not in ('same', 'values')}
    shots.need(other == OTHER_LINES, f'інші рядки не там, де названо: {shots.short(other ^ OTHER_LINES)}')
    a, b, far = shots.screens(OLD), shots.screens(REF), {}
    for k in a:
        if k[0].startswith('tab-1-0 ') and k[1] == 'tab-1-0':
            for p, _, moved in shots.changed(a[k], b[k])[0]:
                if m := re.match(r'\d+,\d+\tLV\t(Сонце|Місяць|Марс|Меркурій|Юпітер|Венера|Сатурн|Раху|Кету)\b', p):
                    far[m[1]] = max([shots.shift(*x) for x in moved if x[0] == 'кут'], default=0)
    shots.need(far and max(far.values()) <= 0.5, f'ґрахи зсунулися більше, ніж дає 2.10.04: {far}')
    return f'екранів {len(found)}: тотожні {n["same"]}, лише інші числа {n["values"]}, названо {len(other)}; ґрахи в D-1 не далі {max(far.values()):.2f}″'


def lines(path, drop):
    return [x for x in path.read_bytes().splitlines() if not x.startswith(drop)]


def check_ready():
    app, build = homes()
    shots.need(build.is_dir(), f'збірки для знімання немає: {build.name}')
    tree = lambda at: {p.relative_to(at).as_posix(): p for d, _, names in os.walk(at, followlinks=True) for p in (pathlib.Path(d) / n for n in names)}
    mine, theirs = tree(build), {n: p for n, p in tree(app).items() if not n.startswith(('data/', '.git/', 'test-data/')) and n not in NOT_SHIPPED}
    inis = {'jhcore/jhora.ini', 'jhcore/jhora-uk.ini'}
    charts = sorted(n for n in mine if n.startswith('test-data/'))
    shots.need(charts == ['test-data/ref2030.jhd'], f'у test-data має бути лише ref2030.jhd: {shots.short(charts)}')
    apart = sorted((mine.keys() - set(charts)) ^ theirs.keys())
    shots.need(not apart, f'склад не той, що в програми: {shots.short(apart)}')
    other = [n for n in sorted(theirs.keys() - inis) if mine[n].stat().st_size != theirs[n].stat().st_size or shots.sha(mine[n]) != shots.sha(theirs[n])]
    shots.need(not other and shots.sha(mine[charts[0]]) == shots.sha(app / charts[0]), f'файли не ті, що в програми: {shots.short(other or charts)}')
    shots.need(lines(mine['jhcore/jhora.ini'], b'JHoraDirectory=') == lines(REF / '_ini' / 'jhora.ini', b'JHoraDirectory='), 'jhora.ini не той, що в проході 8.11.2026')
    shots.need(f'JHoraDirectory={build}'.encode() in mine['jhcore/jhora.ini'].read_bytes().splitlines(), 'JHoraDirectory веде не в цю збірку')
    shots.need(lines(mine['jhcore/jhora-uk.ini'], b'ApiKey=') == lines(REF / '_ini' / 'jhora-uk.ini', b'ApiKey='), 'jhora-uk.ini не той, що в проході 8.11.2026')
    free = [n for n, p in mine.items() if p.stat().st_mode & stat.S_IWRITE]
    shots.need(not free, f'не лише для читання: {shots.short(free)}')
    return f'файлів {len(mine)}, програма {shots.sha(mine["bin/jhora-uk.exe"])[:8]}, бібліотека {shots.sha(mine["bin/jhora-uk-ui.dll"])[:8]}; можна знімати'


def check_capture():
    shots.need((ROOT / 'index.csv').is_file(), 'ще не знято')
    said = shots.check_whole(ROOT, **HOW)
    app, build = homes()
    meta = json.loads((ROOT / 'screening.json').read_text('utf-8'))
    shots.need(meta['exe_sha256'] == shots.sha(app / 'bin' / 'jhora-uk.exe'), 'знято іншу програму, ніж чинна')
    shots.need(shots.sha(build / 'bin' / 'jhora-uk-ui.dll') == shots.sha(app / 'bin' / 'jhora-uk-ui.dll'), 'знято з іншою бібліотекою, ніж чинна')
    key = lines(ROOT / '_ini' / 'jhora-uk.ini', b'ApiKey=')
    shots.need(key == lines(REF / '_ini' / 'jhora-uk.ini', b'ApiKey='), '_ini/jhora-uk.ini: налаштування не ті, що в точці відліку')
    shots.need(not re.search(rb'(?m)^ApiKey=\S', (ROOT / '_ini' / 'jhora-uk.ini').read_bytes()), '_ini/jhora-uk.ini: лишився особистий ключ')
    have, want = ({(r['folder'], r['name'], r['status'].split(':')[0]) for r in shots.table(x / 'index.csv')} for x in (ROOT, REF))
    shots.need(have == want, f'команди не ті, що в точці відліку: {shots.short(sorted("/".join(x) for x in have ^ want))}')
    return said + f'; програма {meta["exe_sha256"][:8]}'


def compare():
    found = shots.pairs(REF, ROOT)
    return found, *shots.explained(found, HERE / 'explained.toml')


def check_compare():
    shots.need((ROOT / 'index.csv').is_file(), 'ще не знято')
    found, why, open_, idle = compare()
    for k, w in why.items():
        print(f'{k[0]} / {k[1]}: {w}')
    for code, kind, what in open_:
        print(f'НЕ ПОЯСНЕНО {code} [{kind}]: {what}')
    shots.need(not open_, f'не пояснено екранів {len(open_)}: {shots.short(c for c, _, _ in open_)}')
    shots.need(not idle, f'причини без різниці: {shots.short(idle)}')
    return f'екранів {len(found)}: тотожні {len(found) - len(why)}, пояснено {len(why)}'

CHECKS = {n[6:]: f for n, f in list(globals().items()) if n.startswith('check_')}

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
        sys.exit('перевірки: ' + ', '.join(CHECKS))
    try:
        print(CHECKS[sys.argv[1]]())
    except shots.Red as x:
        print(f'ЧЕРВОНА: {x}'); sys.exit(1)
