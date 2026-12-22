# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Cobrança da contribuição mensal por link de pagamento InfinitePay.

O ciclo completo mora aqui:

1. Uma `Cobranca Infinitepay` com `finalidade = "Contribuição Mensal"` é emitida
   para as competências em aberto de um contribuinte — pelo gestor, na tela do
   contribuinte, ou pelo job mensal de `cobranca_contribuicao_automatica`. Quais
   meses estão em aberto e por quanto é o que a apuração mês a mês
   (`gris.api.financeiro.pagamentos_contribuicao`, lida do `Pagamento
   Contribuicao Mensal`) mostra na tela: cobra-se exatamente o que o gestor vê
   ali, nem um mês a mais. O `after_insert` da cobrança busca o link na
   InfinitePay, e a cobrança pendente anterior do mesmo associado passa a
   "Substituída".
2. O link vai para o responsável pelo WhatsApp, no telefone de cobrança do
   associado.
3. Quando a InfinitePay confirma o pagamento — pelo webhook ou pela sincronização
   manual — `on_cobranca_atualizada` lança no extrato o crédito que quita as
   competências cobradas, mês a mês.
4. Quando o fechamento mensal da InfinitePay é importado, a mesma venda chega de
   novo como transação de Sistema. `conciliar_baixas_de_cobranca` casa as duas e
   deixa só a baixa contando nos totais. Roda ao fim de cada importação e uma vez
   por dia, para a baixa que chega depois da venda importada.

