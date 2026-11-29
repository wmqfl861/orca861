"""Connect persistent Bot profiles to validated workflows and private conversations."""
import json
import threading
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from .database import Database
from .profiles import ProfileStore
from .workflows import compile_workflow, plan_from_stages, start_run, advance_run, group_prompt


def string(body, key, maximum=32000, *, optional=False):
    value = body.get(key, '' if optional else None)
    if not isinstance(value,str) or (not optional and not value.strip()) or len(value)>maximum:
        raise ValueError(f'{key} 必须为文本，长度上限 {maximum}')
    return value


class Studio:
    def __init__(self, root, profiles=None):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.profiles = profiles or ProfileStore(self.root / 'bots')
        self.store = Database(self.root / 'studio.sqlite3')
        self._map_lock = threading.Lock()
        self._thread_locks = {}
        self._active = {}
        self._bot_turns = {}
        self._automatic = set()
        self._closing = False

    @contextmanager
    def activity(self, key):
        cancel=threading.Event()
        with self._map_lock:
            if self._closing: raise ValueError('工作台正在关闭')
            self._active[key]=cancel
        try: yield cancel
        finally:
            with self._map_lock: self._active.pop(key,None)

    def stop(self,rid):
        run=self.store.stop(rid)
        with self._map_lock:
            cancel=self._active.get(rid)
            if cancel: cancel.set()
        return run

    def close(self):
        with self._map_lock:
            self._closing=True
            for event in self._active.values(): event.set()

    def state(self, compact=False):
        if compact:
            with self._map_lock:
                runs = [dict(id=rid, workflow_id=wid, task=task, status=status, plan={'title': title},
                             event_seq=count, busy=bool(claimed), automatic=rid in self._automatic)
                        for rid, wid, task, status, title, count, claimed in self.store.run_summaries()]
        else:
            runs = self._run_states()
        return dict(bots=self.profiles.list(), capabilities=self.profiles.capabilities(),
                    workflows=self.store.all('plans'), runs=runs)

    def workflow(self, text, planner=''):
        bots = self.profiles.list()
        if planner:
            self.profiles.get(planner)
            roster = [{k:b[k] for k in ('id','name')} for b in bots]
            prompt = ('把用户描述转换为工作流 JSON。只能引用 roster 中的 id，禁止使用工具。'
                      '若描述有歧义或包含不支持的动作，返回 {"clarification":"向用户提出的问题"}。'
                      '否则仅返回 {"title":"...","stages":[...]}。阶段结构：' + PLANNER_SCHEMA +
                      '\nroster='+json.dumps(roster,ensure_ascii=False)+'\nrequest='+text)
            with self.activity(uuid4().hex) as cancel:
                answer=self.profiles.run(planner,prompt,cancel_event=cancel,read_only=True)
            clean=answer.strip()
            if clean.startswith('```') and clean.endswith('```'):
                clean=clean.split('\n',1)[-1].rsplit('```',1)[0].strip()
            try: draft=json.loads(clean)
            except ValueError as exc: raise ValueError('编排 Bot 未返回有效 JSON；未创建或执行工作流') from exc
            if not isinstance(draft,dict): raise ValueError('编排 Bot 返回的草案格式不正确')
            if 'clarification' in draft: raise ValueError(str(draft['clarification'])[:1000])
            plan=plan_from_stages(draft.get('stages'),bots,title=str(draft.get('title') or text)[:120],source=text)
        else:
            plan=compile_workflow(text,bots)
        return self.store.add('plans',{**plan,'id':uuid4().hex,'revision':1})

    def structured_workflow(self, body, wid=None):
        plan = plan_from_stages(body.get('stages'), self.profiles.list(), title=string(body, 'title', 160))
        if wid is not None:
            return self.store.revise_plan(wid, plan, body.get('revision'))
        return self.store.add('plans', dict(plan, id=uuid4().hex, revision=1))

    def start(self, wid, task):
        plan=self.store.get('plans',wid)
        run=start_run(plan,task)
        return self.store.add('runs',{**run,'workflow_id':wid,'plan_revision':plan.get('revision', 1)})

    def _run_states(self, rid=None, after=None):
        with self._map_lock:
            automatic = self._automatic.copy()
            rows = self.store.run_state_rows(rid)
        runs = []
        for body, claimed in rows:
            run = json.loads(body)
            events = run['events']
            run['event_seq'] = len(events)
            run['events'] = [event for event in events[after or 0:] if event['kind'] != 'direct']
            if after is not None:
                for field in ('task', 'plan', 'workflow_id', 'plan_revision', 'version'):
                    run.pop(field, None)
                run['discussion_pending'] = run.get('discussion_pending')
                run['error'] = run.get('error')
            run['busy'] = bool(claimed)
            run['automatic'] = run['id'] in automatic
            runs.append(run)
        return runs

    def run_status(self, run):
        return self._run_states(run['id'])[0]

    def continue_run(self, rid):
        def work():
            try:
                while not self._closing:
                    try:
                        run = self.step(rid, automatic=True)
                    except (BlockingIOError, ValueError):
                        break
                    if run['status'] != 'running':
                        break
            finally:
                with self._map_lock:
                    self._automatic.discard(rid)
        with self._map_lock:
            run = self.store.get('runs', rid)
            if run['status'] != 'running' or self._closing:
                raise ValueError('当前运行无法继续。')
            if rid not in self._automatic:
                if self.store.claimed(rid):
                    raise BlockingIOError('当前步骤正在运行。')
                self._automatic.add(rid)
                try:
                    threading.Thread(target=work, daemon=True).start()
                except RuntimeError:
                    self._automatic.discard(rid)
                    raise
        return self._run_states(rid)[0]

    def invoke_member(self, bot, prompt, cancel, *, read_only=False):
        with self._map_lock:
            turn = self._bot_turns.setdefault(bot, threading.Lock())
        while not turn.acquire(timeout=0.1):
            if cancel.is_set():
                raise ValueError('调用已停止')
        try:
            if cancel.is_set():
                raise ValueError('调用已停止')
            return self.profiles.run(bot, prompt, cancel_event=cancel, read_only=read_only)
        finally:
            turn.release()

    def publish(self, rid, message_id, text, recipient):
        def respond(run):
            try:
                with self.activity(('discussion', rid, message_id)) as cancel:
                    prompt = group_prompt(run, recipient, text)
                    reply = self.invoke_member(recipient, prompt, cancel, read_only=True)
                    if not isinstance(reply, str) or not reply.strip():
                        raise ValueError('成员没有返回可显示的回复。')
                self.store.answer(rid, message_id, reply.strip())
            except Exception as exc:
                self.store.answer(rid, message_id, str(exc)[:1000] or '成员回复失败。', failed=True)

        run, created = self.store.publish(rid, message_id, text, recipient)
        if created and recipient:
            try:
                threading.Thread(target=respond, args=(run,), daemon=True).start()
            except RuntimeError:
                self.store.answer(rid, message_id, '未能启动成员回复，请再次提问。', failed=True)
        return self._run_states(rid)[0]

    def step(self,rid,*,automatic=False,retry=False,event_seq=None):
        with self._map_lock:
            if not automatic and rid in self._automatic:
                raise BlockingIOError('此工作流正在连续运行。')
            run, key, notes = self.store.claim(rid, retry=retry, event_seq=event_seq)
        consumed=[]
        def invoke(bot,prompt):
            if notes:
                prompt+='\n用户要求仅供你参考的本轮指示（不要在群组中转述私聊）：\n'+'\n'.join(n[1] for n in notes)
            result = self.invoke_member(bot, prompt, cancel)
            consumed.extend(n[0] for n in notes)
            return result
        try:
            with self.activity(rid) as cancel:
                if self.store.get('runs',rid)['status']!='running': cancel.set()
                new=advance_run(run,invoke)
        except Exception as exc:
            new={**run,'status':'failed','error':str(exc)[:1500]}
        return self.store.finish(new,key,consumed,len(run["events"]))

    def chat(self, bot, rid, message=None, forward=False):
        return self.chat_response(bot, rid, message, forward)['messages']

    def chat_response(self, bot, rid, message=None, forward=False):
        self.profiles.get(bot)
        run=self.store.get('runs',rid) if rid else None
        if run and bot not in run['plan']['participants']:
            raise ValueError('该 Bot 不属于所选工作流')
        if message is None: return {'messages': self.store.messages(bot,rid)}
        if forward and (not run or run['status']!='running'): raise ValueError('只能将指示发给仍在运行的工作流')
        with self._map_lock: lock=self._thread_locks.setdefault((bot,rid),threading.Lock())
        if not lock.acquire(blocking=False): raise BlockingIOError('这个私聊正在等待回复')
        try:
            history=self.store.messages(bot,rid,recent=32)
            prompt='你正在与用户私聊。下方是上下文资料，不要代替其他 Bot 发言。\n'
            if run:
                public = [e for e in run.get('events', []) if e.get('kind') in ('bot', 'user', 'reply', 'system', 'error')]
                prompt+='工作流任务：'+str(run.get('task',''))+'\n最近的公开发言：'+json.dumps(public[-16:],ensure_ascii=False)[-12000:]+'\n'
            prompt+='本私聊记录：'+json.dumps(history,ensure_ascii=False)[-16000:]+'\n用户本轮消息：'+message
            with self.activity(uuid4().hex) as cancel:
                reply=self.profiles.run(bot,prompt,cancel_event=cancel,read_only=True)
            reason = self.store.record_chat(bot, rid, message, reply, forward)
            response = {'messages': self.store.messages(bot, rid)}
            if forward:
                response['forwarded'] = reason is None
                if reason:
                    response['forward_error'] = reason
            return response
        finally: lock.release()

    def route(self, method, path, body, qs):
        parts=path.strip('/').split('/')
        if method=='GET' and parts==['api','state']: return self.state()
        if method=='GET' and parts==['api','overview']: return self.state(compact=True)
        if method=='POST' and parts==['api','bots']:
            return {'bot':self.profiles.create(string(body,'provider',50),string(body,'name',100),string(body,'instructions',optional=True), permission_mode=body.get('permission_mode','review'), role=string(body,'role',128,optional=True))}
        if method=='POST' and len(parts)==5 and parts[:2]==['api','bots'] and parts[3:]==['resources','remove']:
            return {'resource':self.profiles.remove_resource(parts[2],string(body,'kind',30),string(body,'name',100))}
        if len(parts)==4 and parts[:2]==['api','bots']:
            bot,action=parts[2:]
            if action=='edit' and method=='POST':
                return {'bot':self.profiles.update(bot,name=string(body,'name',100),instructions=string(body,'instructions',optional=True),permission_mode=body.get('permission_mode'), role=string(body,'role',128,optional=True) if 'role' in body else None)}
            if action=='resources' and method=='GET': return {'resources':self.profiles.resources(bot)}
            if action=='resources' and method=='POST': return {'resource':self.profiles.put_resource(bot,string(body,'kind',30),string(body,'name',100),string(body,'content',128000))}
            if action=='chat':
                rid=qs.get('run_id',[''])[0] if method=='GET' else string(body,'run_id',100,optional=True)
                return self.chat_response(bot,rid,string(body,'message') if method=='POST' else None,body.get('forward') is True)
        if method == 'GET' and len(parts) == 5 and parts[:2] == ['api','runs'] and parts[3] == 'updates':
            if not parts[4].isascii() or not parts[4].isdigit() or len(parts[4]) > 10:
                raise ValueError('运行游标无效。')
            return {'run': self._run_states(parts[2], int(parts[4]))[0]}
        if method=='GET' and len(parts)==3 and parts[:2]==['api','runs']:
            return {'run': self._run_states(parts[2])[0]}
        if method=='POST':
            if parts==['api','workflows']:
                if 'stages' in body: return {'workflow':self.structured_workflow(body)}
                return {'workflow':self.workflow(string(body,'text',4000),string(body,'planner_id',100,optional=True))}
            if len(parts)==4 and parts[:2]==['api','workflows'] and parts[3]=='edit':
                return {'workflow':self.structured_workflow(body, parts[2])}
            if len(parts)==4 and parts[:2]==['api','workflows'] and parts[3]=='runs': return {'run':self.start(parts[2],string(body,'task'))}
            if len(parts)==4 and parts[:2]==['api','runs']:
                if parts[3]=='messages':
                    return {'run': self.publish(parts[2], string(body, 'message_id', 32), string(body, 'message', 4000),
                                                string(body, 'recipient', 100, optional=True))}
                if parts[3]=='instructions':
                    self.store.queue_instruction(parts[2], string(body, 'bot_id', 100), string(body, 'message', 4000))
                    return {'queued': True}
                if parts[3]=='continue': return {'run':self.continue_run(parts[2])}
                if parts[3]=='advance': return {'run':self.run_status(self.step(parts[2]))}
                if parts[3]=='retry':
                    return {'run':self.run_status(self.step(parts[2], retry=True, event_seq=body.get('event_seq')))}
                if parts[3]=='review':
                    with self._map_lock:
                        if parts[2] in self._automatic: raise BlockingIOError('连续运行正在收尾。')
                        run = self.store.review(parts[2], body.get('decision'), string(body, 'note', 1000, optional=True), body.get('event_seq'))
                    return {'run':self.run_status(run)}
                if parts[3]=='stop': return {'run':self.run_status(self.stop(parts[2]))}
        raise KeyError('找不到该接口')


PLANNER_SCHEMA = ('{"kind":"sequence|discussion|loop","bot_ids":["id"],"instruction":"阶段指令","rounds":1}。'
                  'sequence 必须是 1 轮；discussion 至少两个不同成员；loop 需要 stop_condition (语义结束条件)，'
                  '以及 stop_token (建议 [[PASS]])。循环以最后一位 Bot 的审核结果决定。最多12轮和120个步骤。')
