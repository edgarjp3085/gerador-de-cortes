# Gerador de Cortes

Cortes automáticos estilo Opus Clip, **100% local e grátis**: acha os melhores momentos de um vídeo longo (gameplay, live, podcast) e gera clipes verticais prontos para postar, com legenda animada palavra por palavra.

## O que faz

- Detecta momentos de ação pelos picos de áudio e transcreve a fala localmente com [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- Uma IA local (via [OpenCode CLI](https://opencode.ai)) escolhe os melhores trechos, cria o título-gancho e dá nota de viralidade (0–100)
- Legendas animadas palavra por palavra (palavra atual em amarelo, efeito "pop")
- Zoom suave (punch-in) nos picos de ação, título no topo e barra de progresso
- Formato vertical 9:16 (fundo desfocado ou tela cheia) ou horizontal 16:9
- Interface web local para escolher o vídeo e acompanhar o progresso

Sem chave de API e sem nuvem: transcrição e IA rodam na sua máquina.

## Requisitos

- Python 3.10+
- [ffmpeg](https://ffmpeg.org) no PATH (build padrão, com libass)
- [OpenCode CLI](https://opencode.ai) no PATH (`opencode --version`)
- `pip install numpy faster-whisper yt-dlp`

## Como rodar

**Interface gráfica** (recomendado):

```bat
:: Windows
iniciar.bat
```

```bash
# Linux / macOS
./iniciar.sh
```

O script instala o básico e abre o app no navegador (`http://127.0.0.1:8765`).

**Linha de comando:**

```bash
python cortes.py minha_gameplay.mp4 --n 6 --vertical
python cortes.py minha_gameplay.mp4 --vertical --layout fill --font "Impact"
```

Os clipes gerados vão para a pasta `cortes_saida/`.

## Configuração

O modelo de IA fica em `config.json` (padrão: `opencode/big-pickle`) ou na variável de ambiente `OPENCODE_MODEL`, no formato `provider/model`.
