# Windows smoke test for QDMAgent.exe + QDM.exe (run in CI after the build).
# Agent alone -> download arrives -> QDM starts, downloads, closes itself -> agent stays small.
$ErrorActionPreference = "Stop"
$dist = Resolve-Path "dist\QDM"
$data = Join-Path $env:RUNNER_TEMP "qdm-data"
$dl = Join-Path $env:RUNNER_TEMP "qdm-dl"
$www = Join-Path $env:RUNNER_TEMP "qdm-www"
New-Item -ItemType Directory -Force $data, $dl, $www | Out-Null
@{ show_info_dialog = $false; show_progress_dialog = $false; done_notice = "corner"; download_dir = "$dl";
   category_subfolders = $false; check_app_updates = $false; auto_update_ytdlp = $false; start_with_windows = $false } |
  ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $data "settings.json")
$env:FASTDM_DATA_DIR = $data
$env:QDM_IDLE_EXIT = "10"
$fail = $false
function Check($ok, $msg) { if ($ok) { Write-Host "PASS: $msg" } else { Write-Host "FAIL: $msg"; $script:fail = $true } }
function MB($p) { "{0:N1} MB working set, {1:N1} MB private" -f ($p.WorkingSet64 / 1MB), ($p.PrivateMemorySize64 / 1MB) }

# a file to download
$bytes = New-Object byte[] (3MB + 17); (New-Object Random 7).NextBytes($bytes)
[IO.File]::WriteAllBytes((Join-Path $www "test.bin"), $bytes)
$web = Start-Process python -ArgumentList "-m", "http.server", "8765", "--bind", "127.0.0.1", "--directory", "$www" -PassThru -WindowStyle Hidden

$agent = Start-Process (Join-Path $dist "QDMAgent.exe") -PassThru
Start-Sleep 3
$h = @{ Origin = "chrome-extension://abcdefghijklmnop" }
$ping = Invoke-RestMethod "http://127.0.0.1:9614/ping" -Headers $h -TimeoutSec 5
Check ($ping.agent -eq $true -and $ping.exts.Count -gt 10) "agent answers /ping on its own ($($ping.exts.Count) file types)"
Check ((Get-Process QDM -ErrorAction SilentlyContinue) -eq $null) "QDM is not running yet"
$agent.Refresh(); Write-Host "Agent memory (idle): $(MB $agent)"
Check ($agent.WorkingSet64 -lt 15MB) "agent working set under 15 MB"

try { Invoke-WebRequest "http://127.0.0.1:9614/ping" -Headers @{ Origin = "https://evil.example" } -TimeoutSec 5 | Out-Null; Check $false "web page refused" }
catch { Check ($_.Exception.Response.StatusCode.value__ -eq 403) "web page refused" }

$body = @{ url = "http://127.0.0.1:8765/test.bin"; kind = "file"; filename = "test.bin" } | ConvertTo-Json
$t = [Diagnostics.Stopwatch]::StartNew()
$r = Invoke-RestMethod "http://127.0.0.1:9614/download" -Method Post -Headers $h -ContentType "application/json" -Body $body -TimeoutSec 60
Check ($r.ok -eq $true) "download accepted; QDM started in $([int]$t.Elapsed.TotalMilliseconds) ms"

$out = Join-Path $dl "test.bin"
for ($i = 0; $i -lt 120 -and -not ((Test-Path $out) -and (Get-Item $out).Length -eq $bytes.Length); $i++) { Start-Sleep -Milliseconds 500 }
Check ((Test-Path $out) -and (Get-Item $out).Length -eq $bytes.Length) "file downloaded through the agent"
$q = Get-Process QDM -ErrorAction SilentlyContinue
if ($q) { Write-Host "QDM memory (working): $(MB $q[0])" }

for ($i = 0; $i -lt 90 -and (Get-Process QDM -ErrorAction SilentlyContinue); $i++) { Start-Sleep 1 }
Check ((Get-Process QDM -ErrorAction SilentlyContinue) -eq $null) "QDM closed itself when idle"
$agent.Refresh()
Check (-not $agent.HasExited) "agent still running"
Write-Host "Agent memory (after work): $(MB $agent)"
$ping2 = Invoke-RestMethod "http://127.0.0.1:9614/ping" -Headers $h -TimeoutSec 5
Check ($ping2.agent -eq $true -and $ping2.version) "agent answers again with QDM's settings (version $($ping2.version))"

$tok = ((Get-Content (Join-Path $data "agent.txt")) | Where-Object { $_ -like "token=*" }) -replace "token=", ""
Invoke-RestMethod "http://127.0.0.1:9614/agent/exit" -Method Post -Headers @{ "X-QDM-Token" = $tok } -Body "" -TimeoutSec 5 | Out-Null
Start-Sleep 2; $agent.Refresh()
Check $agent.HasExited "agent exits on request"

Stop-Process -Id $web.Id -ErrorAction SilentlyContinue
Get-Content (Join-Path $data "qdm.log") -ErrorAction SilentlyContinue | Select-Object -Last 15
if ($fail) { exit 1 }
Write-Host "ALL OK"
