r"""Машина станів проєкту: на якому етапі випуск, що зараз можна, що тримає наступний крок. База — state.db, її текст у git — state.sql.
Рушій спільний, база своя: `state.py` поруч із базою лише кличе його. Нижче `state/` — тека бази (в algo8 і algo9 — `_state/`).

  дивитися
    python state/state.py where                       етап, що на ньому можна, які події можливі й що їх тримає
    … gates | caps | zones | consumers                перевірки · можливості · зони файлів · хто бере результат і чи він свіжий
    … changes [all] | history | audit                 зміни (all — і вирішені) · усі кроки · чи ціла база й чи все на місці
    … items [all]                                     каталог: що нижче цілі, поза випуском чи нове (all — увесь)
  слово автора — спершу записати, тоді спиратися на нього
    … decide "<слова дослівно>" [--source "…"]        -> номер рішення N
    … do approve|publish|rescope|resume --decision N              крок випуску
    … do accept|defer|reject|withdraw|revive|resume <зміна …> --decision N     крок зміни; `do advised --decision N` — усі, що чекають, як радить «порада»
    … confirm <межа чи пункт …>|all --decision N      межі й винятки каталогу, які автор підтвердив
    … mark <перевірка> ok|fail "<що видно>" --decision N          перевірка, яку проходить автор
  доведене
    … run <перевірка …>|all [--note "…"]              запустити; журнал — у logs/; зелене вдруге не запускається
    … do submit | pass                                уперед, коли ніщо не тримає
    … do fail --log <журнал>  ·  do finish|reopen <зміна …> --log <журнал>
  нове
    … propose <id> defect|feature|question|chore "<що>" --source "…" --advice accept|defer|reject --why "…" [--zones "tools docs"]
    … apply                                           межі зі scope.toml -> база, цілі — усім пунктам каталогу; лише на етапі «Межі»
    … set <таблиця> <id> поле=значення …  ·  drop <таблиця> <id>  ·  link|unlink gate_zone|capability_gate <id> <id>     лише на етапі «Межі» й без scope.toml
    … release "<назва>"                               наступний випуск, коли попередній «Випущено»
    … text                                            переписати state.sql з бази, хоч що в ньому є
Заборонене відхиляє сама база (schema.sql), а не цей скрипт. SCOPE.md пишеться після кожної зміни."""
import argparse, concurrent.futures, datetime, fnmatch, hashlib, importlib, os, pathlib, re, sqlite3, subprocess, sys, tomllib
import store

sys.dont_write_bytecode = True
os.environ['GIT_OPTIONAL_LOCKS'] = '0'          # лише читаємо: чужий git не чекає на нас
for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding='utf-8')
ENGINE = pathlib.Path(__file__).resolve().parent
SCHEMA = ENGINE / 'schema.sql'
HERE = ROOT = TOP = DB = SQL = SCOPE = DECLARED = None            # тека бази, проєкт, корінь його репозиторію (там logs/), файли бази — ставить use()
SEALED = ('engine.py', 'schema.sql', 'store.py', 'test_engine.py')
MARK = {'green': '✅', 'red': '❌', 'stale': '🕓', 'none': '▫ '}
WORD = {'green': 'зелена', 'red': 'червона', 'stale': 'застаріла', 'none': 'не було'}
RULE = {'free': 'завжди', 'scope': 'на етапі «Межі» або прийнятою зміною', 'change': 'лише прийнятою зміною'}
LAST = ('build', 'etl')                       # build тимчасово переписує bin/, etl читає те, що залишили інші, — самі, після решти
SCOPE_TABLES = ('pin', 'zone', 'gate', 'capability', 'boundary', 'consumer')
LINKS = {'gate_zone': ('gate', 'zone'), 'capability_gate': ('capability', 'gate')}


def use(here):
    global HERE, ROOT, TOP, DB, SQL, SCOPE, DECLARED
    HERE = pathlib.Path(here).resolve(); ROOT = HERE.parent
    DB, SQL, SCOPE, DECLARED = (HERE / n for n in ('state.db', 'state.sql', 'SCOPE.md', 'scope.toml'))
    TOP = pathlib.Path(git('rev-parse', '--show-toplevel').strip()).resolve()
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))


def seal():
    """сума рушія: копія в іншому репозиторії — та сама чи правлена"""
    return hashlib.sha256(b''.join(n.encode() + b'\0' + (ENGINE / n).read_bytes().replace(b'\r\n', b'\n') for n in SEALED)).hexdigest()


def stamp():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M')


def git(*a, data=None):
    """кінці рядків — завжди за одним правилом: сума файлу не має залежати від core.autocrlf цієї копії (і індексу її не переписуємо)"""
    r = subprocess.run(['git', '--no-optional-locks', '-c', 'core.autocrlf=input', '-c', 'core.safecrlf=false', '-C', str(ROOT), *a], input=data, capture_output=True, text=True, encoding='utf-8')
    if r.returncode:
        sys.exit(f'git {" ".join(a)}: {r.stderr.strip()}')
    return r.stdout


