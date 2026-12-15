"""Cobrança de uma atividade do calendário pela InfinitePay.

O ciclo:

1. Ligar "Cobrança pelo Gris" na atividade cria o ``Financeiro da Atividade`` em Rascunho, com
   as categorias padrão (Beneficiário e Escotista, mais as que a lista já usa) e as seções da
   atividade como elegíveis.
2. A coordenação configura valores, janela de pagamento, seções, responsáveis e mensagens na
   aba Pagamentos e agenda. O status sai da janela: **Agendado** antes do início,
   **Recebendo** dentro dela, **Encerrado** depois da data-limite. ``atualizar_pelo_relogio``
   faz essa virada quando alguém abre a aba ou pede um link; o job da fase 7 faz o mesmo de
   hora em hora e manda as mensagens.
3. Cada participante tem ``valor_categoria`` (preço da categoria) e ``valor_final`` (o
   mesmo, 0 se isento ou o valor reduzido), e o status de pagamento calculado: Não liberado,
   Aguardando, Isento ou Cancelado. Quem pagou não muda mais.
4. Pagar gera, só no clique, uma ``Cobranca Infinitepay`` com ``finalidade = "Atividade"``.
   A pendente do mesmo valor é reaproveitada; a de valor diferente vira "Substituída".
5. O webhook marca a cobrança como paga e ``on_cobranca_atualizada`` marca o participante,
   refaz os totais e lança **um** crédito no extrato (``COBIP-<cobrança>``).

Corrida: tudo que lê e depois grava usa bloqueio no banco (``FOR UPDATE``), sempre na mesma
ordem: primeiro o ``Financeiro da Atividade``, depois a linha do participante e a cobrança.
Status e totais são gravados com ``db.set_value``/UPDATE por campo, nunca com ``save`` de uma
cópia do pai (dois handlers seguidos apagariam o que o outro gravou).

Quem configura é quem gere a atividade (``permissoes.exigir_gerir``); o coordenador não tem
papel no DocType, então as gravações usam ``ignore_permissions=True`` depois dessa checagem.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, get_datetime, get_url, getdate, now_datetime

from gris.api.atividades import permissoes

DOCTYPE = "Financeiro da Atividade"
PARTICIPANTE = "Participante da Atividade"
COBRANCA = "Cobranca Infinitepay"
FINALIDADE = "Atividade"
# Interruptor de cada mensagem nesta atividade (o de todas fica em Configuracoes de Atividades).
# Mesma ordem de ``mensagens.CAMPO_DA_ATIVIDADE``.
CAMPOS_DAS_MENSAGENS = ("msg_abertura", "msg_inclusao", "msg_encerramento")

RASCUNHO = "Rascunho"
AGENDADO = "Agendado"
RECEBENDO = "Recebendo"
ENCERRADO = "Encerrado"
FINALIZADO = "Finalizado"
STATUS_DA_COBRANCA = (RASCUNHO, AGENDADO, RECEBENDO, ENCERRADO, FINALIZADO)

NAO_LIBERADO = "Não liberado"
AGUARDANDO = "Aguardando"
PAGO = "Pago"
ISENTO = "Isento"
CANCELADO = "Cancelado"

INTEGRAL = "Integral"
AJUSTE_ISENTO = "Isento"
REDUZIDO = "Reduzido"
AJUSTES = (INTEGRAL, AJUSTE_ISENTO, REDUZIDO)

COB_PENDENTE = "Pendente"
COB_PAGA = "Pago"
COB_SUBSTITUIDA = "Substituída"
COB_CANCELADA = "Cancelada"

PREFIXO_ORDER_NSU = "AT-"
PREFIXO_CREDITO = "COBIP-"
CATEGORIA_CREDITO_PADRAO = "Atividades — recebimento"
CARTEIRA_PADRAO = "Infinitepay"
INSTITUICAO_INFINITEPAY = "Infinitepay"
METODO_POR_CAPTURA = {"pix": "Pix", "credit_card": "Cartão"}

# Para onde a InfinitePay devolve quem pagou. Outro caminho vira a página da atividade:
# o retorno nunca aponta para fora do Gris.
ORIGENS_DE_RETORNO = (
	"/calendario/atividades/",
	"/responsavel/atividades",
	"/meu_painel/atividades",
	"/atividade/pagar/",
)

MAX_CATEGORIAS = 12
MAX_NOME_CATEGORIA = 60
MAX_DESCRICAO_PRODUTO = 120
DIRETORIA = "Diretoria"


# ------------------------------------------------------------------ funções puras


def arredondar(valor) -> float:
	return round(flt(valor), 2)


def moeda(valor) -> str:
	"""R$ 1.234,56, qualquer que seja o idioma do site."""
	texto = f"{arredondar(valor):,.2f}"
	return "R$ " + texto.replace(",", "#").replace(".", ",").replace("#", ".")


def _hora(dt) -> str:
	dt = get_datetime(dt)
	return f"{dt.hour}h{dt.minute:02d}" if dt.minute else f"{dt.hour}h"


def quando(dt) -> str:
	"""'05/02 às 8h' ou '05/03 às 23h59'."""
	if not dt:
		return ""
	dt = get_datetime(dt)
	return f"{dt.strftime('%d/%m')} às {_hora(dt)}"


def status_pelo_relogio(status: str, inicio, limite, agora) -> str:
	"""Status da cobrança pela janela. Rascunho e Finalizado não mudam com o tempo."""
	if status not in (AGENDADO, RECEBENDO, ENCERRADO) or not inicio or not limite:
		return status
	agora = get_datetime(agora)
	if agora >= get_datetime(limite):
		return ENCERRADO
	if agora >= get_datetime(inicio):
		return RECEBENDO
	return AGENDADO


def valor_final(valor_categoria, ajuste: str | None, valor_atual) -> float:
	"""Integral: o preço da categoria; Isento: 0; Reduzido: o valor guardado, nunca acima do preço."""
	preco = arredondar(valor_categoria)
	if ajuste == AJUSTE_ISENTO:
		return 0.0
	if ajuste == REDUZIDO:
		atual = arredondar(valor_atual)
		return min(atual, preco) if atual > 0 else preco
	return preco


def status_do_participante(p, status_cobranca: str, cobrar) -> str:
	"""Status de pagamento que a linha deve ter. Quem pagou continua pago.

	No Rascunho ninguém está isento só porque a categoria ainda não tem preço: o preço
	pode ser preenchido depois. A isenção dada na linha já vale.
	"""
	if cstr(p.get("status_pagamento")) == PAGO:
		return PAGO
	if cint(p.get("removido")):
		return CANCELADO
	if not cint(cobrar):
		return NAO_LIBERADO
	if p.get("ajuste") == AJUSTE_ISENTO:
		return ISENTO
	if status_cobranca == RASCUNHO:
		return NAO_LIBERADO
	if arredondar(p.get("valor_final")) <= 0:
		return ISENTO
	if status_cobranca == AGENDADO:
		return NAO_LIBERADO
	if status_cobranca == RECEBENDO:
		return AGUARDANDO
	return CANCELADO


def calcular_participante(p, precos: dict, status_cobranca: str, cobrar) -> dict:
	"""valor_categoria, valor_final e status_pagamento que a linha deve ter."""
	if cstr(p.get("status_pagamento")) == PAGO:
		return {
			"valor_categoria": arredondar(p.get("valor_categoria")),
			"valor_final": arredondar(p.get("valor_final")),
			"status_pagamento": PAGO,
		}
	preco = arredondar(precos.get(cstr(p.get("categoria")), 0))
	final = valor_final(preco, p.get("ajuste"), p.get("valor_final"))
	status = status_do_participante({**p, "valor_final": final}, status_cobranca, cobrar)
	return {"valor_categoria": preco, "valor_final": final, "status_pagamento": status}


def conta_no_previsto(p) -> bool:
	"""Quem pagou sempre conta; removido e cancelado não."""
	status = cstr(p.get("status_pagamento"))
	if status == PAGO:
		return True
	return not cint(p.get("removido")) and status != CANCELADO


def resumo_financeiro(participantes) -> dict:
	"""Previsto, arrecadado, pendente e contagens, para a aba e para a prévia."""
	contam = [p for p in participantes if conta_no_previsto(p)]
	pagos = [p for p in contam if p.get("status_pagamento") == PAGO]
	previsto = arredondar(sum(flt(p.get("valor_final")) for p in contam))
	arrecadado = arredondar(sum(flt(p.get("valor_final")) for p in pagos))
	isentos = [p for p in contam if p.get("status_pagamento") == ISENTO]
	reduzidos = [p for p in contam if p.get("ajuste") == REDUZIDO and p.get("status_pagamento") != PAGO]
	desconto = arredondar(
		sum(
			flt(p.get("valor_categoria")) - flt(p.get("valor_final"))
			for p in contam
			if p.get("ajuste") in (AJUSTE_ISENTO, REDUZIDO) and p.get("status_pagamento") != PAGO
		)
	)
	por_categoria: dict[str, dict] = {}
	for p in contam:
		item = por_categoria.setdefault(
			cstr(p.get("categoria")), {"categoria": cstr(p.get("categoria")), "pessoas": 0, "bruto": 0.0}
		)
		item["pessoas"] += 1
		item["bruto"] = arredondar(item["bruto"] + flt(p.get("valor_categoria")))
	cobraveis = [p for p in contam if p.get("status_pagamento") != ISENTO]
	aguardando = [p for p in contam if p.get("status_pagamento") == AGUARDANDO]
	return {
		"previsto": previsto,
		"arrecadado": arrecadado,
		"pendente": arredondar(previsto - arrecadado),
		"desconto": desconto,
		"pessoas": len(contam),
		"cobraveis": len(cobraveis),
		"pagos": len(pagos),
		"aguardando": len(aguardando),
		"isentos": len(isentos),
		"reduzidos": len(reduzidos),
		"por_categoria": list(por_categoria.values()),
	}


def _primeiro_vinculo(vinculos: list) -> dict | None:
	"""Guardião legal primeiro, depois o primeiro responsável (mesma ordem da régua de avisos)."""
	if not vinculos:
		return None
	return sorted(
		vinculos,
		key=lambda v: (cint(v.get("é_guardiao_legal")), cint(v.get("primeiro_responsavel"))),
		reverse=True,
	)[0]


def destinatario_do_participante(p, vinculos: dict) -> tuple[str, str]:
	"""Quem recebe o link e paga: ("Responsavel", name) ou ("Associado", name).

	Adulto (todo associado que não é da categoria Beneficiário, qualquer que seja a idade) paga
	por si; jovem paga pelo responsável, também quando foi incluído numa atividade "Para
	adultos". Jovem sem responsável vinculado fica com o próprio cadastro (que guarda o
	contato do responsável).
	"""
	if p.get("tipo_pessoa") == "Responsavel":
		return ("Responsavel", cstr(p.get("pessoa")))
	if cint(p.get("adulto")):
		# O adulto que também é responsável de jovens (mesma pessoa, mesma chave de CPF) paga
		# tudo junto, como responsável: uma mensagem, um link e uma tela para a família toda.
		mesmo = vinculos.get((MESMA_PESSOA, cstr(p.get("pessoa"))))
		return ("Responsavel", cstr(mesmo)) if mesmo else ("Associado", cstr(p.get("pessoa")))
	vinculo = _primeiro_vinculo(vinculos.get(cstr(p.get("pessoa"))) or [])
	if vinculo and vinculo.get("responsavel"):
		return ("Responsavel", cstr(vinculo["responsavel"]))
	return ("Associado", cstr(p.get("pessoa")))


MESMA_PESSOA = "mesma_pessoa"


def responsaveis_da_mesma_pessoa(associados: list[str]) -> dict[str, str]:
	"""Associado → o `Responsavel` da mesma pessoa, quando ela tem os dois cadastros.

	Os dois cadastros compartilham a chave do CPF: o hash em ``Associado.cpf`` (como em
	``get_responsavel_do_usuario``) ou, no cadastro antigo, o próprio ``name``. Duas consultas.
	"""
	nomes = sorted({cstr(a) for a in associados if a})
	if not nomes:
		return {}
	candidatos = {
		a.name: [c for c in (cstr(a.cpf), a.name) if c]
		for a in frappe.get_all("Associado", filters={"name": ["in", nomes]}, fields=["name", "cpf"])
	}
	chaves = sorted({c for lista in candidatos.values() for c in lista})
	if not chaves:
		return {}
	existentes = set(frappe.get_all("Responsavel", filters={"name": ["in", chaves]}, pluck="name"))
	saida = {}
	for associado, lista in candidatos.items():
		achado = next((c for c in lista if c in existentes), None)
		if achado:
			saida[associado] = achado
	return saida


def associados_da_mesma_pessoa(responsavel: str) -> list[str]:
	"""O caminho de volta: os cadastros de Associado da pessoa deste `Responsavel`."""
	if not responsavel:
		return []
	nomes = set(frappe.get_all("Associado", filters={"cpf": responsavel}, pluck="name"))
	if frappe.db.exists("Associado", responsavel):
		nomes.add(responsavel)
	return sorted(nomes)


def eh_jovem(p) -> bool:
	return p.get("tipo_pessoa") == "Associado" and not cint(p.get("adulto"))


def contar_destinatarios(participantes, vinculos: dict) -> dict:
	"""Quantas mensagens a abertura manda: uma por destinatário, irmãos juntos."""
	quem_paga = [
		p
		for p in participantes
		if not cint(p.get("removido"))
		and p.get("status_pagamento") not in (PAGO, ISENTO, CANCELADO)
		and arredondar(p.get("valor_final")) > 0
	]
	por_destino: dict[tuple, bool] = {}
	for p in quem_paga:
		chave = destinatario_do_participante(p, vinculos)
		por_destino[chave] = por_destino.get(chave, False) or eh_jovem(p)
	familias = sum(1 for de_menor in por_destino.values() if de_menor)
	return {"total": len(por_destino), "familias": familias, "adultos": len(por_destino) - familias}


def linha_do_tempo(status: str, inicio, limite, agendado_em=None, finalizado_em=None) -> list[dict]:
	"""Os cinco passos da cobrança, com o estado de cada um (feito, agora, depois)."""
	passos = [
		(RASCUNHO, "configurando" if status == RASCUNHO else "configurada"),
		(AGENDADO, f"abre {quando(inicio)}" if inicio else "falta o início"),
		(RECEBENDO, f"até {quando(limite)}" if limite else "falta a data-limite"),
		(ENCERRADO, "repasse pelo financeiro"),
		(FINALIZADO, f"em {getdate(finalizado_em).strftime('%d/%m')}" if finalizado_em else ""),
	]
	atual = STATUS_DA_COBRANCA.index(status) if status in STATUS_DA_COBRANCA else 0
	return [
		{
			"status": nome,
			"texto": texto,
			"estado": "feito" if i < atual else ("agora" if i == atual else "depois"),
		}
		for i, (nome, texto) in enumerate(passos)
	]


def _datahora(valor):
	texto = cstr(valor).strip().replace("T", " ")
	if not texto:
		return None
	try:
		return get_datetime(texto).replace(second=0, microsecond=0)
	except Exception:
		frappe.throw(_("Data e hora inválidas: {0}.").format(texto))


def normalizar_configuracao(dados: dict, em_uso: dict[str, int] | None = None) -> dict:
	"""Configuração recebida da tela, conferida. Levanta ValidationError com o motivo."""
	em_uso = em_uso or {}
	categorias, vistas = [], set()
	for bruta in dados.get("categorias") or []:
		nome = " ".join(cstr(bruta.get("nome")).split())
		if not nome:
			frappe.throw(_("Dê um nome a cada categoria."))
		if len(nome) > MAX_NOME_CATEGORIA:
			frappe.throw(_("O nome da categoria {0} é longo demais.").format(nome[:20]))
		if nome.casefold() in vistas:
			frappe.throw(_("A categoria {0} aparece duas vezes.").format(nome))
		valor = flt(bruta.get("valor"))
		if valor < 0:
			frappe.throw(_("O valor de {0} não pode ser negativo.").format(nome))
		vistas.add(nome.casefold())
		categorias.append({"nome": nome, "valor": arredondar(valor)})
	if len(categorias) > MAX_CATEGORIAS:
		frappe.throw(_("Use no máximo {0} categorias.").format(MAX_CATEGORIAS))
	for nome, pessoas in em_uso.items():
		if pessoas and nome.casefold() not in vistas:
			frappe.throw(
				_(
					"A categoria {0} tem {1} na lista. Mude a categoria dessas pessoas na aba Participantes antes de tirá-la."
				).format(nome, _plural(pessoas, "pessoa", "pessoas"))
			)

	inicio = _datahora(dados.get("inicio_pagamento"))
	limite = _datahora(dados.get("limite_vendas"))
	if inicio and limite and limite <= inicio:
		frappe.throw(_("A data-limite precisa ser depois do início do pagamento."))

	secoes, vistas_secoes = [], set()
	for bruta in dados.get("secoes_elegiveis") or []:
		secao = " ".join(cstr(bruta).split())
		if secao and secao.casefold() not in vistas_secoes:
			vistas_secoes.add(secao.casefold())
			secoes.append(secao)

	return {
		"categorias": categorias,
		"inicio_pagamento": inicio,
		"limite_vendas": limite,
		"secoes_elegiveis": secoes,
		"responsaveis_participam": 1 if cint(dados.get("responsaveis_participam")) else 0,
		# Interruptor de cada mensagem nesta atividade; ausente no pedido vale ligado.
		**{campo: 1 if cint(dados.get(campo, 1)) else 0 for campo in CAMPOS_DAS_MENSAGENS},
	}


def exigir_pronta_para_agendar(config: dict, agora) -> None:
	if not config["categorias"]:
		frappe.throw(_("Crie ao menos uma categoria com valor."))
	if not any(c["valor"] > 0 for c in config["categorias"]):
		frappe.throw(_("Defina o valor de ao menos uma categoria."))
	if not config["inicio_pagamento"] or not config["limite_vendas"]:
		frappe.throw(_("Escolha o início do pagamento e a data-limite."))
	if get_datetime(config["limite_vendas"]) <= get_datetime(agora):
		frappe.throw(_("A data-limite já passou. Escolha uma data no futuro."))


def validar_ajuste(ajuste: str, valor_categoria, valor_reduzido, justificativa: str) -> float:
	"""Valor final do ajuste pedido. Isenção e redução exigem justificativa."""
	if ajuste not in AJUSTES:
		frappe.throw(_("Escolha Integral, Isento ou Reduzido."))
	preco = arredondar(valor_categoria)
	if ajuste == INTEGRAL:
		return preco
	if not cstr(justificativa).strip():
		frappe.throw(_("Diga por que o valor muda. Fica registrado com seu nome e a data."))
	if ajuste == AJUSTE_ISENTO:
		return 0.0
	reduzido = arredondar(valor_reduzido)
	if reduzido <= 0 or reduzido >= preco:
		frappe.throw(_("O valor reduzido precisa ser maior que zero e menor que {0}.").format(moeda(preco)))
	return reduzido


def _plural(n: int, um: str, varios: str) -> str:
	return f"{n} {um if n == 1 else varios}"


def descricao_do_produto(atividade: str, participante: str) -> str:
	"""'{atividade} - {participante}', o que aparece no checkout da InfinitePay."""
	texto = f"{' '.join(cstr(atividade).split())} - {' '.join(cstr(participante).split())}"
	return texto[:MAX_DESCRICAO_PRODUTO]


def caminho_de_retorno(origem: str | None, participante: str, padrao: str) -> str:
	"""Caminho do Gris para onde a InfinitePay devolve, com ``?pago=<participante>``.

	Só aceita caminho relativo das páginas de pagamento; o resto (outro site, ``//``,
	``javascript:``) cai na página padrão.
	"""
	partes = urlsplit(cstr(origem).strip())
	caminho = partes.path
	valido = (
		not partes.scheme
		and not partes.netloc
		and caminho.startswith("/")
		and not caminho.startswith("//")
		and "\\" not in caminho
		and any(caminho.startswith(prefixo) for prefixo in ORIGENS_DE_RETORNO)
	)
	if not valido:
		caminho, consulta = padrao, []
	else:
		consulta = [(k, v) for k, v in parse_qsl(partes.query) if k != "pago"]
	consulta.append(("pago", participante))
	return f"{caminho}?{urlencode(consulta)}"


def validar_documento(doc) -> None:
	"""Regras que o próprio ``Financeiro da Atividade`` garante (também no Desk)."""
	if doc.status not in STATUS_DA_COBRANCA:
		doc.status = RASCUNHO
	vistas = set()
	for linha in doc.get("categorias") or []:
		linha.nome = " ".join(cstr(linha.nome).split())
		if not linha.nome:
			frappe.throw(_("Dê um nome a cada categoria."))
		if linha.nome.casefold() in vistas:
			frappe.throw(_("A categoria {0} aparece duas vezes.").format(linha.nome))
		if flt(linha.valor) < 0:
			frappe.throw(_("O valor de {0} não pode ser negativo.").format(linha.nome))
		vistas.add(linha.nome.casefold())
	secoes, vistas = [], set()
	for linha in doc.get("secoes_elegiveis") or []:
		linha.secao = " ".join(cstr(linha.secao).split())
		if linha.secao and linha.secao.casefold() not in vistas:
			vistas.add(linha.secao.casefold())
			secoes.append(linha)
	doc.set("secoes_elegiveis", secoes)
	for i, linha in enumerate(secoes, start=1):
		linha.idx = i
	if (
		doc.inicio_pagamento
		and doc.limite_vendas
		and get_datetime(doc.limite_vendas) <= get_datetime(doc.inicio_pagamento)
	):
		frappe.throw(_("A data-limite precisa ser depois do início do pagamento."))


# ------------------------------------------------------------------ leitura


def _atividade(nome: str) -> frappe._dict:
	dados = frappe.db.get_value(
		"Calendario",
		nome,
		["name", "atividade", "inicio", "tem_cobranca", "tem_participantes", "publico", "todo_o_grupo"],
		as_dict=True,
	)
	if not dados:
		frappe.throw(_("Atividade não encontrada."), frappe.DoesNotExistError)
	return dados


def _so_adultos(atividade: frappe._dict) -> int:
	from gris.api.atividades.participantes import PUBLICO_ADULTOS

	return 1 if atividade.get("publico") == PUBLICO_ADULTOS else 0


def financeiro(atividade: str, for_update: bool = False) -> frappe._dict | None:
	return frappe.db.get_value(
		DOCTYPE,
		atividade,
		[
			"name",
			"status",
			"cobrar",
			"inicio_pagamento",
			"limite_vendas",
			*CAMPOS_DAS_MENSAGENS,
			"responsaveis_participam",
			"agendado_em",
			"abertura_avisada_em",
			"encerramento_avisado_em",
			"finalizado_em",
			"total_previsto",
			"total_arrecadado",
			"total_repassado",
			"modified",
		],
		as_dict=True,
		for_update=for_update,
	)


def categorias(atividade: str) -> list[frappe._dict]:
	return frappe.get_all(
		"Categoria de Participacao",
		filters={"parenttype": DOCTYPE, "parent": atividade},
		fields=["nome", "valor"],
		order_by="idx asc",
	)


def secoes_configuradas(atividade: str) -> list[str]:
	return frappe.get_all(
		"Secao Elegivel da Atividade",
		filters={"parenttype": DOCTYPE, "parent": atividade},
		pluck="secao",
		order_by="idx asc",
	)


def config_da_geracao(atividade: str) -> dict | None:
	"""Seções elegíveis e "responsáveis participam" da cobrança, para a lista de participantes.

	None quando a atividade não cobra pelo Gris: a lista usa as seções da atividade.
	"""
	if not cint(frappe.db.get_value("Calendario", atividade, "tem_cobranca")):
		return None
	fin = frappe.db.get_value(DOCTYPE, atividade, ["responsaveis_participam"], as_dict=True)
	if not fin:
		return None
	return {
		"secoes": secoes_configuradas(atividade),
		"responsaveis_participam": cint(fin.responsaveis_participam),
	}


def nomes_das_categorias(atividade: str) -> list[str] | None:
	"""Categorias da cobrança, ou None quando a atividade não cobra (vale o padrão)."""
	if not cint(frappe.db.get_value("Calendario", atividade, "tem_cobranca")):
		return None
	nomes = [c.nome for c in categorias(atividade)]
	return nomes or None


CAMPOS_DO_PARTICIPANTE = (
	"name",
	"tipo_pessoa",
	"pessoa",
	"nome",
	"secao",
	"adulto",
	"categoria",
	"valor_categoria",
	"valor_final",
	"ajuste",
	"status_pagamento",
	"removido",
	"cobranca",
	"pago_em",
)


def _participantes(atividade: str) -> list[frappe._dict]:
	return frappe.get_all(
		PARTICIPANTE,
		filters={"atividade": atividade},
		fields=list(CAMPOS_DO_PARTICIPANTE),
		order_by="nome asc",
	)


def _vinculos(participantes) -> dict:
	"""Vínculos dos jovens com seus responsáveis e, sob a chave ``(MESMA_PESSOA, adulto)``, o
	`Responsavel` do adulto que também é responsável. Até três consultas, nunca por linha."""
	associados = [p for p in participantes if p.tipo_pessoa == "Associado" and p.pessoa]
	jovens = sorted({p.pessoa for p in associados if not cint(p.adulto)})
	adultos = sorted({p.pessoa for p in associados if cint(p.adulto)})
	saida: dict = {}
	if jovens:
		for v in frappe.get_all(
			"Responsavel Vinculo",
			filters={"beneficiario_associado": ["in", jovens], "responsavel": ["is", "set"]},
			fields=["beneficiario_associado", "responsavel", "primeiro_responsavel", "é_guardiao_legal"],
		):
			saida.setdefault(v.beneficiario_associado, []).append(v)
	for adulto, responsavel in responsaveis_da_mesma_pessoa(adultos).items():
		saida[(MESMA_PESSOA, adulto)] = responsavel
	return saida


# ------------------------------------------------------------------ gravação


def garantir_financeiro(atividade: str) -> str:
	"""Cria o ``Financeiro da Atividade`` em Rascunho, se ainda não existe."""
	if frappe.db.exists(DOCTYPE, atividade):
		return atividade
	from gris.api.atividades.participantes import CATEGORIA_BENEFICIARIO, CATEGORIA_ESCOTISTA

	atv = _atividade(atividade)
	em_uso = frappe.get_all(
		PARTICIPANTE,
		filters={"atividade": atividade, "categoria": ["is", "set"]},
		pluck="categoria",
		distinct=True,
	)
	nomes = [CATEGORIA_BENEFICIARIO, CATEGORIA_ESCOTISTA]
	nomes += [c for c in sorted(em_uso) if c not in nomes]
	secoes = (
		[]
		if cint(atv.todo_o_grupo)
		else frappe.get_all(
			"Calendario Secao",
			filters={"parenttype": "Calendario", "parent": atividade},
			pluck="secao",
			order_by="idx asc",
		)
	)
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"atividade": atividade,
			"status": RASCUNHO,
			"cobrar": cint(atv.tem_cobranca),
			"categorias": [{"nome": n, "valor": 0} for n in nomes],
			"secoes_elegiveis": [{"secao": s} for s in secoes],
		}
	)
	# Criado pelo hook da atividade, que já passou pela permissão de quem a edita.
	doc.insert(ignore_permissions=True)
	return doc.name


def gravar_totais(atividade: str) -> dict:
	"""Previsto e arrecadado pela soma dos participantes, gravados por campo."""
	linha = frappe.db.sql(
		"""
		SELECT
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s THEN valor_final ELSE 0 END), 0) AS arrecadado,
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s
				OR (removido = 0 AND status_pagamento != %(cancelado)s) THEN valor_final ELSE 0 END), 0) AS previsto
		FROM `tabParticipante da Atividade`
		WHERE atividade = %(atividade)s
		""",
		{"pago": PAGO, "cancelado": CANCELADO, "atividade": atividade},
		as_dict=True,
	)[0]
	totais = {
		"total_previsto": arredondar(linha.previsto),
		"total_arrecadado": arredondar(linha.arrecadado),
	}
	if frappe.db.exists(DOCTYPE, atividade):
		frappe.db.set_value(DOCTYPE, atividade, totais, update_modified=False)
	return totais


def recalcular(atividade: str) -> dict:
	"""Valores e status de todos os participantes pela configuração atual, e os totais.

	Agrupa as linhas que mudam para o mesmo resultado e grava cada grupo num UPDATE só. A
	linha paga nunca é tocada (nem se ficou paga no meio do caminho: o UPDATE confere).
	"""
	fin = financeiro(atividade, for_update=True)
	cobrar = cint(fin.cobrar) if fin else 0
	status = fin.status if fin else RASCUNHO
	precos = {c.nome: c.valor for c in categorias(atividade)} if fin else {}
	linhas = _participantes(atividade)
	grupos: dict[tuple, list[str]] = {}
	for p in linhas:
		alvo = calcular_participante(p, precos, status, cobrar)
		atual = {
			"valor_categoria": arredondar(p.valor_categoria),
			"valor_final": arredondar(p.valor_final),
			"status_pagamento": cstr(p.status_pagamento),
		}
		if alvo != atual:
			grupos.setdefault(tuple(sorted(alvo.items())), []).append(p.name)
			p.update(alvo)
	tabela = frappe.qb.DocType(PARTICIPANTE)
	for chave, nomes in grupos.items():
		valores = dict(chave)
		consulta = frappe.qb.update(tabela)
		for campo, valor in valores.items():
			consulta = consulta.set(tabela[campo], valor)
		consulta.where(tabela.name.isin(nomes)).where(tabela.status_pagamento != PAGO).run()
	gravar_totais(atividade)
	return resumo_financeiro(linhas)


def cancelar_cobrancas_pendentes(atividade: str, participante: str | None = None) -> int:
	"""Cancela as cobranças pendentes da atividade (ou de um participante). Devolve quantas."""
	if participante:
		nomes_participantes = [participante]
	else:
		nomes_participantes = frappe.get_all(PARTICIPANTE, filters={"atividade": atividade}, pluck="name")
	if not nomes_participantes:
		return 0
	pendentes = frappe.get_all(
		COBRANCA,
		filters={
			"finalidade": FINALIDADE,
			"status": COB_PENDENTE,
			"participante_atividade": ["in", nomes_participantes],
		},
		pluck="name",
	)
	if pendentes:
		# Um UPDATE só (a janela que fecha pode ter dezenas de pendentes).
		frappe.db.set_value(COBRANCA, {"name": ["in", pendentes]}, "status", COB_CANCELADA)
	return len(pendentes)


def _mudar_status(atividade: str, anterior: str, novo: str, avisar: bool = True) -> None:
	"""Grava o status novo. Abrir ou fechar a janela põe as mensagens na fila logo depois do
	commit (``mensagens.agendar_processamento``); o job de hora em hora é a rede de segurança.
	``avisar=False`` é de quem já está mandando as mensagens (o próprio job)."""
	valores: dict = {"status": novo}
	if anterior == ENCERRADO and novo in (AGENDADO, RECEBENDO):
		# Prazo estendido: o aviso de encerramento vale de novo quando fechar.
		valores["encerramento_avisado_em"] = None
	frappe.db.set_value(DOCTYPE, atividade, valores)
	if novo in (ENCERRADO, RASCUNHO):
		cancelar_cobrancas_pendentes(atividade)
	if avisar and novo in (RECEBENDO, ENCERRADO):
		from gris.api.atividades.mensagens import agendar_processamento

		agendar_processamento(atividade)


def atualizar_pelo_relogio(atividade: str, agora=None, avisar: bool = True) -> str | None:
	"""Vira Agendado → Recebendo → Encerrado conforme a janela. Devolve o status novo, se mudou."""
	fin = financeiro(atividade, for_update=True)
	if not fin:
		return None
	novo = status_pelo_relogio(fin.status, fin.inicio_pagamento, fin.limite_vendas, agora or now_datetime())
	if novo == fin.status:
		return None
	_mudar_status(atividade, fin.status, novo, avisar=avisar)
	recalcular(atividade)
	return novo


def sincronizar_com_atividade(doc) -> None:
	"""Chamado no ``on_update`` do Calendario: liga ou desliga a cobrança da atividade."""
	ligada = cint(doc.get("tem_cobranca"))
	if not frappe.db.exists(DOCTYPE, doc.name):
		if ligada:
			garantir_financeiro(doc.name)
		return
	fin = financeiro(doc.name, for_update=True)
	if cint(fin.cobrar) == ligada:
		return
	frappe.db.set_value(DOCTYPE, doc.name, "cobrar", ligada)
	if not ligada and fin.status not in (RASCUNHO, FINALIZADO):
		# Desligar só é possível sem ninguém pago (o Calendario recusa antes): volta ao
		# rascunho, os links pendentes deixam de valer e a lista volta a "Não liberado".
		_mudar_status(doc.name, fin.status, RASCUNHO)
	recalcular(doc.name)


def apagar_da_atividade(atividade: str) -> None:
	"""Chamado no ``on_trash`` do Calendario, que já recusou se alguém pagou."""
	cancelar_cobrancas_pendentes(atividade)
	if frappe.db.exists(DOCTYPE, atividade):
		frappe.delete_doc(DOCTYPE, atividade, ignore_permissions=True, force=True)


# ------------------------------------------------------------------ cobrança e pagamento


def _cliente(p: frappe._dict) -> dict:
	"""Nome, e-mail e telefone de quem paga, para o checkout."""
	tipo, nome = destinatario_do_participante(p, _vinculos([p]))
	if tipo == "Responsavel":
		dados = (
			frappe.db.get_value(
				"Responsavel",
				nome,
				["nome_completo", "email", "celular", "telefone_secundario"],
				as_dict=True,
			)
			or frappe._dict()
		)
		return {
			"customer_name": cstr(dados.nome_completo),
			"customer_email": cstr(dados.email).strip(),
			"customer_phone": cstr(dados.celular or dados.telefone_secundario).strip(),
		}
	dados = (
		frappe.db.get_value(
			"Associado",
			nome,
			[
				"nome_completo",
				"email",
				"email_cobranca",
				"telefone",
				"telefone_cobranca",
				"nome_responsavel_1",
				"telefone_responsavel_1",
				"email_responsavel_1",
			],
			as_dict=True,
		)
		or frappe._dict()
	)
	if eh_jovem(p):
		# Jovem sem responsável vinculado: o contato do responsável que o cadastro guarda.
		return {
			"customer_name": cstr(dados.nome_responsavel_1 or dados.nome_completo),
			"customer_email": cstr(dados.email_responsavel_1 or dados.email_cobranca).strip(),
			"customer_phone": cstr(dados.telefone_responsavel_1 or dados.telefone_cobranca).strip(),
		}
	return {
		"customer_name": cstr(dados.nome_completo),
		"customer_email": cstr(dados.email or dados.email_cobranca).strip(),
		"customer_phone": cstr(dados.telefone or dados.telefone_cobranca).strip(),
	}


_ITENS_SEM_TRAVA = (
	"SELECT quantidade, preco FROM `tabItem Cobranca Infinitepay` WHERE parenttype = %s AND parent = %s"
)
_ITENS_COM_TRAVA = _ITENS_SEM_TRAVA + " FOR UPDATE"


def _valor_da_cobranca(nome: str, for_update: bool = False) -> float:
	"""Soma dos itens. Com ``for_update``, leitura bloqueante: enxerga a cobrança que outra
	transação acabou de gravar (a leitura comum fica na foto do início da transação)."""
	itens = frappe.db.sql(
		_ITENS_COM_TRAVA if for_update else _ITENS_SEM_TRAVA, (COBRANCA, nome), as_dict=True
	)
	return arredondar(sum(flt(i.quantidade) * flt(i.preco) for i in itens))


def novo_order_nsu(participante: str) -> str:
	carimbo = now_datetime().strftime("%Y%m%d%H%M%S")
	# O sufixo evita colisão quando o valor muda duas vezes no mesmo segundo.
	return f"{PREFIXO_ORDER_NSU}{participante}-{carimbo}-{frappe.generate_hash(length=4)}"


def _motivo_fora_da_janela(fin: frappe._dict) -> str:
	if fin.status in (RASCUNHO, AGENDADO):
		if fin.status == AGENDADO and fin.inicio_pagamento:
			return _("O pagamento abre em {0}.").format(quando(fin.inicio_pagamento))
		return _("O pagamento desta atividade ainda não foi liberado.")
	if fin.limite_vendas:
		return _("O prazo para pagar terminou em {0}.").format(quando(fin.limite_vendas))
	return _("O prazo para pagar terminou.")


def emitir_para_participante(participante: str, origem: str | None = None) -> dict:
	"""Cria ou reaproveita a cobrança do participante e devolve o link da InfinitePay.

	Não checa papel: quem chama é ``gerar_link_pagamento`` (quem gere ou o destinatário).
	A linha do participante e a cobrança atual são lidas com bloqueio: dois cliques ao mesmo
	tempo esperam um pelo outro, e o segundo reaproveita a cobrança do primeiro.
	"""
	base = frappe.db.get_value(PARTICIPANTE, participante, ["name", "atividade"], as_dict=True)
	if not base:
		frappe.throw(_("Participante não encontrado."), frappe.DoesNotExistError)
	atv = _atividade(base.atividade)
	if not cint(atv.tem_cobranca):
		frappe.throw(_("Esta atividade não cobra pelo Gris."))
	atualizar_pelo_relogio(atv.name)
	fin = financeiro(atv.name, for_update=True)
	if not fin:
		frappe.throw(_("A cobrança desta atividade ainda não foi configurada."))
	p = frappe.db.get_value(
		PARTICIPANTE, participante, list(CAMPOS_DO_PARTICIPANTE), as_dict=True, for_update=True
	)
	if cint(p.removido):
		frappe.throw(_("{0} saiu da lista desta atividade.").format(p.nome))
	if p.status_pagamento == PAGO:
		frappe.throw(_("{0} já pagou esta atividade.").format(p.nome))
	if p.status_pagamento == ISENTO:
		frappe.throw(_("{0} está isento(a) nesta atividade.").format(p.nome))
	if fin.status != RECEBENDO:
		frappe.throw(_motivo_fora_da_janela(fin))
	valor = arredondar(p.valor_final)
	if p.status_pagamento != AGUARDANDO or valor <= 0:
		frappe.throw(_("O pagamento de {0} não está liberado.").format(p.nome))

	descricao = descricao_do_produto(atv.atividade, p.nome)
	atual = None
	if p.cobranca:
		atual = frappe.db.get_value(
			COBRANCA, p.cobranca, ["name", "status", "link_pagamento"], as_dict=True, for_update=True
		)
	if (
		atual
		and atual.status == COB_PENDENTE
		and atual.link_pagamento
		and _valor_da_cobranca(atual.name, for_update=True) == valor
	):
		return {"cobranca": atual.name, "link": atual.link_pagamento, "reaproveitada": True}

	retorno = caminho_de_retorno(origem, participante, f"/calendario/atividades/{atv.name}")
	cobranca = frappe.get_doc(
		{
			"doctype": COBRANCA,
			"order_nsu": novo_order_nsu(participante),
			"status": COB_PENDENTE,
			"finalidade": FINALIDADE,
			"participante_atividade": participante,
			"associado": p.pessoa if p.tipo_pessoa == "Associado" else None,
			"redirect_url": get_url(retorno),
			"itens": [{"descricao": descricao, "quantidade": 1, "preco": valor}],
			**_cliente(p),
		}
	)
	# Quem chama já passou pela permissão de quem gere ou do destinatário; a InfinitePay é
	# chamada no after_insert (link) e um erro dela levanta aqui.
	cobranca.insert(ignore_permissions=True)
	link = frappe.db.get_value(COBRANCA, cobranca.name, "link_pagamento")
	if not link:
		frappe.throw(_("A InfinitePay não devolveu o link de pagamento. Tente de novo."))
	if atual and atual.status == COB_PENDENTE:
		frappe.db.set_value(COBRANCA, atual.name, "status", COB_SUBSTITUIDA)
	frappe.db.set_value(PARTICIPANTE, participante, "cobranca", cobranca.name)
	return {"cobranca": cobranca.name, "link": link, "reaproveitada": False}


def eh_destinatario(p: frappe._dict, user: str | None = None) -> bool:
	"""O usuário paga por este participante: o adulto por si, o responsável pelo jovem.

	O jovem logado não paga a própria atividade quando tem responsável vinculado (quem paga é
	o responsável); sem vínculo, o próprio cadastro é o destinatário.
	"""
	from gris.api.acessos.permissoes import associado_do_usuario
	from gris.api.responsavel_acesso import get_responsavel_do_usuario

	user = cstr(user or frappe.session.user)
	if not user or user == "Guest":
		return False
	linha = frappe._dict(p)
	if p.tipo_pessoa == "Associado" and "adulto" not in linha:
		linha.adulto = frappe.db.get_value(PARTICIPANTE, p.name, "adulto")
	if p.tipo_pessoa == "Associado":
		associado = associado_do_usuario(user)
		if associado and associado.name == p.pessoa:
			# O adulto paga por si (também quando a cobrança vai para o cadastro de
			# responsável dele); o jovem, só quando não tem responsável vinculado.
			if cint(linha.adulto):
				return True
			return destinatario_do_participante(linha, _vinculos([linha])) == ("Associado", p.pessoa)
	responsavel = get_responsavel_do_usuario(user, incluir_vinculo_do_beneficiario=False)
	if not responsavel:
		return False
	if p.tipo_pessoa == "Responsavel":
		return responsavel == p.pessoa
	if cint(linha.adulto):
		# O próprio responsável, inscrito como associado adulto (mesma pessoa).
		return responsaveis_da_mesma_pessoa([p.pessoa]).get(p.pessoa) == responsavel
	# Qualquer responsável vinculado ao jovem pode pagar, não só o principal.
	return bool(
		frappe.db.exists(
			"Responsavel Vinculo", {"responsavel": responsavel, "beneficiario_associado": p.pessoa}
		)
	)


def _mensagem_da_excecao(erro: Exception) -> str:
	texto = cstr(erro.args[0] if erro.args else erro).strip()
	# O texto já foi mostrado na exceção; a mensagem não deve voltar como popup do Desk.
	frappe.local.message_log = []
	return frappe.utils.strip_html(texto) or _("Não foi possível agora. Tente de novo.")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def gerar_link_pagamento(participante: str, origem: str | None = None) -> dict:
	"""Link da InfinitePay para um participante com pagamento aberto.

	Pode pedir quem gere a atividade ou quem paga por aquele participante. Os erros
	previstos (fora da janela, já pago, InfinitePay fora do ar) voltam como dado.
	"""
	permissoes.exigir_login()
	p = frappe.db.get_value(
		PARTICIPANTE, cstr(participante), ["name", "atividade", "tipo_pessoa", "pessoa"], as_dict=True
	)
	if not p:
		frappe.throw(_("Participante não encontrado."), frappe.DoesNotExistError)
	if not (permissoes.pode_gerir_atividade(p.atividade) or eh_destinatario(p)):
		frappe.throw(_("Você não pode pagar por esta pessoa."), frappe.PermissionError)
	frappe.db.savepoint("link_atividade")
	try:
		resultado = emitir_para_participante(p.name, origem)
	except frappe.ValidationError as erro:
		frappe.db.rollback(save_point="link_atividade")
		return {"ok": False, "mensagem": _mensagem_da_excecao(erro)}
	return {"ok": True, **resultado}


def on_cobranca_atualizada(doc, method=None):
	"""Pagamento confirmado: participante Pago, totais refeitos e um crédito no extrato.

	Registrado em ``doc_events`` (``on_update`` da ``Cobranca Infinitepay``), ao lado dos
	handlers da festa e da contribuição. Idempotente: o webhook repetido, a sincronização
	manual e um ``save`` qualquer da cobrança paga não duplicam nada. Grava só por campo.
	"""
	if doc.finalidade != FINALIDADE or doc.status != COB_PAGA:
		return
	participante = cstr(doc.participante_atividade)
	atividade = frappe.db.get_value(PARTICIPANTE, participante, "atividade") if participante else None
	if not atividade:
		frappe.log_error(
			title="Cobrança de atividade paga sem participante",
			message=f"cobranca={doc.name} participante={participante or '—'}: nada foi marcado.",
		)
		return
	# Mesma ordem do recálculo: o financeiro da atividade antes da linha.
	frappe.db.get_value(DOCTYPE, atividade, "name", for_update=True)
	p = frappe.db.get_value(
		PARTICIPANTE, participante, ["name", "status_pagamento", "cobranca"], as_dict=True, for_update=True
	)
	if p.status_pagamento != PAGO:
		frappe.db.set_value(
			PARTICIPANTE,
			participante,
			{
				"status_pagamento": PAGO,
				"pago_em": now_datetime(),
				"cobranca": doc.name,
				# O que entrou é o valor desta cobrança, mesmo que o preço tenha mudado depois.
				"valor_final": _valor_da_cobranca(doc.name),
			},
		)
		gravar_totais(atividade)
	elif p.cobranca != doc.name:
		frappe.log_error(
			title="Atividade paga duas vezes",
			message=(
				f"participante={participante}: a cobrança {doc.name} foi paga, mas a {p.cobranca} "
				"já tinha pago. O crédito entra no extrato; o estorno é com o financeiro."
			),
		)
	_lancar_credito_sem_derrubar(doc.name)


def _lancar_credito_sem_derrubar(cobranca: str) -> None:
	"""O pagamento já está marcado: uma falha no extrato não pode desfazê-lo.

	O job diário (``lancar_creditos_pendentes``) tenta de novo.
	"""
	frappe.db.savepoint("credito_atividade")
	try:
		lancar_credito(cobranca)
	except Exception:
		frappe.db.rollback(save_point="credito_atividade")
		frappe.log_error(
			title="Crédito da atividade não lançado",
			message=f"cobranca={cobranca}\n{frappe.get_traceback()}",
		)


def _configuracoes() -> dict:
	return frappe.db.get_singles_dict("Configuracoes de Atividades") or {}


def lancar_credito(cobranca: str) -> str | None:
	"""Crédito no extrato pelo pagamento da atividade, uma vez só (``COBIP-<cobrança>``).

	A existência é conferida com leitura bloqueante: um segundo webhook, numa transação que
	começou antes do primeiro terminar, enxerga o crédito já gravado e só reaponta o vínculo
	(o ``save`` dele pode ter apagado ``transacao_extrato`` com a cópia antiga).
	"""
	cob = frappe.db.get_value(
		COBRANCA,
		cobranca,
		[
			"name",
			"status",
			"finalidade",
			"participante_atividade",
			"transacao_extrato",
			"capture_method",
			"transaction_nsu",
			"paid_amount",
		],
		as_dict=True,
		for_update=True,
	)
	if not cob or cob.finalidade != FINALIDADE or cob.status != COB_PAGA:
		return None
	id_transacao = f"{PREFIXO_CREDITO}{cob.name}"
	existente = frappe.db.sql(
		"SELECT name FROM `tabTransacao Extrato Geral` WHERE name = %s FOR UPDATE", (id_transacao,)
	)
	if existente:
		if cob.transacao_extrato != id_transacao:
			frappe.db.set_value(COBRANCA, cob.name, "transacao_extrato", id_transacao, update_modified=False)
		return id_transacao

	p = (
		frappe.db.get_value(
			PARTICIPANTE,
			cob.participante_atividade,
			["atividade", "nome", "tipo_pessoa", "pessoa"],
			as_dict=True,
		)
		or frappe._dict()
	)
	titulo = frappe.db.get_value("Calendario", p.atividade, "atividade") if p.atividade else ""
	config = _configuracoes()
	carteira = cstr(config.get("carteira_recebimento")) or CARTEIRA_PADRAO
	categoria = cstr(config.get("categoria_credito_atividade")) or CATEGORIA_CREDITO_PADRAO
	valor = _valor_da_cobranca(cob.name) or arredondar(flt(cob.paid_amount) / 100.0)
	transacao = frappe.get_doc(
		{
			"doctype": "Transacao Extrato Geral",
			"id": id_transacao,
			"descricao": f"Atividade {titulo} — {p.nome or ''}".strip(" —"),
			"descricao_reduzida": "Atividade",
			"debito_credito": "Crédito",
			"valor": valor,
			"valor_absoluto": valor,
			"data_transacao": getdate(),
			"metodo": METODO_POR_CAPTURA.get(cstr(cob.capture_method).strip().lower(), "Cartão"),
			"beneficiario": p.pessoa if p.tipo_pessoa == "Associado" else None,
			"nome_atividade": cstr(titulo)[:140],
			"transacao_revisada": 1,
			"observacoes": (
				f"Pagamento da atividade pela cobrança InfinitePay {cob.name} "
				f"(participante {cob.participante_atividade}). "
				f"transaction_nsu={cob.transaction_nsu or '—'}. paid_amount={cob.paid_amount or 0} centavos."
			),
		}
	)
	if frappe.db.exists("Carteira", carteira):
		transacao.carteira = carteira
	if frappe.db.exists("Instituicao Financeira", INSTITUICAO_INFINITEPAY):
		transacao.instituicao = INSTITUICAO_INFINITEPAY
	if frappe.db.exists("Categoria de Transacao", categoria):
		transacao.categoria = categoria
	# O webhook não tem sessão; a `Transacao Extrato Geral` só dá escrita a System Manager.
	transacao.insert(ignore_permissions=True)
	frappe.db.set_value(COBRANCA, cob.name, "transacao_extrato", transacao.name, update_modified=False)
	return transacao.name


def lancar_creditos_pendentes() -> int:
	"""Job diário: lança o crédito das cobranças de atividade pagas que ficaram sem ele."""
	pendentes = frappe.get_all(
		COBRANCA,
		filters={"finalidade": FINALIDADE, "status": COB_PAGA, "transacao_extrato": ["is", "not set"]},
		pluck="name",
	)
	lancados = 0
	for nome in pendentes:
		frappe.db.savepoint("credito_pendente")
		try:
			if lancar_credito(nome):
				lancados += 1
		except Exception:
			frappe.db.rollback(save_point="credito_pendente")
			frappe.log_error(
				title="Crédito da atividade não lançado (job diário)",
				message=f"cobranca={nome}\n{frappe.get_traceback()}",
			)
	return lancados


# ------------------------------------------------------------------ configuração (aba Pagamentos)


def _em_uso(linhas) -> dict[str, int]:
	contagem: dict[str, int] = {}
	for p in linhas:
		if cint(p.removido) and p.status_pagamento != PAGO:
			continue
		contagem[cstr(p.categoria)] = contagem.get(cstr(p.categoria), 0) + 1
	return contagem


def _config_atual(atividade: str, fin: frappe._dict) -> dict:
	return {
		"categorias": [{"nome": c.nome, "valor": arredondar(c.valor)} for c in categorias(atividade)],
		"inicio_pagamento": fin.inicio_pagamento,
		"limite_vendas": fin.limite_vendas,
		"secoes_elegiveis": secoes_configuradas(atividade),
		"responsaveis_participam": cint(fin.responsaveis_participam),
		**{campo: cint(fin.get(campo)) for campo in CAMPOS_DAS_MENSAGENS},
	}


def _com_responsavel(config: dict, so_adultos: int) -> dict:
	"""Com "responsáveis participam", a categoria Responsável existe (sem valor, se nova)."""
	from gris.api.atividades.participantes import CATEGORIA_RESPONSAVEL

	if config["responsaveis_participam"] and not so_adultos:
		if not any(c["nome"].casefold() == CATEGORIA_RESPONSAVEL.casefold() for c in config["categorias"]):
			config["categorias"].append({"nome": CATEGORIA_RESPONSAVEL, "valor": 0.0})
	return config


def _status_depois(fin: frappe._dict, config: dict, agendar: bool, agora) -> str:
	if fin.status == RASCUNHO and not agendar:
		return RASCUNHO
	if not config["inicio_pagamento"] or not config["limite_vendas"]:
		return RASCUNHO
	return status_pelo_relogio(AGENDADO, config["inicio_pagamento"], config["limite_vendas"], agora)


def _simular(linhas, config: dict, status: str) -> list[frappe._dict]:
	precos = {c["nome"]: c["valor"] for c in config["categorias"]}
	return [frappe._dict({**p, **calcular_participante(p, precos, status, 1)}) for p in linhas]


def _linha_nova(item: dict) -> frappe._dict:
	"""Pessoa que a geração vai incluir, no formato de uma linha ainda sem valores."""
	return frappe._dict(
		{
			**item,
			"name": "",
			"valor_categoria": 0,
			"valor_final": 0,
			"ajuste": "",
			"status_pagamento": NAO_LIBERADO,
			"removido": 0,
			"cobranca": None,
		}
	)


def _novos_da_lista(atividade: str, config: dict) -> list[dict]:
	from gris.api.atividades.participantes import novos_com_config

	return novos_com_config(atividade, config["secoes_elegiveis"], config["responsaveis_participam"])


def _o_que_vai_acontecer(
	fin: frappe._dict,
	atual: dict,
	novo: dict,
	status: str,
	linhas,
	simulados,
	novos: list[dict],
	destinatarios: dict,
	todo_o_grupo: int,
) -> list[dict]:
	"""Consequências da gravação, na ordem em que acontecem. Cada item: ícone, título, texto."""
	itens = []
	if status == AGENDADO:
		itens.append(
			{
				"icone": "calendar-clock",
				"titulo": f"Abre em {quando(novo['inicio_pagamento'])}",
				"texto": "O status muda para Recebendo sozinho, e só então dá para pagar.",
			}
		)
	elif status == RECEBENDO and fin.status != RECEBENDO:
		itens.append(
			{
				"icone": "wallet",
				"titulo": "O pagamento abre agora",
				"texto": "O início já passou: quem está na lista pode pagar assim que você salvar.",
			}
		)
	if status in (AGENDADO, RECEBENDO) and fin.status in (RASCUNHO, AGENDADO, ENCERRADO):
		if novo["msg_abertura"] and destinatarios["total"]:
			itens.append(
				{
					"icone": "message-circle",
					"titulo": _plural(
						destinatarios["total"], "mensagem no WhatsApp", "mensagens no WhatsApp"
					),
					"texto": (
						f"{_plural(destinatarios['familias'], 'para responsável', 'para responsáveis')} "
						f"(jovens menores de 18) e {_plural(destinatarios['adultos'], 'para adulto', 'para adultos')}, "
						"com o link do Gris. Irmãos vão numa mensagem só."
					)
					if destinatarios["familias"]
					else f"Uma para cada adulto da lista, com o link do Gris ({destinatarios['adultos']}).",
				}
			)
		elif not novo["msg_abertura"]:
			itens.append(
				{
					"icone": "message-circle-off",
					"titulo": "Nenhuma mensagem de abertura",
					"texto": "A mensagem de abertura está desligada: avise as famílias por fora.",
				}
			)
	if status in (AGENDADO, RECEBENDO):
		itens.append(
			{
				"icone": "lock",
				"titulo": f"Fecha em {quando(novo['limite_vendas'])}",
				"texto": "Links pendentes são cancelados e o financeiro recebe o resumo no grupo.",
			}
		)

	precos_antes = {c["nome"]: c["valor"] for c in atual["categorias"]}
	afetados = _em_uso([p for p in linhas if p.status_pagamento != PAGO])
	for c in novo["categorias"]:
		antes = precos_antes.get(c["nome"])
		pessoas = afetados.get(c["nome"], 0)
		if antes is not None and antes != c["valor"] and pessoas:
			itens.append(
				{
					"icone": "tag",
					"titulo": f"{c['nome']}: {moeda(antes)} → {moeda(c['valor'])}",
					"texto": f"Vale para {_plural(pessoas, 'pessoa que ainda não pagou', 'pessoas que ainda não pagaram')}. Quem já pagou não muda.",
				}
			)
		if c["valor"] <= 0 and pessoas and status != RASCUNHO:
			itens.append(
				{
					"icone": "badge-percent",
					"titulo": f"{c['nome']} sem valor",
					"texto": f"{_plural(pessoas, 'pessoa fica isenta', 'pessoas ficam isentas')}. Se não for isso, defina o valor.",
				}
			)
	if novos:
		responsaveis = sum(1 for n in novos if n["tipo_pessoa"] == "Responsavel")
		itens.append(
			{
				"icone": "user-plus",
				"titulo": f"{_plural(len(novos), 'pessoa entra', 'pessoas entram')} na lista",
				"texto": (
					f"Das seções escolhidas{' e os responsáveis dos jovens' if responsaveis else ''}. "
					"Quem foi removido continua fora."
				),
			}
		)
	secoes_antes = {s.casefold() for s in atual["secoes_elegiveis"]}
	secoes_depois = {s.casefold() for s in novo["secoes_elegiveis"]}
	if not todo_o_grupo and secoes_antes - secoes_depois:
		itens.append(
			{
				"icone": "users",
				"titulo": "Seção tirada",
				"texto": "Quem já está na lista continua. Remova à mão na aba Participantes quem não vai.",
			}
		)
	if (
		fin.status == RECEBENDO
		and status == RECEBENDO
		and any(a["valor_final"] != b.get("valor_final") for a, b in zip(simulados, linhas, strict=True))
	):
		itens.append(
			{
				"icone": "refresh-cw",
				"titulo": "Links refeitos no próximo clique",
				"texto": "Quem já abriu o link com o valor antigo recebe um novo ao tocar em Pagar.",
			}
		)
	return itens


def _pendentes(linhas, limite: int = 6) -> list[dict]:
	aguardando = [p for p in linhas if p.status_pagamento == AGUARDANDO and not cint(p.removido)]
	return [
		{
			"name": p.name,
			"nome": p.nome,
			"detalhe": " · ".join(x for x in (cstr(p.secao), cstr(p.categoria)) if x),
			"valor": arredondar(p.valor_final),
		}
		for p in aguardando[:limite]
	]


def _serializar_config(config: dict, em_uso: dict[str, int]) -> dict:
	return {
		"categorias": [{**c, "pessoas": em_uso.get(c["nome"], 0)} for c in config["categorias"]],
		"inicio_pagamento": str(config["inicio_pagamento"] or "")[:16],
		"limite_vendas": str(config["limite_vendas"] or "")[:16],
		"secoes_elegiveis": config["secoes_elegiveis"],
		"responsaveis_participam": config["responsaveis_participam"],
		**{campo: config[campo] for campo in CAMPOS_DAS_MENSAGENS},
	}


@frappe.whitelist(methods=["POST"])
def abrir_cobranca(atividade: str) -> dict:
	"""Tudo o que a aba Pagamentos mostra. Antes, acerta o status pela janela (por isso POST)."""
	permissoes.exigir_pagamentos(atividade)
	atv = _atividade(atividade)
	if not frappe.db.exists(DOCTYPE, atividade):
		garantir_financeiro(atividade)
	atualizar_pelo_relogio(atividade)
	fin = financeiro(atividade)
	linhas = _participantes(atividade)
	so_adultos = _so_adultos(atv)
	em_uso = _em_uso(linhas)
	config = _config_atual(atividade, fin)
	pode_gerir = permissoes.pode_gerir_atividade(atividade)
	return {
		"ok": True,
		"status": fin.status,
		"modificado": str(fin.modified),
		"pode_configurar": pode_gerir and fin.status != FINALIZADO,
		"so_adultos": so_adultos,
		"todo_o_grupo": cint(atv.todo_o_grupo),
		"config": _serializar_config(config, em_uso),
		"linha_do_tempo": linha_do_tempo(
			fin.status, fin.inicio_pagamento, fin.limite_vendas, fin.agendado_em, fin.finalizado_em
		),
		"resumo": resumo_financeiro(linhas),
		"destinatarios": contar_destinatarios(linhas, _vinculos(linhas)),
		"pendentes": _pendentes(linhas) if pode_gerir or permissoes.eh_do_financeiro() else [],
		"pode_reenviar": pode_gerir and mensagens_ligadas(fin),
		"mensagens": _mensagens_da_aba(fin),
		"quando": {"inicio": quando(fin.inicio_pagamento), "limite": quando(fin.limite_vendas)},
	}


def _gravar_configuracao(atividade: str, config: dict, status_novo: str, fin: frappe._dict) -> None:
	doc = frappe.get_doc(DOCTYPE, atividade)
	# Reaproveita as linhas que já existem (o name fica); as novas entram no fim. O idx é
	# renumerado à mão: o objeto reaproveitado mantém o antigo.
	antigas = {cstr(c.nome).casefold(): c for c in doc.get("categorias")}
	linhas = []
	for c in config["categorias"]:
		linha = antigas.get(c["nome"].casefold())
		if linha:
			linha.nome, linha.valor = c["nome"], c["valor"]
		else:
			linha = frappe.get_doc({"doctype": "Categoria de Participacao", **c})
		linhas.append(linha)
	doc.set("categorias", [])
	for i, linha in enumerate(linhas, start=1):
		linha.idx = i
		doc.append("categorias", linha)
	doc.set("secoes_elegiveis", [{"secao": s} for s in config["secoes_elegiveis"]])
	doc.update(
		{
			"inicio_pagamento": config["inicio_pagamento"],
			"limite_vendas": config["limite_vendas"],
			"responsaveis_participam": config["responsaveis_participam"],
			**{campo: config[campo] for campo in CAMPOS_DAS_MENSAGENS},
		}
	)
	if fin.status == RASCUNHO and status_novo != RASCUNHO:
		doc.agendado_em = now_datetime()
		doc.agendado_por = frappe.session.user
	# Os repasses são do financeiro (gris.api.atividades.financeiro) e mudam com o pai travado:
	# a cópia do `get_doc` pode ser anterior a um repasse gravado agora, então o `save` não
	# toca na tabela (nem apaga, nem regrava) e o total repassado vem da leitura com bloqueio.
	doc.flags.preservar_repasses = True
	doc.total_repassado = fin.total_repassado
	# Coordenador sem papel no DocType: o acesso já foi conferido em `exigir_gerir`.
	doc.save(ignore_permissions=True)
	if status_novo != fin.status:
		_mudar_status(atividade, fin.status, status_novo)


@frappe.whitelist(methods=["POST"])
def salvar_cobranca(
	atividade: str,
	dados: str | dict,
	previa: int | str = 1,
	agendar: int | str = 0,
	modificado: str | None = None,
) -> dict:
	"""Prévia ("o que vai acontecer" e o resumo com os valores novos) ou gravação.

	``agendar=1`` tira do Rascunho; fora dele, salvar reavalia o status pela janela (mudar a
	data-limite de uma cobrança encerrada para o futuro reabre o pagamento). Com
	``modificado`` diferente do gravado, volta ``conflito`` em vez de sobrescrever.
	"""
	permissoes.exigir_gerir(atividade)
	atv = _atividade(atividade)
	if not cint(atv.tem_cobranca):
		frappe.throw(_("Ligue a cobrança pelo Gris em Editar dados gerais antes de configurar."))
	garantir_financeiro(atividade)
	fin = financeiro(atividade, for_update=not cint(previa))
	if fin.status == FINALIZADO:
		frappe.throw(_("A cobrança foi finalizada pelo financeiro e não muda mais."))
	if modificado and cstr(modificado) != str(fin.modified) and not cint(previa):
		return {
			"ok": False,
			"conflito": True,
			"mensagem": _(
				"Alguém salvou a cobrança enquanto você editava. Recarregue para ver a versão atual."
			),
		}
	if isinstance(dados, str):
		dados = frappe.parse_json(dados) or {}
	linhas = _participantes(atividade)
	so_adultos = _so_adultos(atv)
	em_uso = _em_uso(linhas)
	novo = _com_responsavel(normalizar_configuracao(dados, em_uso), so_adultos)
	agora = now_datetime()
	vai_agendar = cint(agendar) or fin.status != RASCUNHO
	if vai_agendar:
		exigir_pronta_para_agendar(novo, agora)
	status = _status_depois(fin, novo, bool(cint(agendar)), agora)
	atual = _config_atual(atividade, fin)
	novos = _novos_da_lista(atividade, novo)
	# Quem vai entrar na lista conta no resumo e nas mensagens como se já estivesse nela.
	todos = linhas + [_linha_nova(n) for n in novos]
	# No rascunho, o resumo mostra como fica depois de agendar.
	simulados = _simular(todos, novo, status if status != RASCUNHO else AGENDADO)
	destinatarios = contar_destinatarios(simulados, _vinculos(todos))
	plano = {
		"ok": True,
		"status_atual": fin.status,
		"status": status,
		"resumo": resumo_financeiro(simulados),
		"destinatarios": destinatarios,
		"novos": len(novos),
		"o_que_vai_acontecer": _o_que_vai_acontecer(
			fin,
			atual,
			novo,
			status,
			linhas,
			simulados[: len(linhas)],
			novos,
			destinatarios,
			cint(atv.todo_o_grupo),
		),
		"config": _serializar_config(novo, em_uso),
	}
	if cint(previa):
		return plano
	_gravar_configuracao(atividade, novo, status, fin)
	if novos:
		from gris.api.atividades.participantes import inserir_novos

		inserir_novos(atividade, novos)
	plano["resumo"] = recalcular(atividade)
	plano["modificado"] = str(frappe.db.get_value(DOCTYPE, atividade, "modified"))
	return plano


@frappe.whitelist(methods=["POST"])
def desligar_cobranca(atividade: str) -> dict:
	"""O switch "Cobrar pelo Gris" da aba: desliga na atividade, com as mesmas regras do form."""
	permissoes.exigir_gerir(atividade)
	doc = frappe.get_doc("Calendario", atividade)
	if not cint(doc.tem_cobranca):
		return {"ok": True}
	doc.tem_cobranca = 0
	# Coordenador sem papel no DocType: o acesso já foi conferido em `exigir_gerir`. O
	# Calendario recusa se alguém já pagou.
	doc.save(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def ajustar_valor(
	participante: str,
	ajuste: str,
	valor_reduzido: float | str | None = None,
	justificativa: str | None = None,
	categoria: str | None = None,
) -> dict:
	"""Categoria, isenção ou valor reduzido de um participante (com justificativa)."""
	p = frappe.db.get_value(
		PARTICIPANTE, cstr(participante), [*CAMPOS_DO_PARTICIPANTE, "atividade"], as_dict=True
	)
	if not p:
		frappe.throw(_("Participante não encontrado."), frappe.DoesNotExistError)
	permissoes.exigir_gerir(p.atividade)
	if not cint(frappe.db.get_value("Calendario", p.atividade, "tem_cobranca")):
		frappe.throw(_("Esta atividade não cobra pelo Gris."))
	fin = financeiro(p.atividade, for_update=True)
	if fin and fin.status == FINALIZADO:
		frappe.throw(_("A cobrança foi finalizada pelo financeiro e não muda mais."))
	p = frappe.db.get_value(
		PARTICIPANTE, p.name, [*CAMPOS_DO_PARTICIPANTE, "atividade"], as_dict=True, for_update=True
	)
	if p.status_pagamento == PAGO:
		frappe.throw(_("{0} já pagou: o valor não muda mais.").format(p.nome))
	if cint(p.removido):
		frappe.throw(_("{0} saiu da lista.").format(p.nome))
	precos = {c.nome: c.valor for c in categorias(p.atividade)}
	categoria = cstr(categoria).strip() or cstr(p.categoria)
	if categoria not in precos:
		frappe.throw(_("Categoria inválida para esta atividade."))
	justificativa = cstr(justificativa).strip()
	final = validar_ajuste(ajuste, precos[categoria], valor_reduzido, justificativa)
	valores = {
		"categoria": categoria,
		"ajuste": ajuste,
		"valor_categoria": arredondar(precos[categoria]),
		"valor_final": final,
		"justificativa_ajuste": justificativa[:1000] if ajuste != INTEGRAL else "",
	}
	if ajuste != cstr(p.ajuste or INTEGRAL) or final != arredondar(p.valor_final) or categoria != p.categoria:
		valores.update({"ajustado_por": frappe.session.user, "ajustado_em": now_datetime()})
	doc = frappe.get_doc(PARTICIPANTE, p.name)
	doc.update(valores)
	doc.save(ignore_permissions=True)  # acesso conferido em `exigir_gerir`
	if p.cobranca and frappe.db.get_value(COBRANCA, p.cobranca, "status") == COB_PENDENTE:
		if _valor_da_cobranca(p.cobranca) != final:
			# O link antigo cobra outro valor: deixa de valer, e o próximo clique gera outro.
			frappe.db.set_value(COBRANCA, p.cobranca, "status", COB_CANCELADA)
	resumo = recalcular(p.atividade)
	linha = frappe.db.get_value(
		PARTICIPANTE,
		p.name,
		["categoria", "ajuste", "valor_categoria", "valor_final", "status_pagamento"],
		as_dict=True,
	)
	return {"ok": True, "participante": linha, "resumo": resumo}


def mensagens_ligadas(fin: frappe._dict | None) -> bool:
	"""Recebendo, com a abertura ligada na atividade e para todas (o reenvio segue a abertura)."""
	from gris.api.atividades.mensagens import ABERTURA, configuracoes, ligada, ligada_na_atividade

	if not fin or fin.status != RECEBENDO or not ligada_na_atividade(fin, ABERTURA):
		return False
	return ligada(configuracoes(), ABERTURA)


def _mensagens_da_aba(fin: frappe._dict) -> list[dict]:
	"""As mensagens do cartão da aba: se estão ligadas para todas (senão o switch trava) e
	quando saem nesta atividade."""
	from gris.api.atividades.mensagens import (
		CAMPO_DA_ATIVIDADE,
		configuracoes,
		ligada,
		textos_de_exemplo,
	)

	config = configuracoes()
	exemplos = textos_de_exemplo(fin.name, config)
	inicio, limite = quando(fin.inicio_pagamento), quando(fin.limite_vendas)
	textos = {
		"abertura": (
			"Abertura do pagamento",
			f"Sai quando o pagamento abre{f' ({inicio})' if inicio else ''}, uma por família, com o link",
			"responsáveis e adultos",
		),
		"inclusao": (
			"Participante incluído depois",
			"Sai quando alguém é incluído à mão com o pagamento já aberto",
			"quem paga por ele",
		),
		"encerramento": (
			"Encerramento",
			f"Sai quando a data-limite passa{f' ({limite})' if limite else ''}, com o total arrecadado",
			"grupo do financeiro",
		),
	}
	return [
		{
			"tipo": tipo,
			"campo": campo,
			"titulo": textos[tipo][0],
			"quando": textos[tipo][1],
			"para": textos[tipo][2],
			"global": ligada(config, tipo),
			"texto": exemplos[tipo],
		}
		for tipo, campo in CAMPO_DA_ATIVIDADE.items()
	]


def situacao_para_preparacao(atividade: str) -> dict:
	"""Item "Pagamentos" do cartão Preparação."""
	fin = frappe.db.get_value(
		DOCTYPE, atividade, ["status", "inicio_pagamento", "limite_vendas"], as_dict=True
	)
	if not fin or fin.status == RASCUNHO:
		return {"estado": "pendente", "texto": "Cobrança ainda não configurada"}
	if fin.status == AGENDADO:
		return {"estado": "parcial", "texto": f"Agendada: abre {quando(fin.inicio_pagamento)}"}
	contagem = frappe.db.sql(
		"""
		SELECT
			SUM(CASE WHEN status_pagamento = %(pago)s THEN 1 ELSE 0 END) AS pagos,
			SUM(CASE WHEN status_pagamento IN (%(pago)s, %(aguardando)s) THEN 1 ELSE 0 END) AS cobraveis
		FROM `tabParticipante da Atividade`
		WHERE atividade = %(atividade)s AND (removido = 0 OR status_pagamento = %(pago)s)
		""",
		{"pago": PAGO, "aguardando": AGUARDANDO, "atividade": atividade},
		as_dict=True,
	)[0]
	pagos, cobraveis = cint(contagem.pagos), cint(contagem.cobraveis)
	if fin.status == RECEBENDO:
		return {"estado": "ok", "texto": f"Recebendo · {pagos} de {cobraveis} pagos"}
	return {"estado": "ok", "texto": f"{fin.status} · {pagos} de {cobraveis} pagos"}


def status_por_atividade(nomes: list[str]) -> dict[str, str]:
	"""Status da cobrança de várias atividades, numa consulta (lista de atividades)."""
	if not nomes:
		return {}
	return dict(
		frappe.get_all(
			DOCTYPE, filters={"atividade": ["in", nomes]}, fields=["atividade", "status"], as_list=True
		)
	)
