"""Monta o gabarito navegável (index.html) a partir das partes.

Uso: python3 build.py [--publicar PASTA]
Com --publicar, grava também uma cópia pronta para Artifact em PASTA: index.html com
as fontes e imagens ao lado (o Artifact não carrega Google Fonts nem caminhos de fora).
"""

import shutil
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def ler(nome):
	return (AQUI / nome).read_text()


s = ler("shell.html")
s = s.replace("/*CSS*/", ler("base.css") + "\n" + ler("pages.css") + "\n" + ler("pages3.css"))
s = s.replace("<!--ICONS-->", ler("icons.svg"))
s = s.replace("/*JS*/", "\n".join(ler(n) for n in ("app.js", "pages1.js", "pages2.js", "pages3.js")))
(AQUI / "index.html").write_text(s)
print(len(s))

if "--publicar" in sys.argv:
	destino = Path(sys.argv[sys.argv.index("--publicar") + 1]).resolve()
	destino.mkdir(parents=True, exist_ok=True)
	pagina = (
		'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
		'<meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'
		+ s
		+ "</body></html>"
	)
	(destino / "index.html").write_text(pagina)
	for arq in AQUI.iterdir():
		if arq.suffix in {".woff2", ".webp"}:
			shutil.copy2(arq, destino / arq.name)
	print("publicável em", destino)
