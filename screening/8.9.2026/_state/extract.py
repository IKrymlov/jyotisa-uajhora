"""ETL каталогу: пункт — тека екранів, щабель — з диска й порівняння. rows() віддає (id, вид, назва, щабель, чим доведено, звідки)."""
import checks, shots

ROOT = checks.HERE.parent


def rows():
    bad = shots.whole(ROOT, **checks.HOW)
    if '' in bad:
        yield 'прохід', '; '.join(bad[''])
    found, why, open_, _ = checks.compare()
    for d in shots.folders(ROOT):
        code, _, title = d.name.partition(' ')
        left = [n for n, _, _ in open_ if n.split('/')[0] == code]
        n, named = sum(k[0] == d.name for k in found), sum(k[0] == d.name for k in why)
        level, proof = ('broken', shots.short(bad[d.name], 2)) if d.name in bad else ('whole', f'не пояснено: {shots.short(left)}') if left else \
            ('compared', f'екранів {n}, з них пояснено поіменно {named}')
        yield code, 'screen', title, level, proof, f'{ROOT.name}/{d.name}'
