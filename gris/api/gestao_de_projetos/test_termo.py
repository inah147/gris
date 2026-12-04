# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt
"""Termo de abertura gravado por parte."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.api.gestao_de_projetos import termo as T
from gris.gestao_de_projetos.doctype.projeto import projeto as P


def _associado(nome: str, categoria: str = "Dirigente") -> str:
	pessoa = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": f"Teste Termo {nome}",
			"cpf": frappe.generate_hash(length=32),
			"email": f"{nome.lower()}@termo.teste.gris",
			"telefone": "+55-11900000000",
			"data_de_nascimento": "1990-01-01",
			"categoria": categoria,
			"status_no_grupo": "Ativo",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	return pessoa.name


class TestTermo(FrappeTestCase):
	def setUp(self):
		self.enqueue = patch("frappe.enqueue")
		self.enqueue.start()
		self.coord = _associado("Coord")
		self.padrinho = _associado("Padrinho")
		self.membro = _associado("Membro")
		self.diretor = _associado("Diretor")
		self.diretoria = patch.object(P, "_get_stage_associados_by_function", return_value=[self.diretor])
		self.diretoria.start()

	def tearDown(self):
		self.diretoria.stop()
		self.enqueue.stop()
		frappe.db.rollback()

	def _novo(self):
		r = T.salvar_parte_do_termo(
			"dados_gerais",
			{
				"nome_do_projeto": "Horta",
				"coordenador": self.coord,
				"data_de_inicio": "2027-02-06",
				"data_de_termino": "2027-07-31",
			},
		)
		return r["name"], r

	def _linhas(self, name):
		doc = frappe.get_doc("Projeto", name)
		return P._get_normalized_envolvidos(doc, strict=False, include_legacy=True)

	def test_dados_gerais_cria_rascunho_com_coordenacao_e_diretoria(self):
		name, r = self._novo()
		self.assertEqual(frappe.db.get_value("Projeto", name, "status"), "Rascunho")
		linhas = self._linhas(name)
		coord = [x for x in linhas if x["coordenador"]]
		self.assertEqual([x["associado"] for x in coord], [self.coord])
		diretoria = [x for x in linhas if x["origem_regra_aprovador"] == P.APPROVER_ORIGIN_DIRETOR]
		self.assertEqual([x["associado"] for x in diretoria], [self.diretor])
		self.assertTrue(r["checklist"])

	def test_sem_projeto_so_aceita_dados_gerais(self):
		with self.assertRaises(frappe.ValidationError):
			T.salvar_parte_do_termo("objetivos", {"linhas": []})
		with self.assertRaises(frappe.ValidationError):
			T.salvar_parte_do_termo("dados_gerais", {"nome_do_projeto": "Sem coordenação"})

	def test_pessoas_monta_padrinho_equipe_e_mantem_diretoria(self):
		name, _ = self._novo()
		r = T.salvar_parte_do_termo(
			"pessoas",
			{
				"padrinho": {"tipo_pessoa": "Associado", "docname": self.padrinho},
				"equipe": [
					{
						"tipo_pessoa": "Associado",
						"docname": self.membro,
						"funcao": "Logística",
						"participa_avaliacao": 0,
					}
				],
			},
			projeto_name=name,
		)
		linhas = {x["associado"]: x for x in self._linhas(name)}
		self.assertTrue(linhas[self.padrinho]["padrinho_orientador"])
		self.assertEqual(linhas[self.padrinho]["origem_regra_aprovador"], P.APPROVER_ORIGIN_PADRINHO)
		self.assertEqual(linhas[self.membro]["funcao"], "Logística")
		self.assertEqual(linhas[self.membro]["participa_avaliacao"], 0)
		self.assertFalse(linhas[self.membro]["aprovador"])
		self.assertEqual(linhas[self.diretor]["origem_regra_aprovador"], P.APPROVER_ORIGIN_DIRETOR)
		self.assertTrue(linhas[self.coord]["coordenador"])
		rotulos = [e["rotulo"] for e in r["aprovacao"]]
		self.assertEqual(len(rotulos), 2)
		self.assertEqual([p["nome"] for p in r["pessoas"]["equipe"]], ["Teste Termo Membro"])

	def test_gravar_outra_parte_nao_mexe_nas_pessoas(self):
		"""O motivo do endpoint: gravação parcial remontava a equipe pelos campos antigos."""
		name, _ = self._novo()
		T.salvar_parte_do_termo(
			"pessoas",
			{
				"padrinho": {"tipo_pessoa": "Associado", "docname": self.padrinho},
				"equipe": [{"tipo_pessoa": "Associado", "docname": self.membro, "funcao": "Logística"}],
			},
			projeto_name=name,
		)
		antes = sorted(x["key"] for x in self._linhas(name))
		T.salvar_parte_do_termo(
			"objetivos",
			{"linhas": [{"objetivo": "Plantar", "metrica_de_sucesso": "6 canteiros"}]},
			projeto_name=name,
		)
		T.salvar_parte_do_termo("sobre", {"justificativa": "Porque sim"}, projeto_name=name)
		self.assertEqual(sorted(x["key"] for x in self._linhas(name)), antes)
		doc = frappe.get_doc("Projeto", name)
		self.assertEqual(doc.objetivos[0].objetivo, "Plantar")
		self.assertEqual(doc.justificativa, "Porque sim")

	def test_impacto_grava_ods_e_campos(self):
		name, _ = self._novo()
		ods = frappe.get_all("ODS Projeto", pluck="name", limit=2)
		if not ods:
			self.skipTest("sem ODS cadastrados")
		T.salvar_parte_do_termo("impacto", {"ods": ods, "competencias": "Equipe"}, projeto_name=name)
		doc = frappe.get_doc("Projeto", name)
		self.assertEqual([o.ods for o in doc.ods], ods)
		self.assertEqual(doc.competencias, "Equipe")

	def test_trocar_coordenacao_move_a_marca(self):
		name, _ = self._novo()
		T.salvar_parte_do_termo(
			"dados_gerais", {"nome_do_projeto": "Horta", "coordenador": self.membro}, projeto_name=name
		)
		coord = [x["associado"] for x in self._linhas(name) if x["coordenador"]]
		self.assertEqual(coord, [self.membro])
		self.assertEqual(frappe.db.get_value("Projeto", name, "coordenador"), self.membro)

	def test_nao_edita_fora_do_rascunho(self):
		name, _ = self._novo()
		frappe.db.set_value("Projeto", name, "status", P.STATUS_EM_APROVACAO)
		with self.assertRaises(frappe.ValidationError):
			T.salvar_parte_do_termo("sobre", {"justificativa": "x"}, projeto_name=name)

	def test_busca_pede_duas_letras(self):
		self.assertEqual(T.buscar_pessoas("T"), {"associados": [], "responsaveis": []})
		achados = T.buscar_pessoas("Teste Termo Mem")
		self.assertEqual([a["docname"] for a in achados["associados"]], [self.membro])
