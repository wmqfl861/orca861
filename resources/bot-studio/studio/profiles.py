"""Private bot homes and native CLI adapters. Local operator is the trust boundary.

Only this adapter's generated files are rewritten. Never copy host credentials. Native
machine policies still apply; separate homes are not containers or OS sandboxes.
"""
from __future__ import annotations
import contextlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit
import uuid


class ProfileError(ValueError):
    """A user-facing configuration or provider error, with no raw CLI logs."""


_PROVIDERS = {
    'codex': ('Codex', '原生 custom-agent TOML；私有 CODEX_HOME 的主线程使用同一套角色指令。', 'codex exec', 'id@market；预先安装到该 Bot 的 CODEX_HOME。'),
    'claude': ('Claude Code', '原生自定义 agent，--agent 直接选择主线程角色。', 'claude -p --agent', 'id@market；预先安装到该 Bot 的 CLAUDE_CONFIG_DIR。'),
    'opencode': ('OpenCode', 'OpenCode v2 原生 primary agent，使用私有 standalone 服务。', 'opencode run --standalone --agent', '本地已审核的插件包目录，OpenCode v2。'),
    'zcode': ('ZCode', '原生用户子角色；普通非交互主线程使用同一份 AGENTS.md。', 'zcode --prompt --mode plan', '本地已审核的 ZCode 插件目录。'),
}
_KEY = re.compile(r'[a-z0-9][a-z0-9-]{0,47}\Z')
_ID = re.compile(r'[a-f0-9]{32}\Z')
_MARKET = re.compile(r'[a-z0-9][a-z0-9._-]*@[a-z0-9][a-z0-9._-]*\Z')
_KINDS = {'instruction', 'skill', 'mcp', 'plugin'}


def _mode(value):
    if value not in ('review', 'work'):
        raise ProfileError('permission_mode 必须为 review 或 work。')
    return value

_ENV_KEYS = {'OPENAI_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_ORG_ID', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'ANTHROPIC_MODEL', 'ZAI_API_KEY', 'GOOGLE_GENERATIVE_AI_API_KEY', 'GEMINI_API_KEY', 'OPENROUTER_API_KEY', 'AZURE_OPENAI_API_KEY'}
_MAX_RESULT = 2 * 1024 * 1024


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def _text(value, limit, title, *, empty=False):
    if not isinstance(value, str) or '\x00' in value or len(value.encode('utf-8')) > limit or (not empty and not value.strip()):
        raise ProfileError(f'{title}为空、过长或包含无效字符。')
    return value


def _safe(base: Path, path: Path):
    if not path.is_relative_to(base) or path.resolve() != path or any(p.is_symlink() for p in [path, *path.parents] if p.is_relative_to(base)):
        raise ProfileError('Profile 路径无效或含符号链接。')
    return path


