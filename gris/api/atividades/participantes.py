"""Lista de participantes de uma atividade do calendário.

A geração parte das **seções elegíveis** (por padrão, as seções da atividade):

- entram os Associados ativos cuja ``secao`` normalizada está nas elegíveis; beneficiário
  vai para a categoria "Beneficiário" e os demais para "Escotista";
- **adulto** é todo associado que não é da categoria Beneficiário, qualquer que seja a idade
  (pioneiro de 19 anos é jovem; escotista de 17 é adulto); responsável é sempre adulto;
- o adulto também entra pelo **ramo**: o campo ``secao`` dos escotistas costuma trazer o nome
  genérico ("Alcateia") e o da atividade o nome próprio ("Bagheera"); por isso o adulto com
  ``ramo`` igual ao ramo de uma seção elegível (o ramo mais comum entre os beneficiários ativos
  dela) entra nessa seção. "Não se aplica" não casa;
- a pseudo-seção "Diretoria" são os Associados ativos da categoria Dirigente;
- "Todo o grupo" são todos os Associados ativos com seção, mais a Diretoria e os adultos com ramo;
- com "responsáveis participam" (configurado na cobrança), entra também o primeiro
  responsável de cada beneficiário participante, na categoria "Responsável";
- com a cobrança ligada, as seções elegíveis, "responsáveis participam" e as categorias vêm do
  ``Financeiro da Atividade`` (``cobranca.config_da_geracao``); sem ela, das seções da atividade;
- atividade "Para adultos" (``publico = "Adultos"``) gera **todos os adultos ativos**, sem olhar
  seção (a maioria dos adultos não tem seção no cadastro): beneficiário não entra, e o
  responsável dele também não. Incluir um jovem à mão continua possível.

O registro escoteiro não é gravado na linha: ``listar_participantes`` lê a validade atual do
Associado (a importação do Paxtu muda a data) e diz se ela cobre a atividade até o último dia.
Por enquanto é esse o único critério de "autorizado a participar".

Gerar de novo só **acrescenta** quem falta: quem foi removido continua removido (a linha
existe, com ``removido = 1``) e quem foi incluído à mão não sai.

As funções puras (``participantes_esperados``, ``aplicar``, ``resumo``) não tocam o banco; as
de banco fazem uma consulta por fonte, nunca uma por pessoa.

O coordenador não tem papel no DocType: depois de ``exigir_gerir``, as gravações usam
``ignore_permissions=True`` (a checagem de acesso é a de ``permissoes``).
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, getdate, now_datetime, today

from gris.api.atividades.permissoes import exigir_gerir, exigir_participantes, pode_gerir_atividade
from gris.gris.doctype.participante_da_atividade.participante_da_atividade import chave_do_participante
from gris.utils.chefes import normalizar_texto

DOCTYPE = "Participante da Atividade"
DIRETORIA = "Diretoria"
CATEGORIA_BENEFICIARIO = "Beneficiário"
CATEGORIA_ESCOTISTA = "Escotista"
PUBLICO_ADULTOS = "Adultos"
CATEGORIA_RESPONSAVEL = "Responsável"
CATEGORIAS_PADRAO = (CATEGORIA_BENEFICIARIO, CATEGORIA_ESCOTISTA, CATEGORIA_RESPONSAVEL)
CATEGORIA_DIRIGENTE = "Dirigente"
SECAO_DOS_ADULTOS = "Adultos"
RAMOS_QUE_NAO_CASAM = frozenset({"", "nao se aplica"})
ORIGEM_SECAO = "Seção"
ORIGEM_MANUAL = "Manual"
ORIGEM_RESPONSAVEL = "Responsável do jovem"
TIPOS_DE_PESSOA = ("Associado", "Responsavel")
CAMPOS_DA_LISTA = (
	"name",
	"tipo_pessoa",
	"pessoa",
	"nome",
	"secao",
	"telefone",
	"adulto",
	"origem",
	"categoria",
	"acompanha",
	"valor_categoria",
	"valor_final",
	"ajuste",
	"justificativa_ajuste",
	"ajustado_em",
	"status_pagamento",
	"removido",
	"motivo_remocao",
	"removido_por",
	"removido_em",
	"creation",
)


# ------------------------------------------------------------------ funções puras


def _secoes_normalizadas(secoes) -> set[str]:
	return {normalizar_texto(s) for s in secoes or [] if normalizar_texto(s)}


def _categoria_do_associado(associado) -> str:
	categoria = cstr(associado.get("categoria")).strip()
	return CATEGORIA_BENEFICIARIO if categoria == CATEGORIA_BENEFICIARIO else CATEGORIA_ESCOTISTA


def eh_adulto(associado) -> int:
	"""Adulto é todo associado que não é da categoria Beneficiário (idade não entra)."""
	return 0 if _categoria_do_associado(associado) == CATEGORIA_BENEFICIARIO else 1


def ramos_das_secoes(associados: list) -> dict[str, str]:
	"""Seção normalizada → ramo normalizado mais comum entre os beneficiários ativos dela.

	Empate fica com o ramo que aparece primeiro em ordem alfabética, para o resultado não
	depender da ordem da consulta.
	"""
	contagem: dict[str, dict[str, int]] = {}
	for a in associados:
		if cstr(a.get("status_no_grupo")).strip() != "Ativo":
			continue
		if cstr(a.get("categoria")).strip() != CATEGORIA_BENEFICIARIO:
			continue
		secao, ramo = normalizar_texto(a.get("secao")), normalizar_texto(a.get("ramo"))
		if not secao or ramo in RAMOS_QUE_NAO_CASAM:
			continue
		por_ramo = contagem.setdefault(secao, {})
		por_ramo[ramo] = por_ramo.get(ramo, 0) + 1
	return {
		secao: sorted(por_ramo.items(), key=lambda item: (-item[1], item[0]))[0][0]
		for secao, por_ramo in contagem.items()
	}


def _secao_pelo_ramo(associado, secoes: list[str], ramos: dict[str, str], todo: bool) -> str | None:
	"""Seção elegível em que o adulto entra pelo ramo (a primeira, na ordem da atividade)."""
	ramo = normalizar_texto(associado.get("ramo"))
	if ramo in RAMOS_QUE_NAO_CASAM:
		return None
	for secao in secoes or []:
		if ramos.get(normalizar_texto(secao)) == ramo:
			return cstr(secao).strip()
	if todo:
		return cstr(associado.get("secao")).strip() or SECAO_DOS_ADULTOS
	return None


def _primeiro_responsavel(vinculos: list) -> dict | None:
	"""Primeiro responsável marcado; sem marca, o guardião legal; senão o primeiro da lista."""
	if not vinculos:
		return None
	ordenados = sorted(
		vinculos,
		key=lambda v: (cint(v.get("primeiro_responsavel")), cint(v.get("é_guardiao_legal"))),
		reverse=True,
	)
	return ordenados[0]


def participantes_esperados(
	secoes: list[str],
	associados: list,
	vinculos: dict[str, list] | None = None,
	config: dict | None = None,
) -> list[dict]:
	"""Quem a geração põe na lista, sem duplicar ninguém.

	``associados``: dicts com name, nome_completo, secao, categoria, status_no_grupo,
	data_de_nascimento e telefone. ``vinculos``: beneficiário → lista de vínculos com
	responsavel, nome, telefone, primeiro_responsavel e é_guardiao_legal. ``config``:
	``todo_o_grupo``, ``responsaveis_participam``, ``removidos`` (associados tirados da lista: o
	responsável deles não entra) e ``so_adultos`` (atividade para adultos: sem beneficiários e
	sem responsáveis).
	"""
	config = config or {}
	vinculos = vinculos or {}
	todo = bool(cint(config.get("todo_o_grupo")))
	so_adultos = bool(cint(config.get("so_adultos")))
	elegiveis = _secoes_normalizadas(secoes)
	com_diretoria = todo or normalizar_texto(DIRETORIA) in elegiveis

	saida: list[dict] = []
	vistos: set[tuple[str, str]] = set()

	def incluir(item: dict):
		chave = (item["tipo_pessoa"], item["pessoa"])
		if chave in vistos:
			return
		vistos.add(chave)
		saida.append(item)

	ramos = {} if so_adultos else ramos_das_secoes(associados)

	beneficiarios = []
	for a in associados:
		if cstr(a.get("status_no_grupo")).strip() != "Ativo" or not a.get("name"):
			continue
		categoria = _categoria_do_associado(a)
		dirigente = cstr(a.get("categoria")).strip() == CATEGORIA_DIRIGENTE
		secao = cstr(a.get("secao")).strip()
		if so_adultos:
			# Para adultos: todo adulto ativo, com ou sem seção no cadastro.
			if categoria == CATEGORIA_BENEFICIARIO:
				continue
			secao_da_linha = secao or (DIRETORIA if dirigente else SECAO_DOS_ADULTOS)
		elif bool(secao) and (todo or normalizar_texto(secao) in elegiveis):
			secao_da_linha = secao
		elif com_diretoria and dirigente:
			secao_da_linha = DIRETORIA
		elif categoria != CATEGORIA_BENEFICIARIO and (pelo_ramo := _secao_pelo_ramo(a, secoes, ramos, todo)):
			secao_da_linha = pelo_ramo
		else:
			continue
		incluir(
			{
				"tipo_pessoa": "Associado",
				"pessoa": a["name"],
				"nome": cstr(a.get("nome_completo")).strip(),
				"secao": secao_da_linha,
				"telefone": cstr(a.get("telefone")).strip(),
				"adulto": 0 if categoria == CATEGORIA_BENEFICIARIO else 1,
				"categoria": categoria,
				"origem": ORIGEM_SECAO,
			}
		)
		if categoria == CATEGORIA_BENEFICIARIO:
			beneficiarios.append(a)

	if cint(config.get("responsaveis_participam")) and not so_adultos:
		removidos = set(config.get("removidos") or ())
		for a in beneficiarios:
			if a["name"] in removidos:
				continue
			v = _primeiro_responsavel(vinculos.get(a["name"]) or [])
			if not v or not v.get("responsavel"):
				continue
			incluir(
				{
					"tipo_pessoa": "Responsavel",
					"pessoa": v["responsavel"],
					"nome": cstr(v.get("nome")).strip(),
					"secao": "",
					"telefone": cstr(v.get("telefone")).strip(),
					"adulto": 1,
					"categoria": CATEGORIA_RESPONSAVEL,
					"origem": ORIGEM_RESPONSAVEL,
				}
			)
	return saida


REGISTRO_COBRE = "cobre"
REGISTRO_VENCE_ANTES = "vence_antes"
REGISTRO_VENCIDO = "vencido"
REGISTRO_SEM_VALIDADE = "sem_validade"
REGISTRO_NAO_SE_APLICA = "nao_se_aplica"


def _data_br(dia) -> str:
	return getdate(dia).strftime("%d/%m/%Y")


def situacao_do_registro(tipo_pessoa: str, validade, ultimo_dia, hoje) -> dict:
	"""O registro cobre a atividade inteira? E, por isso, a pessoa está autorizada a ir?

	O registro precisa estar ativo em **todos** os dias, então a validade é comparada com o
	último dia. No próprio dia da validade o registro já conta como vencido (mesma regra da
	régua de vencimento), por isso cobrir exige validade **depois** do último dia.
	Responsável não é associado: não tem registro e, por ora, nada o impede.
	"""
	if tipo_pessoa != "Associado":
		return {
			"estado": REGISTRO_NAO_SE_APLICA,
			"texto": "Não é associado",
			"autorizado": True,
		}
	if not validade:
		return {
			"estado": REGISTRO_SEM_VALIDADE,
			"texto": "Sem validade no cadastro",
			"autorizado": False,
		}
	validade, ultimo_dia, hoje = getdate(validade), getdate(ultimo_dia), getdate(hoje)
	if validade > ultimo_dia:
		return {"estado": REGISTRO_COBRE, "texto": f"Válido até {_data_br(validade)}", "autorizado": True}
	if validade <= hoje:
		return {
			"estado": REGISTRO_VENCIDO,
			"texto": f"Vencido desde {_data_br(validade)}",
			"autorizado": False,
		}
	return {
		"estado": REGISTRO_VENCE_ANTES,
		"texto": f"Vence em {_data_br(validade)}, antes do fim",
		"autorizado": False,
	}


def ultimo_dia_da_atividade(inicio, termino):
	"""Dia em que a atividade termina; sem término, é de um dia só."""
	return getdate(termino or inicio)


def aplicar(existentes, esperados: list[dict]) -> list[dict]:
	"""Os esperados que ainda não têm linha. Linha removida também conta: não volta sozinha."""
	ja_tem = {(cstr(e.get("tipo_pessoa")), cstr(e.get("pessoa"))) for e in existentes or []}
	return [e for e in esperados if (e["tipo_pessoa"], e["pessoa"]) not in ja_tem]


def resumo(participantes) -> dict:
	"""Contagens da lista (sem os removidos), para o cabeçalho e a aba."""
	ativos = [p for p in participantes if not cint(p.get("removido"))]
	adultos = sum(1 for p in ativos if cint(p.get("adulto")))
	nao_autorizados = sum(1 for p in ativos if p.get("autorizado") is False)
	por_status: dict[str, int] = {}
	for p in ativos:
		status = cstr(p.get("status_pagamento")) or "Não liberado"
		por_status[status] = por_status.get(status, 0) + 1
	return {
		"total": len(ativos),
		"adultos": adultos,
		"jovens": len(ativos) - adultos,
		"removidos": len(participantes) - len(ativos),
		"nao_autorizados": nao_autorizados,
		"por_status": por_status,
	}


def contagem_por_secao(
	secoes: list[str], esperados: list[dict], todo_o_grupo: bool = False, so_adultos: bool = False
) -> list[dict]:
	"""Quantos membros cada seção elegível rendeu: seção digitada diferente aparece com 0.

	Atividade para adultos não usa seções (entra todo adulto ativo), então não há o que contar.
	"""
	if todo_o_grupo or so_adultos:
		return []
	contagem = {normalizar_texto(s): 0 for s in secoes}
	for e in esperados:
		if e["origem"] != ORIGEM_SECAO:
			continue
		chave = normalizar_texto(e["secao"])
		if chave in contagem:
			contagem[chave] += 1
	return [{"secao": s, "membros": contagem.get(normalizar_texto(s), 0)} for s in secoes]


# ------------------------------------------------------------------ banco


def _atividade(nome: str) -> frappe._dict:
	dados = frappe.db.get_value(
		"Calendario",
		nome,
		[
			"name",
			"atividade",
			"inicio",
			"termino",
			"todo_o_grupo",
			"abertura_geral",
			"sem_atividade",
			"tem_participantes",
			"tem_cobranca",
			"publico",
		],
		as_dict=True,
	)
	if not dados:
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	return dados


def _exigir_lista_ligada(atividade: frappe._dict):
	if not cint(atividade.tem_participantes):
		frappe.throw(
			_("Esta atividade não usa lista de participantes. Ligue a lista em Editar dados gerais.")
		)


def _secoes_da_atividade(nome: str) -> list[str]:
	return frappe.get_all(
		"Calendario Secao",
		filters={"parenttype": "Calendario", "parent": nome},
		pluck="secao",
		order_by="idx asc",
	)


def secoes_elegiveis(nome: str) -> list[str]:
	"""Seções escolhidas na cobrança, quando a atividade cobra pelo Gris; senão, as da atividade."""
	from gris.api.atividades.cobranca import config_da_geracao

	config = config_da_geracao(nome)
	return (config and config["secoes"]) or _secoes_da_atividade(nome)


def _associados_ativos() -> list:
	return frappe.get_all(
		"Associado",
		filters={"status_no_grupo": "Ativo"},
		fields=[
			"name",
			"nome_completo",
			"secao",
			"ramo",
			"categoria",
			"status_no_grupo",
			"data_de_nascimento",
			"telefone",
		],
	)


def _vinculos_dos(beneficiarios: list[str]) -> dict[str, list]:
	"""Vínculos dos beneficiários com nome e celular do responsável, em duas consultas."""
	if not beneficiarios:
		return {}
	linhas = frappe.get_all(
		"Responsavel Vinculo",
		filters={"beneficiario_associado": ["in", beneficiarios], "responsavel": ["is", "set"]},
		fields=["beneficiario_associado", "responsavel", "primeiro_responsavel", "é_guardiao_legal"],
	)
	contatos = {
		r.name: r
		for r in frappe.get_all(
			"Responsavel",
			filters={"name": ["in", list({linha.responsavel for linha in linhas})]},
			fields=["name", "nome_completo", "celular", "telefone_secundario"],
		)
	}
	por_beneficiario: dict[str, list] = {}
	for linha in linhas:
		contato = contatos.get(linha.responsavel)
		if not contato:
			continue
		por_beneficiario.setdefault(linha.beneficiario_associado, []).append(
			{
				"responsavel": linha.responsavel,
				"nome": contato.nome_completo,
				"telefone": contato.celular or contato.telefone_secundario or "",
				"primeiro_responsavel": linha.primeiro_responsavel,
				"é_guardiao_legal": linha.get("é_guardiao_legal"),
			}
		)
	return por_beneficiario


def _config_da_geracao(atividade: frappe._dict, responsaveis_participam=0) -> dict:
	"""Atividade para adultos ignora "responsáveis participam": a lista sai só com adultos."""
	so_adultos = 1 if atividade.get("publico") == PUBLICO_ADULTOS else 0
	return {
		"todo_o_grupo": cint(atividade.todo_o_grupo or atividade.abertura_geral),
		"responsaveis_participam": 0 if so_adultos else cint(responsaveis_participam),
		"so_adultos": so_adultos,
	}


def _esperados(
	atividade: frappe._dict, secoes: list[str] | None = None, responsaveis_participam=None
) -> tuple[list[str], list[dict]]:
	"""Quem a geração põe na lista. ``secoes`` e ``responsaveis_participam`` substituem os da
	cobrança gravada (a prévia da aba Pagamentos simula a configuração que ainda vai salvar)."""
	from gris.api.atividades.cobranca import config_da_geracao

	cobranca = config_da_geracao(atividade.name) or {}
	if responsaveis_participam is None:
		responsaveis_participam = cobranca.get("responsaveis_participam", 0)
	if not secoes:
		secoes = cobranca.get("secoes") or _secoes_da_atividade(atividade.name)
	config = _config_da_geracao(atividade, responsaveis_participam)
	associados = _associados_ativos()
	vinculos = {}
	if config["responsaveis_participam"] and not config["so_adultos"]:
		vinculos = _vinculos_dos([a.name for a in associados if a.categoria == CATEGORIA_BENEFICIARIO])
		config["removidos"] = frappe.get_all(
			DOCTYPE,
			filters={"atividade": atividade.name, "tipo_pessoa": "Associado", "removido": 1},
			pluck="pessoa",
		)
	return secoes, participantes_esperados(secoes, associados, vinculos, config)


def _existentes(nome: str, campos=("tipo_pessoa", "pessoa")) -> list:
	return frappe.get_all(DOCTYPE, filters={"atividade": nome}, fields=list(campos))


def contagens_por_atividade(nomes: list[str]) -> dict[str, dict]:
	"""Participantes (sem removidos) por atividade, numa consulta agrupada."""
	if not nomes:
		return {}
	linhas = frappe.get_all(
		DOCTYPE,
		filters={"atividade": ["in", nomes], "removido": 0},
		fields=["atividade", "adulto", "count(*) as n"],
		group_by="atividade, adulto",
	)
	saida: dict[str, dict] = {}
	for linha in linhas:
		item = saida.setdefault(linha.atividade, {"total": 0, "adultos": 0, "jovens": 0})
		item["total"] += cint(linha.n)
		item["adultos" if cint(linha.adulto) else "jovens"] += cint(linha.n)
	return saida


def novos_com_config(atividade: str, secoes: list[str], responsaveis_participam) -> list[dict]:
	"""Quem entraria na lista com estas seções e este "responsáveis participam"."""
	dados = _atividade(atividade)
	if not cint(dados.tem_participantes):
		return []
	_secoes, esperados = _esperados(dados, secoes, responsaveis_participam)
	return aplicar(_existentes(atividade), esperados)


def inserir_novos(atividade: str, novos: list[dict]) -> None:
	for item in novos:
		_inserir(atividade, item)


def _refazer_valores(atividade: str) -> None:
	"""Com cobrança, a lista mudou: valores, status e totais de novo."""
	if cint(frappe.db.get_value("Calendario", atividade, "tem_cobranca")):
		from gris.api.atividades.cobranca import recalcular

		recalcular(atividade)


def _inserir(nome_atividade: str, item: dict) -> str:
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"atividade": nome_atividade,
			"acompanha": 1 if cint(item.get("adulto")) else 0,
			"status_pagamento": "Não liberado",
			**item,
		}
	)
	# Coordenador sem papel no DocType: o acesso já foi conferido em `exigir_gerir`.
	doc.insert(ignore_permissions=True)
	return doc.name


# ------------------------------------------------------------------ endpoints


@frappe.whitelist(methods=["POST"])
def gerar_participantes(atividade: str, previa: int | str = 1) -> dict:
	"""Inclui quem falta das seções elegíveis. Com ``previa=1`` só conta, sem gravar."""
	exigir_gerir(atividade)
	dados = _atividade(atividade)
	_exigir_lista_ligada(dados)
	secoes, esperados = _esperados(dados)
	novos = aplicar(_existentes(atividade), esperados)
	adultos = sum(1 for n in novos if n["adulto"])
	saida = {
		"ok": True,
		"novos": len(novos),
		"adultos": adultos,
		"jovens": len(novos) - adultos,
		"esperados": len(esperados),
		"secoes": contagem_por_secao(
			secoes, esperados, bool(cint(dados.todo_o_grupo)), dados.get("publico") == PUBLICO_ADULTOS
		),
		"todo_o_grupo": cint(dados.todo_o_grupo),
		"so_adultos": 1 if dados.get("publico") == PUBLICO_ADULTOS else 0,
	}
	if cint(previa):
		return saida
	inserir_novos(atividade, novos)
	if novos:
		_refazer_valores(atividade)
	return saida


def _pessoa(tipo_pessoa: str, pessoa: str) -> frappe._dict:
	if tipo_pessoa == "Associado":
		dados = frappe.db.get_value(
			"Associado",
			pessoa,
			["name", "nome_completo", "secao", "categoria", "data_de_nascimento", "telefone"],
			as_dict=True,
		)
		if dados:
			dados.nome = dados.nome_completo
		return dados
	dados = frappe.db.get_value(
		"Responsavel", pessoa, ["name", "nome_completo", "celular", "telefone_secundario"], as_dict=True
	)
	if dados:
		dados.update(
			nome=dados.nome_completo, secao="", telefone=dados.celular or dados.telefone_secundario or ""
		)
	return dados


def categorias_da_atividade(atividade: str) -> list[str]:
	"""Categorias que a pessoa pode receber: as da cobrança, ou as padrão sem cobrança."""
	from gris.api.atividades.cobranca import nomes_das_categorias

	return nomes_das_categorias(atividade) or list(CATEGORIAS_PADRAO)


def categoria_sugerida(tipo_pessoa: str, pessoa) -> str:
	if tipo_pessoa == "Responsavel":
		return CATEGORIA_RESPONSAVEL
	return _categoria_do_associado(pessoa)


@frappe.whitelist(methods=["POST"])
def adicionar_participante(
	atividade: str, tipo_pessoa: str, pessoa: str, categoria: str | None = None
) -> dict:
	"""Inclui à mão um Associado ou Responsavel. Quem tinha sido removido volta para a lista."""
	exigir_gerir(atividade)
	dados_atividade = _atividade(atividade)
	_exigir_lista_ligada(dados_atividade)
	if tipo_pessoa not in TIPOS_DE_PESSOA:
		frappe.throw(_("Escolha um associado ou um responsável."))
	dados = _pessoa(tipo_pessoa, cstr(pessoa).strip())
	if not dados:
		frappe.throw(_("Pessoa não encontrada."))
	pedida = cstr(categoria).strip()
	categoria = pedida or categoria_sugerida(tipo_pessoa, dados)
	categorias = categorias_da_atividade(atividade)
	if categoria not in categorias:
		if pedida:
			frappe.throw(_("Categoria inválida para esta atividade."))
		# A sugerida (ex.: Responsável) não existe nesta cobrança: fica a primeira.
		categoria = categorias[0]

	adulto = 1 if tipo_pessoa == "Responsavel" else eh_adulto(dados)
	chave = chave_do_participante(atividade, tipo_pessoa, dados.name)
	existente = frappe.db.get_value(DOCTYPE, {"chave": chave}, ["name", "removido"], as_dict=True)
	if existente and not cint(existente.removido):
		frappe.throw(_("{0} já está na lista.").format(dados.nome))
	if existente:
		doc = frappe.get_doc(DOCTYPE, existente.name)
		doc.update(
			{
				"removido": 0,
				"motivo_remocao": "",
				"removido_por": None,
				"removido_em": None,
				"origem": ORIGEM_MANUAL,
				"categoria": categoria,
				"status_pagamento": "Não liberado",
				"acompanha": adulto,
			}
		)
		doc.save(ignore_permissions=True)  # acesso conferido em `exigir_gerir`
		_refazer_valores(atividade)
		_avisar_inclusao(doc.name)
		return {"ok": True, "participante": doc.name, "voltou": True}

	nome = _inserir(
		atividade,
		{
			"tipo_pessoa": tipo_pessoa,
			"pessoa": dados.name,
			"nome": cstr(dados.nome).strip(),
			"secao": cstr(dados.secao).strip(),
			"telefone": cstr(dados.telefone).strip(),
			"adulto": adulto,
			"categoria": categoria,
			"origem": ORIGEM_MANUAL,
		},
	)
	_refazer_valores(atividade)
	_avisar_inclusao(nome)
	return {"ok": True, "participante": nome, "voltou": False}


def _avisar_inclusao(participante: str) -> None:
	"""Com o pagamento aberto e as mensagens ligadas, quem paga recebe o aviso (RF-36).

	Uma falha da mensagem não desfaz a inclusão.
	"""
	from gris.api.atividades.mensagens import avisar_inclusao

	frappe.db.savepoint("aviso_inclusao")
	try:
		avisar_inclusao(participante)
	except Exception:
		frappe.db.rollback(save_point="aviso_inclusao")
		frappe.log_error(
			title="Aviso de inclusão na atividade não enviado",
			message=f"participante={participante}\n{frappe.get_traceback()}",
		)


def _participante(nome: str):
	if not frappe.db.exists(DOCTYPE, nome):
		frappe.throw(_("Participante não encontrado."), frappe.DoesNotExistError)
	return frappe.get_doc(DOCTYPE, nome)


@frappe.whitelist(methods=["POST"])
def remover_participante(participante: str, motivo: str) -> dict:
	"""Tira a pessoa da lista (remoção lógica, com motivo). Quem já pagou não sai por aqui."""
	doc = _participante(participante)
	exigir_gerir(doc.atividade)
	motivo = cstr(motivo).strip()
	if not motivo:
		frappe.throw(_("Diga o motivo da remoção."))
	if cint(doc.removido):
		frappe.throw(_("{0} já foi removido da lista.").format(doc.nome))
	if doc.status_pagamento == "Pago":
		frappe.throw(
			_("{0} já pagou e não pode ser removido por aqui. Fale com o financeiro.").format(doc.nome)
		)
	doc.update(
		{
			"removido": 1,
			"motivo_remocao": motivo[:1000],
			"removido_por": frappe.session.user,
			"removido_em": now_datetime(),
			"status_pagamento": "Cancelado",
		}
	)
	doc.save(ignore_permissions=True)  # acesso conferido em `exigir_gerir`
	if cint(frappe.db.get_value("Calendario", doc.atividade, "tem_cobranca")):
		from gris.api.atividades.cobranca import cancelar_cobrancas_pendentes

		# O link de quem saiu deixa de valer (se for pago mesmo assim, o pagamento é aceito).
		cancelar_cobrancas_pendentes(doc.atividade, doc.name)
	_refazer_valores(doc.atividade)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def marcar_acompanha(participante: str, acompanha: int | str) -> dict:
	"""Adulto que acompanha (ou não) a atividade: vai para a lista de escotistas da segurança."""
	doc = _participante(participante)
	exigir_gerir(doc.atividade)
	if not cint(doc.adulto):
		frappe.throw(_("Só adultos acompanham a atividade."))
	doc.acompanha = 1 if cint(acompanha) else 0
	doc.save(ignore_permissions=True)  # acesso conferido em `exigir_gerir`
	return {"ok": True, "acompanha": doc.acompanha}


def _validades(linhas) -> dict[str, object]:
	"""Validade do registro de cada associado da lista, numa consulta só."""
	associados = sorted({p.pessoa for p in linhas if p.tipo_pessoa == "Associado" and p.pessoa})
	if not associados:
		return {}
	return dict(
		frappe.get_all(
			"Associado",
			filters={"name": ["in", associados]},
			fields=["name", "validade_registro"],
			as_list=True,
		)
	)


def nao_autorizados(nome: str, ultimo_dia) -> int:
	"""Quantos da lista não estão autorizados (registro), para a Preparação. Duas consultas."""
	linhas = frappe.get_all(
		DOCTYPE,
		filters={"atividade": nome, "removido": 0},
		fields=["tipo_pessoa", "pessoa"],
	)
	validades = _validades(linhas)
	hoje = getdate(today())
	return sum(
		1
		for p in linhas
		if not situacao_do_registro(p.tipo_pessoa, validades.get(p.pessoa), ultimo_dia, hoje)["autorizado"]
	)


def _linha(p) -> dict:
	return {
		"name": p.name,
		"tipo_pessoa": p.tipo_pessoa,
		"pessoa": p.pessoa,
		"nome": p.nome or "",
		"secao": p.secao or "",
		"telefone": p.telefone or "",
		"adulto": cint(p.adulto),
		"origem": p.origem or "",
		"categoria": p.categoria or "",
		"acompanha": cint(p.acompanha),
		"valor_categoria": flt(p.valor_categoria),
		"valor_final": flt(p.valor_final),
		"ajuste": p.ajuste or "Integral",
		"justificativa_ajuste": p.justificativa_ajuste or "",
		"ajustado_em": str(get_datetime(p.ajustado_em).date()) if p.ajustado_em else "",
		"status_pagamento": p.status_pagamento or "Não liberado",
		"removido": cint(p.removido),
		"motivo_remocao": p.motivo_remocao or "",
		"removido_em": str(get_datetime(p.removido_em).date()) if p.removido_em else "",
		"registro": {"estado": p.registro["estado"], "texto": p.registro["texto"]},
		"autorizado": p.autorizado,
	}


@frappe.whitelist(methods=["GET"])
def listar_participantes(atividade: str) -> dict:
	"""Lista (com os removidos, marcados) e o resumo. Só quem gere e o financeiro."""
	exigir_participantes(atividade)
	dados = _atividade(atividade)
	ultimo_dia = ultimo_dia_da_atividade(dados.inicio, dados.termino)
	hoje = getdate(today())
	linhas = frappe.get_all(
		DOCTYPE,
		filters={"atividade": atividade},
		fields=list(CAMPOS_DA_LISTA),
		order_by="removido asc, adulto asc, nome asc",
	)
	validades = _validades(linhas)
	for p in linhas:
		p.registro = situacao_do_registro(p.tipo_pessoa, validades.get(p.pessoa), ultimo_dia, hoje)
		p.autorizado = p.registro["autorizado"]
	saida = {
		"participantes": [_linha(p) for p in linhas],
		"ultimo_dia": str(ultimo_dia),
		"resumo": resumo(linhas),
		"categorias": categorias_da_atividade(atividade),
		"cobranca": None,
	}
	if cint(dados.tem_cobranca):
		from gris.api.atividades import cobranca

		status = frappe.db.get_value(cobranca.DOCTYPE, atividade, "status") or cobranca.RASCUNHO
		saida["cobranca"] = {
			"status": status,
			"resumo": cobranca.resumo_financeiro(linhas),
			# Isenção e redução: quem gere, até o financeiro finalizar.
			"pode_ajustar": status != cobranca.FINALIZADO and pode_gerir_atividade(atividade),
			"precos": {c.nome: flt(c.valor) for c in cobranca.categorias(atividade)},
			# "Reenviar link pelo WhatsApp" na linha de quem ainda não pagou (RF-48).
			"pode_reenviar": pode_gerir_atividade(atividade)
			and cobranca.mensagens_ligadas(cobranca.financeiro(atividade)),
		}
	return saida


def _jovens_dos_responsaveis(responsaveis: list[str]) -> dict[str, list[str]]:
	"""Nome dos beneficiários de cada responsável (para distinguir homônimos), em duas consultas."""
	if not responsaveis:
		return {}
	vinculos = frappe.get_all(
		"Responsavel Vinculo",
		filters={"responsavel": ["in", responsaveis], "beneficiario_associado": ["is", "set"]},
		fields=["responsavel", "beneficiario_associado"],
	)
	nomes = dict(
		frappe.get_all(
			"Associado",
			filters={"name": ["in", list({v.beneficiario_associado for v in vinculos})]},
			fields=["name", "nome_completo"],
			as_list=True,
		)
	)
	saida: dict[str, list[str]] = {}
	for v in vinculos:
		nome = nomes.get(v.beneficiario_associado)
		if nome:
			saida.setdefault(v.responsavel, []).append(nome)
	return saida


@frappe.whitelist(methods=["GET"])
def buscar_pessoas(atividade: str, termo: str) -> list[dict]:
	"""Associados e responsáveis pelo nome, para o diálogo "Adicionar pessoa"."""
	exigir_gerir(atividade)
	termo = cstr(termo).strip()
	if len(termo) < 2:
		return []
	na_lista = {
		(p.tipo_pessoa, p.pessoa): cint(p.removido)
		for p in _existentes(atividade, ("tipo_pessoa", "pessoa", "removido"))
	}
	padrao = f"%{termo}%"
	associados = frappe.get_all(
		"Associado",
		filters={"nome_completo": ["like", padrao]},
		fields=["name", "nome_completo", "secao", "categoria", "status_no_grupo", "data_de_nascimento"],
		order_by="status_no_grupo asc, nome_completo asc",
		limit_page_length=8,
	)
	responsaveis = frappe.get_all(
		"Responsavel",
		filters={"nome_completo": ["like", padrao]},
		fields=["name", "nome_completo"],
		order_by="nome_completo asc",
		limit_page_length=6,
	)
	saida = []
	for a in associados:
		detalhe = [
			"Associado",
			cstr(a.categoria) or "—",
			cstr(a.secao) or "sem seção",
		]
		if a.status_no_grupo != "Ativo":
			detalhe.append("inativo")
		saida.append(
			{
				"tipo_pessoa": "Associado",
				"pessoa": a.name,
				"nome": a.nome_completo,
				"detalhe": " · ".join(detalhe),
				"categoria": _categoria_do_associado(a),
				"adulto": eh_adulto(a),
				"na_lista": ("Associado", a.name) in na_lista and not na_lista[("Associado", a.name)],
			}
		)
	jovens = _jovens_dos_responsaveis([r.name for r in responsaveis])
	for r in responsaveis:
		de = jovens.get(r.name) or []
		saida.append(
			{
				"tipo_pessoa": "Responsavel",
				"pessoa": r.name,
				"nome": r.nome_completo,
				"detalhe": f"Responsável de {', '.join(de)}" if de else "Responsável",
				"categoria": CATEGORIA_RESPONSAVEL,
				"adulto": 1,
				"na_lista": ("Responsavel", r.name) in na_lista and not na_lista[("Responsavel", r.name)],
			}
		)
	return saida
