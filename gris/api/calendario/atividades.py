"""Calendário único: leitura e edição das atividades pelo portal.

Toda alteração passa por duas chamadas com os mesmos dados:

1. ``previa=1``: monta o documento em memória, roda as validações do controller e devolve
   o **plano** (o que muda, seções que entram e saem, avisos). Nada é gravado.
2. ``previa=0``: recalcula o mesmo plano e grava. A tela só chama esta depois que a
   pessoa confirma o plano que viu.

A ``versao`` (``modified`` da atividade quando foi aberta) impede gravar por cima de quem
salvou no meio do caminho.
"""

from __future__ import annotations

import unicodedata
from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_datetime, getdate, today

from gris.api.calendario.consulta import CAMPOS_DA_ATIVIDADE, anexar_secoes, atividades_no_periodo
from gris.gris.doctype.calendario.calendario import secoes_com_visita

PAPEIS_QUE_VEEM = ("Visualizador Calendario", "Gestor Calendario", "Editor Calendario", "System Manager")
PAPEIS_QUE_EDITAM = ("Gestor Calendario", "Editor Calendario", "System Manager")
ORDEM_DOS_RAMOS = ("Filhotes", "Lobinho", "Escoteiro", "Sênior", "Pioneiro")
NIVEIS = ("Local", "Regional", "Nacional", "Interamericano", "Mundial")
TIPOS = {"atv": "Atividade", "sem": "Sem atividade", "abr": "Abertura geral"}
ROTULOS = {"tipo": "Tipo do dia", "titulo": "Nome", "quando": "Quando", "local": "Local", "nivel": "Nível"}

_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


# ------------------------------------------------------------------ acesso


def _papeis(user: str | None = None) -> set[str]:
	return set(frappe.get_roles(user or frappe.session.user))


def pode_ver(user: str | None = None) -> bool:
	return bool(_papeis(user) & set(PAPEIS_QUE_VEEM))


def pode_editar(user: str | None = None) -> bool:
	return bool(_papeis(user) & set(PAPEIS_QUE_EDITAM)) and bool(
		frappe.has_permission("Calendario", "write", user=user)
	)


def exigir_ver():
	if frappe.session.user == "Guest" or not pode_ver():
		frappe.throw(_("Você não tem acesso ao calendário."), frappe.PermissionError)


def _exigir_editor(ptype: str):
	if not pode_editar() or not frappe.has_permission("Calendario", ptype):
		frappe.throw(_("Você não pode alterar o calendário."), frappe.PermissionError)


# ------------------------------------------------------------------ formato


def _slug(texto: str | None) -> str:
	sem_acento = "".join(
		c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn"
	)
	return sem_acento.lower().strip()


def _hora(valor: datetime) -> str:
	return valor.strftime("%Hh%M").replace("h00", "h")


def _dia(valor: date) -> str:
	return f"{_SEMANA[valor.weekday()]}., {valor.day} {_MESES[valor.month - 1]}"


def _dia_inteiro(inicio: datetime, termino: datetime) -> bool:
	return inicio.strftime("%H:%M:%S") == "00:00:00" and termino.strftime("%H:%M:%S") in (
		"00:00:00",
		"23:59:59",
	)


def quando(inicio, termino) -> str:
	"""'sáb., 19 dez · 14h às 18h' ou 'sáb., 19 dez a dom., 20 dez · dia inteiro'."""
	inicio, termino = get_datetime(inicio), get_datetime(termino or inicio)
	dias = _dia(inicio.date())
	if termino.date() != inicio.date():
		dias = f"{dias} a {_dia(termino.date())}"
	if _dia_inteiro(inicio, termino):
		return f"{dias} · dia inteiro"
	return f"{dias} · {_hora(inicio)} às {_hora(termino)}"


def _tipo(doc) -> str:
	if cint(doc.get("abertura_geral")):
		return "abr"
	if cint(doc.get("sem_atividade")):
		return "sem"
	return "atv"


