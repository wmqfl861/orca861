import json
import tempfile
import threading
import unittest
from pathlib import Path

from studio.database import Database
from studio.profiles import ProfileStore
from studio.service import Studio
from studio.workflows import inject_message


class Participants(ProfileStore):
    def __init__(self, path):
        super().__init__(path)
        self.calls = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.hold = None

    def run(self, bot, prompt, *, read_only=False, cancel_event=None):
        self.calls.append((bot, prompt, read_only))
        if self.hold == bot:
            self.entered.set()
            if not self.release.wait(5):
                raise RuntimeError('Fixture timed out')
        return '已核对规格'


class GroupDiscussion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.members = Participants(self.root/'bots')
        self.studio = Studio(self.root, self.members)
        self.addCleanup(self.studio.store.db.close)
        self.a = self.members.create('codex', '设计')['id']
        self.b = self.members.create('codex', '评审')['id']
        self.flow = self.studio.workflow('先由设计起草，然后由评审核对')
        self.rid = self.studio.start(self.flow['id'], '核对方案')['id']
        self.base = '/api/runs/' + self.rid

    def send(self, msg_id, text, recipient=''):
        return self.studio.route('POST', self.base + '/messages',
                                 {'message_id': msg_id, 'message': text, 'recipient': recipient}, {})['run']

    def test_mid_turn_message_survives_commit_and_reaches_the_next_actor(self):
        self.members.hold = self.a
        step = threading.Thread(target=self.studio.step, args=(self.rid,))
        step.start()
        try:
            self.assertTrue(self.members.entered.wait(3))
            self.send('1'*32, '改用离线模式')
            self.send('1'*32, '改用离线模式')
            with self.assertRaises(ValueError):
                self.send('1'*32, '相同编号的其他文本')
        finally:
            self.members.release.set()
            step.join(5)
        outcome = self.studio.step(self.rid)
        self.assertEqual([e['kind'] for e in outcome['events']], ['user', 'bot', 'bot', 'system'])
        self.assertEqual([e['seq'] for e in outcome['events']], [1, 2, 3, 4])
        self.assertNotIn('改用离线模式', self.members.calls[0][1])
        self.assertIn('改用离线模式', self.members.calls[1][1])
        delta = self.studio.route('GET', self.base+'/updates/2', {}, {})['run']
        self.assertEqual([e['seq'] for e in delta['events']], [3, 4])
        self.assertNotIn('plan', delta)
        other = self.studio.start(self.flow['id'], '新任务')
        self.studio.step(other['id'])
        self.assertNotIn('改用离线模式', self.members.calls[-1][1])

    def test_named_followup_after_completion_is_public_once_and_uses_only_public_context(self):
        store = self.studio.store
        old, claim, _ = store.claim(self.rid)
        store.finish(inject_message(old, self.b, '私聊用户', '私聊回答'), claim, [])
        self.studio.step(self.rid)
        self.studio.step(self.rid)
        self.members.hold = self.b
        done = threading.Event()
        original = store.answer
        def saved(*args, **kwargs):
            original(*args, **kwargs)
            done.set()
        store.answer = saved
        try:
            self.send('2'*32, '解释设计依据', self.b)
            self.assertTrue(self.members.entered.wait(3))
            self.send('2'*32, '解释设计依据', self.b)
            self.send('3'*32, '补充验收条件')
            with self.assertRaises(BlockingIOError):
                self.send('4'*32, '另外一个点名', self.a)
        finally:
            self.members.release.set()
            self.assertTrue(done.wait(3))
        prompt = self.members.calls[-1][1]
        self.assertIn('已核对规格', prompt)
        self.assertIn('解释设计依据', prompt)
        self.assertNotIn('私聊用户', prompt)
        self.assertNotIn('私聊回答', prompt)
        self.assertEqual((self.members.calls[-1][0], self.members.calls[-1][2]), (self.b, True))
        again = self.send('2'*32, '解释设计依据', self.b)
        self.assertEqual(again['status'], 'completed')
        self.assertEqual([e['kind'] for e in again['events']], ['bot', 'bot', 'system', 'user', 'user', 'reply'])
        self.assertEqual(again['events'][-1]['reply_to'], '2'*32)
        self.assertNotIn('私聊', json.dumps(again, ensure_ascii=False))
        self.assertEqual(len(self.members.calls), 3)

    def test_restart_recovers_unanswered_question_without_replaying_it(self):
        self.studio.store.publish(self.rid, '5'*32, '还有哪些问题', self.a)
        reopened = Database(self.root/'studio.sqlite3')
        try:
            run = reopened.get('runs', self.rid)
            self.assertNotIn('discussion_pending', run)
            self.assertEqual([e['kind'] for e in run['events']], ['user', 'reply_error'])
            self.assertEqual(run['events'][-1]['reply_to'], '5'*32)
            self.assertEqual(run['status'], 'running')
            self.assertEqual(self.members.calls, [])
        finally:
            reopened.db.close()
