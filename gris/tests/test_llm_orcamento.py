# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Orçamento mensal de IA do Axon: limite total, por usuário, rateio e bloqueio."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, get_first_day, nowdate

from gris.api.llm.errors import LLMBudgetError
from gris.api.llm.orcamento import gasto_do_mes, situacao, verificar_orcamento
from gris.tests.llm_apoio import configurar, criar_usuario, limpar_uso, resposta_axon, uso

ANA = "zz-axon-ana@example.com"
BIA = "zz-axon-bia@example.com"


class TestOrcamento(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		configurar()
		limpar_uso()
		frappe.db.delete("Conta Axon")
		criar_usuario(ANA)
		criar_usuario(BIA)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_limite_total_bloqueia_todo_mundo(self):
		configurar(axon_orcamento_mensal=1.0)
		uso(0.6, ANA)
		uso(0.5, BIA)
		with self.assertRaises(LLMBudgetError) as ctx:
			verificar_orcamento("Administrator")
		self.assertEqual(str(ctx.exception), "Acabou o orçamento.")

	def test_sem_bloqueio_so_registra(self):
		configurar(axon_orcamento_mensal=1.0, axon_bloquear_sem_orcamento=0)
		uso(1.5, ANA)
		estado = verificar_orcamento(ANA)
		self.assertTrue(estado["esgotado"])
		self.assertFalse(estado["bloqueado"])

	def test_orcamento_zero_e_sem_limite(self):
		uso(99, ANA)
		estado = verificar_orcamento(ANA)
		self.assertFalse(estado["esgotado"])
		self.assertIsNone(estado["restante"])

	def test_limite_por_usuario_fixo(self):
		configurar(axon_modo_limite="Limite por usuário", axon_limite_por_usuario=0.5)
		uso(0.6, ANA)
		uso(0.1, BIA)
		with self.assertRaises(LLMBudgetError):
			verificar_orcamento(ANA)
		self.assertAlmostEqual(verificar_orcamento(BIA)["restante"], 0.4)

	def test_rateio_divide_pelas_contas_ativas(self):
		configurar(axon_modo_limite="Limite por usuário", axon_orcamento_mensal=1.0, axon_ratear_orcamento=1)
		for usuario in (ANA, BIA):
			frappe.get_doc({"doctype": "Conta Axon", "usuario": usuario, "ativa": 1}).insert(
				ignore_permissions=True
			)
		self.assertAlmostEqual(situacao(ANA)["limite"], 0.5)
		uso(0.5, ANA)
		with self.assertRaises(LLMBudgetError):
			verificar_orcamento(ANA)

	def test_chamada_de_sistema_sem_limite_individual(self):
		configurar(axon_modo_limite="Limite por usuário", axon_limite_por_usuario=0.01)
		uso(5, None)
		self.assertFalse(verificar_orcamento(None)["bloqueado"])

	def test_openrouter_e_mes_anterior_nao_contam(self):
		uso(10, ANA, provedor="OpenRouter")
		antigo = uso(10, ANA)
		frappe.db.set_value(
			"Uso de LLM",
			antigo,
			"creation",
			f"{add_days(get_first_day(nowdate()), -1)} 23:59:59",
			update_modified=False,
		)
		atual = uso(0.25, ANA)
		frappe.db.set_value(
			"Uso de LLM", atual, "creation", f"{get_first_day(nowdate())} 00:00:00", update_modified=False
		)
		self.assertAlmostEqual(gasto_do_mes(), 0.25)
		self.assertAlmostEqual(gasto_do_mes(ANA), 0.25)

	def test_axon_bloqueado_nao_chama_o_servidor(self):
		configurar(axon_orcamento_mensal=0.1)
		uso(0.2, ANA)
		from gris.api.llm import gerar_resposta_modelo

		with patch("requests.post", return_value=resposta_axon()) as post, self.assertRaises(LLMBudgetError):
			gerar_resposta_modelo(system_prompt="s", user_prompt="u", funcionalidade="ata", usuario=ANA)
		post.assert_not_called()