def serializar(atividade) -> dict:
	"""Atividade (dict de `atividades_no_periodo` ou documento) no formato da página."""
	inicio = get_datetime(atividade.get("inicio"))
	termino = get_datetime(atividade.get("termino") or atividade.get("inicio"))
	inteiro = _dia_inteiro(inicio, termino)
	if hasattr(atividade, "get") and atividade.get("nomes_secoes") is not None:
		secoes = [{"secao": s.secao, "visita": cint(s.permite_visita)} for s in atividade.get("secoes")]
	else:
		secoes = [
			{"secao": linha.secao, "visita": cint(linha.permite_visita_novos_associados)}
			for linha in atividade.get("secoes") or []
		]
	todo = cint(atividade.get("todo_o_grupo") or atividade.get("abertura_geral"))
	return {
		"name": atividade.get("name"),
		"tipo": _tipo(atividade),
		"titulo": atividade.get("atividade") or TIPOS[_tipo(atividade)],
		"ini": str(inicio.date()),
		"fim": str(termino.date()),
		"hi": None if inteiro else inicio.strftime("%H:%M"),
		"hf": None if inteiro else termino.strftime("%H:%M"),
		"local": atividade.get("local") or "",
		"nivel": atividade.get("nivel") or "",
		"todo_o_grupo": todo,
		"todo_visita": cint(atividade.get("todo_grupo_recebe_visita")) if todo else 0,
		"secoes": [] if todo else secoes,
		"quando": quando(inicio, termino),
		"versao": cstr(atividade.get("modified")),
	}


# ------------------------------------------------------------------ leitura


def catalogo_de_secoes(extras: list[str] | None = None) -> list[dict]:
	"""Seções conhecidas com o ramo, na ordem Filhotes → Pioneiro, depois o resto."""
	ramo_da_secao: dict[str, str | None] = {}
	for linha in frappe.get_all(
		"Associado", filters={"secao": ["is", "set"]}, fields=["secao", "ramo"], distinct=True
	):
		ramo_da_secao.setdefault(linha.secao, linha.ramo)
	ramo_da_secao.setdefault("Diretoria", None)
	for secao in extras or []:
		ramo_da_secao.setdefault(secao, None)

	def ordem(item):
		secao, ramo = item
		posicao = ORDEM_DOS_RAMOS.index(ramo) if ramo in ORDEM_DOS_RAMOS else len(ORDEM_DOS_RAMOS)
		return (posicao, secao == "Diretoria", secao)

	return [
		{"secao": secao, "ramo": ramo or "", "ramo_slug": _slug(ramo) or "outro"}
		for secao, ramo in sorted(ramo_da_secao.items(), key=ordem)
	]


def dados_do_ano(ano: int) -> dict:
	atividades = atividades_no_periodo(f"{ano}-01-01", f"{ano}-12-31")
	usadas = sorted({s for a in atividades for s in a.nomes_secoes})
	feriados = frappe.get_all(
		"Feriados",
		filters={"data": ["between", [f"{ano}-01-01", f"{ano}-12-31"]]},
		fields=["nome", "data", "tipo"],
		order_by="data asc",
	)
	return {
		"ano": ano,
		"hoje": today(),
		"atividades": [serializar(a) for a in atividades],
		"feriados": [{"data": str(f.data), "nome": f.nome, "tipo": f.tipo or "Geral"} for f in feriados],
		"secoes": catalogo_de_secoes(usadas),
		"pode_editar": pode_editar(),
	}


@frappe.whitelist()
def listar_atividades(ano: int | str | None = None) -> dict:
	"""Atividades, feriados e seções de um ano, para a página trocar de ano sem recarregar."""
	exigir_ver()
	try:
		ano = int(ano)
	except (TypeError, ValueError):
		ano = getdate(today()).year
	return dados_do_ano(ano)


# ------------------------------------------------------------------ edição


def _foto(doc) -> dict:
	"""O que a confirmação compara, num formato que não muda com o save."""
	return {
		"tipo": _tipo(doc),
		"titulo": doc.atividade or "",
		"quando": quando(doc.inicio, doc.termino) if doc.inicio else "",
		"local": doc.local or "",
		"nivel": doc.nivel or "",
		"todo_o_grupo": cint(doc.todo_o_grupo or doc.abertura_geral),
		"secoes": [linha.secao for linha in doc.get("secoes") or []],
		"visitas": secoes_com_visita(doc),
		"ini": str(getdate(doc.inicio)) if doc.inicio else "",
		"fim": str(getdate(doc.termino)) if doc.termino else "",
	}


def _data(valor, rotulo: str) -> date:
	try:
		return getdate(valor)
	except Exception:
		frappe.throw(_("Confira a data de {0}.").format(rotulo))


def _horario(valor, rotulo: str) -> str:
	texto = cstr(valor).strip()
	try:
		return datetime.strptime(texto, "%H:%M").strftime("%H:%M:%S")
	except ValueError:
		frappe.throw(_("Confira o horário {0}: use o formato 14:30.").format(rotulo))


