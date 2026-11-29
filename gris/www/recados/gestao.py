"""Gestão do mural de recados: escrever, agendar, fixar, ordenar e arquivar, e escolher
quem vê e quem recebe cada recado.

Só para o `Gestor de Recados`, papel concedido pelo portal de acessos. Os endpoints em
`gris.api.recados.gestao` checam o papel de novo.
"""

import frappe

from gris.api.portal_access import enrich_context
from gris.api.recados.constantes import ROTA_GESTAO, ROTA_MURAL
from gris.api.recados.gestao import configuracoes, listar_recados, opcoes
from gris.api.recados.permissoes import pode_gerir

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA_GESTAO}"
		raise frappe.Redirect

	context.active_link = ROTA_GESTAO
	enrich_context(context, ROTA_GESTAO)
	if context.access_denied or not pode_gerir():
		frappe.local.flags.redirect_location = "/403"
		raise frappe.Redirect

	context.title = "Gerenciar recados"
	context.rota_mural = ROTA_MURAL
	context.recados = listar_recados()
	context.configuracoes = configuracoes()
	context.opcoes = opcoes()

	# Todo select começa com um item vazio: o componente do design system escolhe a
	# primeira opção sozinho ao inicializar, e o save gravaria um valor não escolhido.
	# As opções precisam estar no HTML inicial: o select lê os itens uma vez só.
	context.categoria_items = [
		{"label": "Sem categoria", "value": ""},
		*({"label": c["nome"], "value": c["nome"]} for c in context.opcoes["categorias"]),
	]
	context.status_items = [
		{"label": "Rascunho", "value": "Rascunho"},
		{"label": "Publicado", "value": "Publicado"},
		{"label": "Arquivado", "value": "Arquivado"},
	]
	context.tipo_items = [
		{"label": "Escolha o público", "value": ""},
		*({"label": tipo, "value": tipo} for tipo in context.opcoes["tipos"]),
	]
	context.ramo_items = [
		{"label": "Todos os ramos", "value": ""},
		*({"label": ramo, "value": ramo} for ramo in context.opcoes["ramos"]),
	]
	context.secao_items = [
		{"label": "Todas as seções", "value": ""},
		*({"label": secao, "value": secao} for secao in context.opcoes["secoes"]),
	]
	context.papel_items = [
		{"label": "Escolha o papel", "value": ""},
		*({"label": papel, "value": papel} for papel in context.opcoes["papeis"]),
	]
	return context