# ---------- файли -> зони
def files(*outside):
    """{шлях від проєкту: (сума вмісту, не закомічено)} усіх файлів, крім .gitignore; кінці рядків — як у git.
    outside — теки того самого репозиторію поза проєктом («../…»)"""
    out, spec = {}, ('--', '.', *outside)
    for line in git('ls-files', '-s', '-z', *spec).split('\0'):
        if line:
            meta, path = line.split('\t', 1)
            out[path] = (meta.split()[1], 0)
    own = lambda p: pathlib.Path(os.path.relpath(TOP / p, ROOT)).as_posix()                               # status пише від кореня репозиторію
    changed = [own(x[3:]) for x in git('status', '--porcelain', '-z', '-uall', '--no-renames', *spec).split('\0') if x]
    there = [p for p in changed if (ROOT / p).is_file()]
    top = [pathlib.Path(os.path.relpath(ROOT / p, TOP)).as_posix() for p in there]                          # а hash-object — читає від нього
    sums = git('hash-object', '--stdin-paths', data='\n'.join(top) + '\n').split() if there else []
    for p in changed:
        out.pop(p, None)
    out.update({p: (s, 1) for p, s in zip(there, sums)})
    out.update({p: ('-', 1) for p in changed if p not in there})           # видалений файл теж робить зону незакоміченою
    return out


def place(text):
    """$NAME у шляху — змінна середовища; відносний шлях — від проєкту"""
    return ROOT / re.sub(r'\$(\w+)', lambda m: os.environ.get(m[1], m[0]), text)


def outer(pattern):
    """шлях, який git проєкту не бачить: $NAME/…, інший репозиторій або `!тека/` — те, що в .gitignore"""
    return pattern[0] in '$!' or pattern.startswith('../') and not pathlib.Path(os.path.abspath(ROOT / pattern)).is_relative_to(TOP)


def content(pattern):
    """зовнішній вхід: [(шлях, сума вмісту)]; чого немає — «-», тож поява чи зникнення теж робить перевірку застарілою"""
    p = place(pattern.lstrip('!'))
    found = sorted(f for f in p.rglob('*') if f.is_file()) if pattern.endswith('/') else [p] if p.is_file() else []
    return [(f.relative_to(p).as_posix() if f != p else pattern, hashlib.sha256(f.read_bytes()).hexdigest()) for f in found] or [(pattern, '-')]


def belongs(path, patterns):
    """`тека/` — усе в ній; інакше шаблон, де * не переходить через /"""
    return any(path.startswith(p) if p.endswith('/') else path.count('/') == p.count('/') and fnmatch.fnmatchcase(path, p) for p in patterns.split())


def zone_of(path, zones):
    return next((z for z, paths in zones if belongs(path, paths)), None)


def refresh(db):
    zones = db.execute('SELECT id, paths FROM zone ORDER BY ord').fetchall()
    parts = {z: [(f, s, 0) for p in paths.split() if outer(p) for f, s in content(p)] for z, paths in zones if paths != '@pin'}
    parts |= {z: [] for z, paths in zones if paths == '@pin'}
    beside = [p for _, paths in zones for p in paths.split() if p.startswith('../') and not outer(p)]
    for path, (s, dirty) in sorted(files(*beside).items()):
        if z := zone_of(path, zones):
            parts[z].append((path, s, dirty))
    db.execute('DELETE FROM now')
    for z, paths in zones:
        rows, dirty = [p[:2] for p in parts[z] if p[1] != '-' or outer(p[0])], any(p[2] for p in parts[z])
        if paths == '@pin':                                               # не файли: закріплені значення з бази
            rows, dirty = db.execute('SELECT id, value FROM pin ORDER BY id').fetchall(), 0
        db.execute('INSERT INTO now VALUES(?,?,?)', (z, hashlib.sha256(repr(rows).encode()).hexdigest()[:16], int(dirty)))


def settle(db):
    """зона, якої ще не бачили (або перевизначена): її теперішній вміст і є вихідним"""
    db.execute('INSERT INTO snapshot(zone, sha) SELECT id, sha FROM zone_state WHERE was IS NULL')


# ---------- показ
def phase(db):
    return db.execute('SELECT id, name, state FROM phase').fetchone() or sys.exit('ще немає випуску: release "<назва>"')


def blockers(db, machine, subject, event):
    return [w for w, in db.execute('SELECT why FROM blocker WHERE machine=? AND subject=? AND event=?', (machine, subject, event))]


def where(db):
    _, name, state = phase(db)
    way = ' → '.join(f'[{t}]' if s == state else t for s, t in db.execute("SELECT name, title FROM state WHERE machine='release' ORDER BY ord"))
    fails = db.execute("SELECT n FROM fails WHERE machine='release' AND subject=?", (name,)).fetchone()[0]
    print(f'випуск «{name}»: {way}' + (f'; повернень через ваду: {fails}' if fails else ''))
    print('можна:', db.execute("SELECT may FROM state WHERE machine='release' AND name=?", (state,)).fetchone()[0])
    z = [z for z, in db.execute("SELECT id FROM zone_state WHERE allowed AND rule<>'free' ORDER BY ord")]
    print('відкриті зони:', ', '.join(z) or 'немає', '(документи й журнали — завжди)')
    for z, in db.execute('SELECT id FROM zone_state WHERE changed AND NOT allowed ORDER BY ord'):
        print(f'❌ зону «{z}» змінено там, де цього не можна')
    if line := tally(db):
        print('каталог:', line)
    for e, title, needs, to in db.execute('SELECT e.name, e.title, e.needs, s.title FROM transition t JOIN event e ON e.machine=t.machine AND e.name=t.event '
            "JOIN state s ON s.machine=t.machine AND s.name=t.to_state WHERE t.machine='release' AND t.from_state=? ORDER BY t.kind<>'forward', t.kind, e.name", (state,)).fetchall():
        why = blockers(db, 'release', name, e)
        need = {'decision': ' · слово автора', 'log': ' · з журналом', 'none': ''}[needs]
        print(f'{"⛔" if why else "➜ "} {e} → {to}: {title}{need}' + (f' — тримає {len(why)}:' if why else ''))
        for w in why[:12]:
            print('     -', w)
        if why[12:]:
            print(f'     … і ще {len(why) - 12}: items, changes, gates')


