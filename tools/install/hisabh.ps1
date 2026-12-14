# hisabh on Windows: hisabh [start|stop|status|update|ai|uninstall]
param([string]$Command = 'start')
$HisabhHome = Join-Path $env:USERPROFILE '.hisabh'
$App = Join-Path $HisabhHome 'app'
$Port = if ($env:PFOS_PORT) { $env:PFOS_PORT } else { '8765' }
$Url = "http://127.0.0.1:$Port"
$Open = "http://localhost:$Port"  # fingerprint unlock (passkeys) needs a name, not a number
$Log = Join-Path $HisabhHome 'hisabh.log'
$Repo = if ($env:HISABH_REPO) { $env:HISABH_REPO } else { 'Ankur0310/hisabh' }
$Model = 'qwen2.5:7b'

function Running {
    try { Invoke-WebRequest "$Url/login" -UseBasicParsing -TimeoutSec 2 -MaximumRedirection 0 -ErrorAction Stop | Out-Null; return $true }
    catch { return [bool]($_.Exception.Response) }
}

function Start-Hisabh {
    if (Running) { Write-Host "hisabh is running at $Open"; Start-Process $Open; return }
    $exe = Join-Path $App '.venv\Scripts\pfos.exe'
    if (-not (Test-Path $exe)) { Write-Host 'hisabh is not fully installed. Run: hisabh update'; exit 1 }
    Write-Host 'Starting hisabh...'
    $p = Start-Process -FilePath $exe -WindowStyle Hidden -RedirectStandardError $Log -PassThru
    Set-Content (Join-Path $HisabhHome 'hisabh.pid') $p.Id
    for ($i = 0; $i -lt 60 -and -not (Running); $i++) { Start-Sleep -Milliseconds 500 }
    if (Running) { Write-Host "hisabh is running at $Open (only this computer can open it)."; Start-Process $Open }
    else { Write-Host "hisabh did not start. See $Log"; exit 1 }
}

function Stop-Hisabh {
    $pidFile = Join-Path $HisabhHome 'hisabh.pid'
    if (Test-Path $pidFile) { Stop-Process -Id (Get-Content $pidFile) -Force -ErrorAction SilentlyContinue; Remove-Item $pidFile }
    Get-Process pfos -ErrorAction SilentlyContinue | Stop-Process -Force
    Write-Host 'hisabh is stopped.'
}

switch ($Command) {
    { $_ -in 'start', 'open' } { Start-Hisabh }
    'stop' { Stop-Hisabh }
    'status' { if (Running) { "hisabh is running at $Open" } else { 'hisabh is not running.' } }
    'update' { $r = if ($env:HISABH_REF) { $env:HISABH_REF } else { 'beta' }; Invoke-RestMethod "https://raw.githubusercontent.com/$Repo/$r/install.ps1" | Invoke-Expression }
    'samples' {
        $dest = Join-Path ([Environment]::GetFolderPath('Desktop')) 'hisabh-samples'
        Push-Location $App; uv run --frozen --no-dev --with reportlab --quiet python tools\demo\make_statements.py $dest; Pop-Location
        "Sample statements are in $dest. README.txt there says which file goes to which account."
        Start-Process $dest
    }
    'ai' {
        if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
            Write-Host 'Install Ollama from https://ollama.com/download, open it once, then run: hisabh ai'
            Start-Process 'https://ollama.com/download'; return
        }
        Write-Host "Downloading the local AI model $Model (about 5 GB, once)..."
        ollama pull $Model
        Write-Host 'Downloading nomic-embed-text (270 MB, once): it finds payees like ones you already answered...'
        ollama pull nomic-embed-text
    }
    'uninstall' {
        if ((Read-Host 'Remove the hisabh app? Your data in hisabh-data stays. [y/N]') -notin 'y', 'yes') { 'Nothing removed.'; return }
        Stop-Hisabh | Out-Null
        Remove-Item -Recurse -Force $App -ErrorAction SilentlyContinue
        Remove-Item -Force (Join-Path $env:USERPROFILE '.local\bin\hisabh.cmd') -ErrorAction SilentlyContinue
        Remove-Item -Force (Join-Path ([Environment]::GetFolderPath('Programs')) 'hisabh.lnk') -ErrorAction SilentlyContinue
        'hisabh is removed. Your data is still in hisabh-data in your user folder.'
    }
    default { "Unknown command: $Command. Use start, stop, status, update, samples, ai or uninstall." }
}
