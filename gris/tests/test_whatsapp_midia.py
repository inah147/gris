"""Envio de mídia pelo WhatsApp (``enviar_midia``).

O convite da festa chega como documento PDF: sem ``fileName`` e ``mimetype`` a Evolution
entrega um arquivo sem nome nem extensão, que o celular não sabe abrir.
"""

import json
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

import frappe

from gris.utils import whatsapp

CONFIG_FALSA = {"nome_instancia": "instancia", "api_key": "chave", "base_url": "http://exemplo"}


class TestEnviarMidia(TestCase):
	def _enviar(self, post=None, **kwargs):
		with (
			patch.object(whatsapp, "_get_config", return_value=CONFIG_FALSA),
			patch.object(whatsapp, "_post", **(post or {"return_value": {"key": {"id": "X"}}})) as post_,
			patch.object(whatsapp, "_registrar_sucesso"),
			patch.object(whatsapp, "_ultimo_envio_em", return_value=None),
			patch.object(whatsapp, "_registrar_erro"),
			patch.object(whatsapp, "_logger"),
			patch.object(whatsapp, "_registrar_log") as registrar,
		):
			try:
				whatsapp._enviar_midia_sync("11988887777", "document", "JVBERi0=", **kwargs)
			finally:
				self.post = post_
				self.registrar = registrar

	def test_documento_leva_nome_e_tipo_do_arquivo(self):
		self._enviar(caption="Seu convite", nome_arquivo="convite.pdf", mimetype="application/pdf")

		rota, payload = self.post.call_args[0][:2]
		self.assertEqual(rota, "/message/sendMedia/instancia")
		self.assertEqual(payload["mediatype"], "document")
		self.assertEqual(payload["media"], "JVBERi0=")
		self.assertEqual(payload["fileName"], "convite.pdf")
		self.assertEqual(payload["mimetype"], "application/pdf")
		self.assertEqual(payload["caption"], "Seu convite")
		self.assertEqual(payload["number"], "5511988887777")

	def test_sem_nome_nem_tipo_o_payload_continua_como_antes(self):
		self._enviar()

		payload = self.post.call_args[0][1]
		self.assertNotIn("fileName", payload)
		self.assertNotIn("mimetype", payload)
		self.assertNotIn("caption", payload)

	def test_sucesso_registra_legenda_e_anexo(self):
		contexto = {"assunto": "Convite da festa", "destinatario_tipo": "Convidado de festa"}
		self._enviar(caption="Seu convite", nome_arquivo="convite.pdf", contexto=contexto)

		self.assertEqual(self.registrar.call_args[0][0], contexto)
		self.assertEqual(self.registrar.call_args.kwargs["status"], "Enviada")
		self.assertEqual(self.registrar.call_args.kwargs["numero"], "11988887777")
		conteudo = self.registrar.call_args.kwargs["conteudo"]
		self.assertIn("Seu convite", conteudo)
		self.assertIn("[anexo: convite.pdf]", conteudo)
		# O base64 do arquivo não vai para o log.
		self.assertNotIn("JVBERi0=", conteudo)

	def test_falha_registra_falhou_e_propaga(self):
		with self.assertRaises(RuntimeError):
			self._enviar(post={"side_effect": RuntimeError("timeout")}, nome_arquivo="convite.pdf")

		self.assertEqual(self.registrar.call_args.kwargs["status"], "Falhou")
		self.assertIn("timeout", self.registrar.call_args.kwargs["erro"])

	def test_contexto_e_arquivo_atravessam_a_fila(self):
		# Meta e configurações do sistema vão para o cache; montados com o `get_doc` dublado,
		# não dariam para guardar. O meta é lido antes e o relógio, dublado.
		frappe.get_meta("Log de Mensagem")
		with (
			patch.object(whatsapp, "_get_config", return_value=CONFIG_FALSA),
			patch.object(whatsapp, "now_datetime", return_value=datetime(2026, 12, 2, 10, 0)),
			patch.object(whatsapp.frappe, "get_doc") as get_doc,
		):
			whatsapp.enviar_midia(
				"11988887777",
				"document",
				"JVBERi0=",
				caption="Seu convite",
				nome_arquivo="convite.pdf",
				mimetype="application/pdf",
				texto_alternativo="Veja o convite em https://exemplo/convite/x",
				contexto={"assunto": "Teste"},
			)

		linha = get_doc.call_args[0][0]
		self.assertEqual(linha["tipo_envio"], "Mídia")
		self.assertEqual(linha["assunto"], "Teste")
		argumentos = json.loads(linha["payload"])
		self.assertEqual(argumentos["url_ou_base64"], "JVBERi0=")
		self.assertEqual(argumentos["nome_arquivo"], "convite.pdf")
		self.assertEqual(argumentos["mimetype"], "application/pdf")
		self.assertIn("/convite/x", argumentos["texto_alternativo"])
		# O conteúdo que a ficha mostra não leva o base64.
		self.assertIn("[anexo: convite.pdf]", linha["conteudo"])
		self.assertNotIn("JVBERi0=", linha["conteudo"])
