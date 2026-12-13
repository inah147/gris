"""Meu Painel: a área do próprio associado (Minha ficha e Contribuição Mensal)."""

import datetime
import hashlib
from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.ficha_associado import montar_ficha
from gris.api.portal_access import build_sidebar, user_has_access
from gris.www.meu_painel import contribuicao as pagina_contribuicao
from gris.www.meu_painel import minha_ficha as pagina_ficha

EMAIL_PIONEIRO = "pioneiro.meu.painel@escoteiros.org.br"
EMAIL_ESCOTISTA = "escotista.meu.painel@escoteiros.org.br"
EMAIL_SEM_CADASTRO = "familia.meu.painel@exemplo.com"


def _associado(cpf: str, nome: str, categoria: str, login: str | None = None) -> str:
	name = hashlib.md5(cpf.encode("utf-8")).hexdigest()
	if not frappe.db.exists("Associado", name):
		frappe.get_doc(
			{
				"doctype": "Associado",
				"cpf": cpf,
				"nome_completo": nome,
				"data_de_nascimento": "2006-01-01",
				"categoria": categoria,
				"status_no_grupo": "Ativo",
				"status_cobranca": "Ativo",
				"valor_contribuicao": 60.0,
			}
		).insert(ignore_permissions=True)
	# Gravar o login pelo documento dispararia a integração com o Google Workspace.
	frappe.db.set_value("Associado", name, "id_escoteiros", login, update_modified=False)
	return name


def _atrasado(associado: str, valor: float = 70) -> None:
	frappe.get_doc(
		{
			"doctype": "Pagamento Contribuicao Mensal",
			"associado": associado,
			"mes_de_referencia": datetime.date.today().replace(day=1),
			"status": "Atrasado",
			"valor": valor,
		}
	).insert(ignore_permissions=True)


def _como(user: str):
	return mock.patch.object(frappe, "session", frappe._dict(user=user))


def _meu_painel_no_menu(user: str) -> list[str] | None:
	with _como(user):
		for item in build_sidebar(user):
			if item["path"] == "/meu_painel":
				return [filho["path"] for filho in item.get("children", [])]
	return None


