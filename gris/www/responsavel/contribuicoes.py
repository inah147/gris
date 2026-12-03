"""Contribuições mensais dos beneficiários, na visão do responsável.

O responsável vê aqui exatamente os beneficiários vinculados a ele (os filhos), com o mês a
mês do que está pago e do que está em atraso. A apuração é a mesma da tela do
financeiro e da página pública (`gris.api.financeiro.pagamentos_contribuicao`, lida
do Pagamento Contribuicao Mensal) — o que muda é o recorte: nada que não seja de um
beneficiário vinculado entra nesta página. O botão de pagar leva à página pública da
contribuição, que entrega o link da InfinitePay com o valor do dia. O cartão de cada
beneficiário é o mesmo de `/meu_painel/contribuicao` (`contribuicao_portal`).
"""

import frappe
from frappe import _

from gris.api.financeiro.contribuicao_portal import contexto_de_contribuicoes
from gris.api.financeiro.contribuicoes import MESES_PADRAO_TELA, normalizar_meses
from gris.api.portal_access import enrich_context, user_has_access
from gris.api.portal_cache_utils import get_uel_cached
from gris.api.responsavel_acesso import get_beneficiarios_associados, get_responsavel_do_usuario

no_cache = 1

ROTA = "/responsavel/contribuicoes"


def get_context(context):
	enrich_context(context, ROTA)

	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	if not user_has_access(ROTA):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	uel_data = get_uel_cached()
	if uel_data:
		context.portal_logo = uel_data.get("logo")
	context.sidebar_title = "Painel do Responsável"
	context.active_link = ROTA
	context.titulo = "Contribuições dos meus beneficiários"

	meses = normalizar_meses(frappe.form_dict.get("meses"), MESES_PADRAO_TELA)

	# Só o próprio responsável: um beneficiário logado não pode chegar, pelo vínculo
	# dele, às contribuições dos irmãos. A contribuição dele mesmo fica em
	# `/meu_painel/contribuicao`.
	responsavel = get_responsavel_do_usuario(frappe.session.user, incluir_vinculo_do_beneficiario=False)
	beneficiarios = get_beneficiarios_associados(responsavel)

	contexto_de_contribuicoes(context, beneficiarios, meses)
	context.tem_vinculo = bool(beneficiarios)

	return context