def tally(db):
    word = {'ready': 'ціль досягнуто', 'open': 'нижче цілі', 'gone': 'зникло', 'out': 'поза випуском', 'new': 'нове, меж не має'}
    return ' · '.join(f'{word[k]} {n}' for k, n in db.execute("SELECT state, count(*) FROM item_state GROUP BY state ORDER BY instr('ready open gone out new', state)"))


def items(db, every):
    print('каталог:', tally(db) or 'порожній')
    for i, title, level, proof, target, why, state, d in db.execute("SELECT id, title, level, proof, target, why, state, decision FROM item_state WHERE ? OR state<>'ready' OR why<>'' ORDER BY kind, id", (bool(every),)):
        print(f'{dict(ready="✅", open="▫ ", gone="❌", out="⏸ ", new="✳ ")[state]} {i:22} {level or "—":10} {"ціль " + target if target else "поза випуском" if state == "out" else "без цілі":18} {title[:70]}'
              + (f' · {proof[:90]}' if state != 'ready' else '') + (f'\n{"":26}{why} · {f"Р{d}" if d else "чекає автора"}' if why else ''))


def gates(db):
    for g, who, title, mins, state, at, result in db.execute('SELECT id, who, title, minutes, state, at, result FROM gate_state ORDER BY ord'):
        print(f'{MARK[state]} {g:10} {WORD[state]:9} {at or "—":16} {"автор" if who == "author" else f"~{mins:g} хв":7} {title}' + (f'\n{"":14}{result}' if result else ''))


def caps(db):
    for c, title, promise, n in db.execute('SELECT id, title, promise, open FROM capability_state ORDER BY ord'):
        print(f'{"▫ " if n else "✅"} {c:12} {title}: {promise}' + (f' · не зелених перевірок: {n}' if n else ''))


def zones(db):
    for z, title, rule, dirty, changed, allowed in db.execute('SELECT id, title, rule, dirty, changed, allowed FROM zone_state ORDER BY ord'):
        print(f'{"❌" if changed and not allowed else "✎ " if allowed else "🔒"} {z:10} {title} · змінюється {RULE[rule]}' + (' · змінено' if changed and rule != 'free' else '') + (' · не закомічено' if dirty else ''))


def changes(db, every):
    for i, kind, title, state, word, advice, why, z in db.execute("SELECT c.id, c.kind, c.title, c.state, s.title, e.title, c.why, (SELECT group_concat(zone, ' ') FROM change_zone WHERE change=c.id) "
            "FROM change_state c JOIN state s ON s.machine='change' AND s.name=c.state JOIN event e ON e.machine='change' AND e.name=c.advice "
            "WHERE ? OR c.state IN ('proposed','accepted') ORDER BY s.ord, c.at, c.id", (bool(every),)):
        print(f'{i:14} {word:12} {kind:8} [{z or "—"}] {title}' + (f'\n{"":15}порада: {advice} — {why}' if state == 'proposed' else ''))


def consumers(db):
    """чи в споживача те саме, що тут; нічого там не змінює"""
    def plain(p):
        raw = p.read_bytes()
        return raw if b'\0' in raw[:4096] else raw.replace(b'\r\n', b'\n')
    for c, title, takes, compare in db.execute('SELECT id, title, takes, compare FROM consumer ORDER BY ord'):
        ours, theirs = (s.strip() for s in compare.split('=', 1))
        folder = place(theirs)
        mine = [ROOT / p for p in files() for o in ours.split() if belongs(p, o)] + [ROOT / o[1:] for o in ours.split() if o[0] == '!']      # ! — файл поза git
        absent = [p.name for p in mine if not (folder / p.name).is_file()]
        other = [p.name for p in mine if p.name not in absent and plain(p) != plain(folder / p.name)]
        word = f'❔ не видно: {theirs}' if len(absent) == len(mine) else '✅ те саме' if not other + absent else '🕓 ' + '; '.join(
            f'{w} {len(n)}: {", ".join(n[:6])}' for w, n in (('інше', other), ('немає', absent)) if n)
        print(f'{c:10} {title}: бере {takes} · {word}')


def history(db):
    for i, at, m, s, a, e, b, d, log in db.execute('SELECT id, at, machine, subject, from_state, event, to_state, decision, log FROM step ORDER BY id'):
        print(f'{i:4} {at} {m} «{s}»: {a} --{e}--> {b}' + (f' · Р{d}' if d else '') + (f' · {log}' if log else ''))


