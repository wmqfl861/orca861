import tempfile
import unittest
from unittest.mock import patch

from studio.conversation import conversation_launch
from studio.profiles import ProfileStore


class InteractiveConversationTest(unittest.TestCase):
    def test_second_codex_bot_never_resumes_or_uses_first_bots_resources(self):
        with tempfile.TemporaryDirectory() as tmp, patch('studio.conversation._cli_command', return_value=('codex',)):
            store = ProfileStore(tmp)
            first = store.create('codex', '文档', 'Explain the changes')
            second = store.create('codex', '法务', 'Read contracts')
            store.put_resource(first['id'], 'mcp', 'documents', '{"url":"https://example.org/mcp"}')
            a, home_a, cwd_a, marker = conversation_launch(store, first['id'])
            self.assertIn('mcp_servers.documents.url="https://example.org/mcp"', a)
            self.assertNotIn('resume', a)
            marker.touch()
            b, home_b, cwd_b, _ = conversation_launch(store, second['id'])
            self.assertNotIn('resume', b)
            self.assertFalse(any('documents' in arg for arg in b))
            self.assertNotEqual(home_a['CODEX_HOME'], home_b['CODEX_HOME'])
            self.assertNotEqual(cwd_a, cwd_b)
            self.assertEqual((cwd_b / 'AGENTS.md').read_text(encoding='utf-8').strip(), 'Read contracts')
            self.assertEqual(conversation_launch(store, first['id'])[0][-2:], ['resume', '--last'])
            self.assertNotIn('resume', conversation_launch(store, first['id'], fresh=True)[0])

    def test_native_conversation_accepts_utf8_bom_in_profile_model_settings(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch('studio.conversation._cli_command', return_value=('codex',)):
            store = ProfileStore(tmp)
            bot = store.create('codex', '访谈')
            config = Path(bot['profile_path']) / 'private/runtime.env.json'
            config.write_text('{"OPENAI_BASE_URL":"https://model.example.test/v1"}', encoding='utf-8-sig')
            config.chmod(0o600)
            _, env, _, _ = conversation_launch(store, bot['id'])
            self.assertEqual(env['OPENAI_BASE_URL'], 'https://model.example.test/v1')

    def test_interactive_roles_and_resume_apply_to_private_native_agents(self):
        with tempfile.TemporaryDirectory() as tmp, patch('studio.conversation._cli_command', return_value=('agent',)):
            store = ProfileStore(tmp)
            for provider in ('claude', 'opencode', 'zcode'):
                with self.subTest(provider=provider):
                    bot = store.create(provider, '策划', 'Test', permission_mode='review')
                    args, env, cwd, marker = conversation_launch(store, bot['id'])
                    self.assertTrue(cwd.is_relative_to(bot['profile_path']))
                    self.assertFalse({'--prompt', 'run', '-p', '--json'} & set(args))
                    if provider == 'zcode':
                        self.assertEqual(args[args.index('--mode') + 1], 'plan')
                        self.assertTrue((cwd / 'zcode.json').is_file())
                    else:
                        self.assertEqual(args[args.index('--agent') + 1], 'bot-' + bot['id'][:16])
                    marker.touch()
                    self.assertEqual(conversation_launch(store, bot['id'])[0][-1], '--continue')
