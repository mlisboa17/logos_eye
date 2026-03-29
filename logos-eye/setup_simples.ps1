# CONFIGURADOR SIMPLES - LOGOS EYE

Write-Host "🚀 CONFIGURADOR LOGOS EYE" -ForegroundColor Green
Write-Host "=========================" -ForegroundColor Green

# Ativar ambiente
Write-Host "📋 Ativando ambiente Python..." -ForegroundColor Yellow
& "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye\.venv\Scripts\Activate.ps1"
Set-Location "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye\logos-eye"

# Mostrar SQL
Write-Host ""
Write-Host "📄 COPIE O SQL ABAIXO PARA O SUPABASE:" -ForegroundColor Cyan
Write-Host "======================================" -ForegroundColor Cyan
Write-Host ""
Get-Content "SQL_COMPLETO_SUPABASE.sql"
Write-Host ""
Write-Host "======================================" -ForegroundColor Cyan

# Aguardar
Write-Host ""
Write-Host "⏳ Cole o SQL no Supabase e execute" -ForegroundColor Yellow
Write-Host "   Pressione ENTER quando terminar..." -ForegroundColor Cyan
Read-Host

# Verificar
Write-Host "🔍 Verificando configuração..." -ForegroundColor Yellow
python examples/dashboard_confirmacao.py

# Testar
Write-Host ""
Write-Host "🧪 Testando sistema..." -ForegroundColor Yellow
python examples/teste_confirmation_system.py

# Perguntar sobre bot
Write-Host ""
Write-Host "🤖 Executar bot agora? (s/n)" -ForegroundColor Cyan
$resp = Read-Host

if ($resp -eq "s" -or $resp -eq "S") {
    Write-Host "🚀 Iniciando bot..." -ForegroundColor Green
    Write-Host "   Envie foto no Telegram para testar!" -ForegroundColor White
    Write-Host "   Ctrl+C para parar" -ForegroundColor Red
    python main.py
} else {
    Write-Host "✅ Configuração concluída!" -ForegroundColor Green
    Write-Host "   Execute: python main.py" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "Pressione ENTER para fechar..." -ForegroundColor Gray
Read-Host