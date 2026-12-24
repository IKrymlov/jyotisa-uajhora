"""ETL каталогу: пункт — тека екранів із точки відліку або з проходу, щабель — з диска й порівняння. rows() віддає (id, вид, назва, щабель, чим доведено, звідки)."""
import checks, shots


def rows():
    want = {r['folder'] for r in shots.table(checks.REF / 'index.csv')} | {'start Початковий екран'}
    taken = (checks.ROOT / 'index.csv').is_file()
    have = {d.name for d in shots.folders(checks.ROOT)} if taken else set()
    bad = shots.whole(checks.ROOT, **checks.HOW) if taken else {}
    if '' in bad:
        yield 'прохід', '; '.join(bad[''])
    found, why, open_, _ = checks.compare() if taken else ({}, {}, [], [])
    for name in sorted(want | have):
        code, _, title = name.partition(' ')
        left = [n for n, _, _ in open_ if n.split('/')[0] == code]
        level, proof = ('missing', 'ще не знято') if name not in have else ('broken', shots.short(bad[name], 2)) if name in bad else \
            ('captured', f'не пояснено: {shots.short(left)}') if left else \
            ('compared', f'екранів {sum(k[0] == name for k in found)}, з них пояснено {sum(k[0] == name for k in why)}')
        yield code, 'screen', title, level, proof, f'{checks.ROOT.name}/{name}'
