from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, format_date, getdate, today

from gris.api.calendario.consulta import atividades_no_periodo, linhas_por_secao
from gris.api.portal_access import enrich_context, user_has_access
from gris.api.recepcao import limpar_sinal_de_reagendamento
from gris.api.recepcao_disponibilidade import (
	data_disponivel_para_ramo,
	datas_disponiveis_para_ramo,
	evento_libera_visita,
	secoes_dos_ramos,
)
from gris.api.recepcao_funil import STATUS_VISITA_AGENDADA
from gris.api.recepcao_visitas import agendar_ou_remarcar_visita

no_cache = 1


# Palette saturada para uso como `--cal-cat-color`: borda + texto. O componente
# de calendário deriva o fundo pastel automaticamente via `color-mix` em runtime.
SECTION_COLORS = {
	"Filhotes": "#E14B0E",  # laranja queimado
	"Lobinho": "#FCB81F",  # amarelo/amber escuro
	"Escoteiro": "#94C11F",  # verde escoteiro
	"Sênior": "#A9133D",  # azul profundo
	"Pioneiro": "#E30613",  # vermelho pioneiro
}
UNAVAILABLE_CATEGORY = "Indisponível"
UNAVAILABLE_COLOR = "#475569"  # cinza ardósia (neutro, separa das categorias ativas)
# Atividade da seção que ainda assim recebe visita: o dia tem programação, mas dá para
# agendar. Sem esta categoria, o dia liberado aparecia cinza e contradizia o select.
RELEASED_CATEGORY = "Visita liberada"
RELEASED_COLOR = "#15803D"  # verde escuro (separa do verde escoteiro das seções)


def _calc_age_str(visit_date, dob):
	if not dob:
		return ""
	dob = getdate(dob)
	years = visit_date.year - dob.year - ((visit_date.month, visit_date.day) < (dob.month, dob.day))
	months = (visit_date.year - dob.year) * 12 + visit_date.month - dob.month
	months = months % 12
	return f"{years}a {months}m"


def get_context(context):
	context.no_cache = 1

	if not user_has_access("/recepcao"):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	try:
		year = int(frappe.form_dict.year)
	except (ValueError, TypeError):
		year = getdate(today()).year

	context.year = year

	current_today = getdate(today())
	start_date = date(year - 1, 11, 1)
	if year == current_today.year:
		limit_date = getdate(add_days(current_today, -60))
		if limit_date > start_date:
			start_date = limit_date
	end_date = date(year + 1, 3, 1) - timedelta(days=1)

	visits = frappe.get_all(
		"Agenda de Visitas",
		filters={"data_da_visita": ["between", [start_date, end_date]]},
		fields=[
			"name",
			"jovem",
			"jovem.nome_completo as nome_da_crianca",
			"jovem.data_de_nascimento as data_de_nascimento",
			"data_da_visita",
			"ramo",
			"visita_confirmada",
		],
	)

	# Uma linha por seção participante; atividade do grupo todo vem numa linha só.
	calendar_events = linhas_por_secao(atividades_no_periodo(start_date, end_date))

	# As seções que de fato bloqueiam algum ramo. `SECTION_COLORS` é indexado por nome de
	# ramo, mas `Calendario.secao` guarda o nome real da seção ("Alcateia", "Tropa"): comparar
	# com o dict deixava de pintar justamente as atividades que bloqueiam o agendamento.
	blocking_sections = secoes_dos_ramos(SECTION_COLORS.keys())

	events = []

	for visit in visits:
		if not visit.ramo or visit.ramo not in SECTION_COLORS:
			continue
		visit_date = getdate(visit.data_da_visita)
		confirmed = cint(visit.visita_confirmada)
		events.append(
			{
				"id": visit.name,
				"title": visit.nome_da_crianca or "Visita",
				"start": visit_date.isoformat(),
				"end": None,
				"all_day": True,
				"category": visit.ramo,
				"icon": "circle-check-big" if confirmed else None,
				"icon_color": "var(--success)" if confirmed else None,
				"data": {
					"type": "visit",
					"jovem": visit.jovem,
					"name": visit.nome_da_crianca,
					"age": _calc_age_str(visit_date, visit.data_de_nascimento),
					"confirmed": confirmed,
				},
			}
		)

	for event in calendar_events:
		if event.todo_o_grupo:
			section = "Todo o grupo"
		elif event.secao in blocking_sections:
			section = event.secao
		else:
			continue
		released = evento_libera_visita(event)
		events.append(
			{
				"id": f"{event.name}:{section}",
				"title": event.atividade or UNAVAILABLE_CATEGORY,
				"start": getdate(event.inicio).isoformat(),
				"end": getdate(event.termino).isoformat(),
				"all_day": True,
				"category": RELEASED_CATEGORY if released else UNAVAILABLE_CATEGORY,
				"data": {
					"type": "released_activity" if released else "unavailable",
					"secao": section,
					"atividade": event.atividade,
				},
			}
		)

	categories = [{"name": name, "label": name, "color": color} for name, color in SECTION_COLORS.items()]
	categories.append(
		{"name": UNAVAILABLE_CATEGORY, "label": UNAVAILABLE_CATEGORY, "color": UNAVAILABLE_COLOR}
	)
	categories.append({"name": RELEASED_CATEGORY, "label": RELEASED_CATEGORY, "color": RELEASED_COLOR})

	if year == current_today.year:
		initial_date = current_today.isoformat()
	else:
		initial_date = date(year, 1, 1).isoformat()

	context.events = events
	context.categories = categories
	context.initial_date = initial_date

	context.active_link = "/recepcao/agenda_visitas"
	enrich_context(context, "/recepcao")

	return context


