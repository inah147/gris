# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Contas e chaves pessoais no Axon."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.llm import contas
from gris.api.llm.axon_admin import avaliar_chave
from gris.api.llm.errors import LLMConfigurationError
from gris.tests.llm_apoio import PAPEL, configurar, criar_usuario

ANA = "zz-axon-ana@example.com"
SEM_PAPEL = "zz-axon-sem-papel@example.com"
CHAVE = {
	"key_id": "0123456789abcdef",
	"key": "axn_0123456789abcdef_segredo-ana",
	"subject": "user:gris/zz-axon-ana",
}
SESSAO = {"subject": "svc:gris", "groups": ["gris"], "scopes": ["inference", "keys", "users"]}


def _admin(**sobrescreve):
	"""Dubla as chamadas /admin/v1 usadas por contas.garantir_conta."""
	padroes = {
		"me": SESSAO,
		"garantir_grupo": None,
		"criar_usuario": {"username": "zz-axon-ana"},
		"obter_usuario": None,
		"ativar_usuario": None,
		"adicionar_ao_grupo": None,
		"criar_chave": CHAVE,
		"revogar_chave": None,
		"desativar_usuario": None,
	}
	padroes.update(sobrescreve)
	return {
		nome: patch(
			f"gris.api.llm.contas.{nome}", **({"side_effect": v} if callable(v) else {"return_value": v})
		)
		for nome, v in padroes.items()
	}


def _sincronizacoes(enqueue):
	# frappe.enqueue é global: o save do User também enfileira tarefas do próprio Frappe.
	return [
		c for c in enqueue.call_args_list if c.args and c.args[0] == "gris.api.llm.contas.sincronizar_conta"
	]


class _ComPatches:
	def __init__(self, patches):
		self.patches = patches
		self.mocks = {}

	def __enter__(self):
		self.mocks = {nome: p.start() for nome, p in self.patches.items()}
		return self.mocks

	def __exit__(self, *exc):
		for p in self.patches.values():
			p.stop()


