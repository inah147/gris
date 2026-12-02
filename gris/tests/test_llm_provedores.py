# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Despacho por provedor, erros e registro de custo (OpenRouter e Axon)."""

from __future__ import annotations

from unittest.mock import patch
from urllib.parse import urlparse

import frappe
import requests
from frappe.tests.utils import FrappeTestCase

from gris.api.llm import gerar_resposta_modelo
from gris.api.llm.errors import LLMConfigurationError, LLMRequestError
from gris.tests.llm_apoio import RespostaFalsa, configurar, erro_axon, limpar_uso, resposta_axon

POST_AXON = "gris.api.llm.providers.axon.requests.post"
POST_OPENROUTER = "gris.api.llm.providers.openrouter.requests.post"
SLEEP = "gris.api.llm.providers.axon.time.sleep"


def _openrouter_ok(conteudo="ok", usage=None):
	return RespostaFalsa(
		corpo={"id": "gen-1", "choices": [{"message": {"content": conteudo}}], "usage": usage or {}}
	)


def _gerar(**kw):
	return gerar_resposta_modelo(system_prompt="sistema", user_prompt="usuário", funcionalidade="ata", **kw)


def _ultimo_uso():
	nome = frappe.get_all("Uso de LLM", order_by="creation desc, name desc", limit=1, pluck="name")
	return frappe.get_doc("Uso de LLM", nome[0]) if nome else None


