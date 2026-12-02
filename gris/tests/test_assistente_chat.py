# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Chat do Assistente no Portal: acesso, posse da conversa, orçamento e repasse do stream."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.assistente import chat
from gris.api.llm.config import obter_config
from gris.tests.llm_apoio import RespostaFalsa, configurar, criar_usuario, limpar_uso, linhas_sse, uso

ANA = "zz-axon-ana@example.com"
BIA = "zz-axon-bia@example.com"
SEM_PAPEL = "zz-axon-sem-papel@example.com"
CONTA = ("zz-axon-ana", "axn_0123456789abcdef_ana")


def _json(resposta):
	return resposta.status_code, json.loads(resposta.get_data(as_text=True))


def _eventos(resposta):
	corpo = "".join(resposta.response)
	return [json.loads(bloco[len("data: ") :]) for bloco in corpo.split("\n\n") if bloco.startswith("data: ")]


def _stream(*chunks, conversation_id="conv-1"):
	return RespostaFalsa(headers={"X-Conversation-Id": conversation_id}, linhas=linhas_sse(*chunks))


def _chunk(conteudo=None, finish=None, x_axon=None):
	delta = {"content": conteudo} if conteudo else {}
	chunk = {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
	if x_axon is not None:
		chunk["x_axon"] = x_axon
	return chunk


class TestChat(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		configurar()
		limpar_uso()
		frappe.db.delete("Conversa Assistente")
		for email in (ANA, BIA):
			criar_usuario(email)
		criar_usuario(SEM_PAPEL, com_papel=False)
		self.patches = [
			patch("frappe.db.commit"),
			patch("gris.api.assistente.chat.garantir_conta", return_value=CONTA),
		]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _conversa(self, conversation_id, usuario):
		frappe.get_doc(
			{
				"doctype": "Conversa Assistente",
				"conversation_id": conversation_id,
				"usuario": usuario,
				"titulo": "Antiga",
				"ultima_atividade": frappe.utils.now_datetime(),
			}
		).insert(ignore_permissions=True)

	# ------------------------------------------------------------ acesso

	def test_visitante_recebe_401(self):
		frappe.set_user("Guest")
		status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual((status, corpo["error"]["code"]), (401, "nao_autenticado"))

	def test_sem_papel_recebe_403(self):
		frappe.set_user(SEM_PAPEL)
		status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual((status, corpo["error"]["code"]), (403, "sem_acesso"))

	def test_openrouter_deixa_o_chat_indisponivel(self):
		configurar(provedor="OpenRouter")
		frappe.set_user(ANA)
		status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual((status, corpo["error"]["code"]), (503, "indisponivel"))

	def test_conversa_de_outra_pessoa_nao_existe(self):
		self._conversa("conv-da-bia", BIA)
		frappe.set_user(ANA)
		with patch("gris.api.assistente.chat.axon.abrir_stream") as abrir:
			status, corpo = _json(chat.enviar_mensagem("oi", conversation_id="conv-da-bia"))
		self.assertEqual((status, corpo["error"]["code"]), (404, "conversa_nao_encontrada"))
		abrir.assert_not_called()
		self.assertEqual(chat.abrir_conversa("conv-da-bia")["error"]["code"], "conversa_nao_encontrada")
		self.assertEqual(chat.excluir_conversa("conv-da-bia")["error"]["code"], "conversa_nao_encontrada")

	def test_orcamento_esgotado(self):
		configurar(axon_orcamento_mensal=0.1)
		uso(0.2, BIA)
		frappe.set_user(ANA)
		with patch("gris.api.assistente.chat.axon.abrir_stream") as abrir:
			status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual((status, corpo["error"]["code"]), (403, "orcamento_esgotado"))
		self.assertEqual(corpo["error"]["message"], "Acabou o orçamento.")
		abrir.assert_not_called()
		self.assertTrue(chat.estado()["bloqueado"])

	def test_mensagem_longa(self):
		frappe.set_user(ANA)
		status, corpo = _json(chat.enviar_mensagem("x" * (chat.TAMANHO_MAXIMO_MENSAGEM + 1)))
		self.assertEqual((status, corpo["error"]["code"]), (400, "mensagem_longa"))

	# ------------------------------------------------------------ stream

	def test_repassa_o_stream_e_grava_conversa_e_custo(self):
		frappe.set_user(ANA)
		usage = {"input_tokens": 50, "output_tokens": 20, "calls": 1, "cost": "0.0042", "priced": True}
		stream = _stream(
			_chunk(x_axon={"progress": {"stage": "tool"}}),
			_chunk("Você gastou "),
			_chunk("R$ 10."),
			_chunk(finish="stop", x_axon={"request_id": "req-9", "usage": usage}),
		)
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream) as abrir:
			resposta = chat.enviar_mensagem("  Quanto gastei este mês?  ")
		self.assertEqual(resposta.mimetype, "text/event-stream")
		self.assertEqual(abrir.call_args.kwargs["chave"], CONTA[1])
		self.assertEqual(abrir.call_args.kwargs["assistant"], "zz-chat")
		self.assertEqual(abrir.call_args.kwargs["mensagem"], "Quanto gastei este mês?")

		eventos = _eventos(resposta)
		self.assertEqual([e["tipo"] for e in eventos], ["inicio", "progresso", "texto", "texto", "fim"])
		self.assertEqual(eventos[1]["texto"], "Consultando os dados…")
		self.assertEqual("".join(e["texto"] for e in eventos if e["tipo"] == "texto"), "Você gastou R$ 10.")
		self.assertTrue(eventos[-1]["ok"])
		self.assertTrue(stream.fechada)

		conversa = frappe.get_doc("Conversa Assistente", "conv-1")
		self.assertEqual((conversa.usuario, conversa.titulo), (ANA, "Quanto gastei este mês?"))
		registro = frappe.get_all(
			"Uso de LLM", fields=["usuario", "custo", "request_id", "conversation_id", "status"]
		)[0]
		self.assertEqual(registro.usuario, ANA)
		self.assertAlmostEqual(registro.custo, 0.0042)
		self.assertEqual(
			(registro.request_id, registro.conversation_id, registro.status), ("req-9", "conv-1", "Sucesso")
		)

	def test_finish_error_vira_evento_de_falha(self):
		frappe.set_user(ANA)
		stream = _stream(_chunk(finish="error", x_axon={"errors": ["ferramenta falhou"]}))
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream):
			eventos = _eventos(chat.enviar_mensagem("oi"))
		self.assertFalse(eventos[-1]["ok"])
		self.assertEqual(eventos[-1]["erro"], chat.MENSAGEM_FALHA)
		registro = frappe.get_all("Uso de LLM", fields=["status", "erro", "custo_conhecido"])[0]
		self.assertEqual(registro.status, "Erro")
		self.assertIn("ferramenta falhou", registro.erro)
		self.assertFalse(registro.custo_conhecido)

	def test_continuacao_atualiza_a_conversa_existente(self):
		self._conversa("conv-1", ANA)
		frappe.set_user(ANA)
		stream = _stream(_chunk("ok"), _chunk(finish="stop", x_axon={}))
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream) as abrir:
			_eventos(chat.enviar_mensagem("e agora?", conversation_id="conv-1"))
		self.assertEqual(abrir.call_args.kwargs["conversation_id"], "conv-1")
		self.assertEqual(frappe.db.count("Conversa Assistente", {"usuario": ANA}), 1)
		self.assertEqual(frappe.db.get_value("Conversa Assistente", "conv-1", "titulo"), "Antiga")

	def test_fim_traz_as_fontes_na_ordem_das_marcas(self):
		frappe.set_user(ANA)
		citacoes = [
			{
				"chunk_id": "manual#s55@p42",
				"document": "Manual do Escotista — Ramo Lobinho",
				"section": "Marco Simbólico",
				"page": 42,
				"version": "1.3",
				"status": "vigente",
				"url": "https://drive.google.com/file/d/x/view#page=42",
			},
			# Link que não é http(s) não vai parar num href; a posição [2] se mantém.
			{"chunk_id": "c2", "document": "Outro", "page": "7", "url": "javascript:alert(1)"},
		]
		stream = _stream(_chunk("Ser livre [1][2]."), _chunk(finish="stop", x_axon={"citations": citacoes}))
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream):
			fim = _eventos(chat.enviar_mensagem("Marco simbólico?"))[-1]
		self.assertEqual(
			fim["citacoes"],
			[
				{
					"documento": "Manual do Escotista — Ramo Lobinho",
					"secao": "Marco Simbólico",
					"pagina": 42,
					"versao": "1.3",
					"vigencia": "vigente",
					"url": "https://drive.google.com/file/d/x/view#page=42",
				},
				{
					"documento": "Outro",
					"secao": None,
					"pagina": None,
					"versao": None,
					"vigencia": None,
					"url": None,
				},
			],
		)

	def test_429_do_axon(self):
		from gris.api.llm.providers.axon import AxonHTTPError

		frappe.set_user(ANA)
		erro = AxonHTTPError("Axon retornou HTTP 429: limite", status=429, retry_after=12)
		with patch("gris.api.assistente.chat.axon.abrir_stream", side_effect=erro):
			status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual(
			(status, corpo["error"]["code"], corpo["error"]["retry_after"]), (429, "limite_de_uso", 12)
		)

	# ------------------------------------------------------------ histórico

	def test_lista_so_as_proprias_conversas(self):
		self._conversa("conv-ana", ANA)
		self._conversa("conv-bia", BIA)
		frappe.set_user(ANA)
		ids = [c.conversation_id for c in chat.listar_conversas()["conversas"]]
		self.assertEqual(ids, ["conv-ana"])

	def test_abrir_conversa_traz_texto_das_mensagens(self):
		self._conversa("conv-ana", ANA)
		frappe.set_user(ANA)
		dados = {
			"messages": [
				{"role": "user", "content": "oi", "at": "2026-12-01T10:00:00Z"},
				{
					"role": "assistant",
					"content": [{"type": "text", "text": "olá [1]"}],
					"citations": [{"chunk_id": "c1", "document": "Manual", "page": 3, "url": "https://x/y"}],
				},
				{"role": "system", "content": "interno"},
			]
		}
		with patch("gris.api.assistente.chat.axon.obter_conversa", return_value=dados):
			resposta = chat.abrir_conversa("conv-ana")
		self.assertEqual(
			[(m["role"], m["content"]) for m in resposta["mensagens"]],
			[("user", "oi"), ("assistant", "olá [1]")],
		)
		fonte = resposta["mensagens"][1]["citacoes"][0]
		self.assertEqual((fonte["documento"], fonte["pagina"], fonte["url"]), ("Manual", 3, "https://x/y"))
		self.assertEqual(resposta["mensagens"][0]["citacoes"], [])

	def test_conversa_expirada_sai_do_historico(self):
		from gris.api.llm.providers.axon import AxonHTTPError

		self._conversa("conv-ana", ANA)
		frappe.set_user(ANA)
		with patch(
			"gris.api.assistente.chat.axon.obter_conversa",
			side_effect=AxonHTTPError("Axon retornou HTTP 404", status=404, code="not_found"),
		):
			resposta = chat.abrir_conversa("conv-ana")
		self.assertEqual(resposta["error"]["code"], "conversa_nao_encontrada")
		self.assertFalse(frappe.db.exists("Conversa Assistente", "conv-ana"))

	def test_excluir_apaga_no_axon_e_no_indice(self):
		self._conversa("conv-ana", ANA)
		frappe.set_user(ANA)
		with patch("gris.api.assistente.chat.axon.excluir_conversa") as excluir:
			self.assertTrue(chat.excluir_conversa("conv-ana")["ok"])
		excluir.assert_called_once()
		self.assertFalse(frappe.db.exists("Conversa Assistente", "conv-ana"))

	# ------------------------------------------------------------ portal

	def test_contexto_do_portal(self):
		casos = ((ANA, True), (SEM_PAPEL, False), ("Guest", False))
		for usuario, esperado in casos:
			frappe.set_user(usuario)
			contexto = SimpleNamespace()
			chat.contexto_portal(contexto)
			self.assertEqual(contexto.assistente_habilitado, esperado, usuario)
		frappe.set_user("Administrator")
		configurar(provedor="OpenRouter")
		frappe.set_user(ANA)
		contexto = SimpleNamespace()
		chat.contexto_portal(contexto)
		self.assertFalse(contexto.assistente_habilitado)


