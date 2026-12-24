"""Чи справді база відхиляє заборонене: python -m pytest state/engine -q. Бази — у пам'яті й у тимчасовій теці, справжньої не чіпає."""
import os, pathlib, random, shutil, sqlite3, subprocess, sys
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import engine as S
import store

SCHEMA = pathlib.Path(__file__).with_name('schema.sql')


class Model:
    """маленький проєкт: зони lib (change), rules (scope), docs (free); перевірки auto (lib) і eye (автор, lib)"""
    def __init__(self, db):
        self.db, self.n = db, 0
        x = db.execute
        x("INSERT INTO release(name,at) VALUES('v1','t')")
        for i, (z, rule) in enumerate((('lib', 'change'), ('rules', 'scope'), ('docs', 'free'))):
            x('INSERT INTO zone VALUES(?,?,?,?,?)', (z, i, z, z + '/', rule)); x('INSERT INTO now VALUES(?,?,0)', (z, z + '0'))
        x("INSERT INTO gate VALUES('auto',1,'auto','t',1),('eye',2,'author','t',1)"); x("INSERT INTO gate_zone VALUES('auto','lib'),('eye','lib')")
        x("INSERT INTO capability VALUES('cap',1,'t','p')"); x("INSERT INTO capability_gate VALUES('cap','auto')")
        S.settle(db)

    def say(self, imported=0):
        return self.db.execute("INSERT INTO decision(at,words,source,imported) VALUES('t','слова','s',?)", (imported,)).lastrowid

    def propose(self, i, *zones):
        self.db.execute("INSERT INTO change VALUES(?,'defect','t','s','accept','w','t')", (i,))
        self.db.executemany('INSERT INTO change_zone VALUES(?,?)', [(i, z) for z in zones])

    def do(self, event, change=None, decision=None, log='', new=False):
        m, s = ('change', change) if change else ('release', self.phase('name'))
        was = self.db.execute('SELECT state FROM current WHERE machine=? AND subject=?', (m, s)).fetchone()[0]
        to = self.db.execute('SELECT to_state FROM transition WHERE machine=? AND from_state=? AND event=?', (m, was, event)).fetchone()
        self.db.execute("INSERT INTO step(release,machine,subject,from_state,event,to_state,decision,log,at) VALUES(?,?,?,?,?,?,?,?,'t')",
                        (self.phase('id'), m, s, was, event, to[0] if to else was, self.say() if new else decision, log))

    def phase(self, col='state'): return self.db.execute(f'SELECT {col} FROM phase').fetchone()[0]
    def gate(self, g='auto'): return self.db.execute('SELECT state FROM gate_state WHERE id=?', (g,)).fetchone()[0]
    def edit(self, zone, sha): self.db.execute('UPDATE now SET sha=? WHERE zone=?', (sha, zone))
    def run(self, g='auto', ok=1, note='', decision=None, log='l'):
        self.db.execute("INSERT INTO run(gate,ok,result,log,note,decision,at) VALUES(?,?,'r',?,?,?,'t')", (g, ok, log, note, decision))

    def to_build(self): self.do('approve', new=True)
    def to_verify(self): self.to_build(); self.do('submit')
    def to_accept(self): self.to_verify(); self.run(); self.do('pass')
    def to_released(self): self.to_accept(); self.run('eye', decision=self.say()); self.do('publish', new=True)


@pytest.fixture
def m():
    return Model(store.build(pathlib.Path(':memory:'), '', SCHEMA))


def refused(what, f, *a, **k):
    with pytest.raises(sqlite3.IntegrityError, match=what):
        f(*a, **k)


# ---------- автомат
def test_each_machine_is_a_finite_automaton(m):
    """один початковий стан; δ — функція; усі стани досяжні; з кожного стану досяжний кінцевий; кожна подія десь діє"""
    q = lambda s, *a: m.db.execute(s, a).fetchall()
    for name, in q('SELECT name FROM machine'):
        kinds = dict(q('SELECT name, kind FROM state WHERE machine=?', name)); moves = q('SELECT from_state, event, to_state FROM transition WHERE machine=?', name)
        assert list(kinds.values()).count('initial') == 1 and len({(a, e) for a, e, _ in moves}) == len(moves)
        assert {e for e, in q('SELECT name FROM event WHERE machine=?', name)} == {e for _, e, _ in moves}
        def reach(s):
            seen = {s}
            while more := {b for a, _, b in moves if a in seen} - seen:
                seen |= more
            return seen
        assert reach(next(s for s, k in kinds.items() if k == 'initial')) == set(kinds)
        assert all(any(kinds[x] == 'final' for x in reach(s)) for s in kinds)
    assert not q("SELECT 1 FROM transition WHERE machine='release' AND from_state='released'")
    assert {e for e, in q('SELECT DISTINCT event FROM event_phase')} <= {e for e, in q("SELECT name FROM event WHERE machine='change'")}


