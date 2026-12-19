# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime, getdate, random_string

from gris.api.financeiro import conciliacao
from gris.api.financeiro.dashboard import get_entradas_saidas_mensal
from gris.patches import preencher_datas_das_baixas_conciliadas as patch_datas


class TestConciliacao(FrappeTestCase):
	def setUp(self):
		if not frappe.db.exists("Categoria de Transacao", "Categoria Conc Teste"):
			frappe.get_doc(
				{
					"doctype": "Categoria de Transacao",
					"nome": "Categoria Conc Teste",
					"desscrição": "Categoria Conc Teste",
				}
			).insert(ignore_permissions=True)

	def _tx(self, fonte, valor=150.0):
		return frappe.get_doc(
			{
				"doctype": "Transacao Extrato Geral",
				"id": f"test-conc-{random_string(10)}",
				"fonte": fonte,
				"valor": valor,
				"data_deposito": "2026-05-10",
				"descricao": "Pagamento Fulano de Tal",
			}
		).insert(ignore_permissions=True)

	def test_get_candidatos_encontra_planilha(self):
		sistema = self._tx("Sistema", 150.0)
		planilha = self._tx("Planilha", 150.49)  # dentro da tolerância de ±R$1

		res = conciliacao.get_candidatos_planilha(sistema.name)
		nomes = [c["name"] for c in res["candidatos"]]
		self.assertIn(planilha.name, nomes)

	def test_conciliar_e_desconciliar(self):
		sistema = self._tx("Sistema", 150.0)
		planilha = self._tx("Planilha", 150.0)

		conciliacao.conciliar(
			sistema.name,
			planilha.name,
			manter="sistema",
			categoria="Categoria Conc Teste",
			descricao_reduzida="Conciliado teste",
		)

		sistema.reload()
		planilha.reload()

		# Vínculo recíproco e status.
		self.assertEqual(sistema.transacao_conciliada, planilha.name)
		self.assertEqual(planilha.transacao_conciliada, sistema.name)
		self.assertEqual(sistema.status_conciliacao, "Conciliada")
		self.assertEqual(planilha.status_conciliacao, "Conciliada")

		# Sistema mantido no total; planilha excluída.
		self.assertEqual(sistema.excluir_do_total, 0)
		self.assertEqual(planilha.excluir_do_total, 1)

		# Categorização aplicada ao mantido + marcado como revisado.
		self.assertEqual(sistema.categoria, "Categoria Conc Teste")
		self.assertEqual(sistema.descricao_reduzida, "Conciliado teste")
		self.assertEqual(sistema.transacao_revisada, 1)

		# Desconciliar devolve ambos aos totais.
		conciliacao.desconciliar(sistema.name)
		sistema.reload()
		planilha.reload()
		self.assertEqual(sistema.status_conciliacao, "Não conciliada")
		self.assertEqual(planilha.status_conciliacao, "Não conciliada")
		self.assertEqual(sistema.excluir_do_total, 0)
		self.assertEqual(planilha.excluir_do_total, 0)
		self.assertFalse(sistema.transacao_conciliada)
		self.assertFalse(planilha.transacao_conciliada)

	def test_manter_planilha_exclui_sistema(self):
		sistema = self._tx("Sistema", 200.0)
		planilha = self._tx("Planilha", 200.0)

		conciliacao.conciliar(sistema.name, planilha.name, manter="planilha")
		sistema.reload()
		planilha.reload()
		self.assertEqual(planilha.excluir_do_total, 0)
		self.assertEqual(sistema.excluir_do_total, 1)
		self.assertEqual(planilha.transacao_revisada, 1)

	def test_marcar_sem_duplicata(self):
		sistema = self._tx("Sistema", 99.0)
		conciliacao.marcar_sem_duplicata(sistema.name, categoria="Categoria Conc Teste")
		sistema.reload()
		self.assertEqual(sistema.status_conciliacao, "Conciliada")
		self.assertEqual(sistema.excluir_do_total, 0)
		self.assertEqual(sistema.transacao_revisada, 1)
		self.assertFalse(sistema.transacao_conciliada)
		self.assertEqual(sistema.categoria, "Categoria Conc Teste")


