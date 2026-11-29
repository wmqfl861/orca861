import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from unittest.mock import patch

from studio.profiles import ProfileStore, ProfileError, _cli_command, _environment


class ProfilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ProfileStore(self.tmp.name)

    def create(self, provider='codex', name='研发'):
        return self.store.create(provider, name, 'Write clearly.')

    def test_two_codex_bots_are_independent_and_survive_restart(self):
        a, b = self.create(), self.create()
        self.assertNotEqual(a['id'], b['id'])
        self.store.put_resource(a['id'], 'skill', 'review', 'Check invariants.')
        self.store.put_resource(a['id'], 'instruction', 'language', '中文回复。')
        self.store.update(b['id'],name='设计',instructions='Design only.')
        reloaded = ProfileStore(self.tmp.name)
        self.assertEqual(reloaded.get(b['id'])['name'], '设计')
        self.assertEqual(len(reloaded.resources(a['id'])), 2)
        self.assertFalse(reloaded.resources(b['id']))
        for model, has in [(a,True), (b,False)]:
            home = Path(model['profile_path'])/'home'
            self.assertEqual((home/'.agents/skills/review/SKILL.md').exists(), has)
            spec = tomllib.loads(next((home/'.codex/agents').glob('*.toml')).read_text())
            self.assertEqual('中文回复' in spec['developer_instructions'], has)
            self.assertEqual(spec['developer_instructions'],(home/'.codex/AGENTS.md').read_text())
        reloaded.remove_resource(a['id'],'skill','review')
        self.assertFalse((Path(a['profile_path'])/'home/.agents/skills/review/SKILL.md').exists())

    def test_native_roles_and_mcp_configs_with_distinct_custom_shapes(self):
        for p,expected_path in [('claude','private/mcp.json'),('zcode','workspace/zcode.json'),('opencode','private/opencode.review.json')]:
            bot = self.create(p)
            base = Path(bot['profile_path'])
            self.store.put_resource(bot['id'], 'mcp', 'docs', '{"url":"https://example.org/mcp"}')
            native = json.loads((base/expected_path).read_text())
            server = native['mcpServers']['docs'] if p=='claude' else native['mcp']['servers']['docs']
            self.assertEqual(server['type'], 'remote' if p=='opencode' else 'http')
            self.assertEqual(server['url'],'https://example.org/mcp')
            roles = list(base.glob('home/**/agents/*.md'))
            self.assertEqual(len(roles),1)
            self.assertIn('Write clearly.', roles[0].read_text())
            self.assertEqual((base/'AGENTS.md').read_text(),'Write clearly.\n')
        self.assertEqual({b['provider'] for b in self.store.list()}, {'claude','zcode','opencode'})

    def test_custom_role_reaches_native_profile_independently_of_permissions(self):
        analyst = self.store.create('codex', '晴川', role='用户研究', permission_mode='review')
        other = self.store.create('codex', '文稿', role='文档撰写', permission_mode='review')
        self.store.update(analyst['id'], role='访谈设计')
        self.assertEqual(self.store.get(analyst['id'])['role'], '访谈设计')
        self.assertEqual(self.store.get(analyst['id'])['permission_mode'], 'review')
        self.assertIn('访谈设计', (Path(analyst['profile_path'])/'home/.codex/AGENTS.md').read_text())
        self.assertIn('文档撰写', (Path(other['profile_path'])/'home/.codex/AGENTS.md').read_text())
        legacy = Path(analyst['profile_path'])/'bot.json'
        data = json.loads(legacy.read_text())
        del data['role']
        legacy.write_text(json.dumps(data))
        self.assertEqual(self.store.get(analyst['id'])['role'], '')

    def test_invalid_extensions_do_not_modify_profile_or_the_filesystem(self):
        bot = self.create()
        for k,n,c in [('skill','../escape','text'),('plugin','p','{"ref":"/tmp/plugin"}'),('mcp','x','{"url":"https://abc:def@example.org/path"}'),('mcp','e','{"command":"bash"}')]:
            with self.assertRaises(ProfileError): self.store.put_resource(bot['id'],k,n,c)
        self.assertFalse(self.store.resources(bot['id']))
        with self.assertRaises(ProfileError): self.store.get('../other')

    @unittest.skipUnless(os.name=='posix','POSIX symlink/ownership checks')
    def test_native_destination_symlink_is_not_followed(self):
        bot = self.create()
        home = Path(bot['profile_path'])/'home'
        (home/'.agents').symlink_to(Path(self.tmp.name),target_is_directory=True)
        with self.assertRaises(ProfileError): self.store.put_resource(bot['id'],'skill','outside','private')
        self.assertFalse((Path(self.tmp.name)/'skills').exists())

    def test_credentials_are_never_inherited_and_operator_settings_survive(self):
        a,b = self.create(),self.create()
        home = Path(a['profile_path'])/'home'
        user_config=home/'.codex/config.toml'
        user_config.write_text('model = "custom"\n')
        cred=Path(a['profile_path'])/'private/runtime.env.json'
        cred.write_text('{"OPENAI_API_KEY":"bot-a-only"}')
        cred.chmod(0o600)
        with patch.dict(os.environ,{'OPENAI_API_KEY':'caller','CODEX_HOME':'/caller','SSH_AUTH_SOCK':'host-agent'}):
            first=_environment(Path(a['profile_path']), 'codex')
            second=_environment(Path(b['profile_path']), 'codex')
            self.assertEqual(first['OPENAI_API_KEY'],'bot-a-only')
            self.assertNotIn('OPENAI_API_KEY',second)
            self.assertNotIn('SSH_AUTH_SOCK',first)
            self.assertNotEqual(first['CODEX_HOME'],second['CODEX_HOME'])
        self.store.update(a['id'],instructions='Updated role')
        self.assertEqual(user_config.read_text(),'model = "custom"\n')

    @unittest.skipUnless(os.name=='posix','Executable fixture uses a POSIX shebang')
    def test_calls_real_subprocesses_and_parses_only_provider_replies(self):
        for provider in ('codex','claude','opencode','zcode'):
            bot = self.create(provider)
            path = Path(self.tmp.name)/provider
            path.write_text(f'#!{sys.executable}\n'+'''import os,sys,json
from pathlib import Path
p=Path(sys.argv[0]).name
args=sys.argv[1:]
assert "SECRET_FOR_HOST" not in os.environ
assert Path.cwd().parent == Path(os.environ['HOME']).parent
if p in ["claude","codex"]: assert sys.stdin.read() == "a; never execute me"
if p == "codex":
 assert args[-1]=="-" and "read-only" in args
 out={"type":"item.completed","item":{"type":"agent_message","text":"text from codex"}}
elif p == "claude":
 assert "--agent" in args and "--permission-mode" in args and "--strict-mcp-config" in args
 out={"subtype":"success","result":"text from claude"}
elif p == "opencode":
 assert "--standalone" in args and args[-1]=="a; never execute me" and "--agent" in args
 out={"type":"text","part":{"text":"text from opencode"}}
else:
 assert "--prompt=a; never execute me" in args and "plan" in args
 out={"response":"text from zcode"}
print(json.dumps(out))
''')
            path.chmod(0o700)
            with patch.dict(os.environ,{'PATH':self.tmp.name,'SECRET_FOR_HOST':'do not copy'}):
                self.assertEqual(self.store.run(bot['id'],'a; never execute me',timeout=8), 'text from '+provider)

    @unittest.skipUnless(os.name=='posix','Executable fixture uses a POSIX shebang')
    def test_clean_failure_and_timeout(self):
        bot = self.create()
        path = Path(self.tmp.name)/'codex'
        with patch.dict(os.environ,{'PATH':self.tmp.name}):
            with self.assertRaisesRegex(ProfileError,'未找到'): self.store.run(bot['id'],'Hello')
            path.write_text(f'#!{sys.executable}\nimport sys; print("secret",file=sys.stderr);sys.exit(4)\n')
            path.chmod(0o700)
            with self.assertRaisesRegex(ProfileError,'退出码 4') as failed: self.store.run(bot['id'],'Hello')
            self.assertNotIn('secret',str(failed.exception))
            path.write_text(f'#!{sys.executable}\nimport time; time.sleep(120)\n')
            t=time.monotonic()
            with self.assertRaisesRegex(ProfileError,'超时'): self.store.run(bot['id'],'Hello',timeout=0.2)
            self.assertLess(time.monotonic()-t,5)

    @unittest.skipUnless(os.name=='posix','Executable fixture uses a POSIX process group')
    def test_cancel_stops_an_in_flight_cli_and_its_child(self):
        bot = self.create()
        path = Path(self.tmp.name)/'codex'
        base = Path(bot['workspace'])
        path.write_text(f'#!{sys.executable}\n'+"""import subprocess,sys,time
from pathlib import Path
child=subprocess.Popen([sys.executable,'-c','import time; from pathlib import Path; time.sleep(1); Path("unexpected").touch()'])
Path('started').touch()
time.sleep(120)
""")
        path.chmod(0o700)
        stop = threading.Event()
        errors = []
        def invoke():
            try: self.store.run(bot['id'], 'work', cancel_event=stop)
            except ProfileError as e: errors.append(str(e))
        with patch.dict(os.environ,{'PATH':self.tmp.name}):
            thread = threading.Thread(target=invoke)
            thread.start()
            until = time.monotonic()+5
            while not (base/'started').exists() and time.monotonic()<until: time.sleep(.02)
            self.assertTrue((base/'started').exists())
            stop.set()
            thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertTrue(errors and '停止' in errors[0])
            time.sleep(1.05)
            self.assertFalse((base/'unexpected').exists())

    def test_work_mode_persists_and_private_turns_cannot_elevate(self):
        for provider in ('codex','claude','opencode','zcode'):
            bot=self.store.create(provider,'Worker',permission_mode='work')
            self.assertEqual(self.store.get(bot['id'])['permission_mode'],'work')
            replies={'codex':'{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}',
                     'opencode':'{"type":"text","part":{"text":"ok"}}','claude':'{"result":"ok"}', 'zcode':'{"response":"ok"}'}
            with patch('studio.profiles._cli_command',return_value=('/fixture/agent',)), patch('studio.profiles._invoke',return_value=replies[provider]) as invoke:
                for read_only in (False,True):
                    self.store.run(bot['id'],'task',read_only=read_only)
                    args,env,*_=invoke.call_args.args
                    if provider=='opencode':
                        config=json.loads(Path(env['OPENCODE_CONFIG']).read_text())
                        rules=next(iter(config['agents'].values()))['permissions']
                        actions={r['action']:r['effect'] for r in rules}
                        self.assertEqual(actions['edit'],'deny' if read_only else 'allow')
                        self.assertEqual(actions['external_directory'],'deny')
                        self.assertNotIn('--auto',args)
                    else:
                        modes={'codex':('read-only','workspace-write'), 'claude':('plan','acceptEdits'), 'zcode':('plan','edit')}
                        self.assertIn(modes[provider][0 if read_only else 1],args)
            self.assertEqual(self.store.get(bot['id'])['permission_mode'],'work')
            with self.assertRaises(ProfileError): self.store.update(bot['id'],permission_mode='yolo')
            self.assertEqual(self.store.update(bot['id'],permission_mode='review')['permission_mode'],'review')

    @unittest.skipUnless(_cli_command('codex'),'Optional smoke test with installed Codex CLI')
    def test_installed_codex_accepts_profile_scoped_mcp_override_offline(self):
        bot=self.create()
        base=Path(bot['profile_path'])
        self.store.put_resource(bot['id'],'mcp','docs','{"url":"https://example.org/mcp"}')
        result=subprocess.run([*_cli_command('codex'),'-c','mcp_servers.docs.url="https://example.org/mcp"','mcp','list','--json'],cwd=base/'workspace',env=_environment(base,'codex'),capture_output=True, text=True, timeout=12,check=True)
        self.assertIn('docs',[s['name'] for s in json.loads(result.stdout)])