def test_the_whole_way(m):
    m.propose('c', 'lib'); m.do('accept', 'c', new=True); m.to_build(); m.edit('lib', 'lib1'); m.do('finish', 'c', log='l'); m.do('submit'); m.run(); m.do('pass')
    m.run('eye', decision=m.say()); m.do('publish', new=True); assert m.phase() == 'released'
    for e in ('rescope', 'fail', 'approve'): refused('такого переходу немає', m.do, e, new=True, log='l')
    refused('випуск закрито', m.run, ok=0); m.propose('n'); refused('випуск закрито', m.do, 'reject', 'n', new=True)
    m.db.execute("INSERT INTO release(name,at) VALUES('v2','t')"); assert m.phase() == 'scope'
    m.do('reject', 'n', new=True); m.to_build(); refused('попередньому випуску', m.do, 'reopen', 'c', log='l')


def test_no_phase_is_skipped(m):
    for e in ('submit', 'pass', 'publish', 'fail'): refused('такого переходу немає', m.do, e, new=True, log='l')
    refused('одночасно лише один', m.db.execute, "INSERT INTO release(name,at) VALUES('v2','t')")
    refused('не чинному випуску', m.db.execute, "INSERT INTO step(release,machine,subject,from_state,event,to_state,decision,at) VALUES(9,'release','v1','scope','approve','build',1,'t')")
    d = m.say(); refused('такого переходу немає', m.db.execute, f"INSERT INTO step(release,machine,subject,from_state,event,to_state,decision,at) VALUES(1,'release','v1','scope','approve','released',{d},'t')")


# ---------- межі
def test_the_scope_is_closed_by_a_new_word_of_the_author(m):
    refused('слово автора', m.do, 'approve'); refused('взято з документів', m.do, 'approve', decision=m.say(imported=1))
    m.propose('c'); refused('чекає слова автора', m.do, 'approve', new=True); m.do('defer', 'c', new=True)
    m.db.execute("INSERT INTO boundary VALUES('b',1,'out','w','s',NULL)"); refused('без рішення автора', m.do, 'approve', new=True); m.db.execute('UPDATE boundary SET decision=1')
    m.db.execute("INSERT INTO capability VALUES('x',2,'t','p')"); refused('нічим не доведено', m.do, 'approve', new=True); m.db.execute("DELETE FROM capability WHERE id='x'")
    d = m.say(); m.do('approve', decision=d); m.do('submit'); m.run(); m.do('pass'); m.run('eye', decision=d); refused('вже використано', m.do, 'publish', decision=d)


def test_nothing_enters_after_the_scope(m):
    m.to_build()
    for t in 'pin zone gate gate_zone capability capability_gate boundary consumer'.split():
        if m.db.execute(f'SELECT 1 FROM {t}').fetchone(): refused('межі закрито', m.db.execute, f'DELETE FROM {t}')
    refused('межі закрито', m.db.execute, "INSERT INTO pin VALUES('a','b','c')"); refused('межі закрито', m.db.execute, "UPDATE capability SET promise='x'")
    m.propose('n', 'lib'); refused('не на цьому етапі', m.do, 'accept', 'n', new=True); m.do('defer', 'n', new=True)
    refused('не на цьому етапі', m.do, 'revive', 'n', new=True)


def test_a_decided_change_keeps_its_words(m):
    m.propose('c', 'lib'); m.db.execute("UPDATE change SET why='x'"); m.do('accept', 'c', new=True)
    refused('вже вирішено', m.db.execute, "UPDATE change SET why='y'"); refused('її зони', m.db.execute, "INSERT INTO change_zone VALUES('c','rules')")
    refused('не видаляють', m.db.execute, 'DELETE FROM change'); refused('не на цьому етапі', m.do, 'finish', 'c', log='l')
    m.to_build(); refused('не зроблено', m.do, 'submit'); refused('потрібен доказ', m.do, 'finish', 'c'); m.do('finish', 'c', log='l'); m.do('submit')


