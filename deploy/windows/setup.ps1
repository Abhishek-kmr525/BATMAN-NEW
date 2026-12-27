# BATMAN server setup for Windows Server / Windows 10+ (64-bit). Safe to run again.
#
# On the server, open PowerShell as Administrator and run the one-line command in deploy/windows/README.md.
# It installs Git and Python if they are missing, puts the code in C:\BATMAN\app, and creates the
# scheduled task "BATMAN" that runs the portal and follows GitHub.
# It does not install MT5, open any port, ask for a password, or turn on trading.

param([string]$Branch = 'claude/adoring-maxwell-j24gn4')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'            # downloads are many times slower with the progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Repo = 'https://github.com/Abhishek-kmr525/BATMAN-NEW.git'
$Base = 'C:\BATMAN'
$PyUrl = 'https://www.python.org/ftp/python/3.13.13/python-3.13.13-amd64.exe'
$PySha = '3c9c81d80f91c002ced86d645422d81432c68c7d9b6b0e974768ca2e449a4d00'

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

function Update-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

# A real Python 3.10+ (the "python" that Windows ships only opens the Store)
function Find-Python {
    $ErrorActionPreference = 'Continue'
    $names = @('py', 'python') + (Get-ChildItem 'C:\Program Files\Python3*\python.exe', "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue).FullName
    foreach ($name in $names | Where-Object { $_ -and (Get-Command $_ -ErrorAction SilentlyContinue) }) {
        $exe = & $name -c "import sys; print(sys.executable if sys.version_info >= (3,10) and sys.maxsize > 2**32 else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
    }
}

function Install-Download($url, $sha, $arguments) {
    $file = Join-Path $env:TEMP ([IO.Path]::GetFileName($url))
    Invoke-WebRequest $url -OutFile $file -UseBasicParsing
    if ($sha -and (Get-FileHash $file).Hash -ne $sha) { throw "Download of $url is damaged. Run the command again." }
    if ((Get-AuthenticodeSignature $file).Status -ne 'Valid') { throw "$url is not correctly signed." }
    $p = Start-Process $file -ArgumentList $arguments -Wait -PassThru
    if ($p.ExitCode -notin 0, 3010) { throw "Installing $url failed (code $($p.ExitCode))" }
    Remove-Item $file
    Update-Path
}

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')) {
    throw 'Open PowerShell with "Run as administrator" and run the command again.'
}

Step 'Git'
Update-Path
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    $release = Invoke-RestMethod 'https://api.github.com/repos/git-for-windows/git/releases/latest'
    $asset = $release.assets | Where-Object name -match '^Git-.*-64-bit\.exe$' | Select-Object -First 1
    Install-Download $asset.browser_download_url $null '/VERYSILENT /NORESTART /SUPPRESSMSGBOXES'
}
Write-Host (git --version)

Step 'Python'
$basePython = Find-Python
if (-not $basePython) {
    Install-Download $PyUrl $PySha '/quiet InstallAllUsers=1 PrependPath=1 Include_launcher=1'
    $basePython = Find-Python
    if (-not $basePython) { throw 'Python was installed but could not be found.' }
}
Write-Host $basePython

Step "Code in $Base"
# Stop an earlier copy of the agent and portal. MT5 is left alone.
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like "*$Base\app\deploy\windows\agent.ps1*" |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object ExecutablePath -like "$Base\*" |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
New-Item "$Base\logs" -ItemType Directory -Force | Out-Null
# The agent runs these files as administrator, so only administrators may change them.
icacls $Base /inheritance:r /grant '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' /Q | Out-Null
if (-not (Test-Path "$Base\app\.git")) {
    git clone --quiet --branch $Branch $Repo "$Base\app"
    if ($LASTEXITCODE -ne 0) { throw 'Could not download the code from GitHub.' }
}
@{ branch = $Branch } | ConvertTo-Json | Set-Content "$Base\config.json"
Remove-Item "$Base\bad-commit.txt", "$Base\state.json" -ErrorAction SilentlyContinue

. "$Base\app\deploy\windows\common.ps1"
if (-not (Test-Path $Python)) { Invoke-Tool $basePython @('-m', 'venv', $Venv) | Out-Null }
Invoke-Tool $Python @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', "$App\portal\requirements.txt") | Out-Null

Step 'Newest code and EA'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$App\deploy\windows\update.ps1"

Step 'Start now and at every logon'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File $App\deploy\windows\agent.ps1"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName 'BATMAN' -Force -Action $action -Settings $settings `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) `
    -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest) | Out-Null
Start-ScheduledTask -TaskName 'BATMAN'
Set-Content (Join-Path ([Environment]::GetFolderPath('Desktop')) 'BATMAN Portal.url') "[InternetShortcut]`r`nURL=http://127.0.0.1:$Port"

$health = $null
foreach ($i in 1..60) { $health = Get-PortalHealth; if ($health) { break }; Start-Sleep -Seconds 2 }
if (-not $health) { throw "The portal did not start. See $Logs\portal.err.log" }

$mt5 = Find-Mt5
$eaReady = $mt5 -and (Test-Path "$($mt5.Data)\MQL5\Experts\BatmanGold.ex5")
Write-Host "`nBATMAN SETUP DONE" -ForegroundColor Green
Write-Host "Portal : http://127.0.0.1:$Port (icon 'BATMAN Portal' on the desktop)"
Write-Host "MT5    : $(if ($mt5) { $mt5.Dir } else { 'not found yet. Install it and open it once; no need to run this again' })"
Write-Host "EA     : $(if ($eaReady) { 'BatmanGold is ready in MT5 (not running, Algo Trading was not touched)' } else { 'will be added to MT5 by itself within a minute or two after MT5 is opened' })"
Write-Host "GitHub : new code on '$Branch' is installed by itself every minute"
