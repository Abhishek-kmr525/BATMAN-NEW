# One update pass: take new commits from GitHub, check them, and compile the EA into MT5.
# Runs every minute from agent.ps1. Exit code 10 = the portal has to restart.
# It never attaches the EA to a chart and never turns Algo Trading on.

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"

# A backtest closes MT5 and reopens it afterwards. Restarting the portal halfway would leave MT5 closed.
$health = Get-PortalHealth
if ($health -and $health.busy) { exit 0 }

function Update-Code {
    $branch = (Read-JsonFile $ConfigFile).branch
    Invoke-Git @('fetch', '--quiet', 'origin', "+refs/heads/${branch}:refs/remotes/origin/$branch") | Out-Null
    $old = Invoke-Git @('rev-parse', 'HEAD')
    $new = Invoke-Git @('rev-parse', "origin/$branch")
    if ($old -eq $new) { return $false }
    if ((Test-Path $BadFile) -and (Get-Content $BadFile -Raw).Trim() -eq $new) { return $false }

    Write-Log "New code $($new.Substring(0,7)) (was $($old.Substring(0,7)))"
    Invoke-Git @('reset', '--quiet', '--hard', $new) | Out-Null
    try {
        Test-Portal
    } catch {
        Set-Content $BadFile $new
        Write-Log "New code does not start, going back to $($old.Substring(0,7)): $_"
        Invoke-Git @('reset', '--quiet', '--hard', $old) | Out-Null
        return $false
    }
    Write-Log "Code updated to $($new.Substring(0,7))"
    return $true
}

# Install the portal's packages and load it once, without serving.
function Test-Portal {
    Invoke-Tool $Python @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', "$App\portal\requirements.txt") | Out-Null
    Push-Location "$App\portal"
    try { Invoke-Tool $Python @('-c', 'import server') | Out-Null } finally { Pop-Location }
}

# Compile one .mq5 and return the log's result line. MetaEditor's exit code does not say whether it worked.
function Invoke-MetaEditor($mt5, $source) {
    $log = [IO.Path]::ChangeExtension($source, '.log')
    Remove-Item $log -ErrorAction SilentlyContinue
    $p = Start-Process "$($mt5.Dir)\MetaEditor64.exe" -PassThru -ArgumentList "/compile:`"$source`" /include:`"$($mt5.Data)\MQL5`" /log"
    if (-not $p.WaitForExit(180000)) { $p.Kill(); return 'MetaEditor did not finish in 3 minutes' }
    if (-not (Test-Path $log)) { return 'MetaEditor wrote no log' }
    $text = Get-Content $log
    Remove-Item $log
    $text | Where-Object { $_ -match ' error \d+|^Result' } | Select-Object -Last 5 | Out-String
}

function Update-Ea {
    $mt5 = Find-Mt5
    if (-not $mt5 -or -not (Test-Path "$($mt5.Data)\MQL5\Include\Trade\Trade.mqh")) { return }   # not opened yet
    $key = "$((Get-FileHash $EaSource).Hash) $($mt5.Data)"
    if ((Read-JsonFile $StateFile).ea -eq $key) { return }

    # Compile a copy first, so an EA that does not compile never touches the one in MT5.
    $build = Join-Path $Root 'build'
    New-Item $build -ItemType Directory -Force | Out-Null
    Copy-Item $EaSource $build -Force
    $result = Invoke-MetaEditor $mt5 "$build\BatmanGold.mq5"
    if ($result -match 'Result:?\s*0 errors') {
        $target = "$($mt5.Data)\MQL5\Experts\BatmanGold.mq5"
        Copy-Item $EaSource $target -Force
        $result = Invoke-MetaEditor $mt5 $target                    # compiled in place, so MT5 notices the new version
    }
    if ($result -match 'Result:?\s*0 errors') { Write-Log "BatmanGold EA compiled into $($mt5.Dir)" }
    else { Write-Log "BatmanGold EA NOT updated: $result" }
    @{ ea = $key } | ConvertTo-Json | Set-Content $StateFile        # a failed source is not retried until it changes
}

$restart = $false
try { $restart = Update-Code } catch { Write-Log "Code update failed: $_" }
try { Update-Ea } catch { Write-Log "EA update failed: $_" }
if ($restart) { exit 10 }
exit 0