# ---------- зони
def test_a_zone_changes_only_where_it_may(m):
    m.edit('docs', 'd1'); m.edit('rules', 'r1'); m.propose('c', 'rules'); m.do('accept', 'c', new=True)
    m.edit('lib', 'lib1'); refused('там, де цього не можна', m.do, 'approve', new=True); m.edit('lib', 'lib0'); m.to_build()
    m.edit('lib', 'lib1'); m.do('finish', 'c', log='l'); refused('«lib»', m.do, 'submit'); m.edit('lib', 'lib0'); m.edit('rules', 'r2'); m.do('submit')
    m.edit('rules', 'r3'); m.run(); refused('«rules»', m.do, 'pass')


def test_a_forbidden_edit_is_not_washed_away_by_a_step(m):
    m.to_verify(); m.edit('lib', 'lib1'); m.do('fail', log='l'); refused('«lib»', m.do, 'submit'); m.do('rescope', new=True); refused('«lib»', m.do, 'approve', new=True)
    m.propose('c', 'lib'); m.do('accept', 'c', new=True); m.to_build(); m.do('finish', 'c', log='l'); m.do('submit'); assert m.phase() == 'verify'


# ---------- перевірки
def test_a_gate_is_a_function_of_its_last_run_and_files(m):
    m.to_verify(); assert m.gate() == 'none'; refused('не було', m.do, 'pass')
    m.run(ok=0); assert m.gate() == 'red'; refused('червона', m.do, 'pass'); refused('лише з поясненням', m.run); m.run(note='інший компілятор'); assert m.gate() == 'green'
    refused('повторювати нема чого', m.run); m.edit('lib', 'x'); assert m.gate() == 'stale'; m.edit('lib', 'lib0'); assert m.gate() == 'green'
    m.edit('docs', 'x'); assert m.gate() == 'green'; refused('журнал', m.run, 'auto', log=''); refused('немає такої', m.run, 'nope')
    m.do('pass'); refused('«eye» — не було', m.do, 'publish', new=True); refused('лише автор', m.run, 'eye'); refused('рішення з документів', m.run, 'eye', decision=m.say(imported=1)); m.run('eye', decision=m.say())
    m.db.execute("UPDATE now SET dirty=1 WHERE zone='lib'"); refused('не закомічено', m.do, 'publish', new=True); m.db.execute('UPDATE now SET dirty=0'); m.do('publish', new=True)


# ---------- гальмо
def test_the_brake(m):
    m.propose('c', 'lib'); m.do('accept', 'c', new=True); m.to_build()
    for _ in range(2): m.do('finish', 'c', log='l'); m.do('reopen', 'c', log='l')
    refused('двічі', m.do, 'finish', 'c', log='l'); refused('слово автора', m.do, 'resume', 'c'); m.do('resume', 'c', new=True); m.do('finish', 'c', log='l')
    for _ in range(2): m.do('submit'); m.do('fail', log='l')
    refused('двічі', m.do, 'submit'); m.do('resume', new=True); m.do('submit'); refused('потрібен доказ', m.do, 'fail')


def test_history_only_grows(m):
    m.to_accept()
    for t in 'decision release step snapshot run run_zone journal'.split():
        if t == 'journal': m.db.execute("INSERT INTO journal(at,command) VALUES('t','c')")
        refused('історія', m.db.execute, f'DELETE FROM {t}'); col = {'run_zone': 'sha', 'snapshot': 'sha', 'decision': 'words', 'step': 'log'}.get(t, 'at')
        refused('історія', m.db.execute, f"UPDATE {t} SET {col}='x'")
    refused('історія', m.db.execute, "INSERT OR REPLACE INTO decision VALUES(1,'t','інші слова','s',0)")


