"""Financeiro das atividades: lista, repasses e finalização (RF-39 a RF-42).

**Repasse é vínculo, não lançamento.** O dinheiro arrecadado pela InfinitePay já saiu e chegou
de verdade, e as duas pontas entram no Extrato Geral pela importação. Registrar um repasse liga
a **transação de saída** (Débito na carteira de recebimento) à **transação de chegada**
(Crédito na Carteira ou Instituição Financeira de destino) e marca as duas com
``repasse_entre_contas``, ``nome_atividade`` e ``transacao_revisada``, guardando antes os
valores desses campos em ``estado_anterior`` para "Desfazer repasse". Nada é inserido no
extrato. Sem a chegada importada, registra-se só a saída ("Aguardando chegada") e o job diário
``vincular_chegadas_pendentes`` fecha o par quando houver uma única candidata de valor igual.

O valor do repasse é o da saída. Cada transação entra em no máximo um repasse: o campo
``Transacao Extrato Geral.repasse_atividade`` diz em qual, e é ele que se confere sob bloqueio.
A soma dos repasses não passa do arrecadado (com a folga de ``TOLERANCIA``).

**Corrida.** Dois financeiros registrando ao mesmo tempo: toda gravação trava primeiro a linha do
``Financeiro da Atividade`` (``FOR UPDATE``) e depois as transações, em ordem de nome. O MariaDB
roda em REPEATABLE READ: uma leitura comum depois do bloqueio pode vir do retrato tirado no início
da requisição, então o que decide (status, total repassado, marca da transação, linha do
repasse) é lido com bloqueio. ``total_repassado`` é mantido na linha travada a cada mudança. Nada
de ``frappe.cache``.

**Quem.** O Gestor Financeiro registra, desfaz e finaliza; o Visualizador Financeiro só lê. A
coordenação não vê nada daqui (``exigir_financeiro``).
"""

from __future__ import annotations

import json
import re

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, getdate, now_datetime

from gris.api.atividades import cobranca, permissoes
from gris.api.financeiro.conciliacao import TOLERANCIA_VALOR, _normalizar, _similaridade

DOCTYPE = cobranca.DOCTYPE
REPASSE = "Repasse da Atividade"
TRANSACAO = "Transacao Extrato Geral"
CARTEIRA = "Carteira"
INSTITUICAO = "Instituicao Financeira"
TIPOS_DE_DESTINO = (CARTEIRA, INSTITUICAO)

VINCULADO = "Vinculado"
AGUARDANDO_CHEGADA = "Aguardando chegada"
SISTEMA = "Sistema"
DEBITO = "Débito"
CREDITO = "Crédito"

TOLERANCIA = TOLERANCIA_VALOR  # R$ 1,00: saldo das saídas e janela de valor das chegadas
CENTAVO = 0.005
DIAS_ANTES_DA_SAIDA = 1
DIAS_DEPOIS_DA_SAIDA = 5
MAX_CANDIDATAS = 30
MAX_OBSERVACAO = 500
MAX_JUSTIFICATIVA = 1000
MIN_JUSTIFICATIVA = 10
MAX_TERMO = 80
PALAVRAS_DE_REPASSE = ("pix", "transf")
CAMPOS_MARCADOS = ("repasse_entre_contas", "nome_atividade", "transacao_revisada")

STATUS_QUE_REPASSAM = (cobranca.RECEBENDO, cobranca.ENCERRADO)
ABAS = {
	"recebendo": (cobranca.AGENDADO, cobranca.RECEBENDO),
	"a_finalizar": (cobranca.ENCERRADO,),
	"finalizadas": (cobranca.FINALIZADO,),
}
ROTULO_DAS_ABAS = {"recebendo": "Recebendo", "a_finalizar": "A finalizar", "finalizadas": "Finalizadas"}

arredondar = cobranca.arredondar
moeda = cobranca.moeda


def moeda_curta(valor) -> str:
	"""Número grande dos cartões, sem centavos quando é redondo ("R$ 3.570")."""
	texto = moeda(valor)
	return texto[:-3] if texto.endswith(",00") else texto


# ------------------------------------------------------------------ funções puras


def saldo(arrecadado, repassado) -> float:
	return arredondar(flt(arrecadado) - flt(repassado))


def valor_igual(a, b) -> bool:
	return abs(arredondar(abs(flt(a))) - arredondar(abs(flt(b)))) < CENTAVO


def semelhanca(descricao: str | None, destino: str | None) -> float:
	"""Palavras do nome do destino na descrição, mais um pouco por "pix" ou "transf"."""
	base = _similaridade(descricao, destino) if destino else 0.0
	texto = _normalizar(descricao)
	extra = 0.1 if any(p in texto for p in PALAVRAS_DE_REPASSE) else 0.0
	return round(base + extra, 4)


def _dias(a, b) -> int:
	if not a or not b:
		return 9999
	return abs((getdate(a) - getdate(b)).days)


def ranquear_saidas(candidatas, saldo_atual, referencia=None, destino: str | None = None) -> list[dict]:
	"""Saídas na ordem do RF-40a: valor igual ao saldo, menor diferença de valor, data mais
	próxima do encerramento (``referencia``) e semelhança da descrição com o destino."""
	saldo_atual = arredondar(saldo_atual)
	ranqueadas = []
	for c in candidatas:
		valor = arredondar(abs(flt(c.get("valor"))))
		diferenca = arredondar(abs(valor - saldo_atual))
		ranqueadas.append(
			{
				**c,
				"valor_abs": valor,
				"igual": diferenca < CENTAVO,
				"acima": valor - saldo_atual > CENTAVO,
				"diferenca": diferenca,
				"dias": _dias(c.get("data"), referencia),
				"semelhanca": semelhanca(c.get("descricao"), destino),
			}
		)
	# Acima do saldo vale (aporte), mas vem depois das que cabem: o repasse comum é parcial.
	ranqueadas.sort(
		key=lambda c: (
			not c["igual"],
			c["acima"],
			c["diferenca"],
			c["dias"],
			-c["semelhanca"],
			cstr(c.get("name")),
		)
	)
	return ranqueadas


def excedente(arrecadado, repassado) -> float:
	"""Quanto o repassado passou do arrecadado (aporte), ou 0."""
	a_mais = arredondar(flt(repassado) - flt(arrecadado))
	return a_mais if a_mais > CENTAVO else 0.0


def ranquear_chegadas(candidatas, valor_saida, data_saida, destino: str | None = None) -> list[dict]:
	"""Chegadas na ordem do RF-40a: diferença de valor, distância em dias e semelhança."""
	valor_saida = arredondar(abs(flt(valor_saida)))
	ranqueadas = []
	for c in candidatas:
		valor = arredondar(abs(flt(c.get("valor"))))
		diferenca = arredondar(valor - valor_saida)
		ranqueadas.append(
			{
				**c,
				"valor_abs": valor,
				"igual": abs(diferenca) < CENTAVO,
				"diferenca": diferenca,
				"dias": _dias(c.get("data"), data_saida),
				"semelhanca": semelhanca(c.get("descricao"), destino),
			}
		)
	ranqueadas.sort(key=lambda c: (abs(c["diferenca"]), c["dias"], -c["semelhanca"], cstr(c.get("name"))))
	return ranqueadas


