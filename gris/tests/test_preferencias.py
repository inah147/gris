# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Atalhos da barra do celular e da página inicial (gris.api.preferencias)."""

from __future__ import annotations

import json

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api import preferencias
from gris.api.portal_access import enrich_context

USUARIO = "Administrator"


def _modulo(chave):
	return frappe._dict(chave=chave, rotulo=chave.title(), rotulo_curto=chave, icone="x", url=f"/{chave}")


class _ComDefaultsLimpos(FrappeTestCase):
	def setUp(self):
		frappe.set_user(USUARIO)
		self._limpar()

	def tearDown(self):
		frappe.set_user(USUARIO)
		self._limpar()
		frappe.db.rollback()

	def _limpar(self):
		for config in preferencias.DESTINOS.values():
			frappe.defaults.clear_user_default(config.chave, user=USUARIO)


class TestSalvarAtalhos(_ComDefaultsLimpos):
	def test_barra_descarta_sem_acesso_duplicado_e_excesso(self):
		acessiveis = [m.chave for m in preferencias.modulos_acessiveis(USUARIO)]
		pedido = ["modulo-inexistente", acessiveis[0], acessiveis[0], *acessiveis[1:7]]
		resposta = preferencias.salvar_atalhos("barra", json.dumps(pedido))
		self.assertEqual(resposta["atalhos"], acessiveis[:4])
		self.assertEqual([m.chave for m in resposta["itens"]], acessiveis[:4])
		self.assertEqual(preferencias._salvos("barra", USUARIO), acessiveis[:4])

	def test_inicio_corta_em_oito_e_nao_mexe_na_barra(self):
		acessiveis = [m.chave for m in preferencias.modulos_acessiveis(USUARIO)]
		resposta = preferencias.salvar_atalhos("inicio", acessiveis[:10])
		self.assertEqual(resposta["atalhos"], acessiveis[:8])
		self.assertIsNone(preferencias._salvos("barra", USUARIO))

	def test_destino_invalido(self):
		with self.assertRaises(frappe.ValidationError):
			preferencias.salvar_atalhos("rodape", ["associados"])

	def test_lista_invalida(self):
		with self.assertRaises(frappe.ValidationError):
			preferencias.salvar_atalhos("barra", "não é json")

	def test_visitante_nao_salva(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			preferencias.salvar_atalhos("barra", ["associados"])


class TestAtalhosEscolhidos(_ComDefaultsLimpos):
	def test_barra_sem_escolha_mantem_o_trio_de_antes_filtrado_por_acesso(self):
		modulos = [_modulo(c) for c in ("financeiro", "compras", "calendario")]
		self.assertEqual(
			preferencias.atalhos_escolhidos("barra", USUARIO, modulos), ["calendario", "financeiro"]
		)

	def test_inicio_sem_escolha_pega_os_oito_primeiros(self):
		modulos = [_modulo(f"m{i}") for i in range(10)]
		self.assertEqual(
			preferencias.atalhos_escolhidos("inicio", USUARIO, modulos), [f"m{i}" for i in range(8)]
		)

	def test_lista_vazia_salva_continua_vazia(self):
		frappe.defaults.set_user_default(preferencias.DESTINOS["barra"].chave, "[]", user=USUARIO)
		modulos = [_modulo(c) for c in ("calendario", "associados")]
		self.assertEqual(preferencias.atalhos_escolhidos("barra", USUARIO, modulos), [])

	def test_modulo_que_perdeu_acesso_some_e_ordem_fica(self):
		frappe.defaults.set_user_default(
			preferencias.DESTINOS["barra"].chave,
			json.dumps(["festas", "compras", "calendario"]),
			user=USUARIO,
		)
		modulos = [_modulo(c) for c in ("calendario", "compras")]
		self.assertEqual(
			preferencias.atalhos_escolhidos("barra", USUARIO, modulos), ["compras", "calendario"]
		)

	def test_valor_corrompido_cai_no_padrao(self):
		frappe.defaults.set_user_default(preferencias.DESTINOS["barra"].chave, "{quebrado", user=USUARIO)
		modulos = [_modulo("calendario")]
		self.assertEqual(preferencias.atalhos_escolhidos("barra", USUARIO, modulos), ["calendario"])


class TestBarraNoShell(_ComDefaultsLimpos):
	def test_enrich_context_traz_a_barra_escolhida(self):
		acessiveis = [m.chave for m in preferencias.modulos_acessiveis(USUARIO)]
		escolha = [acessiveis[2], acessiveis[0]]
		preferencias.salvar_atalhos("barra", escolha)
		contexto = enrich_context(frappe._dict(), "/inicio")
		self.assertEqual([m.chave for m in contexto.barra_inferior], escolha)
		self.assertTrue(all(m.rotulo_curto and m.url for m in contexto.barra_inferior))

	def test_visitante_fica_so_com_o_inicio(self):
		frappe.set_user("Guest")
		contexto = enrich_context(frappe._dict(), "/inicio")
		self.assertEqual(contexto.barra_inferior, [])
