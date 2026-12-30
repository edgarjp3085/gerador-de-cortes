#!/usr/bin/env bash
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || echo "AVISO: instale o ffmpeg (sudo apt install ffmpeg / brew install ffmpeg)"
echo "[1/3] Instalando o basico..."
python3 -m pip install numpy && python3 -m pip install -U yt-dlp || { echo "ERRO ao instalar o basico"; exit 1; }
if ! python3 -c "import faster_whisper" 2>/dev/null; then
  echo "[2/3] Instalando legendas automaticas (pode levar alguns minutos)..."
  python3 -m pip install --only-binary=:all: faster-whisper || echo "AVISO: sem legendas automaticas, o app abre mesmo assim."
fi
echo "[3/3] Abrindo o app..."
python3 app.py
