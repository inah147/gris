"""API oficial do WhatsApp (Meta): modelos, transporte e a fila própria de festas e contribuições.

Pela Meta, a empresa só começa uma conversa com modelo aprovado, e variável de modelo não aceita
quebra de linha. Os testes cobrem o que o GRIS manda (payload do modelo, PDF no cabeçalho), como
os erros da Graph API viram as exceções que a fila já entende, e que a fila da Meta não herda os
tetos e intervalos da Evolution.
"""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase

from gris.utils import whatsapp, whatsapp_fila, whatsapp_meta
from gris.utils.whatsapp_errors import (
	WhatsAppConfigurationError,
	WhatsAppNumberNotFoundError,
	WhatsAppRequestError,
	WhatsAppTalvezEntregueError,
)

CONFIG_META = {"phone_number_id": "123", "token": "tok", "versao": "v23.0", "idioma": "pt_BR"}
CONFIG_EVOLUTION = {"url_api": "http://evolution.falsa", "api_key": "chave", "nome_instancia": "instancia"}
AGORA = datetime(2026, 12, 2, 10, 0, 0)
NUMERO = "5511900000001"
PARAMETROS_COBRANCA = {"nome": "Fulano", "valor": "R$ 60,00", "link": "https://gris.exemplo/c/abc"}


RETORNOS_RECEBIDOS: list = []


def retorno_falso(referencia, resultado):
	RETORNOS_RECEBIDOS.append((referencia, resultado))


def _resposta(status: int, corpo: dict | None = None):
	resposta = MagicMock()
	resposta.status_code = status
	resposta.json.return_value = corpo or {}
	resposta.text = json.dumps(corpo or {})
	return resposta


class TestVariaveisDoModelo(FrappeTestCase):
	def test_variavel_vira_uma_linha_so_sem_vazio(self):
		self.assertEqual(whatsapp_meta.variavel("a\n\n b\tc"), "a · b c")
		self.assertEqual(whatsapp_meta.variavel("x     y"), "x   y")
		self.assertEqual(whatsapp_meta.variavel(""), "-")
		self.assertEqual(whatsapp_meta.variavel(None), "-")
		self.assertEqual(len(whatsapp_meta.variavel("a" * 2000)), whatsapp_meta.LIMITE_DA_VARIAVEL)

	def test_variaveis_que_nao_conferem_sobem_na_hora(self):
		with self.assertRaises(ValueError):
			whatsapp_meta.preparar_parametros("gris_contribuicao_lembrete", {"nome": "F"})
		with self.assertRaises(ValueError):
			whatsapp_meta.preparar_parametros("gris_contribuicao_lembrete", {**PARAMETROS_COBRANCA, "x": "1"})
		with self.assertRaises(ValueError):
			whatsapp_meta.preparar_parametros("modelo_que_nao_existe", {})

	def test_payload_do_modelo_com_documento(self):
		payload = whatsapp_meta.montar_payload(
			"(11) 90000-0001",
			"gris_festa_convite_adicional",
			{"convidado": "Dora", "festa": "Festa Junina"},
			idioma="pt_BR",
			media_id="MEDIA-1",
			nome_arquivo="convite.pdf",
		)

		self.assertEqual(payload["to"], NUMERO)
		self.assertEqual(payload["type"], "template")
		modelo = payload["template"]
		self.assertEqual(modelo["name"], "gris_festa_convite_adicional")
		self.assertEqual(modelo["language"], {"code": "pt_BR"})
		cabecalho, corpo = modelo["components"]
		self.assertEqual(
			cabecalho["parameters"][0],
			{"type": "document", "document": {"id": "MEDIA-1", "filename": "convite.pdf"}},
		)
		self.assertEqual(
			corpo["parameters"],
			[
				{"type": "text", "parameter_name": "convidado", "text": "Dora"},
				{"type": "text", "parameter_name": "festa", "text": "Festa Junina"},
			],
		)


