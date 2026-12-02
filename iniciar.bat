@echo off
chcp 65001 >nul
title Studio RB
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale em python.org e tente de novo.
  pause
  exit /b 1
)

py -c "import flask, PIL, tzdata" >nul 2>nul
if errorlevel 1 (
  echo Instalando dependencias, aguarde...
  py -m pip install Flask Pillow tzdata
)

if not exist "instance\studio_rb.db" (
  echo.
  echo === Primeira vez: crie seu acesso ===
  set /p STUDIO_ADMIN_EMAIL=Seu e-mail: 
  set /p STUDIO_ADMIN_PASSWORD=Sua senha - 8 ou mais caracteres, com letras e numeros: 
)

echo.
echo Abrindo o Studio RB em http://localhost:5000
echo Mantenha esta janela aberta. Para parar, feche-a ou aperte Ctrl+C.
start "" http://localhost:5000
py run.py
pause
