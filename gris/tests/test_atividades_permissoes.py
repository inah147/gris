# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Quem vê e quem gere uma atividade: papéis do calendário, coordenadores e financeiro."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.atividades import mapas, permissoes

DOMINIO = "example.com"
COORDENADORA = f"zz-atv-coordenadora@{DOMINIO}"
OUTRO_ADULTO = f"zz-atv-outro@{DOMINIO}"
VISUALIZADOR = f"zz-atv-visualizador@{DOMINIO}"
FINANCEIRO = f"zz-atv-financeiro@{DOMINIO}"
GESTOR = f"zz-atv-gestor@{DOMINIO}"
SEM_PAPEL = f"zz-atv-sem-papel@{DOMINIO}"


def _usuario(email: str, papeis: tuple[str, ...] = ()) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "ZZ Teste", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.set("roles", [])
	for papel in papeis:
		user.append("roles", {"role": papel})
	user.save(ignore_permissions=True)
	return email


def _associado(email: str) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": f"ZZ Adulto {email.split('@')[0]}",
			"cpf": frappe.generate_hash(length=32),
			"data_de_nascimento": "1990-01-01",
			"categoria": "Escotista",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Associado", doc.name, "id_escoteiros", email, update_modified=False)
	return doc.name


class TestPermissoesDaAtividade(FrappeTestCase):
	def setUp(self):
		patcher = patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
		self.addCleanup(patcher.stop)
		patcher.start()
		frappe.set_user("Administrator")
		for email in (COORDENADORA, OUTRO_ADULTO, SEM_PAPEL):
			_usuario(email)
		_usuario(VISUALIZADOR, ("Visualizador Calendario",))
		_usuario(FINANCEIRO, ("Gestor Financeiro",))
		_usuario(GESTOR, ("Gestor Calendario",))
		self.coordenadora = _associado(COORDENADORA)
		_associado(OUTRO_ADULTO)
		self.minha = self._atividade("ZZ Minha", coordenadores=[{"associado": self.coordenadora}])
		self.alheia = self._atividade("ZZ Alheia", tem_cobranca=1)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _atividade(self, nome, **campos) -> str:
		return (
			frappe.get_doc(
				{
					"doctype": "Calendario",
					"atividade": nome,
					"inicio": "2027-03-13 08:00:00",
					"termino": "2027-03-13 18:00:00",
					"todo_o_grupo": 1,
					**campos,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def test_coordenadora_gere_a_propria_e_nao_a_dos_outros(self):
		self.assertTrue(permissoes.eh_coordenador(self.minha, COORDENADORA))
		self.assertTrue(permissoes.pode_gerir_atividade(self.minha, COORDENADORA))
		self.assertTrue(permissoes.pode_ver_atividade(self.minha, COORDENADORA))
		self.assertFalse(permissoes.pode_gerir_atividade(self.alheia, COORDENADORA))
		self.assertFalse(permissoes.pode_ver_atividade(self.alheia, COORDENADORA))
		self.assertFalse(permissoes.pode_gerir_atividade(self.minha, OUTRO_ADULTO))

	def test_pagina_edita_tudo_so_para_quem_edita_o_calendario(self):
		from gris.api.atividades.pagina import contexto_da_atividade
		from gris.api.calendario.atividades import salvar_atividade

		frappe.set_user(GESTOR)
		self.assertTrue(contexto_da_atividade(self.minha)["pode_editar_tudo"])
		salvar_atividade(
			{
				"name": self.minha,
				"tipo": "atv",
				"titulo": "ZZ Minha renomeada",
				"ini": "2027-03-20",
				"fim": "2027-03-21",
				"dia_inteiro": 1,
				"nivel": "Distrital",
				"todo_o_grupo": 0,
				"secoes": [{"secao": "ZZ Tropa", "visita": 1}],
			},
			previa=0,
		)
		doc = frappe.get_doc("Calendario", self.minha)
		self.assertEqual(
			(doc.atividade, str(doc.inicio), doc.nivel, [s.secao for s in doc.secoes]),
			("ZZ Minha renomeada", "2027-03-20 00:00:00", "Distrital", ["ZZ Tropa"]),
		)

		# A coordenação manda o formulário inteiro, mas nome, datas, seções e nível não mudam.
		frappe.set_user(COORDENADORA)
		self.assertFalse(contexto_da_atividade(self.minha)["pode_editar_tudo"])
		salvar_atividade(
			{
				"name": self.minha,
				"tipo": "atv",
				"titulo": "ZZ Outro nome",
				"ini": "2027-05-01",
				"fim": "2027-05-01",
				"dia_inteiro": 1,
				"nivel": "Mundial",
				"todo_o_grupo": 1,
				"descricao": "Levar lanterna",
			},
			previa=0,
		)
		doc = frappe.get_doc("Calendario", self.minha)
		self.assertEqual(
			(doc.atividade, str(doc.inicio), doc.nivel, doc.todo_o_grupo, doc.descricao),
			("ZZ Minha renomeada", "2027-03-20 00:00:00", "Distrital", 0, "Levar lanterna"),
		)

	def test_coordenadora_inativa_perde_a_gestao(self):
		frappe.db.set_value("Associado", self.coordenadora, "status_no_grupo", "Inativo")

		self.assertFalse(permissoes.pode_gerir_atividade(self.minha, COORDENADORA))

	def test_visualizador_ve_mas_nao_gere(self):
		self.assertTrue(permissoes.pode_ver_atividade(self.minha, VISUALIZADOR))
		self.assertFalse(permissoes.pode_gerir_atividade(self.minha, VISUALIZADOR))

	def test_gestor_do_calendario_e_system_manager_gerem(self):
		self.assertTrue(permissoes.pode_gerir_atividade(self.alheia, GESTOR))
		self.assertTrue(permissoes.pode_gerir_atividade(self.alheia, "Administrator"))

	def test_financeiro_ve_so_atividade_com_cobranca(self):
		self.assertTrue(permissoes.pode_ver_atividade(self.alheia, FINANCEIRO))
		self.assertTrue(permissoes.pode_ver_pagamentos(self.alheia, FINANCEIRO))
		self.assertFalse(permissoes.pode_ver_atividade(self.minha, FINANCEIRO))
		self.assertFalse(permissoes.pode_gerir_atividade(self.alheia, FINANCEIRO))
		self.assertTrue(permissoes.eh_gestor_financeiro(FINANCEIRO))

	def test_pagamentos_so_com_cobranca(self):
		self.assertFalse(permissoes.pode_ver_pagamentos(self.minha, COORDENADORA))

	def test_exigir_gerir_levanta_permission_error(self):
		frappe.set_user(OUTRO_ADULTO)
		with self.assertRaises(frappe.PermissionError):
			permissoes.exigir_gerir(self.minha)
		frappe.set_user(COORDENADORA)
		permissoes.exigir_gerir(self.minha)

	def test_proxy_recusa_quem_nao_edita_nem_coordena(self):
		frappe.set_user(SEM_PAPEL)
		with self.assertRaises(frappe.PermissionError):
			mapas.sugerir_enderecos("Rua das Flores")
		frappe.set_user(VISUALIZADOR)
		with self.assertRaises(frappe.PermissionError):
			mapas.detalhar_endereco("ChIJ-teste-0123456789")

	@patch("gris.utils.google_maps.autocompletar")
	def test_proxy_nao_chama_o_google_com_texto_curto_ou_sem_chave(self, autocompletar):
		frappe.set_user(COORDENADORA)
		self.assertEqual(mapas.sugerir_enderecos("ab"), {"ok": True, "sugestoes": []})
		with patch("gris.utils.google_maps.disponivel", return_value=False):
			self.assertEqual(mapas.sugerir_enderecos("Rua das Flores")["codigo"], "sem_chave")
		autocompletar.assert_not_called()

	@patch("gris.utils.google_maps.autocompletar", return_value={"ok": True, "sugestoes": []})
	@patch("gris.utils.google_maps.disponivel", return_value=True)
	def test_proxy_atende_quem_coordena(self, _disponivel, autocompletar):
		frappe.set_user(COORDENADORA)

		self.assertTrue(mapas.sugerir_enderecos("Rua das Flores", "sessao-0123456789")["ok"])
		self.assertEqual(autocompletar.call_args.args[:2], ("Rua das Flores", "sessao-0123456789"))
