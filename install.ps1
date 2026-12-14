# Install hisabh on Windows with one command in PowerShell:
#
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/Ankur0310/hisabh/beta/install.ps1 | iex"
#
# It puts the app in %USERPROFILE%\.hisabh, adds a `hisabh` command and a Start menu entry, then opens it in
# your browser. Your money data lives in %USERPROFILE%\hisabh-data and never leaves this computer.
# Running the same command again updates the app and keeps your data.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Repo = if ($env:HISABH_REPO) { $env:HISABH_REPO } else { 'Ankur0310/hisabh' }
$Ref = if ($env:HISABH_REF) { $env:HISABH_REF } else { 'beta' }  # moved on purpose for a release, not main
$HisabhHome = Join-Path $env:USERPROFILE '.hisabh'
$App = Join-Path $HisabhHome 'app'
$Bin = Join-Path $env:USERPROFILE '.local\bin'
New-Item -ItemType Directory -Force -Path $HisabhHome, $Bin | Out-Null
$env:Path = "$Bin;$env:Path"

$WasRunning = $false
function Fail($why) {
    Write-Host "`nhisabh could not be installed: $why" -ForegroundColor Red
    Write-Host "Tell us what happened: https://github.com/$Repo/issues/new"
    $l = Join-Path $App 'tools\install\hisabh.ps1'
    if ($script:WasRunning -and (Test-Path $l)) {  # an update stopped it: start the old version again
        & powershell -NoProfile -ExecutionPolicy Bypass -File $l start | Out-Null
    }
    exit 1
}

Write-Host "`n1/4  Getting the Python tools" -ForegroundColor White
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    $env:UV_INSTALL_DIR = $Bin
    $env:UV_NO_MODIFY_PATH = '1'
    try { Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression } catch { Fail 'could not install uv' }
}
uv --version

# stop a running copy first, before anything changes (the browser tab stays: close it yourself)
$Launcher = Join-Path $App 'tools\install\hisabh.ps1'
if (Test-Path $Launcher) {
    try { $script:WasRunning = (Invoke-WebRequest "http://127.0.0.1:8765/login" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch {}
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Launcher stop | Out-Null
}

Write-Host "`n2/4  Downloading hisabh" -ForegroundColor White
$Tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("hisabh-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    Invoke-WebRequest "https://github.com/$Repo/archive/refs/heads/$Ref.zip" -OutFile "$Tmp\app.zip"
    Expand-Archive "$Tmp\app.zip" -DestinationPath "$Tmp\x"
} catch { Fail "could not download the app from github.com/$Repo" }
$Src = Get-ChildItem "$Tmp\x" -Directory | Select-Object -First 1

if (Test-Path "$HisabhHome\app.old") { Remove-Item -Recurse -Force "$HisabhHome\app.old" }
if (Test-Path $App) { Move-Item $App "$HisabhHome\app.old" }
Move-Item $Src.FullName $App
Remove-Item -Recurse -Force $Tmp

Write-Host "`n3/4  Installing what it needs (first time: a minute or two)" -ForegroundColor White
Push-Location $App
uv sync --frozen --no-dev --quiet
$ok = $LASTEXITCODE -eq 0
Pop-Location
if (-not $ok) {
    Remove-Item -Recurse -Force $App
    if (Test-Path "$HisabhHome\app.old") { Move-Item "$HisabhHome\app.old" $App }
    Fail "installing the app's packages failed (your previous version, if any, is back in place)"
}
if (Test-Path "$HisabhHome\app.old") { Remove-Item -Recurse -Force "$HisabhHome\app.old" }

Write-Host "`n4/4  Adding the hisabh command" -ForegroundColor White
Set-Content -Path "$Bin\hisabh.cmd" -Encoding ASCII -Value "@echo off`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"$Launcher`" %*"
$UserPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not ($UserPath -split ';' | Where-Object { $_ -eq $Bin })) {
    [Environment]::SetEnvironmentVariable('Path', "$Bin;$UserPath", 'User')
}
$Shell = New-Object -ComObject WScript.Shell
$Lnk = $Shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'hisabh.lnk'))
$Lnk.TargetPath = 'powershell.exe'
$Lnk.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Launcher`" start"
$Lnk.IconLocation = (Join-Path $App 'tools\install\hisabh.ico')
$Lnk.Description = 'hisabh: your money, on this computer'
$Lnk.Save()

Write-Host @"

hisabh is installed.
  Open it:          hisabh          (or hisabh in the Start menu)
  Stop it:          hisabh stop
  Update it:        hisabh update
  Try it with sample statements: hisabh samples
  Local AI, optional (about 5 GB): hisabh ai
Your data stays in $env:USERPROFILE\hisabh-data on this computer.

"@
& powershell -NoProfile -ExecutionPolicy Bypass -File $Launcher start
