import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from studio.profiles import ProfileStore
from studio.service import Studio
from studio.server import Host


class Runtime(ProfileStore):
    def __init__(self, root):
        super().__init__(root); self.calls=[]; self.answer='ok'; self.gate=None
    def run(self,bot,prompt,*,cancel_event=None,read_only=False):
        self.calls.append((bot,prompt,read_only))
        if self.gate is not None:
            self.worker = threading.current_thread()
            self.gate.set()
            if not cancel_event.wait(3): raise AssertionError('stop did not signal the call')
            raise ValueError('cancelled')
        return self.answer


class Routing(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.rt=Runtime(self.root/'bots');self.s=Studio(self.root,self.rt)
        self.addCleanup(self.s.store.db.close)
        self.a=self.rt.create('codex','设计师')['id'];self.b=self.rt.create('codex','审稿人')['id']
        self.flow=self.s.workflow('设计师 和 审稿人 讨论 2 轮');self.run=self.s.start(self.flow['id'],'讨论离线阅读器的设计')['id']
    def test_edit_preserves_existing_run_and_rejects_stale_edits(self):
        path = '/api/workflows/' + self.flow['id'] + '/edit'
        fields = dict(title='成品核对', stages=[dict(kind='sequence', bot_ids=[self.b], instruction='核对摘要')], revision=1)
        edited = self.s.route('POST', path, fields, {})['workflow']
        self.assertEqual((edited['id'], edited['revision'], edited['max_calls']), (self.flow['id'], 2, 1))
        with self.assertRaises(BlockingIOError):
            self.s.route('POST', path, fields, {})
        previously_started = self.s.step(self.run)
        self.assertEqual(previously_started['events'][0]['bot_id'], self.a)
        new_run = self.s.start(edited['id'], '另一份摘要')
        self.assertEqual(self.s.step(new_run['id'])['status'], 'completed')
        self.assertEqual(self.rt.calls[-1][0], self.b)

    def test_retry_repeats_only_failed_actor_and_preserves_private_instruction(self):
        path = '/api/runs/' + self.run
        self.s.step(self.run)
        self.s.store.queue_instruction(self.run, self.b, '留意引用')
        self.rt.answer = ''
        failed = self.s.step(self.run)
        self.assertEqual(failed['status'], 'failed')
        self.rt.answer = '已核对引用'
        token = {'event_seq': failed['events'][-1]['seq']}
        result = self.s.route('POST', path+'/retry', token, {})['run']
        self.assertEqual((result['status'], result['round_index'], result['turn_index']), ('running', 1, 0))
        self.assertEqual([item[0] for item in self.rt.calls], [self.a, self.b, self.b])
        self.assertIn('留意引用', self.rt.calls[-1][1])
        self.assertEqual(self.s.store.notes(self.run, self.b), [])
        with self.assertRaises((ValueError, BlockingIOError)):
            self.s.route('POST', path+'/retry', token, {})

    def test_review_decision_is_persisted_and_never_dispatches_the_following_stage(self):
        data = dict(title='终审', stages=[
            dict(kind='loop', bot_ids=[self.a], rounds=1, instruction='检查摘要', stop_condition='可交付'),
            dict(kind='sequence', bot_ids=[self.b], instruction='整理交付')])
        flow = self.s.route('POST', '/api/workflows', data, {})['workflow']
        for decision, status in [('approve', 'running'), ('end', 'stopped')]:
            run = self.s.start(flow['id'], '周报')
            held = self.s.step(run['id'])
            self.assertEqual(held['status'], 'needs_review')
            before = len(self.rt.calls)
            path = '/api/runs/' + run['id'] + '/review'
            body = dict(decision=decision, note='本次由编辑确认', event_seq=held['events'][-1]['seq'])
            changed = self.s.route('POST', path, body, {})['run']
            self.assertEqual(changed['status'], status)
            self.assertIn('本次由编辑确认', changed['events'][-1]['text'])
            self.assertEqual(len(self.rt.calls), before)
            with self.assertRaises((ValueError, BlockingIOError)):
                self.s.route('POST', path, body, {})
            if decision == 'approve':
                self.assertEqual(self.s.step(run['id'])['status'], 'completed')
                self.assertIn('本次由编辑确认', self.rt.calls[-1][1])

    def test_overview_keeps_long_replies_in_the_selected_run_only(self):
        self.rt.answer = '独立运行记录' * 3000
        self.s.step(self.run)
        overview = self.s.route('GET', '/api/overview', {}, {})
        self.assertNotIn('独立运行记录', json.dumps(overview, ensure_ascii=False))
        self.assertEqual(overview['runs'][0]['event_seq'], 1)
        detail = self.s.route('GET', '/api/runs/' + self.run, {}, {})['run']
        self.assertEqual(detail['events'][0]['text'], self.rt.answer)

    def test_interrupted_call_waits_for_explicit_retry_after_reopening(self):
        self.s.step(self.run)
        self.s.store.claim(self.run)
        reopened = Studio(self.root, self.rt)
        try:
            path = '/api/runs/' + self.run
            run = reopened.route('GET', path, {}, {})['run']
            self.assertEqual((run['status'], len(self.rt.calls)), ('interrupted', 1))
            retried = reopened.route('POST', path+'/retry', {'event_seq': 1}, {})['run']
            self.assertEqual([entry[0] for entry in self.rt.calls], [self.a, self.b])
            self.assertEqual(retried['round_index'], 1)
        finally:
            reopened.store.db.close()

    def test_private_mail_and_independent_workflow_history(self):
        self.s.chat(self.b,self.run,'private-only'); self.s.chat(self.a,self.run,'next-note',True)
        self.assertTrue(all(call[2] for call in self.rt.calls))
        self.assertNotIn('private-only',self.rt.calls[-1][1]);self.assertNotIn('next-note',str(self.s.store.get('runs',self.run)['events']))
        self.s.step(self.run);self.assertIn('next-note',self.rt.calls[-1][1]);self.assertFalse(self.rt.calls[-1][2])
        self.s.step(self.run);self.assertNotIn('next-note',self.rt.calls[-1][1]);self.assertNotIn('private-only',self.rt.calls[-1][1]);self.s.step(self.run)
        self.assertNotIn('next-note',self.rt.calls[-1][1]);self.assertEqual(self.s.step(self.run)['status'],'completed')
        other=Studio(self.root,self.rt)
        try:
            self.assertEqual(other.chat(self.b,self.run)[0]['content'],'private-only')
            self.assertEqual(other.store.get('runs',self.run)['status'],'completed')
            self.assertEqual(other.chat(self.b,''),[])
        finally: other.store.db.close()
    def test_directed_instruction_reaches_only_next_unstarted_turn(self):
        route = '/api/runs/' + self.run + '/instructions'
        self.s.route('POST', route, {'bot_id': self.b, 'message': 'private scope'}, {})
        self.s.step(self.run)
        self.assertNotIn('private scope', self.rt.calls[-1][1])
        self.s.step(self.run)
        self.assertIn('private scope', self.rt.calls[-1][1])
        self.s.step(self.run)
        with self.assertRaises(ValueError):
            self.s.route('POST', route, {'bot_id': self.a, 'message': 'late'}, {})
        last = self.s.step(self.run)
        self.assertNotIn('private scope', self.rt.calls[-1][1])
        self.assertNotIn('private scope', str(last['events']))

    def test_automatic_turn_survives_navigation_and_stop_blocks_following_turns(self):
        self.rt.gate = threading.Event()
        url = '/api/runs/' + self.run

        # Exercise the normal entry point and wait on a real worker.
        self.s.route('POST', url + '/continue', {}, {})
        self.assertTrue(self.rt.gate.wait(2))
        try:
            snapshot = self.s.route('GET', url, {}, {})['run']
            self.assertTrue(snapshot['automatic'])
            self.assertTrue(snapshot['busy'])
            self.s.route('POST', url + '/continue', {}, {})
            with self.assertRaises(BlockingIOError):
                self.s.route('POST', url + '/advance', {}, {})
            self.assertEqual(self.s.route('POST', url + '/stop', {}, {})['run']['status'], 'stopped')
            self.rt.worker.join(2)
            self.assertFalse(self.rt.worker.is_alive())
            self.assertEqual([entry[0] for entry in self.rt.calls], [self.a])
        finally:
            self.s.stop(self.run)

    def test_stop_during_step_and_no_double_dispatch(self):
        self.rt.gate=threading.Event();result=[]
        thread=threading.Thread(target=lambda:result.append(self.s.step(self.run)));thread.start()
        self.assertTrue(self.rt.gate.wait(2))
        with self.assertRaises(BlockingIOError): self.s.step(self.run)
        self.assertEqual(self.s.stop(self.run)['status'],'stopped');thread.join(3)
        self.assertFalse(thread.is_alive()); self.assertEqual(result[0]['status'],'stopped');self.assertEqual(len(self.rt.calls),1)
    def test_chat_saves_reply_and_reports_when_recipient_has_no_future_turn(self):
        for _ in range(3):
            self.s.step(self.run)
        response = self.s.route('POST', '/api/bots/' + self.a + '/chat',
                                {'run_id': self.run, 'message': '下轮再核对', 'forward': True}, {})
        self.assertIs(response['forwarded'], False)
        self.assertTrue(response['forward_error'])
        self.assertEqual(response['messages'], [{'role': 'user', 'content': '下轮再核对'},
                                               {'role': 'assistant', 'content': 'ok'}])
        self.assertEqual(self.s.store.notes(self.run, self.a), [])
        delivered = self.s.route('POST', '/api/bots/' + self.b + '/chat',
                                 {'run_id': self.run, 'message': '请核对用词', 'forward': True}, {})
        self.assertIs(delivered['forwarded'], True)
        self.s.step(self.run)
        self.assertIn('请核对用词', self.rt.calls[-1][1])

    def test_private_chats_from_legacy_run_are_kept_out_of_public_context(self):
        from studio.workflows import inject_message
        run, claim, _ = self.s.store.claim(self.run)
        self.s.store.finish(inject_message(run, self.a, '甲的单独笔记', '甲的单独回复'), claim, [])
        self.s.chat(self.b, self.run, '请继续讨论')
        prompt = self.rt.calls[-1][1]
        self.assertNotIn('甲的单独笔记', prompt)
        self.assertNotIn('甲的单独回复', prompt)

    def test_chat_forward_respects_existing_mailbox_capacity(self):
        for i in range(12):
            self.s.store.queue_instruction(self.run, self.a, f'请核对第 {i + 1} 项')
        result = self.s.route('POST', '/api/bots/' + self.a + '/chat',
                              {'run_id': self.run, 'message': '再核对一项', 'forward': True}, {})
        self.assertIs(result['forwarded'], False)
        self.assertEqual(len(self.s.store.notes(self.run, self.a)), 12)
        self.assertEqual(result['messages'][-1]['content'], 'ok')

    def test_stopping_during_a_private_reply_preserves_chat_and_reports_delivery(self):
        started = threading.Event()
        release = threading.Event()
        received = []
        def paused_reply(*args, **kwargs):
            started.set()
            if not release.wait(3):
                raise AssertionError('private call did not resume')
            return '给你的答复'
        self.rt.run = paused_reply
        route = '/api/bots/' + self.a + '/chat'
        body = {'run_id': self.run, 'message': '请记住本轮要求', 'forward': True}
        worker = threading.Thread(target=lambda: received.append(self.s.route('POST', route, body, {})))
        worker.start()
        try:
            self.assertTrue(started.wait(2))
            self.s.stop(self.run)
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertIs(received[0]['forwarded'], False)
        self.assertEqual(self.s.chat(self.a, self.run)[-1]['content'], '给你的答复')
        self.assertEqual(self.s.store.notes(self.run, self.a), [])

    def test_planner_validates_then_previews_without_running(self):
        self.rt.answer=json.dumps({'title':'策划与复核','stages':[{'kind':'sequence','bot_ids':[self.b,self.a],'instruction':'evaluate scope'}]})
        plan=self.s.workflow('自由描述',self.a); self.assertEqual(plan['participants'],[self.b,self.a]);self.assertTrue(self.rt.calls[-1][2]);self.assertEqual(len(self.rt.calls),1)
        self.rt.answer=json.dumps({'title':'bad','stages':[{'kind':'sequence','bot_ids':['missing']}]})
        with self.assertRaises(ValueError):self.s.workflow('another',self.a)
        self.assertEqual(len(self.s.store.all('plans')),2)
    def test_interrupted_step_is_not_replayed(self):
        self.s.store.claim(self.run);other=Studio(self.root,self.rt)
        try: self.assertEqual(other.store.get('runs',self.run)['status'],'interrupted');self.assertEqual(self.rt.calls,[])
        finally:other.store.db.close()
    def test_http_entry_is_single_use_and_blocks_foreign_origins(self):
        host=Host(self.s);t=threading.Thread(target=host.serve_forever,daemon=True);t.start()
        def request(method,path,body=None,headers=None):
            conn=http.client.HTTPConnection('127.0.0.1',host.server_port,timeout=3)
            try:
                conn.request(method,path,body,headers or {});res=conn.getresponse();return res.status,dict(res.getheaders()),res.read()
            finally:conn.close()
        try:
            ticket='/enter/'+host.ticket
            self.assertEqual(request('GET','/api/state')[0],403)
            code,h,_=request('GET',ticket);self.assertEqual(code,303); cookie=h['Set-Cookie'].split(';')[0]
            self.assertEqual(request('GET',ticket)[0],403)
            self.assertEqual(request('GET','/api/state',headers={'Cookie':cookie,'Host':'foreign.test'})[0],403)
            self.assertEqual(request('GET','/api/state',headers={'Cookie':cookie})[0],200)
            args={'Cookie':cookie,'Origin':'http://foreign.test','Content-Type':'application/json'}
            self.assertEqual(request('POST','/api/workflows',b'{}',args)[0],403)
            args['Origin']=host.origin
            self.assertEqual(request('POST','/api/workflows',json.dumps({'text':'设计师 和 审稿人 讨论 1 轮'}),args)[0],200)
        finally:host.shutdown();host.server_close();t.join(2)