A baixa é um lançamento em `Transacao Extrato Geral` porque é dali que a apuração
lê: marcar o pagamento em qualquer outro lugar não mudaria a situação do mês na
tela. O lançamento nasce com a data real do pagamento em `data_transacao` (o caixa
não é distorcido) e declara em `competencias_contribuicao` quanto quitou de cada
mês — o que também marca como pagos os `Pagamento Contribuicao Mensal`.
"""

from __future__ import annotations

import datetime
import re

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	cint,
	convert_utc_to_system_timezone,
	get_datetime,
	getdate,
	now_datetime,
)

from gris.api.financeiro.contribuicao_token import url_publica
from gris.api.financeiro.contribuicoes import (
	CATEGORIA_CONTRIBUICAO,
	MESES_MAXIMO,
	ROLE_GESTOR,
	calcular_vencimento,
	chave_mes,
	get_parametros,
	normalizar_meses,
)
from gris.api.financeiro.pagamentos_contribuicao import (
	STATUS_ATRASADO,
	apurar_associados,
	competencias_pendentes,
	competencias_quitadas,
)

# Valor de `finalidade` que liga a cobrança ao fluxo da contribuição mensal.
FINALIDADE_CONTRIBUICAO = "Contribuição Mensal"
# Finalidades cujo pagamento lança um crédito `COBIP-…` no extrato, conciliado com a venda importada.
FINALIDADES_COM_BAIXA = (FINALIDADE_CONTRIBUICAO, "Atividade")

# Situações da `Cobranca Infinitepay` que este fluxo lê ou escreve.
STATUS_COBRANCA_PENDENTE = "Pendente"
STATUS_COBRANCA_PAGA = "Pago"
STATUS_COBRANCA_SUBSTITUIDA = "Substituída"
STATUS_COBRANCA_CANCELADA = "Cancelada"

# Quem emitiu a cobrança.
ORIGEM_MANUAL = "Manual"
ORIGEM_AUTOMATICA = "Automática"

# Método registrado no extrato quando a InfinitePay não informa como foi pago.
METODO_LANCAMENTO = "Cartão"

# `capture_method` da InfinitePay → `metodo` do extrato.
METODO_POR_CAPTURA = {"pix": "Pix", "credit_card": "Cartão"}

# Carteira e instituição onde o dinheiro do link cai. A baixa só as preenche se
# existirem no site: o saldo da carteira é recalculado a cada lançamento.
CARTEIRA_INFINITEPAY = "Infinitepay"
INSTITUICAO_INFINITEPAY = "Infinitepay"

# Prefixo do `id` (que dá nome ao documento) da transação de baixa. Deixa o
# lançamento rastreável até a cobrança que o originou e, como `id` é único,
# funciona como trava contra baixa duplicada mesmo se o vínculo se perder.
PREFIXO_ID_TRANSACAO = "COBIP-"

# Janela apurada usada quando quem chama não informa a dele. A tela sempre passa
# a sua (o período apurado que está na cara do gestor); é o MCP e a cobrança
# automática que caem neste padrão.
MESES_COBRANCA = 12

# Conciliação com o fechamento importado. A importação grava o valor líquido da
# venda, então o cartão chega menor que a baixa pela taxa da InfinitePay; o PIX
# chega igual. A janela de dias cobre a diferença entre a data do webhook e a
# data da venda no relatório.
TAXA_MAXIMA_CONCILIACAO = 0.06
JANELA_DIAS_CONCILIACAO = 3
# Baixas mais antigas que isso já passaram por um fechamento; não vale varrê-las.
DIAS_BUSCA_CONCILIACAO = 120

PADRAO_COMPETENCIA = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _assert_gestor() -> None:
	if ROLE_GESTOR not in frappe.get_roles():
		frappe.throw(
			_("Requer acesso Gestor Contribuição Mensal para cobrar contribuições."),
			frappe.PermissionError,
		)


def _normalizar_competencias(competencias) -> list[str]:
	"""Aceita lista ou CSV e devolve competências AAAA-MM válidas, sem repetição."""
	if isinstance(competencias, str):
		bruto = competencias.split(",")
	elif isinstance(competencias, list | tuple):
		bruto = list(competencias)
	else:
		bruto = []

	vistas: list[str] = []
	for item in bruto:
		ym = str(item or "").strip()
		if not ym:
			continue
		if not PADRAO_COMPETENCIA.match(ym):
			frappe.throw(_("Competência inválida: {0}. Use o formato AAAA-MM.").format(ym))
		if ym not in vistas:
			vistas.append(ym)
	return sorted(vistas)


def _primeiro_dia(ym: str) -> datetime.date:
	ano, mes = ym.split("-")
	return datetime.date(int(ano), int(mes), 1)


def _rotulo(ym: str) -> str:
	return _primeiro_dia(ym).strftime("%m/%Y")


def _meses_ate(ym: str, hoje: datetime.date) -> int:
	"""Janela de apuração que ainda enxerga a competência `ym`."""
	inicio = _primeiro_dia(ym)
	meses = (hoje.year - inicio.year) * 12 + (hoje.month - inicio.month) + 1
	return normalizar_meses(max(1, min(meses, MESES_MAXIMO)))


def get_situacao_para_cobranca(
	associado: str,
	meses=MESES_COBRANCA,
	incluir_mes_seguinte: bool = False,
	hoje: datetime.date | None = None,
) -> dict:
	"""Apuração de um contribuinte com as competências que podem ser cobradas.

	`meses` é a janela apurada: cobra-se dentro do mesmo período que a tela está
	mostrando, não de uma janela própria da cobrança. `incluir_mes_seguinte` põe na
	janela o mês seguinte já gerado, como a tela e o link da família mostram.
	"""
	apuracoes = apurar_associados(
		[associado], normalizar_meses(meses), hoje, incluir_mes_seguinte=incluir_mes_seguinte
	)
	if not apuracoes:
		frappe.throw(
			_("Associado não encontrado entre os contribuintes da contribuição mensal."),
			frappe.DoesNotExistError,
		)
	apuracao = apuracoes[0]
	return {
		"associado": apuracao,
		"pendentes": competencias_pendentes(apuracao),
		"cobrancas": listar_cobrancas(associado),
	}


def listar_cobrancas(associado: str, limite: int = 10) -> list[dict]:
	"""Cobranças de contribuição já emitidas para o associado, da mais recente."""
	return frappe.get_all(
		"Cobranca Infinitepay",
		filters={"associado": associado, "finalidade": FINALIDADE_CONTRIBUICAO},
		fields=[
			"name",
			"status",
			"link_pagamento",
			"competencias",
			"transacao_extrato",
			"origem",
			"ultimo_envio_whatsapp",
			"resultado_ultimo_envio",
			"creation",
		],
		order_by="creation desc",
		limit_page_length=limite,
	)


def _dados_do_associado(associado: str) -> dict:
	dados = frappe.db.get_value(
		"Associado",
		associado,
		["name", "nome_completo", "email_cobranca", "telefone_cobranca", "email", "telefone"],
		as_dict=True,
	)
	if not dados:
		frappe.throw(_("Associado {0} não encontrado.").format(associado), frappe.DoesNotExistError)
	return dados


def _so_digitos(valor: str | None) -> str:
	return re.sub(r"\D", "", valor or "")


def _mesmo_telefone(um: str | None, outro: str | None) -> bool:
	"""Compara telefones pelo final.

	O cadastro do associado normaliza o telefone de cobrança (ganha DDI), o do
	responsável nem sempre; comparar os oito últimos dígitos casa os dois sem
	depender de quem gravou com 55, com DDD ou com máscara.
	"""
	digitos_um, digitos_outro = _so_digitos(um), _so_digitos(outro)
	if len(digitos_um) < 8 or len(digitos_outro) < 8:
		return False
	return digitos_um[-8:] == digitos_outro[-8:]


def get_responsaveis_vinculados(associado: str) -> list[dict]:
	"""Responsáveis ligados ao contribuinte, com o contato de cada um.

	A ligação oficial é o `Responsavel Vinculo`, criado pelo portal de registro.
	Cadastros antigos, importados antes dele, não têm vínculo — só os campos de
	responsável no próprio `Associado`. Sem esse fallback a tela diria "nenhum
	responsável vinculado" para famílias que têm responsável, sim.

	A leitura não passa pela permissão do `Responsavel` de propósito: quem pode
	cobrar não necessariamente administra associados, e sem isso a tela do gestor
	esconderia justamente a informação que ela existe para mostrar. Quem chama já
	está limitado — a página só monta este bloco para o Gestor Contribuição
	Mensal, e a emissão passa por `_assert_gestor` ou roda no job. O que sai daqui
	é o contato que a cobrança já carrega.
	"""
	vinculos = frappe.get_all(
		"Responsavel Vinculo",
		filters={"beneficiario_associado": associado},
		fields=["responsavel", "primeiro_responsavel"],
	)
	nomes = [v.responsavel for v in vinculos if v.responsavel]
	if nomes:
		primeiros = {v.responsavel for v in vinculos if v.primeiro_responsavel}
		cadastros = frappe.get_all(
			"Responsavel",
			filters={"name": ["in", nomes]},
			fields=["name", "nome_completo", "email", "celular"],
			limit_page_length=0,
		)
		responsaveis = [
			{
				"nome": cadastro.nome_completo or cadastro.name,
				"email": (cadastro.email or "").strip(),
				"telefone": (cadastro.celular or "").strip(),
				"primeiro": cadastro.name in primeiros,
				"origem": "vinculo",
			}
			for cadastro in cadastros
		]
		# O primeiro responsável encabeça a lista: é o contato de referência da família.
		return sorted(responsaveis, key=lambda r: (not r["primeiro"], r["nome"].lower()))

	cadastro = (
		frappe.db.get_value(
			"Associado",
			associado,
			[
				"nome_responsavel_1",
				"email_responsavel_1",
				"telefone_responsavel_1",
				"nome_responsavel_2",
				"email_responsavel_2",
				"telefone_responsavel_2",
			],
			as_dict=True,
		)
		or frappe._dict()
	)
	return [
		{
			"nome": (cadastro.get(f"nome_responsavel_{i}") or "").strip(),
			"email": (cadastro.get(f"email_responsavel_{i}") or "").strip(),
			"telefone": (cadastro.get(f"telefone_responsavel_{i}") or "").strip(),
			"primeiro": i == 1,
			"origem": "cadastro",
		}
		for i in (1, 2)
		if (cadastro.get(f"nome_responsavel_{i}") or "").strip()
	]


def get_destino_da_cobranca(associado: str) -> dict:
	"""Responsáveis vinculados ao contribuinte e para quem a cobrança vai.

	A cobrança nasce com o contato de cobrança do associado (`email_cobranca` e
	`telefone_cobranca`, com o contato pessoal como reserva): é esse par que vai
	para a InfinitePay e para o WhatsApp. Quando ele bate com o de um responsável
	vinculado, é o nome dele que a tela mostra como destinatário — é quem de fato
	recebe o link. Sem bater com nenhum, o destinatário é o próprio contato do
	associado, que é o nome que a cobrança carrega na InfinitePay.
	"""
	dados = _dados_do_associado(associado)
	email = (dados.get("email_cobranca") or dados.get("email") or "").strip()
	telefone = (dados.get("telefone_cobranca") or dados.get("telefone") or "").strip()

	responsaveis = get_responsaveis_vinculados(associado)
	for responsavel in responsaveis:
		responsavel["recebe"] = bool(
			(email and responsavel["email"].casefold() == email.casefold())
			or (telefone and _mesmo_telefone(responsavel["telefone"], telefone))
		)

	recebedor = next((r for r in responsaveis if r["recebe"]), None)
	return {
		"responsaveis": responsaveis,
		"destinatario": {
			"nome": recebedor["nome"] if recebedor else (dados.get("nome_completo") or associado),
			"email": email,
			"telefone": telefone,
			# Diz à tela se o link vai para um responsável identificado ou para o
			# contato avulso gravado no associado — o gestor precisa saber a diferença.
			"e_responsavel": bool(recebedor),
		},
	}


def montar_cobranca(associado: str, competencias, meses=MESES_COBRANCA) -> dict:
	"""Cria, a pedido do gestor, a `Cobranca Infinitepay` das competências e devolve o link."""
	_assert_gestor()
	return emitir_cobranca(associado, competencias, meses, origem=ORIGEM_MANUAL)


def emitir_cobranca(
	associado: str,
	competencias,
	meses=MESES_COBRANCA,
	*,
	origem: str = ORIGEM_MANUAL,
	pendentes: list[dict] | None = None,
	hoje: datetime.date | None = None,
	herdar_de: str | None = None,
) -> dict:
	"""Cria a `Cobranca Infinitepay` das competências pedidas e devolve o link.

	Não checa papel: quem chama é o endpoint do gestor (`montar_cobranca`) ou o
	job da cobrança automática, que roda sem sessão de usuário.

	As competências são conferidas contra a apuração no momento da emissão: só
	entra na cobrança o mês que continua em aberto e pelo valor que ainda falta.
	Cobrar um mês já quitado só geraria crédito e confundiria quem paga. O job
	passa `pendentes` já apurados em lote para não apurar um associado por vez.

	A cobrança pendente anterior do associado vira "Substituída" depois que a nova
	ganha link: o responsável fica com um só link valendo, e o portal mostra só
	esse. Se o link antigo for pago mesmo assim, o webhook aceita o pagamento.

	`herdar_de` é a cobrança que esta reemite com outro valor (a página pública
	emite um link novo quando o valor do dia mudou): origem, mês de emissão,
	último envio, lembretes e o lembrete do vencimento são copiados dela, para o job não reenviar a
	mensagem do mês nem reiniciar os lembretes.
	"""
	hoje = hoje or getdate()
	pedidas = _normalizar_competencias(competencias)
	if not pedidas:
		frappe.throw(_("Selecione ao menos uma competência para cobrar."))

	if pendentes is None:
		# O gestor pode cobrar o mês seguinte que a tela já mostra.
		pendentes = get_situacao_para_cobranca(associado, meses, incluir_mes_seguinte=True, hoje=hoje)[
			"pendentes"
		]
	pendentes_por_ym = {p["ym"]: p for p in pendentes}

	fora = [ym for ym in pedidas if ym not in pendentes_por_ym]
	if fora:
		frappe.throw(
			_("Estas competências não estão em aberto para o associado: {0}.").format(
				", ".join(_rotulo(ym) for ym in fora)
			)
		)

	dados = _dados_do_associado(associado)
	nome = dados.get("nome_completo") or associado
	# Mesmo destino que a tela do contribuinte mostra: o que o gestor lê ali é
	# para onde o link vai, sem uma segunda regra escondida aqui.
	destino = get_destino_da_cobranca(associado)["destinatario"]

	itens = [
		{
			"descricao": _("Contribuição mensal {0} — {1}").format(_rotulo(ym), nome),
			"quantidade": 1,
			"preco": pendentes_por_ym[ym]["valor"],
			"competencia": _primeiro_dia(ym),
			"em_atraso": 1 if pendentes_por_ym[ym].get("status") == STATUS_ATRASADO else 0,
		}
		for ym in pedidas
	]

	anteriores = frappe.get_all(
		"Cobranca Infinitepay",
		filters={
			"associado": associado,
			"finalidade": FINALIDADE_CONTRIBUICAO,
			"status": STATUS_COBRANCA_PENDENTE,
		},
		pluck="name",
	)

	valores = {
		"origem": origem,
		"mes_emissao": hoje.replace(day=1),
		"ultimo_envio_whatsapp": None,
		"lembretes_enviados": 0,
		"lembrete_vencimento_enviado": 0,
	}
	if herdar_de:
		herdada = frappe.db.get_value(
			"Cobranca Infinitepay",
			herdar_de,
			[
				"origem",
				"mes_emissao",
				"ultimo_envio_whatsapp",
				"lembretes_enviados",
				"lembrete_vencimento_enviado",
			],
			as_dict=True,
		)
		if herdada:
			valores.update({chave: herdada[chave] for chave in valores})

	cobranca = frappe.get_doc(
		{
			"doctype": "Cobranca Infinitepay",
			"order_nsu": _proximo_order_nsu(associado),
			"status": STATUS_COBRANCA_PENDENTE,
			"finalidade": FINALIDADE_CONTRIBUICAO,
			"associado": associado,
			"competencias": ",".join(pedidas),
			**valores,
			"customer_name": nome,
			"customer_email": destino["email"],
			"customer_phone": destino["telefone"],
			# Ao voltar da InfinitePay o responsável cai na página do GRIS.
			"redirect_url": url_publica(associado),
			"itens": itens,
		}
	)
	# O gestor já passou por `_assert_gestor`; o job roda como Administrator. A
	# permissão de criação do DocType não acrescenta nada aos dois caminhos.
	cobranca.insert(ignore_permissions=True)
	cobranca.reload()

	if cobranca.link_pagamento:
		for nome_anterior in anteriores:
			frappe.db.set_value("Cobranca Infinitepay", nome_anterior, "status", STATUS_COBRANCA_SUBSTITUIDA)

	return {
		"name": cobranca.name,
		"link_pagamento": cobranca.link_pagamento or "",
		"competencias": pedidas,
		"valor_total": round(sum(item["preco"] for item in itens), 2),
		"telefone": cobranca.customer_phone or "",
		"substituidas": anteriores if cobranca.link_pagamento else [],
	}


def cancelar_cobranca(name: str) -> dict:
	"""Cancela uma cobrança de contribuição pendente e devolve o que mudou.

	Serve ao gestor que desistiu de cobrar aquele link — os meses foram pagos por
	outro meio, ou a cobrança saiu errada. Só a cobrança pendente pode ser
	cancelada: a paga já tem baixa no extrato e a substituída já saiu de cena.

	Não checa papel: quem chama é a ferramenta do MCP, que já exige o gestor. Como
	na "Substituída", se o link for pago mesmo assim o webhook aceita o pagamento:
	o dinheiro entrou e a baixa precisa existir.
	"""
	cobranca = frappe.db.get_value(
		"Cobranca Infinitepay", name, ["name", "status", "finalidade"], as_dict=True
	)
	if not cobranca or cobranca.finalidade != FINALIDADE_CONTRIBUICAO:
		frappe.throw(
			_("Nenhuma cobrança de contribuição com o nome {0}.").format(name), frappe.DoesNotExistError
		)
	if cobranca.status != STATUS_COBRANCA_PENDENTE:
		frappe.throw(
			_("A cobrança {0} está {1} e só a pendente pode ser cancelada.").format(name, cobranca.status),
			frappe.ValidationError,
		)

	frappe.db.set_value("Cobranca Infinitepay", name, "status", STATUS_COBRANCA_CANCELADA)
	return {"name": name, "status_anterior": cobranca.status, "status": STATUS_COBRANCA_CANCELADA}


def _itens_da_cobranca(nome: str) -> dict[str, float]:
	"""Valor de cada competência que a cobrança cobra, por AAAA-MM."""
	itens = frappe.get_all(
		"Item Cobranca Infinitepay",
		filters={"parent": nome, "parenttype": "Cobranca Infinitepay"},
		fields=["competencia", "quantidade", "preco"],
	)
	return {
		chave_mes(getdate(item.competencia)): round(float(item.quantidade or 0) * float(item.preco or 0), 2)
		for item in itens
		if item.competencia
	}


def cobranca_vigente(associado: str, hoje: datetime.date | None = None, competencias=None) -> dict | None:
	"""Link da InfinitePay que vale agora para o que o associado tem em aberto.

	Se a cobrança pendente tem as mesmas competências e os mesmos valores do que
	está em aberto hoje, devolve o link dela. Senão emite uma nova (o valor subiu
	com o atraso, ou um mês entrou ou saiu) e a anterior vira "Substituída". Sem
	nada em aberto, devolve `None`. Não checa papel: quem chama é a página pública,
	que só chega aqui com um código válido.

	`competencias` restringe a cobrança aos meses que o responsável escolheu pagar;
	sem ela vale tudo o que está em aberto. Mês que não está em aberto é recusado.
	"""
	# Mesma janela da página pública: o mês seguinte que ela mostra pode ser pago.
	pendentes = get_situacao_para_cobranca(associado, incluir_mes_seguinte=True, hoje=hoje)["pendentes"]
	if not pendentes:
		return None
	escolhidas = _normalizar_competencias(competencias)
	if escolhidas:
		fora = [ym for ym in escolhidas if ym not in {p["ym"] for p in pendentes}]
		if fora:
			frappe.throw(
				_("Estas competências não estão em aberto para o associado: {0}.").format(
					", ".join(_rotulo(ym) for ym in fora)
				),
				frappe.ValidationError,
			)
		pendentes = [p for p in pendentes if p["ym"] in escolhidas]
	em_aberto = {p["ym"]: round(float(p["valor"]), 2) for p in pendentes}

	anteriores = frappe.get_all(
		"Cobranca Infinitepay",
		filters={
			"associado": associado,
			"finalidade": FINALIDADE_CONTRIBUICAO,
			"status": STATUS_COBRANCA_PENDENTE,
			"link_pagamento": ["is", "set"],
		},
		fields=["name", "link_pagamento", "competencias"],
		order_by="creation desc",
		limit_page_length=1,
	)
	anterior = anteriores[0] if anteriores else None
	if anterior and _itens_da_cobranca(anterior.name) == em_aberto:
		return {"name": anterior.name, "link_pagamento": anterior.link_pagamento, "reaproveitada": True}

	nova = emitir_cobranca(
		associado,
		sorted(em_aberto),
		pendentes=pendentes,
		hoje=hoje,
		herdar_de=anterior.name if anterior else None,
	)
	if not nova["link_pagamento"]:
		return None
	return {"name": nova["name"], "link_pagamento": nova["link_pagamento"], "reaproveitada": False}


def _proximo_order_nsu(associado: str) -> str:
	"""Identificador único da cobrança, legível no painel da InfinitePay."""
	carimbo = now_datetime().strftime("%Y%m%d%H%M%S")
	# O sufixo evita colisão quando a página pública reemite no mesmo segundo.
	return f"CM-{associado}-{carimbo}-{frappe.generate_hash(length=4)}"


# Tipos de mensagem da cobrança. Todas levam o link do GRIS, nunca o da InfinitePay:
# o link do GRIS é fixo, e é a página dele que entrega o link de pagamento com o
# valor do dia.
MENSAGEM_MES = "mes"
MENSAGEM_VENCIMENTO = "vencimento"
MENSAGEM_ATRASO = "atraso"
MENSAGEM_SEMANAL = "semanal"
MENSAGEM_CONFIRMACAO = "confirmacao"


def _moeda(valor: float) -> str:
	"""Valor em reais no formato brasileiro, qualquer que seja o idioma do site."""
	texto = f"{float(valor or 0):,.2f}"
	return "R$ " + texto.replace(",", "#").replace(".", ",").replace("#", ".")


def _data_br(data: datetime.date) -> str:
	return data.strftime("%d/%m/%Y")


def contexto_da_mensagem(associado: str, hoje: datetime.date | None = None, pendentes=None) -> dict:
	"""O que a mensagem diz sobre o que está em aberto, lido da apuração de hoje."""
	hoje = hoje or getdate()
	if pendentes is None:
		pendentes = get_situacao_para_cobranca(associado)["pendentes"]
	parametros = get_parametros()
	# Meses que já venceram (o valor deles já está sem desconto) e meses ainda no
	# prazo — só estes têm o desconto de quem paga até o vencimento.
	anteriores = [p for p in pendentes if p["status"] == STATUS_ATRASADO]
	return {
		"total": round(sum(p["valor"] for p in pendentes), 2),
		"meses_anteriores": [p["ym"] for p in anteriores],
		"total_anteriores": round(sum(p["valor"] for p in anteriores), 2),
		"meses_no_prazo": len(pendentes) - len(anteriores),
		"vencimento": calcular_vencimento(hoje.replace(day=1), parametros.dia_vencimento),
		"acrescimo": parametros.acrescimo_atraso,
	}


def _juntar(itens: list[str]) -> str:
	"""'a', 'a e b', 'a, b e c'."""
	if len(itens) <= 1:
		return "".join(itens)
	return ", ".join(itens[:-1]) + " e " + itens[-1]


def montar_mensagem(
	cobranca: dict,
	nome_associado: str,
	*,
	tipo: str = MENSAGEM_MES,
	contexto: dict | None = None,
) -> str:
	"""Texto enviado ao responsável, com o link do GRIS.

	`cobranca` traz `competencias`, `valor_total` e `link_pagina`. Sem `contexto`
	a mensagem usa o que a própria cobrança cobra; com ele, o que está em aberto
	hoje (valor do dia, meses anteriores, data real do vencimento).

	A diferença entre o valor no prazo e depois dele é apresentada como desconto
	para quem paga até o vencimento — as mensagens não falam em atraso. O link vai
	sozinho na linha, sem pontuação colada, para o WhatsApp reconhecê-lo inteiro.
	"""
	contexto = contexto or {}
	link = cobranca["link_pagina"]
	total = float(contexto.get("total", cobranca["valor_total"]) or 0)
	valor = _moeda(total)
	rotulos = ", ".join(_rotulo(ym) for ym in cobranca["competencias"])
	# Desconto só existe para os meses que ainda estão no prazo.
	desconto = float(contexto.get("acrescimo") or 0) * int(contexto.get("meses_no_prazo") or 0)
	ignorar = "Se já tiver pago, pode ignorar esta mensagem."

	if tipo == MENSAGEM_CONFIRMACAO:
		return (
			f"Olá! Recebemos o pagamento da contribuição mensal de {nome_associado}. Obrigado!\n\n"
			f"Competência: {rotulos}\n"
			f"Valor: {_moeda(cobranca['valor_total'])}\n\n"
			f"Veja o mês a mês e o comprovante:\n{link}"
		)

	if tipo == MENSAGEM_VENCIMENTO:
		if desconto > 0:
			cabecalho = (
				f"Olá! A contribuição mensal de {nome_associado} vence hoje. "
				f"Pagando hoje, você ainda tem {_moeda(desconto)} de desconto.\n\n"
				f"Valor com desconto: {valor}"
			)
		else:
			cabecalho = f"Olá! A contribuição mensal de {nome_associado} vence hoje.\n\nValor: {valor}"
		return f"{cabecalho}\n\nPague pelo link:\n{link}\n\n{ignorar}"

	if tipo == MENSAGEM_ATRASO:
		return (
			f"Olá! A contribuição mensal de {nome_associado} venceu ontem e segue em aberto.\n\n"
			f"Valor: {valor}\n\n"
			f"Pague pelo link:\n{link}\n\n{ignorar}"
		)

	if tipo == MENSAGEM_SEMANAL:
		return (
			f"Olá! Lembrete: a contribuição mensal de {nome_associado} segue em aberto.\n\n"
			f"Valor: {valor}\n\n"
			f"Pague pelo link:\n{link}\n\n{ignorar}"
		)

	vencimento = contexto.get("vencimento")
	linhas = [f"Olá! A contribuição mensal de {nome_associado} está disponível.", ""]
	if vencimento and desconto > 0:
		linhas.append(f"Pagando até {_data_br(vencimento)}: {valor} (desconto de {_moeda(desconto)})")
		linhas.append(f"Depois do vencimento: {_moeda(total + desconto)}")
	elif vencimento and int(contexto.get("meses_no_prazo") or 0):
		linhas.append(f"Vencimento: {_data_br(vencimento)}")
		linhas.append(f"Valor: {valor}")
	else:
		linhas.append(f"Valor em aberto: {valor}")

	anteriores = contexto.get("meses_anteriores") or []
	if anteriores:
		descricao = "mês anterior em aberto" if len(anteriores) == 1 else "meses anteriores em aberto"
		meses = _juntar([_rotulo(ym) for ym in anteriores])
		soma = _moeda(contexto.get("total_anteriores") or 0)
		linhas += ["", f"O valor inclui {len(anteriores)} {descricao} ({meses}), somando {soma}."]

	linhas += [
		"",
		"Pague e acompanhe o mês a mês pelo link:",
		link,
		"",
		f"O pagamento é confirmado automaticamente. {ignorar}",
	]
	return "\n".join(linhas)


@frappe.whitelist()
def get_cobranca_do_associado(associado: str, meses: str | int = MESES_COBRANCA):
	"""Competências em aberto e cobranças já emitidas, para montar a tela."""
	_assert_gestor()
	if not associado:
		frappe.throw(_("Parâmetro 'associado' é obrigatório."), frappe.ValidationError)
	# O gestor copia e confere o link do GRIS; o da InfinitePay só circula pela página.
	return {
		"success": True,
		**get_situacao_para_cobranca(associado, meses, incluir_mes_seguinte=True),
		"link_familia": url_publica(associado),
	}


@frappe.whitelist()
def gerar_cobranca(
	associado: str,
	competencias: str | list | None = None,
	enviar_whatsapp: str | int | bool = 1,
	meses: str | int = MESES_COBRANCA,
):
	"""Gera o link de pagamento das competências e, se pedido, manda no WhatsApp.

	O envio é a última etapa de propósito: se o WhatsApp falhar, a cobrança e o
	link continuam válidos e a tela mostra o link para envio manual.
	"""
	_assert_gestor()
	if not associado:
		frappe.throw(_("Parâmetro 'associado' é obrigatório."), frappe.ValidationError)

	cobranca = montar_cobranca(associado, competencias, meses)

	if not cobranca["link_pagamento"]:
		frappe.throw(
			_("A InfinitePay não devolveu o link de pagamento. Verifique a cobrança {0}.").format(
				cobranca["name"]
			)
		)

	resultado = {"success": True, "cobranca": cobranca, "whatsapp": None}
	if frappe.utils.cint(enviar_whatsapp):
		resultado["whatsapp"] = enviar_cobranca(cobranca["name"], manual=True)
	return resultado


@frappe.whitelist()
def enviar_cobranca_whatsapp(name: str):
	"""Reenvia pelo WhatsApp o link de uma cobrança já emitida."""
	_assert_gestor()
	return {"success": True, "whatsapp": enviar_cobranca(name, manual=True)}


def _dados_da_cobranca(cobranca) -> dict:
	"""Resumo da cobrança no formato que as mensagens usam."""
	return {
		"name": cobranca.name,
		"link_pagamento": cobranca.link_pagamento,
		"link_pagina": url_publica(cobranca.associado),
		"competencias": _normalizar_competencias(cobranca.competencias),
		"valor_total": round(
			sum(float(item.quantidade or 0) * float(item.preco or 0) for item in cobranca.itens), 2
		),
		"telefone": cobranca.customer_phone or "",
	}


def enviar_cobranca(
	name: str,
	*,
	lembrete: bool = False,
	tipo: str | None = None,
	hoje: datetime.date | None = None,
	manual: bool = False,
) -> dict:
	"""Põe na fila do WhatsApp o link do GRIS de uma cobrança e registra o resultado.

	Serve ao gestor (envio e reenvio, ``manual=True``: passa na frente na fila) e ao job
	(envio do mês e lembretes). O carimbo `ultimo_envio_whatsapp` é gravado quando a mensagem
	entra na fila — é por ele que o job sabe quem ainda precisa receber. Se ela não sair
	(`retorno_whatsapp_cobranca`), o carimbo da mensagem do mês é desfeito e o job tenta de
	novo. `tipo` escolhe o texto (mês, vencimento, atraso, semanal); sem ele, `lembrete` pede
	o semanal e o padrão é a mensagem do mês.
	"""
	cobranca = frappe.get_doc("Cobranca Infinitepay", name)
	if cobranca.finalidade != FINALIDADE_CONTRIBUICAO:
		frappe.throw(_("A cobrança {0} não é de contribuição mensal.").format(name))
	if not cobranca.link_pagamento:
		frappe.throw(_("A cobrança {0} ainda não tem link de pagamento.").format(name))

	tipo = tipo or (MENSAGEM_SEMANAL if lembrete else MENSAGEM_MES)
	e_lembrete = tipo in (MENSAGEM_VENCIMENTO, MENSAGEM_ATRASO, MENSAGEM_SEMANAL)
	dados = _dados_da_cobranca(cobranca)
	nome = frappe.db.get_value("Associado", cobranca.associado, "nome_completo") or cobranca.associado
	mensagem = montar_mensagem(
		dados, nome, tipo=tipo, contexto=contexto_da_mensagem(cobranca.associado, hoje)
	)
	resultado = _enviar_whatsapp(
		dados, cobranca.associado, mensagem, manual=manual, retorno=True, aviso=_aviso(tipo, nome)
	)

	if resultado["enviado"]:
		valores: dict = {
			"ultimo_envio_whatsapp": now_datetime(),
			"resultado_ultimo_envio": _("Na fila do WhatsApp para {0}.").format(resultado.get("telefone")),
		}
		if e_lembrete:
			valores["resultado_ultimo_envio"] = _("Lembrete na fila do WhatsApp para {0}.").format(
				resultado.get("telefone")
			)
			if tipo == MENSAGEM_VENCIMENTO:
				valores["lembrete_vencimento_enviado"] = 1
			else:
				valores["lembretes_enviados"] = int(cobranca.lembretes_enviados or 0) + 1
	else:
		valores = {"resultado_ultimo_envio": _("Não enviado: {0}").format(resultado.get("motivo") or "")}
	frappe.db.set_value("Cobranca Infinitepay", name, valores)
	return resultado


# Com os tetos da fila (50 contatos novos por dia), as ~90 cobranças do dia 1 levam dois
# dias para sair; no aquecimento depois de uma reconexão, uns cinco.
VALIDADE_DA_COBRANCA_NA_FILA_DIAS = 10


def _aviso(tipo: str, nome_associado: str) -> dict:
	"""Título e resumo da central para cada mensagem da cobrança (sem valor: tela bloqueada)."""
	from gris.utils.notificacoes import primeiro_nome

	quem = primeiro_nome(nome_associado)
	if tipo == MENSAGEM_CONFIRMACAO:
		return {
			"tipo": "contribuicao.confirmacao",
			"titulo": "Pagamento recebido",
			"resumo": f"Recebemos a contribuição mensal de {quem}. Obrigado!",
			"rotulo_acao": "Ver comprovante",
		}
	titulo, resumo = {
		MENSAGEM_VENCIMENTO: ("A contribuição vence hoje", f"A contribuição mensal de {quem} vence hoje."),
		MENSAGEM_ATRASO: ("Contribuição em aberto", f"A contribuição mensal de {quem} venceu ontem."),
		MENSAGEM_SEMANAL: ("Lembrete da contribuição", f"A contribuição mensal de {quem} segue em aberto."),
	}.get(tipo, ("Contribuição disponível", f"A contribuição mensal de {quem} já pode ser paga."))
	return {"tipo": "contribuicao.cobranca", "titulo": titulo, "resumo": resumo, "rotulo_acao": "Pagar"}


def _enviar_whatsapp(
	cobranca: dict,
	associado: str,
	mensagem: str | None = None,
	*,
	manual: bool = False,
	retorno: bool = False,
	aviso: dict | None = None,
) -> dict:
	"""Põe o link na fila do WhatsApp e devolve o que aconteceu, sem derrubar a cobrança.

	``enqueue=False`` faz a integração desligada aparecer na hora, como resultado: quem
	clicou no botão vê o motivo, e o job registra na cobrança quem não recebeu. A mensagem em
	si sai pela fila, no ritmo que protege o número; o que acontecer depois chega por
	`retorno_whatsapp_cobranca`. A falha volta como resultado, não como exceção: a cobrança e
	o link continuam válidos e a tela oferece o envio manual.
	"""
	from gris.utils.notificacoes import caminho, notificar
	from gris.utils.notificacoes_usuarios import usuario_do_contato
	from gris.utils.whatsapp import PRIORIDADE_MANUAL
	from gris.utils.whatsapp_errors import (
		WhatsAppConfigurationError,
		WhatsAppNumberNotFoundError,
		WhatsAppRequestError,
	)

	dados = _dados_do_associado(associado)
	nome = dados.get("nome_completo") or associado
	telefone = cobranca.get("telefone") or dados.get("telefone_cobranca") or dados.get("telefone")

	if not telefone:
		return {
			"enviado": False,
			"motivo": _("O associado não tem telefone de cobrança cadastrado."),
		}

	fila: dict = {
		"prioridade": PRIORIDADE_MANUAL if manual else 0,
		"expira_em": add_days(now_datetime(), VALIDADE_DA_COBRANCA_NA_FILA_DIAS),
	}
	if retorno and cobranca.get("name"):
		fila.update(retorno="cobranca", referencia=("Cobranca Infinitepay", cobranca["name"]))
	aviso = aviso or _aviso(MENSAGEM_MES, nome)
	try:
		# A central é de quem recebe o link: o contato de cobrança (responsável ou o próprio
		# associado adulto), achado pelo e-mail de login ou pelo telefone de dono único.
		notificar(
			usuario_do_contato(dados.get("email_cobranca") or dados.get("email"), telefone),
			aviso["tipo"],
			titulo=aviso["titulo"],
			resumo=aviso["resumo"],
			link=caminho(cobranca.get("link_pagina")),
			rotulo_acao=aviso["rotulo_acao"],
			referencia=("Associado", associado),
			whatsapp={
				"numero": telefone,
				"mensagem": mensagem or montar_mensagem(cobranca, nome),
				"enqueue": False,
				"contexto": {
					"assunto": "Cobrança de contribuição mensal",
					"destinatario_tipo": "Responsável",
					"destinatario_nome": nome,
				},
				"fila": fila,
			},
		)
	except (
		WhatsAppConfigurationError,
		WhatsAppNumberNotFoundError,
		WhatsAppRequestError,
	) as erro:
		frappe.log_error(
			title="Falha ao enviar cobrança de contribuição no WhatsApp",
			message=f"cobranca={cobranca.get('name')} associado={associado}: {erro}",
		)
		return {"enviado": False, "motivo": str(erro)}

	return {"enviado": True, "na_fila": True, "telefone": telefone}


def retorno_whatsapp_cobranca(cobranca: str, resultado: dict) -> None:
	"""A fila do WhatsApp avisa se a mensagem da cobrança saiu.

	Se não saiu e ainda não houve lembrete, o carimbo `ultimo_envio_whatsapp` é desfeito: é
	ele que faz o job reenviar a mensagem do mês na próxima execução. Lembrete que não saiu
	não volta — o próximo da régua já vem.
	"""
	atual = frappe.db.get_value(
		"Cobranca Infinitepay",
		cobranca,
		["lembretes_enviados", "lembrete_vencimento_enviado"],
		as_dict=True,
	)
	if not atual:
		return
	numero = resultado.get("numero") or ""
	if resultado.get("enviado"):
		valores = {"resultado_ultimo_envio": _("Enviado para {0}.").format(numero)}
	else:
		valores = {"resultado_ultimo_envio": _("Não enviado: {0}").format(resultado.get("erro") or "")}
		if not cint(atual.lembretes_enviados) and not cint(atual.lembrete_vencimento_enviado):
			valores["ultimo_envio_whatsapp"] = None
	frappe.db.set_value("Cobranca Infinitepay", cobranca, valores, update_modified=False)


def on_cobranca_atualizada(doc, method=None):
	"""Dá baixa na contribuição quando a InfinitePay confirma o pagamento.

	Registrado em `doc_events` do `on_update` de `Cobranca Infinitepay`, o mesmo
	gancho por onde o módulo de festas escuta. Roda tanto no webhook quanto na
	sincronização manual, e é idempotente: a cobrança que já tem
	`transacao_extrato` não lança de novo.
	"""
	if doc.finalidade != FINALIDADE_CONTRIBUICAO or doc.status != STATUS_COBRANCA_PAGA:
		return
	if doc.transacao_extrato:
		return
	if not doc.associado:
		frappe.log_error(
			title="Cobrança de contribuição paga sem associado",
			message=f"cobranca={doc.name}: baixa não lançada porque o associado está vazio.",
		)
		return

	if lancar_baixa(doc):
		_enfileirar_confirmacao(doc.name)


def _enfileirar_confirmacao(nome: str) -> None:
	"""Agenda o WhatsApp de confirmação para depois do commit da baixa.

	O envio sai da transação do webhook: se o WhatsApp falhar, a baixa já está
	gravada e o webhook responde normalmente.
	"""
	try:
		frappe.enqueue(
			"gris.api.financeiro.cobranca_contribuicao.enviar_confirmacao",
			queue="default",
			enqueue_after_commit=True,
			cobranca=nome,
		)
	except Exception:
		frappe.log_error(
			title="Falha ao agendar a confirmação de pagamento da contribuição",
			message=f"cobranca={nome}\n{frappe.get_traceback()}",
		)


def enviar_confirmacao(cobranca: str) -> dict:
	"""Manda ao responsável a confirmação de pagamento, uma vez só.

	`comprovante_enviado_em` é o carimbo: só é gravado quando a mensagem sai, e com
	ele preenchido nada é reenviado. Pagamento por PIX direto ou baixa manual não
	passa por aqui — só quem pagou pelo link tem confirmação.
	"""
	doc = frappe.get_doc("Cobranca Infinitepay", cobranca)
	if doc.finalidade != FINALIDADE_CONTRIBUICAO or doc.status != STATUS_COBRANCA_PAGA:
		return {"enviado": False, "motivo": _("A cobrança não está paga.")}
	if doc.comprovante_enviado_em:
		return {"enviado": False, "motivo": _("A confirmação já foi enviada.")}

	nome = frappe.db.get_value("Associado", doc.associado, "nome_completo") or doc.associado
	dados = _dados_da_cobranca(doc)
	mensagem = montar_mensagem(dados, nome, tipo=MENSAGEM_CONFIRMACAO)
	resultado = _enviar_whatsapp(dados, doc.associado, mensagem, aviso=_aviso(MENSAGEM_CONFIRMACAO, nome))
	if resultado["enviado"]:
		frappe.db.set_value("Cobranca Infinitepay", doc.name, "comprovante_enviado_em", now_datetime())
	return resultado


def _valor_dos_itens(doc) -> float:
	return round(sum(float(i.quantidade or 0) * float(i.preco or 0) for i in doc.itens), 2)


def _competencias_da_baixa(doc, competencias: list[str], hoje: datetime.date) -> list[dict]:
	"""Quanto a baixa quita de cada mês, ou `[]` quando não dá para detalhar.

	Cada item da cobrança carrega o mês e o valor que quita. Cobranças emitidas
	antes de o item guardar o mês são pareadas pela ordem, que é a mesma das
	competências.

	Sem detalhar é o caminho seguro quando algum mês cobrado já consta como pago —
	o link antigo pago depois de o mês ter sido quitado por outro pagamento.
	Declarar o mês de novo tomaria o `Pagamento Contribuicao Mensal` de quem
	realmente o quitou; sem detalhamento, o crédito entra pela competência mais
	antiga e a apuração o trata como pagamento adiantado.

	O impedimento é só o mês já pago, não o mês sem registro gerado: a cobrança
	automática pode ter saído antes de o registro do mês existir, e é justamente o
	detalhamento que faz a baixa criá-lo já quitado.
	"""
	itens = list(doc.itens)
	por_ym: dict[str, dict] = {}
	if all(item.competencia for item in itens):
		for item in itens:
			ym = chave_mes(getdate(item.competencia))
			por_ym[ym] = {
				"ym": ym,
				"valor": round(float(item.quantidade or 0) * float(item.preco or 0), 2),
				"em_atraso": bool(item.em_atraso),
			}
	elif len(itens) == len(competencias):
		for ym, item in zip(competencias, itens, strict=True):
			por_ym[ym] = {
				"ym": ym,
				"valor": round(float(item.quantidade or 0) * float(item.preco or 0), 2),
				"em_atraso": False,
			}

	if sorted(por_ym) != competencias:
		return []

	# O link da família já cobra o mês seguinte gerado: a janela precisa enxergá-lo.
	apuracoes = apurar_associados(
		[doc.associado], _meses_ate(competencias[0], hoje), hoje, incluir_mes_seguinte=True
	)
	quitadas = competencias_quitadas(apuracoes[0]) if apuracoes else set()
	ja_quitadas = [ym for ym in competencias if ym in quitadas]
	if ja_quitadas:
		frappe.log_error(
			title="Cobrança de contribuição paga para mês já quitado",
			message=(
				f"cobranca={doc.name} associado={doc.associado}: "
				f"{', '.join(_rotulo(ym) for ym in ja_quitadas)} já constava(m) como pago(s). "
				"A baixa entrou como crédito, sem detalhar os meses."
			),
		)
		return []

	# O atraso vale pela situação do mês na hora do pagamento, não pelo que o item
	# guardou na emissão: o link do dia 1 pago depois do vencimento é pago em atraso.
	linhas_por_ym = {linha["ym"]: linha for linha in apuracoes[0].get("linhas", [])} if apuracoes else {}
	for ym in competencias:
		linha = linhas_por_ym.get(ym) or {}
		if linha.get("status") == STATUS_ATRASADO or linha.get("atrasou"):
			por_ym[ym]["em_atraso"] = True

	return [por_ym[ym] for ym in competencias]


def lancar_baixa(doc) -> str | None:
	"""Cria o crédito no extrato que quita as competências cobradas."""
	competencias = _normalizar_competencias(doc.competencias)
	if not competencias:
		frappe.log_error(
			title="Cobrança de contribuição paga sem competências",
			message=f"cobranca={doc.name}: baixa não lançada porque não há competência cobrada.",
		)
		return None

	id_transacao = f"{PREFIXO_ID_TRANSACAO}{doc.name}"
	existente = frappe.db.exists("Transacao Extrato Geral", id_transacao)
	if existente:
		# Baixa já lançada numa passagem anterior que não conseguiu gravar o
		# vínculo. Reaponta em vez de duplicar o crédito.
		frappe.db.set_value("Cobranca Infinitepay", doc.name, "transacao_extrato", id_transacao)
		return id_transacao

	hoje = getdate()
	# O que quita a contribuição é o valor cobrado. `paid_amount` (centavos) pode
	# ser maior — juros de parcelamento, que ficam com a InfinitePay — e só serve
	# de valor quando a cobrança não tem itens com preço.
	valor = _valor_dos_itens(doc) or round(float(doc.paid_amount or 0) / 100.0, 2)
	detalhes = _competencias_da_baixa(doc, competencias, hoje)

	nome_associado = frappe.db.get_value("Associado", doc.associado, "nome_completo") or doc.associado
	rotulos = ", ".join(_rotulo(ym) for ym in competencias)
	metodo = METODO_POR_CAPTURA.get((doc.capture_method or "").strip().lower(), METODO_LANCAMENTO)

	transacao = frappe.get_doc(
		{
			"doctype": "Transacao Extrato Geral",
			"id": id_transacao,
			"descricao": f"Contribuição mensal {rotulos} — {nome_associado}",
			"descricao_reduzida": CATEGORIA_CONTRIBUICAO,
			"debito_credito": "Crédito",
			"valor": valor,
			"valor_absoluto": valor,
			"data_transacao": hoje,
			"mes_competencia": _primeiro_dia(competencias[0]),
			"metodo": metodo,
			"categoria": CATEGORIA_CONTRIBUICAO,
			"beneficiario": doc.associado,
			"ordinaria_extraordinaria": "Ordinária",
			"transacao_revisada": 1,
			"competencias_contribuicao": [
				{
					"mes_referencia": _primeiro_dia(item["ym"]),
					"valor": item["valor"],
					"em_atraso": 1 if item["em_atraso"] else 0,
				}
				for item in detalhes
			],
			"observacoes": (
				f"Baixa automática da cobrança InfinitePay {doc.name}. "
				f"Competências quitadas: {rotulos}. "
				f"transaction_nsu={doc.transaction_nsu or '—'}. "
				f"paid_amount={doc.paid_amount or 0} centavos."
			),
		}
	)
	if frappe.db.exists("Carteira", CARTEIRA_INFINITEPAY):
		transacao.carteira = CARTEIRA_INFINITEPAY
	if frappe.db.exists("Instituicao Financeira", INSTITUICAO_INFINITEPAY):
		transacao.instituicao = INSTITUICAO_INFINITEPAY
	# Quem confirma o pagamento é o webhook da InfinitePay, sem sessão; a
	# `Transacao Extrato Geral` só dá escrita a System Manager.
	transacao.insert(ignore_permissions=True)

	frappe.db.set_value("Cobranca Infinitepay", doc.name, "transacao_extrato", transacao.name)
	frappe.logger().info(
		f"Contribuição quitada pela cobrança {doc.name}: transação {transacao.name} "
		f"para {doc.associado} nas competências {rotulos}."
	)
	return transacao.name


def conciliar_baixas_de_cobranca(hoje: datetime.date | None = None) -> dict:
	"""Concilia as baixas de cobrança com as vendas que chegaram no fechamento importado.

	O mesmo pagamento entra duas vezes no extrato: pela baixa do webhook (com
	beneficiário e meses, fonte Planilha) e pela importação do fechamento da
	InfinitePay (fonte Sistema, sem beneficiário). Sem conciliar, os dois contam.

	A baixa é mantida e a importada sai dos totais, porque é a baixa que diz de
	quem é o dinheiro e que meses quita. O par é achado primeiro pelo
	`transaction_nsu` da cobrança, que no cartão é o `id` da venda no relatório. O
	PIX importado vem do extrato bancário, com o identificador do extrato, e nunca
	casa pelo NSU: para ele valem valor e data (ver `_parear_por_valor_e_data`).

	Só concilia quando não há dúvida: tantas vendas quantas baixas de mesmo valor,
	caso em que qualquer pareamento dá o mesmo total. O que sobrar fica na fila de
	conciliação manual.

	No fim, repassa às baixas a data de depósito das vendas liquidadas desde então.
	"""
	from gris.api.financeiro.conciliacao import repassar_depositos_liquidados

	resultado = _conciliar_baixas_pendentes(hoje or getdate())
	repassar_depositos_liquidados()
	return resultado


def _conciliar_baixas_pendentes(hoje: datetime.date) -> dict:
	from gris.api.financeiro.conciliacao import vincular_par

	cobrancas = frappe.get_all(
		"Cobranca Infinitepay",
		filters={
			# O crédito do pagamento de atividade (`COBIP-…`) é uma baixa como a da contribuição.
			"finalidade": ["in", FINALIDADES_COM_BAIXA],
			"status": STATUS_COBRANCA_PAGA,
			"transacao_extrato": ["is", "set"],
			"modified": [">=", add_days(hoje, -DIAS_BUSCA_CONCILIACAO)],
		},
		fields=["name", "transaction_nsu", "transacao_extrato"],
		order_by="modified asc",
	)
	if not cobrancas:
		return {"conciliadas": 0, "sem_par": 0}

	baixas = {
		b.name: b
		for b in frappe.get_all(
			"Transacao Extrato Geral",
			filters={
				"name": ["in", [c.transacao_extrato for c in cobrancas]],
				"status_conciliacao": ["!=", "Conciliada"],
				"excluir_do_total": 0,
			},
			fields=["name", "valor", "data_transacao", "metodo"],
		)
	}

	conciliadas = 0
	usadas: set[str] = set()
	sem_nsu: list[frappe._dict] = []

	for cobranca in cobrancas:
		baixa = baixas.get(cobranca.transacao_extrato)
		if not baixa:
			continue
		par = _venda_pelo_nsu(cobranca.transaction_nsu)
		if par and par not in usadas:
			vincular_par(par, baixa.name, manter="planilha", ignore_permissions=True)
			usadas.add(par)
			conciliadas += 1
			continue
		sem_nsu.append(baixa)

	pares = _parear_por_valor_e_data(sem_nsu, usadas)
	for venda, baixa in pares:
		vincular_par(venda, baixa, manter="planilha", ignore_permissions=True)

	return {"conciliadas": conciliadas + len(pares), "sem_par": len(sem_nsu) - len(pares)}


def _parear_por_valor_e_data(baixas: list[frappe._dict], usadas: set[str]) -> list[tuple[str, str]]:
	"""Pares `(venda, baixa)` de mesmo valor, do critério de data mais estreito ao mais largo.

	Começar pelo dia exato é o que separa os vários PIX de mesmo valor pagos em dias
	vizinhos: pela janela de dias, todos seriam candidatos de todas as baixas. Cada
	passada só enxerga o que a anterior deixou sem par:

	1. mesmo dia, lendo o horário do PIX como UTC;
	2. mesmo dia, pela data gravada na importação;
	3. janela de dias, para o webhook que chegou depois do pagamento.

	As duas primeiras existem porque o extrato bancário da InfinitePay já foi
	importado tanto em hora local quanto em UTC, e nada na linha diz qual é. Em UTC,
	o PIX pago depois das 21h aparece no dia seguinte.
	"""
	por_valor: dict[float, dict[str, list]] = {}
	for baixa in baixas:
		valor = round(float(baixa.valor or 0), 2)
		por_valor.setdefault(valor, {"baixas": [], "vendas": []})["baixas"].append(baixa)
	for valor, grupo in por_valor.items():
		dias = [getdate(b.data_transacao) for b in grupo["baixas"]]
		grupo["vendas"] = [v for v in _vendas_candidatas(valor, min(dias), max(dias)) if v.name not in usadas]

	passadas = [
		lambda b, v: _parear_por_dia(b, v, _dia_da_venda_em_utc),
		lambda b, v: _parear_por_dia(b, v, _dia_gravado_da_venda),
	]
	ultimo_dia = _ultimo_dia_importado()
	if ultimo_dia:
		passadas.append(lambda b, v: _parear_por_janela(b, v, ultimo_dia))

	pares: list[tuple[str, str]] = []
	pareadas: set[str] = set()
	vendidas: set[str] = set()
	for parear in passadas:
		for baixa_serve, venda_serve in FASES_DE_VALOR:
			for valor, grupo in por_valor.items():
				novos = parear(
					[b for b in grupo["baixas"] if b.name not in pareadas and baixa_serve(b)],
					[v for v in grupo["vendas"] if v.name not in vendidas and venda_serve(v, valor)],
				)
				pares.extend(novos)
				vendidas.update(venda for venda, _baixa in novos)
				pareadas.update(baixa for _venda, baixa in novos)
	return pares


def _valor_exato(venda: frappe._dict, valor: float) -> bool:
	return abs(float(venda.valor or 0) - valor) < 0.005


# Que vendas servem a que baixas, da combinação mais segura à mais frouxa. PIX não
# tem taxa: chega pelo valor exato e nunca casa com venda de cartão. A margem da
# taxa fica para o fim porque deixa entrar outra venda do dia (ex.: R$ 174,67 da
# lojinha junto de uma baixa de R$ 180). A baixa só é "Pix" quando a InfinitePay
# informa; sem essa informação ela nasce com o método padrão, "Cartão".
FASES_DE_VALOR = (
	(lambda b: b.metodo == "Pix", lambda v, valor: v.metodo != "Cartão" and _valor_exato(v, valor)),
	(lambda b: b.metodo != "Pix", _valor_exato),
	(lambda b: b.metodo != "Pix", lambda v, valor: v.metodo != "Pix" or _valor_exato(v, valor)),
)


def _dia_gravado_da_venda(venda: frappe._dict) -> datetime.date:
	return getdate(venda.data_transacao)


def _dia_da_venda_em_utc(venda: frappe._dict) -> datetime.date:
	"""Dia local da venda, supondo que a importação gravou o horário em UTC.

	O cartão vem do relatório de vendas, sempre em hora local.
	"""
	if venda.metodo == "Cartão" or not venda.timestamp_transacao:
		return _dia_gravado_da_venda(venda)
	return convert_utc_to_system_timezone(get_datetime(venda.timestamp_transacao)).date()


def _parear_por_dia(baixas: list, vendas: list, dia_da_venda) -> list[tuple[str, str]]:
	"""Casa os dias que têm tantas vendas quantas baixas; os demais ficam para depois."""
	vendas_por_dia: dict[datetime.date, list[str]] = {}
	for venda in vendas:
		vendas_por_dia.setdefault(dia_da_venda(venda), []).append(venda.name)
	baixas_por_dia: dict[datetime.date, list[str]] = {}
	for baixa in baixas:
		baixas_por_dia.setdefault(getdate(baixa.data_transacao), []).append(baixa.name)

	pares: list[tuple[str, str]] = []
	for dia, nomes in baixas_por_dia.items():
		do_dia = vendas_por_dia.get(dia, [])
		if len(do_dia) == len(nomes):
			pares.extend(zip(do_dia, sorted(nomes), strict=True))
	return pares


def _parear_por_janela(baixas: list, vendas: list, ultimo_dia: datetime.date) -> list[tuple[str, str]]:
	"""Casa, dentro da janela de dias, os blocos isolados com tantas vendas quantas baixas.

	Bloco é o conjunto de baixas e vendas ligadas entre si pela janela. Fora dele não
	há outra candidata, então a contagem igual basta para não haver dúvida.

	A baixa posterior ao último dia importado espera a próxima importação: a venda
	dela ainda não chegou, e a única candidata seria o pagamento de outra pessoa.
	"""
	linhas = sorted(
		[
			(getdate(b.data_transacao), "baixa", b.name)
			for b in baixas
			if getdate(b.data_transacao) <= ultimo_dia
		]
		+ [(_dia_da_venda_em_utc(v), "venda", v.name) for v in vendas]
	)
	blocos: list[list[tuple]] = []
	for linha in linhas:
		if not blocos or (linha[0] - blocos[-1][-1][0]).days > JANELA_DIAS_CONCILIACAO:
			blocos.append([])
		blocos[-1].append(linha)

	pares: list[tuple[str, str]] = []
	for bloco in blocos:
		do_bloco = {tipo: [linha for linha in bloco if linha[1] == tipo] for tipo in ("baixa", "venda")}
		if len(do_bloco["baixa"]) != len(do_bloco["venda"]):
			continue
		# As duas listas estão em ordem de data; se esse pareamento não cabe na janela,
		# nenhum outro cabe.
		casados = list(zip(do_bloco["venda"], do_bloco["baixa"], strict=True))
		if all(abs((venda[0] - baixa[0]).days) <= JANELA_DIAS_CONCILIACAO for venda, baixa in casados):
			pares.extend((venda[2], baixa[2]) for venda, baixa in casados)
	return pares


def _ultimo_dia_importado() -> datetime.date | None:
	"""Até que dia o fechamento da InfinitePay já foi importado."""
	ultimo = frappe.get_all(
		"Transacao Extrato Geral",
		filters={
			"fonte": "Sistema",
			"instituicao": INSTITUICAO_INFINITEPAY,
			"data_transacao": ["is", "set"],
		},
		order_by="data_transacao desc",
		limit_page_length=1,
		pluck="data_transacao",
	)
	return getdate(ultimo[0]) if ultimo else None


def _filtros_venda_importada() -> list[list]:
	"""Venda que chegou pelo fechamento da InfinitePay e ainda não tem dono nem par.

	Em lista, e não em dict, porque a busca por valor e data põe dois limites no
	mesmo campo — e o "between" do Frappe trata os limites como datas.
	"""
	return [
		["fonte", "=", "Sistema"],
		["debito_credito", "=", "Crédito"],
		["status_conciliacao", "!=", "Conciliada"],
		["excluir_do_total", "=", 0],
		["beneficiario", "is", "not set"],
		["instituicao", "=", INSTITUICAO_INFINITEPAY],
	]


def _venda_pelo_nsu(transaction_nsu: str | None) -> str | None:
	nsu = (transaction_nsu or "").strip()
	if not nsu:
		return None
	encontradas = frappe.get_all(
		"Transacao Extrato Geral",
		filters=[*_filtros_venda_importada(), ["id", "=", nsu]],
		pluck="name",
		limit_page_length=1,
	)
	return encontradas[0] if encontradas else None


def _vendas_candidatas(valor: float, inicio: datetime.date, fim: datetime.date) -> list[frappe._dict]:
	"""Vendas importadas que podem ser o pagamento de uma baixa do período, sem o NSU."""
	return frappe.get_all(
		"Transacao Extrato Geral",
		filters=[
			*_filtros_venda_importada(),
			["valor", ">=", round(valor * (1 - TAXA_MAXIMA_CONCILIACAO), 2)],
			["valor", "<=", round(valor + 0.01, 2)],
			["data_transacao", ">=", add_days(inicio, -JANELA_DIAS_CONCILIACAO)],
			# Um dia a mais: em UTC, a venda da noite está gravada no dia seguinte.
			["data_transacao", "<=", add_days(fim, JANELA_DIAS_CONCILIACAO + 1)],
		],
		order_by="timestamp_transacao asc, name asc",
		fields=["name", "valor", "metodo", "data_transacao", "timestamp_transacao"],
	)
