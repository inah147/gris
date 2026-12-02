# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""MCP do Gris usado pelo Axon com a identidade de cada pessoa (ADR-055 do Axon).

Cobre o token curto (emissão, revogação, limpeza), o destino conferido antes de
mandá-lo, a trava que prende o token ``gris.mcp`` ao endpoint MCP (pelo app WSGI real),
a sincronização do anúncio de delegação e os pedidos ao Axon (stream e tarefa).
"""

from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.auth import validate_oauth
from frappe.tests.test_api import make_request
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_test_client, now_datetime
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request as RequisicaoWerkzeug

from gris.api.llm.config import obter_config
from gris.api.llm.errors import LLMConfigurationError
from gris.api.llm.providers import axon
from gris.api.mcp import delegacao, registry
from gris.api.mcp.oauth import CAMINHO_MCP, ESCOPO_MCP, restringir_token_mcp_ao_endpoint
from gris.api.sugestoes.constantes import ROLE_ACOMPANHAMENTO
from gris.tests.llm_apoio import RespostaFalsa, configurar, criar_usuario, limpar_uso, resposta_axon

ANA = "zz-mcp-deleg-ana@example.com"
BIA = "zz-mcp-deleg-bia@example.com"


def _delegar(assistant: str, endpoint: str | None = None, versao: int = 1) -> None:
	frappe.db.set_value(
		"Assistant Axon",
		assistant,
		{
			"mcp_delegado_alias": "gris",
			"mcp_delegado_endpoint": endpoint or delegacao.endpoint_do_mcp(),
			"mcp_delegado_versao": versao,
		},
	)


def _status(token: str) -> str | None:
	return frappe.db.get_value("OAuth Bearer Token", token, "status")


def _autenticar(token: str, *, manter_sessao: bool = False) -> str:
	"""Caminho real de ``validate_oauth``; devolve o usuário da sessão.

	Sem ``manter_sessao``, volta ao Administrator no fim.
	"""
	anterior = (getattr(frappe.local, "request", None), getattr(frappe.local, "form_dict", None))
	construtor = EnvironBuilder(
		path=CAMINHO_MCP, method="POST", headers={"Authorization": f"Bearer {token}"}, json={}
	)
	frappe.local.request = RequisicaoWerkzeug(construtor.get_environ())
	frappe.local.form_dict = frappe._dict()
	try:
		frappe.set_user("Guest")
		validate_oauth(["Bearer", token])
		return frappe.session.user
	finally:
		frappe.local.request, frappe.local.form_dict = anterior
		if not manter_sessao:
			frappe.set_user("Administrator")


class TestToken(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		criar_usuario(ANA)

	def tearDown(self):
		frappe.db.rollback()

	def test_emite_token_curto_da_pessoa_com_escopo_do_mcp(self):
		token = delegacao.emitir_token(ANA)
		doc = frappe.get_doc("OAuth Bearer Token", token)
		self.assertEqual((doc.user, doc.scopes, doc.status), (ANA, ESCOPO_MCP, "Active"))
		self.assertEqual(frappe.db.get_value("OAuth Client", doc.client, "app_name"), delegacao.NOME_CLIENTE)
		restante = (doc.expiration_time - now_datetime()).total_seconds()
		self.assertTrue(0 < restante <= delegacao.VALIDADE_SEGUNDOS)

	def test_reaproveita_o_mesmo_cliente_oauth(self):
		um = frappe.db.get_value("OAuth Bearer Token", delegacao.emitir_token(ANA), "client")
		outro = frappe.db.get_value("OAuth Bearer Token", delegacao.emitir_token(ANA), "client")
		self.assertEqual(um, outro)

	def test_sem_usuario_nao_emite(self):
		for usuario in (None, "", "Guest"):
			with self.assertRaises(LLMConfigurationError):
				delegacao.emitir_token(usuario)

	def test_token_autentica_como_a_pessoa_e_revogado_deixa_de_autenticar(self):
		token = delegacao.emitir_token(ANA)
		self.assertEqual(_autenticar(token), ANA)
		delegacao.revogar_token(token)
		self.assertEqual(_status(token), "Revoked")
		self.assertEqual(_autenticar(token), "Guest")

	def test_limpeza_apaga_so_os_vencidos(self):
		novo = delegacao.emitir_token(ANA)
		velho = delegacao.emitir_token(ANA)
		frappe.db.set_value(
			"OAuth Bearer Token", velho, "expiration_time", add_to_date(now_datetime(), days=-2)
		)
		delegacao.limpar_tokens_vencidos()
		self.assertTrue(frappe.db.exists("OAuth Bearer Token", novo))
		self.assertFalse(frappe.db.exists("OAuth Bearer Token", velho))


class TestDestino(FrappeTestCase):
	def test_endpoint_deste_site_passa(self):
		delegacao.exigir_destino_confiavel("zz", {"versao": 1, "endpoint": delegacao.endpoint_do_mcp() + "/"})

	def test_outro_endpoint_falha_fechado(self):
		with self.assertRaises(LLMConfigurationError):
			delegacao.exigir_destino_confiavel(
				"zz", {"versao": 1, "endpoint": f"https://outro.exemplo{CAMINHO_MCP}"}
			)

	def test_versao_desconhecida_falha_fechado(self):
		with self.assertRaises(LLMConfigurationError):
			delegacao.exigir_destino_confiavel("zz", {"versao": 2, "endpoint": delegacao.endpoint_do_mcp()})


class TestTravaDeRota(FrappeTestCase):
	"""Pelo app WSGI real: prova que o hook ``before_request`` está ligado."""

	site = frappe.local.site

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.cliente = get_test_client()
		if not frappe.db.exists("Role", ROLE_ACOMPANHAMENTO):
			frappe.get_doc({"doctype": "Role", "role_name": ROLE_ACOMPANHAMENTO}).insert(
				ignore_permissions=True
			)
		criar_usuario(ANA, com_papel=False)
		frappe.get_doc("User", ANA).add_roles(ROLE_ACOMPANHAMENTO)
		# O app real abre a própria conexão: o token precisa estar gravado de verdade.
		cls.token = delegacao.emitir_token(ANA)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.db.delete("OAuth Bearer Token", {"access_token": cls.token})
		frappe.db.commit()
		super().tearDownClass()

	def _post(self, caminho, corpo=None):
		return make_request(
			target=self.cliente.post,
			args=(caminho,),
			kwargs={
				"data": json.dumps(corpo or {}),
				"headers": {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
			},
			site=self.site,
		)

	def test_token_do_mcp_funciona_no_endpoint_mcp(self):
		resposta = self._post(CAMINHO_MCP, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
		self.assertEqual(resposta.status_code, 200)
		nomes = {f["name"] for f in resposta.json["result"]["tools"]}
		self.assertIn("listar_sugestoes", nomes)
		self.assertNotIn("listar_transacoes", nomes)

	def test_token_do_mcp_nao_abre_o_resto_da_api(self):
		resposta = self._post("/api/method/frappe.auth.get_logged_user")
		self.assertEqual(resposta.status_code, 401)

	def test_hook_ignora_token_com_outros_escopos(self):
		frappe.local.request = RequisicaoWerkzeug(
			EnvironBuilder(path="/api/method/x", headers={"Authorization": "Bearer outro"}).get_environ()
		)
		try:
			with patch("gris.api.mcp.oauth.frappe.db.get_value", return_value="all openid"):
				restringir_token_mcp_ao_endpoint()
		finally:
			frappe.local.request = None


class TestSincronizacao(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		configurar()

	def tearDown(self):
		frappe.db.rollback()

	def test_grava_e_limpa_o_anuncio_de_delegacao(self):
		from gris.api.llm import axon_admin

		anuncio = {"version": 1, "alias": "gris", "endpoint": "https://gris.exemplo/mcp"}
		modelos = [{"id": "zz-chat", "x_axon": {"mcp_delegation": anuncio}}, {"id": "zz-resumos"}]
		with patch.object(axon_admin, "listar_modelos", return_value=modelos):
			axon_admin.sincronizar_assistants()
		self.assertEqual(
			delegacao.delegacao_do_assistant("zz-chat"),
			{"alias": "gris", "endpoint": "https://gris.exemplo/mcp", "versao": 1},
		)
		self.assertIsNone(delegacao.delegacao_do_assistant("zz-resumos"))

		with patch.object(axon_admin, "listar_modelos", return_value=[{"id": "zz-chat"}]):
			axon_admin.sincronizar_assistants()
		self.assertIsNone(delegacao.delegacao_do_assistant("zz-chat"))


class TestPedidosAoAxon(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		configurar()
		limpar_uso()
		criar_usuario(ANA)
		self.commit = patch("frappe.db.commit")
		self.commit.start()

	def tearDown(self):
		self.commit.stop()
		frappe.db.rollback()

	def test_stream_efemero_leva_historico_e_token_sem_conversation_id(self):
		historico = [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}]
		with patch("gris.api.llm.providers.axon.requests.post", return_value=RespostaFalsa()) as post:
			axon.abrir_stream(
				obter_config(),
				assistant="zz-chat",
				chave="axn_x",
				mensagem="e agora?",
				conversation_id="ignorado",
				historico=historico,
				token_mcp="tok",
			)
		corpo, cabecalhos = post.call_args.kwargs["json"], post.call_args.kwargs["headers"]
		self.assertNotIn("conversation_id", corpo)
		self.assertEqual(corpo["messages"], [*historico, {"role": "user", "content": "e agora?"}])
		self.assertEqual(cabecalhos["X-Axon-MCP-Authorization"], "Bearer tok")
		self.assertEqual(cabecalhos["x-axon-store"], "false")
		self.assertEqual(cabecalhos["Authorization"], "Bearer axn_x")

	def test_stream_sem_historico_continua_guardando_no_axon(self):
		with patch("gris.api.llm.providers.axon.requests.post", return_value=RespostaFalsa()) as post:
			axon.abrir_stream(
				obter_config(), assistant="zz-chat", chave="axn_x", mensagem="oi", conversation_id="c1"
			)
		self.assertEqual(post.call_args.kwargs["json"]["conversation_id"], "c1")
		self.assertNotIn("x-axon-store", post.call_args.kwargs["headers"])
		self.assertNotIn("X-Axon-MCP-Authorization", post.call_args.kwargs["headers"])

	def test_tarefa_com_assistant_delegado_usa_o_token_de_quem_pediu_e_revoga(self):
		_delegar("zz-resumos")
		with patch("gris.api.llm.providers.axon.requests.post", return_value=resposta_axon("Ata")) as post:
			self.assertEqual(
				axon.gerar(
					obter_config(), system_prompt="s", user_prompt="u", funcionalidade="ata", usuario=ANA
				),
				"Ata",
			)
		token = post.call_args.kwargs["headers"]["X-Axon-MCP-Authorization"].removeprefix("Bearer ")
		self.assertEqual(frappe.db.get_value("OAuth Bearer Token", token, "user"), ANA)
		self.assertEqual(_status(token), "Revoked")

	def test_tarefa_delegada_revoga_mesmo_quando_o_axon_falha(self):
		_delegar("zz-resumos")
		with patch(
			"gris.api.llm.providers.axon.requests.post", return_value=RespostaFalsa(status=502, corpo={})
		) as post:
			with self.assertRaises(Exception):
				axon.gerar(
					obter_config(), system_prompt="s", user_prompt="u", funcionalidade="ata", usuario=ANA
				)
		token = post.call_args.kwargs["headers"]["X-Axon-MCP-Authorization"].removeprefix("Bearer ")
		self.assertEqual(_status(token), "Revoked")

	def test_tarefa_delegada_sem_usuario_nem_chega_ao_axon(self):
		_delegar("zz-resumos")
		with patch("gris.api.llm.providers.axon.requests.post") as post:
			with self.assertRaises(LLMConfigurationError):
				axon.gerar(
					obter_config(), system_prompt="s", user_prompt="u", funcionalidade="ata", usuario=None
				)
		post.assert_not_called()

	def test_tarefa_sem_delegacao_nao_emite_token(self):
		antes = frappe.db.count("OAuth Bearer Token")
		with patch("gris.api.llm.providers.axon.requests.post", return_value=resposta_axon()) as post:
			axon.gerar(obter_config(), system_prompt="s", user_prompt="u", funcionalidade="ata", usuario=ANA)
		self.assertNotIn("X-Axon-MCP-Authorization", post.call_args.kwargs["headers"])
		self.assertEqual(frappe.db.count("OAuth Bearer Token"), antes)


class TestPermissoesPorPessoa(FrappeTestCase):
	"""O mesmo assistant, duas pessoas: cada token enxerga só o que os papéis dela permitem."""

	def setUp(self):
		frappe.set_user("Administrator")
		if not frappe.db.exists("Role", ROLE_ACOMPANHAMENTO):
			frappe.get_doc({"doctype": "Role", "role_name": ROLE_ACOMPANHAMENTO}).insert(
				ignore_permissions=True
			)
		criar_usuario(ANA, com_papel=False)
		criar_usuario(BIA, com_papel=False)
		frappe.get_doc("User", ANA).add_roles(ROLE_ACOMPANHAMENTO)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_catalogo_segue_o_dono_do_token(self):
		catalogos = {}
		for usuario in (ANA, BIA):
			token = delegacao.emitir_token(usuario)
			try:
				self.assertEqual(_autenticar(token, manter_sessao=True), usuario)
				catalogos[usuario] = {f["nome"] for f in registry.listar()}
			finally:
				frappe.set_user("Administrator")
		self.assertIn("listar_sugestoes", catalogos[ANA])
		self.assertNotIn("listar_sugestoes", catalogos[BIA])


class TestImportacao(FrappeTestCase):
	def test_delegacao_importa_sozinha_num_processo_novo(self):
		"""delegacao importa gris.api.llm, que importa delegacao: a ordem não pode quebrar."""
		import subprocess
		import sys

		for modulo in ("gris.api.mcp.delegacao", "gris.api.llm.providers.axon", "gris.api.assistente.chat"):
			resultado = subprocess.run(
				[sys.executable, "-c", f"import {modulo}"], capture_output=True, text=True, timeout=60
			)
			self.assertEqual(resultado.returncode, 0, resultado.stderr[-500:])
