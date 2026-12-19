"""Testes da cobrança da contribuição mensal por link InfinitePay.

Cobrem as três pontas do fluxo que o gestor enxerga: quais competências entram
numa cobrança, o que a baixa automática escreve no extrato quando o pagamento é
confirmado, e o recorte que garante que o responsável só vê os beneficiários
vinculados a ele.
"""

import datetime
import hashlib
from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, getdate, now_datetime

from gris.api.financeiro.cobranca_contribuicao import (
	FINALIDADE_CONTRIBUICAO,
	MENSAGEM_ATRASO,
	MENSAGEM_CONFIRMACAO,
	MENSAGEM_MES,
	MENSAGEM_SEMANAL,
	MENSAGEM_VENCIMENTO,
	ORIGEM_AUTOMATICA,
	PREFIXO_ID_TRANSACAO,
	_normalizar_competencias,
	cancelar_cobranca,
	conciliar_baixas_de_cobranca,
	emitir_cobranca,
	enviar_cobranca,
	lancar_baixa,
	montar_cobranca,
	montar_mensagem,
	on_cobranca_atualizada,
	retorno_whatsapp_cobranca,
)
from gris.api.financeiro.contribuicoes import (
	CATEGORIA_CONTRIBUICAO,
	STATUS_ATRASADO,
	STATUS_PAGO,
	apurar_associados,
	chave_mes,
	construir_meses,
)
from gris.api.financeiro.pagamentos_contribuicao import (
	STATUS_EM_ABERTO,
	competencias_pendentes,
	montar_grade_pagamentos,
)
from gris.api.financeiro.pagamentos_contribuicao import (
	apurar_associados as apurar_pagamentos,
)
from gris.api.responsavel_acesso import get_beneficiarios_associados
from gris.financeiro.doctype.cobranca_infinitepay import cobranca_infinitepay as cobranca_doctype

HOJE = datetime.date(2026, 8, 22)
VALOR = 60.0
VALOR_ATRASO = 70.0

# Apuração mês a mês de partida do contribuinte da baixa, como estaria gravada no
# Pagamento Contribuicao Mensal — é dela que a cobrança lê o que está em aberto.
# Junho saiu pelo valor de atraso porque alguém o ajustou na tela: o acréscimo é
# decisão registrada no mês, não recálculo automático da cobrança.
PAGAMENTOS_DA_BAIXA = {
	"2026-06": ("Atrasado", VALOR_ATRASO),
	"2026-07": ("Atrasado", VALOR),
	"2026-08": ("Em Aberto", VALOR),
}


def _apagar(doctype: str, filtros: dict) -> None:
	for nome in frappe.get_all(doctype, filters=filtros, pluck="name"):
		frappe.delete_doc(doctype, nome, force=True, ignore_permissions=True)


def _nome_por_cpf(cpf: str) -> str:
	"""Associado e Responsavel são nomeados pelo md5 do CPF, que também é gravado hasheado.

	Procurar pelo CPF em claro não acha nada — o nome derivado é o único jeito de
	saber se o registro do teste já existe.
	"""
	return hashlib.md5(cpf.encode("utf-8")).hexdigest()


