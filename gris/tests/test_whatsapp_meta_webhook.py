"""Webhook da API oficial do WhatsApp (Meta): handshake, assinatura e status das mensagens.

É por aqui que o GRIS fica sabendo que uma mensagem de festa ou de contribuição chegou, foi
lida ou falhou. Número sem WhatsApp só aparece aqui (131026), e a falha tem de chegar a quem
pediu a mensagem: a cobrança perde o carimbo do mês e o convite volta a "Erro".
"""

from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api import whatsapp_meta_webhook as webhook
from gris.utils import whatsapp

SEGREDO = "segredo-do-app"
TOKEN = "token-de-verificacao"
RETORNOS_RECEBIDOS: list = []


def retorno_falso(referencia, resultado):
	RETORNOS_RECEBIDOS.append((referencia, resultado))


def _aviso(wamid: str, status: str, **extra) -> dict:
	return {
		"object": "whatsapp_business_account",
		"entry": [
			{
				"id": "WABA",
				"changes": [
					{
						"field": "messages",
						"value": {"statuses": [{"id": wamid, "status": status, **extra}]},
					}
				],
			}
		],
	}


class TestWebhookMeta(FrappeTestCase):
	def setUp(self):
		RETORNOS_RECEBIDOS.clear()
		senhas = {"meta_app_secret": SEGREDO, "meta_verify_token": TOKEN}
		patcher = patch.object(webhook, "_senha", side_effect=lambda campo: senhas.get(campo, ""))
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.db.delete("Log de Mensagem")

	def tearDown(self):
		frappe.local.request = None
		frappe.local.form_dict = frappe._dict()
		frappe.db.rollback()

	def _linha(self, wamid="wamid.1", *, provedor="Meta", entrega="Aguardando confirmação", retorno=""):
		return (
			frappe.get_doc(
				{
					"doctype": "Log de Mensagem",
					"status": "Enviada",
					"enviada_em": frappe.utils.now_datetime(),
					"destinatario_numero": "5511900000001",
					"destino": "5511900000001",
					"conteudo": "Cobrança",
					"provedor": provedor,
					"tipo_envio": "Modelo",
					"id_mensagem": wamid,
					"entrega": entrega,
					"tentativas": 1,
					"retorno": retorno,
					"referencia_name": "CM-1" if retorno else None,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _entrega(self, name):
		return frappe.db.get_value("Log de Mensagem", name, ["entrega", "erro"], as_dict=True)

	def _requisicao(self, metodo: str, corpo: bytes = b"", assinatura: str = ""):
		frappe.local.request = SimpleNamespace(
			method=metodo,
			get_data=lambda: corpo,
			headers={"X-Hub-Signature-256": assinatura} if assinatura else {},
		)

	# ── handshake ──

	def test_handshake_devolve_o_desafio_com_o_token_certo(self):
		self._requisicao("GET")
		frappe.local.form_dict = frappe._dict(
			{"hub.mode": "subscribe", "hub.verify_token": TOKEN, "hub.challenge": "12345"}
		)

		resposta = webhook.webhook()

		self.assertEqual(resposta.status_code, 200)
		self.assertEqual(resposta.get_data(as_text=True), "12345")

	def test_handshake_recusa_token_errado(self):
		self._requisicao("GET")
		frappe.local.form_dict = frappe._dict(
			{"hub.mode": "subscribe", "hub.verify_token": "outro", "hub.challenge": "12345"}
		)

		self.assertEqual(webhook.webhook().status_code, 403)

	# ── assinatura ──

	def test_post_sem_assinatura_valida_e_recusado(self):
		name = self._linha()
		corpo = json.dumps(_aviso("wamid.1", "read")).encode()

		self._requisicao("POST", corpo, "sha256=" + "0" * 64)
		self.assertEqual(webhook.webhook().status_code, 403)
		self._requisicao("POST", corpo)
		self.assertEqual(webhook.webhook().status_code, 403)
		self.assertEqual(self._entrega(name).entrega, "Aguardando confirmação")

	def test_post_assinado_atualiza_a_entrega(self):
		name = self._linha()
		corpo = json.dumps(_aviso("wamid.1", "delivered")).encode()
		assinatura = "sha256=" + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()

		self._requisicao("POST", corpo, assinatura)
		resposta = webhook.webhook()

		self.assertEqual(resposta, {"ok": True})
		self.assertEqual(self._entrega(name).entrega, "Entregue")

	# ── status ──

	def test_entrega_so_avanca(self):
		name = self._linha()

		webhook.processar_avisos(_aviso("wamid.1", "read"))
		webhook.processar_avisos(_aviso("wamid.1", "delivered"))

		self.assertEqual(self._entrega(name).entrega, "Lida")

	def test_aviso_nao_mexe_nas_linhas_da_evolution(self):
		name = self._linha(provedor="Evolution")

		self.assertEqual(webhook.processar_avisos(_aviso("wamid.1", "read")), 0)
		self.assertEqual(self._entrega(name).entrega, "Aguardando confirmação")

	def test_falha_grava_o_motivo_e_avisa_quem_pediu(self):
		name = self._linha(retorno="cobranca")
		falha = _aviso(
			"wamid.1",
			"failed",
			errors=[{"code": 131026, "title": "Message undeliverable", "error_data": {"details": "x"}}],
		)

		with patch.dict(whatsapp.RETORNOS, {"cobranca": f"{__name__}.retorno_falso"}):
			webhook.processar_avisos(falha)
			# A Meta pode repetir o aviso: o retorno não é chamado duas vezes.
			webhook.processar_avisos(falha)

		linha = self._entrega(name)
		self.assertEqual(linha.entrega, "Erro na entrega")
		self.assertIn("não recebe mensagens no WhatsApp", linha.erro)
		self.assertIn("131026", linha.erro)
		[(referencia, resultado)] = RETORNOS_RECEBIDOS
		self.assertEqual(referencia, "CM-1")
		self.assertFalse(resultado["enviado"])
		self.assertIn("131026", resultado["erro"])
