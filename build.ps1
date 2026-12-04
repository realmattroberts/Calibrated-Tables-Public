$ErrorActionPreference = "Stop"

# Builds dist\Calibrated Tables\Calibrated Tables.exe and (re)points the desktop
# shortcut "Calibrated Tables" at the new build.
#
# Python lives in a venv outside the project tree (%USERPROFILE%\.venvs\calibrated-tables)
# so a cloud-sync client never has to sync thousands of package files. Created on first run.

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

$DistRoot = Join-Path $ProjectRoot "dist"
$AppDist = Join-Path $DistRoot "Calibrated Tables"
$WorkPath = Join-Path $ProjectRoot "build"
$Venv = Join-Path $env:USERPROFILE ".venvs\calibrated-tables"
$Py = Join-Path $Venv "Scripts\python.exe"

# Sync conflicts put an old copy back over an edited file and rename the real one
# "<name>-desktop.<ext>". Refuse to build until those copies are resolved.
$Skip = '\\(build|dist|\.git)\\'
$Conflicts = Get-ChildItem -LiteralPath $ProjectRoot -Recurse -File -Force |
    Where-Object { $_.BaseName -match '-desktop$' -and $_.FullName -notmatch $Skip }
if ($Conflicts) {
    $Conflicts | ForEach-Object { Write-Host "  $($_.FullName.Substring($ProjectRoot.Length + 1))" }
    throw "Sync-conflict copies found (listed above). Resolve them before building."
}

if (-not (Test-Path -LiteralPath $Py)) {
    Write-Host "Creating build environment in $Venv"
    python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the venv (is Python 3.13 installed?)" }
}
& $Py -m pip install --quiet --disable-pip-version-check -r requirements.txt -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# Tests first: a broken grid or RNG never gets packaged.
& $Py -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }

# Close a running copy so its files can be replaced; it's restarted (in the tray) at the end.
$Running = @(Get-Process -Name "Calibrated Tables" -ErrorAction SilentlyContinue)
$Running | Stop-Process -Force
Start-Sleep -Milliseconds 500

# A sync client can leave folders read-only; PyInstaller's clean step then fails.
foreach ($Dir in @($AppDist, (Join-Path $WorkPath "Calibrated Tables"))) {
    if (Test-Path -LiteralPath $Dir) {
        attrib -R $Dir | Out-Null
        attrib -R "$Dir\*" /S /D | Out-Null
    }
}

& $Py -m PyInstaller --noconfirm --clean --log-level WARN --workpath $WorkPath --distpath $DistRoot "Calibrated Tables.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
foreach ($Doc in @("README.md", "SECURITY_REVIEW.md", "LICENSE")) {
    Copy-Item -LiteralPath (Join-Path $ProjectRoot $Doc) -Destination $AppDist -Force
}

$Desktop = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $Desktop "Calibrated Tables.lnk"
$TargetPath = Join-Path $AppDist "Calibrated Tables.exe"
$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $TargetPath
$Shortcut.WorkingDirectory = $AppDist
$Shortcut.Description = "Table tiling and an RNG for any poker site"
$Shortcut.IconLocation = "$TargetPath,0"
$Shortcut.Save()

if ($Running.Count -gt 0) {
    Start-Process -FilePath $TargetPath -ArgumentList "--minimized" -WorkingDirectory $AppDist
}

$Verified = $Shell.CreateShortcut($ShortcutPath)
[PSCustomObject]@{
    Executable = $TargetPath
    ExecutableSHA256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $TargetPath).Hash
    ExecutableModified = (Get-Item -LiteralPath $TargetPath).LastWriteTime
    Shortcut = $ShortcutPath
    TargetVerified = ([IO.Path]::GetFullPath($Verified.TargetPath) -eq [IO.Path]::GetFullPath($TargetPath))
    Restarted = ($Running.Count -gt 0)
    GitCommit = (git -C $ProjectRoot log -1 --format="%h %s" 2>$null)
    UncommittedFiles = @(git -C $ProjectRoot status --porcelain 2>$null).Count
}
