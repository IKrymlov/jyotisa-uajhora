"""Автоматична перевірка цих знімків: python 8.9.2026/_state/checks.py whole | compare. Код 0 — зелена; останній рядок — підсумок."""
import collections, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shots

HOW = {'inis': ('jhora-uk.ini',)}


def check_whole():
    return shots.check_whole(HERE.parent, **HOW)


def compare():
    found = shots.numbers(HERE.parent.parent / 'etalon-8.0', HERE.parent)
    why, open_, idle = shots.explained(found, HERE / 'explained.toml', quiet=('same', 'words', 'rows'))
    return found, why, open_, idle


def check_compare():
    found, why, open_, idle = compare()
    for k, w in why.items():
        print(f'{k[0]} / {k[1]}: {w}')
    for code, kind, what in open_:
        print(f'НЕ ПОЯСНЕНО {code}: {what}')
    shots.need(not open_, f'не пояснено екранів {len(open_)}: {shots.short(c for c, _, _ in open_)}')
    shots.need(not idle, f'причини без різниці: {shots.short(idle)}')
    n = collections.Counter(c for c, _ in found.values())
    return (f'екранів {len(found)}: числа ті самі {n["same"]}, зайві числа лише з перекладу {n["words"]}, видно інший шмат того самого списку {n["rows"]}, '
            f'пояснено поіменно {len(why)}')

CHECKS = {n[6:]: f for n, f in list(globals().items()) if n.startswith('check_')}

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
        sys.exit('перевірки: ' + ', '.join(CHECKS))
    try:
        print(CHECKS[sys.argv[1]]())
    except shots.Red as x:
        print(f'ЧЕРВОНА: {x}'); sys.exit(1)
