# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofícios: edição livre na folha. O corpo editado sobrevive a mudanças no formulário,
"restaurar" e "gerar de novo" voltam ao texto do modelo, a troca de modelo mantém ou troca o
texto, e o markdown do editor sai certo na folha."""

import json
from unittest import TestCase
from unittest.mock import patch

import frappe

from gris.api.oficios import api, ciclo, composicao
from gris.tests.test_oficios_ciclo import _Base

EDITADO = "Escrevemos este texto à mão, com **negrito** e *itálico*.\n\nSegundo parágrafo nosso."


class TestMarkdownDoEditor(TestCase):
	def test_italico_do_editor_vira_o_da_folha(self):
		self.assertEqual(composicao.markdown_do_editor("um *dois* três"), "um _dois_ três")
		self.assertEqual(composicao.markdown_do_editor("***forte***"), "**_forte_**")
		self.assertEqual(composicao.markdown_do_editor("só **negrito**"), "só **negrito**")

	def test_barra_de_escape_nao_sai_impressa(self):
		md = "arquivo\\_final, 3 \\* 4 e 1\\. item \\- traço \\[completar: data\\]"
		self.assertEqual(
			composicao.markdown_do_editor(md),
			"arquivo_final, 3 * 4 e 1. item - traço [completar: data]",
		)

	def test_espacos_e_linhas_em_branco(self):
		md = "\ufeffum\u00a0dois  \r\n\r\n\r\n\r\n- a\n- b\n"
		self.assertEqual(composicao.markdown_do_editor(md), "um dois\n\n- a\n- b")

	def test_limite(self):
		self.assertEqual(len(composicao.markdown_do_editor("a" * 30000)), composicao.LIMITE_CORPO)

	def test_mesmo_texto_ignora_o_jeito_de_escrever(self):
		self.assertTrue(composicao.mesmo_texto("Seguem:\n- a\n- b", "Seguem:\n\n- a\n- b"))
		self.assertTrue(composicao.mesmo_texto("um\ndois", "um dois"))
		self.assertFalse(composicao.mesmo_texto("um dois", "um três"))
		self.assertFalse(composicao.mesmo_texto("um **dois**", "um dois"))


class TestEdicaoLivre(_Base):
	def _editar(self, **extra):
		"""Rascunho salvo, passado para o modo Livre e com o corpo reescrito."""
		doc = ciclo.salvar(self._dados())
		doc = ciclo.salvar({"oficio": doc.name, "acao": "editar"})
		self.assertEqual(doc.modo, "Livre")
		self.assertEqual(doc.corpo, doc.corpo_sugerido)
		return ciclo.salvar({"oficio": doc.name, "corpo": EDITADO, **extra})

	def test_editar_comeca_pelo_texto_sugerido_sem_contar_como_editado(self):
		doc = ciclo.salvar(self._dados())
		estado = api.montar({"oficio": doc.name, "acao": "editar"})
		self.assertEqual(estado["rascunho"]["modo"], "Livre")
		self.assertEqual(estado["corpo"], estado["corpo_sugerido"])
		self.assertFalse(estado["corpo_editado"])
		# `montar` não grava: o ofício continua orientado até salvar.
		self.assertEqual(frappe.db.get_value("Oficio", doc.name, "modo"), "Orientado")

	def test_livre_preserva_a_edicao_depois_de_mudar_o_formulario(self):
		doc = self._editar()
		doc = ciclo.salvar(
			{
				"oficio": doc.name,
				"destinatario": {"nome": "Rita Exemplo", "tratamento": "Senhora", "cargo": "Secretária"},
				"campos": {"caracteristicas": "Trilha longa com travessia de rio."},
				"informacoes_adicionais": "Levaremos coletes salva-vidas.",
				"apresentacao": "Sem",
				"signatarios": [{"associado": "", "nome": "Joana Exemplo", "cargo": "Diretora"}],
			}
		)
		self.assertEqual(doc.modo, "Livre")
		self.assertEqual(doc.corpo, composicao.markdown_do_editor(EDITADO))
		estado = ciclo.estado(doc)
		self.assertTrue(estado["corpo_editado"])
		# O que vem do formulário segue: destinatário, saudação e assinaturas.
		self.assertIn("Rita Exemplo", estado["partes"]["enderecamento"])
		self.assertIn("Rita Exemplo", estado["folha"])
		self.assertIn("Joana Exemplo", estado["folha"])
		self.assertNotIn("Carlos Exemplo", estado["folha"])
		# O corpo não: o sugerido mudou, o da folha ficou como a pessoa escreveu.
		self.assertIn("travessia de rio", estado["corpo_sugerido"])
		self.assertIn("coletes salva-vidas", estado["corpo_sugerido"])
		self.assertNotIn("travessia de rio", estado["folha"])
		self.assertIn("Escrevemos este texto à mão", estado["folha"])
		self.assertIn("<em>itálico</em>", estado["folha"])
		self.assertIn("<strong>negrito</strong>", estado["folha"])

	def test_restaurar_volta_ao_sugerido_e_continua_livre(self):
		doc = self._editar(encerramento="Cordialmente,", encerramento_personalizado=1)
		self.assertEqual(doc.encerramento, "Cordialmente,")
		ciclo.salvar(
			{"oficio": doc.name, "campos": {"caracteristicas": "Trilha longa com travessia de rio."}}
		)
		doc = ciclo.salvar({"oficio": doc.name, "acao": "restaurar"})
		self.assertEqual(doc.modo, "Livre")
		self.assertEqual(doc.corpo, doc.corpo_sugerido)
		self.assertIn("travessia de rio", doc.corpo)
		self.assertEqual((doc.encerramento, doc.encerramento_personalizado), ("Atenciosamente,", 0))
		self.assertFalse(ciclo.estado(doc)["corpo_editado"])

	def test_gerar_de_novo_volta_a_acompanhar_o_formulario(self):
		doc = self._editar(encerramento="Cordialmente,", encerramento_personalizado=1)
		doc = ciclo.salvar({"oficio": doc.name, "acao": "gerar_de_novo"})
		self.assertEqual(doc.modo, "Orientado")
		self.assertEqual(doc.corpo, doc.corpo_sugerido)
		self.assertNotIn("à mão", doc.corpo)
		self.assertEqual(doc.encerramento_personalizado, 0)
		# Orientado de novo: o próximo campo mexe no corpo.
		doc = ciclo.salvar(
			{"oficio": doc.name, "campos": {"caracteristicas": "Trilha longa com travessia de rio."}}
		)
		self.assertIn("travessia de rio", doc.corpo)

	def test_trocar_de_modelo_mantendo_o_texto(self):
		doc = self._editar()
		doc = ciclo.salvar({"oficio": doc.name, "modelo": "doacao"})
		self.assertEqual((doc.modelo, doc.modo), ("doacao", "Livre"))
		self.assertEqual(doc.corpo, composicao.markdown_do_editor(EDITADO))
		estado = ciclo.estado(doc)
		self.assertEqual(estado["partes"]["assunto"], estado["sugeridos"]["assunto"])
		self.assertNotIn("à mão", estado["corpo_sugerido"])

	def test_trocar_de_modelo_gerando_o_texto_do_novo(self):
		doc = self._editar()
		doc = ciclo.salvar({"oficio": doc.name, "modelo": "doacao", "acao": "gerar_de_novo"})
		self.assertEqual((doc.modelo, doc.modo), ("doacao", "Orientado"))
		self.assertNotIn("à mão", doc.corpo)
		self.assertEqual(doc.corpo, doc.corpo_sugerido)

	def test_livre_sem_corpo_recebe_o_sugerido(self):
		doc = ciclo.salvar(self._dados(modo="Livre"))
		self.assertEqual(doc.modo, "Livre")
		self.assertTrue(doc.corpo)
		self.assertEqual(doc.corpo, doc.corpo_sugerido)

	def test_editar_um_livre_nao_apaga_o_que_foi_escrito(self):
		doc = self._editar()
		doc = ciclo.salvar({"oficio": doc.name, "acao": "editar"})
		self.assertEqual(doc.corpo, composicao.markdown_do_editor(EDITADO))

	def test_acao_desconhecida(self):
		doc = ciclo.salvar(self._dados())
		with self.assertRaises(frappe.ValidationError):
			ciclo.salvar({"oficio": doc.name, "acao": "apagar_tudo"})

	def test_emite_o_texto_editado(self):
		doc = self._editar()
		emitido = ciclo.emitir({"oficio": doc.name})
		congelado = json.loads(emitido.documento_emitido)
		self.assertEqual(congelado["corpo"], composicao.markdown_do_editor(EDITADO))
		self.assertIn("<em>itálico</em>", ciclo.estado(emitido)["folha"])

	def test_marca_de_completar_escrita_a_mao_segura_a_emissao(self):
		doc = self._editar()
		doc = ciclo.salvar({"oficio": doc.name, "corpo": "Texto com [completar: data da visita]."})
		self.assertTrue(any("completar" in p for p in ciclo.estado(doc)["pendencias"]))
		with self.assertRaises(frappe.ValidationError):
			ciclo.emitir({"oficio": doc.name})

	def test_salvar_trava_antes_de_ler_o_rascunho(self):
		doc = ciclo.salvar(self._dados())
		with patch.object(ciclo, "carregar", wraps=ciclo.carregar) as carregar:
			ciclo.salvar({"oficio": doc.name, "corpo": EDITADO, "acao": "editar"})
		self.assertEqual(carregar.call_count, 1)
		self.assertTrue(carregar.call_args.kwargs.get("para_atualizar"))
