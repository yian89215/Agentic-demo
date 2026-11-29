$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$CacheDir = Join-Path $ProjectRoot '.cache'
$LogDir = Join-Path $CacheDir 'background-web'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$uvCandidates = @(
    (Join-Path $ProjectRoot '.cache\uv-tool\bin\uv.exe'),
    (Join-Path $ProjectRoot '.uv-bootstrap\bin\uv.exe')
)
$uvCommand = Get-Command uv.exe -ErrorAction SilentlyContinue
$uvPath = if ($uvCommand) { $uvCommand.Source } else { $uvCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1 }
if (-not $uvPath) { throw 'uv.exe was not found. Install uv or run the project setup first.' }

$cloudflaredCommand = Get-Command cloudflared.exe -ErrorAction SilentlyContinue
$cloudflaredPath = if ($cloudflaredCommand) { $cloudflaredCommand.Source } else { $null }
if (-not $cloudflaredPath) { throw 'cloudflared.exe was not found. Install Cloudflare Tunnel (cloudflared), then run scripts/install-web-startup.ps1 again.' }

$appOut = Join-Path $LogDir 'web-server.out.log'
$appErr = Join-Path $LogDir 'web-server.err.log'
$tunnelOut = Join-Path $LogDir 'cloudflared.out.log'
$tunnelLog = Join-Path $LogDir 'cloudflared.err.log'
$urlFile = Join-Path $LogDir 'public-url.txt'
$app = Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $app) {
    Start-Process -FilePath $uvPath -ArgumentList @('run','--frozen','mcp-demo-web','--host','127.0.0.1','--port','8000') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $appOut -RedirectStandardError $appErr | Out-Null
}

$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    try { Invoke-WebRequest -Uri 'http://127.0.0.1:8000/' -UseBasicParsing -TimeoutSec 2 | Out-Null; $ready = $true; break } catch { Start-Sleep -Seconds 2 }
}
if (-not $ready) { throw "Essay Writer did not become ready. See $appOut and $appErr" }

$runningTunnel = Get-CimInstance Win32_Process -Filter "Name = 'cloudflared.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*tunnel*--url*127.0.0.1:8000*' } | Select-Object -First 1
if (-not $runningTunnel) {
    Remove-Item -LiteralPath $urlFile -Force -ErrorAction SilentlyContinue
    Start-Process -FilePath $cloudflaredPath -ArgumentList @('tunnel','--no-autoupdate','--url','http://127.0.0.1:8000') -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $tunnelOut -RedirectStandardError $tunnelLog | Out-Null
}

for ($i = 0; $i -lt 60; $i++) {
    if ((Test-Path -LiteralPath $tunnelLog) -or (Test-Path -LiteralPath $tunnelOut)) {
        $match = Select-String -Path $tunnelLog,$tunnelOut -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($match -and $match.Matches.Count -gt 0) {
            Set-Content -LiteralPath $urlFile -Value $match.Matches[0].Value -Encoding utf8
            break
        }
    }
    Start-Sleep -Seconds 2
}
