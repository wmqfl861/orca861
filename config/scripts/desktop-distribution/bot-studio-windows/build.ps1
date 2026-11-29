# Run on a Windows x64 build host with the toolchains listed in README.md.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Build the full desktop application on Windows x64.' }
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
Push-Location $repo
try {
    $toolchain = & node -p "[process.platform, process.arch, process.versions.node.split('.')[0]].join('/')"
    if ($LASTEXITCODE -ne 0 -or $toolchain -ne 'win32/x64/24') { throw 'Install Node.js 24 x64 for Windows.' }
    $pnpmVersion = & pnpm --version
    $expected = (Get-Content -Raw -LiteralPath 'package.json' | ConvertFrom-Json).packageManager.Split('+')[0].Substring(5)
    if ($LASTEXITCODE -ne 0 -or $pnpmVersion -ne $expected) { throw "Install pnpm $expected, matching package.json." }
    if (-not (Test-Path 'resources/bot-studio/studio/server.py')) { throw 'The Orca861 Bot Studio feature patch must be present in this checkout.' }
    # Do not accidentally enter a release channel, import a signing artifact, or use a publication credential.
    foreach ($key in @('ORCA_WIN_HOURLY','ORCA_WIN_DAILY','ORCA_WIN_ADHOC','ORCA_WIN_UNINSTALLER_SIGNED_PATH','ORCA_WIN_UNINSTALLER_EXPORT_PATH','CSC_LINK','WIN_CSC_LINK')) {
        if ([Environment]::GetEnvironmentVariable($key)) { throw "This local Windows build expects $key to be unset." }
    }
    $priorBackground = $env:ORCA_BACKGROUND_LAUNCH
    $env:ORCA_BACKGROUND_LAUNCH = '1'
    function Checked([string]$Program, [string[]]$Arguments) {
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Program exited $LASTEXITCODE; see build output above." }
    }
    Checked 'pnpm' @('install','--frozen-lockfile')
    Checked 'pnpm' @('-C','mobile','install','--frozen-lockfile')
    Checked 'node' @('config/scripts/desktop-distribution/bot-studio-windows/prepare-runtime.mjs')
    Checked 'pnpm' @('run','build:release')
    Checked 'pnpm' @('run','ensure:electron-runtime')
    Checked 'pnpm' @('exec','electron-builder','--config','config/scripts/desktop-distribution/bot-studio-windows/desktop-builder.cjs','--win','--x64','--dir','--publish','never')

    $out = Join-Path $repo '.build/bot-studio-windows-x64'
    $app = Join-Path $out 'desktop/win-unpacked'
    $python = Join-Path $app 'resources/bot-studio/python-runtime/python.exe'
    Checked $python @('-B', (Join-Path $PSScriptRoot 'verify-packaged-studio.py'), $app)
    $setup = Join-Path $out 'Orca861-Desktop-v1-Windows-x64-Setup.exe'
    $installer = Join-Path $out 'Orca861.nsi'
    Checked $python @('-B', (Join-Path $PSScriptRoot 'installer-source.py'), $app, $setup, $installer, (Join-Path $repo 'resources/build/icon.ico'))
    $nsis = Get-Command makensis.exe -ErrorAction SilentlyContinue
    $compiler = if ($nsis) { $nsis.Source } else { Join-Path ${env:ProgramFiles(x86)} 'NSIS/makensis.exe' }
    if (-not (Test-Path -LiteralPath $compiler)) { throw 'Install NSIS 3 to build the per-user Windows installer.' }
    Checked $compiler @('/V2', $installer)
    Write-Host "Windows installer: $setup"
    $zip = Join-Path $out 'Orca861-Windows-x64.zip'
    $pending = Join-Path $out ('Orca861-Windows-x64-' + [guid]::NewGuid().ToString('N') + '.zip')
    try {
        Checked 'tar.exe' @('-a', '-cf', $pending, '-C', $app, '.')
        Move-Item -LiteralPath $pending -Destination $zip -Force
    } finally {
        if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
    }
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText("$zip.sha256", "$hash  Orca861-Windows-x64.zip`n", [Text.Encoding]::ASCII)
    Write-Host "Windows desktop archive: $zip"
    Write-Host "SHA256: $hash"
} finally {
    if (Test-Path Variable:priorBackground) { $env:ORCA_BACKGROUND_LAUNCH = $priorBackground }
    Pop-Location
}