class TestOpcaoDoChat(FrappeTestCase):
	"""Seletor do chat: "interno" -> zz-chat, "escotismo" -> zz-resumos (llm_apoio.configurar)."""

	def setUp(self):
		frappe.set_user("Administrator")
		configurar()
		limpar_uso()
		frappe.db.delete("Conversa Assistente")
		criar_usuario(ANA)
		self.patches = [
			patch("frappe.db.commit"),
			patch("gris.api.assistente.chat.garantir_conta", return_value=CONTA),
		]
		for p in self.patches:
			p.start()
		frappe.set_user(ANA)

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _enviar(self, **kwargs):
		"""Conversa nova (o Axon devolve "conv-1") ou continuação com ``conversation_id``."""
		stream = _stream(_chunk("ok"), _chunk(finish="stop"), conversation_id="conv-1")
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream) as abrir:
			resposta = chat.enviar_mensagem("oi", **kwargs)
			_eventos(resposta)
		return abrir

	def test_conversa_nova_usa_o_assistant_da_opcao_e_guarda_a_opcao(self):
		abrir = self._enviar(opcao="escotismo")
		self.assertEqual(abrir.call_args.kwargs["assistant"], "zz-resumos")
		self.assertEqual(
			frappe.db.get_value("Conversa Assistente", "conv-1", ["assistant", "opcao"]),
			("zz-resumos", "escotismo"),
		)

	def test_sem_opcao_usa_a_primeira_configurada(self):
		self.assertEqual(self._enviar().call_args.kwargs["assistant"], "zz-chat")
		configurar(axon_assistant_chat_interno="")
		frappe.db.delete("Conversa Assistente")
		self.assertEqual(self._enviar().call_args.kwargs["assistant"], "zz-resumos")

	def test_continuacao_fica_no_assistant_em_que_comecou(self):
		self._enviar(opcao="escotismo")
		abrir = self._enviar(conversation_id="conv-1", opcao="interno")
		self.assertEqual(abrir.call_args.kwargs["assistant"], "zz-resumos")

	def test_opcao_fora_da_configuracao_e_recusada(self):
		configurar(axon_assistant_chat_escotismo="")
		with patch("gris.api.assistente.chat.axon.abrir_stream") as abrir:
			status, corpo = _json(chat.enviar_mensagem("oi", opcao="escotismo"))
		self.assertEqual((status, corpo["error"]["code"]), (409, "opcao_indisponivel"))
		abrir.assert_not_called()

	def test_sem_nenhuma_opcao_o_chat_fica_indisponivel(self):
		configurar(axon_assistant_chat_interno="", axon_assistant_chat_escotismo="")
		status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual((status, corpo["error"]["code"]), (503, "indisponivel"))
		self.assertFalse(chat.estado()["habilitado"])

	def test_estado_e_portal_listam_so_as_opcoes_configuradas(self):
		esperado = [
			{"chave": "interno", "rotulo": "Dados internos"},
			{"chave": "escotismo", "rotulo": "Escotismo"},
		]
		self.assertEqual(chat.estado()["opcoes"], esperado)
		contexto = SimpleNamespace()
		chat.contexto_portal(contexto)
		self.assertEqual(contexto.assistente["opcoes"], esperado)

		frappe.set_user("Administrator")
		configurar(axon_assistant_chat_interno="")
		frappe.set_user(ANA)
		contexto = SimpleNamespace()
		chat.contexto_portal(contexto)
		self.assertEqual(contexto.assistente["opcoes"], [{"chave": "escotismo", "rotulo": "Escotismo"}])

	def test_abrir_conversa_antiga_deduz_a_opcao_pelo_assistant(self):
		frappe.set_user("Administrator")
		frappe.get_doc(
			{
				"doctype": "Conversa Assistente",
				"conversation_id": "conv-velha",
				"usuario": ANA,
				"assistant": "zz-resumos",
				"ultima_atividade": frappe.utils.now_datetime(),
			}
		).insert(ignore_permissions=True)
		frappe.set_user(ANA)
		with patch("gris.api.assistente.chat.axon.obter_conversa", return_value={"messages": []}):
			self.assertEqual(chat.abrir_conversa("conv-velha")["opcao"], "escotismo")