class _Base(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		configurar()
		limpar_uso()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()


class TestOpenRouter(_Base):
	def test_provedor_vazio_usa_openrouter(self):
		frappe.db.set_single_value("Configuracoes LLM", "provedor", "")
		with patch(POST_OPENROUTER, return_value=_openrouter_ok("resumo")) as post:
			self.assertEqual(_gerar(), "resumo")
		self.assertEqual(post.call_args.kwargs["json"]["model"], "openai/gpt-4o-mini")
		uso = _ultimo_uso()
		self.assertEqual(uso.provedor, "OpenRouter")
		self.assertEqual(uso.funcionalidade, "Ata de assembleia")

	def test_429_tenta_o_modelo_de_reserva(self):
		configurar(provedor="OpenRouter")
		respostas = [RespostaFalsa(status=429, corpo={"error": {"message": "limite"}}), _openrouter_ok("ok")]
		with patch(POST_OPENROUTER, side_effect=respostas) as post:
			self.assertEqual(_gerar(), "ok")
		self.assertEqual(post.call_count, 2)
		self.assertEqual(post.call_args.kwargs["json"]["model"], "openai/gpt-4o-mini-reserva")

	def test_429_com_modelo_explicito_nao_troca(self):
		configurar(provedor="OpenRouter")
		with patch(
			POST_OPENROUTER, return_value=RespostaFalsa(status=429, corpo={"error": {"message": "x"}})
		):
			with self.assertRaisesRegex(LLMRequestError, "HTTP 429"):
				_gerar(model="meu/modelo")

	def test_registra_custo_quando_vem_no_usage(self):
		configurar(provedor="OpenRouter")
		usage = {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0021}
		with patch(POST_OPENROUTER, return_value=_openrouter_ok(usage=usage)):
			_gerar()
		uso = _ultimo_uso()
		self.assertEqual((uso.input_tokens, uso.output_tokens), (10, 5))
		self.assertAlmostEqual(uso.custo, 0.0021)
		self.assertTrue(uso.custo_conhecido)


class TestAxon(_Base):
	def test_envia_assistant_da_funcionalidade_sem_guardar_conversa(self):
		with patch(POST_AXON, return_value=resposta_axon("Ata")) as post:
			self.assertEqual(_gerar(), "Ata")
		kwargs = post.call_args.kwargs
		self.assertEqual(post.call_args.args[0], "http://axon.teste/private/v1/chat/completions")
		self.assertEqual(kwargs["json"]["model"], "zz-resumos")
		self.assertEqual(kwargs["headers"]["x-axon-store"], "false")
		self.assertEqual(kwargs["headers"]["Authorization"], "Bearer axn_0123456789abcdef_segredo")

	def test_custo_decimal_do_x_axon(self):
		usage = {
			"input_tokens": 120,
			"output_tokens": 40,
			"calls": 2,
			"cost": "0.001630",
			"currency": "USD",
			"priced": True,
		}
		with patch(POST_AXON, return_value=resposta_axon(usage=usage)):
			_gerar()
		uso = _ultimo_uso()
		self.assertEqual(uso.provedor, "Axon")
		self.assertEqual(uso.assistant, "zz-resumos")
		self.assertEqual((uso.input_tokens, uso.output_tokens, uso.chamadas), (120, 40, 2))
		self.assertAlmostEqual(uso.custo, 0.00163)
		self.assertTrue(uso.custo_conhecido)
		self.assertFalse(uso.custo_parcial)
		self.assertEqual(uso.request_id, "req-1")
		self.assertEqual(uso.usuario, "Administrator")

	def test_custo_nulo_ou_ausente_fica_desconhecido(self):
		for usage in (
			None,
			{"input_tokens": 1, "output_tokens": 1, "calls": 1, "cost": None, "priced": False},
		):
			with patch(POST_AXON, return_value=resposta_axon(usage=usage)):
				_gerar()
			uso = _ultimo_uso()
			self.assertFalse(uso.custo_conhecido)
			self.assertEqual(uso.custo, 0)

	def test_custo_parcial(self):
		usage = {"input_tokens": 1, "output_tokens": 1, "calls": 2, "cost": "0.5", "priced": False}
		with patch(POST_AXON, return_value=resposta_axon(usage=usage)):
			_gerar()
		uso = _ultimo_uso()
		self.assertTrue(uso.custo_conhecido)
		self.assertTrue(uso.custo_parcial)

	def test_429_espera_retry_after_e_repete_uma_vez(self):
		with (
			patch(POST_AXON, side_effect=[erro_axon(429, retry_after=2), resposta_axon("ok")]) as post,
			patch(SLEEP) as dormir,
		):
			self.assertEqual(_gerar(), "ok")
		self.assertEqual(post.call_count, 2)
		dormir.assert_called_once_with(2)

	def test_429_persistente_mantem_http_429_na_mensagem(self):
		with (
			patch(POST_AXON, side_effect=[erro_axon(429, retry_after=1), erro_axon(429, retry_after=1)]),
			patch(SLEEP),
		):
			with self.assertRaisesRegex(LLMRequestError, "HTTP 429"):
				_gerar()
		self.assertEqual(_ultimo_uso().status, "Erro")

	def test_retry_after_longo_nao_espera(self):
		with patch(POST_AXON, return_value=erro_axon(429, retry_after=120)) as post, patch(SLEEP) as dormir:
			with self.assertRaises(LLMRequestError):
				_gerar()
		self.assertEqual(post.call_count, 1)
		dormir.assert_not_called()

	def test_tarefa_usa_o_timeout_das_tarefas(self):
		# Sem stream o Axon só responde no fim: a ata leva ~90 s num assistant que raciocina.
		configurar(axon_timeout_tarefas=240)
		with patch(POST_AXON, return_value=resposta_axon("Ata")) as post:
			_gerar()
		self.assertEqual(post.call_args.kwargs["timeout"], (10, 240))

	def test_tempo_esgotado_diz_quanto_esperou(self):
		configurar(axon_timeout_tarefas=240)
		with (
			patch(POST_AXON, side_effect=requests.ReadTimeout("lento")),
			self.assertRaisesRegex(LLMRequestError, "não respondeu em 240 s"),
		):
			_gerar()
		registro = frappe.get_all("Uso de LLM", fields=["status", "erro"])[0]
		self.assertEqual(registro.status, "Erro")
		self.assertIn("240 s", registro.erro)

	def test_502_nunca_repete(self):
		with patch(POST_AXON, return_value=erro_axon(502, code="execution_failed")) as post:
			with self.assertRaisesRegex(LLMRequestError, "execution_failed"):
				_gerar()
		self.assertEqual(post.call_count, 1)

	def test_funcionalidade_sem_assistant(self):
		configurar(axon_assistant_ata=None)
		with patch(POST_AXON) as post, self.assertRaises(LLMConfigurationError):
			_gerar()
		post.assert_not_called()

	def test_reserva_no_openrouter_quando_axon_cai(self):
		configurar(axon_fallback_openrouter=1)
		post = _roteador(axon=requests.ConnectionError("fora"), openrouter=_openrouter_ok("reserva"))
		with patch("requests.post", side_effect=post), patch("gris.api.llm.client.frappe.log_error"):
			self.assertEqual(_gerar(), "reserva")
		self.assertEqual(post.chamadas, ["axon", "openrouter"])

	def test_sem_reserva_o_erro_sobe(self):
		post = _roteador(axon=requests.ConnectionError("fora"), openrouter=_openrouter_ok())
		with patch("requests.post", side_effect=post), self.assertRaises(LLMRequestError):
			_gerar()
		self.assertEqual(post.chamadas, ["axon"])

	def test_reserva_nao_cobre_erro_de_requisicao(self):
		configurar(axon_fallback_openrouter=1)
		post = _roteador(axon=erro_axon(400, code="widening_field"), openrouter=_openrouter_ok())
		with (
			patch("requests.post", side_effect=post),
			self.assertRaisesRegex(LLMRequestError, "widening_field"),
		):
			_gerar()
		self.assertEqual(post.chamadas, ["axon"])


def _roteador(*, axon, openrouter):
	"""Os dois provedores usam o mesmo requests.post: responde conforme a URL."""

	def post(url, **_kw):
		destino = "axon" if urlparse(url).hostname == "axon.teste" else "openrouter"
		post.chamadas.append(destino)
		resposta = axon if destino == "axon" else openrouter
		if isinstance(resposta, Exception):
			raise resposta
		return resposta

	post.chamadas = []
	return post


class TestStreamAxon(FrappeTestCase):
	def test_stream_em_bytes_preserva_acentos(self):
		from gris.api.llm.providers.axon import iterar_chunks

		linhas = [
			'data: {"choices": [{"delta": {"content": "lançamentos do mês"}}]}'.encode(),
			b"",
			b"data: [DONE]",
			b'data: {"depois": "do fim"}',
		]
		chunks = list(iterar_chunks(RespostaFalsa(linhas=linhas)))
		self.assertEqual(len(chunks), 1)
		self.assertEqual(chunks[0]["choices"][0]["delta"]["content"], "lançamentos do mês")

	def test_le_blocos_parciais_sem_esperar_o_fim(self):
		from gris.api.llm.providers.axon import iterar_chunks

		corpo = (
			'data: {"x_axon": {"progress": {"stage": "tool"}}}\n\n'
			'data: {"choices": [{"delta": {"content": "mês"}}]}\r\n\r\n'
			"data: [DONE]\n\n"
		).encode()
		corte = corpo.index("mês".encode()) + 1  # no meio do "ê"

		class Raw:
			def __init__(self, blocos):
				self.blocos = list(blocos)
				self.lidos = 0

			def read1(self, n, decode_content=None):
				self.lidos += 1
				return self.blocos.pop(0) if self.blocos else b""

		raw = Raw([corpo[:10], corpo[10:corte], corpo[corte:]])
		resposta = RespostaFalsa()
		resposta.raw = raw
		gerador = iterar_chunks(resposta)
		primeiro = next(gerador)
		self.assertEqual(primeiro["x_axon"]["progress"]["stage"], "tool")
		self.assertLess(raw.lidos, 3, "o progresso deve sair antes de ler o resto")
		self.assertEqual(next(gerador)["choices"][0]["delta"]["content"], "mês")
		self.assertEqual(list(gerador), [])