def _aplicar(doc, dados: dict):
	tipo = dados.get("tipo") if dados.get("tipo") in TIPOS else "atv"
	doc.sem_atividade = 1 if tipo == "sem" else 0
	doc.abertura_geral = 1 if tipo == "abr" else 0
	doc.atividade = cstr(dados.get("titulo")).strip()
	if tipo != "abr" and not doc.atividade:
		frappe.throw(_("Dê um nome para a atividade."))

	ini, fim = _data(dados.get("ini"), _("início")), _data(dados.get("fim") or dados.get("ini"), _("término"))
	if cint(dados.get("dia_inteiro")):
		doc.inicio, doc.termino = f"{ini} 00:00:00", f"{fim} 23:59:59"
	else:
		doc.inicio = f"{ini} {_horario(dados.get('hi'), _('de início'))}"
		doc.termino = f"{fim} {_horario(dados.get('hf'), _('de término'))}"

	doc.local = "" if tipo == "sem" else cstr(dados.get("local")).strip()[:140]
	nivel = cstr(dados.get("nivel")).strip()
	doc.nivel = nivel if tipo != "sem" and nivel in NIVEIS else ""

	doc.todo_o_grupo = 1 if (tipo == "abr" or cint(dados.get("todo_o_grupo"))) else 0
	doc.todo_grupo_recebe_visita = (
		1 if (tipo == "atv" and doc.todo_o_grupo and cint(dados.get("todo_visita"))) else 0
	)
	doc.set("secoes", [])
	if not doc.todo_o_grupo:
		for item in dados.get("secoes") or []:
			secao = cstr(item.get("secao") if isinstance(item, dict) else item).strip()[:140]
			if not secao:
				continue
			visita = cint(item.get("visita")) if isinstance(item, dict) and tipo == "atv" else 0
			doc.append("secoes", {"secao": secao, "permite_visita_novos_associados": visita})


def _avisos(doc, nome_atual: str | None) -> list[dict]:
	ini, fim = getdate(doc.inicio), getdate(doc.termino)
	avisos = []
	for feriado in frappe.get_all(
		"Feriados", filters={"data": ["between", [ini, fim]]}, fields=["nome", "data"], order_by="data"
	):
		avisos.append(
			{
				"tipo": "feriado",
				"texto": _("{0} é feriado ({1}). Confira se a atividade acontece mesmo assim.").format(
					_dia(getdate(feriado.data)), feriado.nome
				),
			}
		)

	if not cint(doc.sem_atividade):
		minhas = {linha.secao for linha in doc.get("secoes") or []}
		todo = cint(doc.todo_o_grupo)
		for outra in atividades_no_periodo(ini, fim):
			if outra.name == nome_atual or not cint(outra.sem_atividade):
				continue
			if outra.todo_o_grupo:
				quem = _("Todo o grupo")
			elif todo:
				quem = ", ".join(outra.nomes_secoes)
			else:
				comuns = [s for s in outra.nomes_secoes if s in minhas]
				if not comuns:
					continue
				quem = ", ".join(comuns)
			avisos.append(
				{
					"tipo": "sem_atividade",
					"texto": _('{0} tem "{1}" marcado nesse período.').format(quem, outra.atividade),
				}
			)

	if fim < getdate(today()):
		avisos.append({"tipo": "passado", "texto": _("Essa data já passou. A alteração muda o histórico.")})
	return avisos


def _plano(antes: dict | None, depois: dict, doc, nome_atual: str | None) -> dict:
	plano = {
		"acao": "alterar" if antes else "criar",
		"resumo": {"tipo": depois["tipo"], "titulo": depois["titulo"], "quando": depois["quando"]},
		"mudancas": [],
		"secoes_incluidas": [],
		"secoes_removidas": [],
		"visitas_incluidas": [],
		"visitas_removidas": [],
		"todo_o_grupo": depois["todo_o_grupo"],
		"secoes": depois["secoes"],
		"local": depois["local"],
		"nivel": depois["nivel"],
		"avisos": _avisos(doc, nome_atual),
	}
	if not antes:
		plano["secoes_incluidas"] = depois["secoes"]
		plano["visitas_incluidas"] = depois["visitas"]
		return plano

	for campo in ("tipo", "titulo", "quando", "local", "nivel"):
		if antes[campo] != depois[campo]:
			valor = (lambda v: TIPOS[v]) if campo == "tipo" else (lambda v: v or "—")
			plano["mudancas"].append(
				{
					"campo": campo,
					"rotulo": ROTULOS[campo],
					"antes": valor(antes[campo]),
					"depois": valor(depois[campo]),
				}
			)

	grupo = _("Todo o grupo")
	quem_antes = [grupo] if antes["todo_o_grupo"] else antes["secoes"]
	quem_depois = [grupo] if depois["todo_o_grupo"] else depois["secoes"]
	plano["secoes_incluidas"] = [s for s in quem_depois if s not in quem_antes]
	plano["secoes_removidas"] = [s for s in quem_antes if s not in quem_depois]
	plano["visitas_incluidas"] = [s for s in depois["visitas"] if s not in antes["visitas"]]
	plano["visitas_removidas"] = [
		s for s in antes["visitas"] if s not in depois["visitas"] and s in quem_depois
	]
	return plano