class TestCompetenciasDaCobranca(FrappeTestCase):
	"""Seleção das competências cobradas — lógica pura, sem banco.

	A cobrança lê a mesma apuração mês a mês que a tela do contribuinte mostra
	(`pagamentos_contribuicao`, sobre o Pagamento Contribuicao Mensal): entra no
	link o que está gravado ali, e só isso.
	"""

	def setUp(self):
		self.meses = construir_meses(6, HOJE)

	def _grade(self, registros: dict):
		"""Grade a partir dos registros gravados, no formato `{"AAAA-MM": (status, valor)}`."""
		pagamentos = {
			ym: frappe._dict(
				{
					"name": f"PCM-{ym}",
					"status": status,
					"valor": valor,
					"atrasou": 0,
					"transacao_extrato": None,
				}
			)
			for ym, (status, valor) in registros.items()
		}
		return montar_grade_pagamentos(self.meses, pagamentos)

	def test_normalizar_aceita_csv_e_lista_sem_repetir(self):
		self.assertEqual(_normalizar_competencias("2026-07,2026-06,2026-07"), ["2026-06", "2026-07"])
		self.assertEqual(_normalizar_competencias(["2026-06", " 2026-05 "]), ["2026-05", "2026-06"])
		self.assertEqual(_normalizar_competencias(None), [])
		self.assertEqual(_normalizar_competencias(""), [])

	def test_normalizar_recusa_competencia_invalida(self):
		for invalida in ("2026-13", "26-07", "julho", "2026/07"):
			with self.assertRaises(frappe.ValidationError):
				_normalizar_competencias(invalida)

	def test_pendentes_listam_os_meses_com_registro_nao_quitado(self):
		grade = self._grade({chave_mes(mes): (STATUS_EM_ABERTO, VALOR) for mes in self.meses})
		pendentes = competencias_pendentes(grade)
		self.assertEqual(
			[p["ym"] for p in pendentes],
			["2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08"],
		)
		self.assertTrue(all(p["valor"] == VALOR for p in pendentes))

	def test_mes_sem_registro_gerado_nao_entra_na_cobranca(self):
		""" "Não gerado" não é dívida: sem registro no mês, não há valor apurado a cobrar."""
		grade = self._grade({"2026-07": (STATUS_ATRASADO, VALOR)})
		self.assertEqual([p["ym"] for p in competencias_pendentes(grade)], ["2026-07"])

	def test_valor_cobrado_e_o_que_esta_gravado_no_mes(self):
		"""O acréscimo de atraso é decisão registrada no mês, não recálculo da cobrança."""
		grade = self._grade(
			{"2026-06": (STATUS_ATRASADO, VALOR_ATRASO), "2026-07": (STATUS_EM_ABERTO, VALOR)}
		)
		self.assertEqual(
			[(p["ym"], p["status"], p["valor"]) for p in competencias_pendentes(grade)],
			[("2026-06", STATUS_ATRASADO, VALOR_ATRASO), ("2026-07", STATUS_EM_ABERTO, VALOR)],
		)

	def test_mes_quitado_fica_fora_da_cobranca(self):
		grade = self._grade({"2026-07": (STATUS_PAGO, VALOR)})
		self.assertNotIn("2026-07", [p["ym"] for p in competencias_pendentes(grade)])

	def test_mensagem_traz_competencias_valor_e_link_do_gris(self):
		texto = montar_mensagem(
			{
				"name": "CM-teste",
				"competencias": ["2026-06", "2026-07"],
				"valor_total": 120.0,
				"link_pagina": "https://gris.exemplo/contribuicao/abc",
			},
			"Fulano de Tal",
			contexto={
				"total": 130.0,
				"meses_anteriores": ["2026-06"],
				"total_anteriores": 70.0,
				"meses_no_prazo": 1,
				"vencimento": datetime.date(2026, 8, 10),
				"acrescimo": 10.0,
			},
		)
		self.assertIn("Fulano de Tal", texto)
		self.assertIn("Pagando até 10/08/2026: R$ 130,00 (desconto de R$ 10,00)", texto)
		self.assertIn("Depois do vencimento: R$ 140,00", texto)
		self.assertIn("1 mês anterior em aberto (06/2026), somando R$ 70,00", texto)
		# O link fica sozinho na linha, para o WhatsApp reconhecê-lo inteiro.
		self.assertIn("\nhttps://gris.exemplo/contribuicao/abc\n", texto)
		self.assertNotIn("atraso", texto.lower())

	def test_mensagem_do_mes_com_tres_meses_em_aberto(self):
		texto = montar_mensagem(
			{
				"name": "CM-teste",
				"competencias": ["2026-10", "2026-11", "2026-12"],
				"valor_total": 200.0,
				"link_pagina": "https://gris.exemplo/contribuicao/abc",
			},
			"Fulano",
			contexto={
				"total": 200.0,
				"meses_anteriores": ["2026-10", "2026-11"],
				"total_anteriores": 140.0,
				"meses_no_prazo": 1,
				"vencimento": datetime.date(2026, 12, 10),
				"acrescimo": 10.0,
			},
		)
		self.assertIn("2 meses anteriores em aberto (10/2026 e 11/2026), somando R$ 140,00", texto)
		self.assertIn("Depois do vencimento: R$ 210,00", texto)

	def test_mensagem_do_mes_sem_mes_no_prazo_nao_fala_de_desconto(self):
		texto = montar_mensagem(
			{
				"name": "CM-teste",
				"competencias": ["2026-06"],
				"valor_total": 70.0,
				"link_pagina": "https://gris.exemplo/contribuicao/abc",
			},
			"Fulano",
			contexto={
				"total": 70.0,
				"meses_anteriores": ["2026-06"],
				"total_anteriores": 70.0,
				"meses_no_prazo": 0,
				"vencimento": datetime.date(2026, 8, 10),
				"acrescimo": 10.0,
			},
		)
		self.assertIn("Valor em aberto: R$ 70,00", texto)
		self.assertNotIn("desconto", texto)

	def test_nenhuma_mensagem_leva_o_dominio_da_infinitepay(self):
		dados = {
			"name": "CM-teste",
			"competencias": ["2026-07"],
			"valor_total": 60.0,
			"link_pagamento": "https://checkout.infinitepay.io/x",
			"link_pagina": "https://gris.exemplo/contribuicao/abc",
		}
		contexto = {"total": 60.0, "vencimento": datetime.date(2026, 8, 10), "acrescimo": 10.0}
		for tipo in (
			MENSAGEM_MES,
			MENSAGEM_VENCIMENTO,
			MENSAGEM_ATRASO,
			MENSAGEM_SEMANAL,
			MENSAGEM_CONFIRMACAO,
		):
			texto = montar_mensagem(dados, "Fulano", tipo=tipo, contexto=contexto)
			self.assertNotIn("infinitepay", texto.lower(), tipo)
			self.assertIn("https://gris.exemplo/contribuicao/abc", texto, tipo)

	def test_mensagens_por_tipo(self):
		dados = {
			"name": "CM-teste",
			"competencias": ["2026-07"],
			"valor_total": 60.0,
			"link_pagina": "https://gris.exemplo/contribuicao/abc",
		}
		no_prazo = {"total": 60.0, "acrescimo": 10.0, "meses_no_prazo": 1}
		vencido = {"total": 70.0, "acrescimo": 10.0, "meses_no_prazo": 0}
		vencimento = montar_mensagem(dados, "F", tipo=MENSAGEM_VENCIMENTO, contexto=no_prazo)
		self.assertIn("vence hoje", vencimento)
		self.assertIn("R$ 10,00 de desconto", vencimento)
		self.assertIn("venceu ontem", montar_mensagem(dados, "F", tipo=MENSAGEM_ATRASO, contexto=vencido))
		self.assertIn("segue em aberto", montar_mensagem(dados, "F", tipo=MENSAGEM_SEMANAL, contexto=vencido))
		for tipo in (MENSAGEM_MES, MENSAGEM_VENCIMENTO, MENSAGEM_ATRASO, MENSAGEM_SEMANAL):
			for contexto in (no_prazo, vencido):
				texto = montar_mensagem(dados, "F", tipo=tipo, contexto=contexto)
				self.assertNotIn("atraso", texto.lower(), tipo)
				self.assertNotIn("acréscimo", texto.lower(), tipo)


