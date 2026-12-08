"""PDF do calendário com o que está na tela: período, seções filtradas e busca por nome.

A página busca o arquivo por ``fetch`` e entrega por compartilhamento ou download. Antes
o PDF abria por navegação, e no PWA instalado caía num visualizador sem saída.
"""

from __future__ import annotations

import base64
import mimetypes

import frappe
from frappe import _
from frappe.utils import format_date, getdate, today
from frappe.utils.pdf import get_pdf

from gris.api.calendario.atividades import _slug, catalogo_de_secoes, exigir_ver
from gris.api.calendario.consulta import atividades_no_periodo, diz_respeito

_MESES = (
	"janeiro",
	"fevereiro",
	"março",
	"abril",
	"maio",
	"junho",
	"julho",
	"agosto",
	"setembro",
	"outubro",
	"novembro",
	"dezembro",
)
_SEMANA = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")


def rotulo_do_periodo(inicio, fim) -> str:
	inicio, fim = getdate(inicio), getdate(fim)
	if (
		inicio.day == 1
		and inicio.month == 1
		and fim.month == 12
		and fim.day == 31
		and inicio.year == fim.year
	):
		return str(inicio.year)
	if inicio.year == fim.year and inicio.month == fim.month:
		return f"{_MESES[inicio.month - 1]} de {inicio.year}"
	return f"{format_date(inicio)} a {format_date(fim)}"


def nome_do_arquivo(inicio, fim) -> str:
	return f"calendario-{_slug(rotulo_do_periodo(inicio, fim)).replace(' de ', '-').replace('/', '-').replace(' ', '-')}.pdf"


def _dados_da_uel() -> dict:
	dados = {"uel_name": "Grupo Escoteiro", "uel_type": "", "uel_logo": None}
	try:
		uel = frappe.get_single("Definicao da UEL")
		dados["uel_name"] = uel.nome_da_uel or dados["uel_name"]
		dados["uel_type"] = uel.tipo_uel or "Grupo Escoteiro"
		if uel.logo:
			caminho = frappe.utils.file_manager.get_file_path(uel.logo)
			tipo = mimetypes.guess_type(caminho)[0] or "image/png"
			# Caminho devolvido pelo file_manager do Frappe para um File do site.
			with open(caminho, "rb") as f:  # nosemgrep
				dados["uel_logo"] = f"data:{tipo};base64,{base64.b64encode(f.read()).decode()}"
	except Exception:
		pass
	return dados


def montar_linhas(inicio, fim, secoes: list[str] | None, busca: str | None) -> list[dict]:
	filtro = {s for s in secoes or [] if s}
	termo = (busca or "").strip().lower()
	linhas = []
	for atividade in atividades_no_periodo(inicio, fim):
		if filtro and not diz_respeito(atividade, filtro):
			continue
		if termo and termo not in (atividade.atividade or "").lower():
			continue
		if atividade.todo_o_grupo:
			mostradas = [_("Todo o grupo")]
		else:
			mostradas = [s for s in atividade.nomes_secoes if not filtro or s in filtro]
		ini, fim_atv = getdate(atividade.inicio), getdate(atividade.termino or atividade.inicio)
		linhas.append(
			{
				"sort_date": atividade.inicio,
				"start_date": format_date(ini),
				"end_date": format_date(fim_atv),
				"wd_start": _SEMANA[ini.weekday()],
				"wd_end": _SEMANA[fim_atv.weekday()],
				"sections": mostradas,
				"atividade": atividade.atividade,
				"sem_atividade": atividade.sem_atividade,
				"local": atividade.local or "",
				"nivel": atividade.nivel or "",
			}
		)
	linhas.sort(key=lambda linha: linha["sort_date"])
	return linhas


@frappe.whitelist(methods=["POST"])
def exportar_pdf(
	inicio: str,
	fim: str,
	secoes: str | list | None = None,
	busca: str | None = None,
):
	exigir_ver()
	inicio, fim = getdate(inicio), getdate(fim)
	if fim < inicio or (fim - inicio).days > 400:
		frappe.throw(_("Escolha um período de até um ano."))
	if isinstance(secoes, str):
		secoes = frappe.parse_json(secoes) if secoes.strip().startswith("[") else [secoes]

	linhas = montar_linhas(inicio, fim, secoes, busca)
	classes = {s["secao"]: s["ramo_slug"] for s in catalogo_de_secoes()}
	for linha in linhas:
		for secao in linha["sections"]:
			classes.setdefault(secao, "outro")

	filtros = []
	if secoes:
		filtros.append(_("Seções: {0}").format(", ".join(secoes)))
	if (busca or "").strip():
		filtros.append(_('Busca: "{0}"').format(busca.strip()))

	template = frappe.get_app_path("gris", "templates/pages/calendar_pdf.html")
	# Template interno da app, montado com frappe.get_app_path logo acima.
	with open(template) as f:  # nosemgrep
		conteudo = f.read()

	# `conteudo` é o HTML interno da app lido logo acima; os dados vão escapados no template.
	html = frappe.render_template(  # nosemgrep
		conteudo,
		{
			**_dados_da_uel(),
			"year": inicio.year,
			"periodo": rotulo_do_periodo(inicio, fim),
			"filters_text": " | ".join(filtros),
			"events": linhas,
			"section_classes": classes,
			"generated_at": format_date(today()),
		},
	)

	frappe.local.response.filename = nome_do_arquivo(inicio, fim)
	frappe.local.response.filecontent = get_pdf(html)
	frappe.local.response.type = "pdf"