class TestPatchDaOpcaoDoChat(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def _rodar(self, antigo):
		from gris.patches import chat_assistant_por_opcao

		configurar(axon_assistant_chat_interno="", axon_assistant_chat_escotismo="")
		frappe.db.set_single_value("Configuracoes LLM", "axon_assistant_chat", antigo)
		chat_assistant_por_opcao.execute()
		return obter_config().assistants_chat

	def test_assistant_comum_vai_para_escotismo(self):
		self.assertEqual(self._rodar("zz-resumos"), {"escotismo": "zz-resumos"})

	def test_assistant_com_mcp_delegado_vai_para_dados_internos(self):
		configurar()
		frappe.db.set_value("Assistant Axon", "zz-chat", "mcp_delegado_endpoint", "https://x/mcp")
		self.assertEqual(self._rodar("zz-chat"), {"interno": "zz-chat"})


class TestChatComMcpDelegado(FrappeTestCase):
	"""Assistant que usa o MCP do Gris por pessoa: conversa no Gris, pedido efêmero e token curto."""

	def setUp(self):
		from gris.api.mcp import delegacao

		frappe.set_user("Administrator")
		configurar()
		limpar_uso()
		frappe.db.delete("Conversa Assistente")
		criar_usuario(ANA)
		frappe.db.set_value(
			"Assistant Axon",
			"zz-chat",
			{
				"mcp_delegado_alias": "gris",
				"mcp_delegado_endpoint": delegacao.endpoint_do_mcp(),
				"mcp_delegado_versao": 1,
			},
		)
		self.patches = [
			patch("frappe.db.commit"),
			patch("gris.api.assistente.chat.garantir_conta", return_value=CONTA),
		]
		for p in self.patches:
			p.start()
		frappe.set_user(ANA)

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _perguntar(self, texto, conversation_id=None, resposta="Resposta."):
		stream = _stream(_chunk(resposta), _chunk(finish="stop", x_axon={"request_id": "r"}))
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream) as abrir:
			eventos = _eventos(chat.enviar_mensagem(texto, conversation_id=conversation_id))
		return abrir.call_args.kwargs, eventos

	def test_conversa_nova_fica_no_gris_e_leva_o_token_da_pessoa(self):
		kwargs, eventos = self._perguntar("Quantos lobinhos temos?")
		cid = eventos[0]["conversation_id"]
		self.assertTrue(cid.startswith("gris-"))
		self.assertEqual(kwargs["historico"], [])
		self.assertIsNone(kwargs.get("conversation_id"))

		token = kwargs["token_mcp"]
		self.assertEqual(frappe.db.get_value("OAuth Bearer Token", token, "user"), ANA)
		self.assertEqual(frappe.db.get_value("OAuth Bearer Token", token, "status"), "Revoked")

		self.assertTrue(frappe.db.get_value("Conversa Assistente", cid, "historico_local"))
		mensagens = chat.abrir_conversa(cid)["mensagens"]
		self.assertEqual(
			[(m["role"], m["content"]) for m in mensagens],
			[("user", "Quantos lobinhos temos?"), ("assistant", "Resposta.")],
		)

	def test_segunda_pergunta_reenvia_o_historico(self):
		_kwargs, eventos = self._perguntar("Primeira", resposta="R1")
		cid = eventos[0]["conversation_id"]
		kwargs, _eventos2 = self._perguntar("Segunda", conversation_id=cid)
		self.assertEqual(
			kwargs["historico"],
			[{"role": "user", "content": "Primeira"}, {"role": "assistant", "content": "R1"}],
		)
		self.assertEqual(kwargs["mensagem"], "Segunda")

	def test_conversa_antiga_do_axon_vem_para_o_gris_e_sai_de_la(self):
		frappe.set_user("Administrator")
		frappe.get_doc(
			{
				"doctype": "Conversa Assistente",
				"conversation_id": "conv-antiga",
				"usuario": ANA,
				"titulo": "Antiga",
				"ultima_atividade": frappe.utils.now_datetime(),
			}
		).insert(ignore_permissions=True)
		frappe.set_user(ANA)
		dados = {
			"messages": [
				{"role": "user", "content": "oi"},
				{"role": "assistant", "content": [{"type": "text", "text": "olá"}]},
			]
		}
		with (
			patch("gris.api.assistente.chat.axon.obter_conversa", return_value=dados),
			patch("gris.api.assistente.chat.axon.excluir_conversa") as excluir,
		):
			kwargs, _eventos = self._perguntar("e agora?", conversation_id="conv-antiga")
		excluir.assert_called_once()
		self.assertEqual(
			kwargs["historico"], [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}]
		)
		self.assertTrue(frappe.db.get_value("Conversa Assistente", "conv-antiga", "historico_local"))

	def test_excluir_conversa_local_nao_chama_o_axon(self):
		_kwargs, eventos = self._perguntar("oi")
		cid = eventos[0]["conversation_id"]
		with patch("gris.api.assistente.chat.axon.excluir_conversa") as excluir:
			self.assertTrue(chat.excluir_conversa(cid)["ok"])
		excluir.assert_not_called()
		self.assertFalse(frappe.db.exists("Conversa Assistente", cid))
		self.assertFalse(frappe.db.exists("Mensagem Conversa Assistente", {"parent": cid}))

	def test_destino_diferente_nao_manda_token(self):
		frappe.db.set_value("Assistant Axon", "zz-chat", "mcp_delegado_endpoint", "https://outro.exemplo/mcp")
		antes = frappe.db.count("OAuth Bearer Token")
		with patch("gris.api.assistente.chat.axon.abrir_stream") as abrir:
			status, corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual((status, corpo["error"]["code"]), (503, "indisponivel"))
		abrir.assert_not_called()
		self.assertEqual(frappe.db.count("OAuth Bearer Token"), antes)

	def test_falha_ao_abrir_o_stream_revoga_o_token(self):
		from gris.api.llm.errors import LLMRequestError

		with patch(
			"gris.api.assistente.chat.axon.abrir_stream", side_effect=LLMRequestError("caiu")
		) as abrir:
			status, _corpo = _json(chat.enviar_mensagem("oi"))
		self.assertEqual(status, 502)
		token = abrir.call_args.kwargs["token_mcp"]
		self.assertEqual(frappe.db.get_value("OAuth Bearer Token", token, "status"), "Revoked")

	def test_falha_no_meio_do_stream_nao_grava_resposta(self):
		stream = _stream(_chunk("meia "), _chunk(finish="error", x_axon={"errors": ["x"]}))
		with patch("gris.api.assistente.chat.axon.abrir_stream", return_value=stream) as abrir:
			eventos = _eventos(chat.enviar_mensagem("oi"))
		self.assertFalse(eventos[-1]["ok"])
		cid = eventos[0]["conversation_id"]
		self.assertEqual([m["role"] for m in chat.abrir_conversa(cid)["mensagens"]], ["user"])
		token = abrir.call_args.kwargs["token_mcp"]
		self.assertEqual(frappe.db.get_value("OAuth Bearer Token", token, "status"), "Revoked")
