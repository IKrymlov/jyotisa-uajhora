r"""Сховище: state.db (робоча база, поза git) і state.sql (вся база текстом, у git).

Кожна команда, що змінює базу: одна транзакція -> рядок у journal -> state.sql переписано цілком. Тому за журналом завжди видно, хто попереду:
  бази нема, пошкоджена або стара схема -> база з тексту (пошкоджена відкладається як state.db.old-…, не видаляється);
  база попереду (обрив між двома записами) -> текст пишеться знову;    текст попереду (git pull) -> база з тексту;
  у кожного є своє або текст правлено руками -> нічого не чіпається, вирішує людина.
"""
import datetime, hashlib, os, pathlib, sqlite3, sys, time

MARK = '-- sha256 '
NOT_KEPT = {'machine', 'state', 'event', 'transition', 'event_phase', 'now', 'meta'}      # зі schema.sql або обчислюється щоразу


class Refused(Exception):
    """стан файлів неоднозначний: нічого не змінено"""


def connect(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=20)
    try:
        for p in ('foreign_keys=ON', 'recursive_triggers=ON', 'synchronous=EXTRA'):  # recursive: INSERT OR REPLACE не обійде заборони видаляти
            db.execute('PRAGMA ' + p)
    except sqlite3.Error:
        db.close(); raise                                                            # Windows не пересуне відкритого файлу
    return db


def text_of(db):
    """детермінований дамп: таблиці за абеткою, рядки за первинним ключем"""
    out = []
    for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
        if t in NOT_KEPT:
            continue
        info = db.execute(f'PRAGMA table_info({t})').fetchall()
        cols = [i[1] for i in info]
        key = [i[1] for i in sorted((i for i in info if i[5]), key=lambda i: i[5])]
        values = " || ', ' || ".join(f'quote({c})' for c in cols)
        out += [f"INSERT INTO {t}({','.join(cols)}) VALUES({r});" for r, in db.execute(f"SELECT {values} FROM {t} ORDER BY {','.join(key)}")]
    return '\n'.join(out) + '\n'


def write_text(path, text):
    """цілком або ніяк"""
    head = '-- Уся база state.db текстом; пише state.py, руками не правити. Схема й правила — schema.sql.\n'
    data = (head + text + MARK + hashlib.sha256(text.encode()).hexdigest() + '\n').encode()
    if path.exists() and path.read_bytes() == data:
        return
    tmp = path.with_name(f'{path.name}.{os.getpid()}-{time.monotonic_ns()}.tmp')
    with open(tmp, 'wb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    for left in range(20, -1, -1):                # Windows не міняє файл, доки його хтось читає
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


def read_text(path):
    """None — файла нема; Refused — правлено руками або не злито"""
    if not path.exists():
        return None
    raw = path.read_bytes().decode('utf-8', 'replace').replace('\r\n', '\n')
    body, mark, tail = raw.partition('\n')[2].rpartition(MARK)
    if not mark or tail.strip() != hashlib.sha256(body.encode()).hexdigest():
        raise Refused(f'{path.name}: контрольна сума не та (правка руками або незлитий git). Узяти файл із git, або `state.py text`, якщо права база')
    return body


def build(path, text, schema):
    """таблиці -> дані -> правила; у тимчасовому файлі, потім на місце"""
    source = schema.read_text(encoding='utf-8')
    tables, rules = source.split('-- RULES\n')
    tmp = path if str(path) == ':memory:' else path.with_name(path.name + '.tmp')
    if tmp is not path:
        tmp.unlink(missing_ok=True)
    db = connect(tmp)
    try:
        db.execute('PRAGMA foreign_keys=OFF')
        db.executescript('BEGIN;\n' + tables + text + rules + '\nCOMMIT;')
        db.execute('PRAGMA foreign_keys=ON')
        db.execute("INSERT INTO meta VALUES('schema',?)", (hashlib.sha256(source.encode()).hexdigest(),))
        if not sound(db):
            raise sqlite3.DatabaseError('з тексту не виходить цілої бази')
    except BaseException:
        db.close(); raise
    if tmp is path:
        return db
    db.close()
    os.replace(tmp, path)
    return connect(path)


def sound(db):
    return db.execute('PRAGMA integrity_check').fetchall() == [('ok',)] and not db.execute('PRAGMA foreign_key_check').fetchall() \
        and db.execute("SELECT count(*) FROM meta WHERE name='schema'").fetchone()[0] == 1


def aside(path):
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    for p in (path, path.with_name(path.name + '-journal')):       # журнал SQLite йде разом зі своєю базою
        if p.exists():
            os.replace(p, p.with_name(f'{p.name}.old-{stamp}'))


def journal(db):
    return db.execute('SELECT id, at, command FROM journal ORDER BY id').fetchall()


def open_db(path, sql, schema, say=lambda s: print(s, file=sys.stderr), force=False):
    """force — вважати правою базу, хоч що є в тексті"""
    db = None
    if path.exists():
        try:
            db = connect(path)
            if not sound(db):
                raise sqlite3.DatabaseError('not sound')
        except sqlite3.DatabaseError as x:
            if db:
                db.close()
            if 'locked' in str(x) or 'busy' in str(x):             # пише інша сесія: це не пошкодження
                raise
            db = None
    text = None if force and db else read_text(sql)
    if db is None:
        if text is None and path.exists():
            raise Refused(f'{path.name} пошкоджена, а {sql.name} немає: узяти його з git')
        if path.exists():
            say(f'{path.name} пошкоджена: відкладено, зроблено нову з {sql.name}')
        aside(path)
        return build(path, text or '', schema)
    if text is not None and text != text_of(db):
        try:
            other = build(pathlib.Path(':memory:'), text, schema)
        except sqlite3.Error as x:
            db.close(); raise Refused(f'{sql.name} не лягає на schema.sql: {x}')
        mine, its = journal(db), journal(other); other.close()
        if len(its) > len(mine) and its[:len(mine)] == mine:
            db.close(); aside(path); say(f'{path.name} відставала від {sql.name}: зроблено нову')
            return build(path, text, schema)
        if not (len(mine) > len(its) and mine[:len(its)] == its):
            db.close(); raise Refused(f'{path.name} і {sql.name} розійшлися: у кожного є своє. Нічого не змінено; вирішити, що праве')
        say(f'{sql.name} відставав від {path.name}: записано знову')
    if db.execute("SELECT value FROM meta WHERE name='schema'").fetchone()[0] != hashlib.sha256(schema.read_text(encoding='utf-8').encode()).hexdigest():
        text = text_of(db); db.close(); say('schema.sql змінилася: базу перебудовано')
        db = build(path, text, schema)
    write_text(sql, text_of(db))
    return db