class TestTransporteMeta(FrappeTestCase):
	def setUp(self):
		for alvo, nome, kwargs in (
			(whatsapp_meta, "_get_config_meta", {"return_value": CONFIG_META}),
			(whatsapp_meta, "_registrar_log", {}),
			(whatsapp_meta, "_registrar_erro", {}),
			(whatsapp_meta, "_registrar_sucesso_meta", {}),
			(whatsapp_meta.time, "sleep", {}),
		):
			patcher = patch.object(alvo, nome, **kwargs)
			mock = patcher.start()
			self.addCleanup(patcher.stop)
			if nome == "_registrar_log":
				self.registrar = mock

	def _post(self, *respostas):
		patcher = patch.object(whatsapp_meta.requests, "post", side_effect=list(respostas))
		self.addCleanup(patcher.stop)
		return patcher.start()

	def test_envio_de_modelo_registra_o_wamid(self):
		post = self._post(_resposta(200, {"contacts": [{"wa_id": NUMERO}], "messages": [{"id": "wamid.X"}]}))

		whatsapp_meta._enviar_modelo_sync(
			"11900000001", "gris_contribuicao_lembrete", PARAMETROS_COBRANCA, conteudo="Texto", log_name="L1"
		)

		url = post.call_args.args[0]
		self.assertEqual(url, "https://graph.facebook.com/v23.0/123/messages")
		self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer tok")
		self.assertEqual(post.call_args.kwargs["json"]["template"]["name"], "gris_contribuicao_lembrete")
		kwargs = self.registrar.call_args.kwargs
		self.assertEqual(kwargs["status"], "Enviada")
		self.assertEqual(kwargs["id_mensagem"], "wamid.X")
		self.assertEqual(kwargs["entrega"], "Aguardando confirmação")
		self.assertEqual(kwargs["provedor"], "Meta")
		self.assertEqual(kwargs["log_name"], "L1")

	def test_documento_sobe_antes_da_mensagem(self):
		post = self._post(
			_resposta(200, {"id": "MEDIA-9"}), _resposta(200, {"messages": [{"id": "wamid.Y"}]})
		)

		whatsapp_meta._enviar_modelo_sync(
			NUMERO,
			"gris_festa_convite_adicional",
			{"convidado": "Dora", "festa": "Festa"},
			documento_base64=base64.b64encode(b"%PDF").decode(),
			nome_arquivo="convite.pdf",
		)

		upload, envio = post.call_args_list
		self.assertEqual(upload.args[0], "https://graph.facebook.com/v23.0/123/media")
		self.assertEqual(upload.kwargs["files"]["file"], ("convite.pdf", b"%PDF", "application/pdf"))
		self.assertEqual(upload.kwargs["data"]["messaging_product"], "whatsapp")
		documento = envio.kwargs["json"]["template"]["components"][0]["parameters"][0]["document"]
		self.assertEqual(documento, {"id": "MEDIA-9", "filename": "convite.pdf"})

	def test_modelo_com_documento_sem_arquivo_falha_e_registra(self):
		self._post()
		with self.assertRaises(WhatsAppRequestError):
			whatsapp_meta._enviar_modelo_sync(
				NUMERO, "gris_festa_convite_adicional", {"convidado": "D", "festa": "F"}, log_name="L2"
			)
		self.assertEqual(self.registrar.call_args.kwargs["status"], "Falhou")

	def test_erros_da_meta_viram_as_excecoes_da_fila(self):
		casos = (
			(
				{"error": {"code": 131026, "message": "Message undeliverable"}},
				400,
				WhatsAppNumberNotFoundError,
			),
			(
				{"error": {"code": 132001, "message": "Template name does not exist"}},
				404,
				WhatsAppRequestError,
			),
		)
		for corpo, status, excecao in casos:
			self._post(_resposta(status, corpo))
			with self.assertRaises(excecao):
				whatsapp_meta._post_graph("123/messages", json={}, config=CONFIG_META)

	def test_limite_de_envio_volta_como_retentavel(self):
		self._post(_resposta(400, {"error": {"code": 131056, "message": "pair rate limit"}}))
		with self.assertRaises(WhatsAppRequestError) as erro:
			whatsapp_meta._post_graph("123/messages", json={}, config=CONFIG_META)
		self.assertEqual(erro.exception.status_code, 429)
		self.assertTrue(whatsapp_fila._retentavel(erro.exception))

	def test_429_repete_e_depois_entrega(self):
		post = self._post(_resposta(429), _resposta(200, {"messages": [{"id": "wamid.Z"}]}))
		resultado = whatsapp_meta._post_graph("123/messages", json={}, config=CONFIG_META)
		self.assertEqual(post.call_count, 2)
		self.assertEqual(resultado["messages"][0]["id"], "wamid.Z")

	def test_tempo_esgotado_nao_repete(self):
		post = self._post(requests.ReadTimeout("lento"))
		with self.assertRaises(WhatsAppTalvezEntregueError):
			whatsapp_meta._post_graph("123/messages", json={}, config=CONFIG_META)
		self.assertEqual(post.call_count, 1)


