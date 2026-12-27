# Runs all the time on the server (scheduled task "BATMAN", starts at logon).
# Keeps the portal running and checks GitHub for new code every minute.
# It runs in the user's desktop session because MT5 is a desktop program.

. "$PSScriptRoot\common.ps1"
$portal = $null
$mt5Dir = $null

function Stop-Portal {
    if ($portal -and -not $portal.HasExited) { $portal.Kill(); $portal.WaitForExit() }
    # The venv python starts a second python that holds the port
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue | Where-Object Name -like 'python*' | Stop-Process -Force
    }
}

function Start-Portal($mt5) {
    $env:BATMAN_HOST = '127.0.0.1'                 # this server only: the portal can control trading
    $env:BATMAN_PORT = "$Port"
    $env:BATMAN_STORE_DIR = Join-Path $Root 'store'
    if ($mt5) { $env:BATMAN_MT5_DIR = $mt5.Dir; $env:BATMAN_MT5_DATA_DIR = $mt5.Data }
    Start-Process $Python -ArgumentList 'server.py' -WorkingDirectory "$App\portal" -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$Logs\portal.out.log" -RedirectStandardError "$Logs\portal.err.log"
}

Write-Log 'Agent started'
while ($true) {
    try {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\update.ps1" | Out-Null
        $restart = $LASTEXITCODE -eq 10

        $mt5 = Find-Mt5
        if ($mt5 -and $mt5.Dir -ne $mt5Dir) {      # MT5 was installed or changed after the portal started
            $health = Get-PortalHealth
            if (-not ($health -and $health.busy)) { $restart = $true }
        }
        if ($restart -or -not $portal -or $portal.HasExited) {
            Stop-Portal
            $portal = Start-Portal $mt5
            $mt5Dir = if ($mt5) { $mt5.Dir }
            Write-Log "Portal started (MT5: $(if ($mt5Dir) { $mt5Dir } else { 'not found yet' }))"
        }
    } catch { Write-Log "Agent error: $_" }
    Start-Sleep -Seconds 60
}
