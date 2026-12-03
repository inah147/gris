"""Contribuição mensal do próprio beneficiário logado.

É o cartão que o responsável vê em `/responsavel/contribuicoes`, mas só com o associado
do login (`id_escoteiros`) — nunca um parâmetro da URL. Serve, por exemplo, ao pioneiro
que paga a própria contribuição: o botão de pagar leva à mesma página pública
(`/contribuicao/<código>`), que entrega o link da InfinitePay com o valor do dia.
"""

import frappe
from frappe import _

from gris.api.acessos.permissoes import associado_do_usuario
from gris.api.financeiro.contribuicao_portal import contexto_de_contribuicoes
from gris.api.financeiro.contribuicoes import MESES_PADRAO_TELA, normalizar_meses
from gris.api.portal_access import enrich_context, user_has_access

no_cache = 1

ROTA = "/meu_painel/contribuicao"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	context.active_link = ROTA
	enrich_context(context, ROTA)

	# Só o beneficiário: as outras categorias não têm contribuição mensal a apurar.
	if not user_has_access(ROTA):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	associado = associado_do_usuario()
	meses = normalizar_meses(frappe.form_dict.get("meses"), MESES_PADRAO_TELA)
	apuracoes = contexto_de_contribuicoes(context, [associado.name] if associado else [], meses)
	context.contribuicao = apuracoes[0] if apuracoes else None
	return context
