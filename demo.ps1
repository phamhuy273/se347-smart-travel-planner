# Start (or restart) the public demo. Needs Docker Desktop, .env and .tmp/cloudflared.exe.
# shortcut: quick tunnel gets a new URL each start, so this redeploys Pages; use a named tunnel once there is a domain.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$project = 'tripplanner-se347'
function Assert-Ok($step) { if ($LASTEXITCODE -ne 0) { throw "$step failed" } }
function Wait-Until($what, [scriptblock]$test) {
  $end = (Get-Date).AddSeconds(90)
  while ((Get-Date) -lt $end) { $r = & $test; if ($r) { return $r }; Start-Sleep -Milliseconds 500 }
  throw "Timed out: $what (see .tmp/*.log)"
}

Get-Content .env | ForEach-Object {
  if ($_ -match '^\s*(\w+)\s*=(.*)$') {
    $key = $Matches[1]
    $value = $Matches[2].Trim()
    if ($value -match '^"(.*)"$' -or $value -match "^'(.*)'$") { $value = $Matches[1] }
    Set-Item "env:$key" $value
  }
}

# Reject a development database before stopping processes, migrating or seeding.
$db = [uri]$env:DATABASE_URL
if ($db.Scheme -notin 'postgresql','postgres' -or $db.Host -notin '127.0.0.1','localhost' -or $db.Port -ne 55432) {
  throw 'DATABASE_URL must point to the local demo PostgreSQL on port 55432.'
}
if (!$env:DEMO_PASSWORD) { throw 'DEMO_PASSWORD is required.' }
if ($env:AI_SERVICE_URL -ne 'http://127.0.0.1:8100') { throw 'Use the demo AI service on http://127.0.0.1:8100.' }
# Use the same-origin Pages Function, even if .env contains a local Vite URL.
$env:VITE_API_BASE_URL = '/api/v1'

# Stop only the processes a previous run started.
if (Test-Path .tmp/pids) {
  Get-Content .tmp/pids | ForEach-Object {
    $id, $name = $_ -split ' '
    Get-Process -Id $id -ErrorAction SilentlyContinue | Where-Object ProcessName -eq $name | Stop-Process -Force
  }
}

docker compose -f docker-compose.yml -f docker-compose.demo.yml --profile ai up -d --wait postgres ai-service; Assert-Ok 'docker'
Push-Location backend
npm ci --no-audit --no-fund; Assert-Ok 'backend install'
npx prisma generate; Assert-Ok 'prisma generate'
npx prisma migrate deploy; Assert-Ok 'migrate'
node prisma/seed-demo.cjs; Assert-Ok 'seed'
npm run build; Assert-Ok 'backend build'
Pop-Location

$api = Start-Process node 'dist/main' -WorkingDirectory backend -WindowStyle Hidden -PassThru -RedirectStandardOutput .tmp/api.log -RedirectStandardError .tmp/api.err.log
$tunnel = Start-Process .tmp/cloudflared.exe "tunnel --no-autoupdate --url http://127.0.0.1:$env:PORT" -WindowStyle Hidden -PassThru -RedirectStandardOutput .tmp/tunnel.out.log -RedirectStandardError .tmp/tunnel.log
"$($api.Id) node", "$($tunnel.Id) cloudflared" | Set-Content .tmp/pids

$null = Wait-Until 'API' { try { (Invoke-WebRequest "http://127.0.0.1:$env:PORT/api/v1" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { $false } }
$origin = Wait-Until 'tunnel' {
  $log = Get-Content .tmp/tunnel.log -Raw -ErrorAction SilentlyContinue
  if ($log -match 'Registered tunnel connection' -and $log -match 'https://[a-z0-9-]+\.trycloudflare\.com') { $Matches[0] }
}

# GitHub Actions deploys main; warn before overwriting it with other local code.
git fetch -q origin main
if ((git rev-parse HEAD) -ne (git rev-parse origin/main)) { Write-Warning 'Local code differs from origin/main; this deploy replaces the site until the next push to main.' }
Push-Location frontend
npm ci --no-audit --no-fund; Assert-Ok 'frontend install'
npm run build; Assert-Ok 'frontend build'
# A PowerShell 5.1 pipe can prepend a BOM, which breaks the URL; feed a plain file instead.
[IO.File]::WriteAllText("$PSScriptRoot/.tmp/origin", $origin)
cmd /c "npx --yes wrangler pages secret put API_ORIGIN --project-name $project < ..\.tmp\origin"; Assert-Ok 'secret'
npx --yes wrangler pages deploy dist --project-name $project --branch main --commit-dirty=true; Assert-Ok 'deploy'
Pop-Location
$null = Wait-Until 'public demo' { try { (Invoke-WebRequest "$env:FRONTEND_URL/api/v1" -UseBasicParsing -TimeoutSec 10).StatusCode -eq 200 } catch { $false } }
"Demo ready: $env:FRONTEND_URL"
