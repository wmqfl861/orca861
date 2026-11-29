"""Exercise Windows npm layouts on any host; never invoke batch scripts."""
import json
from pathlib import Path
import tempfile
import unittest
from studio.profiles import _windows_cli_command


def pe(target, *, dll=False):
    target.parent.mkdir(parents=True, exist_ok=True)
    header = bytearray(0x80 + 24)
    header[0:2] = b'MZ'
    header[60:64] = (0x80).to_bytes(4, 'little')
    header[0x80:0x84] = b'PE\x00\x00'
    header[-2:] = (0x2002 if dll else 2).to_bytes(2, 'little')
    target.write_bytes(header)


class WindowsEntrypoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.prefix = self.base/'npm profile'
        self.prefix.mkdir()
        self.node = self.base/'node home'/'node.exe'
        pe(self.node)
        self.dirs = (self.prefix,self.node.parent)

    def install(self, name, package, declared, *, global_shim=True):
        modules = self.prefix/'node_modules'
        shim = self.prefix if global_shim else modules/'.bin'
        shim.mkdir(parents=True,exist_ok=True)
        # If a test or implementation ever executed the shim it could not succeed.
        (shim/(name+'.cmd')).write_text('@exit /b 17\n')
        pkg=modules/package
        pkg.mkdir(parents=True,exist_ok=True)
        (pkg/'package.json').write_text(json.dumps(dict(name=package, bin={name:declared})))
        return pkg,shim

    def test_uses_absolute_node_and_package_entry_without_evaluating_global_cmd(self):
        for provider,package,entry in [('codex','@openai/codex','bin/codex.js'),('zcode','@zcode/cli','dist/zcode.cjs'),('claude','@anthropic-ai/claude-code','cli.js')]:
            with self.subTest(provider=provider):
                pkg,_=self.install(provider,package,'./'+entry)
                entry=pkg/entry
                entry.parent.mkdir(exist_ok=True)
                entry.write_text('console.log("ok")')
                self.assertEqual(_windows_cli_command(provider,self.dirs),(str(self.node),str(entry)))

    def test_resolves_local_bin_for_windows_native_npm_packages_without_node(self):
        for provider,package in [('opencode','@opencode/cli'),('claude','@anthropic-ai/claude-code')]:
            entry='bin/'+provider+'.exe'
            pkg,shim=self.install(provider,package,entry,global_shim=False)
            p=pkg/entry
            pe(p)
            self.assertEqual(_windows_cli_command(provider,[shim]),(str(p),))
            p.write_text('not a real installed executable')
            self.assertIsNone(_windows_cli_command(provider,[shim]))

    def test_ignores_untrusted_wrappers_invalid_or_mismatched_metadata(self):
        pkg,_=self.install('codex','@openai/codex','bin/codex.js')
        entry=pkg/'bin'/'codex.js'
        entry.parent.mkdir()
        entry.write_text('process.exit(0)')
        meta=pkg/'package.json'
        for data in [[], {'name':'not-official','bin':{'codex':'bin/codex.js'}},
                {'name':'@openai/codex','bin':{'codex':'../elsewhere.js'}},
                {'name':'@openai/codex','bin':{'codex':'bin/extra.js'}},
                {'name':'@openai/codex','bin':{'codex':'cmd.exe'}}]:
            meta.write_text(json.dumps(data))
            self.assertIsNone(_windows_cli_command('codex',self.dirs))
        meta.write_text('[] invalid')
        self.assertIsNone(_windows_cli_command('codex',self.dirs))
        # An unusable wrapper does not shadow a later actual CLI on PATH.
        exe=self.base/'native'/'codex.exe'
        pe(exe)
        self.assertEqual(_windows_cli_command('codex',(*self.dirs,exe.parent)),(str(exe),))

    def test_unusable_node_refuses_script_and_native_dll_is_not_a_program(self):
        pkg,_=self.install('codex','@openai/codex','bin/codex.js')
        entry=pkg/'bin'/'codex.js'
        entry.parent.mkdir(); entry.touch()
        self.node.write_bytes(b'MZ')  # installer placeholder
        self.assertIsNone(_windows_cli_command('codex',self.dirs))
        pe(self.node,dll=True)
        self.assertIsNone(_windows_cli_command('codex',self.dirs))
        self.assertIsNone(_windows_cli_command('codex',[Path('.')]))

if __name__ == '__main__':
    unittest.main()