@pytest.mark.parametrize('seed', range(6))
def test_no_random_walk_breaks_the_rules(seed):
    """1500 випадкових спроб: що б не робили, вперед — лише по одному етапу й без самовільних змін, випуск — лише з усіма зеленими перевірками"""
    r = random.Random(seed); m = Model(store.build(pathlib.Path(':memory:'), '', SCHEMA)); order = ['scope', 'build', 'verify', 'accept', 'released']; done = out = 0
    q = lambda s, *a: [x for x, in m.db.execute(s, a)]
    every = {k: q('SELECT name FROM event WHERE machine=?', k) for k in ('release', 'change')}
    for i in range(1500):
        was, ids = m.phase(), q('SELECT id FROM change')
        bad = q("SELECT count(*) FROM zone_state WHERE changed AND NOT allowed AND NOT (covered AND (SELECT state FROM phase)='scope')")[0]
        green = m.gate() == m.gate('eye') == 'green'
        try:
            k = r.random()
            if k < .3:
                ahead = q("SELECT event FROM transition WHERE machine='release' AND from_state=? AND kind='forward'", was)
                m.do(r.choice(ahead if ahead and r.random() < .7 else every['release']), new=r.random() < .8, log=r.choice(('l', '')))
            elif k < .65 and ids:
                c = r.choice(ids); can = q("SELECT event FROM transition t JOIN current u ON u.machine=t.machine AND u.state=t.from_state WHERE u.machine='change' AND u.subject=?", c)
                m.do(r.choice(can if r.random() < .7 else every['change']), c, new=r.random() < .8, log='l')
            elif k < .655: m.propose(f'c{i}', r.choice(('lib', 'rules')))
            elif k < .68: m.edit(r.choice(('lib', 'rules', 'docs')), r.choice('01'))
            elif k < .95: m.run(r.choice(('auto', 'eye')), ok=r.random() < .9, note='n', decision=m.say())
            elif was == 'released': m.db.execute('INSERT INTO release(name,at) VALUES(?,?)', (f'r{i}', 't')); continue
        except sqlite3.IntegrityError:
            out += 1; assert m.phase() == was; continue
        now = m.phase(); assert order.index(now) - order.index(was) <= 1, (was, now)
        if order.index(now) > order.index(was): assert not bad
        if now == 'released' != was: assert green and not q("SELECT 1 FROM change_state WHERE state='accepted'"); done += 1
    assert out > 200 and done > 0, (out, done)


# ---------- сховище
@pytest.fixture
def base(tmp_path):
    f = (tmp_path / 'state.db', tmp_path / 'state.sql', SCHEMA)
    def act(note, files=f):
        db = store.open_db(*files, say=lambda s: None); db.execute("INSERT INTO journal(at,command) VALUES('t',?)", (note,)); return db
    db = store.open_db(*f); Model(db).to_accept(); db.execute("INSERT INTO journal(at,command) VALUES('t','a')"); store.write_text(f[1], store.text_of(db)); db.close()
    return f, act


def text(f):
    db = store.open_db(*f, say=lambda s: None); t = store.text_of(db); db.close(); return t


