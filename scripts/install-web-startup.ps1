$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$cloudflared = Get-Command cloudflared.exe -ErrorAction SilentlyContinue
if (-not $cloudflared) {
    throw 'Cloudflare Tunnel (cloudflared) is not installed or not on PATH. Install it, reopen PowerShell, then run this script again.'
}
$uvCandidates = @(
    (Join-Path $ProjectRoot '.cache\uv-tool\bin\uv.exe'),
    (Join-Path $ProjectRoot '.uv-bootstrap\bin\uv.exe')
)
if (-not (Get-Command uv.exe -ErrorAction SilentlyContinue) -and -not ($uvCandidates | Where-Object { Test-Path -LiteralPath $_ })) {
    throw 'uv.exe was not found. Run the project setup first.'
}

$startup = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startup 'Essay Writer and Cloudflare Tunnel.lnk'
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $powershell
$shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $ProjectRoot 'scripts\start-web-background.ps1') + '"'
$shortcut.WorkingDirectory = $ProjectRoot
$shortcut.Description = 'Starts Essay Writer and a Cloudflare Quick Tunnel after Windows sign-in.'
$shortcut.Save()
Write-Output "Startup shortcut installed: $shortcutPath"
Write-Output 'Starting the website and tunnel now...'
& $powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ProjectRoot 'scripts\start-web-background.ps1')
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$urlFile = Join-Path $ProjectRoot '.cache\background-web\public-url.txt'
if (Test-Path -LiteralPath $urlFile) { Write-Output "Current public URL: $((Get-Content -LiteralPath $urlFile -Raw).Trim())" }
