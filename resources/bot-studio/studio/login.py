"""Open a provider's native local authentication/configuration UI in one Bot's environment."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from .profiles import ProfileStore, ProfileError, _environment, _cli_command


def setup_args(provider, configure=False):
    if provider == 'codex':
        base = ['-c', 'cli_auth_credentials_store="file"']
        return (base if configure else [*base, 'login', '--device-auth']), 'Codex：凭据仅存此 CODEX_HOME；插件可在原生界面管理。'
    if provider == 'claude':
        return ([] if configure else ['auth', 'login']), 'Claude Code：使用当前 Bot 的 CLAUDE_CONFIG_DIR。'
    if provider == 'opencode':
        # TUI standalone starts a private server; auth login alone may select a shared one.
        return ['--standalone'], 'OpenCode v2：在私有原生界面输入 /connect 登录，输入 /models 选择模型。'
    if provider == 'zcode':
        return ([] if configure else ['login', '--no-browser']), 'ZCode：使用当前 Bot 的独立 HOME 和 ZCODE_DATA_BASE_DIR。'
    raise ProfileError('未知 agent 类型。')


def main(argv=None):
    parser=argparse.ArgumentParser(description='仅在本机终端为一个 Bot 登录或配置其原生 CLI。')
    parser.add_argument('--data',type=Path,default=Path.home()/'.orca861'/'bot-studio',help='与 Studio 相同的数据目录')
    parser.add_argument('--list',action='store_true',help='只列出 Bot 的 ID、类型、名称')
    parser.add_argument('--configure',action='store_true',help='启动此 Bot 的原生交互界面（模型、扩展等）')
    parser.add_argument('--show',action='store_true',help='只显示将使用的 profile、工作区和固定命令，不启动 CLI')
    parser.add_argument('bot_id',nargs='?')
    args=parser.parse_args(argv)
    if not args.list and not args.bot_id:
        parser.error('请指定 Bot ID，或先用 --list 查看。')
    if args.list and (args.bot_id or args.configure or args.show):
        parser.error('--list 不接受其他操作或 Bot ID。')
    if os.name=='posix':
        os.umask(0o077)
    store=ProfileStore(args.data/'bots')
    if args.list:
        for bot in store.list():
            print(f"{bot['id']}\t{bot['provider']}\t{bot['name']}")
        return 0
    bot=store.get(args.bot_id)
    base=Path(bot['profile_path'])
    provider=bot['provider']
    tail,hint=setup_args(provider,args.configure)
    print(f"Bot: {bot['name']} ({bot['id']})\nProfile: {base}\nWorkspace: {bot['workspace']}\n{hint}",flush=True)
    if args.show:
        print('命令：'+' '.join([provider,*tail]))
        return 0
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ProfileError('请在交互式本机终端运行；仅检查参数请加 --show。')
    command=_cli_command(provider)
    if not command:
        raise ProfileError(f'未找到 {provider}；请安装受支持的原生 CLI 或已知 npm 发行包。')
    env=_environment(base,provider,bot['permission_mode'])
    # Supply terminal capabilities, not host session credentials or account paths.
    for key in ('TERM','COLORTERM','TERM_PROGRAM'):
        if key in os.environ:
            env[key]=os.environ[key]
    try:
        return subprocess.call([*command,*tail],cwd=bot['workspace'],env=env,shell=False)
    except OSError as exc:
        raise ProfileError('无法启动原生登录/配置程序。') from exc


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ProfileError,KeyboardInterrupt) as exc:
        print(str(exc) or '已取消。',file=sys.stderr)
        sys.exit(1)
