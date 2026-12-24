"""Автоматична перевірка цих знімків: python 8.0.0/_state/checks.py whole. Код 0 — зелена; останній рядок — підсумок."""
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shots

HOW = {}


def check_whole():
    return shots.check_whole(HERE.parent, **HOW)

CHECKS = {n[6:]: f for n, f in list(globals().items()) if n.startswith('check_')}

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    if len(sys.argv) != 2 or sys.argv[1] not in CHECKS:
        sys.exit('перевірки: ' + ', '.join(CHECKS))
    try:
        print(CHECKS[sys.argv[1]]())
    except shots.Red as x:
        print(f'ЧЕРВОНА: {x}'); sys.exit(1)