class TestBaixaDaCobranca(FrappeTestCase):
	"""Do pagamento confirmado ao mês quitado na apuração."""

	CPF = "99000000001"

	def setUp(self):
		self.associado = self._criar_associado()
		_apagar("Cobranca Infinitepay", {"associado": self.associado})
		_apagar("Transacao Extrato Geral", {"beneficiario": self.associado})
		# Vendas importadas não têm dono: a que sobra de um teste vira candidata no seguinte.
		_apagar("Transacao Extrato Geral", {"id": ["like", "pix-teste-%"]})
		frappe.db.set_single_value("Configuracao infinitepay", "handle", "grupo-teste")
		# A apuração cobra o valor de atraso do mês vencido: o teste fixa os dois
		# valores para não depender do que estiver configurado no site.
		frappe.db.set_single_value(
			"Configuracoes Contribuicao Mensal",
			{"valor_base": VALOR, "valor_atraso": VALOR_ATRASO, "dia_vencimento": 10},
		)
		self._gerar_pagamentos()

	def _gerar_pagamentos(self, registros: dict | None = None) -> None:
		"""Grava a apuração mês a mês que a tela mostra e a cobrança lê."""
		_apagar("Pagamento Contribuicao Mensal", {"associado": self.associado})
		for ym, (status, valor) in (registros if registros is not None else PAGAMENTOS_DA_BAIXA).items():
			frappe.get_doc(
				{
					"doctype": "Pagamento Contribuicao Mensal",
					"associado": self.associado,
					"mes_de_referencia": f"{ym}-01",
					"status": status,
					"valor": valor,
				}
			).insert(ignore_permissions=True)

	def _criar_associado(self) -> str:
		nome = _nome_por_cpf(self.CPF)
		if frappe.db.exists("Associado", nome):
			return nome
		doc = frappe.get_doc(
			{
				"doctype": "Associado",
				"cpf": self.CPF,
				"nome_completo": "Beneficiário de Teste",
				"data_de_nascimento": "2015-01-01",
				"categoria": "Beneficiário",
				"status_no_grupo": "Ativo",
				"status_cobranca": "Ativo",
				"valor_contribuicao": VALOR,
				"inicio_do_pagamento": "2026-01-01",
				"telefone_cobranca": "11999990000",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _sem_rede(self):
		"""Substitui a chamada à InfinitePay do `after_insert` por um link falso."""
		resposta = mock.Mock()
		resposta.json.return_value = {"checkout_url": "https://pag.exemplo/teste"}
		resposta.raise_for_status.return_value = None
		return mock.patch.object(cobranca_doctype.requests, "post", return_value=resposta)

	def _criar_cobranca(
		self,
		competencias: str,
		status: str = "Pendente",
		paid_amount: int = 0,
		preco: float = VALOR,
		sufixo: str = "",
		**campos,
	):
		"""Cobrança gravada sem sair para a rede, com um item por competência."""
		with self._sem_rede():
			doc = frappe.get_doc(
				{
					"doctype": "Cobranca Infinitepay",
					"order_nsu": f"CM-teste-{competencias.replace(',', '-')}-{status}{sufixo}",
					"status": status,
					"finalidade": FINALIDADE_CONTRIBUICAO,
					"associado": self.associado,
					"competencias": competencias,
					"paid_amount": paid_amount,
					"itens": [
						{
							"descricao": f"Contribuição {ym}",
							"quantidade": 1,
							"preco": preco,
							"competencia": f"{ym}-01",
						}
						for ym in competencias.split(",")
					],
					**campos,
				}
			)
			doc.insert(ignore_permissions=True)
		doc.reload()
		return doc

	def test_baixa_lanca_credito_de_contribuicao_no_extrato(self):
		cobranca = self._criar_cobranca("2026-06,2026-07", status="Pago", paid_amount=12000)
		nome_transacao = lancar_baixa(cobranca)

		transacao = frappe.get_doc("Transacao Extrato Geral", nome_transacao)
		self.assertEqual(transacao.debito_credito, "Crédito")
		self.assertEqual(transacao.categoria, CATEGORIA_CONTRIBUICAO)
		self.assertEqual(transacao.beneficiario, self.associado)
		self.assertEqual(float(transacao.valor), 120.0)
		# A competência mais antiga cobrada é a que ancora a apuração; o crédito
		# que sobra quita as seguintes.
		self.assertEqual(getdate(transacao.mes_competencia), datetime.date(2026, 6, 1))
		self.assertEqual(
			frappe.db.get_value("Cobranca Infinitepay", cobranca.name, "transacao_extrato"),
			nome_transacao,
		)

	def test_baixa_e_idempotente(self):
		cobranca = self._criar_cobranca("2026-06", status="Pago", paid_amount=6000)
		primeira = lancar_baixa(cobranca)
		cobranca.reload()
		segunda = lancar_baixa(cobranca)

		self.assertEqual(primeira, segunda)
		self.assertEqual(primeira, f"{PREFIXO_ID_TRANSACAO}{cobranca.name}")
		self.assertEqual(frappe.db.count("Transacao Extrato Geral", {"beneficiario": self.associado}), 1)

	def test_link_do_dia_1_pago_depois_do_vencimento_fica_pago_em_atraso(self):
		# Julho já está Atrasado na hora do pagamento; o item da cobrança nasceu em dia.
		cobranca = self._criar_cobranca("2026-07", status="Pago", paid_amount=6000)
		lancar_baixa(cobranca)
		pagamento = frappe.db.get_value(
			"Pagamento Contribuicao Mensal",
			{"associado": self.associado, "mes_de_referencia": "2026-07-01"},
			["status", "atrasou"],
			as_dict=True,
		)
		self.assertEqual(pagamento.status, "Pago")
		self.assertEqual(pagamento.atrasou, 1)

	def test_link_antigo_pago_por_valor_menor_quita_e_registra_a_diferenca(self):
		# Junho vale 70 na hora do pagamento, mas o link foi emitido por 60.
		cobranca = self._criar_cobranca("2026-06", status="Pago", paid_amount=6000, preco=VALOR)
		lancar_baixa(cobranca)
		pagamento = frappe.db.get_value(
			"Pagamento Contribuicao Mensal",
			{"associado": self.associado, "mes_de_referencia": "2026-06-01"},
			["status", "atrasou", "diferenca_nao_cobrada"],
			as_dict=True,
		)
		self.assertEqual(pagamento.status, "Pago")
		self.assertEqual(pagamento.atrasou, 1)
		self.assertEqual(pagamento.diferenca_nao_cobrada, 10)
		grade = apurar_pagamentos([self.associado], 6, HOJE)[0]
		linha = next(item for item in grade["linhas"] if item["ym"] == "2026-06")
		self.assertEqual(linha["diferenca_nao_cobrada"], 10)

	def test_pagamento_pelo_valor_devido_nao_registra_diferenca(self):
		cobranca = self._criar_cobranca("2026-06", status="Pago", paid_amount=7000, preco=VALOR_ATRASO)
		lancar_baixa(cobranca)
		self.assertEqual(
			frappe.db.get_value(
				"Pagamento Contribuicao Mensal",
				{"associado": self.associado, "mes_de_referencia": "2026-06-01"},
				"diferenca_nao_cobrada",
			),
			0,
		)

	def test_handler_ignora_cobranca_que_nao_foi_paga(self):
		cobranca = self._criar_cobranca("2026-06", status="Pendente")
		on_cobranca_atualizada(cobranca)
		self.assertEqual(frappe.db.count("Transacao Extrato Geral", {"beneficiario": self.associado}), 0)

	def test_handler_ignora_cobranca_avulsa(self):
		cobranca = self._criar_cobranca("2026-06", status="Pendente")
		cobranca.finalidade = "Avulsa"
		cobranca.status = "Pago"
		cobranca.paid_amount = 6000
		on_cobranca_atualizada(cobranca)
		self.assertEqual(frappe.db.count("Transacao Extrato Geral", {"beneficiario": self.associado}), 0)

	def test_confirmacao_de_pagamento_da_baixa_pelo_doc_event(self):
		"""O caminho real: o webhook salva a cobrança como Paga e o extrato recebe o crédito.

		Nenhuma chamada explícita a `lancar_baixa` aqui — quem dispara é o
		`on_update` registrado em `doc_events`.
		"""
		cobranca = self._criar_cobranca("2026-06", status="Pendente")
		self.assertEqual(frappe.db.count("Transacao Extrato Geral", {"beneficiario": self.associado}), 0)

		cobranca.status = "Pago"
		cobranca.paid_amount = 6000
		with self._sem_rede():
			cobranca.save(ignore_permissions=True)

		self.assertEqual(frappe.db.count("Transacao Extrato Geral", {"beneficiario": self.associado}), 1)
		self.assertTrue(frappe.db.get_value("Cobranca Infinitepay", cobranca.name, "transacao_extrato"))

	def test_pagamento_quita_o_mes_atrasado_na_apuracao(self):
		antes = apurar_associados([self.associado], 6, HOJE)[0]
		situacao_antes = {linha["ym"]: linha["status"] for linha in antes["linhas"]}
		self.assertEqual(situacao_antes["2026-06"], STATUS_ATRASADO)
		self.assertEqual(situacao_antes["2026-07"], STATUS_ATRASADO)

		# Dois meses vencidos custam o valor de atraso, não o valor em dia.
		total = round(2 * VALOR_ATRASO * 100)
		cobranca = self._criar_cobranca(
			"2026-06,2026-07", status="Pago", paid_amount=total, preco=VALOR_ATRASO
		)
		lancar_baixa(cobranca)

		depois = apurar_associados([self.associado], 6, HOJE)[0]
		situacao_depois = {linha["ym"]: linha["status"] for linha in depois["linhas"]}
		self.assertEqual(situacao_depois["2026-06"], STATUS_PAGO)
		self.assertEqual(situacao_depois["2026-07"], STATUS_PAGO)
		self.assertEqual(depois["total_recebido"], 2 * VALOR_ATRASO)

	def test_pagamento_do_valor_em_dia_quita_o_mes_atrasado(self):
		"""Pagar 60 num mês já vencido fecha o mês: o acréscimo é o que se cobra."""
		cobranca = self._criar_cobranca("2026-06", status="Pago", paid_amount=int(VALOR * 100))
		lancar_baixa(cobranca)

		depois = apurar_associados([self.associado], 6, HOJE)[0]
		junho = next(linha for linha in depois["linhas"] if linha["ym"] == "2026-06")
		self.assertEqual(junho["status"], STATUS_PAGO)
		self.assertEqual(junho["esperado"], VALOR_ATRASO)
		self.assertEqual(junho["falta"], 0.0)
		self.assertTrue(junho["quitado_sem_acrescimo"])

	def test_montar_cobranca_recusa_competencia_ja_quitada(self):
		cobranca = self._criar_cobranca("2026-06", status="Pago", paid_amount=int(VALOR * 100))
		lancar_baixa(cobranca)

		with self.assertRaises(frappe.ValidationError), self._sem_rede():
			montar_cobranca(self.associado, "2026-06", meses=6)

	def test_baixa_declara_os_meses_e_marca_os_pagamentos_como_pagos(self):
		"""A baixa detalha quanto quitou de cada mês, e a tela do gestor enxerga isso.

		A tela do gestor e o MCP leem o `Pagamento Contribuicao Mensal`; sem o
		detalhamento a baixa só aparecia na apuração pelas transações.

		Aqui os registros do mês nem existem — é o caso da cobrança emitida antes de
		o registro ser gerado: quem os cria, já quitados, é a própria baixa.
		"""
		self._gerar_pagamentos({})
		cobranca = self._criar_cobranca(
			"2026-06,2026-07", status="Pago", paid_amount=14500, preco=VALOR_ATRASO, capture_method="pix"
		)
		transacao = frappe.get_doc("Transacao Extrato Geral", lancar_baixa(cobranca))

		# O valor é o cobrado; o que passar disso (juros de parcelamento) fica fora.
		self.assertEqual(float(transacao.valor), 2 * VALOR_ATRASO)
		self.assertEqual(transacao.metodo, "Pix")
		self.assertEqual(
			[(getdate(d.mes_referencia), float(d.valor)) for d in transacao.competencias_contribuicao],
			[(datetime.date(2026, 6, 1), VALOR_ATRASO), (datetime.date(2026, 7, 1), VALOR_ATRASO)],
		)
		pagamentos = frappe.get_all(
			"Pagamento Contribuicao Mensal",
			filters={"associado": self.associado},
			fields=["mes_de_referencia", "status", "transacao_extrato"],
			order_by="mes_de_referencia asc",
		)
		self.assertEqual(
			[(getdate(p.mes_de_referencia), p.status, p.transacao_extrato) for p in pagamentos],
			[
				(datetime.date(2026, 6, 1), "Pago", transacao.name),
				(datetime.date(2026, 7, 1), "Pago", transacao.name),
			],
		)

	def test_link_antigo_pago_depois_do_mes_quitado_entra_como_credito(self):
		"""O mês já quitado por outro pagamento não é declarado de novo pela baixa."""
		primeira = self._criar_cobranca("2026-06", status="Pago", paid_amount=6000, sufixo="-a")
		lancar_baixa(primeira)

		# Gravada já como Paga, a cobrança dispara a baixa pelo `on_update`.
		with mock.patch.object(frappe, "log_error") as log_error:
			antiga = self._criar_cobranca("2026-06", status="Pago", paid_amount=6000, sufixo="-b")
			nome = lancar_baixa(antiga)

		transacao = frappe.get_doc("Transacao Extrato Geral", nome)
		self.assertEqual(transacao.competencias_contribuicao, [])
		self.assertEqual(getdate(transacao.mes_competencia), datetime.date(2026, 6, 1))
		log_error.assert_called_once()

	def test_emitir_cobranca_substitui_a_pendente_anterior(self):
		with self._sem_rede():
			primeira = emitir_cobranca(self.associado, "2026-06", meses=12)
		# As duas emissões caem no mesmo segundo; o order_nsu (que dá nome) precisa diferir.
		with (
			self._sem_rede(),
			mock.patch(
				"gris.api.financeiro.cobranca_contribuicao._proximo_order_nsu",
				return_value="CM-teste-segunda",
			),
		):
			segunda = emitir_cobranca(self.associado, "2026-06,2026-07", meses=12, origem=ORIGEM_AUTOMATICA)

		self.assertEqual(segunda["substituidas"], [primeira["name"]])
		self.assertEqual(
			frappe.db.get_value("Cobranca Infinitepay", primeira["name"], "status"), "Substituída"
		)
		emitida = frappe.get_doc("Cobranca Infinitepay", segunda["name"])
		self.assertEqual(emitida.origem, ORIGEM_AUTOMATICA)
		self.assertEqual(
			[(getdate(i.competencia), i.em_atraso) for i in emitida.itens],
			[(datetime.date(2026, 6, 1), 1), (datetime.date(2026, 7, 1), 1)],
		)

	def test_cancelar_so_vale_para_a_pendente(self):
		with self._sem_rede():
			cobranca = emitir_cobranca(self.associado, "2026-06", meses=12)

		resultado = cancelar_cobranca(cobranca["name"])

		self.assertEqual(resultado["status_anterior"], "Pendente")
		self.assertEqual(frappe.db.get_value("Cobranca Infinitepay", cobranca["name"], "status"), "Cancelada")
		# Só a pendente pode ser cancelada; a que não existe é recusada.
		with self.assertRaises(frappe.ValidationError):
			cancelar_cobranca(cobranca["name"])
		with self.assertRaises(frappe.DoesNotExistError):
			cancelar_cobranca("CM-nao-existe")

	def test_envio_registra_o_resultado_na_cobranca(self):
		cobranca = self._criar_cobranca("2026-06")

		with mock.patch("gris.utils.whatsapp.enviar_texto") as enviar:
			resultado = enviar_cobranca(cobranca.name, lembrete=True)
		enviar.assert_called_once()
		self.assertTrue(resultado["enviado"])
		registrado = frappe.db.get_value(
			"Cobranca Infinitepay",
			cobranca.name,
			["ultimo_envio_whatsapp", "lembretes_enviados", "resultado_ultimo_envio"],
			as_dict=True,
		)
		self.assertTrue(registrado.ultimo_envio_whatsapp)
		self.assertEqual(registrado.lembretes_enviados, 1)
		self.assertIn("Lembrete", registrado.resultado_ultimo_envio)

		frappe.db.set_value("Associado", self.associado, "telefone_cobranca", "")
		frappe.db.set_value("Cobranca Infinitepay", cobranca.name, "customer_phone", "")
		try:
			resultado = enviar_cobranca(cobranca.name)
		finally:
			frappe.db.set_value("Associado", self.associado, "telefone_cobranca", "11999990000")
		self.assertFalse(resultado["enviado"])
		self.assertIn(
			"Não enviado",
			frappe.db.get_value("Cobranca Infinitepay", cobranca.name, "resultado_ultimo_envio"),
		)

	def test_retorno_da_fila_registra_o_desfecho(self):
		"""A mensagem do mês que não sai da fila perde o carimbo e o job tenta de novo."""
		cobranca = self._criar_cobranca("2026-06")
		frappe.db.set_value("Cobranca Infinitepay", cobranca.name, "ultimo_envio_whatsapp", now_datetime())

		retorno_whatsapp_cobranca(cobranca.name, {"enviado": False, "erro": "Número não existe."})

		registrado = frappe.db.get_value(
			"Cobranca Infinitepay",
			cobranca.name,
			["ultimo_envio_whatsapp", "resultado_ultimo_envio"],
			as_dict=True,
		)
		self.assertFalse(registrado.ultimo_envio_whatsapp)
		self.assertIn("Número não existe", registrado.resultado_ultimo_envio)

		retorno_whatsapp_cobranca(cobranca.name, {"enviado": True, "numero": "11999990000"})
		self.assertEqual(
			frappe.db.get_value("Cobranca Infinitepay", cobranca.name, "resultado_ultimo_envio"),
			"Enviado para 11999990000.",
		)

	def test_lembrete_que_nao_sai_nao_desfaz_o_carimbo(self):
		cobranca = self._criar_cobranca("2026-06")
		frappe.db.set_value(
			"Cobranca Infinitepay",
			cobranca.name,
			{"ultimo_envio_whatsapp": now_datetime(), "lembretes_enviados": 1},
		)

		retorno_whatsapp_cobranca(cobranca.name, {"enviado": False, "erro": "Cancelada."})

		self.assertTrue(frappe.db.get_value("Cobranca Infinitepay", cobranca.name, "ultimo_envio_whatsapp"))

	def test_envio_entra_na_fila_com_prazo_e_retorno(self):
		cobranca = self._criar_cobranca("2026-06")

		with mock.patch("gris.utils.whatsapp.enviar_texto") as enviar:
			resultado = enviar_cobranca(cobranca.name, manual=True)

		self.assertTrue(resultado["na_fila"])
		kwargs = enviar.call_args.kwargs
		self.assertEqual(kwargs["retorno"], "cobranca")
		self.assertEqual(kwargs["referencia"], ("Cobranca Infinitepay", cobranca.name))
		self.assertEqual(kwargs["prioridade"], 10)
		self.assertIn(
			"fila", frappe.db.get_value("Cobranca Infinitepay", cobranca.name, "resultado_ultimo_envio")
		)

	# ── conciliação com o fechamento importado ──

	def _instituicao_infinitepay(self) -> None:
		if not frappe.db.exists("Instituicao Financeira", "Infinitepay"):
			frappe.get_doc({"doctype": "Instituicao Financeira", "nome": "Infinitepay"}).insert(
				ignore_permissions=True
			)

	def _venda_importada(
		self, id_venda: str, valor: float, data: datetime.date | None = None, **campos
	) -> str:
		"""A mesma venda como o fechamento da InfinitePay a grava: fonte Sistema, sem dono."""
		from gris.financeiro.doctype.transacao_extrato_geral.transacao_extrato_geral import (
			criar_transacao_de_sistema,
		)

		self._instituicao_infinitepay()
		_apagar("Transacao Extrato Geral", {"id": id_venda})
		return criar_transacao_de_sistema(
			{
				"id": id_venda,
				"descricao": "Pagamento em PIX de FULANO",
				"debito_credito": "Crédito",
				"valor": valor,
				"data_transacao": data or getdate(),
				"instituicao": "Infinitepay",
				"categoria": CATEGORIA_CONTRIBUICAO,
				**campos,
			}
		).name

	def _pix_importado(self, id_venda: str, horario: str) -> str:
		"""PIX de R$ 60 vindo do extrato bancário, com o horário gravado na importação.

		Os testes usam datas de 2031 para não achar lançamento real do site.
		"""
		return self._venda_importada(
			f"pix-teste-{id_venda}", 60.0, getdate(horario), timestamp_transacao=horario, metodo="Pix"
		)

	def _baixa_pix(self, sufixo: str, dia: str) -> str:
		"""Baixa de R$ 60 paga por PIX no dia informado.

		O NSU do webhook é preenchido e não bate com o `id` da venda, como acontece
		com todo PIX: a venda importada traz o identificador do extrato bancário.
		"""
		cobranca = self._criar_cobranca(
			"2026-06",
			status="Pago",
			paid_amount=6000,
			sufixo=f"-{sufixo}",
			preco=60.0,
			transaction_nsu=f"nsu-webhook-{sufixo}",
			capture_method="pix",
		)
		baixa = lancar_baixa(cobranca)
		frappe.db.set_value("Transacao Extrato Geral", baixa, "data_transacao", dia)
		return baixa

	def _fuso_de_sao_paulo(self):
		return mock.patch("frappe.utils.data.get_system_timezone", return_value="America/Sao_Paulo")

	def _par(self, venda: str) -> str | None:
		return frappe.db.get_value("Transacao Extrato Geral", venda, "transacao_conciliada")

	def _baixa_paga(self, competencias: str, sufixo: str, transaction_nsu: str = "") -> str:
		cobranca = self._criar_cobranca(
			competencias, status="Pago", paid_amount=6000, sufixo=sufixo, transaction_nsu=transaction_nsu
		)
		return lancar_baixa(cobranca)

	def _situacao(self, nome: str) -> tuple:
		return frappe.db.get_value(
			"Transacao Extrato Geral", nome, ["status_conciliacao", "excluir_do_total"]
		)

	def test_concilia_pelo_transaction_nsu_e_mantem_a_baixa(self):
		baixa = self._baixa_paga("2026-06", "-nsu", transaction_nsu="nsu-teste-0001")
		# Cartão: a importação traz o valor líquido da taxa.
		venda = self._venda_importada("nsu-teste-0001", 57.3, add_days(getdate(), -1))

		resultado = conciliar_baixas_de_cobranca()

		self.assertGreaterEqual(resultado["conciliadas"], 1)
		self.assertEqual(self._situacao(baixa), ("Conciliada", 0))
		self.assertEqual(self._situacao(venda), ("Conciliada", 1))
		self.assertEqual(frappe.db.get_value("Transacao Extrato Geral", venda, "transacao_conciliada"), baixa)

	def test_sem_nsu_concilia_quando_ha_uma_so_venda_candidata(self):
		baixa = self._baixa_paga("2026-06", "-pix")
		venda = self._venda_importada("pix-teste-0001", 60.0)

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._situacao(baixa), ("Conciliada", 0))
		self.assertEqual(self._situacao(venda), ("Conciliada", 1))

	def test_sem_nsu_nao_concilia_na_duvida(self):
		"""Duas vendas de mesmo valor no mesmo dia para uma baixa só: fica para o gestor."""
		baixa = self._baixa_paga("2026-06", "-duvida")
		primeira = self._venda_importada("pix-teste-0002", 60.0)
		segunda = self._venda_importada("pix-teste-0003", 60.0)

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._situacao(baixa), ("Não conciliada", 0))
		self.assertEqual(self._situacao(primeira), ("Não conciliada", 0))
		self.assertEqual(self._situacao(segunda), ("Não conciliada", 0))

	def test_sem_nsu_prefere_a_venda_de_valor_exato(self):
		"""Outra venda do dia dentro da margem da taxa não pode travar o PIX de valor exato."""
		baixa = self._baixa_paga("2026-06", "-exato")
		venda = self._venda_importada("pix-teste-0004", 60.0)
		# Venda da lojinha no mesmo dia, dentro da margem de 6% sobre R$ 60.
		outra = self._venda_importada("pix-teste-0005", 57.5)

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._situacao(baixa), ("Conciliada", 0))
		self.assertEqual(self._situacao(venda), ("Conciliada", 1))
		self.assertEqual(self._situacao(outra), ("Não conciliada", 0))

	def test_concilia_pix_de_mesmo_valor_em_dias_vizinhos(self):
		"""O caso de dezembro/2026: vários PIX de R$ 60 por dia, vários dias seguidos."""
		por_dia = {"2031-08-03": 2, "2031-08-04": 1, "2031-08-05": 3, "2031-08-06": 1}
		baixas, vendas = {}, {}
		for dia, quantidade in por_dia.items():
			baixas[dia] = {self._baixa_pix(f"viz-{dia}-{i}", dia) for i in range(quantidade)}
			vendas[dia] = [
				self._pix_importado(f"viz-venda-{dia}-{i}", f"{dia} 1{i}:20:00") for i in range(quantidade)
			]

		conciliar_baixas_de_cobranca()

		for dia in por_dia:
			self.assertEqual({self._par(venda) for venda in vendas[dia]}, baixas[dia])
			self.assertEqual({self._situacao(venda) for venda in vendas[dia]}, {("Conciliada", 1)})
			self.assertEqual({self._situacao(baixa) for baixa in baixas[dia]}, {("Conciliada", 0)})

	def test_pix_da_noite_gravado_em_utc_casa_com_a_baixa_da_vespera(self):
		"""Pago às 22h15 de 03/08, o PIX em UTC aparece à 1h15 de 04/08."""
		baixa_noite = self._baixa_pix("utc-noite", "2031-08-03")
		baixa_dia_seguinte = self._baixa_pix("utc-dia", "2031-08-04")
		venda_noite = self._pix_importado("utc-venda-noite", "2031-08-04 01:15:00")
		venda_dia_seguinte = self._pix_importado("utc-venda-dia", "2031-08-04 18:00:00")

		with self._fuso_de_sao_paulo():
			conciliar_baixas_de_cobranca()

		self.assertEqual(self._par(venda_noite), baixa_noite)
		self.assertEqual(self._par(venda_dia_seguinte), baixa_dia_seguinte)

	def test_pix_da_madrugada_gravado_em_hora_local_casa_no_proprio_dia(self):
		"""Nem toda importação grava em UTC: a data gravada também vale."""
		baixa = self._baixa_pix("local", "2031-08-04")
		venda = self._pix_importado("local-venda", "2031-08-04 00:40:00")

		with self._fuso_de_sao_paulo():
			conciliar_baixas_de_cobranca()

		self.assertEqual(self._par(venda), baixa)

	def test_dia_ambiguo_fica_na_fila_sem_travar_os_vizinhos(self):
		"""Um PIX avulso de mesmo valor só deixa em dúvida o dia em que caiu."""
		baixa_certa = self._baixa_pix("amb-certa", "2031-08-03")
		venda_certa = self._pix_importado("amb-venda-certa", "2031-08-03 12:00:00")
		baixa_duvida = self._baixa_pix("amb-duvida", "2031-08-04")
		vendas_duvida = [
			self._pix_importado(f"amb-venda-duvida-{i}", f"2031-08-04 1{i}:00:00") for i in range(2)
		]

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._par(venda_certa), baixa_certa)
		for nome in (baixa_duvida, *vendas_duvida):
			self.assertEqual(self._situacao(nome), ("Não conciliada", 0))

	def test_webhook_atrasado_casa_pela_janela_de_dias(self):
		baixa = self._baixa_pix("atraso", "2031-08-05")
		venda = self._pix_importado("atraso-venda", "2031-08-03 12:00:00")
		# Outra venda qualquer: mostra que a importação já chegou até o dia da baixa.
		self._venda_importada("pix-teste-atraso-outra", 15.0, getdate("2031-08-05"))

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._par(venda), baixa)

	def test_bloco_com_mais_vendas_que_baixas_fica_na_fila(self):
		"""Baixa sem venda no dia e duas candidatas na janela: não há como escolher."""
		baixa = self._baixa_pix("bloco", "2031-08-05")
		vendas = [
			self._pix_importado("bloco-venda-1", "2031-08-04 12:00:00"),
			self._pix_importado("bloco-venda-2", "2031-08-06 12:00:00"),
		]

		conciliar_baixas_de_cobranca()

		for nome in (baixa, *vendas):
			self.assertEqual(self._situacao(nome), ("Não conciliada", 0))

	def test_baixa_posterior_a_importacao_nao_toma_pix_de_outra_pessoa(self):
		"""A venda dela ainda não foi importada; a candidata é um PIX avulso da véspera."""
		baixa = self._baixa_pix("futura", "2031-08-05")
		avulso = self._pix_importado("futura-avulso", "2031-08-04 12:00:00")

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._situacao(baixa), ("Não conciliada", 0))
		self.assertEqual(self._situacao(avulso), ("Não conciliada", 0))

	def test_baixa_pix_nao_casa_com_venda_de_cartao(self):
		baixa = self._baixa_pix("cartao", "2031-08-04")
		cartao = self._venda_importada("pix-teste-cartao", 57.5, getdate("2031-08-04"), metodo="Cartão")

		conciliar_baixas_de_cobranca()

		self.assertEqual(self._situacao(baixa), ("Não conciliada", 0))
		self.assertEqual(self._situacao(cartao), ("Não conciliada", 0))

	def test_conciliacao_roda_todo_dia(self):
		"""A baixa que chega depois da importação não pode esperar a próxima importação."""
		from gris import hooks

		self.assertIn(
			"gris.api.financeiro.cobranca_contribuicao.conciliar_baixas_de_cobranca",
			hooks.scheduler_events["daily"],
		)

	def test_montar_cobranca_cria_um_item_por_competencia(self):
		with self._sem_rede():
			resultado = montar_cobranca(self.associado, "2026-06,2026-07", meses=12)

		emitida = frappe.get_doc("Cobranca Infinitepay", resultado["name"])
		self.assertEqual(emitida.finalidade, FINALIDADE_CONTRIBUICAO)
		self.assertEqual(emitida.associado, self.associado)
		self.assertEqual(emitida.competencias, "2026-06,2026-07")
		self.assertEqual(len(emitida.itens), 2)
		# Cada mês entra pelo valor que está gravado nele, não por um valor recalculado.
		self.assertEqual(resultado["valor_total"], VALOR_ATRASO + VALOR)

	def test_montar_cobranca_recusa_mes_sem_registro_gerado(self):
		"""Só se cobra o que a apuração mês a mês mostra em aberto no período."""
		self._gerar_pagamentos({"2026-06": ("Em Aberto", VALOR)})

		with self.assertRaises(frappe.ValidationError), self._sem_rede():
			montar_cobranca(self.associado, "2026-06,2026-07", meses=12)


