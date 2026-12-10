$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   DESENHO VIVO AR - Docker Desktop + Cloudflare Tunnel   " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

Write-Host "[1/2] Verificando containers no Docker Desktop..." -ForegroundColor Cyan
docker compose up -d

$Cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
if (-not (Test-Path $Cloudflared)) {
    $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($cmd) {
        $Cloudflared = $cmd.Source
    } else {
        Write-Error "cloudflared não encontrado. Execute: winget install --id Cloudflare.cloudflared"
    }
}

Write-Host "[2/2] Abrindo tunnel HTTPS público para http://localhost:8080 ..." -ForegroundColor Cyan
Write-Host "Copie a URL https://*.trycloudflare.com exibida abaixo e abra no celular!" -ForegroundColor Green
Write-Host "Pressione Ctrl+C para encerrar o tunnel." -ForegroundColor Yellow
Write-Host ""

& $Cloudflared tunnel --url http://localhost:8080 --no-autoupdate
