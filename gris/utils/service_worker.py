# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Serve o service worker do Gris em ``/sw.js``.

Um service worker só controla páginas abaixo do caminho de onde é servido: em
``/assets/gris/js/`` ele não via nenhuma página do portal, e o push (que precisa de uma
inscrição ligada ao escopo das páginas) não funcionava. O ``StaticPage`` do Frappe não serve
``.js`` da pasta ``www``, então este renderer (hook ``page_renderer``) lê o arquivo de
``public/js`` e responde com cabeçalho de script, sem cache: o navegador confere a versão nova
a cada navegação.
"""

from __future__ import annotations

import os

import frappe
from frappe.website.page_renderers.base_renderer import BaseRenderer
from werkzeug.wrappers import Response

ROTA = "sw.js"


def _caminho_do_arquivo() -> str:
	return os.path.join(frappe.get_app_path("gris"), "public", "js", "service-worker.js")


class ServiceWorkerPage(BaseRenderer):
	def can_render(self) -> bool:
		return self.path == ROTA

	def render(self) -> Response:
		# Caminho fixo do app, sem nada vindo da requisição.
		with open(_caminho_do_arquivo(), encoding="utf-8") as arquivo:  # nosemgrep
			conteudo = arquivo.read()
		return Response(
			conteudo,
			status=200,
			headers={
				"Content-Type": "application/javascript; charset=utf-8",
				"Cache-Control": "no-cache, max-age=0",
				"Service-Worker-Allowed": "/",
				"X-Content-Type-Options": "nosniff",
			},
		)
