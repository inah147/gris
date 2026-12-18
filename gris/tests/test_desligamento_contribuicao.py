"""Quem sai do grupo deixa de ser cobrado: cobrança desligada, link cancelado, meses dispensados."""

import hashlib
from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.financeiro import cobranca_contribuicao_automatica as automatica
from gris.api.financeiro.cobranca_contribuicao import (
	FINALIDADE_CONTRIBUICAO,
	ORIGEM_AUTOMATICA,
	STATUS_COBRANCA_CANCELADA,
	STATUS_COBRANCA_PENDENTE,
	STATUS_COBRANCA_SUBSTITUIDA,
)
from gris.financeiro.doctype.cobranca_infinitepay import cobranca_infinitepay as cobranca_doctype

CPF = "99000000077"
VALOR = 60.0


class TestDesligamentoContribuicao(FrappeTestCase):
	def setUp(self):
		self.associado = hashlib.md5(CPF.encode("utf-8")).hexdigest()
		if frappe.db.exists("Associado", self.associado):
			frappe.delete_doc("Associado", self.associado, force=True, ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Associado",
				"cpf": CPF,
				"nome_completo": "Beneficiário Que Saiu",
				"data_de_nascimento": "2015-01-01",
				"categoria": "Beneficiário",
				"status_cobranca": "Ativo",
				"valor_contribuicao": VALOR,
				"historico_no_grupo": [{"data_de_ingresso": "2025-01-01"}],
			}
		).insert(ignore_permissions=True)
		self.meses = {
			ym: frappe.get_doc(
				{
					"doctype": "Pagamento Contribuicao Mensal",
					"associado": self.associado,
					"mes_de_referencia": f"{ym}-01",
					"status": status,
					"valor": VALOR,
					"atrasou": int(status == "Atrasado"),
				}
			)
			.insert(ignore_permissions=True)
			.name
			for ym, status in (("2026-09", "Pago"), ("2026-10", "Atrasado"), ("2026-11", "Em Aberto"))
		}
		self.pendente = self._cobranca(STATUS_COBRANCA_PENDENTE)
		self.substituida = self._cobranca(STATUS_COBRANCA_SUBSTITUIDA)

	def tearDown(self):
		frappe.db.after_commit.reset()
		frappe.db.rollback()

	def _cobranca(self, status: str) -> str:
		"""Cobrança de outubro e novembro gravada sem sair para a rede."""
		frappe.db.set_single_value("Configuracao infinitepay", "handle", "grupo-teste")
		resposta = mock.Mock()
		resposta.json.return_value = {"checkout_url": "https://pag.exemplo/desligamento"}
		resposta.raise_for_status.return_value = None
		with mock.patch.object(cobranca_doctype.requests, "post", return_value=resposta):
			doc = frappe.get_doc(
				{
					"doctype": "Cobranca Infinitepay",
					"order_nsu": f"CM-teste-desligamento-{status}",
					"status": status,
					"finalidade": FINALIDADE_CONTRIBUICAO,
					"origem": ORIGEM_AUTOMATICA,
					"associado": self.associado,
					"competencias": "2026-10,2026-11",
					"mes_emissao": "2026-11-01",
					"itens": [
						{
							"descricao": f"Contribuição {ym}",
							"quantidade": 1,
							"preco": VALOR,
							"competencia": f"{ym}-01",
						}
						for ym in ("2026-10", "2026-11")
					],
				}
			).insert(ignore_permissions=True)
		return doc.name

	def _desligar(self):
		doc = frappe.get_doc("Associado", self.associado)
		doc.historico_no_grupo[-1].data_de_desligamento = "2026-11-20"
		with mock.patch.object(frappe, "enqueue"):
			doc.save(ignore_permissions=True)

	def _mes(self, ym: str) -> dict:
		return frappe.db.get_value(
			"Pagamento Contribuicao Mensal", self.meses[ym], ["status", "valor", "atrasou"], as_dict=True
		)

	def test_inativacao_desliga_a_cobranca_e_cancela_o_link_pendente(self):
		self._desligar()

		self.assertEqual(
			frappe.db.get_value("Associado", self.associado, ["status_no_grupo", "status_cobranca"]),
			("Inativo", "Inativo"),
		)
		status = lambda nome: frappe.db.get_value("Cobranca Infinitepay", nome, "status")  # noqa: E731
		self.assertEqual(status(self.pendente), STATUS_COBRANCA_CANCELADA)
		self.assertEqual(status(self.substituida), STATUS_COBRANCA_SUBSTITUIDA)

	def test_inativacao_dispensa_os_meses_em_aberto_e_preserva_os_pagos(self):
		self._desligar()

		self.assertEqual(self._mes("2026-09"), {"status": "Pago", "valor": VALOR, "atrasou": 0})
		for ym in ("2026-10", "2026-11"):
			self.assertEqual(self._mes(ym), {"status": "Pago", "valor": 0, "atrasou": 0}, ym)

	def test_salvar_quem_ja_estava_inativo_nao_mexe_na_cobranca(self):
		self._desligar()
		frappe.db.set_value("Associado", self.associado, "status_cobranca", "Ativo")

		doc = frappe.get_doc("Associado", self.associado)
		with mock.patch.object(frappe, "enqueue"):
			doc.save(ignore_permissions=True)

		self.assertEqual(frappe.db.get_value("Associado", self.associado, "status_cobranca"), "Ativo")

	def test_inativo_nao_recebe_lembrete(self):
		frappe.db.set_value("Associado", self.associado, "status_no_grupo", "Inativo")
		self.assertEqual(automatica._associados_ativos({self.associado}), set())
		frappe.db.set_value("Associado", self.associado, "status_no_grupo", "Ativo")
		self.assertEqual(automatica._associados_ativos({self.associado}), {self.associado})