def sugestao(ranqueadas: list[dict]) -> dict:
	"""Pré-seleciona só quando há exatamente uma candidata de valor igual; senão aponta a
	melhor como "mais provável" e não marca nada. Saída acima do saldo é aporte, escolha do
	financeiro: nunca é "mais provável"."""
	iguais = [c for c in ranqueadas if c["igual"]]
	if len(iguais) == 1:
		return {"pre_selecionada": iguais[0]["name"], "mais_provavel": None}
	melhor = ranqueadas[0] if ranqueadas and not ranqueadas[0].get("acima") else None
	return {"pre_selecionada": None, "mais_provavel": melhor["name"] if melhor else None}


def _data_br(data) -> str:
	return getdate(data).strftime("%d/%m/%Y") if data else ""


def _quantos_dias(dias: int, depois: bool) -> str:
	if dias == 0:
		return "mesmo dia"
	texto = "1 dia" if dias == 1 else f"{dias} dias"
	return f"{texto} {'depois' if depois else 'antes'}"


def explicar_saida(c: dict, unica: bool) -> str:
	if c["igual"]:
		return "Valor igual ao saldo · única na janela" if unica else "Valor igual ao saldo"
	return f"{moeda(c['diferenca'])} acima do saldo" if c.get("acima") else "Menor que o saldo"


def explicar_chegada(c: dict, data_saida) -> str:
	if c["igual"]:
		valor = "Mesmo valor"
	elif c["diferenca"] < 0:
		valor = f"{moeda(-c['diferenca'])} a menos"
	else:
		valor = f"{moeda(c['diferenca'])} a mais"
	if not c.get("data") or not data_saida:
		return valor
	depois = getdate(c["data"]) >= getdate(data_saida)
	return f"{valor} · {_quantos_dias(c['dias'], depois)}"


def motivo_para_nao_finalizar(
	status: str, saldo_atual, aguardando: int, justificativa: str, conferido
) -> str | None:
	"""Por que não dá para finalizar agora, ou None (RF-41)."""
	if status == cobranca.FINALIZADO:
		return _("Esta atividade já foi finalizada.")
	if status != cobranca.ENCERRADO:
		return _("Só dá para finalizar depois do encerramento do pagamento (status atual: {0}).").format(
			status
		)
	if aguardando:
		return _(
			"Há repasse aguardando a chegada no extrato do destino. Vincule a chegada ou desfaça o "
			"repasse antes de finalizar."
		)
	if not cint(conferido):
		return _("Confirme que conferiu os pagamentos e os repasses.")
	if arredondar(saldo_atual) > CENTAVO and len(cstr(justificativa).strip()) < MIN_JUSTIFICATIVA:
		return _("Ainda há {0} sem repasse: explique na justificativa por que o valor fica.").format(
			moeda(saldo_atual)
		)
	return None


def pendencias(status: str, saldo_atual, aguardando: int, limite=None) -> list[dict]:
	"""Lista da conferência de finalização: o que bloqueia e o que só pede atenção. Saldo
	negativo é repassado a mais que o arrecadado (aporte): aparece, mas não bloqueia."""
	itens = []
	if status in (cobranca.AGENDADO, cobranca.RECEBENDO):
		texto = f"Recebendo até {cobranca.quando(limite)}" if limite else "Pagamento ainda aberto"
		itens.append({"texto": texto, "bloqueia": True})
	if aguardando:
		texto = (
			"1 repasse aguardando a chegada no extrato"
			if aguardando == 1
			else f"{aguardando} repasses aguardando a chegada no extrato"
		)
		itens.append({"texto": texto, "bloqueia": True})
	if arredondar(saldo_atual) > CENTAVO:
		itens.append({"texto": f"Saldo de {moeda(saldo_atual)} ainda não repassado", "bloqueia": False})
	elif arredondar(saldo_atual) < -CENTAVO:
		itens.append({"texto": f"Repassado {moeda(-saldo_atual)} a mais que o arrecadado", "bloqueia": False})
	return itens


def interpretar_busca(termo: str | None) -> dict:
	"""Termo de "Buscar outra transação": data (dd/mm ou dd/mm/aaaa), valor (1.920,00) ou texto."""
	termo = " ".join(cstr(termo).split())[:MAX_TERMO]
	if not termo:
		return {}
	data = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?", termo)
	if data:
		dia, mes, ano = data.groups()
		ano = ano or str(getdate().year)
		ano = f"20{ano}" if len(ano) == 2 else ano
		try:
			return {"data": getdate(f"{ano}-{int(mes):02d}-{int(dia):02d}")}
		except Exception:
			return {"texto": termo}
	numero = termo.replace("R$", "").replace(" ", "")
	if re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d{1,2})?|-?\d+(,\d{1,2})?|-?\d+\.\d{1,2}", numero):
		if "," in numero:
			numero = numero.replace(".", "").replace(",", ".")
		elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", numero):
			numero = numero.replace(".", "")
		return {"valor": abs(flt(numero))}
	return {"texto": termo}


# ------------------------------------------------------------------ leitura


def _configuracoes() -> dict:
	return cobranca._configuracoes()


def carteira_de_recebimento() -> str:
	return cstr(_configuracoes().get("carteira_recebimento")) or cobranca.CARTEIRA_PADRAO


def _instituicao_da_carteira(carteira: str) -> str:
	return cstr(frappe.db.get_value(CARTEIRA, carteira, "instituicao_financeira"))


def destinos_de_repasse() -> list[dict]:
	"""Carteiras e instituições ativas que podem receber, sem a carteira de recebimento nem a
	instituição dela (o repasse sai de lá)."""
	recebimento = carteira_de_recebimento()
	instituicao = _instituicao_da_carteira(recebimento)
	carteiras = frappe.get_all(
		CARTEIRA, filters={"ativa": 1, "name": ["!=", recebimento]}, pluck="name", order_by="name asc"
	)
	instituicoes = frappe.get_all(
		INSTITUICAO,
		filters={"ativa": 1, "name": ["not in", [instituicao or ""]]},
		pluck="name",
		order_by="name asc",
	)
	return [{"tipo": CARTEIRA, "nome": c} for c in carteiras] + [
		{"tipo": INSTITUICAO, "nome": i} for i in instituicoes
	]


def _validar_destino(destino_tipo: str, destino: str) -> tuple[str, str]:
	destino_tipo, destino = cstr(destino_tipo).strip(), cstr(destino).strip()
	if destino_tipo not in TIPOS_DE_DESTINO or not destino:
		frappe.throw(_("Escolha a carteira ou a conta que recebeu o dinheiro."))
	validos = {(d["tipo"], d["nome"]) for d in destinos_de_repasse()}
	if (destino_tipo, destino) not in validos:
		frappe.throw(_("{0} não é um destino de repasse ativo.").format(destino))
	return destino_tipo, destino


_SQL_TRANSACOES = """
	SELECT
		t.name, COALESCE(t.data_transacao, DATE(t.timestamp_transacao)) AS data, t.valor,
		t.descricao, t.descricao_reduzida, t.carteira, t.instituicao
	FROM `tabTransacao Extrato Geral` t
	WHERE t.debito_credito = %(sinal)s
		AND ((%(sinal)s = 'Débito' AND t.valor < 0) OR (%(sinal)s = 'Crédito' AND t.valor > 0))
		AND COALESCE(t.excluir_do_total, 0) = 0
		AND COALESCE(t.repasse_atividade, '') = ''
		AND t.name NOT LIKE 'COBIP-%%'
		AND (
			(%(tipo)s = 'Carteira' AND t.carteira = %(destino)s)
			OR (%(tipo)s = 'Instituicao Financeira' AND t.instituicao = %(destino)s)
		)
		AND (%(valor_min)s IS NULL OR ABS(t.valor) >= %(valor_min)s)
		AND (%(valor_max)s IS NULL OR ABS(t.valor) <= %(valor_max)s)
		AND (%(data_min)s IS NULL OR COALESCE(t.data_transacao, DATE(t.timestamp_transacao)) >= %(data_min)s)
		AND (%(data_max)s IS NULL OR COALESCE(t.data_transacao, DATE(t.timestamp_transacao)) <= %(data_max)s)
		AND (%(texto)s IS NULL OR t.descricao LIKE %(texto)s OR t.descricao_reduzida LIKE %(texto)s)
	ORDER BY
		CASE WHEN %(alvo)s IS NULL THEN 0 WHEN ABS(t.valor) > %(alvo)s + 0.005 THEN 1 ELSE 0 END,
		CASE WHEN %(alvo)s IS NULL THEN 0 ELSE ABS(ABS(t.valor) - %(alvo)s) END,
		data DESC, t.name
	LIMIT %(limite)s
"""


