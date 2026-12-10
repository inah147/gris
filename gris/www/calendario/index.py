import frappe
from frappe import _
from frappe.utils import getdate, today

from gris.api.calendario.atividades import NIVEIS, adultos_para_coordenar, dados_do_ano, pode_ver
from gris.api.portal_access import enrich_context, user_has_access

no_cache = 1

ROTA = "/calendario"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	if not pode_ver():
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	if not user_has_access(ROTA):
		frappe.local.flags.redirect_location = "/inicio"
		raise frappe.Redirect

	try:
		ano = int(frappe.form_dict.get("ano"))
	except (TypeError, ValueError):
		ano = getdate(today()).year

	dados = dados_do_ano(ano)
	context.dados = dados
	context.pode_editar = dados["pode_editar"]
	context.secao_items = [{"value": s["secao"], "label": s["secao"]} for s in dados["secoes"]]
	# Nomes dos adultos ativos só para quem edita: é a lista do campo Coordenação.
	context.coordenador_items = (
		[{"value": a["value"], "label": a["label"]} for a in adultos_para_coordenar()]
		if dados["pode_editar"]
		else []
	)
	context.nivel_items = [{"value": "", "label": "Sem nível"}] + [{"value": n, "label": n} for n in NIVEIS]
	return context
