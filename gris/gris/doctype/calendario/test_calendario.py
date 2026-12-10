# Copyright (c) 2025, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt

"""Regras do documento `Calendario`: uma atividade com as seções que participam.

``abertura_geral`` é do grupo todo e libera o dia para todos os ramos: liga
``todo_o_grupo`` e limpa as seções (e com elas os flags de visita, que ficariam escondidos
e voltariam a valer ao desmarcar a abertura). ``permite_visita_novos_associados`` é por
seção, na linha filha.
"""

from itertools import count
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

_seq = count(1)


class TestCalendario(FrappeTestCase):
	def setUp(self):
		# Qualquer save de Calendario avisa o grupo de métodos no WhatsApp; aqui só interessa
		# o que foi gravado.
		patcher = patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario")
		self.addCleanup(patcher.stop)
		self.notificar = patcher.start()

	def tearDown(self):
		# FrappeTestCase faz rollback por classe: sem isto o `id` do teste anterior vaza e
		# vira DuplicateEntryError (o campo é unique e serve de autoname).
		frappe.db.rollback()

	def _criar(self, secoes=("Alcateia",), visita=(), **campos):
		doc = frappe.get_doc(
			{
				"doctype": "Calendario",
				"id": f"TST-FLAG-{next(_seq):04d}",
				"atividade": "Atividade de teste",
				"inicio": "2026-05-02 08:00:00",
				"termino": "2026-05-02 18:00:00",
				"secoes": [
					{"secao": s, "permite_visita_novos_associados": 1 if s in visita else 0} for s in secoes
				],
				**campos,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc

	def test_uma_atividade_guarda_varias_secoes(self):
		doc = self._criar(secoes=("Alcateia", "Tropa", "Clã"))

		self.assertEqual([linha.secao for linha in doc.secoes], ["Alcateia", "Tropa", "Clã"])

	def test_id_e_gerado_quando_vem_vazio(self):
		doc = frappe.get_doc(
			{
				"doctype": "Calendario",
				"atividade": "Sem id",
				"inicio": "2026-05-02 08:00:00",
				"termino": "2026-05-02 18:00:00",
				"todo_o_grupo": 1,
			}
		).insert(ignore_permissions=True)

		self.assertTrue(doc.id)
		self.assertEqual(doc.name, doc.id)

	def test_flag_de_visitacao_fica_na_secao(self):
		doc = self._criar(secoes=("Alcateia", "Tropa"), visita=("Tropa",))

		flags = {linha.secao: linha.permite_visita_novos_associados for linha in doc.secoes}
		self.assertEqual(flags, {"Alcateia": 0, "Tropa": 1})

	def test_abertura_geral_vira_grupo_todo_e_limpa_as_secoes(self):
		doc = self._criar(secoes=("Alcateia",), visita=("Alcateia",), abertura_geral=1)

		self.assertEqual(doc.todo_o_grupo, 1)
		self.assertEqual(doc.secoes, [])

	def test_desmarcar_a_abertura_geral_nao_reacende_o_flag(self):
		doc = self._criar(secoes=("Alcateia",), visita=("Alcateia",), abertura_geral=1)

		doc.abertura_geral = 0
		doc.save(ignore_permissions=True)

		self.assertEqual(doc.secoes, [])

	def test_abertura_geral_forca_o_nome_da_atividade(self):
		doc = self._criar(atividade="Reunião comum", abertura_geral=1)

		self.assertEqual(doc.atividade, "Abertura Geral")

	def test_sem_atividade_com_flag_de_visitacao_e_rejeitado(self):
		with self.assertRaises(frappe.ValidationError):
			self._criar(sem_atividade=1, visita=("Alcateia",))

	def test_sem_atividade_com_abertura_geral_e_rejeitado(self):
		with self.assertRaises(frappe.ValidationError):
			self._criar(sem_atividade=1, abertura_geral=1)

	def test_sem_secao_e_sem_grupo_todo_e_rejeitado(self):
		with self.assertRaises(frappe.ValidationError):
			self._criar(secoes=())

	def test_secao_repetida_e_rejeitada(self):
		with self.assertRaises(frappe.ValidationError):
			self._criar(secoes=("Tropa", "Tropa"))

	def test_termino_antes_do_inicio_e_rejeitado(self):
		with self.assertRaises(frappe.ValidationError):
			self._criar(inicio="2026-05-02 18:00:00", termino="2026-05-02 08:00:00")

	def test_alterar_secoes_avisa_uma_vez_com_quem_entrou_e_saiu(self):
		doc = self._criar(secoes=("Alcateia", "Tropa"))
		self.notificar.reset_mock()

		doc.set("secoes", [{"secao": "Tropa"}, {"secao": "Clã"}])
		doc.save(ignore_permissions=True)

		self.notificar.assert_called_once()
		mudancas = self.notificar.call_args.kwargs["changed_fields"]
		self.assertEqual(mudancas["secoes"], (["Alcateia", "Tropa"], ["Clã", "Tropa"]))
		self.assertEqual(self.notificar.call_args.kwargs["secoes"], ["Tropa", "Clã"])

	# ---------------------------------------------------------------- o que a atividade usa

	def test_abertura_geral_e_sem_atividade_nunca_tem_lista_nem_cobranca(self):
		abertura = self._criar(secoes=(), abertura_geral=1, tem_participantes=1, tem_cobranca=1)
		sem = self._criar(sem_atividade=1, tem_participantes=1, tem_cobranca=1)

		for doc in (abertura, sem):
			self.assertEqual((doc.tem_participantes, doc.tem_cobranca), (0, 0))

	def test_cobranca_sem_lista_e_recusada(self):
		with self.assertRaises(frappe.ValidationError):
			self._criar(tem_participantes=0, tem_cobranca=1)

	def test_atividade_nasce_com_lista_e_sem_cobranca(self):
		doc = self._criar()

		self.assertEqual((doc.tem_participantes, doc.tem_cobranca), (1, 0))

	def test_coordenadas_invalidas_viram_so_texto(self):
		doc = self._criar(endereco="Rua Exemplo, 100", place_id="ChIJ-x", latitude=120, longitude=10)

		self.assertEqual(doc.endereco, "Rua Exemplo, 100")
		self.assertIsNone(doc.latitude)
		self.assertEqual(doc.place_id, "")

	def test_sem_atividade_nao_tem_endereco(self):
		doc = self._criar(sem_atividade=1, endereco="Rua Exemplo", ponto_de_encontro="Sede")

		self.assertEqual((doc.endereco, doc.ponto_de_encontro), ("", ""))