def _transacoes(
	sinal: str,
	tipo: str,
	destino: str,
	valor_min=None,
	valor_max=None,
	data_min=None,
	data_max=None,
	texto: str | None = None,
	limite: int = MAX_CANDIDATAS,
	alvo=None,
) -> list[frappe._dict]:
	"""Transações livres (fora de repasse e dos totais excluídos, sem crédito ``COBIP-``) de uma
	carteira ou instituição, no sinal pedido. Uma consulta, sempre parametrizada."""
	return frappe.db.sql(
		_SQL_TRANSACOES,
		{
			"sinal": sinal,
			"tipo": tipo,
			"destino": destino,
			"valor_min": None if valor_min is None else arredondar(valor_min),
			"valor_max": None if valor_max is None else arredondar(valor_max),
			"data_min": data_min,
			"data_max": data_max,
			"texto": f"%{texto}%" if texto else None,
			"limite": int(limite),
			"alvo": None if alvo is None else arredondar(alvo),
		},
		as_dict=True,
	)


def _arrecadado(atividade: str, travar: bool = False) -> float:
	"""Soma dos participantes pagos. ``travar`` lê a versão gravada mais nova (``LOCK IN SHARE
	MODE``): o webhook que marca alguém como pago espera, e o retrato antigo não engana o saldo."""
	sql = (
		"SELECT COALESCE(SUM(valor_final), 0) FROM `tabParticipante da Atividade` "
		"WHERE atividade = %(atividade)s AND status_pagamento = %(pago)s"
	)
	if travar:
		sql += " LOCK IN SHARE MODE"
	return arredondar(frappe.db.sql(sql, {"atividade": atividade, "pago": cobranca.PAGO})[0][0])


def _travar_financeiro(atividade: str) -> frappe._dict:
	fin = cobranca.financeiro(atividade, for_update=True)
	if not fin or not cint(fin.cobrar):
		frappe.throw(_("Esta atividade não cobra pelo Gris."))
	return fin


_CAMPOS_DA_TRAVA = (
	"name",
	"debito_credito",
	"valor",
	"carteira",
	"instituicao",
	"excluir_do_total",
	"repasse_atividade",
	"repasse_entre_contas",
	"nome_atividade",
	"transacao_revisada",
	"data_transacao",
	"timestamp_transacao",
)


def _travar_transacoes(nomes) -> dict[str, frappe._dict]:
	"""Lê e trava as transações (em ordem de nome, a mesma em todo lugar: sem impasse)."""
	saida = {}
	for nome in sorted({cstr(n) for n in nomes if n}):
		linha = frappe.db.get_value(TRANSACAO, nome, list(_CAMPOS_DA_TRAVA), as_dict=True, for_update=True)
		if linha:
			saida[nome] = linha
	return saida


def _travar_repasse(atividade: str, repasse: str) -> frappe._dict:
	linha = frappe.db.sql(
		"""
		SELECT name, transacao_saida, transacao_chegada, valor, data, status, destino_tipo, destino,
			estado_anterior
		FROM `tabRepasse da Atividade`
		WHERE name = %(name)s AND parent = %(parent)s AND parenttype = %(parenttype)s
		FOR UPDATE
		""",
		{"name": cstr(repasse), "parent": atividade, "parenttype": DOCTYPE},
		as_dict=True,
	)
	if not linha:
		frappe.throw(_("Repasse não encontrado nesta atividade."), frappe.DoesNotExistError)
	return linha[0]


def _aguardando(atividade: str) -> int:
	"""Repasses "Aguardando chegada", lidos na versão mais nova (para finalizar)."""
	return cint(
		frappe.db.sql(
			"""
			SELECT COUNT(*) FROM `tabRepasse da Atividade`
			WHERE parent = %(parent)s AND parenttype = %(parenttype)s AND status = %(status)s
			LOCK IN SHARE MODE
			""",
			{"parent": atividade, "parenttype": DOCTYPE, "status": AGUARDANDO_CHEGADA},
		)[0][0]
	)


def _data_da_transacao(t) -> object:
	return t.get("data_transacao") or (
		getdate(t.timestamp_transacao) if t.get("timestamp_transacao") else None
	)


def _titulo(atividade: str) -> str:
	return cstr(frappe.db.get_value("Calendario", atividade, "atividade"))


# ------------------------------------------------------------------ permissão


def exigir_financeiro(atividade: str) -> None:
	"""Ler o financeiro da atividade: Gestor ou Visualizador Financeiro (com cobrança)."""
	permissoes.exigir_pagamentos(atividade)
	if not permissoes.eh_do_financeiro():
		frappe.throw(_("Só o financeiro vê os repasses."), frappe.PermissionError)


def exigir_gestor(atividade: str) -> None:
	"""Registrar, desfazer e finalizar: só o Gestor Financeiro."""
	exigir_financeiro(atividade)
	permissoes.exigir_gestor_financeiro()


# ------------------------------------------------------------------ sugestões e busca


def _candidatas_de_saida(atividade: str, fin: frappe._dict, saldo_atual: float) -> list[frappe._dict]:
	"""Débitos da carteira de recebimento desde o início do pagamento, de qualquer valor: a saída
	pode passar do saldo (aporte), e aí o registro pede confirmação."""
	return _transacoes(
		DEBITO,
		CARTEIRA,
		carteira_de_recebimento(),
		data_min=getdate(fin.inicio_pagamento) if fin.inicio_pagamento else None,
		alvo=max(arredondar(saldo_atual), 0.0),
	)


def _candidatas_de_chegada(destino_tipo: str, destino: str, valor, data) -> list[frappe._dict]:
	valor = arredondar(abs(flt(valor)))
	return _transacoes(
		CREDITO,
		destino_tipo,
		destino,
		valor_min=max(0.0, valor - TOLERANCIA),
		valor_max=valor + TOLERANCIA,
		data_min=add_days(getdate(data), -DIAS_ANTES_DA_SAIDA) if data else None,
		data_max=add_days(getdate(data), DIAS_DEPOIS_DA_SAIDA) if data else None,
	)


def _item(c: dict, sub: str) -> dict:
	return {
		"name": c["name"],
		"data": _data_br(c.get("data")),
		"descricao": cstr(c.get("descricao") or c.get("descricao_reduzida")),
		"valor": c["valor_abs"],
		"igual": c["igual"],
		"diferenca": c["diferenca"],
		"sub": sub,
	}


def _numeros(atividade: str, fin: frappe._dict) -> dict:
	arrecadado = _arrecadado(atividade)
	repassado = arredondar(fin.total_repassado)
	return {
		"arrecadado": arrecadado,
		"repassado": repassado,
		"saldo": saldo(arrecadado, repassado),
		"excedente": excedente(arrecadado, repassado),
	}


