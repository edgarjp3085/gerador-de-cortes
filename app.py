#!/usr/bin/env python3
"""Interface gráfica do gerador de cortes. Rode com iniciar.bat (Windows) ou iniciar.sh (Linux/Mac)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cortes

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "cortes_saida"
CFG = ROOT / "config.json"
PORT = int(os.getenv("CORTES_PORT", "8765"))
JOB = {"running": False, "pct": 0, "log": [], "clips": [], "error": None}


def load_cfg():
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def apply_cfg(cfg):
    model = (cfg.get("model") or os.getenv("OPENCODE_MODEL") or "opencode/big-pickle").strip()
    cortes.MODEL = model if "/" in model else f"opencode/{model}"


def load_clips():
    try:
        return json.loads((OUT / "cortes.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def pick_file():
    code = ("import tkinter as t\nfrom tkinter import filedialog as f\nr=t.Tk();r.withdraw();r.attributes('-topmost',True)\n"
            "print(f.askopenfilename(title='Escolha o vídeo da gameplay',filetypes=[('Vídeos','*.mp4 *.mkv *.mov *.avi *.webm *.flv'),('Todos','*.*')]))")
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
        return r.stdout.strip()
    except Exception:
        return ""


def open_folder():
    OUT.mkdir(exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(str(OUT))  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(OUT)])
    else:
        subprocess.Popen(["xdg-open", str(OUT)])


def run_job(o):
    JOB.update(running=True, pct=0, log=[], clips=[], error=None)
    try:
        JOB["clips"] = cortes.processar(
            o["video"], str(OUT), int(o["n"]), int(o["min"]), int(o["max"]),
            o["formato"] != "horizontal", "fill" if o["formato"] == "vertical_cheio" else "blur",
            o.get("font") or "Impact", bool(o["legendas"]), o.get("lang") or None, o.get("whisper", "small"),
            log=lambda m: JOB["log"].append(m), prog=lambda p: JOB.update(pct=p),
            altura=int(o.get("altura") or 720), pasta_dl=str(ROOT / "downloads"))
    except Exception as ex:
        JOB["error"] = str(ex)[-600:]
        JOB["log"].append("Erro: " + str(ex)[-300:])
    JOB["running"] = False


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/":
            b = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif self.path == "/api/status":
            cfg = load_cfg()
            self.send_json({**JOB, "ffmpeg": bool(shutil.which("ffmpeg")),
                            "whisper": importlib.util.find_spec("faster_whisper") is not None,
                            "opencode": bool(shutil.which("opencode")), "model": cortes.MODEL,
                            "clips": JOB["clips"] or (load_clips() if not JOB["running"] else [])})
        elif self.path.startswith("/files/"):
            f = OUT / Path(self.path[7:].split("?")[0]).name
            if not f.exists():
                return self.send_error(404)
            size, start, end, code = f.stat().st_size, 0, f.stat().st_size - 1, 200
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                start = int(a or 0)
                end = int(b) if b else end
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with open(f, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        break
                    left -= len(chunk)
        else:
            self.send_error(404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        o = json.loads(body or b"{}")
        if self.path == "/api/pick":
            self.send_json({"path": pick_file()})
        elif self.path == "/api/config":
            cfg = load_cfg()
            model = (o.get("model") or "").strip() or "opencode/big-pickle"
            cfg["model"] = model if "/" in model else f"opencode/{model}"
            CFG.write_text(json.dumps(cfg), encoding="utf-8")
            apply_cfg(cfg)
            self.send_json({"ok": True})
        elif self.path == "/api/start":
            if JOB["running"]:
                return self.send_json({"error": "Já existe uma geração em andamento."}, 400)
            v = (o.get("video") or "").strip().strip('"')
            o["video"] = v
            if not (v.lower().startswith(("http://", "https://")) or (v and Path(v).exists())):
                return self.send_json({"error": "Cole o link do YouTube (ou escolha um arquivo) primeiro."}, 400)
            threading.Thread(target=run_job, args=(o,), daemon=True).start()
            self.send_json({"ok": True})
        elif self.path == "/api/open":
            open_folder()
            self.send_json({"ok": True})
        elif self.path == "/api/delete":
            (OUT / Path(o.get("file", "")).name).unlink(missing_ok=True)
            JOB["clips"] = [c for c in (JOB["clips"] or load_clips()) if c["file"] != o.get("file")]
            (OUT / "cortes.json").write_text(json.dumps(JOB["clips"], ensure_ascii=False, indent=2), encoding="utf-8")
            self.send_json({"ok": True})
        else:
            self.send_error(404)


PAGE = r"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gerador de Cortes</title><style>
:root{--bg:#0f1115;--card:#1a1d24;--line:#2a2f3a;--tx:#f2f3f5;--mut:#9aa1ad;--y:#FFD400}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px system-ui,Segoe UI,Arial}
main{max-width:1080px;margin:0 auto;padding:24px 16px 60px}h1{margin:0 0 4px;font-size:26px}h1 span{color:var(--y)}
.sub{color:var(--mut);margin-bottom:20px}.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}
h2{margin:0 0 12px;font-size:16px}h2 b{background:var(--y);color:#000;border-radius:50%;display:inline-block;width:22px;height:22px;text-align:center;line-height:22px;font-size:13px;margin-right:8px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:end}.f{display:flex;flex-direction:column;gap:5px;flex:1;min-width:140px}
label{color:var(--mut);font-size:12.5px}input,select{background:#12141a;border:1px solid var(--line);color:var(--tx);padding:10px;border-radius:9px;font:inherit;width:100%}
button{background:#2a2f3a;color:var(--tx);border:0;padding:10px 16px;border-radius:9px;font:inherit;cursor:pointer}button:hover{filter:brightness(1.2)}
.go{background:var(--y);color:#000;font-weight:700;font-size:17px;padding:14px 26px;width:100%}.go:disabled{opacity:.5;cursor:wait}
.chk{display:flex;gap:8px;align-items:center;padding-bottom:10px;white-space:nowrap}.chk input{width:auto}
.bar{height:12px;background:#12141a;border-radius:8px;overflow:hidden;margin:10px 0}.bar i{display:block;height:100%;width:0;background:var(--y);transition:width .4s}
#log{color:var(--mut);font-size:13px;max-height:110px;overflow:auto;white-space:pre-wrap}.warn{background:#4a2a12;border:1px solid #a85a1f;padding:10px;border-radius:9px;margin-bottom:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}.clip{background:#12141a;border:1px solid var(--line);border-radius:12px;overflow:hidden}
video{width:100%;max-height:430px;background:#000;display:block}.cb{padding:12px}.t{font-weight:600;margin:2px 0 8px}.sc{display:flex;gap:12px;align-items:center}
.ring{width:62px;height:62px;border-radius:50%;display:grid;place-items:center;font-weight:800;font-size:21px;color:#000;flex:none}
.mini{flex:1;font-size:11.5px;color:var(--mut)}.mini div{display:flex;align-items:center;gap:6px;margin:2px 0}.mini u{flex:1;height:5px;background:#252a35;border-radius:3px;overflow:hidden;text-decoration:none}.mini u i{display:block;height:100%;background:#7a8499}
.acts{display:flex;gap:8px;margin-top:10px}.acts a,.acts button{flex:1;text-align:center;font-size:13px;padding:8px;border-radius:8px;background:#2a2f3a;color:var(--tx);text-decoration:none}.acts .d{background:#3a1f22}
details summary{cursor:pointer;color:var(--mut)}.hide{display:none}
</style></head><body><main>
<h1>Gerador de <span>Cortes</span></h1><div class="sub">Escolha o vídeo, clique em gerar. Tudo roda no seu computador.</div>
<div id="warn" class="warn hide">⚠ O <b>ffmpeg</b> não foi encontrado. Instale em ffmpeg.org e reinicie o app.</div>

<div id="warn2" class="warn hide">ℹ As <b>legendas automáticas</b> não estão instaladas (faster-whisper). Os cortes saem com título, zoom e barra, mas sem legenda. Feche e abra o iniciar de novo para tentar instalar.</div>

<div id="warn3" class="warn hide">ℹ A <b>CLI do OpenCode</b> não foi encontrada. A IA local não vai funcionar; os cortes serão escolhidos só pelo áudio. Instale com <code>npm i -g opencode-ai</code> e reabra o app.</div>

<div class="card"><h2><b>1</b>Link do vídeo no YouTube</h2><div class="row"><div class="f" style="flex:3"><input id="video" placeholder="Cole aqui o link, ex: https://www.youtube.com/watch?v=..."></div>
<button onclick="pick()">📁 Usar arquivo local</button></div><div class="sub" style="margin:10px 0 0;font-size:12.5px">Use vídeos do seu canal ou com permissão do autor. O download roda no seu computador.</div></div>

<div class="card"><h2><b>2</b>Opções</h2><div class="row">
<div class="f"><label>Quantidade de cortes</label><input id="n" type="number" value="5" min="1" max="20"></div>
<div class="f"><label>Duração mínima (s)</label><input id="min" type="number" value="20"></div>
<div class="f"><label>Duração máxima (s)</label><input id="max" type="number" value="50"></div>
<div class="f"><label>Qualidade do download</label><select id="altura"><option value="480">480p (mais rápido)</option><option value="720" selected>720p</option><option value="1080">1080p (melhor)</option></select></div>
<div class="f"><label>Formato</label><select id="formato"><option value="vertical_blur">Vertical 9:16 (fundo desfocado)</option><option value="vertical_cheio">Vertical 9:16 (tela cheia)</option><option value="horizontal">Horizontal 16:9</option></select></div></div>
<div class="row" style="margin-top:10px"><div class="chk"><input id="legendas" type="checkbox" checked><label style="font-size:14px;color:var(--tx)" for="legendas">Legendas amarelas animadas</label></div>
<div class="f"><label>Fonte</label><select id="font"><option>Impact</option><option>Arial Black</option><option>Montserrat</option><option>Verdana</option></select></div>
<div class="f"><label>Idioma da fala</label><select id="lang"><option value="">Detectar automático</option><option value="pt">Português</option><option value="en">Inglês</option><option value="es">Espanhol</option></select></div></div></div>

<div class="card"><details id="ia"><summary>🤖 IA do OpenCode — Big Pickle local, grátis e sem chave <span id="iast"></span></summary>
<div class="row" style="margin-top:12px"><div class="f" style="flex:2"><label>Como funciona</label><input id="key" value="Roda pelo CLI do OpenCode no seu PC" disabled></div>
<div class="f"><label>Modelo</label><input id="model" value="opencode/big-pickle"></div><button onclick="saveCfg()">Salvar</button></div></details></div>

<div class="card"><button id="go" class="go" onclick="start()">✂ Gerar cortes</button>
<div id="prog" class="hide"><div class="bar"><i id="pb"></i></div><div id="log"></div></div></div>

<div class="card"><div class="row" style="justify-content:space-between;align-items:center"><h2 style="margin:0">Resultados</h2><button onclick="post('/api/open')">📂 Abrir pasta dos cortes</button></div>
<div id="res" style="margin-top:14px" class="grid"></div><div id="empty" class="sub" style="margin:10px 0 0">Nenhum corte ainda.</div></div></main>
<script>
const $=id=>document.getElementById(id);
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(r=>r.json());
async function pick(){const r=await post('/api/pick');if(r.path)$('video').value=r.path}
async function saveCfg(){await post('/api/config',{model:$('model').value});poll()}
async function start(){
  const o={video:$('video').value.trim().replace(/^"|"$/g,''),n:$('n').value,min:$('min').value,max:$('max').value,formato:$('formato').value,legendas:$('legendas').checked,font:$('font').value,lang:$('lang').value,altura:$('altura').value};
  const r=await post('/api/start',o);if(r.error)alert(r.error);else{$('prog').classList.remove('hide');poll()}}
function color(s){return s>=75?'#3ddc84':s>=50?'#FFD400':'#ff9a3c'}
function card(c){const s=c.score,f=encodeURIComponent(c.file);
  const bar=(n,v)=>v==null?'':`<div>${n}<u><i style="width:${v}%"></i></u>${v}</div>`;
  return `<div class="clip"><video src="/files/${f}" controls preload="metadata"></video><div class="cb"><div class="t">${c.hook||c.title||''}</div>
  <div class="sc"><div class="ring" style="background:${color(s.final)}">${s.final}</div><div class="mini"><b style="color:var(--tx)">Nota de viralidade</b>${bar('IA',s.ia)}${bar('Ação',s.acao)}${bar('Fala',s.fala)}</div></div>
  <div class="acts"><a href="/files/${f}" download>⬇ Baixar</a><button class="d" onclick="del('${c.file.replace(/'/g,"\\'")}')">🗑 Descartar</button></div></div></div>`}
async function del(f){await post('/api/delete',{file:f});poll()}
let last='';
async function poll(){const s=await (await fetch('/api/status')).json();
  $('warn').classList.toggle('hide',s.ffmpeg);$('warn2').classList.toggle('hide',s.whisper);$('warn3').classList.toggle('hide',s.opencode);$('iast').textContent=s.opencode?'✓ Big Pickle local':'✗ instale a CLI do OpenCode';
  if(s.running||s.log.length)$('prog').classList.remove('hide');
  $('pb').style.width=s.pct+'%';$('log').textContent=s.log.join('\n');$('log').scrollTop=1e9;
  $('go').disabled=s.running;$('go').textContent=s.running?'Gerando... '+s.pct+'%':'✂ Gerar cortes';
  const h=JSON.stringify(s.clips);if(h!==last){last=h;$('res').innerHTML=s.clips.map(card).join('');$('empty').style.display=s.clips.length?'none':'block'}
  if(s.running)setTimeout(poll,1000)}
poll();setInterval(()=>{if(!$('go').disabled)poll()},4000);
</script></body></html>"""


def main():
    apply_cfg(load_cfg())
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Gerador de Cortes rodando em {url}  (feche esta janela para encerrar)")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
