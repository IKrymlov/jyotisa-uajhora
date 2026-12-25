"""Автоматичні перевірки: python 8.12.2026/_state/checks.py ready | capture | compare (і look — довідково, не перевірка). Код 0 — зелена; останній рядок — підсумок."""
import json, os, pathlib, re, stat, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shots

ROOT = HERE.parent
PLAIN, ORIG = ROOT.parent / f'{ROOT.name}-nodll', ROOT.parent / f'{ROOT.name}-orig'   # без бібліотеки · авторський jhora.exe
LAST = ROOT.parent / '8.11.2026'                                           # прохід 04.12: інші налаштування, тож лише перелік команд і тек
HOW = {}
PASSES = {ROOT: ('', 'jhora-uk.exe'), PLAIN: ('-nodll', 'jhora-uk.exe'), ORIG: ('-orig', 'jhora.exe')}      # прохід: (суфікс збірки, програма)
DIST_INI = ROOT.parents[4] / 'Holidates' / 'jyotisa-uajhora' / 'etc' / 'v8.11' / 'uk_exe' / 'jhora8uk' / 'jhcore'      # налаштування поставки
AS_ORIGINAL = {b'SahamaNilakantha': b'0', b'OriginalJHoraLagna': b'1'}     # слово автора: скринінг іде з лаґною й сахамами оригіналу, інакше зсув лаґни на Δψ дає хибні різниці
NOT_SHIPPED = ('bin/jhora.exe.orig-backup', '.gitattributes', '.gitignore')


def homes():
    shots.need('JHORA8UA2026_HOME' in os.environ, 'не задано JHORA8UA2026_HOME — теку програми')
    app = pathlib.Path(os.environ['JHORA8UA2026_HOME'])
    return app, app.parents[2] / 'Screening' / f'JHora_{ROOT.name}', pathlib.Path(os.environ.get('JHORA_UA_DIST_INI', DIST_INI))


def lines(path, drop):
    return [x for x in path.read_bytes().splitlines() if not x.startswith(drop)]


def ready(app, build, dist, dll):
    shots.need(build.is_dir(), f'збірки для знімання немає: {build.name}')
    tree = lambda at: {p.relative_to(at).as_posix(): p for d, _, names in os.walk(at, followlinks=True) for p in (pathlib.Path(d) / n for n in names)}
    mine, theirs = tree(build), {n: p for n, p in tree(app).items() if not n.startswith(('data/', '.git/', 'test-data/')) and n not in NOT_SHIPPED}
    if not dll:
        theirs.pop('bin/jhora-uk-ui.dll')
    inis = {'jhcore/jhora.ini', 'jhcore/jhora-uk.ini'}
    charts = sorted(n for n in mine if n.startswith('test-data/'))
    shots.need(charts == ['test-data/ref2030.jhd'], f'{build.name}: у test-data має бути лише ref2030.jhd: {shots.short(charts)}')
    apart = sorted((mine.keys() - set(charts)) ^ theirs.keys())
    shots.need(not apart, f'{build.name}: склад не той, що в програми: {shots.short(apart)}')
    other = [n for n in sorted(theirs.keys() - inis) if mine[n].stat().st_size != theirs[n].stat().st_size or shots.sha(mine[n]) != shots.sha(theirs[n])]
    shots.need(not other and shots.sha(mine[charts[0]]) == shots.sha(app / charts[0]), f'{build.name}: файли не ті, що в програми: {shots.short(other or charts)}')
    shots.need(lines(mine['jhcore/jhora.ini'], b'JHoraDirectory=') == lines(dist / 'jhora.ini', b'JHoraDirectory='), f'{build.name}: jhora.ini не той, що в поставці')
    shots.need(f'JHoraDirectory={build}'.lower().encode() in mine['jhcore/jhora.ini'].read_bytes().lower().splitlines(), 'JHoraDirectory веде не в цю збірку')
    free = [n for n, p in mine.items() if p.stat().st_mode & stat.S_IWRITE]
    shots.need(not free, f'{build.name}: не лише для читання: {shots.short(free)}')
    uk = mine['jhcore/jhora-uk.ini'].read_bytes()
    drop = (b'ApiKey=', b'[Tips]', b'ShowOnStart=', *(k + b'=' for k in AS_ORIGINAL))   # свідомі відмінності: ключа Google нема, «Порада дня» вимкнена, лаґна й сахами — як в оригіналі
    shots.need(lines(mine['jhcore/jhora-uk.ini'], drop) == lines(dist / 'jhora-uk.ini', drop), f'{build.name}: jhora-uk.ini не той, що в поставці')
    if dll:                                                                 # ці два ключі читає лише бібліотека
        shots.need(all([x for x in uk.splitlines() if x.startswith(k + b'=')] == [k + b'=' + v] for k, v in AS_ORIGINAL.items()), f'{build.name}: лаґна й сахами не як в оригіналі')
    shots.need('Current=Експериментальний'.encode('cp1251') in uk.splitlines(), f'{build.name}: пресет не «Експериментальний»')
    shots.need(b'ShowOnStart=0' in uk.splitlines() and not re.search(rb'(?m)^ApiKey=[^\r\n]', uk), f'{build.name}: «Порада дня» не вимкнена або лишився ключ Google')
    return len(mine), shots.sha(mine['bin/jhora-uk.exe'])[:8]