def _saidas_sugeridas(atividade: str, fin: frappe._dict, destino: str | None) -> dict:
	numeros = _numeros(atividade, fin)
	ranqueadas = ranquear_saidas(
		_candidatas_de_saida(atividade, fin, numeros["saldo"]),
		numeros["saldo"],
		fin.limite_vendas,
		destino,
	)
	escolha = sugestao(ranqueadas)
	unica = bool(escolha["pre_selecionada"])
	inicio = _data_br(fin.inicio_pagamento)[:5] if fin.inicio_pagamento else ""
	return {
		"ok": True,
		**numeros,
		**escolha,
		"carteira": carteira_de_recebimento(),
		"regra": f"débitos desde {inicio}" if inicio else "débitos da carteira",
		"candidatas": [_item(c, explicar_saida(c, unica)) for c in ranqueadas],
	}


@frappe.whitelist(methods=["POST"])
def sugerir_saidas(atividade: str, destino: str | None = None) -> dict:
	"""Candidatas de saída (RF-40a), da mais provável para a menos."""
	exigir_gestor(atividade)
	fin = cobranca.financeiro(atividade)
	return _saidas_sugeridas(atividade, fin, cstr(destino).strip() or None)


def _saida_escolhida(transacao_saida: str) -> frappe._dict:
	t = frappe.db.get_value(
		TRANSACAO,
		cstr(transacao_saida),
		["name", "valor", "data_transacao", "timestamp_transacao"],
		as_dict=True,
	)
	if not t:
		frappe.throw(_("Escolha antes a transação de saída."))
	t.data = _data_da_transacao(t)
	return t


@frappe.whitelist(methods=["POST"])
def sugerir_chegadas(atividade: str, transacao_saida: str, destino_tipo: str, destino: str) -> dict:
	"""Candidatas de chegada no destino para a saída escolhida (RF-40a)."""
	exigir_gestor(atividade)
	destino_tipo, destino = _validar_destino(destino_tipo, destino)
	saida = _saida_escolhida(transacao_saida)
	ranqueadas = ranquear_chegadas(
		_candidatas_de_chegada(destino_tipo, destino, saida.valor, saida.data),
		saida.valor,
		saida.data,
		destino,
	)
	escolha = sugestao(ranqueadas)
	de = _data_br(add_days(saida.data, -DIAS_ANTES_DA_SAIDA))[:5] if saida.data else ""
	ate = _data_br(add_days(saida.data, DIAS_DEPOIS_DA_SAIDA))[:5] if saida.data else ""
	ultima = frappe.db.sql(
		"""
		SELECT MAX(COALESCE(data_transacao, DATE(timestamp_transacao))) FROM `tabTransacao Extrato Geral`
		WHERE (%(tipo)s = 'Carteira' AND carteira = %(destino)s)
			OR (%(tipo)s = 'Instituicao Financeira' AND instituicao = %(destino)s)
		""",
		{"tipo": destino_tipo, "destino": destino},
	)[0][0]
	return {
		"ok": True,
		**escolha,
		"valor_saida": arredondar(abs(flt(saida.valor))),
		"regra": f"créditos de {de} a {ate} · ±{moeda(TOLERANCIA)}" if de else "",
		"importado_ate": _data_br(ultima),
		"candidatas": [_item(c, explicar_chegada(c, saida.data)) for c in ranqueadas],
	}


@frappe.whitelist(methods=["POST"])
def buscar_transacoes(
	atividade: str,
	ponta: str,
	termo: str | None = None,
	destino_tipo: str | None = None,
	destino: str | None = None,
	transacao_saida: str | None = None,
) -> dict:
	""" "Buscar outra transação": por descrição, valor ou data, nas mesmas regras de carteira e
	sinal da ponta (sem a janela de valor e de datas da sugestão)."""
	exigir_gestor(atividade)
	filtro = interpretar_busca(termo)
	if not filtro:
		return {"ok": True, "candidatas": []}
	valor = filtro.get("valor")
	argumentos = {
		"valor_min": max(0.0, valor - TOLERANCIA) if valor is not None else None,
		"valor_max": valor + TOLERANCIA if valor is not None else None,
		"data_min": filtro.get("data"),
		"data_max": filtro.get("data"),
		"texto": filtro.get("texto"),
	}
	fin = cobranca.financeiro(atividade)
	if ponta == "saida":
		numeros = _numeros(atividade, fin)
		ranqueadas = ranquear_saidas(
			_transacoes(DEBITO, CARTEIRA, carteira_de_recebimento(), **argumentos),
			numeros["saldo"],
			fin.limite_vendas,
			cstr(destino).strip() or None,
		)
		return {"ok": True, "candidatas": [_item(c, explicar_saida(c, False)) for c in ranqueadas]}
	if ponta != "chegada":
		frappe.throw(_("Busca inválida."))
	destino_tipo, destino = _validar_destino(destino_tipo, destino)
	saida = _saida_escolhida(transacao_saida)
	ranqueadas = ranquear_chegadas(
		_transacoes(CREDITO, destino_tipo, destino, **argumentos), saida.valor, saida.data, destino
	)
	return {"ok": True, "candidatas": [_item(c, explicar_chegada(c, saida.data)) for c in ranqueadas]}


# ------------------------------------------------------------------ gravação


def _estado(t: frappe._dict) -> dict:
	return {
		"name": t.name,
		"repasse_entre_contas": cint(t.repasse_entre_contas),
		"nome_atividade": t.nome_atividade or None,
		"transacao_revisada": cint(t.transacao_revisada),
	}


def _marcar(nome: str, atividade: str, titulo: str) -> None:
	# `db.set_value` não passa pelo `validate` da transação (que recalcularia a marca pela
	# categoria) e não exige papel no DocType: o acesso já foi conferido em `exigir_gestor`.
	frappe.db.set_value(
		TRANSACAO,
		nome,
		{
			"repasse_entre_contas": 1,
			"nome_atividade": titulo[:140] or None,
			"transacao_revisada": 1,
			"repasse_atividade": atividade,
		},
	)


def _restaurar(nome: str, antes: dict) -> None:
	frappe.db.set_value(
		TRANSACAO,
		nome,
		{
			"repasse_entre_contas": cint(antes.get("repasse_entre_contas")),
			"nome_atividade": antes.get("nome_atividade") or None,
			"transacao_revisada": cint(antes.get("transacao_revisada")),
			"repasse_atividade": None,
		},
	)


def _exigir_livre(t: frappe._dict, atividade: str, ponta: str) -> None:
	if t.repasse_atividade:
		outra = _titulo(t.repasse_atividade) or t.repasse_atividade
		if t.repasse_atividade == atividade:
			frappe.throw(_("A transação de {0} já está em outro repasse desta atividade.").format(ponta))
		frappe.throw(_("A transação de {0} já está no repasse de {1}.").format(ponta, outra))
	if cint(t.excluir_do_total):
		frappe.throw(_("A transação de {0} está fora dos totais (duplicata conciliada).").format(ponta))


def _validar_saida(t: frappe._dict | None, atividade: str) -> frappe._dict:
	if not t:
		frappe.throw(_("Transação de saída não encontrada."))
	recebimento = carteira_de_recebimento()
	if t.debito_credito != DEBITO or flt(t.valor) >= 0:
		frappe.throw(_("A saída precisa ser um débito."))
	if t.carteira != recebimento:
		frappe.throw(_("A saída precisa ser da carteira {0}.").format(recebimento))
	_exigir_livre(t, atividade, "saída")
	return t


