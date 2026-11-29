"""Mural de recados gerais: página pública.

Quem não entrou no portal vê os recados "Para todos", numa página limpa (sem a barra
lateral). Quem entrou vê também os recados dos seus públicos, com a navegação do portal.
O recorte é do servidor (`gris.api.recados.mural`).
"""

import frappe
from frappe.utils import format_datetime, get_datetime

from gris.api.portal_access import enrich_context
from gris.api.portal_cache_utils import get_uel_cached
from gris.api.recados.constantes import ROTA_GESTAO, ROTA_MURAL
from gris.api.recados.mural import recados_visiveis
from gris.api.recados.permissoes import pode_gerir

no_cache = 1

LAYOUT_DO_PORTAL = "templates/web_sidebar_base.html"
LAYOUT_PUBLICO = "templates/portal_clean.html"


def get_context(context):
	context.no_cache = 1
	context.title = "Recados"
	context.logado = frappe.session.user != "Guest"
	context.layout = LAYOUT_DO_PORTAL if context.logado else LAYOUT_PUBLICO
	if context.logado:
		context.active_link = ROTA_MURAL
		enrich_context(context, ROTA_MURAL)

	uel_data = get_uel_cached() or {}
	context.logo = uel_data.get("logo")
	context.nome_uel = " ".join(
		parte for parte in (uel_data.get("tipo_uel"), uel_data.get("nome_da_uel")) if parte
	).strip()

	recados = recados_visiveis()
	for recado in recados:
		recado["data_exibicao"] = (
			format_datetime(get_datetime(recado["publicar_em"]), "dd/MM/yyyy")
			if recado["publicar_em"]
			else ""
		)
		recado["nome_do_anexo"] = (recado["anexo"] or "").rsplit("/", 1)[-1]
	context.fixados = [recado for recado in recados if recado["fixado"]]
	context.demais = [recado for recado in recados if not recado["fixado"]]
	context.total = len(recados)
	context.pode_gerir = pode_gerir()
	context.rota_gestao = ROTA_GESTAO
	return context
