"""Generate the per-user Orca861 NSIS installer from a staged desktop distribution."""
import json
import sys
from pathlib import Path

stage, output, script, icon = (Path(arg).resolve() for arg in sys.argv[1:])
repo_root = Path(__file__).resolve().parents[4]
package_version = json.loads((repo_root / 'package.json').read_text(encoding='utf-8'))['version']
if not (stage / 'Orca.exe').is_file() or not (stage / 'resources/app.asar').is_file():
    raise SystemExit('Missing full Windows desktop payload.')


def escape(value):
    return str(value).replace('$', '$$').replace('"', '$\\"')


registry_key = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\Orca861DesktopV1'
stage_glob = escape(str(stage / '*.*'))
lines = [
    # The Chocolatey NSIS distribution ships the standard x86 Unicode stub. The payload remains a 64-bit app; .onInit rejects non-x64 Windows.
    'Target x86-unicode', 'Unicode true', 'Name "Orca861"', 'RequestExecutionLevel user',
    'SetCompressor zlib', 'ShowInstDetails show', 'ShowUninstDetails show',
    r'InstallDir "$LOCALAPPDATA\Programs\Orca861"',
    f'OutFile "{escape(output)}"', f'Icon "{escape(icon)}"',
    '!include MUI2.nsh', '!include x64.nsh', '!include StrFunc.nsh', '${StrStr}',
    '!insertmacro MUI_PAGE_WELCOME',
    '!insertmacro MUI_PAGE_DIRECTORY',
    '!insertmacro MUI_PAGE_INSTFILES', '!insertmacro MUI_PAGE_FINISH',
    '!insertmacro MUI_UNPAGE_CONFIRM', '!insertmacro MUI_UNPAGE_INSTFILES',
    '!insertmacro MUI_LANGUAGE "SimpChinese"', '!insertmacro MUI_LANGUAGE "English"',
    'Var PreviousDir',
    'LangString MoveFailed ${LANG_SIMPCHINESE} "无法移除旧版程序文件。请退出正在运行的 Orca861 后重试。"',
    'LangString MoveFailed ${LANG_ENGLISH} "Close any running Orca861 windows and retry removing the previous installation."',
    'LangString ShortcutFailed ${LANG_SIMPCHINESE} "无法在当前用户的桌面创建 Orca861 快捷方式。请检查桌面目录是否可写，然后重试。"',
    'LangString ShortcutFailed ${LANG_ENGLISH} "The desktop shortcut could not be created. Check that your desktop folder is writable and retry."',
    'Function .onInit',
    '  ${IfNot} ${RunningX64}', '    MessageBox MB_ICONSTOP "Orca861 requires 64-bit Windows."',
    '    Abort', '  ${EndIf}',
    '  SetRegView 64',
    '  SetShellVarContext current',
    f'  ReadRegStr $PreviousDir HKCU "{registry_key}" "InstallLocation"',
    "  System::Call 'kernel32::GetCommandLine() t.r0'",
    '  ${StrStr} $1 $0 "/D="',
    '  StrCmp $1 "" 0 init_done',
    '  StrCmp $PreviousDir "" init_done',
    '  StrCpy $INSTDIR $PreviousDir',
    'init_done:',
    'FunctionEnd',
    'Function un.onInit',
    '  SetRegView 64',
    '  SetShellVarContext current',
    'FunctionEnd',
]