def _validar_chegada(t: frappe._dict | None, destino_tipo: str, destino: str, atividade: str) -> frappe._dict:
	if not t:
		frappe.throw(_("Transação de chegada não encontrada."))
	if t.debito_credito != CREDITO or flt(t.valor) <= 0:
		frappe.throw(_("A chegada precisa ser um crédito."))
	if cstr(t.name).startswith(cobranca.PREFIXO_CREDITO):
		frappe.throw(_("Crédito de pagamento da InfinitePay não é chegada de repasse."))
	no_destino = t.carteira == destino if destino_tipo == CARTEIRA else t.instituicao == destino
	if not no_destino:
		frappe.throw(_("A chegada precisa ser um crédito em {0}.").format(destino))
	_exigir_livre(t, atividade, "chegada")
	return t


def _diferenca_pede_confirmacao(saida, chegada, confirmar) -> dict | None:
	diferenca = arredondar(abs(flt(chegada.valor)) - abs(flt(saida.valor)))
	if abs(diferenca) < CENTAVO or cint(confirmar):
		return None
	texto = f"{moeda(-diferenca)} a menos" if diferenca < 0 else f"{moeda(diferenca)} a mais"
	return {
		"ok": False,
		"precisa_confirmar": True,
		"diferenca": diferenca,
		"mensagem": _(
			"A chegada tem {0} que a saída (tarifa?). O repasse vale o valor da saída. Confirme para "
			"registrar assim."
		).format(texto),
	}


def _exigir_status_de_repasse(fin: frappe._dict) -> None:
	if fin.status == cobranca.FINALIZADO:
		frappe.throw(_("A atividade foi finalizada: os repasses não mudam mais."))
	if fin.status not in STATUS_QUE_REPASSAM:
		frappe.throw(_("Só há o que repassar depois que o pagamento abre."))


def _proximo_idx(atividade: str) -> int:
	return (
		cint(
			frappe.db.sql(
				"SELECT MAX(idx) FROM `tabRepasse da Atividade` WHERE parent = %s AND parenttype = %s",
				(atividade, DOCTYPE),
			)[0][0]
		)
		+ 1
	)


@frappe.whitelist(methods=["POST"])
def registrar_repasse(
	atividade: str,
	destino_tipo: str,
	destino: str,
	transacao_saida: str,
	transacao_chegada: str | None = None,
	observacao: str | None = None,
	confirmar_diferenca: int | str = 0,
	confirmar_excedente: int | str = 0,
) -> dict:
	"""Liga a saída à chegada (ou registra só a saída, "Aguardando chegada"). Nada é lançado.

	A saída pode passar do saldo a repassar (aporte do grupo, por exemplo), mas só com
	``confirmar_excedente``: sem ele, volta o pedido de confirmação e nada é gravado. O saldo
	é lido com a linha do financeiro travada, então dois registros ao mesmo tempo não passam
	do arrecadado sem que um deles veja o outro."""
	exigir_gestor(atividade)
	fin = _travar_financeiro(atividade)
	_exigir_status_de_repasse(fin)
	destino_tipo, destino = _validar_destino(destino_tipo, destino)
	transacao_saida = cstr(transacao_saida).strip()
	transacao_chegada = cstr(transacao_chegada).strip() or None
	if not transacao_saida:
		frappe.throw(_("Escolha a transação de saída."))
	if transacao_chegada == transacao_saida:
		frappe.throw(_("A saída e a chegada precisam ser transações diferentes."))
	travadas = _travar_transacoes([transacao_saida, transacao_chegada])
	saida = _validar_saida(travadas.get(transacao_saida), atividade)
	valor = arredondar(abs(flt(saida.valor)))
	arrecadado = _arrecadado(atividade, travar=True)
	saldo_atual = saldo(arrecadado, fin.total_repassado)
	a_mais = excedente(arrecadado, flt(fin.total_repassado) + valor)
	if a_mais > TOLERANCIA and not cint(confirmar_excedente):
		return {
			"ok": False,
			"precisa_confirmar": True,
			"excedente": a_mais,
			"mensagem": _(
				"A saída de {0} passa do saldo a repassar ({1}): o repassado fica {2} acima do "
				"arrecadado. Confirme se foi um aporte."
			).format(moeda(valor), moeda(max(saldo_atual, 0)), moeda(a_mais)),
		}
	chegada = None
	if transacao_chegada:
		chegada = _validar_chegada(travadas.get(transacao_chegada), destino_tipo, destino, atividade)
		pedido = _diferenca_pede_confirmacao(saida, chegada, confirmar_diferenca)
		if pedido:
			return pedido

	titulo = _titulo(atividade)
	agora = now_datetime()
	usuario = frappe.session.user
	estado = {"saida": _estado(saida)}
	_marcar(saida.name, atividade, titulo)
	if chegada:
		estado["chegada"] = _estado(chegada)
		_marcar(chegada.name, atividade, titulo)
	linha = frappe.get_doc(
		{
			"doctype": REPASSE,
			"parent": atividade,
			"parenttype": DOCTYPE,
			"parentfield": "repasses",
			"idx": _proximo_idx(atividade),
			"destino_tipo": destino_tipo,
			"destino": destino,
			"transacao_saida": saida.name,
			"transacao_chegada": chegada.name if chegada else None,
			"valor": valor,
			"diferenca": arredondar(abs(flt(chegada.valor)) - valor) if chegada else 0,
			"data": _data_da_transacao(saida),
			"status": VINCULADO if chegada else AGUARDANDO_CHEGADA,
			"vinculado_por": usuario if chegada else None,
			"vinculado_em": agora if chegada else None,
			"registrado_por": usuario,
			"registrado_em": agora,
			"estado_anterior": json.dumps(estado, ensure_ascii=False, default=str),
			"observacao": cstr(observacao).strip()[:MAX_OBSERVACAO] or None,
			"owner": usuario,
			"creation": agora,
			"modified": agora,
			"modified_by": usuario,
		}
	)
	# Linha filha inserida sozinha: o `save` do pai regravaria tudo com a cópia lida antes do
	# bloqueio (e apagaria um repasse gravado por outro financeiro nesse meio-tempo).
	linha.db_insert()
	frappe.db.set_value(DOCTYPE, atividade, "total_repassado", arredondar(flt(fin.total_repassado) + valor))
	mensagem = (
		_("Repasse de {0} registrado.").format(moeda(valor))
		if chegada
		else _(
			"Saída de {0} registrada. O Gris vincula a chegada quando o extrato do destino trouxer."
		).format(moeda(valor))
	)
	if a_mais > CENTAVO:
		mensagem += " " + _("Repassado {0} a mais que o arrecadado.").format(moeda(a_mais))
	return {
		"ok": True,
		"repasse": linha.name,
		"status": linha.status,
		"excedente": a_mais,
		"mensagem": mensagem,
	}


def _vincular(atividade: str, linha: frappe._dict, chegada: frappe._dict, quem: str) -> None:
	estado = json.loads(linha.estado_anterior or "{}") or {}
	estado["chegada"] = _estado(chegada)
	_marcar(chegada.name, atividade, _titulo(atividade))
	frappe.db.set_value(
		REPASSE,
		linha.name,
		{
			"transacao_chegada": chegada.name,
			"diferenca": arredondar(abs(flt(chegada.valor)) - flt(linha.valor)),
			"status": VINCULADO,
			"vinculado_por": quem,
			"vinculado_em": now_datetime(),
			"estado_anterior": json.dumps(estado, ensure_ascii=False, default=str),
		},
	)


