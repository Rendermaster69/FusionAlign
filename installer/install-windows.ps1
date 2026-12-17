# FusionAlign installer voor Windows: haalt de nieuwste versie van GitHub en zet hem in de AddIns-map van Fusion.
$ErrorActionPreference = 'Stop'
$repo = 'Rendermaster69/FusionAlign'
$dest = Join-Path $env:APPDATA 'Autodesk\Autodesk Fusion 360\API\AddIns\FusionAlign'
$tmp = Join-Path $env:TEMP ('FusionAlign_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Write-Host 'FusionAlign downloaden...'
    Invoke-WebRequest -Uri "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile (Join-Path $tmp 'repo.zip') -UseBasicParsing
    Expand-Archive -Path (Join-Path $tmp 'repo.zip') -DestinationPath $tmp
    $top = Get-ChildItem -Path $tmp -Directory | Select-Object -First 1
    $src = Join-Path $top.FullName 'FusionAlign'
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Copy-Item -Path (Join-Path $src '*') -Destination $dest -Recurse -Force
    Write-Host ''
    Write-Host "FusionAlign is geinstalleerd in: $dest"
    Write-Host 'Herstart Fusion. De knop "Uitlijnen" staat onder Solid > Modify.'
    Write-Host 'Zie je hem niet? Utilities > Add-ins > zoek FusionAlign > zet Run aan.'
}
finally {
    Remove-Item -Path $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
