$ErrorActionPreference = "SilentlyContinue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (Test-Path -LiteralPath (Join-Path $ScriptDir "tray.py")) {
    $Root = $ScriptDir
} else {
    $Root = Split-Path -Parent $ScriptDir
}
$Tray = Join-Path $Root "tray.py"
$DataDir = Join-Path $Root "data"
$LogDir = Join-Path $DataDir "logs"
$Log = Join-Path $LogDir "supervisor.log"
$StopMarker = Join-Path $DataDir ".stop_supervisor"
$EnvFile = Join-Path $Root ".env"
$MutexName = "Local\ClaudeTelegramBotSupervisor"

function Write-SupervisorLog {
    param([string]$Message)
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    if ((Test-Path -LiteralPath $Log) -and ((Get-Item -LiteralPath $Log).Length -gt 200000)) {
        $tail = Get-Content -LiteralPath $Log -Tail 1000
        Set-Content -LiteralPath $Log -Encoding UTF8 -Value $tail
    }
    $ts = Get-Date -Format "MM-dd HH:mm:ss"
    Add-Content -LiteralPath $Log -Encoding UTF8 -Value "$ts $Message"
}

function Import-DotEnv {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        return
    }

    Get-Content -LiteralPath $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
            return
        }
        $parts = $line.Split("=", 2)
        $key = $parts[0].Trim()
        $value = $parts[1].Trim().Trim('"').Trim("'")
        if ($key -and [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($key, "Process"))) {
            [Environment]::SetEnvironmentVariable($key, $value, "Process")
        }
    }
}

function Stop-OrphanTrayProcesses {
    Get-CimInstance Win32_Process |
        Where-Object {
            $_.Name -in "python.exe", "pythonw.exe" -and
            $_.CommandLine -like "*$Tray*"
        } |
        ForEach-Object {
            Write-SupervisorLog "Stopping orphan tray.py process pid=$($_.ProcessId)"
            try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {}
        }
}

$createdNew = $false
$mutex = New-Object System.Threading.Mutex($true, $MutexName, [ref]$createdNew)
if (-not $createdNew) {
    Write-SupervisorLog "Supervisor already running; exiting duplicate launcher"
    exit 0
}

try {
    Remove-Item -LiteralPath $StopMarker -Force
    Write-SupervisorLog "Supervisor starting"
    Stop-OrphanTrayProcesses

    while ($true) {
        Import-DotEnv

        if ([string]::IsNullOrWhiteSpace($env:TELEGRAM_BOT_TOKEN)) {
            Write-SupervisorLog "TELEGRAM_BOT_TOKEN is missing; retrying in 60s"
            Start-Sleep -Seconds 60
            continue
        }

        Write-SupervisorLog "Starting tray.py"
        $proc = Start-Process `
            -FilePath "pythonw" `
            -ArgumentList "`"$Tray`"" `
            -WorkingDirectory $Root `
            -WindowStyle Hidden `
            -PassThru

        if ($null -eq $proc) {
            Write-SupervisorLog "Failed to start pythonw; retrying in 30s"
            Start-Sleep -Seconds 30
            continue
        }

        Wait-Process -Id $proc.Id

        if (Test-Path -LiteralPath $StopMarker) {
            Write-SupervisorLog "Stop marker found; supervisor exiting"
            Remove-Item -LiteralPath $StopMarker -Force
            break
        }

        Write-SupervisorLog "tray.py exited; restarting in 10s"
        Start-Sleep -Seconds 10
    }
}
finally {
    try { $mutex.ReleaseMutex() } catch {}
    $mutex.Dispose()
}
