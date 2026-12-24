"""ETL каталогу: пункт — тека екранів, щабель — із звірки з джерелом. rows() віддає (id, вид, назва, щабель, чим доведено, звідки)."""
import checks, shots


def rows():
    bad, _ = checks.untraced()
    broken = shots.whole(checks.ROOT, **checks.HOW)
    if '' in broken:
        yield 'index.csv', '; '.join(broken[''])
    for d in shots.folders(checks.ROOT):
        code, _, title = d.name.partition(' ')
        why = bad.get(d.name, []) + broken.get(d.name, [])
        yield code, 'screen', title, 'broken' if why else 'traced', shots.short(why, 2) if why else f'файлів {len(list(d.iterdir()))}', f'etalon-8.0/{d.name}'
