-- Машина станів проєкту: одна схема, окрема база в кожного проєкту. Опис — README.md рушія; потрібен SQLite 3.47+ (вираз у raise).
-- Частина 1 — автомат (Q, Σ, δ, q0, F) як дані та таблиці проєкту; частина 2 (після «-- RULES») — подання й тригери:
-- при відновленні з state.sql вони створюються після даних, бо правила діють на нові кроки, а не на записану історію.
-- Поточний стан ніде не зберігається: він — згортка кроків (подання current), тож «переставити» його нема де.

-- ===== автомат: лише тут, у state.sql не пишеться =====
CREATE TABLE machine(name TEXT PRIMARY KEY, title TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE state(machine TEXT NOT NULL REFERENCES machine, name TEXT NOT NULL, ord INT NOT NULL, kind TEXT NOT NULL CHECK(kind IN('initial','middle','final')),
  title TEXT NOT NULL, may TEXT NOT NULL, PRIMARY KEY(machine,name)) WITHOUT ROWID;
CREATE UNIQUE INDEX one_initial ON state(machine) WHERE kind='initial';
-- needs: decision — нове слово автора; log — файл доказу; none — досить, щоб ніщо не тримало (blocker)
CREATE TABLE event(machine TEXT NOT NULL REFERENCES machine, name TEXT NOT NULL, title TEXT NOT NULL, needs TEXT NOT NULL CHECK(needs IN('decision','log','none')),
  PRIMARY KEY(machine,name)) WITHOUT ROWID;
-- δ: (стан, подія) -> один стан; kind: forward — уперед, fail — повернення через невдачу (рахується гальмом), author — хід автора
CREATE TABLE transition(machine TEXT NOT NULL, from_state TEXT NOT NULL, event TEXT NOT NULL, to_state TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN('forward','fail','author')), PRIMARY KEY(machine,from_state,event),
  FOREIGN KEY(machine,from_state) REFERENCES state, FOREIGN KEY(machine,to_state) REFERENCES state, FOREIGN KEY(machine,event) REFERENCES event) WITHOUT ROWID;
-- на яких етапах випуску можлива подія зміни; події нема в таблиці — на будь-якому, крім «Випущено»
CREATE TABLE event_phase(event TEXT NOT NULL, phase TEXT NOT NULL, PRIMARY KEY(event,phase)) WITHOUT ROWID;

INSERT INTO machine VALUES('release','Випуск'),('change','Зміна');
INSERT INTO state VALUES
 ('release','scope',   1,'initial','Межі',      'вирішувати, що входить: можливості, межі, перевірки, зміни; продукту не змінювати'),
 ('release','build',   2,'middle', 'Розробка',  'змінювати лише ті зони, які названо в прийнятих змінах'),
 ('release','verify',  3,'middle', 'Перевірка', 'лише запускати перевірки; продукту не змінювати, вади — у зміни'),
 ('release','accept',  4,'middle', 'Приймання', 'автор дивиться, комітить, ставить тег; нічого не змінювати'),
 ('release','released',5,'final',  'Випущено',  'нічого: далі лише новий випуск'),
 ('change','proposed',1,'initial','чекає автора','описати, порадити'),
 ('change','accepted',2,'middle', 'у роботі',   'робити на етапі «Розробка»'),
 ('change','done',    3,'final',  'зроблено',   'нічого'),
 ('change','deferred',4,'final',  'відкладено', 'нічого, доки автор не поверне'),
 ('change','rejected',5,'final',  'відхилено',  'нічого, доки автор не поверне');
INSERT INTO event VALUES
 ('release','approve','межі затверджено','decision'), ('release','submit','усе зроблено, далі лише перевірка','none'),
 ('release','pass','автоматичні перевірки зелені','none'), ('release','publish','випущено','decision'),
 ('release','fail','перевірка знайшла ваду','log'), ('release','rescope','переглянути межі','decision'),
 ('release','resume','іти далі після двох повернень','decision'),
 ('change','accept','робити в цьому випуску','decision'), ('change','defer','відкласти','decision'), ('change','reject','не робити','decision'),
 ('change','withdraw','зняти з випуску','decision'), ('change','finish','зроблено','log'), ('change','reopen','виявилося, що не зроблено','log'),
 ('change','revive','повернути до розгляду','decision'), ('change','resume','іти далі після двох повернень','decision');
