"""Geração mensal da contribuição respeita a carência de registro."""

import datetime
import hashlib
from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.financeiro import monthly_payments

MES = datetime.date(2026, 10, 1)


def _criar_associado(cpf: str, ingresso: str | None, **campos) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"cpf": cpf,
			"nome_completo": "Beneficiário Carência",
			"data_de_nascimento": "2015-01-01",
			"categoria": "Beneficiário",
			"status_no_grupo": "Ativo",
			"valor_contribuicao": 60.0,
			**campos,
		}
	)
	if ingresso:
		doc.append("historico_no_grupo", {"data_de_ingresso": ingresso})
	doc.insert(ignore_permissions=True)
	return doc.name


def _gerado(associado: str) -> bool:
	return bool(
		frappe.db.exists("Pagamento Contribuicao Mensal", {"associado": associado, "mes_de_referencia": MES})
	)


class TestGeracaoMensalCarencia(FrappeTestCase):
	def setUp(self):
		frappe.db.set_single_value(
			"Configuracoes Contribuicao Mensal",
			{"meses_carencia": 2},
		)
		patcher = mock.patch.object(monthly_payments, "_first_day_of_month", return_value=MES)
		patcher.start()
		self.addCleanup(patcher.stop)

	def _gerar(self) -> None:
		monthly_payments.generate_monthly_payments()

	def test_dentro_e_fora_da_carencia(self):
		# Ingresso em agosto + 2 meses = início em outubro; setembro (uniforme) ainda é
		# carência. O fim do mês é a data que o sistema de registro grava.
		dentro = _criar_associado("99000000401", "2026-09-30", tipo_registro="Definitivo")
		fora = _criar_associado("99000000402", "2026-08-31", tipo_registro="Definitivo")
		self._gerar()
		self.assertFalse(_gerado(dentro))
		self.assertTrue(_gerado(fora))

	def test_provisorio_tem_a_mesma_carencia(self):
		dentro = _criar_associado("99000000403", "2026-09-15", tipo_registro="Provisório")
		fora = _criar_associado("99000000404", "2026-08-15", tipo_registro="Provisório")
		self._gerar()
		self.assertFalse(_gerado(dentro))
		self.assertTrue(_gerado(fora))

	def test_inicio_manual_prevalece(self):
		manual_antes = _criar_associado(
			"99000000405", "2026-10-05", tipo_registro="Definitivo", inicio_do_pagamento="2026-10-01"
		)
		manual_depois = _criar_associado(
			"99000000406", "2025-01-05", tipo_registro="Definitivo", inicio_do_pagamento="2026-11-01"
		)
		self._gerar()
		self.assertTrue(_gerado(manual_antes))
		self.assertFalse(_gerado(manual_depois))

	def test_sem_ingresso_continua_gerando(self):
		associado = _criar_associado("99000000407", None, tipo_registro="Definitivo")
		self._gerar()
		self.assertTrue(_gerado(associado))


class TestInicioPeloRegistro(FrappeTestCase):
	"""O início da contribuição sai da validade do registro menos um ano, mais a carência."""

	def setUp(self):
		frappe.db.set_single_value("Configuracoes Contribuicao Mensal", {"meses_carencia": 2})

	def _inicio(self, nome: str):
		return frappe.db.get_value("Associado", nome, "inicio_do_pagamento")

	def test_novo_associado_grava_o_inicio(self):
		# Validade 30/09/2027 → registro em setembro/2026 → uniforme em outubro →
		# primeira contribuição em novembro.
		nome = _criar_associado("99000000431", "2026-08-08", validade_registro="2027-09-30")
		self.assertEqual(str(self._inicio(nome)), "2026-11-01")

	def test_validade_que_chega_depois_grava_o_inicio(self):
		nome = _criar_associado("99000000432", "2026-08-08")
		self.assertIsNone(self._inicio(nome))
		doc = frappe.get_doc("Associado", nome)
		doc.validade_registro = "2027-10-31"
		doc.save(ignore_permissions=True)
		self.assertEqual(str(self._inicio(nome)), "2026-12-01")

	def test_renovacao_de_quem_ja_contribuia_nao_grava(self):
		nome = _criar_associado("99000000433", "2024-03-10")
		frappe.get_doc(
			{
				"doctype": "Pagamento Contribuicao Mensal",
				"associado": nome,
				"mes_de_referencia": "2026-05-01",
				"status": "Pago",
				"valor": 60,
			}
		).insert(ignore_permissions=True)
		doc = frappe.get_doc("Associado", nome)
		doc.validade_registro = "2027-09-30"
		doc.save(ignore_permissions=True)
		self.assertIsNone(self._inicio(nome))

	def test_inicio_manual_nao_e_sobrescrito(self):
		nome = _criar_associado(
			"99000000434", None, validade_registro="2027-09-30", inicio_do_pagamento="2026-10-01"
		)
		self.assertEqual(str(self._inicio(nome)), "2026-10-01")

	def test_salvar_sem_mudar_a_validade_nao_grava(self):
		nome = _criar_associado("99000000435", None)
		frappe.db.set_value("Associado", nome, "validade_registro", "2027-09-30")
		doc = frappe.get_doc("Associado", nome)
		doc.save(ignore_permissions=True)
		self.assertIsNone(self._inicio(nome))


