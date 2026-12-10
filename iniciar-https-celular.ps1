param(
    [string]$CustomIp = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   DESENHO VIVO AR - Modo HTTPS para Acesso no Celular    " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$PythonExe = Join-Path $ProjectRoot "backend\.venv\Scripts\python.exe"
$UvicornExe = Join-Path $ProjectRoot "backend\.venv\Scripts\uvicorn.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Ambiente virtual não encontrado em backend\.venv. Execute 'python -m venv backend\.venv' e instale requirements.txt primeiro."
}

# 1. Gera/atualiza certificados TLS incluindo o IP atual do computador na rede local
if ($CustomIp -ne "") {
    & $PythonExe "scripts\generate_https_certs.py" $CustomIp
} else {
    & $PythonExe "scripts\generate_https_certs.py"
}

Write-Host ""
Write-Host "[Dica Firewall Windows] Se o celular não carregar na mesma rede Wi-Fi, libere a porta TCP 5173 no PowerShell (Admin):" -ForegroundColor Yellow
Write-Host '  New-NetFirewallRule -DisplayName "Desenho Vivo AR HTTPS" -Direction Inbound -LocalPort 5173 -Protocol TCP -Action Allow' -ForegroundColor DarkYellow
Write-Host ""
Write-Host "[Dica Certificado no Celular]" -ForegroundColor Green
Write-Host "  - No Chrome Android: toque em 'Avançado' -> 'Ir para <IP> (não seguro)' para liberar câmera e AR imediatamente."
Write-Host "  - Opcional (sem aviso / instalar PWA): baixe https://<SEU-IP>:5173/desenhovivo-ca.crt e instale como Certificado CA nas configurações do celular."
Write-Host ""

# 2. Inicia o Backend FastAPI em segundo plano (acessado pelo celular via proxy HTTPS do Vite na porta 5173)
Write-Host "[1/2] Iniciando Backend FastAPI em http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $UvicornExe `
    -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory (Join-Path $ProjectRoot "backend") `
    -PassThru

try {
    for ($i = 0; $i -lt 15; $i++) {
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
            if ($resp.status -eq "healthy") { break }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    Write-Host "[2/2] Iniciando Servidor HTTPS PWA na porta 5173 (Ctrl+C para encerrar ambos)..." -ForegroundColor Cyan
    npm run dev --prefix frontend
} finally {
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "Encerrando Backend FastAPI..." -ForegroundColor Yellow
        Stop-Process -Id $BackendProc.Id -Force
    }
}
