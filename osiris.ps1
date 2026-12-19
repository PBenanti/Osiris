# Avvia Osiris su Windows con Docker Desktop.
# Uso (PowerShell, dalla cartella del repository):  .\osiris.ps1
# Per fermare:                                        .\osiris.ps1 stop
param([string]$Action = "start")
$ErrorActionPreference = "Stop"
$compose = @("compose", "-f", "docker-compose.dev.yml")

if ($Action -eq "stop") { docker @compose down; exit }

if (-not (Test-Path ".env")) {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes); $auth = -join ($bytes | ForEach-Object { $_.ToString("x2") })
    $rng.GetBytes($bytes); $vault = "base64:" + [Convert]::ToBase64String($bytes)
    $rng.GetBytes($bytes); $neo = -join ($bytes[0..11] | ForEach-Object { $_.ToString("x2") })
    $lines = Get-Content ".env.example" | Where-Object { $_ -notmatch '^(AUTH_SECRET|MASTER_VAULT_KEY_V1|NEO4J_PASSWORD)=' }
    $lines += "AUTH_SECRET=$auth"
    $lines += "MASTER_VAULT_KEY_V1=$vault"
    $lines += "NEO4J_PASSWORD=$neo"
    # LF e senza BOM: il file viene letto dentro container Linux.
    [IO.File]::WriteAllText((Join-Path $PWD ".env"), (($lines -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
    Write-Host "Creato .env con segreti generati su questa macchina."
}
foreach ($f in "flowsint-api/.env", "flowsint-core/.env", "flowsint-app/.env") {
    if (-not (Test-Path $f)) { Copy-Item ".env" $f }
}

docker @compose up -d --build
Write-Host ""
Write-Host "Osiris in avvio: http://localhost:5173 (il primo avvio richiede alcuni minuti)."
