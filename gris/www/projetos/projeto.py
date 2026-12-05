"""Casa do projeto: a mesma página em qualquer status.

Os dados vêm de `gris.api.gestao_de_projetos.pagina.get_projeto_pagina_data` (fase,
próximo passo de quem está olhando, permissões e abas). Aqui só se formata o que o
template mostra: datas, linha do ciclo, Gantt de leitura, pessoas, reuniões e histórico.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import cint, escape_html, get_datetime, get_fullname, getdate, now_datetime, nowdate

from gris.api.gestao_de_projetos.ods import ods_com_imagem
from gris.api.gestao_de_projetos.pagina import get_projeto_pagina_data
from gris.api.gestao_de_projetos.rotas import url_projeto
from gris.api.portal_access import enrich_context, user_has_access
from gris.gestao_de_projetos.doctype.projeto import projeto as P

no_cache = 1

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
ROTULOS_FASE = ["Rascunho", "Aprovação", "Execução", "Encerramento", "Concluído"]
ROTULOS_ABA = {
	"resumo": "Resumo",
	"tarefas": "Tarefas",
	"reunioes": "Reuniões",
	"pessoas": "Pessoas",
	"avaliacao": "Avaliação",
	"historico": "Histórico",
}
#: tipo do evento → (ícone Lucide, tom do marcador)
EVENTOS = {
	P.EVENTO_ENVIO: ("send", ""),
	P.EVENTO_REENVIO: ("send", ""),
	P.EVENTO_APROVACAO_ETAPA: ("check", "ok"),
	P.EVENTO_APROVADO: ("badge-check", "ok"),
	P.EVENTO_AJUSTES: ("message-square", "warn"),
	P.EVENTO_INICIO: ("play", ""),
	P.EVENTO_ENCERRAMENTO: ("flag", ""),
	P.EVENTO_CONCLUSAO: ("circle-check", "ok"),
	P.EVENTO_CANCELAMENTO: ("octagon-x", "bad"),
	"criacao": ("file-text", ""),
}
#: Campos da avaliação geral, na ordem da tela.
CAMPOS_AVALIACAO_GERAL = [
	("o_que_funcionou_bem_na_dinamica_da_equipe", "O que funcionou bem na equipe?"),
	("o_que_nao_funcionou_na_dinamica_da_equipe", "O que não funcionou?"),
	("maior_aprendizado_gerado", "Qual foi o maior aprendizado?"),
	("impacto_gerado_para_comunidade", "Que impacto o projeto teve na comunidade?"),
	("pontos_positivos_adicionais", "Outros pontos positivos"),
	("pontos_de_melhoria_adicionais", "Outros pontos de melhoria"),
]
OPCOES_OBJETIVO = [("Completamente", "Sim"), ("Parcialmente", "Em parte"), ("Nao", "Não")]


def get_context(context):
	# Requisições dos assets co-localizados não trazem o projeto.
	request_path = (getattr(frappe.local, "request", None) and frappe.local.request.path) or ""
	if request_path.endswith((".css", ".js")):
		return context

	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/projetos/projeto"
		raise frappe.Redirect

	context.active_link = "/projetos/visao_geral"
	enrich_context(context, "/projetos/projeto")
	if not user_has_access("/projetos/projeto"):
		frappe.throw(_("Você não tem permissão para acessar esta página."), frappe.PermissionError)

	projeto_name = (frappe.form_dict.get("projeto") or "").strip()
	if not projeto_name or not frappe.db.exists("Projeto", projeto_name):
		context.nao_encontrado = True
		context.title = _("Projeto não encontrado")
		return context

	pg = get_projeto_pagina_data(projeto_name)
	pj = pg["projeto"]
	titulo = (pj.get("nome_do_projeto") or "").strip() or projeto_name

	aba = (frappe.form_dict.get("aba") or "").strip()
	if aba not in pg["abas"]:
		aba = pg["aba_padrao"]

	context.title = titulo
	context.titulo = titulo
	context.pg = pg
	context.pj = pj
	context.perm = pg["permissoes"]
	context.passo = pg["proximo_passo"]
	context.primeiro_nome = (get_fullname(frappe.session.user) or "").split(" ")[0]
	context.ciclo = _ciclo(pg["fase"], pg["aprovacao"], pg["etapa"])
	context.fatos = _fatos(pg)
	context.ods_do_projeto = ods_com_imagem([row.get("ods") for row in pj.get("ods") or []])
	context.pessoas = _pessoas(pj.get("envolvidos") or [])
	context.grupos_pessoas = _grupos_de_pessoas(context.pessoas)
	# ?pessoa=<idx> reabre o cartão da pessoa depois de uma ação (ex.: mudar a avaliação).
	pessoa = frappe.form_dict.get("pessoa")
	context.pessoa_aberta = (
		cint(pessoa) if pessoa not in (None, "") and cint(pessoa) < len(context.pessoas) else None
	)
	context.gantt = _gantt(pj.get("cronograma") or [], pg["fase"])
	context.reunioes = _reunioes(pj.get("reunioes") or [])
	context.historico = _historico(pg["historico"])
	context.abas = [{"chave": a, "rotulo": ROTULOS_ABA[a]} for a in pg["abas"]]
	context.aba_atual = aba
	context.aba_indice = pg["abas"].index(aba) + 1
	context.avaliacao = _avaliacao(pg.get("avaliacao"))
	context.campos_avaliacao_geral = CAMPOS_AVALIACAO_GERAL
	context.opcoes_objetivo = OPCOES_OBJETIVO
	context.avaliadores_convidados = [p for p in context.pessoas if p["avalia"]]
	context.url_projeto = url_projeto(projeto_name)
	context.data_curta = _data_curta
	context.data = _data
	# Vai dentro de <script>: "<" escapado impede que um nome com "</script>" feche a tag.
	context.dados_js = json.dumps(_dados_js(pg, context), default=str).replace("<", "\\u003c")
	opcoes = pg.get("opcoes_de_pessoa") or {}
	context.itens_associados = _itens_de_select(opcoes.get("associados"))
	context.itens_responsaveis = _itens_de_select(opcoes.get("responsaveis"))
	context.portal_breadcrumbs = [
		{"label": "Projetos", "url": "/projetos/visao_geral"},
		{"label": titulo},
	]
	return context


# ---------------------------------------------------------------------------
# Formatação
# ---------------------------------------------------------------------------


def _data(valor) -> str:
	return getdate(valor).strftime("%d/%m/%Y") if valor else ""


def _data_curta(valor) -> str:
	return getdate(valor).strftime("%d/%m") if valor else ""


def _iniciais(nome: str) -> str:
	partes = [p for p in (nome or "").split() if len(p) > 2 or p[:1].isupper()]
	if not partes:
		return "?"
	return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


def _periodo(inicio, termino) -> str:
	if not inicio or not termino:
		return _data(inicio or termino) or "Sem datas"
	a, b = _data(inicio), _data(termino)
	return f"{a[:5]} → {b}" if a[6:] == b[6:] else f"{a} → {b}"


def _ciclo(fase: int, aprovacao: dict, etapa: str) -> list[dict]:
	etapas = aprovacao.get("stages") or []
	atual = next((i for i, s in enumerate(etapas, start=1) if s.get("is_current")), None)
	itens = []
	for i, rotulo in enumerate(ROTULOS_FASE):
		estado = "" if fase < 0 else "feito" if i < fase else "atual" if i == fase else ""
		sub = ""
		if i == 1 and etapas:
			if etapa == "aprovacao" and atual:
				sub = _("Etapa {0} de {1}").format(atual, len(etapas))
			elif fase > 1:
				sub = _("{0} de {0}").format(len(etapas))
		itens.append({"rotulo": rotulo, "estado": estado, "sub": sub, "numero": i + 1})
	return itens


def _fatos(pg: dict) -> list[dict]:
	pj = pg["projeto"]
	fase = pg["fase"]
	termino = pj.get("data_de_termino")
	nota, tom = "", ""
	if pg["etapa"] in ("execucao", "encerramento") and termino:
		faltam = (getdate(termino) - getdate(nowdate())).days
		nota, tom = (
			(_("faltam {0} dias").format(faltam), "")
			if faltam >= 0
			else (_("terminou há {0} dias").format(-faltam), "ambar")
		)
	envolvidos = pj.get("envolvidos") or []
	aprovam = sum(1 for e in envolvidos if cint(e.get("aprovador")))
	fatos = [
		{
			"icone": "calendar-days",
			"rotulo": _("Período"),
			"valor": _periodo(pj.get("data_de_inicio"), termino),
			"nota": nota,
			"tom": tom,
		},
		{
			"icone": "users",
			"rotulo": _("Pessoas"),
			"valor": str(len(envolvidos)),
			"nota": _("{0} aprovam").format(aprovam) if aprovam else "",
		},
	]
	tarefas = pg["tarefas"]
	if fase >= 2 and pg["etapa"] != "aprovado" and tarefas["total"]:
		fatos.append(
			{
				"icone": "list-checks",
				"rotulo": _("Tarefas"),
				"valor": _("{0} de {1}").format(tarefas["concluidas"], tarefas["total"]),
				"nota": (
					_("1 atrasada")
					if tarefas["atrasadas"] == 1
					else _("{0} atrasadas").format(tarefas["atrasadas"])
				)
				if tarefas["atrasadas"]
				else _("concluídas"),
				"tom": "vermelho" if tarefas["atrasadas"] else "",
			}
		)
	else:
		fatos.append(
			{
				"icone": "target",
				"rotulo": _("Objetivos"),
				"valor": str(len(pj.get("objetivos") or [])),
				"nota": _("{0} etapas no cronograma").format(len(pj.get("cronograma") or [])),
			}
		)
	link = pj.get("link_pasta_google_drive") or ""
	fatos.append(
		{
			"icone": "folder-open",
			"rotulo": _("Pasta no Drive"),
			"valor": "" if link else _("Sendo criada"),
			"link": link,
		}
	)
	return fatos


PAPEIS = [
	("coordenador", "Coordena"),
	("padrinho_orientador", "Padrinho"),
	("aprovador", "Aprova"),
	("participa_avaliacao", "Avalia"),
]


ORIGEM_DO_APROVADOR = {
	P.APPROVER_ORIGIN_DIRETOR: "Diretoria",
	P.APPROVER_ORIGIN_CHEFE_SECAO: "Chefe de seção",
	P.APPROVER_ORIGIN_MANUAL: "Aprova",
}

GRUPOS_DE_PESSOAS = [("coordenacao", "Coordenação"), ("aprovacao", "Aprovação"), ("equipe", "Equipe")]


def _telefone_legivel(digitos: str) -> str:
	"""(11) 91234-5678 a partir dos dígitos; sem o 55 do país."""
	if digitos.startswith("55") and len(digitos) in (12, 13):
		digitos = digitos[2:]
	if len(digitos) == 11:
		return f"({digitos[:2]}) {digitos[2:7]}-{digitos[7:]}"
	if len(digitos) == 10:
		return f"({digitos[:2]}) {digitos[2:6]}-{digitos[6:]}"
	return digitos


def _pessoas(envolvidos: list[dict]) -> list[dict]:
	pessoas = []
	for idx, e in enumerate(envolvidos):
		nome = e.get("nome") or e.get("email") or _("Sem nome")
		telefone = "".join(ch for ch in (e.get("telefone") or "") if ch.isdigit())
		coordena, aprova, padrinho = (
			cint(e.get(c)) for c in ("coordenador", "aprovador", "padrinho_orientador")
		)
		avalia = bool(cint(e.get("participa_avaliacao")))
		fixo = aprova or coordena
		grupo = "coordenacao" if coordena else "aprovacao" if (aprova or padrinho) else "equipe"
		papel = (
			_("Padrinho ou orientador")
			if padrinho
			else ORIGEM_DO_APROVADOR.get(e.get("origem_regra_aprovador") or "", _("Aprova"))
			if aprova
			else ""
		)
		detalhe = [d for d in (e.get("funcao") or papel,) if d]
		if avalia:
			detalhe.append(_("recebe a avaliação"))
		pessoas.append(
			{
				"idx": idx,
				"nome": nome,
				"iniciais": _iniciais(nome),
				"funcao": e.get("funcao") or "",
				"grupo": grupo,
				"linha2": " · ".join(detalhe),
				"papeis": [rotulo for campo, rotulo in PAPEIS if cint(e.get(campo))] or [_("Equipe")],
				"email": e.get("email") or "",
				"telefone": _telefone_legivel(telefone) if telefone else "",
				"whatsapp": ("55" + telefone if len(telefone) in (10, 11) else telefone) if telefone else "",
				"removivel": not fixo and cint(e.get("permite_remover") if "permite_remover" in e else 1),
				"avalia": avalia,
			}
		)
	return pessoas


def _grupos_de_pessoas(pessoas: list[dict]) -> list[dict]:
	grupos = []
	for chave, rotulo in GRUPOS_DE_PESSOAS:
		membros = [p for p in pessoas if p["grupo"] == chave]
		if membros:
			grupos.append({"chave": chave, "rotulo": rotulo, "pessoas": membros})
	return grupos


def _gantt(cronograma: list[dict], fase: int) -> dict | None:
	linhas = [r for r in cronograma if r.get("data_inicio") and r.get("data_termino")]
	if not linhas:
		return None
	inicios = [getdate(r["data_inicio"]) for r in linhas]
	fins = [getdate(r["data_termino"]) for r in linhas]
	a, b = min(inicios), max(fins)
	comeco = a.replace(day=1)
	n_meses = (b.year - comeco.year) * 12 + b.month - comeco.month + 1
	ano_fim, mes_fim = comeco.year + (comeco.month - 1 + n_meses) // 12, (comeco.month - 1 + n_meses) % 12 + 1
	fim = comeco.replace(year=ano_fim, month=mes_fim)
	total = (fim - comeco).days or 1
	hoje = getdate(nowdate())
	pos = lambda d: round((d - comeco).days / total * 100, 2)  # noqa: E731

	meses = []
	for i in range(n_meses):
		mes = (comeco.month - 1 + i) % 12
		ano = comeco.year + (comeco.month - 1 + i) // 12
		meses.append(f"{MESES[mes]}/{str(ano)[2:]}" if i == 0 or mes == 0 else MESES[mes])

	return {
		"n_meses": n_meses,
		"meses": meses,
		"linhas": [
			{
				"tarefa": r.get("tarefa") or "",
				"esquerda": pos(getdate(r["data_inicio"])),
				"largura": max(
					round(
						((getdate(r["data_termino"]) - getdate(r["data_inicio"])).days + 1) / total * 100, 2
					),
					1,
				),
				"periodo": f"{_data_curta(r['data_inicio'])} a {_data_curta(r['data_termino'])}",
				"feita": fase >= 3 or (fase == 2 and getdate(r["data_termino"]) < hoje),
			}
			for r in linhas
		],
		"hoje": pos(hoje) if fase >= 2 and comeco <= hoje < fim else None,
	}


def _reunioes(reunioes: list[dict]) -> dict:
	agora = now_datetime()
	itens = []
	for r in reunioes:
		if not r.get("data_hora"):
			continue
		quando = get_datetime(r["data_hora"])
		itens.append(
			{
				"name": r.get("name"),
				"dia": quando.strftime("%d"),
				"mes": MESES[quando.month - 1],
				"hora": quando.strftime("%H:%M"),
				"data": quando.strftime("%d/%m/%Y"),
				"titulo": r.get("descricao") or _("Reunião"),
				"tem_ata": bool((r.get("ata") or "").strip()),
				"futura": quando >= agora,
				"ordem": quando,
			}
		)
	proximas = sorted((i for i in itens if i["futura"]), key=lambda i: i["ordem"])
	anteriores = sorted((i for i in itens if not i["futura"]), key=lambda i: i["ordem"], reverse=True)
	return {"proximas": proximas, "anteriores": anteriores}


def _historico(itens: list[dict]) -> list[dict]:
	saida = []
	for item in itens:
		icone, tom = EVENTOS.get(item["tipo"], ("history", ""))
		saida.append(
			{
				"icone": icone,
				"tom": tom,
				"texto": item.get("texto") or "",
				"por": item.get("por") or "",
				"data": _data(item.get("quando")),
			}
		)
	return saida


def _avaliacao(av: dict | None) -> dict | None:
	if not av:
		return None
	numero = lambda v: "" if v is None else f"{v:.1f}".replace(".", ",")  # noqa: E731
	return {
		**av,
		"resultado_txt": numero(av.get("resultado_medio")),
		"satisfacao_txt": numero(av.get("satisfacao_media")),
		"individuais_view": [
			{
				**i,
				"iniciais": _iniciais(i.get("avaliador") or ""),
				"respondeu": bool(i.get("avaliacao_concluida")),
			}
			for i in av.get("individuais") or []
		],
	}


def _itens_de_select(opcoes: list[dict] | None) -> list[dict]:
	"""Itens da macro `select`, que imprime o rótulo sem escapar. Começa vazio: sem isso o
	Basecoat marca a primeira pessoa da lista sozinho."""
	itens = [{"value": "", "label": _("Escolha…")}]
	for o in opcoes or []:
		itens.append({"value": escape_html(o.get("value") or ""), "label": escape_html(o.get("label") or "")})
	return itens


def _dados_js(pg: dict, context) -> dict:
	"""O mínimo que o JS da página precisa para agir (nada de dado pessoal além da equipe)."""
	pj = pg["projeto"]
	av = pg.get("avaliacao") or {}
	return {
		"projeto": pj["name"],
		"status": pj["status"],
		"etapa": pg["etapa"],
		"permissoes": pg["permissoes"],
		"encerramento": pg["encerramento"],
		# Lista completa (com contato) só para quem edita a equipe; o resto vê a aba Pessoas.
		"envolvidos": (pj.get("envolvidos") or []) if pg["permissoes"]["pode_editar_execucao"] else [],
		"tarefas": pj.get("tarefas") or [],
		"reunioes": pj.get("reunioes") or [],
		"responsavel_options": pg.get("responsavel_options") or [],
		"individuais": av.get("individuais") or [],
		"objetivos_atingidos": av.get("objetivos_atingidos") or [],
		"usuario": frappe.session.user,
		"usuario_nome": get_fullname(frappe.session.user),
	}
