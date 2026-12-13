"""Atividades com pagamento dos beneficiários, na visão do responsável.

Um cartão por atividade em andamento ou por vir com um beneficiário vinculado inscrito.
As inscrições do próprio responsável ficam no Meu Painel; só quem não tem Meu Painel (o
responsável que não é associado) as vê aqui, numa seção à parte. Cada pessoa traz a
própria ação (Pagar, Abrir comprovante ou o motivo de não poder). Os dados vêm de
`gris.api.atividades.pagamento_publico`, os mesmos da página sem login
(`/atividade/pagar/<código>`); o pagamento é o `gerar_link_pagamento` da cobrança, que
confere de novo no servidor se quem pede é mesmo quem paga por aquela pessoa.
"""

import frappe
from frappe import _

from gris.api.atividades import pagamento_publico
from gris.api.portal_access import enrich_context, user_has_access
from gris.api.portal_cache_utils import get_uel_cached
from gris.api.responsavel_acesso import get_responsavel_do_usuario

no_cache = 1

ROTA = "/responsavel/atividades"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	enrich_context(context, ROTA)
	if not user_has_access(ROTA):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	uel_data = get_uel_cached()
	if uel_data:
		context.portal_logo = uel_data.get("logo")
	context.sidebar_title = "Painel do Responsável"
	context.active_link = ROTA

	# Só o próprio responsável: um beneficiário logado não chega, pelo vínculo dele, às
	# atividades dos irmãos. As dele ficam em /meu_painel/atividades.
	responsavel = get_responsavel_do_usuario(frappe.session.user, incluir_vinculo_do_beneficiario=False)
	secoes = pagamento_publico.contexto_do_responsavel(
		responsavel, com_as_proprias=not user_has_access("/meu_painel")
	)
	context.proprias = secoes["proprias"]
	context.beneficiarios = secoes["beneficiarios"]
	context.confirmado = pagamento_publico.confirmado_entre(
		context.proprias + context.beneficiarios, frappe.form_dict.get("confirmado")
	)
	context.voltar = ROTA
	return context
