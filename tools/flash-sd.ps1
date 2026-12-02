#requires -RunAsAdministrator
<#
.SYNOPSIS
    Graba una imagen (.img o .img.gz) en una microSD de forma segura.
.DESCRIPTION
    - Verifica SHA-256 contra sha256sum.txt si existe junto a la imagen.
    - Se niega a escribir en el disco de sistema o en discos no extraíbles.
    - Limpia la tabla de particiones y escribe descomprimiendo al vuelo.
.EXAMPLE
    .\flash-sd.ps1 -Image ..\img\rk3328-sd-debian-trixie-core-6.6-arm64-20260615.img.gz -DiskNumber 3
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Image,
    [Parameter(Mandatory)][int]$DiskNumber,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

# --- 1. Imagen -------------------------------------------------------------
if (-not (Test-Path -LiteralPath $Image)) { Fail "No existe la imagen: $Image" }
$Image = (Resolve-Path -LiteralPath $Image).Path
$imgInfo = Get-Item -LiteralPath $Image
Write-Host "Imagen : $($imgInfo.Name)  ($([math]::Round($imgInfo.Length/1MB,1)) MB)"

# --- 2. SHA-256 ------------------------------------------------------------
$manifest = Join-Path $imgInfo.DirectoryName 'sha256sum.txt'
if (Test-Path -LiteralPath $manifest) {
    $line = Get-Content -LiteralPath $manifest |
            Where-Object { $_ -match [regex]::Escape($imgInfo.Name) } | Select-Object -First 1
    if ($line) {
        $expected = ($line -split '\s+')[0].ToLower()
        Write-Host "SHA-256 esperado: $expected"
        Write-Host "Calculando SHA-256..." -NoNewline
        $actual = (Get-FileHash -LiteralPath $Image -Algorithm SHA256).Hash.ToLower()
        Write-Host " OK"
        if ($actual -ne $expected) { Fail "SHA-256 NO coincide. Archivo corrupto o manipulado." }
        Write-Host "SHA-256 correcto." -ForegroundColor Green
    } else {
        Write-Warning "El manifiesto no contiene esta imagen; se omite la verificación."
    }
} else {
    Write-Warning "No hay sha256sum.txt junto a la imagen; se omite la verificación."
}

# --- 3. Disco destino ------------------------------------------------------
$disk = Get-Disk -Number $DiskNumber -ErrorAction SilentlyContinue
if (-not $disk) { Fail "No existe el disco $DiskNumber." }
if ($disk.IsBoot -or $disk.IsSystem) { Fail "El disco $DiskNumber es el disco de sistema. Abortado." }
if ($disk.BusType -notin @('USB','SD','MMC')) {
    Fail "El disco $DiskNumber es '$($disk.BusType)'. Solo se permite USB/SD/MMC."
}
if ($disk.Size -lt 4GB) { Fail "El disco es demasiado pequeño ($([math]::Round($disk.Size/1GB,1)) GB)." }

Write-Host ""
Write-Host "DESTINO:" -ForegroundColor Yellow
Write-Host ("  Disco {0}: {1}" -f $disk.Number, $disk.FriendlyName)
Write-Host ("  Tamaño: {0:N1} GB   Bus: {1}   Estilo: {2}" -f ($disk.Size/1GB), $disk.BusType, $disk.PartitionStyle)
Get-Partition -DiskNumber $DiskNumber -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Host ("  Partición {0}: {1:N1} GB  {2}" -f $_.PartitionNumber, ($_.Size/1GB), $_.Type) }
Write-Host ""

if (-not $Force) {
    Write-Host "Se BORRARÁ TODO el contenido de ese disco." -ForegroundColor Red
    $answer = Read-Host "Escribe BORRAR para continuar"
    if ($answer -ne 'BORRAR') { Fail "Cancelado por el usuario." }
}

# --- 4. Limpiar tabla de particiones --------------------------------------
Write-Host "Limpiando tabla de particiones..." -ForegroundColor Cyan
$dp = "select disk $DiskNumber`r`nclean`r`nrescan"
$dp | diskpart | Out-Null
Start-Sleep -Seconds 1

# --- 5. Escribir -----------------------------------------------------------
$target = "\\.\PhysicalDrive$DiskNumber"
Write-Host "Escribiendo en $target ..." -ForegroundColor Cyan

$dst = [System.IO.File]::Open($target, [System.IO.FileMode]::Open,
        [System.IO.FileAccess]::Write, [System.IO.FileShare]::ReadWrite)

try {
    $srcRaw = [System.IO.File]::OpenRead($Image)
    $src = if ($Image -match '\.gz$') {
        New-Object System.IO.Compression.GZipStream($srcRaw, [System.IO.Compression.CompressionMode]::Decompress)
    } else { $srcRaw }

    $buf = New-Object byte[] (4MB)
    [long]$total = 0
    [long]$lastReport = 0
    while (($n = $src.Read($buf, 0, $buf.Length)) -gt 0) {
        $dst.Write($buf, 0, $n)
        $total += $n
        if ($total - $lastReport -ge 256MB) {
            $lastReport = $total
            Write-Host ("  {0,7:N0} MB escritos" -f ($total/1MB))
        }
    }
    $dst.Flush($true)
    if ($src -ne $srcRaw) { $src.Dispose() }
    $srcRaw.Dispose()
} finally {
    $dst.Dispose()
}

# --- 6. Refrescar ----------------------------------------------------------
Write-Host "Sincronizando y refrescando discos..." -ForegroundColor Cyan
Update-Disk -Number $DiskNumber -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1
Write-Host ("LISTO: {0:N0} MB escritos. Expulsa la tarjeta de forma segura." -f ($total/1MB)) -ForegroundColor Green