class TestCompetenciasOferecidasParaCobrar(FrappeTestCase):
	"""O que a aba "Cobrar pela InfinitePay" oferece.

	São os meses que a apuração mês a mês mostra em aberto, dentro da janela que
	a tela está apurando — nem um mês além dela, nem um mês que a tela dá por
	pago, nem um mês que a tela mostra como "Não gerado".

	Os meses são relativos a hoje de propósito: a janela apurada conta do mês
	corrente para trás, e uma data fixa deixaria o teste verde só até virar o ano.
	"""

	CPF = "99000000002"

	def setUp(self):
		self.associado = _nome_por_cpf(self.CPF)
		if not frappe.db.exists("Associado", self.associado):
			frappe.get_doc(
				{
					"doctype": "Associado",
					"cpf": self.CPF,
					"nome_completo": "Beneficiário da Janela",
					"data_de_nascimento": "2015-01-01",
					"categoria": "Beneficiário",
					"status_no_grupo": "Ativo",
					"status_cobranca": "Ativo",
					"valor_contribuicao": VALOR,
				}
			).insert(ignore_permissions=True)
		_apagar("Pagamento Contribuicao Mensal", {"associado": self.associado})

		# Do mês corrente (índice 0) para trás.
		primeiro_do_mes = getdate().replace(day=1)
		self.meses = [chave_mes(getdate(add_months(primeiro_do_mes, -n))) for n in range(4)]
		for ym in self.meses:
			self._gravar_mes(ym, "Em Aberto")

	def _gravar_mes(self, ym: str, status: str) -> None:
		frappe.get_doc(
			{
				"doctype": "Pagamento Contribuicao Mensal",
				"associado": self.associado,
				"mes_de_referencia": f"{ym}-01",
				"status": status,
				"valor": VALOR,
			}
		).insert(ignore_permissions=True)

	def _oferecidos(self, meses: int) -> list[str]:
		from gris.api.financeiro.cobranca_contribuicao import get_situacao_para_cobranca

		return [p["ym"] for p in get_situacao_para_cobranca(self.associado, meses)["pendentes"]]

	def test_so_entram_os_meses_da_janela_apurada(self):
		self.assertEqual(self._oferecidos(2), sorted(self.meses[:2]))
		self.assertEqual(self._oferecidos(4), sorted(self.meses))

	def test_mes_dado_como_pago_no_mes_a_mes_nao_e_oferecido(self):
		pago = self.meses[1]
		frappe.db.set_value(
			"Pagamento Contribuicao Mensal",
			{"associado": self.associado, "mes_de_referencia": f"{pago}-01"},
			"status",
			"Pago",
		)
		self.assertNotIn(pago, self._oferecidos(4))

	def test_mes_sem_registro_gerado_nao_e_oferecido(self):
		sem_registro = self.meses[2]
		_apagar(
			"Pagamento Contribuicao Mensal",
			{"associado": self.associado, "mes_de_referencia": f"{sem_registro}-01"},
		)
		self.assertNotIn(sem_registro, self._oferecidos(4))