class TestGeracaoAntecipada(FrappeTestCase):
	"""O mês seguinte passa a existir a partir do dia configurado (padrão 20)."""

	DEZEMBRO = datetime.date(2026, 12, 1)

	def setUp(self):
		frappe.db.set_single_value(
			"Configuracoes Contribuicao Mensal",
			{"meses_carencia": 2, "dia_geracao_antecipada": 20},
		)
		cpf = "99000000421"
		existente = hashlib.md5(cpf.encode("utf-8")).hexdigest()
		if frappe.db.exists("Associado", existente):
			self.associado = existente
		else:
			self.associado = _criar_associado(cpf, None, tipo_registro="Definitivo")
		for nome in frappe.get_all(
			"Pagamento Contribuicao Mensal", filters={"associado": self.associado}, pluck="name"
		):
			frappe.delete_doc("Pagamento Contribuicao Mensal", nome, force=True, ignore_permissions=True)

	def _tem_dezembro(self) -> bool:
		return bool(
			frappe.db.exists(
				"Pagamento Contribuicao Mensal",
				{"associado": self.associado, "mes_de_referencia": self.DEZEMBRO},
			)
		)

	def test_antes_do_dia_nao_gera(self):
		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-19")
		self.assertFalse(self._tem_dezembro())

	def test_a_partir_do_dia_gera_o_mes_seguinte_uma_vez(self):
		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-20")
		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-21")
		registros = frappe.get_all(
			"Pagamento Contribuicao Mensal",
			filters={"associado": self.associado, "mes_de_referencia": self.DEZEMBRO},
			fields=["status", "valor"],
		)
		self.assertEqual(len(registros), 1)
		self.assertEqual((registros[0].status, registros[0].valor), ("Em Aberto", 60))

	def test_virada_de_ano(self):
		monthly_payments.gerar_contribuicoes_antecipadas("2026-12-20")
		self.assertTrue(
			frappe.db.exists(
				"Pagamento Contribuicao Mensal",
				{"associado": self.associado, "mes_de_referencia": "2027-01-01"},
			)
		)

	def test_zero_desliga(self):
		frappe.db.set_single_value("Configuracoes Contribuicao Mensal", "dia_geracao_antecipada", 0)
		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-25")
		self.assertFalse(self._tem_dezembro())

	def test_carencia_vale_para_o_mes_seguinte(self):
		# Ingresso em outubro: início em dezembro, então dezembro já gera. Ingresso em
		# novembro: início em janeiro, dezembro ainda é carência (uniforme).
		em_dezembro = _criar_associado("99000000422", "2026-10-31", tipo_registro="Definitivo")
		em_janeiro = _criar_associado("99000000423", "2026-11-30", tipo_registro="Definitivo")
		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-20")
		gerados = set(
			frappe.get_all(
				"Pagamento Contribuicao Mensal",
				filters={"mes_de_referencia": self.DEZEMBRO, "associado": ["in", [em_dezembro, em_janeiro]]},
				pluck="associado",
			)
		)
		self.assertEqual(gerados, {em_dezembro})


