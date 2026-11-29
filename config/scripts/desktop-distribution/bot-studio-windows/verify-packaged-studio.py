"""Run with the packaged Windows interpreter, before archiving the complete desktop app."""
import http.cookiejar
import json
import os
from pathlib import Path
from queue import Queue
import struct
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler


def require_x64(path):
    with path.open('rb') as stream:
        if stream.read(2) != b'MZ':
            raise RuntimeError(f'Invalid DOS header: {path}')
        stream.seek(0x3C)
        pe_offset, = struct.unpack('<I', stream.read(4))
        stream.seek(pe_offset)
        if stream.read(6) != b'PE\0\0\x64\x86':
            raise RuntimeError(f'Expected a Windows x64 PE: {path}')


def main():
    import sqlite3
    import ssl
    import studio.server
    import studio.conversation

    app = Path(sys.argv[1]).resolve()
    studio_dir = app / 'resources/bot-studio'
    executable = studio_dir / 'python-runtime/python.exe'
    if Path(sys.executable).resolve() != executable or struct.calcsize('P') != 8:
        raise RuntimeError('Re-run using python.exe from the packaged 64-bit runtime.')
    if Path(studio.server.__file__).resolve() != studio_dir / 'studio/server.py':
        raise RuntimeError('The interpreter imported Bot Studio outside the packaged resources.')
    if (not (studio_dir / 'conversation.py').is_file() or
            Path(studio.conversation.__file__).resolve() != studio_dir / 'studio/conversation.py'):
        raise RuntimeError('Missing native Bot conversation launcher in packaged resources.')
    require_x64(app / 'Orca.exe')
    require_x64(executable)
    if not (app / 'resources/app.asar').is_file():
        raise RuntimeError('Missing Electron application payload.')
    with tempfile.TemporaryDirectory(prefix='orca861-smoke-') as data:
        child = subprocess.Popen([sys.executable, '-B', str(studio_dir/'launch.py'), '--data',data,'--parent-stdin'],
                                 cwd=studio_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            output = Queue(maxsize=1)
            threading.Thread(target=lambda: output.put(child.stdout.readline().strip()), daemon=True).start()
            entry = output.get(timeout=15)
            url = urlsplit(entry)
            if url.scheme != 'http' or url.hostname != '127.0.0.1' or not url.port or not url.path.startswith('/enter/'):
                raise RuntimeError('Invalid local Studio bootstrap response.')
            client = build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar()))
            with client.open(entry,timeout=5) as response:
                if b'id="nav-bots"' not in response.read(): raise RuntimeError('Studio UI missing from package.')
            with client.open(f'http://127.0.0.1:{url.port}/api/state', timeout=5) as response:
                state = json.load(response)
            if set(state['capabilities']) != {'codex','claude','zcode','opencode'} or state['bots'] != []:
                raise RuntimeError('Unexpected initial Studio API state.')
            child.stdin.close()
            if child.wait(timeout=10) != 0: raise RuntimeError('Studio exited unsuccessfully.')
        finally:
            if child.poll() is None: child.kill(); child.wait(timeout=5)
    print('Windows x64 desktop PE, embedded Python, SQLite/TLS, login handshake, UI, four-provider API and parent-stdin shutdown OK.')


if __name__ == '__main__':
    if os.name != 'nt': raise SystemExit('Requires the packaged Windows x64 runtime.')
    main()
