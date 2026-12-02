# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Ata: salvamento automático e rascunho por IA (spec RF-08)."""

from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate

from gris.api.assembleias import ata_ia, pagina
from gris.api.assembleias import constantes as c
from gris.api.llm.errors import LLMRequestError
from gris.tests.test_assembleias_criacao import _criar

CPF = "52998224725"
TELEFONE = "5511912345678"
EMAIL = "zz-ata-teste@example.com"


class _Base(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.name = _criar(add_days(getdate(), 30))["name"]

	def tearDown(self):
		frappe.db.rollback()

	def _doc(self):
		return frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, self.name)

	def _salvar(self, ata: dict):
		return pagina.salvar_campos(self.name, json.dumps({"ata": ata}), str(self._doc().modified))

	def _associado(self) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "Associado",
				"nome_completo": "ZZ Teste Ata Presidente",
				"cpf": CPF,
				"telefone": TELEFONE,
				"email": EMAIL,
				"data_de_nascimento": "1980-01-01",
				"categoria": "Dirigente",
				"status_no_grupo": "Ativo",
				"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
			}
		).insert(ignore_permissions=True)
		return doc.name


class TestAta(_Base):
	def test_salva_campos_da_aba(self):
		resposta = self._salvar(
			{
				"ata_hora_inicio": "14:42",
				"ata_hora_termino": "17:05",
				"ata_presentes": "37",
				"anotacoes_secretario": "Mesa eleita por aclamação.",
				"ata_texto": "Texto com [A CONFIRMAR: votos] e [A CONFIRMAR: horário].",
			}
		)
		self.assertEqual(resposta["marcadores"], 2)
		doc = self._doc()
		self.assertEqual(str(doc.ata_hora_inicio), "14:42:00")
		self.assertEqual(doc.ata_presentes, 37)
		self.assertEqual(doc.anotacoes_secretario, "Mesa eleita por aclamação.")

	def test_campos_fora_da_whitelist_sao_ignorados(self):
		self._salvar({"edital_publicado": 1, "data": "2000-01-01", "anotacoes_secretario": "ok"})
		doc = self._doc()
		self.assertEqual(doc.edital_publicado, 0)
		self.assertNotEqual(str(doc.data), "2000-01-01")

	def test_presidente_e_secretario(self):
		associado = self._associado()
		resposta = self._salvar(
			{"presidente": f"Associado::{associado}", "secretario": "User::Administrator"}
		)
		self.assertEqual(resposta["presidente_nome"], "Zz Teste Ata Presidente")
		doc = self._doc()
		self.assertEqual(doc.presidente, associado)
		self.assertFalse(doc.secretario)
		self.assertIn("Zz Teste Ata Presidente", pagina.dados_da_pagina(doc)["presidente"])

	def test_horario_invalido(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Horário inválido"):
			self._salvar({"ata_hora_inicio": "25:99"})

	def test_conflito(self):
		resposta = pagina.salvar_campos(self.name, json.dumps({"ata": {"ata_presentes": 1}}), "2000-01-01")
		self.assertEqual(resposta, {"conflito": True})


class TestAtaIA(_Base):
	def test_prompt_sem_dados_sensiveis(self):
		associado = self._associado()
		self._salvar(
			{"presidente": f"Associado::{associado}", "anotacoes_secretario": "Aprovado por aclamação."}
		)
		prompt = ata_ia.montar_prompt(self._doc())
		self.assertIn("Zz Teste Ata Presidente", prompt)
		self.assertIn("Aprovado por aclamação.", prompt)
		self.assertIn("1. Eleição da mesa diretora", prompt)
		for sensivel in (CPF, "529.982.247-25", TELEFONE, EMAIL):
			self.assertNotIn(sensivel, prompt)
		self.assertNotIn("{nome_uel}", prompt)

	def test_prompt_leva_o_registro_da_sessao(self):
		doc = self._doc()
		item = doc.pauta[3]
		item.update(
			{
				"resultado": "Aprovado",
				"votos_favor": 41,
				"votos_contra": 6,
				"votos_abstencao": 5,
				"anotacoes": "Balanço apresentado pelo diretor financeiro.",
				"concluido": 1,
				"iniciado_em": "2026-12-05 15:02:00",
				"concluido_em": "2026-12-05 15:20:00",
			}
		)
		doc.save()
		prompt = ata_ia.montar_prompt(self._doc())
		self.assertIn("Resultado: Aprovado (41 a favor, 6 contra, 5 abstenções)", prompt)
		self.assertIn("Anotações do item: Balanço apresentado pelo diretor financeiro.", prompt)
		self.assertIn("ANOTAÇÕES GERAIS DO SECRETÁRIO", prompt)
		# A ata só leva os horários da sessão, não os de cada item.
		self.assertNotIn("15:02", prompt)
		self.assertNotIn("15:20", prompt)
		self.assertNotIn("Andamento", prompt)

	def test_prompt_leva_primeira_e_segunda_convocacao(self):
		doc = self._doc()
		doc.hora_primeira_convocacao = "19:00:00"
		doc.ata_hora_inicio = "19:34:00"
		doc.ata_hora_termino = "21:10:00"
		doc.save()
		prompt = ata_ia.montar_prompt(self._doc())
		self.assertIn("Primeira convocação (horário do edital): 19:00", prompt)
		self.assertIn("Início da sessão, em segunda convocação: 19:34", prompt)
		self.assertIn("Término da sessão: 21:10", prompt)
		self.assertIn("em segunda convocação", ata_ia.PROMPT_DE_SISTEMA)
		self.assertIn("NUNCA escreva horário de início", ata_ia.PROMPT_DE_SISTEMA)

	def test_prompt_leva_os_eleitos(self):
		frappe.get_doc(
			{
				"doctype": c.DOCTYPE_CANDIDATURA,
				"assembleia": self.name,
				"cargo": c.CARGO_DELEGADO,
				"candidato_tipo": "Associado",
				"candidato": self._associado(),
				"nome": "Fulana de Tal",
				"status": "Ativa",
				"resultado": "Eleito",
			}
		).insert(ignore_permissions=True)
		self.assertIn("Fulana de Tal (eleito(a))", ata_ia.montar_prompt(self._doc()))

	def test_ata_e_texto_corrido(self):
		from gris.api.assembleias.ata import texto_corrido

		texto = "No dia 5,\n\n**Em atendimento ao item 1**, a mesa foi eleita.\n- Item solto\n2. Outro"
		self.assertEqual(
			texto_corrido(texto),
			"No dia 5, **Em atendimento ao item 1**, a mesa foi eleita. Item solto Outro",
		)

	def test_assinaturas_saem_do_texto_e_do_modelo(self):
		from gris.api.assembleias.ata import sem_assinaturas

		self.assertEqual(sem_assinaturas("presente ata.\n\n_______\nFulano"), "presente ata.")
		self.assertEqual(sem_assinaturas("presente ata. \\_\\_\\_\\_\\_ Fulano"), "presente ata.")
		self.assertEqual(sem_assinaturas("sem assinatura"), "sem assinatura")
		modelo = ata_ia.montar_prompt(self._doc()).split("DADOS DA ASSEMBLEIA:")[0]
		self.assertNotIn("_____", modelo)
		self.assertIn("redigi e assino a presente ata.", modelo)

	def test_marcador_na_forma_curta_tambem_conta(self):
		from gris.api.assembleias.ata import contar_marcadores

		self.assertEqual(contar_marcadores("[A CONFIRMAR: horário] e [A CONFIRM: o que falta]"), 2)

	def test_exige_anotacoes(self):
		with self.assertRaisesRegex(frappe.ValidationError, "anotações"):
			ata_ia.solicitar_ata_ia(self.name)

	def test_texto_existente_pede_confirmacao(self):
		self._salvar({"anotacoes_secretario": "Notas", "ata_texto": "Texto antigo"})
		self.assertEqual(ata_ia.solicitar_ata_ia(self.name), {"precisa_confirmar": True})

	def test_solicitar_enfileira(self):
		self._salvar({"anotacoes_secretario": "Notas"})
		with patch("gris.api.assembleias.ata_ia.frappe.enqueue") as enqueue:
			resposta = ata_ia.solicitar_ata_ia(self.name)
		self.assertTrue(resposta["pendente"])
		self.assertEqual(resposta["status_geracao"], ata_ia.STATUS_GERANDO)
		enqueue.assert_called_once()
		self.assertEqual(enqueue.call_args.kwargs["queue"], "long")

	def test_gerar_grava_texto_sem_mudar_modified(self):
		self._salvar({"anotacoes_secretario": "Notas"})
		antes = self._doc().modified
		with patch("gris.api.llm.gerar_resposta_modelo", return_value="  Ata pronta [A CONFIRMAR: votos]  "):
			ata_ia.gerar_ata(self.name)
		doc = self._doc()
		self.assertEqual(doc.ata_texto, "Ata pronta [A CONFIRMAR: votos]")
		self.assertEqual(doc.ata_status_geracao, ata_ia.STATUS_CONCLUIDA)
		self.assertEqual(doc.modified, antes)
		self.assertEqual(ata_ia.status_ata_ia(self.name)["marcadores"], 1)

	def test_falha_preserva_texto(self):
		self._salvar({"anotacoes_secretario": "Notas", "ata_texto": "Texto que já existia"})
		with (
			patch("gris.api.llm.gerar_resposta_modelo", side_effect=LLMRequestError("HTTP 429")),
			patch("gris.api.assembleias.ata_ia.frappe.log_error"),
		):
			ata_ia.gerar_ata(self.name)
		doc = self._doc()
		self.assertEqual(doc.ata_texto, "Texto que já existia")
		self.assertEqual(doc.ata_status_geracao, ata_ia.STATUS_FALHOU)
		self.assertEqual(doc.ata_erro_geracao, ata_ia.ERRO_LIMITE)


ATA_COM_PONTOS = (
	"No dia cinco, foi eleito presidente da mesa [A CONFIRMAR: nome do presidente]. "
	"O balanço foi aprovado por [A CONFIRMAR: votos do balanço]. "
	"Por fim, encerrou-se a reunião e eu redigi e assino a presente ata."
)


class TestRevisaoGuiada(_Base):
	def _revisao(self, comentarios: dict[str, str], geral: str = "") -> dict:
		from gris.api.assembleias.ata import pontos_do_texto

		pontos = [
			{
				**{k: p[k] for k in ("chave", "oque", "antes", "depois")},
				"comentario": comentarios.get(p["oque"], ""),
			}
			for p in pontos_do_texto(self._doc().ata_texto)
		]
		return {"pontos": pontos, "geral": geral, "atual": 0}

	def _com_revisao(self, comentarios: dict[str, str], geral: str = ""):
		self._salvar({"ata_texto": ATA_COM_PONTOS})
		self._salvar({"ata_revisao": json.dumps(self._revisao(comentarios, geral))})

	def test_revisao_e_gravada_e_devolvida(self):
		self._com_revisao({"nome do presidente": "Maria Souza"}, "Trocar Sr. por associado")
		revisao = ata_ia.status_ata_ia(self.name)["revisao"]
		self.assertEqual(revisao["pontos"][0]["comentario"], "Maria Souza")
		self.assertEqual(revisao["geral"], "Trocar Sr. por associado")

	def test_revisao_invalida_e_recusada(self):
		with self.assertRaisesRegex(frappe.ValidationError, "inválida"):
			self._salvar({"ata_revisao": "{quebrado"})
		grande = {"pontos": [{"oque": "x", "comentario": "a" * 5001}], "geral": ""}
		with self.assertRaisesRegex(frappe.ValidationError, "limite"):
			self._salvar({"ata_revisao": json.dumps(grande)})

	def test_comentario_segue_o_ponto_depois_de_edicao(self):
		from gris.api.assembleias.ata import casar_comentarios, pontos_do_texto

		self._com_revisao({"votos do balanço": "41 a favor, 6 contra"})
		guardados = json.loads(self._doc().ata_revisao)["pontos"]
		# O primeiro ponto foi corrigido à mão e o texto antes do segundo mudou.
		editado = (
			"No dia cinco, foi eleita presidente da mesa Maria Souza. "
			"O balanço do exercício foi aprovado em votação por [A CONFIRMAR: votos do balanço]. Fim."
		)
		pontos = pontos_do_texto(editado)
		self.assertEqual(len(pontos), 1)
		casado = casar_comentarios(pontos, guardados)[0]
		self.assertEqual(casado["comentario"], "41 a favor, 6 contra")

	def test_prompt_de_revisao_numera_so_os_comentados(self):
		self._com_revisao({"votos do balanço": "41 a favor, 6 contra"}, "Trocar Sr. por associado")
		prompt = ata_ia.montar_prompt_de_revisao(self._doc())
		self.assertIn("⟦1⟧[A CONFIRMAR: votos do balanço]", prompt)
		self.assertNotIn("⟦1⟧[A CONFIRMAR: nome do presidente]", prompt)
		self.assertIn(
			"1. Faltava: votos do balanço. Correção (fecha o trecho ⟦1⟧): 41 a favor, 6 contra", prompt
		)
		# Orientado é fechado: a IA não pode deixar um [A CONFIRMAR] menor no lugar.
		self.assertIn("NUNCA deixe um [A CONFIRMAR] no lugar de um ⟦N⟧", ata_ia.PROMPT_DE_REVISAO)
		self.assertIn("PEDIDOS GERAIS:\nTrocar Sr. por associado", prompt)
		self.assertNotIn("⟦2⟧", prompt)

	def test_prompt_de_revisao_leva_o_edital_com_a_deliberacao(self):
		self._com_revisao({"votos do balanço": "41 a favor, 6 contra"})
		doc = self._doc()
		prompt = ata_ia.montar_prompt_de_revisao(doc)
		self.assertIn("EDITAL DE CONVOCAÇÃO (referência):", prompt)
		for i, item in enumerate(doc.pauta, start=1):
			marca = "Com deliberação" if item.tem_votacao else "Sem deliberação"
			self.assertIn(f"{i}. {item.titulo} — {marca}", prompt)
		self.assertIn("Item SEM deliberação não tem votação", ata_ia.PROMPT_DE_REVISAO)
		# A geração do zero também sabe o que cada item delibera.
		self.assertIn("Com deliberação (há votação)", ata_ia.montar_prompt(doc))

	def test_prompts_pedem_texto_direto_sem_gerundio(self):
		for prompt in (ata_ia.PROMPT_DE_SISTEMA, ata_ia.PROMPT_DE_REVISAO):
			self.assertIn("NÃO use gerúndio", prompt)
			self.assertIn("pretérito perfeito", prompt)
		# A correção não pode mais copiar "a mesma redação" do texto com gerúndio.
		self.assertNotIn("mesma redação formal do resto da ata", ata_ia.PROMPT_DE_REVISAO)

	def test_ponto_ignorado_nao_vai_para_a_ia(self):
		self._com_revisao({"nome do presidente": "Maria Souza", "votos do balanço": "41 a favor"})
		revisao = json.loads(self._doc().ata_revisao)
		revisao["pontos"][0]["ignorado"] = True
		self._salvar({"ata_revisao": json.dumps(revisao)})
		self.assertEqual(json.loads(self._doc().ata_revisao)["pontos"][0]["ignorado"], 1)
		prompt = ata_ia.montar_prompt_de_revisao(self._doc())
		self.assertNotIn("Maria Souza", prompt)
		self.assertIn("[A CONFIRMAR: nome do presidente]", prompt)
		self.assertIn("⟦1⟧[A CONFIRMAR: votos do balanço]", prompt)

	def test_so_ignorados_nao_atualizam(self):
		self._com_revisao({"nome do presidente": "Maria Souza"})
		revisao = json.loads(self._doc().ata_revisao)
		revisao["pontos"][0]["ignorado"] = True
		self._salvar({"ata_revisao": json.dumps(revisao)})
		with self.assertRaisesRegex(frappe.ValidationError, "comentário"):
			ata_ia.solicitar_revisao_ia(self.name)

	def test_solicitar_revisao_exige_comentario(self):
		self._com_revisao({})
		with self.assertRaisesRegex(frappe.ValidationError, "comentário"):
			ata_ia.solicitar_revisao_ia(self.name)

	def test_solicitar_revisao_enfileira(self):
		self._com_revisao({"nome do presidente": "Maria Souza"})
		with patch("gris.api.assembleias.ata_ia.frappe.enqueue") as enqueue:
			resposta = ata_ia.solicitar_revisao_ia(self.name)
		self.assertTrue(resposta["pendente"])
		enqueue.assert_called_once()
		self.assertEqual(enqueue.call_args.args[0], "gris.api.assembleias.ata_ia.revisar_ata")
		self.assertEqual(enqueue.call_args.kwargs["queue"], "long")

	def test_revisar_grava_texto_novo_e_guarda_o_anterior(self):
		self._com_revisao({"nome do presidente": "Maria Souza"})
		antes = self._doc().modified
		novo = "No dia cinco, foi eleita presidente da mesa Maria Souza. ⟦2⟧ Resto."
		with patch("gris.api.llm.gerar_resposta_modelo", return_value=novo):
			ata_ia.revisar_ata(self.name)
		doc = self._doc()
		self.assertEqual(doc.ata_texto, "No dia cinco, foi eleita presidente da mesa Maria Souza. Resto.")
		self.assertEqual(doc.ata_texto_anterior, ATA_COM_PONTOS)
		self.assertFalse(doc.ata_revisao)
		self.assertEqual(doc.ata_status_geracao, ata_ia.STATUS_CONCLUIDA)
		self.assertEqual(doc.modified, antes)
		self.assertTrue(ata_ia.status_ata_ia(self.name)["tem_versao_anterior"])

	def test_falha_na_revisao_preserva_texto_e_comentarios(self):
		self._com_revisao({"nome do presidente": "Maria Souza"})
		with (
			patch("gris.api.llm.gerar_resposta_modelo", side_effect=LLMRequestError("HTTP 500")),
			patch("gris.api.assembleias.ata_ia.frappe.log_error"),
		):
			ata_ia.revisar_ata(self.name)
		doc = self._doc()
		self.assertEqual(doc.ata_texto, ATA_COM_PONTOS)
		self.assertEqual(doc.ata_status_geracao, ata_ia.STATUS_FALHOU)
		self.assertEqual(json.loads(doc.ata_revisao)["pontos"][0]["comentario"], "Maria Souza")

	def test_restaurar_troca_as_versoes(self):
		self._com_revisao({"nome do presidente": "Maria Souza"})
		with patch("gris.api.llm.gerar_resposta_modelo", return_value="Ata nova."):
			ata_ia.revisar_ata(self.name)
		resposta = ata_ia.restaurar_versao_anterior(self.name)
		self.assertEqual(resposta["texto"], ATA_COM_PONTOS)
		self.assertIn("ata_texto", resposta["assinaturas"])
		self.assertEqual(self._doc().ata_texto_anterior, "Ata nova.")
		# De novo: refaz.
		self.assertEqual(ata_ia.restaurar_versao_anterior(self.name)["texto"], "Ata nova.")

	def test_restaurar_sem_versao_anterior(self):
		with self.assertRaisesRegex(frappe.ValidationError, "versão anterior"):
			ata_ia.restaurar_versao_anterior(self.name)


class TestPatchDoModeloDeAta(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_troca_a_abertura_antiga(self):
		from gris.patches import modelo_ata_primeira_e_segunda_convocacao as patch_modelo

		frappe.db.set_single_value(
			c.DOCTYPE_CONFIGURACOES, "modelo_ata", f"No dia X, {c.ABERTURA_ATA_ANTIGA} os membros."
		)
		patch_modelo.execute()
		modelo = frappe.db.get_single_value(c.DOCTYPE_CONFIGURACOES, "modelo_ata")
		self.assertIn("em segunda convocação, reuniram-se", modelo)
		self.assertNotIn("[HORA INÍCIO]", modelo)

	def test_preserva_modelo_personalizado(self):
		from gris.patches import modelo_ata_primeira_e_segunda_convocacao as patch_modelo

		frappe.db.set_single_value(c.DOCTYPE_CONFIGURACOES, "modelo_ata", "Modelo próprio às 20h.")
		patch_modelo.execute()
		self.assertEqual(
			frappe.db.get_single_value(c.DOCTYPE_CONFIGURACOES, "modelo_ata"), "Modelo próprio às 20h."
		)
