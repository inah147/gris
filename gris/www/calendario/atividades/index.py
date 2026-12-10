import frappe
from frappe import _
from frappe.utils import getdate

from gris.api.atividades.pagina import atividades_abertas, pode_abrir_a_lista
from gris.api.portal_access import enrich_context

no_cache = 1

ROTA = "/calendario/atividades"


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	# Papéis do calendário e do financeiro, ou coordenador de alguma atividade (sem papel).
	if not pode_abrir_a_lista():
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	context.active_link = ROTA
	enrich_context(context, ROTA)
	context.access_denied = False

	dados = atividades_abertas()
	context.dados = dados
	context.secao_items = [{"value": "", "label": "Todas as seções"}] + [
		{"value": s["secao"], "label": s["secao"]} for s in dados["secoes"]
	]
	context.mes_items = [{"value": "", "label": "Todos os meses"}, *_meses(dados["atividades"])]
	return context


MESES = (
	"Janeiro",
	"Fevereiro",
	"Março",
	"Abril",
	"Maio",
	"Junho",
	"Julho",
	"Agosto",
	"Setembro",
	"Outubro",
	"Novembro",
	"Dezembro",
)


def _meses(atividades: list[dict]) -> list[dict]:
	"""Meses em que alguma atividade começa (ou já está acontecendo), em ordem."""
	vistos = []
	for a in atividades:
		chave = a["ini"][:7]
		if chave not in vistos:
			vistos.append(chave)
	return [
		{"value": chave, "label": f"{MESES[getdate(chave + '-01').month - 1]} de {chave[:4]}"}
		for chave in sorted(vistos)
	]