def _write(base, path, content):
    _safe(base, path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = content.encode('utf-8')
    if path.exists() and path.stat().st_size == len(data) and path.read_bytes() == data:
        return
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.studio-')
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


def _resource(kind, name, content, provider):
    if kind not in _KINDS or not isinstance(name, str) or not _KEY.fullmatch(name):
        raise ProfileError('资源名称使用 1–48 个小写字母、数字、短横线；类型须为 skill、instruction、plugin 或 mcp。')
    _text(content, 65536, '资源内容')
    if kind in {'plugin', 'mcp'}:
        try:
            obj = json.loads(content)
            if not isinstance(obj, dict):
                raise ValueError
            if kind == 'mcp':
                if set(obj) != {'url'} or not isinstance(obj['url'], str):
                    raise ValueError
                address = urlsplit(obj['url'])
                if not address.hostname or address.username is not None or address.password is not None or address.fragment or address.query or not (address.scheme == 'https' or (address.scheme == 'http' and address.hostname in {'127.0.0.1','localhost','::1'})):
                    raise ValueError
            else:
                rule = _MARKET if provider in {'codex','claude'} else _KEY
                if set(obj) != {'ref'} or not isinstance(obj['ref'], str) or len(obj['ref']) > 120 or not rule.fullmatch(obj['ref']):
                    raise ValueError
        except (TypeError, ValueError):
            raise ProfileError('MCP 需要 {"url":"https://host/mcp"}（无凭据、查询串）；插件需要 {"ref":"id@market"}（Codex/Claude）或 {"ref":"local-id"}（ZCode/OpenCode）。') from None
    return {'kind':kind, 'name':name, 'content':content}


def _role(model):
    parts = [model['instructions'].strip() or f"You are {model['name']}."]
    if model.get('role'):
        parts.insert(0, '职责：' + model['role'])
    parts += [r['content'] for r in model['resources'] if r['kind'] == 'instruction']
    return '\n\n'.join(parts) + '\n'


def _layout(provider):
    return {'codex':('home/.codex', 'home/.agents/skills'), 'claude':('home/.claude','home/.claude/skills'), 'opencode':('home/.config/opencode','home/.config/opencode/skills'), 'zcode':('home/.zcode','home/.zcode/skills')}[provider]


def _native(model, base):
    provider = model['provider']
    native, skills = _layout(provider)
    root = base / native
    role = 'bot-' + model['id'][:16]
    instructions = _role(model)
    description = json.dumps(f"Role: {model['name']}", ensure_ascii=False)
    front = f'---\nname: {role}\ndescription: {description}\n---\n'
    servers = {r['name']:json.loads(r['content'])['url'] for r in model['resources'] if r['kind'] == 'mcp'}
    plugins = [json.loads(r['content'])['ref'] for r in model['resources'] if r['kind'] == 'plugin']
    def write(path, content):
        _write(base, path, content)
    for d in [base/'workspace',base/'plugins',root,base/'private',base/'home/.cache',base/'home/.local/share',base/'home/.local/state',base/'home/.config',base/'tmp']:
        _safe(base, d).mkdir(parents=True, exist_ok=True, mode=0o700)
    # Human-readable export. Edit it via Studio; runtimes use the provider-specific definitions.
    write(base/'AGENTS.md', instructions)
    for r in model['resources']:
        if r['kind'] == 'skill':
            body = r['content']
            if not body.startswith('---\n'):
                body = f"---\nname: {r['name']}\ndescription: Use this skill for {r['name']}.\n---\n\n" + body
            write(base / skills / r['name'] / 'SKILL.md', body)
    if provider == 'codex':
        # Native subagents inherit the parent provider/MCP; direct chat uses an isolated parent.
        write(root/'agents'/f'{role}.toml', f'name = "{role}"\ndescription = {description}\ndeveloper_instructions = {json.dumps(instructions, ensure_ascii=False)}\n')
        write(root/'AGENTS.md', instructions)
        # Other fields in the operator's config.toml (models/auth) are never replaced.
    elif provider == 'claude':
        write(root/'agents'/f'{role}.md', front + instructions)
        write(base/'private/mcp.json', _json({'mcpServers':{k:{'type':'http','url':v} for k,v in servers.items()}}))
        write(base/'private/extensions.json', _json({'enabledPlugins':{v:True for v in plugins}}))
    elif provider == 'opencode':
        write(root/'agents'/f'{role}.md', f'---\ndescription: {description}\nmode: primary\n---\n' + instructions)
        opencode_config = {'default_agent': role,
                           'mcp': {'servers': {k: {'type': 'remote', 'url': v} for k, v in servers.items()}},
                           'plugins': [str(base/'plugins'/v) for v in plugins]}
        # Files are separate so a concurrent private (review) turn cannot race an editing turn.
        for mode in ('review', 'work'):
            rules = [{'action': '*', 'resource': '*', 'effect': 'ask'}]
            for action in ('read', 'glob', 'grep', 'skill'):
                rules.append({'action': action, 'resource': '*', 'effect': 'allow'})
            rules += [{'action': 'external_directory', 'resource': '*', 'effect': 'deny'},
                      {'action': 'edit', 'resource': '*', 'effect': 'allow' if mode=='work' else 'deny'},
                      {'action': 'shell', 'resource': '*', 'effect': 'ask' if mode=='work' else 'deny'},
                      {'action': 'subagent', 'resource': '*', 'effect': 'deny'}]
            write(base/'private'/f'opencode.{mode}.json', _json({**opencode_config, 'agents': {role: {'permissions': rules}}}))
    else:
        write(root/'agents'/f'{role}.md', front + instructions)
        write(root/'AGENTS.md', instructions)
        # Use project overrides, leaving user-level provider settings and extension installs untouched.
        write(base/'workspace/zcode.json', _json({'features':{'mcp':bool(servers),'skill':True},'mcp':{'servers':{k:{'type':'http','url':v,'enabled':True} for k,v in servers.items()}},'plugins':{'enabled':True,'dirs':[str(base/'plugins'/v) for v in plugins]}}))
    return role, servers, plugins


class ProfileStore:
    def __init__(self, data_root):
        parent = Path(data_root).expanduser().resolve()
        self.root = _safe(parent, parent/'profiles')
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = threading.RLock()

    def _dir(self, bot_id):
        if not isinstance(bot_id,str) or not _ID.fullmatch(bot_id):
            raise ProfileError('无效 Bot ID。')
        return _safe(self.root, self.root/bot_id)

    def _load(self, bot_id):
        base = self._dir(bot_id)
        path = _safe(base, base/'bot.json')
        if not path.is_file():
            raise ProfileError('Bot 不存在。')
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['id'] != bot_id or data['provider'] not in _PROVIDERS:
            raise ProfileError('Bot 元数据无效。')
        for r in data['resources']:
            _resource(r['kind'], r['name'], r['content'], data['provider'])
        return data

    def _save(self, model):
        base = self._dir(model['id'])
        _native(model, base)
        _write(base, base/'bot.json', _json(model))
        return self._public(model)

    def _public(self, model):
        base = self._dir(model['id'])
        return {**{k:model[k] for k in ['id','name','provider','instructions']},'role':model.get('role',''),'permission_mode':model.get('permission_mode','review'),'profile_path':str(base),'workspace':str(base/'workspace')}

    def create(self, provider, name, instructions='', *, permission_mode='review', role=''):
        _mode(permission_mode)
        role = _text(role, 512, '职责', empty=True).strip()
        if not isinstance(provider,str) or provider not in _PROVIDERS:
            raise ProfileError('未知 agent 类型。')
        name = _text(name, 200, 'Bot 名称').strip()
        if any(ord(c)<32 for c in name):
            raise ProfileError('Bot 名称包含控制字符。')
        _text(instructions, 65536, '角色指令', empty=True)
        with self._lock:
            ident = uuid.uuid4().hex
            self._dir(ident).mkdir(mode=0o700)
            return self._save({'id':ident,'provider':provider,'name':name,'instructions':instructions,'role':role,'resources':[],'permission_mode':permission_mode})

    def get(self, bot_id):
        with self._lock:
            return self._public(self._load(bot_id))

    def list(self):
        with self._lock:
            return sorted([self.get(p.name) for p in self.root.iterdir() if _ID.fullmatch(p.name) and not p.is_symlink() and (p/'bot.json').is_file()], key=lambda m:(m['name'],m['id']))

    def update(self, bot_id, name=None, instructions=None, *, permission_mode=None, role=None):
        with self._lock:
            model = self._load(bot_id)
            if role is not None:
                model['role'] = _text(role, 512, '职责', empty=True).strip()
            if permission_mode is not None:
                model['permission_mode'] = _mode(permission_mode)
            if name is not None:
                model['name'] = _text(name, 200, 'Bot 名称').strip()
                if any(ord(c)<32 for c in model['name']):
                    raise ProfileError('Bot 名称包含控制字符。')
            if instructions is not None:
                model['instructions'] = _text(instructions,65536,'角色指令',empty=True)
            return self._save(model)

    def resources(self, bot_id):
        with self._lock:
            return self._load(bot_id)['resources']

    def put_resource(self, bot_id, kind, name, content):
        with self._lock:
            model = self._load(bot_id)
            item = _resource(kind,name,content,model['provider'])
            items = [r for r in model['resources'] if (r['kind'],r['name']) != (kind,name)]
            if len(items) >= 128:
                raise ProfileError('单 Bot 最多 128 个资源。')
            model['resources'] = items + [item]
            self._save(model)
            return item

    def remove_resource(self, bot_id, kind, name):
        with self._lock:
            model = self._load(bot_id)
            keep = [r for r in model['resources'] if (r['kind'],r['name']) != (kind,name)]
            if len(keep) == len(model['resources']):
                raise ProfileError('资源不存在。')
            model['resources'] = keep
            base = self._dir(bot_id)
            if kind == 'skill':
                _safe(base, base/_layout(model['provider'])[1]/name/'SKILL.md').unlink(missing_ok=True)
            self._save(model)
            return {'kind':kind,'name':name}

    @staticmethod
    def capabilities():
        capabilities = {}
        for name, (label, native, launch, plugins) in _PROVIDERS.items():
            installed = bool(_cli_command(name))
            reason = '已找到 CLI；仍需配置该 Bot 的登录或模型，并核对版本。' if installed else f'未找到受支持的 {name} 安装。'
            capabilities[name] = dict(label=label, installed=installed, native=native, launch=launch, plugins=plugins, reason=reason)
        return capabilities

    def run(self, bot_id, prompt, *, timeout=120, cancel_event=None, read_only=False):
        if cancel_event is not None and cancel_event.is_set():
            raise ProfileError('CLI 已停止。')
        _text(prompt, 256*1024, '消息')
        if not isinstance(timeout,(float,int)) or not math.isfinite(timeout) or not 0 < timeout <= 1800:
            raise ProfileError('超时应在 0–1800 秒之间。')
        with self._lock:
            model = self._load(bot_id)
            base = self._dir(bot_id)
            provider = model['provider']
            command = _cli_command(provider)
            if not command:
                raise ProfileError(f'未找到受支持的 {provider} 可执行文件或已知 npm 包入口。请核对安装与 PATH 后重启 Studio。')
            role, servers, plugins = _native(model, base)
            mode = "review" if read_only else _mode(model.get("permission_mode", "review"))
            env = _environment(base, provider, mode)
            if provider in {'zcode','opencode'}:
                for plugin in plugins:
                    if not _safe(base, base/'plugins'/plugin).is_dir():
                        raise ProfileError(f'请先把已审核的 {plugin} 插件包放入此 Bot 的 plugins 目录。')
        argv = list(command)
        stdin = None
        if provider == 'codex':
            argv += ['exec','-c','cli_auth_credentials_store="file"','--sandbox','read-only' if mode=='review' else 'workspace-write','--skip-git-repo-check','--json']
            for name,url in servers.items():
                argv += ['-c', f'mcp_servers.{name}.url={json.dumps(url,ensure_ascii=False)}']
            for plugin in plugins:
                argv += ['-c', f'plugins."{plugin}".enabled=true']
            argv += ['-']
            stdin = prompt
        elif provider == 'claude':
            argv += ['-p','--agent',role,'--output-format','json','--permission-mode','plan' if mode=='review' else 'acceptEdits','--strict-mcp-config','--mcp-config',str(base/'private/mcp.json'),'--settings',str(base/'private/extensions.json')]
            stdin = prompt
        elif provider == 'opencode':
            argv += ['run','--standalone','--agent',role,'--format','json','--',prompt]
        else:
            argv += ['--prompt='+prompt,'--cwd',str(base/'workspace'),'--mode','plan' if mode=='review' else 'edit','--json','--no-color']
        raw = _invoke(argv, env, base/'workspace', stdin, timeout, cancel_event)
        return _reply(provider, raw)


# Each target must match the package's own bin map; never run a cmd/bat/PowerShell shim.
_WINDOWS_PACKAGES = {
    'codex': ('@openai/codex', {'bin/codex.js'}),
    'claude': ('@anthropic-ai/claude-code', {'cli.js', 'bin/claude.exe'}),
    'opencode': ('@opencode/cli', {'bin/opencode.exe'}),
    'zcode': ('@zcode/cli', {'dist/zcode.cjs'}),
}


def _pe_program(path):
    """Exclude scripts and placeholder files; program authenticity relies on the operator's PATH."""
    try:
        if path.suffix.lower() != '.exe' or not path.is_file():
            return False
        with path.open('rb') as stream:
            dos = stream.read(64)
            if len(dos) != 64 or dos[:2] != b'MZ':
                return False
            offset = int.from_bytes(dos[60:64], 'little')
            if not 64 <= offset <= 1024 * 1024:
                return False
            stream.seek(offset)
            coff = stream.read(24)
        flags = int.from_bytes(coff[22:24], 'little')
        return len(coff) == 24 and coff[:4] == b'PE\0\0' and bool(flags & 2) and not (flags & 0x2000)
    except (OSError, ValueError):
        return False


def _windows_cli_command(provider, directories):
    spec = _WINDOWS_PACKAGES.get(provider)
    if not spec:
        return None
    package, known_bins = spec
    dirs = tuple(Path(d) for d in directories if Path(d).is_absolute())
    for folder in dirs:
        native = folder / (provider + '.exe')
        if _pe_program(native):
            return (str(native),)
        if not (folder / (provider + '.cmd')).is_file():
            continue
        modules = folder.parent if folder.name == '.bin' and folder.parent.name == 'node_modules' else folder/'node_modules'
        try:
            pkg = (modules/package).resolve(strict=True)
            manifest = (pkg/'package.json').resolve(strict=True)
            if manifest.parent != pkg or manifest.stat().st_size > 1_048_576:
                continue
            data = json.loads(manifest.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or data.get('name') != package or not isinstance(data.get('bin'), dict):
                continue
            raw = data['bin'].get(provider)
            rel = raw.removeprefix('./') if isinstance(raw, str) else ''
            if rel not in known_bins:
                continue
            entry = (pkg/rel).resolve(strict=True)
            if not entry.is_relative_to(pkg) or not entry.is_file():
                continue
            if entry.suffix.lower() == '.exe':
                if _pe_program(entry):
                    return (str(entry),)
                continue
            node = next((d/'node.exe' for d in (folder, *dirs) if _pe_program(d/'node.exe')), None)
            if node and entry.suffix in ('.js', '.cjs'):
                return (str(node), str(entry))
        except (OSError, ValueError, RuntimeError):
            continue
    return None


def _cli_command(provider):
    if provider not in _PROVIDERS:
        return None
    dirs = [d.strip('"') for d in os.environ.get('PATH','').split(os.pathsep)]
    dirs = [d for d in dirs if os.path.isabs(d)]
    if os.name == 'nt':
        return _windows_cli_command(provider, dirs)
    found = shutil.which(provider, path=os.pathsep.join(dirs)) if dirs else None
    return (os.path.abspath(found),) if found else None


def _environment(base, provider, mode='review'):
    home = base/'home'
    # Keep only OS launch variables, never inherit agent homes, access tokens or arbitrary loaders.
    env = {k:os.environ[k] for k in ('PATH','LANG','LC_ALL','SYSTEMROOT','SystemRoot','WINDIR','PATHEXT','SSL_CERT_FILE','SSL_CERT_DIR') if k in os.environ}
    env['PATH'] = os.pathsep.join(p for p in env.get('PATH','').split(os.pathsep) if os.path.isabs(p))
    env.update({k:str(v) for k,v in {'HOME':home,'USERPROFILE':home,'XDG_CONFIG_HOME':home/'.config','XDG_CACHE_HOME':home/'.cache','XDG_STATE_HOME':home/'.local/state','XDG_DATA_HOME':home/'.local/share','APPDATA':home/'AppData/Roaming','LOCALAPPDATA':home/'AppData/Local','TMPDIR':base/'tmp','TMP':base/'tmp','TEMP':base/'tmp'}.items()})
    settings = {'codex':{'CODEX_HOME':home/'.codex'}, 'claude':{'CLAUDE_CONFIG_DIR':home/'.claude'}, 'zcode':{'ZCODE_DATA_BASE_DIR':home}, 'opencode':{'OPENCODE_CONFIG':base/'private'/f'opencode.{_mode(mode)}.json','OPENCODE_CONFIG_DIR':home/'.config/opencode','OPENCODE_DISABLE_PROJECT_CONFIG':'1'}}
    env.update({k:str(v) for k,v in settings[provider].items()})
    path = _safe(base,base/'private/runtime.env.json')
    if path.exists():
        if os.name == 'posix' and path.stat().st_mode & 0o077:
            raise ProfileError('请将 Bot 的 private/runtime.env.json 权限设为 600。')
        try:
            if path.stat().st_size > 65536:
                raise ValueError
            custom = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(custom,dict) or any(k not in _ENV_KEYS or not isinstance(v,str) or '\x00' in v for k,v in custom.items()):
                raise ValueError
        except (OSError, ValueError):
            raise ProfileError('runtime.env.json 格式无效或包含非模型配置变量。') from None
        env.update(custom)
    return env


def _invoke(argv,env,cwd,stdin,timeout,cancel_event=None):
    # Drain both pipes with an output ceiling before accumulating any large model/tool output.
    try:
        p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, start_new_session=os.name=='posix', creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0) if os.name=='nt' else 0)
    except OSError as ex:
        raise ProfileError('无法启动 CLI；请检查可执行文件、权限及消息长度。') from ex
    output = bytearray()
    overflow = threading.Event()
    def read(pipe, keep):
        seen = 0
        with pipe:
            while data := pipe.read(8192):
                seen += len(data)
                if seen > _MAX_RESULT:
                    overflow.set()
                    break
                if keep:
                    output.extend(data)
    def feed():
        with p.stdin:
            with contextlib.suppress(BrokenPipeError, OSError):
                p.stdin.write(stdin.encode('utf-8'))
    threads = [threading.Thread(target=read,args=(p.stdout,True),daemon=True),threading.Thread(target=read,args=(p.stderr,False),daemon=True)]
    if stdin is not None:
        threads.append(threading.Thread(target=feed,daemon=True))
    for thread in threads:
        thread.start()
    until = time.monotonic() + timeout
    try:
        while p.poll() is None or any(t.is_alive() for t in threads):
            if cancel_event is not None and cancel_event.is_set():
                raise ProfileError('CLI 已停止。')
            if overflow.is_set() or time.monotonic() >= until:
                raise ProfileError('CLI 输出超限。' if overflow.is_set() else 'CLI 运行超时。')
            time.sleep(min(0.04,timeout))
        if overflow.is_set():
            raise ProfileError('CLI 输出超限。')
        if p.returncode:
            raise ProfileError(f'原生 CLI 失败（退出码 {p.returncode}）；请检查此 Bot 的模型凭据、工具授权及 CLI 版本。')
        return output.decode('utf-8',errors='replace')
    finally:
        if p.poll() is None or any(t.is_alive() for t in threads):
            if os.name=='posix':
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid,signal.SIGKILL)
            elif os.name=='nt' and p.poll() is None:
                taskkill = Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/taskkill.exe'
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    subprocess.run([str(taskkill),'/PID',str(p.pid),'/T','/F'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            if p.poll() is None:
                p.kill()
            p.wait()


def _reply(provider, raw):
    try:
        if provider in {'claude','zcode'}:
            res = json.loads(raw)
            if res.get('is_error') or res.get('error') or (provider=='claude' and res.get('subtype','success') != 'success'):
                raise ValueError
            answer = res['result' if provider == 'claude' else 'response']
        else:
            items = [json.loads(l) for l in raw.splitlines() if l.strip()]
            if any(e.get('type') in {'error','turn.failed'} for e in items):
                raise ValueError
            if provider=='codex':
                answers = [e['item']['text'] for e in items if e.get('type')=='item.completed' and e.get('item',{}).get('type')=='agent_message']
                answer = answers[-1] if answers else ''
            else:
                answer = '\n'.join(e['part']['text'] for e in items if e.get('type')=='text' and e.get('part',{}).get('text'))
        if isinstance(answer,str) and answer.strip():
            return answer.strip()
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    raise ProfileError(f'{provider} 没有返回可确认的最终文本；请检查 CLI 版本、模型与权限。')
