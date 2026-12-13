"""Atividades com pagamento do associado logado e, se ele também é responsável, dos
beneficiários dele, em seções separadas.

O associado vem do login (`associado_do_usuario`), nunca da URL; o responsável, do mesmo
login (`get_responsavel_do_usuario`, sem o caminho pelo vínculo do beneficiário). Adulto
(quem não é da categoria Beneficiário) paga ele mesmo; o beneficiário vê a situação, mas o
botão de pagar fica com o responsável ("Quem paga é o seu responsável").
"""

import frappe
from frappe import _

from gris.api.acessos.permissoes import associado_do_usuario
from gris.api.atividades import pagamento_publico
from gris.api.portal_access import enrich_context, user_has_access
from gris.api.responsavel_acesso import get_responsavel_do_usuario

no_cache = 1

ROTA = "/meu_painel/atividades"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	context.active_link = ROTA
	enrich_context(context, ROTA)
	if not user_has_access(ROTA):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	associado = associado_do_usuario()
	responsavel = get_responsavel_do_usuario(frappe.session.user, incluir_vinculo_do_beneficiario=False)
	secoes = pagamento_publico.contexto_do_painel(associado.name if associado else None, responsavel)
	context.proprias = secoes["proprias"]
	context.beneficiarios = secoes["beneficiarios"]
	context.confirmado = pagamento_publico.confirmado_entre(
		context.proprias + context.beneficiarios, frappe.form_dict.get("confirmado")
	)
	context.voltar = ROTA
	return context