def scope_md(db):
    _, name, state = phase(db)
    q = lambda s, *a: db.execute(s, a).fetchall()
    cell = lambda s: str(s).replace('|', '\\|')
    out = [f'# SCOPE.md — межі випуску «{name}»', '', f'Пише `{HERE.name}/state.py` з бази; руками не правити. Що це й навіщо — [README.md](README.md).', '',
           '**Етап:** ' + ' → '.join(f'**{t}**' if s == state else t for s, t in q("SELECT name, title FROM state WHERE machine='release' ORDER BY ord")) + '.']

    def table(title, head, rows):
        out.extend(['', f'## {title}', '', '| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] + ['| ' + ' | '.join(cell(c) for c in r) + ' |' for r in rows])
    d = "CASE WHEN decision IS NULL THEN '**чекає автора**' ELSE 'Р'||decision END"
    table('Можливості: що проєкт обіцяє', ('', 'можливість', 'обіцянка', 'доводять'),
          q("SELECT '`'||id||'`', title, promise, (SELECT group_concat(gate, ', ') FROM capability_gate WHERE capability=c.id) FROM capability c ORDER BY ord"))
    table('Межі: чого проєкт не робить', ('', 'що', 'де записано', 'рішення'), q(f"SELECT '`'||id||'`', what, source, {d} FROM boundary WHERE kind='out' ORDER BY ord"))
    table('Відомі обмеження: так і є, не вади', ('', 'що', 'де записано'), q("SELECT '`'||id||'`', what, source FROM boundary WHERE kind='limit' ORDER BY ord"))
    table('Закріплене', ('', 'значення', 'що це'), q("SELECT '`'||id||'`', '`'||value||'`', what FROM pin ORDER BY id"))
    table('Зони файлів', ('', 'що', 'шляхи', 'коли змінюється'), [(*r[:3], RULE[r[3]]) for r in q("SELECT '`'||id||'`', title, '`'||paths||'`', rule FROM zone ORDER BY ord")])
    table('Перевірки', ('', 'що', 'хто', 'хв', 'застаріває, коли змінилося'),
          q("SELECT '`'||id||'`', title, CASE who WHEN 'author' THEN 'автор' ELSE 'скрипт' END, printf('%g', minutes), (SELECT group_concat(zone, ', ') FROM gate_zone WHERE gate=g.id) FROM gate g ORDER BY ord"))
    table('Споживачі', ('', 'хто', 'що бере'), q("SELECT '`'||id||'`', title, takes FROM consumer ORDER BY ord"))
    if line := tally(db):
        table('Каталог: ' + line, ('вид', 'щабель', 'що це', 'чим доведено', 'пунктів'), q('SELECT l.kind, l.level, l.title, l.proof, (SELECT count(*) FROM item_state i WHERE i.kind=l.kind AND i.level=l.level) FROM ladder l ORDER BY l.kind, l.ord'))
        table('Винятки каталогу: інша ціль, ніж в усього виду', ('', 'що', 'ціль', 'чому', 'рішення'), q(f"SELECT '`'||id||'`', title, CASE target WHEN '' THEN 'поза випуском' ELSE target END, why, {d} FROM item_state WHERE why<>'' ORDER BY id"))
        table('Ще не на цілі', ('', 'що', 'зараз', 'ціль', 'доказ'), q("SELECT '`'||id||'`', title, coalesce(nullif(level,''),'зникло'), coalesce(target,'нове'), proof FROM item_state WHERE state IN('open','gone','new') ORDER BY id"))
    table('Зміни', ('', 'що', 'стан', 'зони', 'порада й чому'), q("SELECT '`'||c.id||'`', c.title, s.title, coalesce((SELECT group_concat(zone, ', ') FROM change_zone WHERE change=c.id), '—'), e.title||': '||c.why "
          "FROM change_state c JOIN state s ON s.machine='change' AND s.name=c.state JOIN event e ON e.machine='change' AND e.name=c.advice ORDER BY c.at, c.id"))
    table('Рішення автора', ('', 'дата', 'слова', 'де записано'), q("SELECT 'Р'||id, at, words, source FROM decision ORDER BY id"))
    return '\n'.join(out) + '\n'


def audit(db):
    bad = []
    for r, m, s, a, e, b in db.execute('SELECT id, machine, subject, from_state, event, to_state FROM step ORDER BY id').fetchall():      # стан = δ*(q0, кроки)
        was = db.execute('SELECT to_state FROM step WHERE machine=? AND subject=? AND id<? ORDER BY id DESC LIMIT 1', (m, s, r)).fetchone() \
            or db.execute("SELECT name FROM state WHERE machine=? AND kind='initial'", (m,)).fetchone()
        if was[0] != a or not db.execute('SELECT 1 FROM transition WHERE machine=? AND from_state=? AND event=? AND to_state=?', (m, a, e, b)).fetchone():
            bad.append(f'крок {r} не виходить із попередніх')
    zs = db.execute('SELECT id, paths FROM zone ORDER BY ord').fetchall()
    every = files()
    bad += [f'файл не належить жодній зоні: {p}' for p in sorted(every) if not zone_of(p, zs)]
    every |= files(*[p for _, paths in zs for p in paths.split() if p.startswith('../') and not outer(p)])
    bad += [f'зона «{z}» порожня' for z, paths in zs if paths != '@pin' and not any(zone_of(p, zs) == z for p in every)
            and not any(outer(p) and content(p)[0][1] != '-' for p in paths.split())]
    bad += [f'зону «{z}» змінено там, де цього не можна' for z, in db.execute('SELECT id FROM zone_state WHERE changed AND NOT allowed')]
    bad += [f'немає журналу {t} {i}: {log}' for t in ('run', 'step') for i, log in db.execute(f"SELECT id, log FROM {t} WHERE log<>''") if not (TOP / log).is_file()]
    checks = importlib.import_module('checks')
    bad += [f'перевірка «{g}» не має функції в checks.py' for g, in db.execute("SELECT id FROM gate WHERE who='auto'") if g not in (*checks.CHECKS, 'engine', 'etl')]
    if DECLARED.exists() and (differ := declare(db, tomllib.loads(DECLARED.read_text(encoding='utf-8')), dry=True)):
        bad.append(f'scope.toml не те саме, що в базі: {", ".join(differ)} — apply (на етапі «Межі»)')
    if not SCOPE.exists() or SCOPE.read_text(encoding='utf-8') != scope_md(db):
        bad.append('SCOPE.md не з цієї бази')
    print('\n'.join('❌ ' + b for b in bad) or f'✅ база ціла: кроків {db.execute("SELECT count(*) FROM step").fetchone()[0]}, файлів у зонах {len(every)}')
    return bool(bad)


# ---------- зміни бази; усе — в одній транзакції
def decision(text):
    return int(re.sub(r'^\D', '', text)) if text else None


def log_path(text):
    if not text:
        return ''
    p = pathlib.Path(text)
    p = p if p.is_absolute() else TOP / p
    if not p.is_file() or TOP not in p.resolve().parents:
        sys.exit(f'немає такого журналу в проєкті: {text}')
    return p.resolve().relative_to(TOP).as_posix()


def fire(db, event, subjects, dec, log):
    rid, name, _ = phase(db)
    if event == 'advised':
        todo = [('change', i, a) for i, a in db.execute("SELECT id, advice FROM change_state WHERE state='proposed' ORDER BY id").fetchall()] or sys.exit('ніщо не чекає рішення')
    else:
        todo = [('change', s, event) for s in subjects] or [('release', name, event)]
    head = git('rev-parse', '--short=8', 'HEAD').strip()
    for m, s, e in todo:
        was = (db.execute('SELECT state FROM current WHERE machine=? AND subject=?', (m, s)).fetchone() or sys.exit(f'немає такої зміни: {s}'))[0]
        to = db.execute('SELECT to_state FROM transition WHERE machine=? AND from_state=? AND event=?', (m, was, e)).fetchone()
        if not to:
            can = [x for x, in db.execute('SELECT event FROM transition WHERE machine=? AND from_state=?', (m, was))]
            sys.exit(f'{m} «{s}»: зі стану {was} події {e} немає; є: {", ".join(can) or "жодної, стан кінцевий"}')
        if why := blockers(db, m, s, e):
            sys.exit(f'{m} «{s}»: подію {e} тримає:\n  - ' + '\n  - '.join(why))
        db.execute('INSERT INTO step(release,machine,subject,from_state,event,to_state,decision,log,head,at) VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (rid, m, s, was, e, to[0], dec, log, head, stamp()))
        print(f'{m} «{s}»: {was} --{e}--> {to[0]}')


def put(db, table, key, pairs):
    if table not in SCOPE_TABLES:
        sys.exit(f'set/drop — лише для {", ".join(SCOPE_TABLES)}')
    cols = [i[1] for i in db.execute(f'PRAGMA table_info({table})')]
    vals = dict(p.split('=', 1) for p in pairs)
    if wrong := set(vals) - set(cols):
        sys.exit(f'у {table} немає полів {", ".join(wrong)}; є: {", ".join(cols)}')
    if db.execute(f'SELECT 1 FROM {table} WHERE id=?', (key,)).fetchone():
        db.execute(f'UPDATE {table} SET {", ".join(c + "=?" for c in vals)} WHERE id=?', (*vals.values(), key))
    else:
        if 'ord' in cols:
            vals.setdefault('ord', db.execute(f'SELECT coalesce(max(ord),0)+10 FROM {table}').fetchone()[0])
        db.execute(f'INSERT INTO {table}(id,{",".join(vals)}) VALUES(?{",?" * len(vals)})', (key, *vals.values()))


def remove(db, table, key):
    """прибрати рядок меж; якщо на нього посилаються — сказати хто, а не «FOREIGN KEY constraint failed»"""
    if table not in SCOPE_TABLES or not db.execute(f'SELECT 1 FROM {table} WHERE id=?', (key,)).fetchone():
        sys.exit(f'немає такого: {table} {key}')
    users = []
    for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        for col in [f[3] for f in db.execute(f'PRAGMA foreign_key_list({t})') if f[2] == table]:
            pick = ', '.join(LINKS.get(t, (col,)))
            users += [' '.join((t, *map(str, row))) for row in db.execute(f'SELECT DISTINCT {pick} FROM {t} WHERE {col}=?', (key,))]
    if users:
        links = [u for u in users if u.split()[0] in LINKS]
        sys.exit(f'{table} {key} ще використовують: {"; ".join(users)}' + (' — спершу unlink' if links else '')
                 + ('; записані зміни не видаляють, тож рядок лишається' if len(links) < len(users) else ''))
    db.execute(f'DELETE FROM {table} WHERE id=?', (key,))


def declare(db, text, dry=False):
    """scope.toml -> таблиці меж і цілі каталогу. Порядок у файлі — порядок показу. Рішення автора лишається, доки слова межі ті самі.
    dry — лише назвати таблиці, де різниця"""
    want = {t: [] for t in ('pin', 'zone', 'gate', 'gate_zone', 'capability', 'capability_gate', 'boundary', 'consumer', 'ladder', 'item')}
    for t in ('pin', 'zone', 'gate', 'capability', 'boundary', 'consumer'):
        for n, (key, v) in enumerate(text.get(t, {}).items(), 1):
            v = dict(v); links = v.pop({'gate': 'zones', 'capability': 'gates'}.get(t, ''), '').split()
            want[t].append({'id': key, **({} if t == 'pin' else {'ord': n * 10}), **v})
            if links:
                a, b = LINKS[side := {'gate': 'gate_zone', 'capability': 'capability_gate'}[t]]
                want[side] += [{a: key, b: x} for x in links]
    for kind, v in text.get('catalog', {}).items():
        want['ladder'] += [{'kind': kind, 'level': level, 'ord': n, 'title': title, 'proof': proof} for n, (level, title, proof) in enumerate(v['ladder'], 1)]
        own = dict(v.get('except', {}))
        for i, in db.execute("SELECT DISTINCT item FROM fact f WHERE kind=? AND (level<>'' OR EXISTS(SELECT 1 FROM item WHERE id=f.item)) ORDER BY item", (kind,)).fetchall():
            if not db.execute('SELECT level FROM fact WHERE item=? ORDER BY id DESC LIMIT 1', (i,)).fetchone()[0]:
                continue                                                  # з джерел зникло — і з меж
            target, why = own.pop(i, (v['target'], ''))
            want['item'].append({'id': i, 'kind': kind, 'target': target, 'why': why})
        if own and db.execute("SELECT 1 FROM fact").fetchone():
            sys.exit(f'scope.toml: винятки не з каталогу «{kind}»: {", ".join(own)}')
    differ = []
    for t, rows in want.items():
        kept = {'boundary': ('what', 'kind'), 'item': ('target', 'why')}.get(t)        # слова, до яких належить рішення
        info = [(i[1], i[4]) for i in db.execute(f'PRAGMA table_info({t})')]
        cols = [c for c, _ in info if c != 'decision']
        if wrong := {k for row in rows for k in row} - set(cols):
            sys.exit(f'scope.toml: у {t} немає полів {", ".join(sorted(wrong))}; є: {", ".join(cols)}')
        fresh = sorted(tuple(row.get(c, '') for c in cols) for row in rows)
        if fresh == sorted(db.execute(f'SELECT {",".join(cols)} FROM {t}').fetchall()):
            continue
        differ.append(t)
        if dry:
            continue
        said = {tuple(row[:-1]): row[-1] for row in db.execute(f'SELECT id,{",".join(kept)},decision FROM {t}')} if kept else {}
        db.execute(f'DELETE FROM {t}')
        db.executemany(f'INSERT INTO {t}({",".join(cols)}) VALUES({",".join("?" * len(cols))})', fresh)
        for (key, *words), d in said.items():
            db.execute(f'UPDATE {t} SET decision=? WHERE id=? AND ' + ' AND '.join(f'{c}=?' for c in kept), (d, key, *words))
    return differ


def apply(db):
    if not DECLARED.exists():
        sys.exit('немає scope.toml: межі цієї бази змінюють set, drop, link')
    if db.execute('SELECT state FROM phase').fetchone() != ('scope',):
        sys.exit('межі закрито: scope.toml діє лише на етапі «Межі»')
    db.execute('PRAGMA defer_foreign_keys=ON')
    print('змінилося:', ', '.join(declare(db, tomllib.loads(DECLARED.read_text(encoding='utf-8')))) or 'нічого')


def confirm(db, ids, dec):
    if not dec:
        sys.exit('потрібне слово автора: --decision')
    ids = [i for i, in db.execute("SELECT id FROM boundary WHERE kind='out' AND decision IS NULL UNION ALL SELECT id FROM item WHERE why<>'' AND decision IS NULL")] if ids == ['all'] else ids
    for i in ids:
        if not sum(db.execute(f'UPDATE {t} SET decision=? WHERE id=?', (dec, i)).rowcount for t in ('boundary', 'item')):
            sys.exit(f'немає такої межі: {i}')
        print(f'межа «{i}» — Р{dec}')


def extract():
    """E і T: рядки каталогу з джерел (extract.py проєкту) та карантин — рядки, яких не розібрано"""
    rows, bad, seen = [], [], set()
    for x in importlib.import_module('extract').rows():
        if len(x) == 2:
            bad.append(x); continue
        if len(x) != 6 or not all(isinstance(v, str) for v in x) or not all(x[:5]):
            bad.append((x[-1], f'не шість непорожніх полів: {x}'))
        elif x[0] in seen:
            bad.append((x[5], f'двічі: {x[0]}'))
        else:
            seen.add(x[0]); rows.append(tuple(v.strip() for v in x))
    return sorted(rows), bad


def etl_text(known):
    """звірка джерел: усе або нічого; {id: (kind, title, level, proof, source)} або None"""
    rows, bad = extract()
    bad += [(r[5], f'{r[0]}: щабля «{r[1]} / {r[3]}» немає в scope.toml') for r in rows if (r[1], r[3]) not in known]
    out = [f'{r[0]:22} {r[1]:9} {r[3]:10} {r[2]} · {r[4]} · {r[5]}' for r in rows] + [f'КАРАНТИН {where}: {why}' for where, why in bad]
    if bad or not rows:
        return '\n'.join(out + [f'ЧЕРВОНА: рядків у карантині {len(bad)}, у каталог не взято нічого']), None
    n = {}
    for r in rows:
        n[f'{r[1]} {r[3]}'] = n.get(f'{r[1]} {r[3]}', 0) + 1
    return '\n'.join(out + [f'пунктів {len(rows)}: ' + ', '.join(f'{k} {v}' for k, v in sorted(n.items()))]), {r[0]: r[1:] for r in rows}


def load(db, run, rows):
    """L: лише різниця проти того, що база вже знає"""
    was = {r[0]: r[1:] for r in db.execute("SELECT item, kind, title, level, proof, source FROM fact WHERE id IN (SELECT max(id) FROM fact GROUP BY item)")}
    new = [(i, *v) for i, v in rows.items() if was.get(i) != tuple(v)]
    new += [(i, *v[:2], '', 'у джерелах уже немає', v[4]) for i, v in was.items() if i not in rows and v[2]]
    db.executemany('INSERT INTO fact(run,item,kind,title,level,proof,source) VALUES(?,?,?,?,?,?,?)', [(run, *r) for r in new])
    print(f'   каталог: змінилося пунктів {len(new)}')


def execute(gate, known=()):
    """сама перевірка й журнал; базу не чіпає"""
    t = datetime.datetime.now()
    if gate == 'etl':
        try:
            text, rows = etl_text(known)
        except Exception as x:                                            # зламане джерело — червона перевірка, а не зупинка
            text, rows = f'ЧЕРВОНА: {type(x).__name__}: {x}', None
        return finish(gate, t, text, rows is not None, f'{HERE.name}/extract.py') + (rows,)
    what = [str(ENGINE / 'engine.py'), 'selfcheck'] if gate == 'engine' else [str(HERE / 'checks.py'), gate]
    r = subprocess.run([sys.executable, '-X', 'utf8', *what], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return finish(gate, t, r.stdout.decode('utf-8', 'replace').replace('\r\n', '\n'), r.returncode == 0, f'{pathlib.Path(what[0]).name} {what[1]}') + (None,)


def finish(gate, t, text, green, command):
    log = TOP / 'logs' / t.strftime('%Y/%m/%d') / f'{t:%H-%M-%S}_gate_{"" if ROOT == TOP else ROOT.name + "_"}{gate}.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    secs = (datetime.datetime.now() - t).total_seconds()
    log.write_text(f'$ {command}\n# {t:%Y-%m-%d %H:%M:%S}\n\n{text}\n# {"зелена" if green else "червона"}, {secs:.0f} с\n', encoding='utf-8', newline='\n')
    result = (text.strip().splitlines() or ['нічого не надруковано'])[-1][:300]
    log = log.relative_to(TOP).as_posix()
    print(f'{"✅" if green else "❌"} {gate} ({secs:.0f} с): {result}\n   {log}', flush=True)
    return gate, green, result, log


def selfcheck():
    """рушій цілий: та сама сума, що в SEAL, і всі його тести"""
    said = (ENGINE / 'SEAL').read_text(encoding='utf-8').strip()
    if seal() != said:
        sys.exit(f'ЧЕРВОНА: рушій не той, що запечатано: {seal()[:12]}, у SEAL {said[:12]}. Правити майстер (jyotisa-uajhora/state/engine), далі fleet.py seal')
    r = subprocess.run([sys.executable, '-m', 'pytest', str(ENGINE / 'test_engine.py'), '-q', '-p', 'no:cacheprovider'], capture_output=True, text=True, encoding='utf-8')
    print(r.stdout + r.stderr)
    if r.returncode:
        sys.exit('ЧЕРВОНА: тести рушія не пройшли')
    print(f'рушій {said[:12]}: {r.stdout.strip().splitlines()[-1]}')


def run_gates(gates, note):
    """перевірки йдуть разом, база при цьому не замкнена; прогін записується, лише якщо входи перевірки за цей час не змінилися"""
    def inputs(db):
        return {g: db.execute('SELECT gz.zone, n.sha FROM gate_zone gz JOIN now n ON n.zone=gz.zone WHERE gz.gate=? ORDER BY 1', (g,)).fetchall() for g in gates}
    db = store.open_db(DB, SQL, SCHEMA)
    db.execute('BEGIN'); refresh(db); was = inputs(db)
    state = dict(db.execute("SELECT id, state FROM gate_state WHERE who='auto'").fetchall())
    known = set(db.execute('SELECT kind, level FROM ladder').fetchall())
    db.execute('ROLLBACK'); db.close()
    if wrong := [g for g in gates if g not in state]:
        sys.exit(f'немає такої автоматичної перевірки: {", ".join(wrong)}')
    todo, ok = [], True
    for g in gates:
        if state[g] == 'green':
            print(f'✅ {g}: уже зелена на цьому самому вмісті')
        elif state[g] == 'red' and not note:
            print(f'❌ {g}: червона на цьому самому вмісті; повтор — лише з --note, що змінилося поза файлами'); ok = False
        else:
            todo.append(g)
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        done = list(ex.map(execute, [g for g in todo if g not in LAST]))
    done += [execute(g, known) for g in LAST if g in todo]

    def record(db):
        head, now = git('rev-parse', '--short=8', 'HEAD').strip(), inputs(db)
        for g, green, result, log, rows in done:
            if now[g] != was[g]:
                print(f'⚠ {g}: файли змінилися, поки йшла перевірка; прогін не записано'); lost.append(g); continue
            run = db.execute('INSERT INTO run(gate,ok,result,log,note,head,at) VALUES(?,?,?,?,?,?,?)', (g, green, result, log, note, head, stamp())).lastrowid
            if rows is not None:
                load(db, run, rows)
    lost = []
    if done:
        write(record, f'run {" ".join(todo)}')
    return ok and not lost and all(d[1] for d in done)


def write(action, command):
    db = store.open_db(DB, SQL, SCHEMA)
    try:
        db.execute('BEGIN IMMEDIATE'); refresh(db); settle(db)
        action(db)
        refresh(db); settle(db)
        db.execute('INSERT INTO journal(at,command) VALUES(?,?)', (stamp(), command))
        db.execute('COMMIT')
    except (sqlite3.Error, SystemExit) as x:
        if db.in_transaction:
            db.execute('ROLLBACK')
        db.close(); sys.exit(f'⛔ ВІДХИЛЕНО: {x}')
    store.write_text(SQL, store.text_of(db))
    if db.execute('SELECT 1 FROM phase').fetchone():
        SCOPE.write_text(scope_md(db), encoding='utf-8', newline='\n')
    db.close()


def main(here):
    use(here)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True, metavar='команда')
    def cmd(name, *args, **opts):
        q = s.add_parser(name)
        for a in args:
            q.add_argument(a.strip('*?'), nargs='*' if a.endswith('*') else '?' if a.endswith('?') else None)
        for k, v in opts.items():
            q.add_argument('--' + k, **v)
    text, need = {'default': ''}, {'required': True}
    for c in ('where', 'gates', 'caps', 'zones', 'consumers', 'history', 'audit', 'text', 'apply'):
        cmd(c)
    cmd('changes', 'all?'); cmd('items', 'all?')
    cmd('decide', 'words', source={'default': 'чат'}); cmd('release', 'name'); cmd('confirm', 'ids*', decision=need)
    cmd('do', 'event', 'subjects*', decision=text, log=text); cmd('run', 'gates*', note=text); cmd('mark', 'gate', 'ok', 'result', decision=need)
    cmd('propose', 'id', 'kind', 'title', source=need, advice=need, why=need, zones=text)
    cmd('set', 'table', 'id', 'pairs*'); cmd('drop', 'table', 'id'); cmd('link', 'table', 'a', 'b'); cmd('unlink', 'table', 'a', 'b')
    a = p.parse_args()
    try:
        if a.cmd == 'run':
            db = store.open_db(DB, SQL, SCHEMA)
            every = [g for g, in db.execute("SELECT id FROM gate WHERE who='auto' ORDER BY ord")]; db.close()
            if a.gates in ([], ['all']) and 'etl' in every:                # інші перевірки можуть змінити те, що читає etl
                first = run_gates([g for g in every if g != 'etl'], a.note)
                sys.exit(not (run_gates(['etl'], a.note) and first))
            sys.exit(not run_gates(every if a.gates in ([], ['all']) else list(dict.fromkeys(a.gates)), a.note))
        if a.cmd == 'text':
            store.open_db(DB, SQL, SCHEMA, force=True).close(); return
        reads = {'where': where, 'gates': gates, 'caps': caps, 'zones': zones, 'consumers': consumers, 'history': history, 'audit': audit, 'changes': lambda d: changes(d, a.all), 'items': lambda d: items(d, a.all)}
        if a.cmd in reads:
            db = store.open_db(DB, SQL, SCHEMA)
            db.execute('BEGIN'); refresh(db)
            bad = reads[a.cmd](db)
            db.execute('ROLLBACK'); db.close(); sys.exit(bool(bad))

        def decide(db):
            print(f'Р{db.execute("INSERT INTO decision(at,words,source) VALUES(?,?,?)", (stamp()[:10], a.words, a.source)).lastrowid}')

        def propose(db):
            db.execute('INSERT INTO change VALUES(?,?,?,?,?,?,?)', (a.id, a.kind, a.title, a.source, a.advice, a.why, stamp()))
            db.executemany('INSERT INTO change_zone VALUES(?,?)', [(a.id, z) for z in a.zones.split()])

        def link(db):
            x, y = LINKS.get(a.table) or sys.exit(f'link/unlink — лише для {", ".join(LINKS)}')
            db.execute(f'INSERT INTO {a.table} VALUES(?,?)' if a.cmd == 'link' else f'DELETE FROM {a.table} WHERE {x}=? AND {y}=?', (a.a, a.b))

        def mark(db):
            if a.ok not in ('ok', 'fail'):
                sys.exit('ok або fail')
            db.execute('INSERT INTO run(gate,ok,result,note,decision,head,at) VALUES(?,?,?,?,?,?,?)',
                       (a.gate, a.ok == 'ok', a.result, 'слово автора', decision(a.decision), git('rev-parse', '--short=8', 'HEAD').strip(), stamp()))

        if a.cmd in ('set', 'drop', 'link', 'unlink') and DECLARED.exists():
            sys.exit('межі цієї бази — у scope.toml: правити файл, далі apply')
        write({'apply': apply, 'decide': decide, 'propose': propose, 'link': link, 'unlink': link, 'mark': mark, 'drop': lambda db: remove(db, a.table, a.id),
               'release': lambda db: db.execute('INSERT INTO release(name,at) VALUES(?,?)', (a.name, stamp())),
               'confirm': lambda db: confirm(db, a.ids, decision(a.decision)), 'set': lambda db: put(db, a.table, a.id, a.pairs),
               'do': lambda db: fire(db, a.event, a.subjects, decision(a.decision), log_path(a.log))}[a.cmd], ' '.join(sys.argv[1:]))
    except store.Refused as x:
        sys.exit(f'⛔ {x}')


if __name__ == '__main__' and sys.argv[1:] == ['selfcheck']:
    selfcheck()