class TestMeuPainel(FrappeTestCase):
	def setUp(self):
		self.pioneiro = _associado("99000000701", "Pioneira do Painel", "Beneficiário", EMAIL_PIONEIRO)
		self.escotista = _associado("99000000702", "Escotista do Painel", "Escotista", EMAIL_ESCOTISTA)
		self.irmao = _associado("99000000703", "Irmão da Pioneira", "Beneficiário")
		for associado in (self.pioneiro, self.irmao):
			for pagamento in frappe.get_all(
				"Pagamento Contribuicao Mensal", filters={"associado": associado}, pluck="name"
			):
				frappe.delete_doc(
					"Pagamento Contribuicao Mensal", pagamento, force=True, ignore_permissions=True
				)
		_atrasado(self.pioneiro)
		_atrasado(self.irmao, 90)

	def tearDown(self):
		frappe.db.rollback()

	# Navegação e acesso ---------------------------------------------------------------

	def test_beneficiario_ve_ficha_e_contribuicao_logo_abaixo_do_inicio(self):
		self.assertEqual(
			_meu_painel_no_menu(EMAIL_PIONEIRO),
			["/meu_painel/minha_ficha", "/meu_painel/contribuicao", "/meu_painel/atividades"],
		)
		with _como(EMAIL_PIONEIRO):
			caminhos = [item["path"] for item in build_sidebar(EMAIL_PIONEIRO)]
		self.assertEqual(caminhos[:2], ["/inicio", "/meu_painel"])

	def test_escotista_ve_a_ficha_e_as_atividades_sem_contribuicao(self):
		self.assertEqual(
			_meu_painel_no_menu(EMAIL_ESCOTISTA), ["/meu_painel/minha_ficha", "/meu_painel/atividades"]
		)
		self.assertFalse(user_has_access("/meu_painel/contribuicao", user=EMAIL_ESCOTISTA))

	def test_sem_cadastro_de_associado_nao_ve_o_modulo(self):
		self.assertIsNone(_meu_painel_no_menu(EMAIL_SEM_CADASTRO))
		self.assertFalse(user_has_access("/meu_painel", user=EMAIL_SEM_CADASTRO))
		self.assertFalse(user_has_access("/meu_painel", user="Guest"))

	def test_system_manager_sem_cadastro_nao_ve_o_modulo(self):
		self.assertFalse(frappe.db.exists("Associado", {"id_escoteiros": "Administrator"}))
		self.assertFalse(
			user_has_access("/meu_painel/minha_ficha", user="Administrator", roles=["System Manager"])
		)
		self.assertIsNone(_meu_painel_no_menu("Administrator"))

	# Contribuição Mensal --------------------------------------------------------------

	def _contexto_contribuicao(self, user: str) -> frappe._dict:
		contexto = frappe._dict()
		with _como(user), mock.patch.object(pagina_contribuicao, "enrich_context"):
			pagina_contribuicao.get_context(contexto)
		return contexto

	def test_contribuicao_mostra_so_o_proprio_associado_com_botao_de_pagar(self):
		contexto = self._contexto_contribuicao(EMAIL_PIONEIRO)

		self.assertEqual([b["id"] for b in contexto.beneficiarios], [self.pioneiro])
		self.assertEqual(contexto.contribuicao["id"], self.pioneiro)
		self.assertEqual(contexto.total_pendente, 70)
		self.assertIn("/contribuicao/", contexto.contribuicao["link_pagamento"])
		self.assertNotIn("infinitepay", contexto.contribuicao["link_pagamento"].lower())

	def test_contribuicao_ignora_associado_passado_na_url(self):
		with mock.patch.dict(frappe.local.form_dict, {"name": self.irmao, "associado": self.irmao}):
			contexto = self._contexto_contribuicao(EMAIL_PIONEIRO)
		self.assertEqual([b["id"] for b in contexto.beneficiarios], [self.pioneiro])

	def test_contribuicao_sem_pendencia_nao_tem_botao(self):
		frappe.db.set_value("Pagamento Contribuicao Mensal", {"associado": self.pioneiro}, "status", "Pago")
		contexto = self._contexto_contribuicao(EMAIL_PIONEIRO)
		self.assertIsNone(contexto.contribuicao["link_pagamento"])
		self.assertEqual(contexto.total_pendente, 0)

	def test_contribuicao_recusa_quem_nao_e_beneficiario(self):
		with self.assertRaises(frappe.PermissionError):
			self._contexto_contribuicao(EMAIL_ESCOTISTA)

	# Minha ficha ----------------------------------------------------------------------

	def test_minha_ficha_abre_o_proprio_cadastro_somente_leitura(self):
		contexto = frappe._dict()
		with (
			_como(EMAIL_PIONEIRO),
			mock.patch.object(pagina_ficha, "enrich_context"),
			mock.patch.dict(frappe.local.form_dict, {"name": self.irmao}),
		):
			pagina_ficha.get_context(contexto)

		self.assertEqual(contexto.associado.name, self.pioneiro)
		self.assertTrue(contexto.ficha_propria)
		self.assertFalse(contexto.can_edit_member)
		self.assertIn("data-editando", contexto.colocated_js)
		self.assertIn(".ficha-id", contexto.colocated_css)

	def test_ficha_propria_trava_tudo_mesmo_para_gestor(self):
		doc = frappe.get_doc("Associado", self.pioneiro)
		contexto = frappe._dict()
		papeis = {"Gestor de Associados", "Gestor de Adultos", "Acesso ao Desk", "System Manager"}
		montar_ficha(contexto, doc, papeis, can_manage_member_admin=True, ficha_propria=True)

		campos = contexto.group_registro + contexto.group_responsaveis
		self.assertTrue(campos)
		self.assertFalse(any(campo["editable"] for campo in campos))
		self.assertFalse(contexto.can_edit_member)
		self.assertFalse(contexto.can_manage_member_admin)
		self.assertFalse(contexto.can_create_associate_user)
		self.assertFalse(contexto.pode_gerenciar_funcoes)
		self.assertTrue(all(r["url"] is None for r in contexto.responsaveis_vinculados))

	def test_ficha_da_gestao_continua_editavel(self):
		doc = frappe.get_doc("Associado", self.pioneiro)
		contexto = frappe._dict()
		montar_ficha(contexto, doc, {"Gestor de Associados"}, can_manage_member_admin=True)
		self.assertTrue(contexto.can_edit_member)
		self.assertFalse(contexto.ficha_propria)
		self.assertTrue(any(campo["editable"] for campo in contexto.group_responsaveis))

	def test_templates_compilam(self):
		for template in (
			"gris/www/meu_painel/index.html",
			"gris/www/meu_painel/minha_ficha.html",
			"gris/www/meu_painel/contribuicao.html",
			"gris/www/associados/detalhe.html",
			"gris/www/responsavel/contribuicoes.html",
		):
			self.assertTrue(frappe.get_template(template), template)
