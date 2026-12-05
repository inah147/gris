# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Ícones dos ODS (gris.api.gestao_de_projetos.ods)."""

from __future__ import annotations

import os

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.gestao_de_projetos.ods import TOTAL_ODS, imagem_ods, ods_com_imagem


class TestImagemOds(FrappeTestCase):
	def test_nome_vira_arquivo_com_dois_digitos(self):
		self.assertEqual(imagem_ods("ODS 04"), "/assets/gris/images/ods/ods-04.svg")
		self.assertEqual(imagem_ods("ODS 17"), "/assets/gris/images/ods/ods-17.svg")

	def test_sem_numero_valido_nao_tem_icone(self):
		for nome in (None, "", "ODS", "ODS 00", "ODS 18"):
			self.assertIsNone(imagem_ods(nome), nome)

	def test_todos_os_icones_existem_no_app(self):
		pasta = frappe.get_app_path("gris", "public", "images", "ods")
		for n in range(1, TOTAL_ODS + 1):
			self.assertTrue(os.path.isfile(os.path.join(pasta, f"ods-{n:02d}.svg")), n)

	def test_ods_com_imagem_mantem_ordem_e_tira_repetido(self):
		nomes = frappe.get_all("ODS Projeto", pluck="name", order_by="name desc", limit=2)
		if len(nomes) < 2:
			self.skipTest("sem ODS cadastrados")
		itens = ods_com_imagem([nomes[0], nomes[1], nomes[0], ""])
		self.assertEqual([o.name for o in itens], nomes)
		self.assertTrue(all(o.titulo and o.imagem for o in itens))
