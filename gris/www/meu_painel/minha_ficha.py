"""Minha ficha: a ficha de Associado do próprio usuário logado, somente leitura.

É a mesma ficha de `/associados/detalhe` (`gris.api.ficha_associado.montar_ficha`), em
modo `ficha_propria`: nada é editável e as ações da gestão não aparecem. O associado
é o do login — `id_escoteiros` —, nunca um parâmetro da URL.
"""

import frappe
from frappe import _

from gris.api.acessos.permissoes import associado_do_usuario
from gris.api.ficha_associado import montar_ficha
from gris.api.portal_access import enrich_context, user_has_access

no_cache = 1

ROTA = "/meu_painel/minha_ficha"


# O template, o CSS e o JS são os da ficha da gestão. O Frappe só inlina os arquivos
# co-localizados com o nome da própria rota, e só depois do `get_context` — quando eles
# não existem, o que for posto aqui fica valendo. A leitura passa pelo loader do Jinja,
# que resolve o caminho dentro do pacote do app.
def _ler_da_ficha(extensao: str) -> str:
	return frappe.get_jloader().get_source(frappe.get_jenv(), f"gris/www/associados/detalhe.{extensao}")[0]


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	context.active_link = ROTA
	enrich_context(context, ROTA)

	if not user_has_access(ROTA):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	associado = associado_do_usuario()
	if not associado:
		# `user_has_access` já barrou quem não tem cadastro; isto só cobre a corrida.
		context.not_found = True
		context.missing_reason = _("Não encontramos um cadastro de associado ligado ao seu usuário.")
		return context

	doc = frappe.get_doc("Associado", associado.name)
	montar_ficha(context, doc, set(frappe.get_roles()), ficha_propria=True)

	context.colocated_css = _ler_da_ficha("css")
	context.colocated_js = _ler_da_ficha("js")
	return context
