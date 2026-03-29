@echo off
title CONFIGURADOR LOGOS EYE
echo.
echo 🚀 CONFIGURADOR AUTOMÁTICO LOGOS EYE
echo ═══════════════════════════════════════
echo.

cd /d "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye\logos-eye"

echo 📋 Executando configurador PowerShell...
echo.

powershell -ExecutionPolicy Bypass -File "configurar_sistema.ps1"

echo.
echo Pressione qualquer tecla para fechar...
pause >nul