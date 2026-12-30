#!/usr/bin/env python3
"""
cortes.py v2 - Cortes automáticos estilo Opus Clip, 100% local e grátis.

O que faz:
  - Acha os momentos de ação pelo áudio (picos) e transcreve a fala (faster-whisper, local)
  - IA do OpenCode escolhe os melhores trechos, dá título-gancho e nota de viralidade (0-100)
  - Legendas animadas palavra por palavra (palavra atual em AMARELO com efeito "pop")
  - Zoom suave (punch-in) nos picos de ação
  - Título-gancho no topo nos primeiros segundos
  - Barra de progresso amarela embaixo
  - Formato vertical 9:16 (fundo desfocado ou tela cheia) ou horizontal 16:9

Instalação:
  pip install numpy faster-whisper
  + ffmpeg no PATH (com libass, o build padrão já tem)
  + OpenCode CLI no PATH (opencode --version)

Uso:
  python cortes.py minha_gameplay.mp4 --n 6 --vertical
  python cortes.py minha_gameplay.mp4 --vertical --layout fill --font "Impact"

A IA roda LOCAL pelo `opencode run -m opencode/big-pickle`: sem chave, sem Zen
e sem o erro 429 de modelo free em cliente externo. Variável opcional:
OPENCODE_MODEL (formato provider/model, ex.: opencode/big-pickle).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

MODEL = os.getenv("OPENCODE_MODEL", "opencode/big-pickle")
SR = 16000
YELLOW = "&H0000FFFF&"  # ASS usa BGR: amarelo puro


def run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="ignore")[-1500:])
    return r


def duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)]).stdout
    return float(out.decode().strip())


def fmt(t):
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"


# ---------- 1. picos de áudio ----------
def loud_moments(path, n, min_gap=25):
    raw = run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
               "-ar", str(SR), "-f", "s16le", "-"]).stdout
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    secs = len(audio) // SR
    if secs == 0:
        return []
    rms = np.sqrt((audio[: secs * SR].reshape(secs, SR) ** 2).mean(axis=1))
    smooth = np.convolve(rms, np.ones(3) / 3, mode="same")
    z = (smooth - smooth.mean()) / (smooth.std() + 1e-9)
    peaks = []
    for i in np.argsort(-z):
        if all(abs(int(i) - p[0]) >= min_gap for p in peaks):
            peaks.append((int(i), float(z[i])))
        if len(peaks) >= n * 3:
            break
    return sorted(peaks)


# ---------- 2. transcrição local com tempo por palavra ----------
def transcribe(path, model_size="small", lang=None):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("faster-whisper não instalado: sem legendas.")
        return [], []
    print(f"Transcrevendo localmente (modelo {model_size})...")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(path), vad_filter=True, word_timestamps=True, language=lang)
    lines, words = [], []
    for s in segments:
        if s.text.strip():
            lines.append((s.start, s.text.strip()))
        for w in (s.words or []):
            txt = w.word.strip()
            if txt:
                words.append((w.start, w.end, txt))
    return lines, words


# ---------- 3. IA do OpenCode (local, via CLI) ----------
def fix_encoding(raw: bytes) -> str:
    """Corrige UTF-8 duplamente codificado emitido pela CLI no Windows."""
    try:
        value = raw.decode("utf-8")
        try:
            return value.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def ask_llm(total, peaks, lines, n, min_len, max_len, titulo=None):
    peaks_txt = "\n".join(f"- {fmt(t)} ({t}s) intensidade {z:.1f}" for t, z in peaks)
    tr_txt = "\n".join(f"[{fmt(t)}] {txt}" for t, txt in lines)[:12000]
    prompt = f"""Você edita cortes virais de gameplay. Título do vídeo original: {titulo or '(desconhecido)'}. O vídeo tem {fmt(total)} ({int(total)}s).
Momentos de áudio mais intensos (provável ação):
{peaks_txt}

Transcrição (pode estar vazia):
{tr_txt or '(sem fala)'}