class TestDatasNaConciliacao(FrappeTestCase):
	"""A baixa de cobrança fica no lugar da venda importada e precisa das datas dela."""

	DEPOSITO = "2026-05-12 10:30:00"
	VENDA = "2026-05-10 09:15:00"

	def _tx(self, fonte, **campos):
		return frappe.get_doc(
			{
				"doctype": "Transacao Extrato Geral",
				"id": f"test-datas-{random_string(10)}",
				"fonte": fonte,
				"debito_credito": "Crédito",
				"valor": 60.0,
				"metodo": "Pix",
				"data_transacao": "2026-05-10",
				**campos,
			}
		).insert(ignore_permissions=True)

	def _baixa(self, **campos):
		return self._tx("Planilha", id=f"COBIP-test-datas-{random_string(10)}", **campos)

	def _venda(self, **campos):
		return self._tx(
			"Sistema", **{"data_deposito": self.DEPOSITO, "timestamp_transacao": self.VENDA, **campos}
		)

	def _recebimento(self, venda, data):
		frappe.get_doc(
			{
				"doctype": "Transacao Infinitepay recebimento",
				"id": f"{venda.id}-1",
				"infinite_id": venda.id,
				"numero_parcela": 1,
				"data_deposito": data,
				"numero_liquidacao": "LIQ-1",
			}
		).insert(ignore_permissions=True)

	def _conferir(self, doc, deposito, timestamp, herdadas=None):
		doc.reload()
		self.assertEqual(doc.data_deposito, get_datetime(deposito) if deposito else None)
		self.assertEqual(doc.timestamp_transacao, get_datetime(timestamp) if timestamp else None)
		self.assertEqual(doc.datas_herdadas or None, herdadas)

	def test_mantida_herda_as_datas_vazias(self):
		baixa, venda = self._baixa(), self._venda()

		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")

		self._conferir(baixa, self.DEPOSITO, self.VENDA, "data_deposito,timestamp_transacao")
		self._conferir(venda, self.DEPOSITO, self.VENDA)

	def test_data_ja_preenchida_nao_e_trocada(self):
		baixa, venda = self._baixa(data_deposito="2026-04-30 08:00:00"), self._venda()

		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")

		self._conferir(baixa, "2026-04-30 08:00:00", self.VENDA, "timestamp_transacao")

	def test_desconciliar_devolve_so_o_que_foi_herdado(self):
		baixa, venda = self._baixa(data_deposito=self.DEPOSITO), self._venda()
		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")

		conciliacao.desconciliar(venda.name)

		# O depósito é igual ao da venda, mas já era da baixa: fica.
		self._conferir(baixa, self.DEPOSITO, None)
		self._conferir(venda, self.DEPOSITO, self.VENDA)

	def test_desconciliar_preserva_a_data_corrigida_a_mao(self):
		baixa, venda = self._baixa(), self._venda()
		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")
		frappe.db.set_value("Transacao Extrato Geral", baixa.name, "data_deposito", "2026-06-01 00:00:00")

		conciliacao.desconciliar(baixa.name)

		self._conferir(baixa, "2026-06-01 00:00:00", None)

	def test_deposito_do_cartao_liquidado_depois_chega_a_baixa(self):
		baixa, venda = self._baixa(metodo="Cartão"), self._venda(metodo="Cartão", data_deposito=None)
		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")
		self._conferir(baixa, None, self.VENDA, "timestamp_transacao")

		conciliacao.repassar_depositos_liquidados()
		self._conferir(baixa, None, self.VENDA, "timestamp_transacao")

		self._recebimento(venda, "2026-06-11")
		conciliacao.repassar_depositos_liquidados()

		self._conferir(venda, "2026-06-11", self.VENDA)
		self._conferir(baixa, "2026-06-11", self.VENDA, "data_deposito,timestamp_transacao")

	def test_patch_preenche_as_baixas_ja_conciliadas_e_e_idempotente(self):
		baixa, venda = self._baixa(), self._venda()
		com_data, outra_venda = self._baixa(data_deposito="2026-04-30 08:00:00"), self._venda()
		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")
		conciliacao.vincular_par(outra_venda.name, com_data.name, manter="planilha")
		# Como ficaram as baixas conciliadas antes da correção.
		vazias = {"timestamp_transacao": None, "datas_herdadas": None}
		frappe.db.set_value("Transacao Extrato Geral", baixa.name, {**vazias, "data_deposito": None})
		frappe.db.set_value("Transacao Extrato Geral", com_data.name, vazias)

		for _vez in range(2):
			patch_datas.execute()
			self._conferir(baixa, self.DEPOSITO, self.VENDA, "data_deposito,timestamp_transacao")
			self._conferir(com_data, "2026-04-30 08:00:00", self.VENDA, "timestamp_transacao")

	def test_baixa_conciliada_aparece_uma_vez_so_nas_entradas_do_mes(self):
		def entradas():
			return get_entradas_saidas_mensal()["datasets"][0]["values"][-1]

		inicial = entradas()
		baixa = self._baixa(data_transacao=getdate())
		venda = self._venda(data_deposito=getdate(), timestamp_transacao=getdate(), data_transacao=getdate())
		self.assertAlmostEqual(entradas(), inicial + 60)

		conciliacao.vincular_par(venda.name, baixa.name, manter="planilha")
		self.assertAlmostEqual(entradas(), inicial + 60)

		conciliacao.desconciliar(baixa.name)
		self.assertAlmostEqual(entradas(), inicial + 60)