class TestRecorteDoResponsavel(FrappeTestCase):
	"""O responsável só apura os beneficiários vinculados a ele."""

	CPF_RESPONSAVEL = "99000000010"
	CPF_FILHO = "99000000011"
	CPF_ALHEIO = "99000000012"

	def setUp(self):
		self.responsavel = self._criar_responsavel()
		self.filho = self._criar_beneficiario(self.CPF_FILHO, "Filho Vinculado")
		self.alheio = self._criar_beneficiario(self.CPF_ALHEIO, "Beneficiário de Outra Família")
		self._criar_vinculo(self.responsavel, self.filho)

	def _criar_responsavel(self) -> str:
		nome = _nome_por_cpf(self.CPF_RESPONSAVEL)
		if frappe.db.exists("Responsavel", nome):
			return nome
		doc = frappe.get_doc(
			{
				"doctype": "Responsavel",
				"cpf": self.CPF_RESPONSAVEL,
				"nome_completo": "Responsável de Teste",
				"email": "responsavel.teste@exemplo.org",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _criar_beneficiario(self, cpf: str, nome: str) -> str:
		registro = _nome_por_cpf(cpf)
		if frappe.db.exists("Associado", registro):
			return registro
		doc = frappe.get_doc(
			{
				"doctype": "Associado",
				"cpf": cpf,
				"nome_completo": nome,
				"data_de_nascimento": "2015-01-01",
				"categoria": "Beneficiário",
				"status_no_grupo": "Ativo",
				"status_cobranca": "Ativo",
				"valor_contribuicao": VALOR,
				"inicio_do_pagamento": "2026-01-01",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _criar_vinculo(self, responsavel: str, associado: str) -> None:
		if frappe.db.exists(
			"Responsavel Vinculo", {"responsavel": responsavel, "beneficiario_associado": associado}
		):
			return
		frappe.get_doc(
			{
				"doctype": "Responsavel Vinculo",
				"responsavel": responsavel,
				"beneficiario_associado": associado,
			}
		).insert(ignore_permissions=True)

	def test_vinculo_lista_so_os_beneficiarios_do_responsavel(self):
		vinculados = get_beneficiarios_associados(self.responsavel)
		self.assertIn(self.filho, vinculados)
		self.assertNotIn(self.alheio, vinculados)

	def test_responsavel_sem_vinculo_nao_apura_ninguem(self):
		self.assertEqual(get_beneficiarios_associados(None), [])
		self.assertEqual(apurar_associados([], 6, HOJE), [])

	def test_apuracao_do_responsavel_cobre_apenas_o_vinculado(self):
		apurados = apurar_associados(get_beneficiarios_associados(self.responsavel), 6, HOJE)
		self.assertEqual([a["id"] for a in apurados], [self.filho])

	def test_dirigente_fica_fora_mesmo_vinculado(self):
		frappe.db.set_value("Associado", self.filho, "categoria", "Dirigente")
		try:
			apurados = apurar_associados([self.filho], 6, HOJE)
			self.assertEqual(apurados, [])
		finally:
			frappe.db.set_value("Associado", self.filho, "categoria", "Beneficiário")
