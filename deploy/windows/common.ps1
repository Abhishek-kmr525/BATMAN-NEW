# Shared settings and helpers for the BATMAN Windows server scripts.
# Windows PowerShell 5.1 reads files without a BOM as ANSI, so keep these files ASCII only.

$Root       = Split-Path (Split-Path (Split-Path $PSScriptRoot))   # C:\BATMAN (the clone is C:\BATMAN\app)
$App        = Join-Path $Root 'app'
$Logs       = Join-Path $Root 'logs'
$ConfigFile = Join-Path $Root 'config.json'                        # branch to follow, written by setup.ps1
$StateFile  = Join-Path $Root 'state.json'                         # which EA source was compiled where
$BadFile    = Join-Path $Root 'bad-commit.txt'                     # last commit that failed to start
$Venv       = Join-Path $App 'portal\.venv'
$Python     = Join-Path $Venv 'Scripts\python.exe'
$Port       = 8050
$EaSource   = Join-Path $App 'mt5\Experts\BatmanGold.mq5'

function Write-Log($text) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $text"
    Write-Host $line
    $file = Join-Path $Logs 'deploy.log'
    if ((Test-Path $file) -and (Get-Item $file).Length -gt 5MB) { Move-Item $file "$file.old" -Force }
    Add-Content $file $line
}

function Read-JsonFile($path) {
    if (Test-Path $path) { Get-Content $path -Raw | ConvertFrom-Json } else { New-Object psobject }
}

# Run a program; returns its output as text and throws when it fails.
function Invoke-Tool($exe, [string[]]$arguments) {
    $ErrorActionPreference = 'Continue'                            # stderr text alone is not a failure
    $out = (& $exe @arguments 2>&1 | ForEach-Object { "$_" }) -join "`n"
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $exe -Leaf) $($arguments -join ' ') failed: $out" }
    $out
}

function Invoke-Git([string[]]$arguments) {
    $env:GIT_TERMINAL_PROMPT = '0'
    Invoke-Tool 'git' (@('-C', $App) + $arguments)
}

# The MT5 install in use: MT5 keeps one data folder per install, and origin.txt in it names the
# install folder. Both exist only after MT5 has been opened once. Newest data folder wins.
function Find-Mt5 {
    $found = foreach ($origin in Get-ChildItem "$env:APPDATA\MetaQuotes\Terminal\*\origin.txt" -ErrorAction SilentlyContinue) {
        $install = (Get-Content $origin.FullName -Raw).Trim()
        $data = $origin.Directory.FullName
        if ((Test-Path "$install\terminal64.exe") -and (Test-Path "$data\MQL5")) {
            $used = Get-ChildItem "$data\config", "$data\logs" -ErrorAction SilentlyContinue |
                Sort-Object LastWriteTime -Descending | Select-Object -First 1
            [pscustomobject]@{ Dir = $install; Data = $data; Used = $(if ($used) { $used.LastWriteTime } else { [datetime]0 }) }
        }
    }
    $found | Sort-Object Used -Descending | Select-Object -First 1
}

# Portal health: $null when it is not answering.
function Get-PortalHealth {
    try { Invoke-RestMethod "http://127.0.0.1:$Port/healthz" -TimeoutSec 5 } catch { $null }
}