def check_ready():
    app, build, dist = homes()
    n, exe = ready(app, build, dist, True)
    m, _ = ready(app, build.with_name(build.name + '-nodll'), dist, False)
    ready(app, build.with_name(build.name + '-orig'), dist, False)
    return f'з бібліотекою файлів {n}, без неї {m}; програма {exe}, бібліотека {shots.sha(build / "bin" / "jhora-uk-ui.dll")[:8]}; можна знімати'


def taken():
    return all((x / 'index.csv').is_file() for x in PASSES)


def commands(root):
    return {(r['folder'], r['name']): r['status'].split(':')[0] for r in shots.table(root / 'index.csv')}


def check_capture():
    shots.need(taken(), 'ще не знято: ' + shots.short(x.name for x in PASSES if not (x / 'index.csv').is_file()))
    app, build, _ = homes()
    said = []
    for root, (suffix, exe) in PASSES.items():
        said.append(f'{root.name}: ' + shots.check_whole(root, **HOW))
        made, meta = build.with_name(build.name + suffix), json.loads((root / 'screening.json').read_text('utf-8'))
        shots.need(pathlib.PureWindowsPath(meta['exe']).name == exe and pathlib.PureWindowsPath(meta['build']).name == made.name, f'{root.name}: знято не з тієї збірки')
        shots.need(meta['exe_sha256'] == shots.sha(app / 'bin' / exe), f'{root.name}: знято іншу програму, ніж чинна')
        for n in ('jhora.ini', 'jhora-uk.ini')[:1 if exe == 'jhora.exe' else 2]:
            shots.need(shots.sha(root / '_ini' / n) == shots.sha(made / 'jhcore' / n), f'{root.name}: {n} не той, що у збірці')
    shots.need(shots.sha(build / 'bin' / 'jhora-uk-ui.dll') == shots.sha(app / 'bin' / 'jhora-uk-ui.dll'), 'знято з іншою бібліотекою, ніж чинна')
    have, want = commands(ROOT), commands(LAST)
    lost = sorted('/'.join(k) for k in want if have.get(k) != want[k])
    shots.need(not lost, f'команди проходу {LAST.name}, яких тепер немає або які скінчилися інакше: {shots.short(lost)}')
    return ' · '.join(said) + f'; нових команд проти {LAST.name}: {len(have.keys() - want.keys())}'


def compare():
    """два порівняння разом: без бібліотеки проти оригіналу — самі числа (мови різні); з бібліотекою проти «без» — рядок у рядок"""
    found = {(d, f'orig:{s}'): v for (d, s), v in shots.numbers(ORIG, PLAIN).items()}
    found |= {(d, f'dll:{s}'): v for (d, s), v in shots.pairs(PLAIN, ROOT, pictures=False).items()}
    return found, *shots.explained(found, HERE / 'explained.toml', quiet=('same', 'words', 'rows'))


def check_compare():
    shots.need(taken(), 'ще не знято')
    found, why, open_, idle = compare()
    for k, w in why.items():
        print(f'{k[0]} / {k[1]}: {w}')
    for code, kind, what in open_:
        print(f'НЕ ПОЯСНЕНО {code} [{kind}]: {what}')
    shots.need(not open_, f'не пояснено {len(open_)}: {shots.short(c for c, _, _ in open_)}')
    shots.need(not idle, f'причини без різниці: {shots.short(idle)}')
    return f'порівнянь {len(found)}: без пояснень добре {len(found) - len(why)}, пояснено {len(why)}'


def look():
    """довідково: екрани, де текст той самий, що 04.12, а знімок інший (зсув, колір, шрифт)"""
    for (d, s), (c, what) in shots.pairs(LAST, ROOT).items():
        if c == 'look':
            print(f'{d.split(" ")[0]}/{s}: {what}')
    return 'кінець переліку'


CHECKS = {n[6:]: f for n, f in list(globals().items()) if n.startswith('check_')}
CHECKS['look'] = look

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
        sys.exit('перевірки: ' + ', '.join(CHECKS))
    try:
        print(CHECKS[sys.argv[1]]())
    except shots.Red as x:
        print(f'ЧЕРВОНА: {x}'); sys.exit(1)
