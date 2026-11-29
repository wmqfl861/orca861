"""Durable workflow, private conversation and mailbox storage for one Studio process."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from uuid import uuid4
from .workflows import group_message, group_reply, next_actor, retry_turn, review_stage


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


class InstructionError(ValueError):
    """A private reply may still be saved when its workflow instruction cannot be queued."""


class Database:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, body TEXT NOT NULL, claim TEXT);
        CREATE TABLE IF NOT EXISTS chats(n INTEGER PRIMARY KEY, bot TEXT, run TEXT, role TEXT, body TEXT);
        CREATE INDEX IF NOT EXISTS chat_thread ON chats(bot,run,n);
        CREATE TABLE IF NOT EXISTS notes(n INTEGER PRIMARY KEY, run TEXT, bot TEXT, body TEXT);
        CREATE INDEX IF NOT EXISTS notes_recipient ON notes(run,bot,n);
        ''')
        # Never replay an interrupted CLI call: it may have performed work before exiting.
        with self.tx() as db:
            for rid, body in db.execute('SELECT id,body FROM runs WHERE claim IS NOT NULL').fetchall():
                run = json.loads(body)
                run.update(status='interrupted', error='执行期间服务退出。请核对上次操作，再决定是否重试此步。')
                db.execute('UPDATE runs SET body=?,claim=NULL WHERE id=?', (encode(run),rid))

            rows = db.execute("SELECT id,body FROM runs WHERE json_extract(body,'$.discussion_pending') IS NOT NULL")
            for rid, body in rows.fetchall():
                run = json.loads(body)
                group_reply(run, run['discussion_pending']['message_id'], '服务已重启，本次点名回复中断。可再次向成员提问。', failed=True)
                db.execute('UPDATE runs SET body=? WHERE id=?', (encode(run), rid))

    @contextmanager
    def tx(self):
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                yield self.db
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def all(self, table):
        assert table in ('plans', 'runs')
        with self.lock:
            return [json.loads(x[0]) for x in self.db.execute(f'SELECT body FROM {table} ORDER BY rowid DESC')]

    def run_state_rows(self, rid=None):
        query = 'SELECT body, claim IS NOT NULL FROM runs'
        with self.lock:
            if rid is None:
                rows = self.db.execute(query + ' ORDER BY rowid DESC').fetchall()
            else:
                rows = self.db.execute(query + ' WHERE id=?', (rid,)).fetchall()
                if not rows:
                    raise KeyError('找不到工作流或运行')
        return rows

    def run_summaries(self):
        with self.lock:
            return self.db.execute("""
                SELECT id, json_extract(body,'$.workflow_id'), substr(json_extract(body,'$.task'),1,160),
                       json_extract(body,'$.status'), json_extract(body,'$.plan.title'),
                       json_array_length(body,'$.events'), claim IS NOT NULL
                FROM runs ORDER BY rowid DESC
            """).fetchall()

    def add(self, table, item):
        assert table in ('plans', 'runs')
        with self.tx() as db:
            db.execute(f'INSERT INTO {table}(id,body) VALUES(?,?)', (item['id'],encode(item)))
        return item

    def get(self, table, key):
        assert table in ('plans', 'runs')
        with self.lock:
            row = self.db.execute(f'SELECT body FROM {table} WHERE id=?', (key,)).fetchone()
        if not row: raise KeyError('找不到工作流或运行')
        return json.loads(row[0])

    def revise_plan(self, wid, plan, revision):
        with self.tx() as db:
            old = self.get('plans', wid)
            if type(revision) is not int or revision != old.get('revision', 1):
                raise BlockingIOError('流程已在另一处更新。请取消编辑，载入最新版本后再修改。')
            updated = dict(plan, id=wid, revision=revision + 1, source=old.get('source', ''))
            db.execute('UPDATE plans SET body=? WHERE id=?', (encode(updated), wid))
            return updated

    @staticmethod
    def check_event(run, expected):
        latest = run['events'][-1]['seq'] if run['events'] else 0
        if type(expected) is not int or expected != latest:
            raise BlockingIOError('运行记录已更新，请查看当前步骤后再操作。')

    def review(self, rid, decision, note, event_seq):
        with self.tx() as db:
            run = self.get('runs', rid)
            self.check_event(run, event_seq)
            review_stage(run, decision, note)
            if not db.execute('UPDATE runs SET body=? WHERE id=? AND claim IS NULL', (encode(run), rid)).rowcount:
                raise BlockingIOError('当前步骤正在执行。')
            return run

    def claim(self, rid, *, retry=False, event_seq=None):
        with self.tx() as db:
            run = self.get('runs', rid)
            if retry:
                self.check_event(run, event_seq)
                retry_turn(run)
            if run['status'] != 'running': raise ValueError('运行已结束，不能继续推进')
            key = uuid4().hex
            updated = db.execute('UPDATE runs SET body=coalesce(?,body),claim=? WHERE id=? AND claim IS NULL',
                                 (encode(run) if retry else None, key, rid))
            if updated.rowcount != 1:
                raise BlockingIOError('此步骤正在运行')
            return run, key, self.notes(rid, next_actor(run))

    def claimed(self, rid):
        with self.lock:
            row = self.db.execute('SELECT claim FROM runs WHERE id=?', (rid,)).fetchone()
        return bool(row and row[0])

    def queue_instruction(self, rid, bot, message):
        with self.tx() as db:
            self._queue_instruction(db, rid, bot, message)

    def _queue_instruction(self, db, rid, bot, message):
        if not isinstance(message, str) or not message.strip() or len(message) > 4000:
            raise InstructionError('定向指示须为非空文本，最多 4000 字符。')
        run = self.get('runs', rid)
        if run['status'] != 'running':
            raise InstructionError('该次运行已结束。')
        if bot not in run['plan']['participants']:
            raise InstructionError('该 Bot 不在本工作流中。')
        for index, stage in enumerate(run['plan']['stages'][run['stage_index']:]):
            members = stage['bot_ids']
            if index == 0 and run['round_index'] + 1 >= stage['rounds']:
                members = members[run['turn_index'] + int(self.claimed(rid)):]
            if bot in members:
                break
        else:
            raise InstructionError('该 Bot 在本次运行中已没有待开始的步骤。')
        count = db.execute('SELECT COUNT(*) FROM notes WHERE run=? AND bot=?', (rid, bot)).fetchone()[0]
        if count >= 12:
            raise InstructionError('已有 12 条待处理的指示，请等待该 Bot 完成下一步。')
        db.execute('INSERT INTO notes(run,bot,body) VALUES(?,?,?)', (rid, bot, message))

    def publish(self, rid, message_id, text, recipient):
        with self.tx() as db:
            run = self.get('runs', rid)
            created = group_message(run, message_id, text, recipient)
            if created:
                db.execute('UPDATE runs SET body=? WHERE id=?', (encode(run), rid))
            return run, created

    def answer(self, rid, message_id, text, *, failed=False):
        with self.tx() as db:
            run = self.get('runs', rid)
            if group_reply(run, message_id, text, failed):
                db.execute('UPDATE runs SET body=? WHERE id=?', (encode(run), rid))

    def finish(self, run, claim, consumed, original_events=None):
        with self.tx() as db:
            if original_events is not None:
                current = self.get('runs', run['id'])
                additions = run['events'][original_events:]
                run['events'] = current['events']
                for event in additions:
                    run['events'].append(dict(event, seq=len(run['events']) + 1))
                run.pop('discussion_pending', None)
                if 'discussion_pending' in current:
                    run['discussion_pending'] = current['discussion_pending']
            if db.execute('UPDATE runs SET body=?,claim=NULL WHERE id=? AND claim=?', (encode(run),run['id'],claim)).rowcount:
                if run['status'] != 'failed':
                    db.executemany('DELETE FROM notes WHERE n=?',[(n,) for n in consumed])
            return self.get('runs',run['id'])

    def stop(self, rid):
        with self.tx() as db:
            run = self.get('runs', rid)
            if run['status'] == 'running':
                run['status'] = 'stopped'
                db.execute('UPDATE runs SET body=?,claim=NULL WHERE id=?', (encode(run),rid))
            return run

    def messages(self, bot, rid, *, recent=None):
        query = 'SELECT role,body FROM chats WHERE bot=? AND run=? ORDER BY n'
        with self.lock:
            if recent is None:
                rows = self.db.execute(query, (bot, rid)).fetchall()
            else:
                rows = self.db.execute(query + ' DESC LIMIT ?', (bot, rid, recent)).fetchall()
                rows.reverse()
        return [dict(role=role, content=body) for role, body in rows]

    def record_chat(self, bot, rid, message, reply, forward):
        with self.tx() as db:
            db.executemany('INSERT INTO chats(bot,run,role,body) VALUES(?,?,?,?)',[(bot,rid,'user',message),(bot,rid,'assistant',reply)])
            if forward:
                try:
                    self._queue_instruction(db, rid, bot, message)
                except InstructionError as exc:
                    return str(exc)
        return None

    def notes(self, rid, bot):
        with self.lock:
            return self.db.execute('SELECT n,body FROM notes WHERE run=? AND bot=? ORDER BY n',(rid,bot)).fetchall()