class TestConfiguracaoMeta(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_desligada_ou_incompleta_nao_envia(self):
		frappe.db.set_single_value("Configuracoes WhatsApp", {"habilitar_meta": 0})
		with self.assertRaises(WhatsAppConfigurationError):
			whatsapp_meta._get_config_meta()
		self.assertFalse(whatsapp_meta.integracao_meta_ativa())

		frappe.db.set_single_value(
			"Configuracoes WhatsApp", {"habilitar_meta": 1, "meta_phone_number_id": ""}
		)
		with self.assertRaises(WhatsAppConfigurationError):
			whatsapp_meta._get_config_meta()


class _FilaMetaBase(FrappeTestCase):
	def setUp(self):
		self._patch(frappe.db, "commit")
		self._patch(whatsapp_meta, "_get_config_meta", return_value=CONFIG_META)
		self._patch(whatsapp_meta, "_registrar_erro")
		self._patch(whatsapp_meta, "_registrar_sucesso_meta")
		self._patch(whatsapp, "_get_config", return_value=CONFIG_EVOLUTION)
		self.post_meta = self._patch(
			whatsapp_meta, "_post_graph", return_value={"messages": [{"id": "wamid.1"}], "contacts": [{}]}
		)
		self.post_evolution = self._patch(whatsapp, "_post", return_value={"key": {"id": "EVO-1"}})
		self.sleep = self._patch(whatsapp_fila.time, "sleep")
		frappe.db.delete("Log de Mensagem")
		frappe.db.set_single_value(
			"Configuracoes WhatsApp",
			{
				"habilitar_integracao": 1,
				"habilitar_meta": 1,
				"ultimo_envio_em": None,
				"pausado_ate": None,
				"aquecimento_ate": None,
				"desconectado_desde": None,
				"hora_inicio_envio": 0,
				"hora_fim_envio": 0,
			},
		)

	def tearDown(self):
		frappe.db.rollback()

	def _patch(self, alvo, nome, **kwargs):
		patcher = patch.object(alvo, nome, **kwargs)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _modelo_na_fila(self, numero=NUMERO, **fila) -> str:
		fila.setdefault("nao_antes_de", AGORA - timedelta(minutes=1))
		fila.setdefault("expira_em", AGORA + timedelta(days=3))
		return whatsapp.enviar_modelo(
			numero, "gris_contribuicao_lembrete", PARAMETROS_COBRANCA, conteudo="Lembrete", **fila
		)


class TestFilaDaMeta(_FilaMetaBase):
	def test_modelo_entra_na_fila_marcado_como_meta(self):
		name = whatsapp.enviar_modelo(
			"(11) 90000-0001",
			"gris_contribuicao_lembrete",
			{**PARAMETROS_COBRANCA, "nome": "Linha 1\nLinha 2"},
			conteudo="Texto legível",
			contexto={"assunto": "Cobrança"},
		)

		linha = frappe.get_doc("Log de Mensagem", name)
		self.assertEqual(linha.status, "Na fila")
		self.assertEqual(linha.provedor, "Meta")
		self.assertEqual(linha.tipo_envio, "Modelo")
		self.assertEqual(linha.conteudo, "Texto legível")
		argumentos = json.loads(linha.payload)
		self.assertEqual(argumentos["modelo"], "gris_contribuicao_lembrete")
		self.assertEqual(argumentos["parametros"]["nome"], "Linha 1 · Linha 2")
		self.post_meta.assert_not_called()

	def test_meta_desligada_nao_entra_na_fila(self):
		whatsapp_meta._get_config_meta.side_effect = WhatsAppConfigurationError("Meta desligada")

		with self.assertRaises(WhatsAppConfigurationError):
			self._modelo_na_fila(enqueue=False)
		self.assertIsNone(self._modelo_na_fila())

		falhas = frappe.get_all("Log de Mensagem", filters={"status": "Falhou"}, pluck="provedor")
		self.assertEqual(falhas, ["Meta", "Meta"])

	def test_drenar_meta_manda_tudo_sem_intervalo(self):
		nomes = [self._modelo_na_fila(f"55119000000{i:02d}") for i in range(5)]

		enviadas, _motivo = whatsapp_fila._drenar_meta(float("inf"), AGORA)

		self.assertEqual(enviadas, 5)
		self.assertEqual(self.post_meta.call_count, 5)
		self.sleep.assert_not_called()
		for name in nomes:
			linha = frappe.db.get_value(
				"Log de Mensagem", name, ["status", "id_mensagem", "payload"], as_dict=True
			)
			self.assertEqual(linha.status, "Enviada")
			self.assertEqual(linha.id_mensagem, "wamid.1")
			self.assertFalse(linha.payload)

	def test_drenar_meta_respeita_a_janela_de_horario(self):
		self._modelo_na_fila()
		noite = AGORA.replace(hour=22)

		enviadas, motivo = whatsapp_fila._drenar_meta(float("inf"), noite)

		self.assertEqual(enviadas, 0)
		self.assertIn("janela", motivo)
		self.post_meta.assert_not_called()

	def test_fila_da_evolution_ignora_as_linhas_da_meta(self):
		self._modelo_na_fila()
		ritmo = whatsapp_fila.ritmo_configurado(whatsapp_fila._configuracao(), AGORA.date())

		with self.assertRaises(whatsapp_fila._Parar) as parada:
			whatsapp_fila.proxima_linha(ritmo, AGORA)
		self.assertIn("vazia", str(parada.exception))

		whatsapp_fila._drenar_meta(float("inf"), AGORA)
		uso = whatsapp_fila.uso_do_ritmo(AGORA + timedelta(minutes=1))
		self.assertEqual(uso["hora"], 0)
		self.post_evolution.assert_not_called()

	def test_limite_da_meta_devolve_para_a_fila(self):
		name = self._modelo_na_fila()
		self.post_meta.side_effect = WhatsAppRequestError("Limite", status_code=429)

		whatsapp_fila._drenar_meta(float("inf"), AGORA)

		linha = frappe.db.get_value("Log de Mensagem", name, ["status", "tentativas"], as_dict=True)
		self.assertEqual(linha.status, "Na fila")
		self.assertEqual(linha.tentativas, 1)

	def test_documento_recusado_cai_no_modelo_alternativo(self):
		name = whatsapp.enviar_modelo(
			NUMERO,
			"gris_festa_convite_adicional",
			{"convidado": "Dora", "festa": "Festa"},
			conteudo="Convite da Dora",
			documento_base64=base64.b64encode(b"%PDF").decode(),
			nome_arquivo="convite.pdf",
			modelo_alternativo="gris_festa_lembrete_link",
			parametros_alternativos={"convidado": "Dora", "festa": "Festa", "quando": "é hoje", "link": "L"},
			nao_antes_de=AGORA - timedelta(minutes=1),
			expira_em=AGORA + timedelta(days=1),
		)
		self._patch(
			whatsapp_meta,
			"subir_documento",
			side_effect=WhatsAppRequestError("Arquivo inválido", status_code=400),
		)

		enviadas, _ = whatsapp_fila._drenar_meta(float("inf"), AGORA)

		self.assertEqual(enviadas, 1)
		enviado = self.post_meta.call_args.kwargs["json"]["template"]["name"]
		self.assertEqual(enviado, "gris_festa_lembrete_link")
		self.assertEqual(frappe.db.get_value("Log de Mensagem", name, "status"), "Enviada")

	def test_retorno_avisa_quem_pediu(self):
		RETORNOS_RECEBIDOS.clear()
		with patch.dict(whatsapp.RETORNOS, {"cobranca": f"{__name__}.retorno_falso"}):
			self._modelo_na_fila(retorno="cobranca", referencia=("Cobranca Infinitepay", "CM-1"))
			whatsapp_fila._drenar_meta(float("inf"), AGORA)

		[(referencia, resultado)] = RETORNOS_RECEBIDOS
		self.assertEqual(referencia, "CM-1")
		self.assertTrue(resultado["enviado"])
