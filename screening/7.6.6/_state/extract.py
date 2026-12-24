"""ETL каталогу: пункт — тека екранів, щабель — з диска. rows() віддає (id, вид, назва, щабель, чим доведено, звідки)."""
import checks, shots

ROOT = checks.HERE.parent


def rows():
    bad = shots.whole(ROOT, **checks.HOW)
    if '' in bad:
        yield 'прохід', '; '.join(bad[''])
    for d in shots.folders(ROOT):
        code, _, title = d.name.partition(' ')
        why = bad.get(d.name)
        yield code, 'screen', title, 'broken' if why else 'whole', shots.short(why, 2) if why else f'знімків {len(list(d.glob("*.png")))}', f'{ROOT.name}/{d.name}'