# Read the active directory before changing the uninstall entry. The previous
# release removes its own recorded files and leaves additional user files alone.
lines += [
    'Function RemovePrevious',
    '  SetOutPath "$TEMP"',
    'try_old:',
    '  ClearErrors',
    r"""  ExecWait '"$PreviousDir\Uninstall.exe" /S _?=$PreviousDir' $0""",
    '  IfErrors move_failed',
    '  StrCmp $0 0 move_done move_failed',
    'move_failed:',
    '  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(MoveFailed)" /SD IDCANCEL IDRETRY try_old',
    '  SetErrorLevel 1',
    '  Abort "$(MoveFailed)"',
    'move_done:',
    # An uninstaller run using _?= executes in place and cannot delete its own image.
    r'  Delete "$PreviousDir\Uninstall.exe"',
    '  RMDir "$PreviousDir"',
    '  StrCpy $PreviousDir ""',
    'FunctionEnd',
    'Section "Orca861"',
    '  SetShellVarContext current',
    '  SetOutPath "$INSTDIR"',
    '  StrCmp $PreviousDir "" copy_app',
    '  GetFullPathName $PreviousDir "$PreviousDir"',
    '  GetFullPathName $1 "$INSTDIR"',
    '  StrCmp $PreviousDir $1 no_move',
    r'  IfFileExists "$PreviousDir\Orca.exe" 0 no_move',
    r'  IfFileExists "$PreviousDir\resources\app.asar" 0 no_move',
    r'  IfFileExists "$PreviousDir\Uninstall.exe" 0 no_move',
    # If the two directories overlap, retire the old manifest before writing
    # the new one. For separate locations, copy the new payload first.
    r'  StrCpy $2 "$PreviousDir\"',
    r'  StrCpy $3 "$1\"',
    '  StrLen $4 $2', '  StrCpy $5 $3 $4', '  StrCmp $5 $2 move_first',
    '  StrLen $4 $3', '  StrCpy $5 $2 $4', '  StrCmp $5 $3 move_first copy_app',
    'move_first:',
    '  Call RemovePrevious',
    '  Goto copy_app',
    'no_move:',
    '  StrCpy $PreviousDir ""',
    'copy_app:',
    '  SetOutPath "$INSTDIR"', '  SetOverwrite on',
    f'  File /r "{stage_glob}"',
    r'  WriteUninstaller "$INSTDIR\Uninstall.exe"',
    '  StrCmp $PreviousDir "" register_app',
    '  Call RemovePrevious',
    'register_app:',
    # CreateShortCut uses $OUTDIR as its working directory. File /r and the
    # previous uninstaller can both change it.
    '  SetOutPath "$INSTDIR"',
]
for key, value in {
    'DisplayName': 'Orca861 Desktop', 'DisplayVersion': package_version,
    'InstallLocation': '$INSTDIR', 'DisplayIcon': r'$INSTDIR\Orca.exe',
    'UninstallString': r'$\"$INSTDIR\Uninstall.exe$\"', 'Publisher': 'Orca861'
}.items():
    lines.append(f'  WriteRegStr HKCU "{registry_key}" "{key}" "{value}"')
lines += [
    '  SetOutPath "$INSTDIR"',
    r'  CreateShortCut "$SMPROGRAMS\Orca861.lnk" "$INSTDIR\Orca.exe" "" "$INSTDIR\Orca.exe" 0',
    'desktop_shortcut:',
    '  ClearErrors',
    '  SetOutPath "$INSTDIR"',
    r'  CreateShortCut "$DESKTOP\Orca861.lnk" "$INSTDIR\Orca.exe" "" "$INSTDIR\Orca.exe" 0',
    '  IfErrors 0 install_done',
    '  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(ShortcutFailed)" /SD IDCANCEL IDRETRY desktop_shortcut',
    '  SetErrorLevel 1',
    '  Abort "$(ShortcutFailed)"',
    'install_done:',
    'SectionEnd',
    'Section "Uninstall"',
    '  SetShellVarContext current',
]
# Delete the installed manifest only. A user can keep extra files inside the app directory.
for entry in sorted(stage.rglob('*'), key=lambda p: (-len(p.parts), p.as_posix())):
    relative = escape(str(entry.relative_to(stage)).replace('/', '\\'))
    command = 'RMDir' if entry.is_dir() else 'Delete'
    lines.append(f'  {command} "$INSTDIR\\{relative}"')
lines += [
    f'  ReadRegStr $0 HKCU "{registry_key}" "InstallLocation"',
    '  StrCmp $0 "" remove_own_files',
    '  GetFullPathName $0 "$0"', '  GetFullPathName $1 "$INSTDIR"',
    '  StrCmp $0 $1 0 remove_own_files',
    r'  Delete "$DESKTOP\Orca861.lnk"', r'  Delete "$SMPROGRAMS\Orca861.lnk"',
    f'  DeleteRegKey HKCU "{registry_key}"',
    'remove_own_files:',
    r'  Delete "$INSTDIR\Uninstall.exe"', '  RMDir "$INSTDIR"', 'SectionEnd',
]
script.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