@frappe.whitelist(methods=["POST"])
def vincular_chegada(
	atividade: str, repasse: str, transacao_chegada: str, confirmar_diferenca: int | str = 0
) -> dict:
	"""Fecha à mão um repasse "Aguardando chegada"."""
	exigir_gestor(atividade)
	fin = _travar_financeiro(atividade)
	if fin.status == cobranca.FINALIZADO:
		frappe.throw(_("A atividade foi finalizada: os repasses não mudam mais."))
	linha = _travar_repasse(atividade, repasse)
	if linha.status != AGUARDANDO_CHEGADA:
		frappe.throw(_("Este repasse já tem a chegada vinculada."))
	nome = cstr(transacao_chegada).strip()
	if not nome or nome == linha.transacao_saida:
		frappe.throw(_("Escolha a transação de chegada."))
	travadas = _travar_transacoes([linha.transacao_saida, nome])
	chegada = _validar_chegada(travadas.get(nome), linha.destino_tipo, linha.destino, atividade)
	saida = travadas.get(linha.transacao_saida) or frappe._dict(valor=-flt(linha.valor))
	pedido = _diferenca_pede_confirmacao(saida, chegada, confirmar_diferenca)
	if pedido:
		return pedido
	_vincular(atividade, linha, chegada, frappe.session.user)
	return {"ok": True, "mensagem": _("Chegada vinculada.")}


@frappe.whitelist(methods=["POST"])
def desfazer_repasse(atividade: str, repasse: str) -> dict:
	"""Solta as duas transações (com os valores de antes) e apaga a linha do repasse."""
	exigir_gestor(atividade)
	fin = _travar_financeiro(atividade)
	if fin.status == cobranca.FINALIZADO:
		frappe.throw(_("A atividade foi finalizada: os repasses não mudam mais."))
	linha = _travar_repasse(atividade, repasse)
	estado = json.loads(linha.estado_anterior or "{}") or {}
	travadas = _travar_transacoes([linha.transacao_saida, linha.transacao_chegada])
	for ponta, nome in (("saida", linha.transacao_saida), ("chegada", linha.transacao_chegada)):
		t = travadas.get(nome) if nome else None
		# Só solta o que ainda é deste repasse.
		if t and t.repasse_atividade == atividade:
			_restaurar(t.name, estado.get(ponta) or {})
	frappe.db.delete(REPASSE, {"name": linha.name})
	frappe.db.set_value(
		DOCTYPE,
		atividade,
		"total_repassado",
		max(0.0, arredondar(flt(fin.total_repassado) - flt(linha.valor))),
	)
	return {"ok": True, "mensagem": _("Repasse de {0} desfeito.").format(moeda(linha.valor))}


@frappe.whitelist(methods=["POST"])
def finalizar(atividade: str, justificativa: str | None = None, conferido: int | str = 0) -> dict:
	"""Fecha a cobrança (RF-41): só encerrada, sem repasse aguardando; com saldo, justificativa."""
	exigir_gestor(atividade)
	fin = _travar_financeiro(atividade)
	arrecadado = _arrecadado(atividade, travar=True)
	saldo_atual = saldo(arrecadado, fin.total_repassado)
	justificativa = cstr(justificativa).strip()[:MAX_JUSTIFICATIVA]
	motivo = motivo_para_nao_finalizar(
		fin.status, saldo_atual, _aguardando(atividade), justificativa, conferido
	)
	if motivo:
		frappe.throw(motivo)
	frappe.db.set_value(
		DOCTYPE,
		atividade,
		{
			"status": cobranca.FINALIZADO,
			"finalizado_em": now_datetime(),
			"finalizado_por": frappe.session.user,
			"justificativa_finalizacao": justificativa or None,
		},
	)
	return {"ok": True, "mensagem": _("Atividade finalizada. A cobrança fica só para consulta.")}


# ------------------------------------------------------------------ job diário


def _vincular_pelo_sistema(atividade: str, repasse: str, chegada: str) -> bool:
	fin = _travar_financeiro(atividade)
	if fin.status == cobranca.FINALIZADO:
		return False
	linha = _travar_repasse(atividade, repasse)
	if linha.status != AGUARDANDO_CHEGADA:
		return False
	t = _travar_transacoes([chegada]).get(chegada)
	if not t or t.repasse_atividade or not valor_igual(t.valor, linha.valor):
		return False
	t = _validar_chegada(t, linha.destino_tipo, linha.destino, atividade)
	_vincular(atividade, linha, t, SISTEMA)
	return True


def vincular_chegadas_pendentes() -> int:
	"""Job diário: fecha os "Aguardando chegada" que têm exatamente uma candidata de valor
	igual na janela, e só quando essa candidata não serve a outro pendente (aí fica ambíguo).
	Rodar de novo não muda nada: o vinculado sai da lista e a transação fica marcada."""
	pendentes = frappe.get_all(
		REPASSE,
		filters={"parenttype": DOCTYPE, "status": AGUARDANDO_CHEGADA},
		fields=["name", "parent", "destino_tipo", "destino", "valor", "data"],
		order_by="creation asc",
	)
	unicas: dict[str, str] = {}
	pedidas: dict[str, int] = {}
	for p in pendentes:
		iguais = [
			c.name
			for c in _candidatas_de_chegada(p.destino_tipo, p.destino, p.valor, p.data)
			if valor_igual(c.valor, p.valor)
		]
		for nome in iguais:
			pedidas[nome] = pedidas.get(nome, 0) + 1
		if len(iguais) == 1:
			unicas[p.name] = iguais[0]
	vinculados = 0
	for p in pendentes:
		chegada = unicas.get(p.name)
		if not chegada or pedidas.get(chegada) != 1:
			continue
		frappe.db.savepoint("repasse_chegada")
		try:
			if _vincular_pelo_sistema(p.parent, p.name, chegada):
				vinculados += 1
		except Exception:
			frappe.db.rollback(save_point="repasse_chegada")
			frappe.log_error(
				title="Chegada de repasse não vinculada (job diário)",
				message=f"atividade={p.parent} repasse={p.name} chegada={chegada}\n{frappe.get_traceback()}",
			)
	return vinculados


# ------------------------------------------------------------------ aba Pagamentos (financeiro)


def _usuarios(nomes) -> dict[str, str]:
	nomes = {n for n in nomes if n and n != SISTEMA}
	if not nomes:
		return {}
	return {
		u.name: (u.full_name or u.name)
		for u in frappe.get_all("User", filters={"name": ["in", list(nomes)]}, fields=["name", "full_name"])
	}


def _contagem_de_pagos(atividade: str) -> frappe._dict:
	return listar_numeros([atividade]).get(atividade) or frappe._dict(pagos=0, cobraveis=0, isentos=0)


