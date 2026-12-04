# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Painel pessoal da página inicial do portal (/inicio).

Monta o que cada pessoa vê ao entrar: registro escoteiro (o próprio e o dos
dependentes), contribuições em aberto, tarefas e pedidos, agenda e — para quem
gere o grupo — os números do grupo que pedem ação. Cada bloco só aparece quando
há dado. Os blocos de grupo dependem do acesso ao módulo correspondente
(`user_has_access`), a mesma régua da barra lateral.

Também guarda os atalhos fixados pela pessoa (`frappe.defaults` do usuário).
"""

from __future__ import annotations

import json
import re
from typing import Any

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, get_time, getdate, now_datetime, nowdate

from gris.api.portal_access import PORTAL_MODULE_ICON_MAP, build_sidebar, user_has_access

CHAVE_ATALHOS = "gris_inicio_atalhos"
MAX_ATALHOS = 8
JANELA_REGISTRO_DIAS = 30
JANELA_AGENDA_DIAS = 45
# Até onde procurar a próxima atividade: cobre um mês de sábados sem atividade seguidos.
JANELA_PROXIMA_DIAS = 63
# `Definicao da UEL.dia_de_atividade` → `date.weekday()`. Sem dia configurado, vale o sábado.
DIA_DA_SEMANA = {
	"Segunda": 0,
	"Terça": 1,
	"Quarta": 2,
	"Quinta": 3,
	"Sexta": 4,
	"Sábado": 5,
	"Domingo": 6,
}
DIA_DE_ATIVIDADE_PADRAO = 5

RAMO_KEY = {
	"Filhotes": "filhotes",
	"Lobinho": "lobinho",
	"Escoteiro": "escoteiro",
	"Sênior": "senior",
	"Pioneiro": "pioneiro",
}

MESES = [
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
]
DIAS_SEMANA = [
	"segunda-feira",
	"terça-feira",
	"quarta-feira",
	"quinta-feira",
	"sexta-feira",
	"sábado",
	"domingo",
]
DIAS_CURTOS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]

CAMPOS_PESSOA = [
	"name",
	"nome_completo",
	"ramo",
	"secao",
	"categoria",
	"status",
	"validade_registro",
	"registro_isento",
]

STATUS_MANUTENCAO_ABERTOS = ("Recebida", "Planejada", "Em andamento", "Aguardando material")
STATUS_COMPRA_ABERTOS = ("Solicitada", "Comprada", "Recebida")


# ---------------------------------------------------------------- utilidades


def _data_br(data) -> str:
	return getdate(data).strftime("%d/%m/%Y") if data else ""


def _plural(n: int, singular: str, plural: str) -> str:
	return f"{n} {singular if n == 1 else plural}"


def _primeiro_nome(nome: str | None) -> str:
	return (nome or "").strip().split(" ")[0]


def _brl(valor: float) -> str:
	inteiro, _, centavos = f"{flt(valor):,.2f}".partition(".")
	return f"R$ {inteiro.replace(',', '.')},{centavos}"


# -------------------------------------------------------------------- perfil


def _perfil(user: str) -> frappe._dict:
	"""Associado de quem está logado (se houver) e os dependentes associados."""
	from gris.api.acessos.permissoes import associado_do_usuario
	from gris.api.responsavel_acesso import get_beneficiarios_associados, get_responsavel_do_usuario

	proprio = associado_do_usuario(user)
	responsavel = get_responsavel_do_usuario(user, incluir_vinculo_do_beneficiario=False)
	dependentes_nomes = [
		n for n in get_beneficiarios_associados(responsavel) if not proprio or n != proprio.name
	]

	nomes = ([proprio.name] if proprio else []) + dependentes_nomes
	pessoas = {}
	if nomes:
		for row in frappe.get_all("Associado", filters={"name": ["in", nomes]}, fields=CAMPOS_PESSOA):
			pessoas[row.name] = row

	return frappe._dict(
		proprio=pessoas.get(proprio.name) if proprio else None,
		dependentes=[pessoas[n] for n in dependentes_nomes if n in pessoas],
		responsavel=responsavel,
	)


# ------------------------------------------------------------------ registro


def _estado_registro(pessoa, hoje) -> frappe._dict:
	validade = getdate(pessoa.validade_registro) if pessoa.validade_registro else None
	if pessoa.registro_isento == "Sim":
		estado, dias = "isento", None
	elif not validade:
		estado, dias = "desconhecido", None
	else:
		dias = (validade - hoje).days
		if dias < 0:
			estado = "vencido"
		elif dias <= JANELA_REGISTRO_DIAS:
			estado = "vence"
		else:
			estado = "valido"
	return frappe._dict(
		associado=pessoa.name,
		nome=pessoa.nome_completo,
		primeiro_nome=_primeiro_nome(pessoa.nome_completo),
		ramo=pessoa.ramo if pessoa.ramo in RAMO_KEY else None,
		ramo_key=RAMO_KEY.get(pessoa.ramo),
		validade=_data_br(validade),
		estado=estado,
		dias=dias,
	)


# ------------------------------------------------------------- contribuições


def _contribuicoes(pessoas: list, varios: bool) -> frappe._dict | None:
	from gris.api.financeiro.contribuicao_portal import preparar_apuracao_para_portal
	from gris.api.financeiro.pagamentos_contribuicao import STATUS_ATRASADO, apurar_associados

	nomes = [p.name for p in pessoas]
	if not nomes:
		return None
	apuracoes = apurar_associados(nomes, 12, incluir_mes_seguinte=True)
	if not apuracoes:
		return None  # ninguém aqui é contribuinte

	itens, links = [], []
	for apuracao in apuracoes:
		preparar_apuracao_para_portal(apuracao)
		for pendente in apuracao["pendentes"]:
			itens.append(
				frappe._dict(
					rotulo=pendente["rotulo"],
					quem=_primeiro_nome(apuracao["nome"]) if varios else "",
					valor=flt(pendente["valor"]),
					atrasada=pendente["status"] == STATUS_ATRASADO,
				)
			)
		if apuracao.get("link_pagamento"):
			links.append(apuracao["link_pagamento"])

	total = round(sum(i.valor for i in itens), 2)
	return frappe._dict(
		total=total,
		total_fmt=_brl(total),
		itens=itens,
		atrasada=any(i.atrasada for i in itens),
		# Um link de pagamento por associado: com mais de um, a pessoa escolhe na página.
		link_pagamento=links[0] if len(links) == 1 else None,
		pagina="/meu_painel/contribuicao" if not varios else "/responsavel/contribuicoes",
	)


# ------------------------------------------------------- tarefas e pedidos


def _tarefas(user: str, hoje) -> list[frappe._dict]:
	from gris.api.gestao_de_tarefas.minhas_tarefas import _listar_tarefas_do_usuario

	tarefas = []
	for t in _listar_tarefas_do_usuario(user, apenas_urgentes=True, limite=20):
		prazo = getdate(t.get("prazo")) if t.get("prazo") else None
		atrasada = t.get("status") == "Atrasado" or bool(prazo and prazo < hoje)
		dias = (prazo - hoje).days if prazo else None
		if atrasada:
			selo = ("destructive", "Atrasada")
		elif dias == 0:
			selo = ("warning", "Hoje")
		elif dias == 1:
			selo = ("warning", "Amanhã")
		else:
			selo = ("warning", f"Em {dias} dias") if dias is not None else ("secondary", t.get("status"))
		tarefas.append(
			frappe._dict(
				name=t.get("name"),
				titulo=t.get("descricao") or "Tarefa sem título",
				quadro=t.get("board_badge_label") or "",
				prazo=_data_br(prazo),
				atrasada=atrasada,
				selo=selo,
				url=f"/gestao_tarefas/tarefas?tarefa={t.get('name')}",
			)
		)
	return tarefas


def _pedidos(user: str) -> list[frappe._dict]:
	pedidos = []
	for m in frappe.get_all(
		"Solicitacao de Manutencao",
		filters={"solicitante": user, "status": ["in", list(STATUS_MANUTENCAO_ABERTOS)]},
		fields=["name", "titulo", "status", "data_prevista"],
		order_by="modified desc",
		limit_page_length=5,
	):
		detalhe = "Pedido de manutenção"
		if m.data_prevista:
			detalhe += f" · previsto {getdate(m.data_prevista).strftime('%d/%m')}"
		pedidos.append(
			frappe._dict(
				icone="wrench",
				titulo=m.titulo or m.name,
				detalhe=detalhe,
				status=m.status,
				url="/manutencao/acompanhamento",
			)
		)
	for c in frappe.get_all(
		"Solicitacao de Compra",
		filters={"solicitante": user, "status": ["in", list(STATUS_COMPRA_ABERTOS)]},
		fields=["name", "ramo", "status", "data_solicitacao"],
		order_by="modified desc",
		limit_page_length=5,
	):
		pedidos.append(
			frappe._dict(
				icone="shopping-cart",
				titulo=f"Pedido de compra {c.name}",
				detalhe=" · ".join(
					p
					for p in (
						c.ramo,
						f"pedido em {getdate(c.data_solicitacao).strftime('%d/%m')}"
						if c.data_solicitacao
						else "",
					)
					if p
				),
				status=c.status,
				url="/compras",
			)
		)
	return pedidos


def _sugestoes_aguardando(user: str) -> list[frappe._dict]:
	return frappe.get_all(
		"Sugestao ou Problema",
		filters={"solicitante": user, "aguardando_esclarecimento": 1},
		fields=["name", "titulo"],
		order_by="modified desc",
		limit_page_length=5,
	)


# -------------------------------------------------------------------- agenda


def _sem_data_no_fim(titulo: str | None) -> str:
	"""Tira o " — 05/12/2026" do fim: a agenda e o destaque já mostram a data."""
	return re.sub(r"\s*[\u2014\u2013-]\s*\d{2}/\d{2}/\d{4}\s*$", "", titulo or "").strip()


def _agenda(secoes: set[str], dirigente: bool, hoje) -> list[frappe._dict]:
	fim = add_days(hoje, JANELA_AGENDA_DIAS)
	alvo = {s for s in secoes if s}
	if dirigente:
		alvo.add("Diretoria")

	eventos = []
	for ev in frappe.get_all(
		"Calendario",
		filters={"inicio": ["between", [f"{hoje} 00:00:00", f"{fim} 23:59:59"]], "sem_atividade": 0},
		fields=["name", "atividade", "inicio", "termino", "local", "secao", "abertura_geral"],
		order_by="inicio asc",
		limit_page_length=200,
	):
		if not (ev.abertura_geral or (ev.secao and ev.secao in alvo)):
			continue
		inicio = get_datetime(ev.inicio)
		detalhe = [inicio.strftime("%Hh%M").replace("h00", "h")]
		if ev.local:
			detalhe.append(ev.local)
		eventos.append(
			frappe._dict(
				data=inicio.date(),
				hora=inicio,
				titulo=ev.atividade or "Atividade",
				detalhe=" · ".join(detalhe),
				tag=ev.secao if ev.secao and not ev.abertura_geral else "Grupo",
				url="/calendario",
				tipo="atividade",
				local=ev.local,
			)
		)

	for a in frappe.get_all(
		"Assembleia",
		filters={"data": [">=", hoje], "edital_publicado": 1},
		fields=["name", "titulo", "tipo", "data", "hora_primeira_convocacao", "local"],
		order_by="data asc",
		limit_page_length=2,
	):
		detalhe = []
		if a.hora_primeira_convocacao:
			detalhe.append(str(a.hora_primeira_convocacao)[:5].replace(":00", "h").replace(":", "h"))
		if a.local:
			detalhe.append(a.local)
		hora = (
			get_datetime(f"{getdate(a.data)} {a.hora_primeira_convocacao}")
			if a.hora_primeira_convocacao
			else None
		)
		eventos.append(
			frappe._dict(
				data=getdate(a.data),
				hora=hora,
				titulo=_sem_data_no_fim(a.titulo) or f"Assembleia {(a.tipo or '').lower()}".strip(),
				detalhe=" · ".join(detalhe) or "Edital publicado",
				tag="Assembleia",
				url="/assembleias",
				tipo="assembleia",
				local=a.local,
			)
		)

	for f in frappe.get_all(
		"Festa",
		filters={"status": "Em andamento", "data_limite_vendas": [">=", hoje]},
		fields=["name", "nome_festa", "data_limite_vendas"],
		order_by="data_limite_vendas asc",
		limit_page_length=2,
	):
		eventos.append(
			frappe._dict(
				data=getdate(f.data_limite_vendas),
				hora=None,
				titulo="Último dia de venda de convites",
				detalhe=f.nome_festa or "Festa",
				tag="Festa",
				url="/festas",
				tipo="festa",
				local=None,
			)
		)

	eventos.sort(key=lambda e: (e.data, e.hora or get_datetime(f"{e.data} 23:59:59")))
	for e in eventos:
		e.dia = e.data.day
		e.dia_semana = DIAS_CURTOS[e.data.weekday()]
	return eventos[:6]


def _hora_curta(valor) -> str:
	"""9h, 14h30."""
	return f"{valor.hour}h{valor.minute:02d}" if valor.minute else f"{valor.hour}h"


def _quando(inicio, hoje, com_hora: bool = True) -> str:
	""" "Hoje, 14h", "Amanhã, 9h30" ou "sáb., 12 de dez., 14h"."""
	dia = inicio.date()
	if dia == hoje:
		quando = "Hoje"
	elif dia == add_days(hoje, 1):
		quando = "Amanhã"
	else:
		quando = f"{DIAS_CURTOS[dia.weekday()]}., {dia.day} de {MESES[dia.month - 1][:3]}."
	# Atividade de dia inteiro é gravada à meia-noite: hora nenhuma é melhor que "0h".
	if com_hora and (inicio.hour or inicio.minute):
		quando += ", " + _hora_curta(inicio)
	return quando


def _atividade_regular() -> frappe._dict:
	"""Dia, horário e lugar da atividade de sempre, da `Definicao da UEL`."""
	uel = frappe.get_single("Definicao da UEL")
	inicio = get_time(uel.get("horário_de_início")) if uel.get("horário_de_início") else None
	termino = get_time(uel.get("horário_de_término")) if uel.get("horário_de_término") else None
	endereco = ", ".join(p for p in (uel.rua, uel.numero) if p)
	return frappe._dict(
		dia=DIA_DA_SEMANA.get(uel.dia_de_atividade, DIA_DE_ATIVIDADE_PADRAO),
		inicio=inicio,
		termino=termino,
		local=f"Sede, {endereco}" if endereco else "Sede",
	)


def _evento_importa(ev, alvo: set[str]) -> bool:
	"""Atividade do calendário que diz respeito a quem está vendo.

	Sem seção nenhuma (quem não é associado nem responsável), vale o calendário inteiro.
	"Sem atividade" sem seção é do grupo todo (feriado, recesso).
	"""
	if ev.sem_atividade:
		return not ev.secao or ev.secao in alvo or not alvo
	return bool(ev.abertura_geral or ev.secao in alvo or not alvo)


def _proxima_atividade(alvo: set[str], hoje, agora) -> frappe._dict:
	"""O que vai no destaque da página inicial.

	A atividade de sempre (dia e horário da `Definicao da UEL`, na sede) é o padrão; o
	`Calendario` só registra o que foge dele. Então, a cada dia de atividade: se uma
	atividade do calendário cobre o dia, ela é a atividade; se só há "sem atividade", o
	dia fica vazio; senão, é atividade em sede. Atividade do calendário em outro dia da
	semana também conta, e vence se vier antes.
	"""
	regular = _atividade_regular()
	fim = add_days(hoje, JANELA_PROXIMA_DIAS)
	eventos = [
		ev
		for ev in frappe.get_all(
			"Calendario",
			filters={
				"inicio": ["<=", f"{fim} 23:59:59"],
				"termino": [">=", f"{hoje} 00:00:00"],
			},
			fields=["atividade", "inicio", "termino", "local", "secao", "sem_atividade", "abertura_geral"],
			order_by="inicio asc",
			limit_page_length=500,
		)
		if _evento_importa(ev, alvo)
	]
	for ev in eventos:
		ev.inicio = get_datetime(ev.inicio)
		ev.termino = get_datetime(ev.termino or ev.inicio)

	def cobre(ev, dia) -> bool:
		return ev.inicio.date() <= dia <= ev.termino.date()

	# Cada ocorrência: (início, título, local, vazia?)
	ocorrencias = [
		(ev.inicio, ev.atividade or "Atividade", ev.local, False)
		for ev in eventos
		if not ev.sem_atividade and ev.termino >= agora
	]
	dia = add_days(hoje, (regular.dia - hoje.weekday()) % 7)
	while dia <= fim:
		inicio = get_datetime(f"{dia} {regular.inicio}") if regular.inicio else get_datetime(dia)
		termino = (
			get_datetime(f"{dia} {regular.termino}") if regular.termino else get_datetime(f"{dia} 23:59:59")
		)
		do_dia = [ev for ev in eventos if cobre(ev, dia)]
		if termino >= agora and not any(not ev.sem_atividade for ev in do_dia):
			vazia = any(ev.sem_atividade for ev in do_dia)
			ocorrencias.append((inicio, "Atividade em sede", regular.local, vazia))
		dia = add_days(dia, 7)

	ocorrencias.sort(key=lambda o: o[0])
	if not ocorrencias:
		return None

	inicio, titulo, local, vazia = ocorrencias[0]
	if vazia:
		volta = next((o for o in ocorrencias if not o[3]), None)
		return frappe._dict(
			vazia=True,
			titulo="Sem atividade esta semana",
			quando=f"Volta {_quando(volta[0], hoje).lower()}" if volta else "",
			local=volta[2] if volta else None,
		)
	return frappe._dict(vazia=False, titulo=titulo, quando=_quando(inicio, hoje), local=local)


# ---------------------------------------------------------------- do grupo


def _grupo(hoje) -> list[frappe._dict]:
	"""Números do grupo que pedem ação, só para quem acessa o módulo."""
	itens = []
	if user_has_access("/associados/lista"):
		vencendo = frappe.db.count(
			"Associado",
			{
				"status_no_grupo": "Ativo",
				"registro_isento": ["!=", "Sim"],
				"validade_registro": ["between", [hoje, add_days(hoje, JANELA_REGISTRO_DIAS)]],
			},
		)
		if vencendo:
			itens.append(
				frappe._dict(
					sev="warning",
					titulo=f"{_plural(vencendo, 'registro vence', 'registros vencem')} nos próximos 30 dias",
					detalhe="Veja quem precisa renovar",
					url="/associados/lista",
				)
			)
	if user_has_access("/financeiro/contribuicoes"):
		atraso = frappe.db.sql(
			"""
			select count(*), coalesce(sum(valor), 0)
			from `tabPagamento Contribuicao Mensal`
			where status = %s
			""",
			("Atrasado",),
		)[0]
		if cint(atraso[0]):
			itens.append(
				frappe._dict(
					sev="destructive",
					titulo=f"{_plural(cint(atraso[0]), 'contribuição em atraso', 'contribuições em atraso')} no grupo",
					detalhe=f"{_brl(atraso[1])} no total",
					url="/financeiro/contribuicoes",
				)
			)
	if user_has_access("/compras"):
		aguardando = frappe.get_all(
			"Solicitacao de Compra",
			filters={"status": "Solicitada"},
			fields=["data_solicitacao"],
			order_by="data_solicitacao asc",
			limit_page_length=0,
		)
		if aguardando:
			mais_antigo = aguardando[0].data_solicitacao
			itens.append(
				frappe._dict(
					sev="warning",
					titulo=f"{_plural(len(aguardando), 'pedido de compra aguardando', 'pedidos de compra aguardando')}",
					detalhe=f"O mais antigo é de {getdate(mais_antigo).strftime('%d/%m')}"
					if mais_antigo
					else "",
					url="/compras",
				)
			)
	return itens


# ----------------------------------------------------------------- atalhos


def modulos_acessiveis(user: str | None = None) -> list[frappe._dict]:
	"""Módulos de primeiro nível que a pessoa acessa, na ordem da barra lateral."""
	modulos = []
	for item in build_sidebar(user):
		path = item.get("path")
		if not path or path == "/inicio":
			continue
		filhos = item.get("children") or []
		modulos.append(
			frappe._dict(
				chave=path.strip("/"),
				rotulo=item.get("label"),
				icone=PORTAL_MODULE_ICON_MAP.get(path, "layout-grid"),
				url=(filhos[0].get("path") if filhos else path),
			)
		)
	return modulos


def _atalhos_salvos(user: str) -> list[str] | None:
	valor = frappe.defaults.get_user_default(CHAVE_ATALHOS, user=user)
	if not valor:
		return None
	try:
		lista = json.loads(valor)
	except (TypeError, ValueError):
		return None
	return [c for c in lista if isinstance(c, str)]


@frappe.whitelist(methods=["POST"])
def salvar_atalhos(modulos: list[str] | str) -> dict[str, Any]:
	"""Grava os módulos fixados na página inicial (até oito, na ordem dada)."""
	user = frappe.session.user
	if not user or user == "Guest":
		frappe.throw(_("Entre no portal para salvar seus atalhos."), frappe.PermissionError)
	if isinstance(modulos, str):
		try:
			modulos = json.loads(modulos)
		except ValueError:
			frappe.throw(_("Lista de atalhos inválida."))
	if not isinstance(modulos, list):
		frappe.throw(_("Lista de atalhos inválida."))

	permitidos = {m.chave for m in modulos_acessiveis(user)}
	escolhidos = []
	for chave in modulos:
		if isinstance(chave, str) and chave in permitidos and chave not in escolhidos:
			escolhidos.append(chave)
	escolhidos = escolhidos[:MAX_ATALHOS]
	frappe.defaults.set_user_default(CHAVE_ATALHOS, json.dumps(escolhidos), user=user)
	return {"ok": True, "atalhos": escolhidos}


# ------------------------------------------------------------------- painel


def montar_painel(user: str | None = None) -> frappe._dict:
	user = user or frappe.session.user
	hoje = getdate(nowdate())
	perfil = _perfil(user)
	pessoas = ([perfil.proprio] if perfil.proprio else []) + perfil.dependentes
	varios = len(pessoas) > 1

	registro = [_estado_registro(p, hoje) for p in pessoas]
	for r in registro:
		r.rotulo = "Você" if perfil.proprio and r.associado == perfil.proprio.name else r.primeiro_nome

	contribuicoes = _contribuicoes(pessoas, varios)
	tarefas = _tarefas(user, hoje)
	pedidos = _pedidos(user)
	sugestoes = _sugestoes_aguardando(user)

	secoes = {p.secao for p in pessoas if p.secao}
	dirigente = bool(perfil.proprio and perfil.proprio.categoria == "Dirigente")
	agenda = _agenda(secoes, dirigente, hoje)
	alvo = secoes | ({"Diretoria"} if dirigente else set())

	# "Precisa da sua atenção": o que vence, atrasa ou espera resposta, vermelho primeiro.
	atencao = []
	pagina_ficha = "/meu_painel/minha_ficha"
	for r in registro:
		sujeito = "Seu registro" if r.rotulo == "Você" else f"Registro de {r.primeiro_nome}"
		url = pagina_ficha if r.rotulo == "Você" else "/responsavel"
		if r.estado == "vencido":
			atencao.append(
				frappe._dict(
					sev="destructive",
					titulo=f"{sujeito} venceu há {_plural(-r.dias, 'dia', 'dias')}",
					detalhe=f"Venceu em {r.validade} · renove no SIGUE",
					url=url,
				)
			)
		elif r.estado == "vence":
			quando = "hoje" if r.dias == 0 else f"em {_plural(r.dias, 'dia', 'dias')}"
			atencao.append(
				frappe._dict(
					sev="warning",
					titulo=f"{sujeito} vence {quando}",
					detalhe=f"{r.validade} · renove no SIGUE",
					url=url,
				)
			)
	if contribuicoes and contribuicoes.itens:
		atrasadas = [i for i in contribuicoes.itens if i.atrasada]
		if atrasadas:
			item = atrasadas[0]
			quem = f" de {item.quem}" if item.quem else ""
			titulo = (
				f"Contribuição de {item.rotulo}{quem} em atraso"
				if len(atrasadas) == 1
				else f"{len(atrasadas)} contribuições em atraso"
			)
			atencao.append(
				frappe._dict(
					sev="destructive",
					titulo=titulo,
					detalhe=_brl(sum(i.valor for i in atrasadas)),
					url=contribuicoes.pagina,
				)
			)
	atrasadas_t = [t for t in tarefas if t.atrasada]
	if len(atrasadas_t) > 2:
		# Muitas atrasadas viram um item só: a lista de atenção não vira a lista de tarefas.
		atencao.append(
			frappe._dict(
				sev="destructive",
				titulo=f"{len(atrasadas_t)} tarefas atrasadas",
				detalhe=f"A mais antiga: {atrasadas_t[0].titulo}",
				url="/gestao_tarefas/tarefas",
			)
		)
	else:
		for t in atrasadas_t:
			atencao.append(
				frappe._dict(
					sev="destructive",
					titulo=f"Tarefa atrasada: {t.titulo}",
					detalhe=" · ".join(p for p in (t.quadro, f"prazo era {t.prazo}" if t.prazo else "") if p),
					url=t.url,
				)
			)
	for s in sugestoes:
		atencao.append(
			frappe._dict(
				sev="warning",
				titulo="Sugestão aguardando sua resposta",
				detalhe=s.titulo or s.name,
				url="/sugestoes",
			)
		)
	atencao.extend(_grupo(hoje))
	atencao.sort(key=lambda a: 0 if a.sev == "destructive" else 1)

	modulos = modulos_acessiveis(user)
	por_chave = {m.chave: m for m in modulos}
	salvos = _atalhos_salvos(user)
	fixados = [c for c in (salvos if salvos is not None else []) if c in por_chave]
	if salvos is None:
		fixados = [m.chave for m in modulos[:MAX_ATALHOS]]
	urgentes = sum(1 for t in tarefas if t.atrasada or t.selo[1] in ("Hoje", "Amanhã"))
	contadores = {"gestao_tarefas": urgentes}

	nome = (frappe.db.get_value("User", user, "first_name") or "").strip()
	if not nome and perfil.proprio:
		nome = _primeiro_nome(perfil.proprio.nome_completo)

	agora = now_datetime()
	saudacao = "Bom dia" if agora.hour < 12 else "Boa tarde" if agora.hour < 18 else "Boa noite"

	return frappe._dict(
		nome=nome or "",
		saudacao=saudacao,
		data_extenso=f"{DIAS_SEMANA[hoje.weekday()]}, {hoje.day} de {MESES[hoje.month - 1]}",
		proximo=_proxima_atividade(alvo, hoje, now_datetime()),
		atencao=atencao,
		agenda=agenda,
		registro=registro,
		registro_pendente=any(r.estado in ("vencido", "vence") for r in registro),
		contribuicoes=contribuicoes,
		tarefas=tarefas,
		pedidos=pedidos,
		modulos=modulos,
		atalhos=[por_chave[c] for c in fixados],
		atalhos_chaves=fixados,
		contadores=contadores,
		max_atalhos=MAX_ATALHOS,
		mascote="sad" if any(r.estado == "vencido" for r in registro) else ("idea" if atencao else "excited"),
	)
