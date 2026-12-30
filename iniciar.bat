@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Gerador de Cortes
set PY=python
where py >nul 2>&1 && set PY=py -3
%PY% --version || (echo Python nao encontrado. Instale em python.org e marque "Add to PATH". & pause & exit /b)
where ffmpeg >nul 2>&1 || (echo AVISO: ffmpeg nao encontrado. Instale com: winget install Gyan.FFmpeg & echo Depois feche e abra este arquivo de novo.)
where opencode >nul 2>&1 || echo AVISO: CLI do OpenCode nao encontrada. A IA local nao vai funcionar sem ela.
echo.
echo [1/3] Instalando o basico (rapido)...
%PY% -m pip install numpy
%PY% -m pip install -U yt-dlp
if errorlevel 1 (echo ERRO ao instalar o basico. Leia a mensagem acima. & pause & exit /b)
%PY% -c "import faster_whisper" >nul 2>&1
if errorlevel 1 (
  echo.
  echo [2/3] Instalando legendas automaticas ^(faster-whisper^). Na primeira vez pode levar alguns minutos. Nao feche.
  %PY% -m pip install --only-binary=:all: faster-whisper
  if errorlevel 1 echo AVISO: nao foi possivel instalar as legendas automaticas. O app abre mesmo assim, sem legendas.
)
echo.
echo [3/3] Abrindo o app no navegador. Nao feche esta janela enquanto estiver usando.
%PY% app.py
pause