INSERT INTO transition VALUES
 ('release','scope','approve','build','forward'), ('release','build','submit','verify','forward'), ('release','verify','pass','accept','forward'),
 ('release','accept','publish','released','forward'), ('release','verify','fail','build','fail'), ('release','accept','fail','build','fail'),
 ('release','build','rescope','scope','author'), ('release','verify','rescope','scope','author'), ('release','accept','rescope','scope','author'),
 ('release','build','resume','build','author'),
 ('change','proposed','accept','accepted','forward'), ('change','proposed','defer','deferred','author'), ('change','proposed','reject','rejected','author'),
 ('change','accepted','finish','done','forward'), ('change','accepted','withdraw','deferred','author'), ('change','accepted','resume','accepted','author'),
 ('change','done','reopen','accepted','fail'), ('change','deferred','revive','proposed','author'), ('change','rejected','revive','proposed','author');
INSERT INTO event_phase VALUES('accept','scope'),('withdraw','scope'),('finish','build'),('reopen','build'),('resume','build'),('revive','scope');

-- ===== межі випуску: змінюються лише на етапі «Межі» =====
CREATE TABLE pin(id TEXT PRIMARY KEY, value TEXT NOT NULL, what TEXT NOT NULL) WITHOUT ROWID;              -- закріплене: ревізії, хеші, числа
-- зона — файли, що змінюються разом; файл належить першій (ord) зоні, чий шлях підходить. rule: free — завжди; scope — на етапі
-- «Межі» або зміною; change — лише прийнятою зміною на етапі «Розробка»
CREATE TABLE zone(id TEXT PRIMARY KEY, ord INT NOT NULL UNIQUE, title TEXT NOT NULL, paths TEXT NOT NULL, rule TEXT NOT NULL CHECK(rule IN('free','scope','change'))) WITHOUT ROWID;
CREATE TABLE gate(id TEXT PRIMARY KEY, ord INT NOT NULL UNIQUE, who TEXT NOT NULL CHECK(who IN('auto','author')), title TEXT NOT NULL, minutes REAL NOT NULL) WITHOUT ROWID;
CREATE TABLE gate_zone(gate TEXT NOT NULL REFERENCES gate, zone TEXT NOT NULL REFERENCES zone, PRIMARY KEY(gate,zone)) WITHOUT ROWID;
CREATE TABLE capability(id TEXT PRIMARY KEY, ord INT NOT NULL UNIQUE, title TEXT NOT NULL, promise TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE capability_gate(capability TEXT NOT NULL REFERENCES capability, gate TEXT NOT NULL REFERENCES gate, PRIMARY KEY(capability,gate)) WITHOUT ROWID;
-- out — чого не робимо (потрібне рішення автора); limit — відоме обмеження, не вада
CREATE TABLE boundary(id TEXT PRIMARY KEY, ord INT NOT NULL UNIQUE, kind TEXT NOT NULL CHECK(kind IN('out','limit')), what TEXT NOT NULL, source TEXT NOT NULL,
  decision INT REFERENCES decision) WITHOUT ROWID;
-- хто бере результат; compare: «наш шлях = їхній шлях», змінні середовища як $NAME
CREATE TABLE consumer(id TEXT PRIMARY KEY, ord INT NOT NULL UNIQUE, title TEXT NOT NULL, takes TEXT NOT NULL, compare TEXT NOT NULL) WITHOUT ROWID;

-- каталог: скінченний перелік того, з чого складається проєкт. Рядки й рівні привозить ETL (перевірка etl), ціль — межа випуску.
-- ladder — щаблі виду, від найнижчого; item.target='' — свідомо поза випуском; why — чому ціль не така, як в усього виду: виняток, його підтверджує автор
CREATE TABLE ladder(kind TEXT NOT NULL, level TEXT NOT NULL, ord INT NOT NULL, title TEXT NOT NULL, proof TEXT NOT NULL, PRIMARY KEY(kind,level), UNIQUE(kind,ord)) WITHOUT ROWID;
CREATE TABLE item(id TEXT PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL, why TEXT NOT NULL DEFAULT '', decision INT REFERENCES decision, CHECK(target<>'' OR why<>'')) WITHOUT ROWID;

-- ===== історія: лише додається =====
CREATE TABLE decision(id INTEGER PRIMARY KEY, at TEXT NOT NULL, words TEXT NOT NULL CHECK(words<>''), source TEXT NOT NULL,
  imported INT NOT NULL DEFAULT 0 CHECK(imported IN(0,1)));                                               -- 1 — узято з документів до бази
CREATE TABLE release(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, at TEXT NOT NULL);
CREATE TABLE change(id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN('defect','feature','question','chore')), title TEXT NOT NULL, source TEXT NOT NULL,
  advice TEXT NOT NULL CHECK(advice IN('accept','defer','reject')), why TEXT NOT NULL, at TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE change_zone(change TEXT NOT NULL REFERENCES change, zone TEXT NOT NULL REFERENCES zone, PRIMARY KEY(change,zone)) WITHOUT ROWID;
CREATE TABLE step(id INTEGER PRIMARY KEY, release INT NOT NULL REFERENCES release, machine TEXT NOT NULL, subject TEXT NOT NULL, from_state TEXT NOT NULL,
  event TEXT NOT NULL, to_state TEXT NOT NULL, decision INT REFERENCES decision, log TEXT NOT NULL DEFAULT '', head TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
CREATE INDEX step_subject ON step(machine,subject,id);
CREATE TABLE snapshot(id INTEGER PRIMARY KEY, zone TEXT NOT NULL, sha TEXT);      -- узгоджений вміст зони; NULL — зону перевизначено
CREATE TABLE run(id INTEGER PRIMARY KEY, gate TEXT NOT NULL, ok INT NOT NULL CHECK(ok IN(0,1)), result TEXT NOT NULL, log TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', decision INT REFERENCES decision, head TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
CREATE INDEX run_gate ON run(gate,id);
CREATE TABLE run_zone(run INT NOT NULL REFERENCES run, zone TEXT NOT NULL, sha TEXT NOT NULL, PRIMARY KEY(run,zone)) WITHOUT ROWID;   -- на якому вмісті
-- що ETL побачив: рядок лише тоді, коли щось змінилося проти попереднього (SCD, тип 2); level='' — у джерелі вже нема
CREATE TABLE fact(id INTEGER PRIMARY KEY, run INT NOT NULL REFERENCES run, item TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, level TEXT NOT NULL,
  proof TEXT NOT NULL, source TEXT NOT NULL);
CREATE INDEX fact_item ON fact(item,id);
CREATE TABLE journal(id INTEGER PRIMARY KEY, at TEXT NOT NULL, command TEXT NOT NULL);

-- чинний вміст файлів; рахує state.py перед кожною командою, у state.sql не пишеться
CREATE TABLE now(zone TEXT PRIMARY KEY, sha TEXT NOT NULL, dirty INT NOT NULL) WITHOUT ROWID;
CREATE TABLE meta(name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;

-- RULES
CREATE VIEW current AS
 SELECT m.machine, m.subject, coalesce((SELECT to_state FROM step s WHERE s.machine=m.machine AND s.subject=m.subject ORDER BY s.id DESC LIMIT 1),
  (SELECT name FROM state i WHERE i.machine=m.machine AND i.kind='initial')) AS state
 FROM (SELECT 'release' AS machine, name AS subject FROM release UNION ALL SELECT 'change', id FROM change) m;
CREATE VIEW phase AS SELECT r.id, r.name, c.state FROM release r JOIN current c ON c.machine='release' AND c.subject=r.name ORDER BY r.id DESC LIMIT 1;
-- випуск, у який зміну взято
CREATE VIEW change_state AS SELECT c.*, u.state,
 (SELECT s.release FROM step s WHERE s.machine='change' AND s.subject=c.id AND s.event='accept' ORDER BY s.id DESC LIMIT 1) AS release
 FROM change c JOIN current u ON u.machine='change' AND u.subject=c.id;
-- невдач після останнього «іти далі»
CREATE VIEW fails AS SELECT c.machine, c.subject, (SELECT count(*) FROM step s JOIN transition t USING(machine,from_state,event)
  WHERE s.machine=c.machine AND s.subject=c.subject AND t.kind='fail'
  AND s.id>coalesce((SELECT max(id) FROM step x WHERE x.machine=c.machine AND x.subject=c.subject AND x.event='resume'),0)) AS n FROM current c;
-- covered — зону названо в прийнятій зміні цього випуску; allowed — чи можна її змінювати зараз
CREATE VIEW zone_state AS SELECT q.*, was IS NOT NULL AND sha IS NOT NULL AND was<>sha AS changed,
  rule='free' OR (rule='scope' AND (SELECT state FROM phase)='scope') OR ((SELECT state FROM phase)='build' AND covered) AS allowed FROM (
 SELECT z.*, n.sha, n.dirty, (SELECT s.sha FROM snapshot s WHERE s.zone=z.id ORDER BY s.id DESC LIMIT 1) AS was,
  EXISTS(SELECT 1 FROM change_zone cz JOIN change_state c ON c.id=cz.change WHERE cz.zone=z.id AND c.state IN('accepted','done') AND c.release=(SELECT id FROM phase)) AS covered
 FROM zone z LEFT JOIN now n ON n.zone=z.id) q;
-- перевірка — не автомат, а функція: останній прогін і чинний вміст її зон
CREATE VIEW gate_state AS SELECT g.*, r.id AS run, r.at, r.result, r.log, CASE WHEN r.id IS NULL THEN 'none'
  WHEN EXISTS(SELECT 1 FROM gate_zone gz LEFT JOIN now n ON n.zone=gz.zone LEFT JOIN run_zone rz ON rz.run=r.id AND rz.zone=gz.zone
   WHERE gz.gate=g.id AND (rz.sha IS NULL OR n.sha IS NOT rz.sha)) THEN 'stale' WHEN r.ok THEN 'green' ELSE 'red' END AS state
 FROM gate g LEFT JOIN run r ON r.id=(SELECT max(id) FROM run WHERE gate=g.id);
CREATE VIEW capability_state AS SELECT c.*, (SELECT count(*) FROM capability_gate cg JOIN gate_state g ON g.id=cg.gate WHERE cg.capability=c.id AND g.state<>'green') AS open
 FROM capability c;

-- каталог зараз: ready — ціль досягнуто; open — нижче цілі; gone — у джерелах зникло; out — поза випуском; new — межі про нього не знають
CREATE VIEW item_state AS SELECT q.*, CASE WHEN target IS NULL THEN 'new' WHEN target='' THEN 'out' WHEN level IS NULL OR level='' THEN 'gone'
  WHEN have>=want THEN 'ready' ELSE 'open' END AS state FROM (
 SELECT k.id, coalesce(i.kind,f.kind) AS kind, coalesce(f.title,k.id) AS title, f.level, f.proof, f.source, i.target, i.why, i.decision,
  (SELECT ord FROM ladder l WHERE l.kind=f.kind AND l.level=f.level) AS have, (SELECT ord FROM ladder l WHERE l.kind=i.kind AND l.level=i.target) AS want
 FROM (SELECT id FROM item UNION SELECT item FROM fact) k LEFT JOIN item i ON i.id=k.id
  LEFT JOIN fact f ON f.id=(SELECT max(id) FROM fact WHERE item=k.id)) q WHERE target IS NOT NULL OR level<>'';

-- Що тримає подію. Одне подання і для відмови (step_guard), і для підказки (state.py where): розійтися вони не можуть.
CREATE VIEW blocker(machine,subject,event,why) AS
 SELECT 'release', p.name, 'approve', 'зміна «'||c.id||'» чекає слова автора: '||c.title FROM phase p, change_state c WHERE c.state='proposed'
 UNION ALL SELECT 'release', p.name, 'approve', 'межа «'||b.id||'» без рішення автора: '||b.what FROM phase p, boundary b WHERE b.kind='out' AND b.decision IS NULL
 UNION ALL SELECT 'release', p.name, 'approve', 'можливість «'||c.id||'» нічим не доведено: немає перевірки' FROM phase p, capability c
  WHERE NOT EXISTS(SELECT 1 FROM capability_gate WHERE capability=c.id)
 UNION ALL SELECT 'release', p.name, 'approve', 'перевірка «'||g.id||'» не залежить від жодної зони' FROM phase p, gate g WHERE NOT EXISTS(SELECT 1 FROM gate_zone WHERE gate=g.id)
 UNION ALL SELECT 'release', p.name, 'approve', 'каталог не звірено з джерелами: run etl' FROM phase p, gate_state g WHERE g.id='etl' AND g.state<>'green'
 UNION ALL SELECT 'release', p.name, 'approve', '«'||i.id||'» є в проєкті, а цілі не має (apply): '||i.title FROM phase p, item_state i WHERE i.state='new'
 UNION ALL SELECT 'release', p.name, 'approve', 'виняток «'||i.id||'» ('||CASE i.target WHEN '' THEN 'поза випуском' ELSE 'ціль '||i.target END||') без рішення автора: '||i.title FROM phase p, item_state i WHERE i.why<>'' AND i.decision IS NULL
 UNION ALL SELECT 'release', p.name, e.event, '«'||i.id||'» нижче цілі «'||i.target||'»: '||CASE i.state WHEN 'gone' THEN 'зникло з джерел' ELSE 'зараз «'||i.level||'»' END
  FROM phase p, item_state i, (SELECT 'submit' AS event UNION ALL SELECT 'pass' UNION ALL SELECT 'publish') e WHERE i.state IN('open','gone')
 UNION ALL SELECT 'release', p.name, e.event, '«'||i.id||'» з''явилося після затвердження меж і не на найвищому щаблі: '||i.title
  FROM phase p, item_state i, (SELECT 'submit' AS event UNION ALL SELECT 'pass' UNION ALL SELECT 'publish') e
  WHERE i.state='new' AND i.have<(SELECT max(ord) FROM ladder WHERE kind=i.kind)
 UNION ALL SELECT 'release', p.name, 'submit', 'зміну «'||c.id||'» не зроблено: '||c.title FROM phase p, change_state c WHERE c.state='accepted'
 UNION ALL SELECT 'release', p.name, e.event, 'перевірка «'||g.id||'» — '||CASE g.state WHEN 'none' THEN 'не було' WHEN 'red' THEN 'червона' ELSE 'застаріла' END||': '||g.title
  FROM phase p, gate_state g JOIN (SELECT 'pass' AS event UNION ALL SELECT 'publish') e ON e.event='publish' OR g.who='auto' WHERE g.state<>'green'
 UNION ALL SELECT 'release', p.name, 'publish', 'зону «'||z.id||'» не закомічено' FROM phase p, zone_state z WHERE z.dirty AND z.rule<>'free'
 UNION ALL SELECT 'release', p.name, t.event, 'зону «'||z.id||'» змінено там, де цього не можна: повернути її вміст або прийняти зміну' FROM phase p, zone_state z
  JOIN transition t ON t.machine='release' AND t.kind='forward' WHERE z.changed AND NOT z.allowed AND NOT (t.event='approve' AND z.covered)
 UNION ALL SELECT f.machine, f.subject, CASE f.machine WHEN 'release' THEN 'submit' ELSE 'finish' END, 'двічі поверталося: спершу причина й слово автора (resume)'
  FROM fails f WHERE f.n>=2
 UNION ALL SELECT 'change', c.id, e.name, CASE WHEN p.state='released' THEN 'випуск закрито: спершу новий випуск' ELSE 'не на цьому етапі' END
  FROM phase p, change c, event e WHERE e.machine='change' AND (p.state='released'
   OR EXISTS(SELECT 1 FROM event_phase WHERE event=e.name) AND NOT EXISTS(SELECT 1 FROM event_phase WHERE event=e.name AND phase=p.state))
 UNION ALL SELECT 'change', c.id, 'reopen', 'зроблено в попередньому випуску: нова вада — нова зміна' FROM phase p, change_state c WHERE c.state='done' AND c.release<>p.id;

-- крок: δ, доказ, перепони
CREATE TRIGGER step_guard BEFORE INSERT ON step BEGIN
 SELECT raise(ABORT,'крок належить не чинному випуску') WHERE NEW.release IS NOT (SELECT id FROM phase) OR NEW.machine='release' AND NEW.subject IS NOT (SELECT name FROM phase);
 SELECT raise(ABORT,'такого переходу немає: '||coalesce((SELECT state FROM current WHERE machine=NEW.machine AND subject=NEW.subject),'?')||' --'||NEW.event||'--> '||NEW.to_state)
  WHERE NOT EXISTS(SELECT 1 FROM transition t JOIN current c ON c.machine=t.machine AND c.state=t.from_state
   WHERE c.machine=NEW.machine AND c.subject=NEW.subject AND t.event=NEW.event AND t.to_state=NEW.to_state AND t.from_state=NEW.from_state);
 SELECT raise(ABORT,'потрібне слово автора: --decision') FROM event WHERE machine=NEW.machine AND name=NEW.event AND needs='decision' AND NEW.decision IS NULL;
 SELECT raise(ABORT,'потрібен доказ: --log') FROM event WHERE machine=NEW.machine AND name=NEW.event AND needs='log' AND NEW.log='';
 SELECT raise(ABORT,'для кроку випуску потрібне нове слово автора: це вже використано або взято з документів') FROM decision d
  WHERE NEW.machine='release' AND d.id=NEW.decision AND (d.imported OR EXISTS(SELECT 1 FROM step WHERE machine='release' AND decision=NEW.decision));
 SELECT raise(ABORT,why) FROM blocker WHERE machine=NEW.machine AND subject=NEW.subject AND event=NEW.event LIMIT 1;
END;
-- на кроці випуску вміст зон стає узгодженим — крім зміненого без дозволу: воно лишається видним, доки не повернуто чи не дозволено
CREATE TRIGGER step_snapshot BEFORE INSERT ON step WHEN NEW.machine='release' BEGIN
 INSERT INTO snapshot(zone,sha) SELECT id, sha FROM zone_state WHERE sha IS NOT NULL AND (was IS NULL OR changed AND allowed);
END;
CREATE TRIGGER release_new BEFORE INSERT ON release WHEN EXISTS(SELECT 1 FROM phase WHERE state<>'released')
 BEGIN SELECT raise(ABORT,'одночасно лише один випуск'); END;

CREATE TRIGGER run_guard BEFORE INSERT ON run BEGIN
 SELECT raise(ABORT,'немає такої перевірки: '||NEW.gate) WHERE NOT EXISTS(SELECT 1 FROM gate WHERE id=NEW.gate);
 SELECT raise(ABORT,'випуск закрито') FROM phase WHERE state='released';
 SELECT raise(ABORT,'цю перевірку проходить лише автор: потрібні його слова') FROM gate WHERE id=NEW.gate AND who='author' AND NEW.decision IS NULL;
 SELECT raise(ABORT,'авторську перевірку не закриває рішення з документів: потрібні нові слова') FROM gate g, decision d
  WHERE g.id=NEW.gate AND g.who='author' AND d.id=NEW.decision AND d.imported;
 SELECT raise(ABORT,'автоматичній перевірці потрібен журнал прогону') FROM gate WHERE id=NEW.gate AND who='auto' AND NEW.log='';
 SELECT raise(ABORT,'уже зелена на цьому самому вмісті: повторювати нема чого') FROM gate_state WHERE id=NEW.gate AND state='green';
 SELECT raise(ABORT,'червона на цьому самому вмісті: повтор лише з поясненням, що змінилося поза файлами (note)') FROM gate_state WHERE id=NEW.gate AND state='red' AND NEW.note='';
END;
CREATE TRIGGER run_inputs AFTER INSERT ON run BEGIN
 INSERT INTO run_zone SELECT NEW.id, gz.zone, (SELECT sha FROM now WHERE zone=gz.zone) FROM gate_zone gz WHERE gz.gate=NEW.gate;
END;

CREATE TRIGGER change_words BEFORE UPDATE ON change WHEN (SELECT state FROM change_state WHERE id=OLD.id)<>'proposed' OR NEW.id<>OLD.id
 BEGIN SELECT raise(ABORT,'зміну вже вирішено: її слова лишаються'); END;
CREATE TRIGGER change_delete BEFORE DELETE ON change BEGIN SELECT raise(ABORT,'зміну не видаляють: її відхиляє автор'); END;
CREATE TRIGGER change_zone_insert BEFORE INSERT ON change_zone WHEN (SELECT state FROM change_state WHERE id=NEW.change)<>'proposed'
 BEGIN SELECT raise(ABORT,'зміну вже вирішено: її зони лишаються'); END;
CREATE TRIGGER change_zone_update BEFORE UPDATE ON change_zone BEGIN SELECT raise(ABORT,'зону зміни не переписують'); END;
CREATE TRIGGER change_zone_delete BEFORE DELETE ON change_zone WHEN (SELECT state FROM change_state WHERE id=OLD.change)<>'proposed'
 BEGIN SELECT raise(ABORT,'зміну вже вирішено: її зони лишаються'); END;
CREATE TRIGGER zone_paths AFTER UPDATE OF paths ON zone WHEN NEW.paths<>OLD.paths BEGIN INSERT INTO snapshot(zone,sha) VALUES(NEW.id,NULL); END;

-- межі закрито: поза етапом «Межі» їх не змінюють
CREATE TRIGGER pin_insert BEFORE INSERT ON pin WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: pin змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER pin_update BEFORE UPDATE ON pin WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: pin змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER pin_delete BEFORE DELETE ON pin WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: pin змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER zone_insert BEFORE INSERT ON zone WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: zone змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER zone_update BEFORE UPDATE ON zone WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: zone змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER zone_delete BEFORE DELETE ON zone WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: zone змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER gate_insert BEFORE INSERT ON gate WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: gate змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER gate_update BEFORE UPDATE ON gate WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: gate змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER gate_delete BEFORE DELETE ON gate WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: gate змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER gate_zone_insert BEFORE INSERT ON gate_zone WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: gate_zone змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER gate_zone_update BEFORE UPDATE ON gate_zone WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: gate_zone змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER gate_zone_delete BEFORE DELETE ON gate_zone WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: gate_zone змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER capability_insert BEFORE INSERT ON capability WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: capability змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER capability_update BEFORE UPDATE ON capability WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: capability змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER capability_delete BEFORE DELETE ON capability WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: capability змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER capability_gate_insert BEFORE INSERT ON capability_gate WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: capability_gate змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER capability_gate_update BEFORE UPDATE ON capability_gate WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: capability_gate змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER capability_gate_delete BEFORE DELETE ON capability_gate WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: capability_gate змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER boundary_insert BEFORE INSERT ON boundary WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: boundary змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER boundary_update BEFORE UPDATE ON boundary WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: boundary змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER boundary_delete BEFORE DELETE ON boundary WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: boundary змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER consumer_insert BEFORE INSERT ON consumer WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: consumer змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER consumer_update BEFORE UPDATE ON consumer WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: consumer змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER consumer_delete BEFORE DELETE ON consumer WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: consumer змінюється лише на етапі «Межі»'); END;

CREATE TRIGGER ladder_insert BEFORE INSERT ON ladder WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: ladder змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER ladder_update BEFORE UPDATE ON ladder WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: ladder змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER ladder_delete BEFORE DELETE ON ladder WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: ladder змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER item_insert BEFORE INSERT ON item WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: item змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER item_update BEFORE UPDATE ON item WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: item змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER item_delete BEFORE DELETE ON item WHEN (SELECT state FROM phase)<>'scope' BEGIN SELECT raise(ABORT,'межі закрито: item змінюється лише на етапі «Межі»'); END;
CREATE TRIGGER item_target BEFORE INSERT ON item WHEN NEW.target<>'' AND NOT EXISTS(SELECT 1 FROM ladder WHERE kind=NEW.kind AND level=NEW.target)
 BEGIN SELECT raise(ABORT,'такого щабля немає: '||NEW.kind||' / '||NEW.target); END;
CREATE TRIGGER item_retarget BEFORE UPDATE ON item WHEN NEW.target<>'' AND NOT EXISTS(SELECT 1 FROM ladder WHERE kind=NEW.kind AND level=NEW.target)
 BEGIN SELECT raise(ABORT,'такого щабля немає: '||NEW.kind||' / '||NEW.target); END;
CREATE TRIGGER fact_guard BEFORE INSERT ON fact BEGIN
 SELECT raise(ABORT,'каталог пише лише ETL') WHERE NOT EXISTS(SELECT 1 FROM run WHERE id=NEW.run AND gate='etl' AND ok);
 SELECT raise(ABORT,'такого щабля немає: '||NEW.kind||' / '||NEW.level) WHERE NEW.level<>'' AND NOT EXISTS(SELECT 1 FROM ladder WHERE kind=NEW.kind AND level=NEW.level);
END;

-- історія лише додається
CREATE TRIGGER decision_update BEFORE UPDATE ON decision BEGIN SELECT raise(ABORT,'історія: decision не змінюють і не видаляють'); END;
CREATE TRIGGER decision_delete BEFORE DELETE ON decision BEGIN SELECT raise(ABORT,'історія: decision не змінюють і не видаляють'); END;
CREATE TRIGGER release_update BEFORE UPDATE ON release BEGIN SELECT raise(ABORT,'історія: release не змінюють і не видаляють'); END;
CREATE TRIGGER release_delete BEFORE DELETE ON release BEGIN SELECT raise(ABORT,'історія: release не змінюють і не видаляють'); END;
CREATE TRIGGER step_update BEFORE UPDATE ON step BEGIN SELECT raise(ABORT,'історія: step не змінюють і не видаляють'); END;
CREATE TRIGGER step_delete BEFORE DELETE ON step BEGIN SELECT raise(ABORT,'історія: step не змінюють і не видаляють'); END;
CREATE TRIGGER snapshot_update BEFORE UPDATE ON snapshot BEGIN SELECT raise(ABORT,'історія: snapshot не змінюють і не видаляють'); END;
CREATE TRIGGER snapshot_delete BEFORE DELETE ON snapshot BEGIN SELECT raise(ABORT,'історія: snapshot не змінюють і не видаляють'); END;
CREATE TRIGGER run_update BEFORE UPDATE ON run BEGIN SELECT raise(ABORT,'історія: run не змінюють і не видаляють'); END;
CREATE TRIGGER run_delete BEFORE DELETE ON run BEGIN SELECT raise(ABORT,'історія: run не змінюють і не видаляють'); END;
CREATE TRIGGER run_zone_update BEFORE UPDATE ON run_zone BEGIN SELECT raise(ABORT,'історія: run_zone не змінюють і не видаляють'); END;
CREATE TRIGGER run_zone_delete BEFORE DELETE ON run_zone BEGIN SELECT raise(ABORT,'історія: run_zone не змінюють і не видаляють'); END;
CREATE TRIGGER fact_update BEFORE UPDATE ON fact BEGIN SELECT raise(ABORT,'історія: fact не змінюють і не видаляють'); END;
CREATE TRIGGER fact_delete BEFORE DELETE ON fact BEGIN SELECT raise(ABORT,'історія: fact не змінюють і не видаляють'); END;
CREATE TRIGGER journal_update BEFORE UPDATE ON journal BEGIN SELECT raise(ABORT,'історія: journal не змінюють і не видаляють'); END;
CREATE TRIGGER journal_delete BEFORE DELETE ON journal BEGIN SELECT raise(ABORT,'історія: journal не змінюють і не видаляють'); END;
