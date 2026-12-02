# Verifica todos los .img.gz de una carpeta contra sha256sum.txt
param(
    [string]$Dir = (Join-Path $PSScriptRoot '..\img')
)
$ErrorActionPreference = 'Stop'
$manifest = Join-Path $Dir 'sha256sum.txt'
if (-not (Test-Path -LiteralPath $manifest)) { throw "Falta $manifest" }

$ok = 0; $bad = 0; $missing = 0
foreach ($line in Get-Content -LiteralPath $manifest) {
    if ($line -notmatch '^([0-9a-fA-F]{64})\s+\*?(.+)$') { continue }
    $expected = $Matches[1].ToLower()
    $name = $Matches[2].Trim()
    $path = Join-Path $Dir $name
    if (-not (Test-Path -LiteralPath $path)) {
        Write-Host "FALTA   $name" -ForegroundColor Yellow; $missing++; continue
    }
    Write-Host "Hash    $name ... " -NoNewline
    $actual = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower()
    if ($actual -eq $expected) { Write-Host "OK" -ForegroundColor Green; $ok++ }
    else { Write-Host "MAL" -ForegroundColor Red; $bad++ }
}
Write-Host ""
Write-Host "Resultado: $ok OK, $bad corruptos, $missing ausentes"
if ($bad -gt 0) { exit 1 }