@frappe.whitelist()
def confirm_visit(visit_name: str):
	frappe.db.set_value("Agenda de Visitas", visit_name, "visita_confirmada", 1)


@frappe.whitelist()
def unconfirm_visit(visit_name: str):
	frappe.db.set_value("Agenda de Visitas", visit_name, "visita_confirmada", 0)


@frappe.whitelist()
def cancel_visit(visit_name: str):
	visit = frappe.get_doc("Agenda de Visitas", visit_name)
	associate_name = visit.jovem
	frappe.delete_doc("Agenda de Visitas", visit_name)
	if associate_name:
		frappe.db.set_value("Novo Associado", associate_name, "visita_agendada", 0)


@frappe.whitelist()
def reschedule_visit(visit_name: str, new_date: str):
	visit = frappe.get_doc("Agenda de Visitas", visit_name)
	if not _is_date_available_for_ramo(visit.ramo, new_date):
		frappe.throw(_("A data selecionada não está disponível para o ramo da visita."))

	# Pelo serviço, e não por ``db.set_value``: é ele que zera a confirmação da data antiga
	# e avisa o responsável da data nova.
	agendar_ou_remarcar_visita(visit.jovem, new_date, ramo=visit.ramo)


def _get_available_dates(ramo):
	"""Datas para o select do modal. A regra vive em ``gris.api.recepcao_disponibilidade``."""
	return [
		{
			"value": sat.strftime("%Y-%m-%d"),
			"label": format_date(sat),
		}
		for sat in datas_disponiveis_para_ramo(ramo)
	]


def _is_date_available_for_ramo(ramo, date_value):
	return data_disponivel_para_ramo(ramo, date_value)


@frappe.whitelist()
def get_available_dates_for_ramo(ramo: str):
	return _get_available_dates(ramo)


@frappe.whitelist()
def get_available_visit_dates_for_reschedule(visit_name: str):
	visit = frappe.get_doc("Agenda de Visitas", visit_name)
	if not visit:
		return []

	ramo = visit.ramo
	if not ramo:
		jovem_ramo = frappe.db.get_value("Novo Associado", visit.jovem, "ramo")
		ramo = jovem_ramo

	if not ramo:
		return []

	return _get_available_dates(ramo)


@frappe.whitelist()
def get_associates_for_scheduling():
	return frappe.get_all(
		"Novo Associado",
		filters={"visita_agendada": 0, "status": ["!=", "Desistência"]},
		fields=["name", "nome_completo", "ramo", "data_de_nascimento"],
	)


@frappe.whitelist()
def schedule_visit(associate: str, date: str):
	if not user_has_access("/recepcao"):
		frappe.throw(_("Sem permissão"), frappe.PermissionError)

	associate_doc = frappe.get_doc("Novo Associado", associate)
	if not _is_date_available_for_ramo(associate_doc.ramo, date):
		frappe.throw(_("A data selecionada não está disponível para o ramo do associado."))

	# Agenda ou remarca: o botão "Reagendar Visita" da visão geral cai aqui, e criar um
	# registro novo deixava o antigo na data velha, virando visita fantasma no sábado.
	visit_name = agendar_ou_remarcar_visita(associate, date, ramo=associate_doc.ramo)

	associate_doc.visita_agendada = 1
	associate_doc.status = STATUS_VISITA_AGENDADA
	associate_doc.save()

	# A visita nova encerra a pendência de reagendamento, se houver.
	limpar_sinal_de_reagendamento(associate)

	return visit_name
