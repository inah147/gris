"""Pagamentos de atividades: /financeiro/atividades (RF-39).

As atividades cobradas pelo Gris em três abas (Recebendo, A finalizar, Finalizadas), com o
arrecadado, o repassado e o saldo. O detalhe é a aba Pagamentos da própria página da
atividade, onde o Gestor Financeiro registra os repasses e finaliza. A mensagem de
encerramento ao grupo do financeiro (gris.api.atividades.mensagens) aponta para cá.
"""

import frappe
from frappe import _
from frappe.utils import cstr

from gris.api.atividades import permissoes
from gris.api.atividades.financeiro import ABAS, listar_atividades_financeiro
from gris.api.portal_access import enrich_context

no_cache = 1

ROTA = "/financeiro/atividades"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	if not permissoes.eh_do_financeiro():
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False

	aba = cstr(frappe.form_dict.get("aba")).strip()
	dados = listar_atividades_financeiro(aba if aba in ABAS else None)
	context.dados = dados
	context.aba_indice = next(
		(i for i, a in enumerate(dados["abas"], start=1) if a["chave"] == dados["aba"]), 1
	)
	context.title = "Pagamentos de atividades"
	return context
