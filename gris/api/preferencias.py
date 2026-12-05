# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Preferências pessoais do portal (/preferencias).

Guarda, por usuário, os atalhos de dois lugares:

- ``inicio``: os círculos de atalho da página inicial (até oito);
- ``barra``: a barra inferior do celular, além do Início, que é fixo (até quatro).

Tudo fica em ``frappe.defaults`` do usuário, uma lista JSON de chaves de módulo
por destino. A lista salva é sempre relida contra o acesso atual: módulo que a
pessoa deixou de acessar some sem precisar regravar.
"""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _

from gris.api.portal_access import PORTAL_MODULE_ICON_MAP, build_sidebar

# Rótulo que cabe na barra inferior (11px, cinco itens em 360px de tela).
ROTULO_CURTO: dict[str, str] = {
	"meu_painel": "Meu painel",
	"recepcao": "Novos",
	"gestao_adultos": "Adultos",
	"captacao": "Captação",
	"gestao_tarefas": "Tarefas",
	"responsavel": "Responsável",
	"sugestoes": "Sugestões",
	"portal_transparencia": "Transparência",
}

DESTINOS: dict[str, frappe._dict] = {
	"inicio": frappe._dict(chave="gris_inicio_atalhos", maximo=8, padrao=None),
	# Sem escolha salva, a barra mostra o que sempre mostrou.
	"barra": frappe._dict(
		chave="gris_barra_inferior_atalhos",
		maximo=4,
		padrao=("calendario", "associados", "financeiro"),
	),
}


def modulos_acessiveis(
	user: str | None = None, sidebar_items: list[dict[str, Any]] | None = None
) -> list[frappe._dict]:
	"""Módulos de primeiro nível que a pessoa acessa, na ordem da barra lateral."""
	if sidebar_items is None:
		sidebar_items = build_sidebar(user)
	modulos = []
	for item in sidebar_items:
		path = item.get("path")
		if not path or path == "/inicio":
			continue
		chave = path.strip("/")
		filhos = item.get("children") or []
		modulos.append(
			frappe._dict(
				chave=chave,
				rotulo=item.get("label"),
				rotulo_curto=ROTULO_CURTO.get(chave) or item.get("label"),
				icone=PORTAL_MODULE_ICON_MAP.get(path, "layout-grid"),
				url=(filhos[0].get("path") if filhos else path),
			)
		)
	return modulos


def _destino(destino: str) -> frappe._dict:
	config = DESTINOS.get(destino) if isinstance(destino, str) else None
	if not config:
		frappe.throw(_("Destino de atalhos inválido."))
	return config


def _salvos(destino: str, user: str) -> list[str] | None:
	valor = frappe.defaults.get_user_default(_destino(destino).chave, user=user)
	if not valor:
		return None
	try:
		lista = json.loads(valor)
	except (TypeError, ValueError):
		return None
	if not isinstance(lista, list):
		return None
	return [c for c in lista if isinstance(c, str)]


def atalhos_escolhidos(destino: str, user: str, modulos: list[frappe._dict]) -> list[str]:
	"""Chaves fixadas no destino, já filtradas pelo acesso atual e na ordem escolhida.

	Sem escolha salva, vale o padrão do destino; lista salva vazia continua vazia.
	"""
	config = _destino(destino)
	acessiveis = [m.chave for m in modulos]
	salvos = _salvos(destino, user)
	if salvos is None:
		if config.padrao is None:
			return acessiveis[: config.maximo]
		return [c for c in config.padrao if c in acessiveis]
	return [c for c in salvos if c in acessiveis][: config.maximo]


def barra_inferior(user: str, sidebar_items: list[dict[str, Any]]) -> list[frappe._dict]:
	"""Itens da barra inferior depois do Início, para o shell do portal."""
	if not user or user == "Guest":
		return []
	modulos = modulos_acessiveis(user, sidebar_items)
	por_chave = {m.chave: m for m in modulos}
	return [por_chave[c] for c in atalhos_escolhidos("barra", user, modulos)]


@frappe.whitelist(methods=["POST"])
def salvar_atalhos(destino: str, modulos: list[str] | str) -> dict[str, Any]:
	"""Grava os atalhos fixados em um destino (``inicio`` ou ``barra``), na ordem dada."""
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw(_("Entre no portal para salvar seus atalhos."), frappe.PermissionError)
	config = _destino(destino)
	if isinstance(modulos, str):
		try:
			modulos = json.loads(modulos)
		except ValueError:
			frappe.throw(_("Lista de atalhos inválida."))
	if not isinstance(modulos, list):
		frappe.throw(_("Lista de atalhos inválida."))

	acessiveis = modulos_acessiveis(user)
	por_chave = {m.chave: m for m in acessiveis}
	escolhidos: list[str] = []
	for chave in modulos:
		if isinstance(chave, str) and chave in por_chave and chave not in escolhidos:
			escolhidos.append(chave)
	escolhidos = escolhidos[: config.maximo]
	frappe.defaults.set_user_default(config.chave, json.dumps(escolhidos), user=user)
	return {
		"ok": True,
		"destino": destino,
		"atalhos": escolhidos,
		"itens": [por_chave[c] for c in escolhidos],
	}