def repasses_da_atividade(atividade: str) -> list[dict]:
	"""Repasses com as duas pontas no extrato. Três consultas, nenhuma por linha."""
	linhas = frappe.get_all(
		REPASSE,
		filters={"parent": atividade, "parenttype": DOCTYPE},
		fields=[
			"name",
			"destino_tipo",
			"destino",
			"transacao_saida",
			"transacao_chegada",
			"valor",
			"diferenca",
			"data",
			"status",
			"vinculado_por",
			"vinculado_em",
			"registrado_por",
			"registrado_em",
			"observacao",
		],
		order_by="idx asc, creation asc",
	)
	nomes = {n for linha in linhas for n in (linha.transacao_saida, linha.transacao_chegada) if n}
	transacoes = {
		t.name: t
		for t in frappe.get_all(
			TRANSACAO,
			filters={"name": ["in", list(nomes) or [""]]},
			fields=[
				"name",
				"data_transacao",
				"descricao",
				"descricao_reduzida",
				"valor",
				"carteira",
				"instituicao",
			],
		)
	}
	pessoas = _usuarios(
		{linha.registrado_por for linha in linhas} | {linha.vinculado_por for linha in linhas}
	)

	def ponta(nome):
		t = transacoes.get(nome) if nome else None
		if not t:
			return None
		return {
			"name": t.name,
			"data": _data_br(t.data_transacao)[:5],
			"descricao": cstr(t.descricao or t.descricao_reduzida),
			"valor": arredondar(abs(flt(t.valor))),
			"onde": t.carteira or t.instituicao or "",
		}

	return [
		{
			"name": linha.name,
			"destino_tipo": linha.destino_tipo,
			"destino": linha.destino,
			"valor": arredondar(linha.valor),
			"diferenca": arredondar(linha.diferenca),
			"data": _data_br(linha.data),
			"status": linha.status,
			"observacao": cstr(linha.observacao),
			"registrado_por": pessoas.get(linha.registrado_por, linha.registrado_por or ""),
			"vinculado_por": SISTEMA
			if linha.vinculado_por == SISTEMA
			else pessoas.get(linha.vinculado_por, linha.vinculado_por or ""),
			"saida": ponta(linha.transacao_saida),
			"chegada": ponta(linha.transacao_chegada),
		}
		for linha in linhas
	]


@frappe.whitelist(methods=["POST"])
def abrir_financeiro(atividade: str) -> dict:
	"""Fechamento, repasses e finalização da aba Pagamentos, para o financeiro."""
	exigir_financeiro(atividade)
	fin = cobranca.financeiro(atividade)
	if not fin:
		frappe.throw(_("Esta atividade não cobra pelo Gris."))
	gestor = permissoes.eh_gestor_financeiro()
	numeros = _numeros(atividade, fin)
	contagem = _contagem_de_pagos(atividade)
	repasses = repasses_da_atividade(atividade)
	aguardando = sum(1 for r in repasses if r["status"] == AGUARDANDO_CHEGADA)
	extras = frappe.db.get_value(
		DOCTYPE, atividade, ["finalizado_por", "justificativa_finalizacao"], as_dict=True
	)
	finalizado = None
	if fin.status == cobranca.FINALIZADO:
		finalizado = {
			"em": cobranca.quando(fin.finalizado_em),
			"por": _usuarios([extras.finalizado_por]).get(extras.finalizado_por, extras.finalizado_por or ""),
			"justificativa": cstr(extras.justificativa_finalizacao),
		}
	return {
		"ok": True,
		"status": fin.status,
		"titulo": _titulo(atividade),
		"eh_gestor": gestor,
		"pode_registrar": gestor and fin.status in STATUS_QUE_REPASSAM,
		"pode_desfazer": gestor and fin.status != cobranca.FINALIZADO,
		"pode_finalizar": gestor and fin.status == cobranca.ENCERRADO,
		"fechamento": {
			**numeros,
			"pagos": cint(contagem.pagos),
			"cobraveis": cint(contagem.cobraveis),
			"repasses": len(repasses),
			"vinculados": len(repasses) - aguardando,
			"aguardando": aguardando,
		},
		"carteira": carteira_de_recebimento(),
		"repasses": repasses,
		"pendencias": pendencias(fin.status, numeros["saldo"], aguardando, fin.limite_vendas),
		"encerramento": {
			"limite": cobranca.quando(fin.limite_vendas),
			"avisado": bool(fin.encerramento_avisado_em),
		},
		"finalizado": finalizado,
		"destinos": destinos_de_repasse() if gestor and fin.status in STATUS_QUE_REPASSAM else [],
	}


# ------------------------------------------------------------------ /financeiro/atividades


def listar_numeros(nomes: list[str]) -> dict[str, frappe._dict]:
	"""Pagos, cobráveis e isentos de várias atividades numa consulta (mesma regra da mensagem
	de encerramento, mais quem ainda não foi liberado com valor a pagar)."""
	if not nomes:
		return {}
	linhas = frappe.db.sql(
		"""
		SELECT
			atividade,
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s THEN valor_final ELSE 0 END), 0) AS arrecadado,
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s THEN 1 ELSE 0 END), 0) AS pagos,
			COALESCE(SUM(CASE WHEN status_pagamento = %(pago)s
				OR (removido = 0 AND status_pagamento IN (%(aguardando)s, %(cancelado)s))
				OR (removido = 0 AND status_pagamento = %(nao_liberado)s AND valor_final > 0)
				THEN 1 ELSE 0 END), 0) AS cobraveis,
			COALESCE(SUM(CASE WHEN removido = 0 AND status_pagamento = %(isento)s THEN 1 ELSE 0 END), 0) AS isentos
		FROM `tabParticipante da Atividade`
		WHERE atividade IN %(nomes)s
		GROUP BY atividade
		""",
		{
			"pago": cobranca.PAGO,
			"aguardando": cobranca.AGUARDANDO,
			"cancelado": cobranca.CANCELADO,
			"nao_liberado": cobranca.NAO_LIBERADO,
			"isento": cobranca.ISENTO,
			"nomes": tuple(nomes),
		},
		as_dict=True,
	)
	return {linha.atividade: linha for linha in linhas}


_SQL_LISTA = """
	SELECT
		f.name, f.status, f.inicio_pagamento, f.limite_vendas, f.finalizado_em,
		c.atividade AS titulo, c.inicio, c.termino,
		(
			SELECT cc.nome FROM `tabCalendario Coordenador` cc
			WHERE cc.parent = c.name AND cc.parenttype = 'Calendario'
			ORDER BY cc.idx LIMIT 1
		) AS coordenador,
		COALESCE(p.arrecadado, 0) AS arrecadado,
		COALESCE(p.pagos, 0) AS pagos,
		COALESCE(p.cobraveis, 0) AS cobraveis,
		COALESCE(r.repassado, 0) AS repassado,
		COALESCE(r.repasses, 0) AS repasses,
		COALESCE(r.aguardando, 0) AS aguardando
	FROM `tabFinanceiro da Atividade` f
	JOIN `tabCalendario` c ON c.name = f.atividade
	LEFT JOIN (
		SELECT
			atividade,
			SUM(CASE WHEN status_pagamento = %(pago)s THEN valor_final ELSE 0 END) AS arrecadado,
			SUM(CASE WHEN status_pagamento = %(pago)s THEN 1 ELSE 0 END) AS pagos,
			SUM(CASE WHEN status_pagamento = %(pago)s
				OR (removido = 0 AND status_pagamento IN (%(aguardando)s, %(cancelado)s))
				OR (removido = 0 AND status_pagamento = %(nao_liberado)s AND valor_final > 0)
				THEN 1 ELSE 0 END) AS cobraveis
		FROM `tabParticipante da Atividade`
		GROUP BY atividade
	) p ON p.atividade = f.name
	LEFT JOIN (
		SELECT
			parent,
			SUM(valor) AS repassado,
			COUNT(*) AS repasses,
			SUM(CASE WHEN status = %(aguardando_chegada)s THEN 1 ELSE 0 END) AS aguardando
		FROM `tabRepasse da Atividade`
		WHERE parenttype = %(doctype)s
		GROUP BY parent
	) r ON r.parent = f.name
	WHERE f.cobrar = 1 AND f.status IN %(status)s
	ORDER BY c.inicio DESC, f.name
"""