class TestContasAxon(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		configurar()
		frappe.db.delete("Conta Axon")
		criar_usuario(ANA)
		criar_usuario(SEM_PAPEL, com_papel=False)
		self.commit = patch("frappe.db.commit")
		self.commit.start()
		# Os casos de falha registram Error Log, que sobrevive ao rollback do teste.
		self.log_error = patch("frappe.log_error")
		self.log_error.start()

	def tearDown(self):
		self.log_error.stop()
		self.commit.stop()
		frappe.db.rollback()

	def test_username_base(self):
		self.assertEqual(contas.username_base("João.Silva+x@ex.com", "u"), "jo-o.silva-x")
		self.assertEqual(contas.username_base("12345@escoteiros.org.br", "u"), "12345")
		self.assertEqual(contas.username_base("__@x", "u"), "usuario")

	def test_cria_conta_e_chave_no_primeiro_uso(self):
		with _ComPatches(_admin()) as m:
			username, chave = contas.garantir_conta(ANA)
		self.assertEqual((username, chave), ("zz-axon-ana", CHAVE["key"]))
		m["criar_usuario"].assert_called_once()
		self.assertEqual(m["criar_usuario"].call_args.kwargs["grupos"], ["gris"])
		# Chave delegada: user:<servico da chave do sistema>/<username>, só com grupos que ela tem.
		self.assertEqual(m["criar_chave"].call_args.kwargs["subject"], "user:gris/zz-axon-ana")
		self.assertEqual(m["criar_chave"].call_args.kwargs["grupos"], ["gris"])
		conta = frappe.get_doc("Conta Axon", ANA)
		self.assertTrue(conta.ativa)
		self.assertEqual(conta.get_password("api_key"), CHAVE["key"])

	def test_chave_de_pessoa_nao_emite_chave_delegada(self):
		sessao = {**SESSAO, "subject": "user:fulano"}
		with _ComPatches(_admin(me=sessao)) as m, self.assertRaises(LLMConfigurationError):
			contas.garantir_conta(ANA)
		m["criar_chave"].assert_not_called()

	def test_grupo_fora_da_chave_do_sistema_nao_vai_na_chave_delegada(self):
		with _ComPatches(_admin(me={**SESSAO, "groups": []})) as m:
			contas.garantir_conta(ANA)
		self.assertEqual(m["criar_chave"].call_args.kwargs["grupos"], [])

	def test_avaliar_chave(self):
		self.assertEqual(avaliar_chave(SESSAO, "gris"), ([], []))
		# A chave só com inference + users (antes do escopo keys) não emite a chave pessoal.
		faltando, _ = avaliar_chave({**SESSAO, "scopes": ["inference", "users"]}, "gris")
		self.assertEqual(faltando, ["keys"])
		# admin cobre keys e users, mas não inference.
		faltando, _ = avaliar_chave({**SESSAO, "scopes": ["admin"]}, "gris")
		self.assertEqual(faltando, ["inference"])
		_, avisos = avaliar_chave({**SESSAO, "subject": "user:fulano", "groups": []}, "gris")
		self.assertEqual(len(avisos), 2)

	def test_segundo_uso_reaproveita_a_chave(self):
		with _ComPatches(_admin()):
			contas.garantir_conta(ANA)
		with _ComPatches(_admin()) as m:
			self.assertEqual(contas.garantir_conta(ANA)[1], CHAVE["key"])
		m["criar_chave"].assert_not_called()
		m["criar_usuario"].assert_not_called()

	def test_sem_papel_nao_ganha_conta(self):
		with _ComPatches(_admin()) as m, self.assertRaises(frappe.PermissionError):
			contas.garantir_conta(SEM_PAPEL)
		m["criar_usuario"].assert_not_called()

	def test_nome_ocupado_por_outra_pessoa_ganha_sufixo(self):
		def criar(cfg, *, username, **_):
			return None if username == "zz-axon-ana" else {"username": username}

		outra = {"username": "zz-axon-ana", "email": "outra@ex.com", "active": True, "groups": []}
		with _ComPatches(_admin(criar_usuario=criar, obter_usuario=outra)):
			username, _ = contas.garantir_conta(ANA)
		self.assertEqual(username, "zz-axon-ana-2")

	def test_nome_ocupado_pela_mesma_pessoa_e_reaproveitado(self):
		mesma = {"username": "zz-axon-ana", "email": ANA, "active": False, "groups": []}
		with _ComPatches(_admin(criar_usuario=None, obter_usuario=mesma)) as m:
			username, _ = contas.garantir_conta(ANA)
		self.assertEqual(username, "zz-axon-ana")
		m["ativar_usuario"].assert_called_once()
		m["adicionar_ao_grupo"].assert_called_once()

	def test_revogar(self):
		with _ComPatches(_admin()):
			contas.garantir_conta(ANA)
		with _ComPatches(_admin()) as m:
			contas.revogar_conta(ANA)
		m["revogar_chave"].assert_called_once()
		m["desativar_usuario"].assert_called_once()
		conta = frappe.get_doc("Conta Axon", ANA)
		self.assertFalse(conta.ativa)
		self.assertFalse(conta.key_id)

	def test_perder_o_papel_agenda_revogacao(self):
		with _ComPatches(_admin()):
			contas.garantir_conta(ANA)
		user = frappe.get_doc("User", ANA)
		with patch("gris.api.llm.contas.frappe.enqueue") as enqueue:
			user.remove_roles(PAPEL)
		sincronizacoes = _sincronizacoes(enqueue)
		self.assertEqual(len(sincronizacoes), 1)
		self.assertEqual(sincronizacoes[0].kwargs["usuario"], ANA)

	def test_manter_o_papel_nao_revoga(self):
		with _ComPatches(_admin()):
			contas.garantir_conta(ANA)
		user = frappe.get_doc("User", ANA)
		with patch("gris.api.llm.contas.frappe.enqueue") as enqueue:
			user.first_name = "ZZ Outro Nome"
			user.save(ignore_permissions=True)
		self.assertEqual(_sincronizacoes(enqueue), [])

	# ------------------------------------------------------------ concessão pelo papel

	def test_ganhar_o_papel_agenda_criacao(self):
		user = frappe.get_doc("User", SEM_PAPEL)
		with patch("gris.api.llm.contas.frappe.enqueue") as enqueue:
			user.add_roles(PAPEL)
		self.assertEqual([c.kwargs["usuario"] for c in _sincronizacoes(enqueue)], [SEM_PAPEL])

	def test_portal_de_acessos_agenda_criacao_e_revogacao(self):
		from gris.api.acessos.provisionamento import conceder_papel, revogar_papel

		with patch("gris.api.llm.contas.frappe.enqueue") as enqueue:
			conceder_papel(SEM_PAPEL, PAPEL, "teste")
			revogar_papel(SEM_PAPEL, PAPEL, "teste")
		self.assertEqual([c.kwargs["usuario"] for c in _sincronizacoes(enqueue)], [SEM_PAPEL, SEM_PAPEL])

	def test_portal_de_acessos_ignora_outros_papeis(self):
		from gris.api.acessos.provisionamento import conceder_papel

		with patch("gris.api.llm.contas.frappe.enqueue") as enqueue:
			conceder_papel(SEM_PAPEL, "Visualizador de festas", "teste")
		self.assertEqual(_sincronizacoes(enqueue), [])

	def test_sincronizar_cria_quando_tem_o_papel(self):
		with _ComPatches(_admin()) as m:
			contas.sincronizar_conta(ANA)
		m["criar_chave"].assert_called_once()
		self.assertTrue(frappe.db.get_value("Conta Axon", ANA, "ativa"))

	def test_sincronizar_revoga_quem_perdeu_o_papel(self):
		with _ComPatches(_admin()):
			contas.garantir_conta(ANA)
		frappe.get_doc("User", ANA).remove_roles(PAPEL)
		with _ComPatches(_admin()) as m:
			contas.sincronizar_conta(ANA)
		m["revogar_chave"].assert_called_once()
		self.assertFalse(frappe.db.get_value("Conta Axon", ANA, "ativa"))

	def test_sincronizar_nao_faz_nada_com_openrouter(self):
		configurar(provedor="OpenRouter")
		with _ComPatches(_admin()) as m:
			contas.sincronizar_conta(ANA)
		m["criar_usuario"].assert_not_called()
		self.assertFalse(frappe.db.exists("Conta Axon", ANA))

	def test_patch_poe_o_assistente_no_catalogo(self):
		from gris.patches import semear_acesso_assistente_ia as patch_catalogo

		frappe.db.delete("Etapa de Aprovacao de Acesso", {"parent": patch_catalogo.TITULO})
		frappe.db.delete("Acesso", {"papel": PAPEL})
		patch_catalogo.execute()
		patch_catalogo.execute()
		itens = frappe.get_all("Acesso", filters={"papel": PAPEL}, fields=["tipo", "solicitavel", "ativo"])
		self.assertEqual(len(itens), 1)
		self.assertEqual((itens[0].tipo, itens[0].solicitavel, itens[0].ativo), ("Papel do Gris", 1, 1))
