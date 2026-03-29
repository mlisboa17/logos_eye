@echo off
title LOGOS EYE - CONFIGURADOR
echo.
echo 🚀 CONFIGURADOR LOGOS EYE
echo =========================
echo.

cd /d "C:\Users\mlisb\OneDrive\ProjetosAntigravy\Logos_Eye\logos-eye"

echo Executando configurador...
powershell -ExecutionPolicy Bypass -File "setup_simples.ps1"

echo.
echo Pressione qualquer tecla para fechar...
pause >nul