def periodo(inicio, termino) -> str:
	"""'27/03', '13 a 15/03' ou '30/03 a 02/04'."""
	if not inicio:
		return ""
	ini = getdate(inicio)
	fim = getdate(termino) if termino else ini
	if fim <= ini:
		return ini.strftime("%d/%m")
	if (ini.month, ini.year) == (fim.month, fim.year):
		return f"{ini.strftime('%d')} a {fim.strftime('%d/%m')}"
	return f"{ini.strftime('%d/%m')} a {fim.strftime('%d/%m')}"


def situacao(status: str, abre: str, limite: str, finalizado_em, aguardando: int) -> dict:
	"""Texto e tom da pílula da lista."""
	if status == cobranca.AGENDADO:
		return {"texto": f"Agendado · abre {abre.split(' às ')[0]}" if abre else "Agendado", "tom": "neutro"}
	if status == cobranca.RECEBENDO:
		return {"texto": f"Recebendo até {limite.split(' às ')[0]}" if limite else "Recebendo", "tom": "info"}
	if status == cobranca.ENCERRADO:
		if aguardando:
			return {"texto": "Aguardando chegada", "tom": "atencao"}
		return {"texto": "A finalizar", "tom": "atencao"}
	quando = getdate(finalizado_em).strftime("%d/%m") if finalizado_em else ""
	return {"texto": f"Finalizada em {quando}" if quando else "Finalizada", "tom": "ok"}


def _linha_da_lista(linha: frappe._dict) -> dict:
	arrecadado = arredondar(linha.arrecadado)
	repassado = arredondar(linha.repassado)
	abre = cobranca.quando(linha.inicio_pagamento)
	limite = cobranca.quando(linha.limite_vendas)
	a_mais = excedente(arrecadado, repassado)
	return {
		"periodo": periodo(linha.inicio, linha.termino),
		"situacao": situacao(linha.status, abre, limite, linha.finalizado_em, cint(linha.aguardando)),
		"arrecadado_texto": moeda(arrecadado),
		"repassado_texto": moeda(repassado),
		"saldo_texto": f"{moeda(a_mais)} a mais" if a_mais else moeda(saldo(arrecadado, repassado)),
		"excedente": a_mais,
		"name": linha.name,
		"titulo": cstr(linha.titulo),
		"status": linha.status,
		"inicio": str(linha.inicio or "")[:10],
		"termino": str(linha.termino or "")[:10],
		"coordenador": cstr(linha.coordenador),
		"abre": abre,
		"limite": limite,
		"finalizado_em": str(linha.finalizado_em or "")[:10],
		"arrecadado": arrecadado,
		"repassado": repassado,
		"saldo": saldo(arrecadado, repassado),
		"pagos": cint(linha.pagos),
		"cobraveis": cint(linha.cobraveis),
		"repasses": cint(linha.repasses),
		"aguardando": cint(linha.aguardando),
		"url": f"/calendario/atividades/{linha.name}?aba=pagamentos&de=financeiro",
	}


def listar_atividades_financeiro(aba: str | None = None) -> dict:
	"""As atividades cobradas pelo Gris, nas três abas, com os totais e os cartões do topo.

	Uma consulta agregada para tudo (participantes e repasses em subconsultas com GROUP BY):
	nenhuma consulta por atividade. Rascunho fica de fora: ainda não há o que acompanhar.
	"""
	if not permissoes.eh_do_financeiro():
		frappe.throw(_("Só o financeiro vê esta lista."), frappe.PermissionError)
	aba = aba if aba in ABAS else "recebendo"
	todos = tuple(s for grupo in ABAS.values() for s in grupo)
	linhas = frappe.db.sql(
		_SQL_LISTA,
		{
			"pago": cobranca.PAGO,
			"aguardando": cobranca.AGUARDANDO,
			"cancelado": cobranca.CANCELADO,
			"nao_liberado": cobranca.NAO_LIBERADO,
			"aguardando_chegada": AGUARDANDO_CHEGADA,
			"doctype": DOCTYPE,
			"status": todos,
		},
		as_dict=True,
	)
	hoje = getdate()
	itens = [_linha_da_lista(linha) for linha in linhas]
	por_aba = {chave: [i for i in itens if i["status"] in grupo] for chave, grupo in ABAS.items()}
	# A finalizar: a que encerrou há mais tempo primeiro. Finalizadas: a mais recente primeiro.
	por_aba["a_finalizar"].sort(key=lambda i: i["termino"])
	por_aba["finalizadas"].sort(key=lambda i: i["finalizado_em"], reverse=True)
	recebendo = [i for i in por_aba["recebendo"] if i["status"] == cobranca.RECEBENDO]
	a_repassar = [i for i in itens if i["status"] in STATUS_QUE_REPASSAM and i["saldo"] > CENTAVO]
	ano = str(hoje.year)
	finalizadas_no_ano = [i for i in por_aba["finalizadas"] if i["finalizado_em"].startswith(ano)]
	return {
		"aba": aba,
		"abas": [
			{"chave": chave, "rotulo": ROTULO_DAS_ABAS[chave], "quantas": len(por_aba[chave])}
			for chave in ABAS
		],
		"atividades": por_aba,
		"cartoes": {
			"recebendo": arredondar(sum(i["arrecadado"] for i in recebendo)),
			"recebendo_quantas": len(recebendo),
			"a_repassar": arredondar(sum(i["saldo"] for i in a_repassar)),
			"a_repassar_encerradas": sum(1 for i in a_repassar if i["status"] == cobranca.ENCERRADO),
			"a_repassar_recebendo": sum(1 for i in a_repassar if i["status"] == cobranca.RECEBENDO),
			"ano": ano,
			"finalizadas_no_ano": len(finalizadas_no_ano),
			"repassado_no_ano": arredondar(sum(i["repassado"] for i in finalizadas_no_ano)),
			"acima_do_arrecadado": sum(
				1 for i in itens if i["status"] in STATUS_QUE_REPASSAM and i["excedente"]
			),
		},
		"textos": {
			"recebendo": moeda_curta(sum(i["arrecadado"] for i in recebendo)),
			"a_repassar": moeda_curta(sum(i["saldo"] for i in a_repassar)),
			"repassado_no_ano": moeda_curta(sum(i["repassado"] for i in finalizadas_no_ano)),
		},
	}


# ------------------------------------------------------------------ proteção do documento


def conferir_repasses_intactos(doc) -> None:
	"""``validate`` do ``Financeiro da Atividade``: a tabela de repasses só muda por aqui.

	O ``save`` da configuração (``cobranca._gravar_configuracao``) marca
	``flags.preservar_repasses`` e o controller não sincroniza a tabela. Um ``save`` pelo Desk
	ou pela API REST que traga outra lista de repasses (linha nova, apagada ou alterada) é
	recusado.
	"""
	if doc.flags.preservar_repasses:
		return
	if doc.is_new():
		if doc.get("repasses"):
			frappe.throw(_("Repasses são registrados pela aba Pagamentos da página da atividade."))
		return
	campos = ("name", "transacao_saida", "transacao_chegada", "valor", "status", "destino")
	gravados = {
		r.name: tuple(cstr(r.get(c)) if c != "valor" else arredondar(r.get(c)) for c in campos)
		for r in frappe.get_all(
			REPASSE, filters={"parent": doc.name, "parenttype": DOCTYPE}, fields=list(campos)
		)
	}
	enviados = {
		cstr(r.name): tuple(cstr(r.get(c)) if c != "valor" else arredondar(r.get(c)) for c in campos)
		for r in doc.get("repasses") or []
	}
	if gravados != enviados:
		frappe.throw(_("Repasses são registrados e desfeitos pela aba Pagamentos da página da atividade."))
