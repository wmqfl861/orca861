"""Interactive provider launches, private to the selected bot's local profile."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from .profiles import ProfileError, ProfileStore, _cli_command, _environment, _safe, _write


def conversation_launch(store, bot_id, fresh=False):
    bot = store.get(bot_id)
    base = Path(bot['profile_path'])
    provider = bot['provider']
    command = _cli_command(provider)
    if not command:
        raise ProfileError(f'找不到 {provider}。请先在 Windows 安装这个 Agent 的 CLI，确认 PATH 中可以找到它，然后重启 Orca。')
    resources = store.resources(bot_id)
    role = 'bot-' + bot_id[:16]
    review = bot['permission_mode'] == 'review'
    private = base / 'private'
    # Native "continue" filters by working directory; headless workflow turns use the parent.
    cwd = _safe(base, base / 'workspace' / 'direct-chat')
    cwd.mkdir(exist_ok=True, mode=0o700)
    _write(base, cwd / 'AGENTS.md', _safe(base, base / 'AGENTS.md').read_text(encoding='utf-8'))
    if provider == 'zcode':
        _write(base, cwd / 'zcode.json', _safe(base, base / 'workspace/zcode.json').read_text(encoding='utf-8'))
    marker = _safe(base, private / 'native-chat-started')
    resume = marker.exists() and not fresh
    args = list(command)
    if provider == 'codex':
        args += ['--sandbox', 'read-only' if review else 'workspace-write', '-c', 'cli_auth_credentials_store="file"']
        for item in resources:
            if item['kind'] == 'mcp':
                url = json.loads(item['content'])['url']
                args += ['-c', f'mcp_servers.{item["name"]}.url={json.dumps(url, ensure_ascii=False)}']
            elif item['kind'] == 'plugin':
                ref = json.loads(item['content'])['ref']
                args += ['-c', f'plugins."{ref}".enabled=true']
        if resume:
            args += ['resume', '--last']
    elif provider == 'claude':
        args += ['--agent', role, '--permission-mode', 'plan' if review else 'acceptEdits',
                 '--strict-mcp-config', '--mcp-config', str(private / 'mcp.json'),
                 '--settings', str(private / 'extensions.json')]
        if resume:
            args += ['--continue']
    elif provider == 'opencode':
        args += ['--standalone', '--agent', role]
        if resume:
            args += ['--continue']
    else:
        args += ['--cwd', str(cwd), '--mode', 'plan' if review else 'edit']
        if resume:
            args += ['--continue']
    env = _environment(base, provider, bot['permission_mode'])
    for key in ('TERM', 'COLORTERM', 'TERM_PROGRAM', 'TERM_PROGRAM_VERSION'):
        if key in os.environ:
            env[key] = os.environ[key]
    return args, env, cwd, marker


def main(argv=None):
    parser = argparse.ArgumentParser(description='在本 Bot 的私有环境中打开原生 Agent 对话')
    parser.add_argument('bot_id')
    parser.add_argument('--data', type=Path, default=Path.home() / '.orca861' / 'bot-studio')
    parser.add_argument('--fresh', action='store_true')
    args = parser.parse_args(argv)
    if os.name == 'posix':
        os.umask(0o077)
    try:
        store = ProfileStore(args.data / 'bots')
        command, env, cwd, marker = conversation_launch(store, args.bot_id, args.fresh)
        if os.name == 'posix':
            # Keep the provider itself as the PTY owner so a window close also closes the agent.
            os.chdir(cwd)
            existed = marker.exists()
            marker.touch(mode=0o600, exist_ok=True)
            try:
                os.execve(command[0], command, env)
            except OSError:
                if not existed:
                    marker.unlink(missing_ok=True)
                raise
        with subprocess.Popen(command, env=env, cwd=cwd, shell=False) as child:
            marker.touch(mode=0o600, exist_ok=True)
            return child.wait()
    except (ProfileError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr, flush=True)
        return 1
    except KeyboardInterrupt:
        return 130
