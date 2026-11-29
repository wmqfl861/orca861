param([Parameter(Mandatory)][string]$Setup)

$ErrorActionPreference = 'Stop'
$setupPath = (Resolve-Path -LiteralPath $Setup).Path
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Orca861DesktopV1'
$desktopLink = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Orca861.lnk'
$menuLink = Join-Path ([Environment]::GetFolderPath('Programs')) 'Orca861.lnk'
foreach ($existing in @($key, $desktopLink, $menuLink)) {
    if (Test-Path -LiteralPath $existing) { throw "Use a clean Windows test account. Found $existing" }
}
$shell = New-Object -ComObject WScript.Shell
$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ('orca861-install-' + [guid]::NewGuid().ToString('N'))
$first = Join-Path $tempRoot '中文 路径\Orca861'
$second = Join-Path $tempRoot '移动 位置\Orca861'

function Run-Installer([string]$File, [string]$Arguments) {
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "$File exited with $($process.ExitCode)" }
}

function Check-Installation([string]$Directory) {
    $exe = Join-Path $Directory 'Orca.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Missing $exe" }
    if ((Get-ItemPropertyValue -LiteralPath $key -Name InstallLocation) -ne $Directory) {
        throw "Unexpected registered install location for $Directory"
    }
    foreach ($path in @($desktopLink, $menuLink)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $path" }
        $link = $shell.CreateShortcut($path)
        $actualTarget = if ($link.TargetPath) { [IO.Path]::GetFullPath($link.TargetPath).TrimEnd('\') } else { '' }
        $expectedTarget = [IO.Path]::GetFullPath($exe).TrimEnd('\')
        $actualWorking = if ($link.WorkingDirectory) { [IO.Path]::GetFullPath($link.WorkingDirectory).TrimEnd('\') } else { '' }
        $expectedWorking = [IO.Path]::GetFullPath($Directory).TrimEnd('\')
        $iconPattern = '^"?' + [regex]::Escape($expectedTarget) + '"?,\s*0
    }
}

# NSIS treats the entire remainder after /D= as a single path, including spaces.
Run-Installer $setupPath "/S /D=$first"
Check-Installation $first
$keep = Join-Path $first '用户文件.txt'
[IO.File]::WriteAllText($keep, 'keep')
Remove-Item -LiteralPath $desktopLink
Run-Installer $setupPath '/S'
Check-Installation $first

Run-Installer $setupPath "/S /D=$second"
Check-Installation $second
if ((Test-Path -LiteralPath (Join-Path $first 'Orca.exe')) -or
    (Test-Path -LiteralPath (Join-Path $first 'Uninstall.exe')) -or
    [IO.File]::ReadAllText($keep) -ne 'keep') {
    throw 'Migration did not retire the old program while preserving the user file.'
}
Run-Installer (Join-Path $second 'Uninstall.exe') '/S'
foreach ($removed in @($desktopLink, $menuLink, $key, $second)) {
    if (Test-Path -LiteralPath $removed) { throw "Uninstall left $removed" }
}
if ([IO.File]::ReadAllText($keep) -ne 'keep') { throw 'Uninstall changed the user file.' }
Remove-Item -LiteralPath $tempRoot -Recurse
Write-Host 'Verified custom install, upgrade, relocation, desktop and Start menu shortcuts, and uninstall.'

        Write-Host "Shortcut $path target='$actualTarget' working='$actualWorking' icon='$($link.IconLocation)'"
        if ($actualTarget -ine $expectedTarget -or $actualWorking -ine $expectedWorking -or
            $link.IconLocation -notmatch $iconPattern) {
            throw "Incorrect target, working directory, or icon in $path"
        }
    }
}

# NSIS treats the entire remainder after /D= as a single path, including spaces.
Run-Installer $setupPath "/S /D=$first"
Check-Installation $first
$keep = Join-Path $first '用户文件.txt'
[IO.File]::WriteAllText($keep, 'keep')
Remove-Item -LiteralPath $desktopLink
Run-Installer $setupPath '/S'
Check-Installation $first

Run-Installer $setupPath "/S /D=$second"
Check-Installation $second
if ((Test-Path -LiteralPath (Join-Path $first 'Orca.exe')) -or
    (Test-Path -LiteralPath (Join-Path $first 'Uninstall.exe')) -or
    [IO.File]::ReadAllText($keep) -ne 'keep') {
    throw 'Migration did not retire the old program while preserving the user file.'
}
Run-Installer (Join-Path $second 'Uninstall.exe') '/S'
foreach ($removed in @($desktopLink, $menuLink, $key, $second)) {
    if (Test-Path -LiteralPath $removed) { throw "Uninstall left $removed" }
}
if ([IO.File]::ReadAllText($keep) -ne 'keep') { throw 'Uninstall changed the user file.' }
Remove-Item -LiteralPath $tempRoot -Recurse
Write-Host 'Verified custom install, upgrade, relocation, desktop and Start menu shortcuts, and uninstall.'