Escolha os {n} melhores cortes, cada um entre {min_len} e {max_len} segundos, sem sobreposição.
Comece alguns segundos ANTES do pico para dar contexto e termine depois da reação.
"hook" é uma frase curtíssima (até 6 palavras, em português) que prende a atenção, estilo YouTube Shorts.
"score" é a nota de potencial viral de 0 a 100.
Responda SOMENTE com JSON válido:
[{{"start": 120, "end": 155, "title": "título curto", "hook": "NÃO ACREDITO NO QUE ACONTECEU", "score": 87, "reason": "por quê"}}]"""
    exe = shutil.which("opencode")
    if not exe:
        raise RuntimeError("CLI do OpenCode não encontrada no PATH (opencode --version).")

    model = MODEL if "/" in MODEL else f"opencode/{MODEL}"
    cmd = [exe, "run", "-m", model, "--format", "json",
           "--title", "Gerador de Cortes", prompt]
    proc = subprocess.run(cmd, capture_output=True, timeout=900)
    if proc.returncode != 0:
        raise RuntimeError(fix_encoding(proc.stderr).strip()[-500:])

    parts = []
    for line in fix_encoding(proc.stdout).splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("type") == "text":
            parts.append(str(obj.get("part", {}).get("text", "")))
    text = "".join(parts)
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        raise ValueError("A IA não devolveu JSON:\n" + text[:500])
    return json.loads(m.group(0))


def fallback_clips(peaks, n, max_len):
    top = sorted(peaks, key=lambda p: -p[1])[:n]
    return [{"start": t - 12, "end": t + (max_len - 12), "title": f"momento_{fmt(t).replace(':', 'm')}",
             "hook": "OLHA ISSO", "reason": "pico de áudio"}
            for t, z in sorted(top)]


def sanitize(clips, total, min_len, max_len):
    clean, last_end = [], -1
    for c in sorted(clips, key=lambda c: float(c["start"])):
        s = max(0.0, float(c["start"]))
        e = min(total, float(c["end"]))
        if e - s < min_len:
            e = min(total, s + min_len)
        if e - s > max_len:
            e = s + max_len
        if s < last_end or e - s < 5:
            continue
        clean.append({**c, "start": s, "end": e})
        last_end = e
    return clean


# ---------- 4. legendas ASS (estilo Opus Clip) ----------
def ass_time(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def clean_word(w):
    return re.sub(r"[{}\\]", "", w).upper()


def build_ass(words, hook, W, H, font, dur, per_line=3):
    vertical = H > W
    cap_size = 96 if vertical else 62
    cap_mv = 520 if vertical else 90
    hook_size = 78 if vertical else 52
    hook_mv = 340 if vertical else 60
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Cap,{font},{cap_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{8 if vertical else 5},4,2,60,60,{cap_mv},1
Style: Hook,{font},{hook_size},&H00000000,&H00000000,&H0000D7FF,&H00000000,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,{hook_mv},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = []
    if hook:
        ev.append(f"Dialogue: 1,{ass_time(0.2)},{ass_time(min(3.5, dur))},Hook,,0,0,0,,"
                  f"{{\\fad(150,300)\\fscx70\\fscy70\\t(0,180,\\fscx100\\fscy100)}}{clean_word(hook)}")
    for i in range(0, len(words), per_line):
        chunk = words[i:i + per_line]
        for j, (ws, we, _) in enumerate(chunk):
            nxt = chunk[j + 1][0] if j + 1 < len(chunk) else (words[i + per_line][0] if i + per_line < len(words) else we)
            end = max(min(nxt, ws + 1.2), ws + 0.12)
            parts = []
            for k, (_, _, txt) in enumerate(chunk):
                if k == j:
                    parts.append(f"{{\\c{YELLOW}\\fscx80\\fscy80\\t(0,110,\\fscx118\\fscy118)}}{clean_word(txt)}{{\\r}}")
                else:
                    parts.append(clean_word(txt))
            ev.append(f"Dialogue: 0,{ass_time(ws)},{ass_time(end)},Cap,,0,0,0,,{' '.join(parts)}")
    return head + "\n".join(ev) + "\n"


# ---------- 5. corte + efeitos ----------
def zoom_expr(zooms):
    if not zooms:
        return "1"
    terms = "".join(f"+0.13*clip((t-{a:.2f})/0.15,0,1)*clip(({b:.2f}-t)/0.30,0,1)" for a, b in zooms)
    return f"(1{terms})"


def build_filter(vertical, layout, z, dur, W, H):
    zoom = f"scale=w='trunc(iw*{z}/2)*2':h='trunc(ih*{z}/2)*2':eval=frame"
    bar = f"[1:v]null[bar]"
    if vertical and layout == "blur":
        g = (f"[0:v]split[a][b];"
             f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:2,eq=brightness=-0.08[bg];"
             f"[b]scale={W}:-2,{zoom}[fg];"
             f"[bg][fg]overlay=x='(W-w)/2':y='(H-h)/2'[v0];")
    elif vertical:
        g = f"[0:v]scale=-2:{H},crop={W}:{H},{zoom},crop={W}:{H}[v0];"
    else:
        g = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
             f"{zoom},crop={W}:{H}[v0];")
    g += f"[v0][1:v]overlay=x='-w+w*t/{dur:.2f}':y='H-h':shortest=1[v1];[v1]subtitles=cap.ass[v]"
    return g


def cut(src, clip, out_dir, name, words, peaks, vertical, layout, font, captions=True):
    W, H = (1080, 1920) if vertical else (1920, 1080)
    s, e = clip["start"], clip["end"]
    dur = e - s
    cw = [(a - s, b - s, w) for a, b, w in words if a >= s and b <= e] if captions else []
    zooms = [(t - s - 0.3, t - s + 1.6) for t, _ in peaks if s + 1 < t < e - 1]
    ass = build_ass(cw, clip.get("hook"), W, H, font, dur)
    ass_name = Path(name).with_suffix(".ass").name
    # o ffmpeg roda dentro da pasta de saída e usa nome relativo (evita problemas com C:\ no filtro)
    (out_dir / "cap.ass").write_text(ass, encoding="utf-8")
    bar_h = 14 if vertical else 10
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-ss", f"{s:.2f}", "-to", f"{e:.2f}", "-i", str(Path(src).resolve()),
           "-f", "lavfi", "-i", f"color=c=0xFFD400:s={W}x{bar_h}:r=30:d={dur:.2f}",
           "-filter_complex", build_filter(vertical, layout, zoom_expr(zooms), dur, W, H),
           "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-r", "30", "-movflags", "+faststart", str((out_dir / name).resolve())]
    run(cmd, cwd=out_dir)
    (out_dir / "cap.ass").unlink(missing_ok=True)


def slug(s):
    return re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()[:40] or "corte"


def baixar_youtube(url, dest="downloads", altura=720, log=print, prog=lambda p: None):
    """Baixa o vídeo do YouTube com yt-dlp (local, grátis). Reaproveita se já foi baixado."""
    try:
        import yt_dlp
    except ImportError:
        raise RuntimeError("yt-dlp não instalado. Rode: pip install -U yt-dlp")
    d = Path(dest)
    d.mkdir(exist_ok=True)

    def hook(h):
        if h.get("status") == "downloading":
            tot = h.get("total_bytes") or h.get("total_bytes_estimate") or 0
            if tot:
                prog(int(10 * h["downloaded_bytes"] / tot))

    opts = {"format": f"bv*[height<={altura}]+ba/b[height<={altura}]/b", "merge_output_format": "mp4",
            "outtmpl": str(d / "%(id)s.%(ext)s"), "noplaylist": True, "quiet": True,
            "no_warnings": True, "progress_hooks": [hook], "retries": 3}

    def achar(vid):
        c = [p for p in d.glob(vid + ".*") if p.suffix in (".mp4", ".mkv", ".webm")]
        return c[0] if c else None

    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=False)
        titulo = info.get("title", "vídeo")
        log(f"Vídeo: {titulo} ({fmt(info.get('duration') or 0)})")
        f = achar(info["id"])
        if f:
            log("Já baixado antes, reaproveitando o arquivo.")
            return f, titulo
        log("Baixando do YouTube...")
        y.download([url])
    f = achar(info["id"])
    if not f:
        raise RuntimeError("O download terminou, mas o arquivo não foi encontrado.")
    return f, titulo


def calc_score(c, peaks, words):
    """Nota de viralidade 0-100 = mistura de IA (se houver), intensidade de ação e densidade de fala."""
    dur = max(c["end"] - c["start"], 1)
    zs = [z for t, z in peaks if c["start"] <= t <= c["end"]]
    acao = int(100 * min(1, max(0, (max(zs) - 1) / 4))) if zs else 15
    nw = sum(1 for a, b, _ in words if a >= c["start"] and b <= c["end"])
    fala = int(min(100, nw / dur / 2.5 * 100))
    try:
        ia = int(float(c.get("score")))
    except (TypeError, ValueError):
        ia = None
    final = 0.4 * ia + 0.4 * acao + 0.2 * fala if ia is not None else 0.7 * acao + 0.3 * fala
    return {"final": int(round(final)), "ia": ia, "acao": acao, "fala": fala}


def processar(video, out="cortes_saida", n=5, min_len=20, max_len=50, vertical=True, layout="blur",
              font="Impact", captions=True, lang=None, whisper="small",
              log=print, prog=lambda p: None, altura=720, pasta_dl="downloads"):
    titulo = None
    if str(video).lower().startswith(("http://", "https://")):
        src, titulo = baixar_youtube(str(video).strip(), pasta_dl, altura, log, prog)
        prog(10)
    else:
        src = Path(str(video).strip('"'))
        if not src.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {src}")
    out_dir = Path(out)
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("*.mp4"):
        old.unlink()
    total = duration(src)
    log(f"Duração do vídeo: {fmt(total)}. Analisando o áudio...")
    prog(11)
    peaks = loud_moments(src, n)
    prog(12)
    lines, words = ([], []) if not captions else transcribe(src, whisper, lang)
    if captions and not words:
        log("Nenhuma fala detectada: os cortes terão título e zoom, mas sem legenda.")
    prog(30)
    clips = None
    try:
        model = MODEL if "/" in MODEL else f"opencode/{MODEL}"
        log(f"Pedindo sugestões ao Big Pickle ({model}, local)...")
        clips = ask_llm(total, peaks, lines, n, min_len, max_len, titulo)
    except Exception as ex:
        log(f"Falha na IA ({str(ex)[:150]}). Usando só picos de áudio.")
    if not clips:
        clips = fallback_clips(peaks, n, max_len)
    prog(40)
    clips = sanitize(clips, total, min_len, max_len)[:n]
    meta = []
    for i, c in enumerate(clips, 1):
        sc = calc_score(c, peaks, words)
        name = f"{i:02d}_nota{sc['final']}_{slug(c.get('title', 'corte'))}.mp4"
        log(f"Cortando {i}/{len(clips)}: {fmt(c['start'])} a {fmt(c['end'])} (nota {sc['final']})")
        cut(src, c, out_dir, name, words, peaks, vertical, layout, font, captions)
        meta.append({**c, "file": name, "score": sc})
        prog(40 + int(58 * i / len(clips)))
    meta.sort(key=lambda m: -m["score"]["final"])
    (out_dir / "cortes.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    prog(100)
    log(f"Pronto! {len(meta)} cortes gerados.")
    return meta


def main():
    ap = argparse.ArgumentParser(description="Cortes estilo Opus Clip (modo linha de comando; use app.py para a interface)")
    ap.add_argument("video")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--min", type=int, default=20)
    ap.add_argument("--max", type=int, default=50)
    ap.add_argument("--vertical", action="store_true")
    ap.add_argument("--layout", choices=["blur", "fill"], default="blur")
    ap.add_argument("--font", default="Impact")
    ap.add_argument("--no-captions", action="store_true")
    ap.add_argument("--lang", default=None)
    ap.add_argument("--whisper", default="small")
    ap.add_argument("--out", default="cortes_saida")
    a = ap.parse_args()
    processar(a.video, a.out, a.n, a.min, a.max, a.vertical, a.layout, a.font,
              not a.no_captions, a.lang, a.whisper)


if __name__ == "__main__":
    main()
