"""Interactive account picker for the portable Windows feature preview."""
import sys
from pathlib import Path
from studio.login import main as native_login
from studio.profiles import ProfileStore, ProfileError


def configure():
    bots = ProfileStore(Path.home() / '.orca861' / 'bot-studio' / 'bots').list()
    if not bots:
        print('请先打开 Orca861-BotStudio.exe，在“我的 Bot”中创建一个 Bot。')
        return
    for number, bot in enumerate(bots, 1):
        print(f"{number}. {bot['name']}  [{bot['provider']}]")
    number = input('输入要登录的 Bot 编号（直接回车退出）：').strip()
    if not number:
        return
    if not number.isdecimal() or not 1 <= int(number) <= len(bots):
        raise ValueError('编号无效。')
    code = native_login([bots[int(number) - 1]['id']])
    if code:
        raise ValueError(f'原生 CLI 已退出：{code}')


if __name__ == '__main__':
    try:
        configure()
    except (ProfileError, OSError, ValueError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        pass
