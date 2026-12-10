"""Musik latar otomatis. Bila browser menahan autoplay, mulai pada klik pertama."""
import base64
import json
from pathlib import Path

import streamlit.components.v1 as components

MUSIK = Path(__file__).resolve().parents[1] / "assets" / "musik.mp3"

JS = """
(() => {
  const a = new Audio(SRC); a.loop = true; a.volume = 0.5;
  const b = document.createElement('button'); b.id = 'tombol-musik';
  b.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:999999;padding:8px 14px;' +
    'border-radius:20px;border:1px solid #999;background:#fff;color:#222;cursor:pointer';
  const label = () => b.textContent = a.paused ? '🔇 Putar musik' : '🔊 Matikan musik';
  a.onplay = a.onpause = label; label(); document.body.appendChild(b);
  const mulai = e => { if (e && e.target === b) return; a.play().then(lepas).catch(() => {}); };
  const lepas = () => ['click', 'keydown', 'touchend'].forEach(n => document.removeEventListener(n, mulai, true));
  ['click', 'keydown', 'touchend'].forEach(n => document.addEventListener(n, mulai, true));
  b.onclick = () => { lepas(); a.paused ? a.play() : a.pause(); };
  mulai();
})();
"""


def pasang_musik() -> None:
    if not MUSIK.is_file():
        return
    src = "data:audio/mpeg;base64," + base64.b64encode(MUSIK.read_bytes()).decode()
    kode = JS.replace("SRC", json.dumps(src))
    components.html(
        "<script>const d=window.parent.document;if(!d.getElementById('tombol-musik')){"
        f"const s=d.createElement('script');s.textContent={json.dumps(kode)};d.body.appendChild(s);}}</script>",
        height=0)