def _sem_mudanca(plano: dict) -> bool:
	return plano["acao"] == "alterar" and not any(
		plano[k]
		for k in (
			"mudancas",
			"secoes_incluidas",
			"secoes_removidas",
			"visitas_incluidas",
			"visitas_removidas",
		)
	)


def _conferir_versao(doc, versao: str | None):
	if versao and cstr(doc.modified) != cstr(versao):
		frappe.throw(
			_("Esta atividade mudou desde que você abriu. Recarregue para ver a versão atual."),
			frappe.TimestampMismatchError,
		)


@frappe.whitelist(methods=["POST"])
def salvar_atividade(dados: str | dict, previa: int | str = 1, versao: str | None = None) -> dict:
	"""Cria (sem ``name``) ou altera uma atividade. Com ``previa=1`` só devolve o plano."""
	dados = frappe.parse_json(dados) if isinstance(dados, str) else (dados or {})
	nome = cstr(dados.get("name")).strip() or None
	_exigir_editor("write" if nome else "create")

	if nome:
		doc = frappe.get_doc("Calendario", nome)
		_conferir_versao(doc, versao)
		antes = _foto(doc)
	else:
		doc = frappe.new_doc("Calendario")
		antes = None

	_aplicar(doc, dados)
	doc.validate()  # mesmas regras do save, sem gravar: a prévia já recusa o que o save recusaria
	plano = _plano(antes, _foto(doc), doc, nome)

	if cint(previa):
		return {"plano": plano, "sem_mudanca": _sem_mudanca(plano)}

	if _sem_mudanca(plano):
		frappe.throw(_("Nada mudou nesta atividade."))
	if nome:
		doc.save()
	else:
		doc.insert()

	return {"plano": plano, "atividade": serializar(doc)}


@frappe.whitelist(methods=["POST"])
def excluir_atividade(name: str, previa: int | str = 1, versao: str | None = None) -> dict:
	"""Exclui uma atividade inteira (todas as seções). Com ``previa=1`` só devolve o resumo."""
	_exigir_editor("delete")
	doc = frappe.get_doc("Calendario", name)
	_conferir_versao(doc, versao)
	foto = _foto(doc)
	plano = {
		"acao": "excluir",
		"resumo": {"tipo": foto["tipo"], "titulo": foto["titulo"], "quando": foto["quando"]},
		"todo_o_grupo": foto["todo_o_grupo"],
		"secoes": foto["secoes"],
	}
	if cint(previa):
		return {"plano": plano}

	frappe.delete_doc("Calendario", name)
	return {"plano": plano, "excluida": name}


@frappe.whitelist()
def buscar_atividades(termo: str, limite: int | str = 20) -> list[dict]:
	"""Atividades pelo nome em qualquer data: as próximas primeiro, depois as passadas.

	A busca da página não filtra o mês na tela (a atividade pode estar em outro mês):
	devolve a lista para a pessoa abrir a que quer.
	"""
	exigir_ver()
	termo = cstr(termo).strip()
	if len(termo) < 2:
		return []
	limite = min(max(cint(limite) or 20, 1), 50)
	filtro = {"atividade": ["like", f"%{termo}%"]}
	inicio_de_hoje = f"{today()} 00:00:00"

	proximas = frappe.get_all(
		"Calendario",
		filters={**filtro, "termino": [">=", inicio_de_hoje]},
		fields=list(CAMPOS_DA_ATIVIDADE),
		order_by="inicio asc",
		limit_page_length=limite,
	)
	passadas = []
	if len(proximas) < limite:
		passadas = frappe.get_all(
			"Calendario",
			filters={**filtro, "termino": ["<", inicio_de_hoje]},
			fields=list(CAMPOS_DA_ATIVIDADE),
			order_by="inicio desc",
			limit_page_length=limite - len(proximas),
		)
	return [serializar(a) for a in anexar_secoes(proximas + passadas)]