class TestTelaComMesSeguinte(FrappeTestCase):
	"""A tela de contribuições mostra o mês seguinte assim que ele é gerado."""

	setUp = TestGeracaoAntecipada.setUp

	def _meses(self, hoje: str, incluir: bool = True) -> list[str]:
		from gris.api.financeiro.pagamentos_contribuicao import apurar

		apuracao = apurar(
			1,
			hoje=frappe.utils.getdate(hoje),
			associados={self.associado},
			incluir_mes_seguinte=incluir,
		)
		return [m["ym"] for m in apuracao["meses"]]

	def test_a_partir_do_dia_mostra_o_mes_seguinte(self):
		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-20")
		apuracao_meses = self._meses("2026-11-20")
		self.assertEqual(apuracao_meses, ["2026-11", "2026-12"])

	def test_antes_do_dia_so_o_mes_corrente(self):
		self.assertEqual(self._meses("2026-11-19"), ["2026-11"])

	def test_sem_a_opcao_so_o_mes_corrente(self):
		self.assertEqual(self._meses("2026-11-25", incluir=False), ["2026-11"])

	def test_dezembro_gerado_entra_na_grade(self):
		from gris.api.financeiro.pagamentos_contribuicao import apurar

		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-20")
		apuracao = apurar(
			1,
			hoje=frappe.utils.getdate("2026-11-20"),
			associados={self.associado},
			incluir_mes_seguinte=True,
		)
		linhas = {linha["ym"]: linha["status"] for linha in apuracao["associados"][0]["linhas"]}
		self.assertEqual(linhas["2026-12"], "Em Aberto")

	def test_detalhe_e_area_do_responsavel_mostram_o_mes_seguinte(self):
		# apurar_associados é a apuração do detalhe do contribuinte, da área do
		# responsável e do link da família.
		from gris.api.financeiro.pagamentos_contribuicao import apurar_associados

		monthly_payments.gerar_contribuicoes_antecipadas("2026-11-20")
		hoje = frappe.utils.getdate("2026-11-20")
		com = apurar_associados([self.associado], 1, hoje, incluir_mes_seguinte=True)[0]
		sem = apurar_associados([self.associado], 1, hoje)[0]
		self.assertEqual({linha["ym"]: linha["status"] for linha in com["linhas"]}["2026-12"], "Em Aberto")
		self.assertEqual([linha["ym"] for linha in sem["linhas"]], ["2026-11"])


class TestAcrescimoAutomatico(FrappeTestCase):
	def setUp(self):
		frappe.db.set_single_value(
			"Configuracoes Contribuicao Mensal",
			{
				"valor_base": 60,
				"valor_atraso": 70,
				"dia_vencimento": 10,
				"acrescimo_automatico_desde": "2026-09-01",
			},
		)
		cpf = "99000000411"
		existente = hashlib.md5(cpf.encode("utf-8")).hexdigest()
		if frappe.db.exists("Associado", existente):
			self.associado = existente
		else:
			self.associado = _criar_associado(cpf, None, tipo_registro="Definitivo")
		for nome in frappe.get_all(
			"Pagamento Contribuicao Mensal", filters={"associado": self.associado}, pluck="name"
		):
			frappe.delete_doc("Pagamento Contribuicao Mensal", nome, force=True, ignore_permissions=True)

	def _pagamento(self, mes: str, valor: float = 60.0, status: str = "Em Aberto") -> str:
		doc = frappe.get_doc(
			{
				"doctype": "Pagamento Contribuicao Mensal",
				"associado": self.associado,
				"mes_de_referencia": f"{mes}-01",
				"status": status,
				"valor": valor,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _rodar(self, hoje: str = "2026-10-14") -> None:
		monthly_payments.atualizar_status_pagamentos(frappe.utils.getdate(hoje))

	def test_transicao_aplica_o_acrescimo_uma_vez(self):
		nome = self._pagamento("2026-10")
		self._rodar()
		self._rodar()
		doc = frappe.get_doc("Pagamento Contribuicao Mensal", nome)
		self.assertEqual(doc.status, "Atrasado")
		self.assertEqual(doc.atrasou, 1)
		self.assertEqual(doc.valor, 70)
		self.assertEqual(doc.acrescimo_atraso, 10)

	def test_dentro_do_prazo_nao_muda(self):
		nome = self._pagamento("2026-10")
		self._rodar("2026-10-09")
		self.assertEqual(frappe.db.get_value("Pagamento Contribuicao Mensal", nome, "status"), "Em Aberto")

	def test_mes_anterior_a_data_configurada_nao_recebe(self):
		nome = self._pagamento("2026-08")
		self._rodar()
		doc = frappe.get_doc("Pagamento Contribuicao Mensal", nome)
		self.assertEqual(doc.status, "Atrasado")
		self.assertEqual(doc.valor, 60)
		self.assertEqual(doc.acrescimo_atraso, 0)

	def test_sem_data_configurada_nao_ha_acrescimo(self):
		frappe.db.set_single_value("Configuracoes Contribuicao Mensal", "acrescimo_automatico_desde", "")
		nome = self._pagamento("2026-10")
		self._rodar()
		self.assertEqual(frappe.db.get_value("Pagamento Contribuicao Mensal", nome, "valor"), 60)

	def test_valor_proprio_recebe_o_mesmo_acrescimo(self):
		nome = self._pagamento("2026-10", valor=45)
		self._rodar()
		self.assertEqual(frappe.db.get_value("Pagamento Contribuicao Mensal", nome, "valor"), 55)

	def test_mes_antigo_em_aberto_e_alcancado(self):
		nome = self._pagamento("2026-09")
		self._rodar()
		doc = frappe.get_doc("Pagamento Contribuicao Mensal", nome)
		self.assertEqual((doc.status, doc.valor), ("Atrasado", 70))