@pytest.mark.parametrize('harm', ['missing', 'garbage', 'empty', 'half'])
def test_a_lost_base_is_made_from_the_text(base, harm):
    f, _ = base; good, raw = text(f), f[0].read_bytes()
    f[0].unlink() if harm == 'missing' else f[0].write_bytes({'garbage': b'x' * 5000, 'empty': b'', 'half': raw[:len(raw) // 2]}[harm])
    assert text(f) == good; db = store.open_db(*f); refused('історія', db.execute, 'DELETE FROM step'); assert db.execute('SELECT state FROM phase').fetchone()[0] == 'accept'; db.close()
    assert len(list(f[0].parent.glob('state.db.old-*'))) == (harm != 'missing')


def test_the_one_ahead_wins_and_a_fork_stops(base, tmp_path):
    f, act = base; old_db, old_sql = f[0].read_bytes(), f[1].read_bytes()
    db = act('b'); ahead = store.text_of(db); db.close(); assert text(f) == ahead == store.read_text(f[1])            # обрив до запису тексту
    f[0].write_bytes(old_db); assert text(f) == ahead                                                                 # git pull: текст попереду
    f[1].write_bytes(old_sql); act('c').close(); mine = f[0].read_bytes(); db = act('d', (tmp_path / 'x.db', tmp_path / 'x.sql', SCHEMA)); db.close()
    other = tmp_path / 'o'; other.mkdir(); (other / 'state.sql').write_bytes(old_sql); g = (other / 'state.db', other / 'state.sql', SCHEMA)
    db = act('z', g); store.write_text(g[1], store.text_of(db)); db.close(); f[1].write_bytes(g[1].read_bytes())
    with pytest.raises(store.Refused, match='розійшлися'): text(f)
    assert f[0].read_bytes() == mine


def test_a_text_edited_by_hand_stops(base):
    f, _ = base; good = f[1].read_bytes(); f[1].write_bytes(good.replace('слова'.encode(), 'інші слова'.encode()))
    with pytest.raises(store.Refused, match='контрольна сума'): text(f)
    db = store.open_db(*f, force=True); db.close(); assert f[1].read_bytes() == good
    f[1].write_bytes(good.replace(b'\n', b'\r\n')); text(f)                                                           # autocrlf — не правка


def test_a_new_schema_keeps_the_data(base, tmp_path):
    f, _ = base; good = text(f); s = tmp_path / 'schema.sql'; s.write_text(SCHEMA.read_text(encoding='utf-8') + '-- новіша\n', encoding='utf-8')
    assert text((f[0], f[1], s)) == good


def test_files_find_their_zone():
    zones = [('a', 'x/one.py *.md'), ('b', 'x/ build_*.bat')]
    assert [S.zone_of(p, zones) for p in ('x/one.py', 'x/two/three.py', 'r.md', 'd/r.md', 'build_1.bat', 'other')] == ['a', 'b', 'a', None, 'b', None]


# ---------- каталог і ETL
def ladder(m):
    m.db.execute("INSERT INTO ladder VALUES('k','low',1,'t','p'),('k','mid',2,'t','p'),('k','top',3,'t','p')"); m.db.execute("INSERT INTO gate VALUES('etl',0,'auto','t',1)"); m.db.execute("INSERT INTO gate_zone VALUES('etl','docs')")


def see(m, **levels):
    """один прогін ETL: {пункт: щабель}"""
    m.db.execute("UPDATE now SET sha=sha||'+' WHERE zone='docs'"); m.run('etl'); n = m.db.execute('SELECT max(id) FROM run').fetchone()[0]
    S.load(m.db, n, {i: ('k', i, v, 'p', 's') for i, v in levels.items()})


def items(m): return dict(m.db.execute('SELECT id, state FROM item_state'))


def test_the_catalogue_is_written_by_etl_alone_and_only_the_difference(m):
    ladder(m); refused('лише ETL', m.db.execute, "INSERT INTO fact(run,item,kind,title,level,proof,source) VALUES(1,'a','k','t','low','p','s')")
    m.run('etl', ok=0); refused('лише ETL', m.db.execute, "INSERT INTO fact(run,item,kind,title,level,proof,source) VALUES(1,'a','k','t','low','p','s')")
    count = lambda: m.db.execute('SELECT count(*) FROM fact').fetchone()[0]
    see(m, a='low', b='top'); assert count() == 2; see(m, a='low', b='top'); assert count() == 2; see(m, a='mid'); assert count() == 4 and items(m) == {'a': 'new'}
    see(m); see(m); assert count() == 5 and not items(m); see(m, b='low'); assert items(m) == {'b': 'new'}
    refused('такого щабля немає', see, m, a='none'); refused('історія', m.db.execute, 'DELETE FROM fact'); refused('історія', m.db.execute, "UPDATE fact SET level='top'")


def test_a_target_is_a_part_of_the_scope(m):
    ladder(m); refused('каталог не звірено', m.do, 'approve', new=True); see(m, a='low', b='mid', c='top')
    refused('цілі не має', m.do, 'approve', new=True); refused('такого щабля немає', m.db.execute, "INSERT INTO item(id,kind,target) VALUES('a','k','none')")
    refused('CHECK', m.db.execute, "INSERT INTO item(id,kind,target) VALUES('a','k','')")
    m.db.execute("INSERT INTO item(id,kind,target,why) VALUES('a','k','','w'),('b','k','top',''),('c','k','mid','w')"); assert items(m) == {'a': 'out', 'b': 'open', 'c': 'ready'}
    refused('без рішення автора', m.do, 'approve', new=True); m.db.execute("UPDATE item SET decision=? WHERE why<>''", (m.say(),)); m.to_build()
    for x in ("UPDATE item SET target='low'", 'DELETE FROM item', "INSERT INTO item(id,kind,target) VALUES('z','k','low')", 'DELETE FROM ladder'): refused('межі закрито', m.db.execute, x)
    refused('нижче цілі', m.do, 'submit'); see(m, a='low', b='top', c='top'); m.db.execute("SAVEPOINT x"); see(m, a='low', b='top', c='top', n='mid'); refused('після затвердження', m.do, 'submit')
    see(m, a='low', b='top', c='top', n='top'); m.do('submit'); m.db.execute('ROLLBACK TO x'); see(m, a='low', b='top'); refused('зникло', m.do, 'submit'); see(m, a='low', b='top', c='mid'); m.do('submit')
    see(m, a='low', b='mid', c='mid'); m.run(); refused('нижче цілі', m.do, 'pass')


TOML = {'zone': {z: {'title': z, 'paths': z + '/', 'rule': r} for z, r in (('lib', 'change'), ('rules', 'scope'), ('docs', 'free'))},
        'gate': {'auto': {'who': 'auto', 'title': 't', 'minutes': 1, 'zones': 'lib'}, 'etl': {'who': 'auto', 'title': 't', 'minutes': 1, 'zones': 'docs'}},
        'capability': {'cap': {'title': 't', 'promise': 'p', 'gates': 'auto'}}, 'boundary': {'b': {'kind': 'out', 'what': 'w', 'source': 's'}},
        'catalog': {'k': {'target': 'top', 'ladder': [['low', 't', 'p'], ['top', 't', 'p']], 'except': {'a': ['', 'пізніше']}}}}


def test_the_declaration_makes_the_scope_and_keeps_the_words(m):
    m.db.execute('PRAGMA foreign_keys=OFF'); assert 'zone' in S.declare(m.db, TOML); assert S.declare(m.db, TOML, dry=True) == []
    see(m, a='low', b='low'); assert S.declare(m.db, TOML, dry=True) == ['item']; S.declare(m.db, TOML); assert items(m) == {'a': 'out', 'b': 'open'}
    m.db.execute("UPDATE boundary SET decision=1"); m.db.execute("UPDATE item SET decision=1 WHERE id='a'"); word = lambda t, i: m.db.execute(f'SELECT decision FROM {t} WHERE id=?', (i,)).fetchone()[0]
    see(m, a='low', b='low', c='top'); S.declare(m.db, TOML); assert word('item', 'a') == 1 and items(m)['c'] == 'ready'
    other = TOML | {'boundary': {'b': {'kind': 'out', 'what': 'інше', 'source': 's'}}}; S.declare(m.db, other); assert word('boundary', 'b') is None and word('item', 'a') == 1
    with pytest.raises(SystemExit, match='немає полів'): S.declare(m.db, TOML | {'pin': {'p': {'valu': '1'}}})
    see(m, b='low'); assert items(m)['a'] == 'out'
    with pytest.raises(SystemExit, match='не з каталогу'): S.declare(m.db, TOML)


@pytest.mark.parametrize('rows, why', [([('a', 'k', 't', 'low', 'p', 's')], None), ([('a', 'k', 't', 'low', 'p', 's')] * 2, 'двічі'), ([('x.md', 'не розібрано')], 'не розібрано'),
                                       ([('a', 'k', '', 'low', 'p', 's')], 'непорожніх'), ([('a', 'k', 't', 'high', 'p', 's')], 'щабля'), ([], 'ЧЕРВОНА')])
def test_etl_takes_all_or_nothing(monkeypatch, rows, why):
    import types
    monkeypatch.setitem(sys.modules, 'extract', types.SimpleNamespace(rows=lambda: iter(rows))); text, got = S.etl_text({('k', 'low')})
    assert (got is None) == bool(why) and (why or 'пунктів 1') in text


def test_zones_reach_beside_and_outside(tmp_path, monkeypatch):
    import subprocess
    top = tmp_path / 'repo'; (top / 'part/_state').mkdir(parents=True); (top / 'data').mkdir(); far = tmp_path / 'far'; far.mkdir()
    g = lambda *a: subprocess.run(['git', '-C', str(top), *a], check=True, capture_output=True)
    (top / 'part/a.txt').write_text('1'); (top / 'data/d.txt').write_text('1'); (top / 'else.txt').write_text('1'); (top / '.gitignore').write_text('box/'); g('init'); g('add', '.'); g('-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-m', 'x')
    for n in 'HERE ROOT TOP DB SQL SCOPE DECLARED'.split(): monkeypatch.setattr(S, n, None)
    monkeypatch.setenv('FAR', str(far)); monkeypatch.setattr(sys, 'path', list(sys.path)); S.use(top / 'part/_state'); assert S.ROOT == top / 'part' and S.TOP == top.resolve()
    assert set(S.files()) == {'a.txt'} and set(S.files('../data/')) == {'a.txt', '../data/d.txt'}
    m = Model(store.build(pathlib.Path(':memory:'), '', SCHEMA)); m.db.execute('PRAGMA foreign_keys=OFF'); m.db.execute('DELETE FROM zone')
    m.db.execute("INSERT INTO zone VALUES('own',1,'t','a.txt','free'),('data',2,'t','../data/','free'),('far',3,'t','$FAR/x.exe','free'),('box',4,'t','!box/','free'),('other',5,'t','../../far/','free')")
    def look(): S.refresh(m.db); return {z: (s, d) for z, s, d in m.db.execute('SELECT zone, sha, dirty FROM now')}
    was = look(); assert not any(d for _, d in was.values())
    (top / 'data/d.txt').write_text('2'); (top / 'data/новий.txt').write_text('2'); now = look(); assert now['data'][0] != was['data'][0] and now['data'][1] and now['own'] == was['own'] and '../data/новий.txt' in S.files('../data/')
    (far / 'x.exe').write_bytes(b'1'); (top / 'part/box').mkdir(); (top / 'part/box/b').write_text('1'); then = look(); assert [z for z in then if then[z] != now[z]] == ['box', 'far', 'other'] or {z for z in then if then[z] != now[z]} == {'box', 'far', 'other'}


@pytest.mark.parametrize('autocrlf', ['false', 'true', 'input'])
def test_a_copy_with_other_line_endings_is_the_same(tmp_path, monkeypatch, autocrlf):
    """копія робочої теки, де git налаштовано інакше: CRLF у файлі, LF в індексі — це не правка; справжня правка — правка"""
    a, b = tmp_path / 'a', tmp_path / 'b'; (a / 'state').mkdir(parents=True)
    g = lambda top, *x: subprocess.run(['git', '-C', str(top), *x], check=True, capture_output=True)
    g(a, 'init', '-q'); g(a, 'config', 'core.autocrlf', 'input'); g(a, 'config', 'core.safecrlf', 'false')
    (a / 'one.bat').write_bytes(b'x\r\ny\r\n'); (a / 'two.bat').write_bytes(b'z\r\n'); g(a, 'add', '.')
    g(a, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 't')
    shutil.copytree(a, b); g(b, 'config', 'core.autocrlf', autocrlf); os.utime(b / 'one.bat', (1, 1)); os.utime(b / 'two.bat', (1, 1))
    for n in 'HERE ROOT TOP DB SQL SCOPE DECLARED'.split(): monkeypatch.setattr(S, n, None)
    monkeypatch.setattr(sys, 'path', list(sys.path)); S.use(a / 'state'); there = S.files(); S.use(b / 'state')
    assert S.files() == there and not any(dirty for _, dirty in there.values())
    (b / 'two.bat').write_bytes(b'w\r\n'); now = S.files(); assert now['one.bat'] == there['one.bat'] and now['two.bat'][1] and now['two.bat'][0] != there['two.bat'][0]


def test_a_row_in_use_says_who_uses_it(m):
    with pytest.raises(SystemExit, match='gate_zone auto lib.*unlink'): S.remove(m.db, 'gate', 'auto')
    with pytest.raises(SystemExit, match='немає такого'): S.remove(m.db, 'gate', 'nope')
    m.db.execute("DELETE FROM gate_zone WHERE gate='auto'"); m.db.execute("DELETE FROM capability_gate WHERE gate='auto'"); S.remove(m.db, 'gate', 'auto')
    assert not m.db.execute("SELECT 1 FROM gate WHERE id='auto'").fetchall()
