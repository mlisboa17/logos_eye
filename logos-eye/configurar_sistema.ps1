#!/usr/bin/env powershell
# SCRIPT AUTOMATIZADO - CONFIGURAÇÃO LOGOS EYE
# Executa todos os passos automaticamente

Write-Host "🚀 CONFIGURADOR AUTOMÁTICO LOGOS EYE" -ForegroundColor Green
Write-Host "═══════════════════════════════════════" -ForegroundColor Green

# Função para mostrar status
function Show-Status {
    param($Message, $Color = "Yellow")
    Write-Host "📋 $Message" -ForegroundColor $Color
}

# Função para aguardar confirmação
function Wait-Confirmation {
    param($Message)
    Write-Host ""
    Write-Host "⏳ $Message" -ForegroundColor Yellow
    Write-Host "   Pressione ENTER quando terminar..." -ForegroundColor Cyan
    Read-Host
}

# Passo 1: Verificar ambiente
Show-Status "ETAPA 1: Verificando ambiente Python..."

try {
    & "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye\.venv\Scripts\Activate.ps1"
    Set-Location "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye\logos-eye"
    Write-Host "✅ Ambiente Python ativado" -ForegroundColor Green
} catch {
    Write-Host "❌ Erro ao ativar ambiente Python" -ForegroundColor Red
    exit 1
}

# Passo 2: Mostrar SQL para copiar
Show-Status "ETAPA 2: Preparando SQL para Supabase..."

Write-Host ""
Write-Host "📄 COPIE O SQL ABAIXO:" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════" -ForegroundColor Cyan

Get-Content "SQL_COMPLETO_SUPABASE.sql"

Write-Host ""
Write-Host "═══════════════════════════════════════" -ForegroundColor Cyan
Write-Host "👆 COPIE TODO O CÓDIGO ACIMA 👆" -ForegroundColor Yellow

# Aguardar configuração do banco
Wait-Confirmation "Agora vá no Supabase, cole o SQL e execute. Volte aqui quando terminar."

# Passo 3: Verificar configuração
Show-Status "ETAPA 3: Verificando configuração do banco..."

Write-Host ""
Write-Host "🔍 Executando verificação..." -ForegroundColor Yellow

try {
    python examples/dashboard_confirmacao.py
    Write-Host ""
    Write-Host "✅ Verificação concluída!" -ForegroundColor Green
} catch {
    Write-Host "❌ Erro na verificação. Certifique-se de que o SQL foi executado." -ForegroundColor Red
    Wait-Confirmation "Corrija o problema e pressione ENTER para continuar..."
}

# Passo 4: Testar sistema
Show-Status "ETAPA 4: Testando sistema de confirmação..."

try {
    python examples/teste_confirmation_system.py
    Write-Host ""
    Write-Host "✅ Testes concluídos!" -ForegroundColor Green
} catch {
    Write-Host "⚠️ Alguns testes falharam, mas continue..." -ForegroundColor Yellow
}

# Passo 5: Perguntar se quer executar o bot
Write-Host ""
Write-Host "🤖 EXECUTAR BOT DO TELEGRAM?" -ForegroundColor Cyan
Write-Host "   O bot ficará rodando para receber imagens" -ForegroundColor White
$response = Read-Host "   Executar agora? (s/n)"

if ($response -match "^[sS]") {
    Show-Status "ETAPA 5: Iniciando bot do Telegram..."
    Write-Host ""
    Write-Host "🎯 Instruções para teste:" -ForegroundColor Cyan
    Write-Host "   1. Abra o Telegram" -ForegroundColor White
    Write-Host "   2. Vá na conversa do bot Logos Eye" -ForegroundColor White  
    Write-Host "   3. Envie uma foto de cartão" -ForegroundColor White
    Write-Host "   4. O sistema vai PERGUNTAR CONFIRMAÇÃO!" -ForegroundColor Yellow
    Write-Host "   5. Use os botões ✅❌🔧 para treinar" -ForegroundColor White
    Write-Host ""
    Write-Host "🛑 Para parar o bot: Ctrl+C" -ForegroundColor Red
    Write-Host ""
    
    try {
        python main.py
    } catch {
        Write-Host "❌ Erro ao executar bot" -ForegroundColor Red
    }
} else {
    Show-Status "Bot não executado. Execute manualmente quando quiser:"
    Write-Host "   python main.py" -ForegroundColor Cyan
}

# Resumo final
Write-Host ""
Write-Host "🎉 CONFIGURAÇÃO CONCLUÍDA!" -ForegroundColor Green
Write-Host "═══════════════════════════════════════" -ForegroundColor Green
Write-Host ""
Write-Host "📋 COMANDOS ÚTEIS:" -ForegroundColor Yellow
Write-Host "   📊 Dashboard: python examples/dashboard_confirmacao.py" -ForegroundColor Cyan
Write-Host "   🧪 Testes: python examples/teste_confirmation_system.py" -ForegroundColor Cyan
Write-Host "   🤖 Bot: python main.py" -ForegroundColor Cyan
Write-Host ""
Write-Host "💡 O sistema vai aprender com cada confirmação!" -ForegroundColor Green
Write-Host "   Use sempre os botões ✅❌🔧 no Telegram" -ForegroundColor White

# Manter terminal aberto
Write-Host ""
Write-Host "Pressione ENTER para fechar..." -ForegroundColor Gray
Read-Host