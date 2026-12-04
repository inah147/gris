# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt
"""Regras do ciclo do projeto que a casa do projeto no portal depende.

Guarda de status do termo, pendências de envio, encerramento guiado e permissões.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.gestao_de_projetos.doctype.projeto import projeto as P


class _Doc:
	"""Projeto de mentira: só o que os endpoints tocam."""

	def __init__(self, status: str, name: str = "PROJ-T-001", permitido: bool = True, **campos):
		self.name = name
		self.status = status
		self.flags = frappe._dict()
		self.salvo = False
		self._permitido = permitido
		self._campos = campos

	def has_permission(self, _perm: str) -> bool:
		return self._permitido

	def get(self, key: str):
		if key == "status":
			return self.status
		return self._campos.get(key)

	def save(self, ignore_permissions: bool = False):
		self.salvo = True


def _get_doc_de(doc):
	def fake_get_doc(doctype, name=None):
		assert doctype == "Projeto"
		return doc

	return fake_get_doc


class TestGuardaDoTermo(FrappeTestCase):
	def test_salvar_rascunho_recusa_projeto_fora_de_rascunho(self):
		for status in (P.STATUS_EM_APROVACAO, P.STATUS_APROVADO, P.STATUS_EM_EXECUCAO, P.STATUS_CONCLUIDO):
			doc = _Doc(status)
			with (
				patch.object(P, "_require_project_editor_access", return_value="editor@x"),
				patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
				patch.object(P, "_apply_portal_payload") as aplicar,
			):
				with self.assertRaises(frappe.ValidationError):
					P.salvar_rascunho_projeto({"nome_do_projeto": "X"}, projeto_name=doc.name)
			aplicar.assert_not_called()
			self.assertFalse(doc.salvo)
			self.assertEqual(doc.status, status)

	def test_submeter_recusa_projeto_ja_em_aprovacao(self):
		doc = _Doc(P.STATUS_EM_APROVACAO)
		with (
			patch.object(P, "_require_project_editor_access", return_value="editor@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_enqueue_project_whatsapp_job") as enfileirar,
		):
			with self.assertRaises(frappe.ValidationError):
				P.submeter_projeto({}, projeto_name=doc.name)
		enfileirar.assert_not_called()
		self.assertFalse(doc.salvo)

	def test_termo_editavel_aceita_rascunho_e_projeto_novo(self):
		P._assert_termo_editavel(_Doc(P.STATUS_RASCUNHO))
		P._assert_termo_editavel(_Doc(""))


class TestPendenciasDeEnvio(FrappeTestCase):
	def _pendencias(self, envolvidos, **campos):
		doc = frappe._dict(campos)
		with (
			patch.object(P, "_get_normalized_envolvidos", return_value=envolvidos),
			patch.object(P, "_sync_legacy_people_from_envolvidos"),
		):
			return P._coletar_pendencias_envio(doc)

	def test_lista_tudo_que_falta_de_uma_vez(self):
		pend = self._pendencias(
			[{"tipo_pessoa": "Associado", "associado": "A1", "coordenador": 1}],
			nome_do_projeto="Horta",
			coordenador="A1",
			tipo_padrinho_ou_orientador="Associado",
			padrinho_associado="A2",
			justificativa="Porque sim",
			alinhamento_com_escotismo="Aprender fazendo",
			objetivos=[frappe._dict(objetivo="Plantar", metrica_de_sucesso="6 canteiros")],
			ods=[frappe._dict(ods="ODS-2")],
			recursos=[frappe._dict(recurso="Madeira")],
		)
		secoes = [item["secao"] for item in pend]
		# Equipe vazia, cronograma e riscos faltando: os três aparecem juntos.
		self.assertEqual(secoes, ["pessoas", "cronograma", "riscos"])
		self.assertEqual(pend[1]["rotulo"], "Cronograma")
		self.assertEqual(pend[1]["detalhe"], "nenhuma etapa")

	def test_termo_completo_nao_tem_pendencia(self):
		pend = self._pendencias(
			[
				{"tipo_pessoa": "Associado", "associado": "A1", "coordenador": 1},
				{"tipo_pessoa": "Associado", "associado": "A3"},
			],
			nome_do_projeto="Horta",
			coordenador="A1",
			tipo_padrinho_ou_orientador="Associado",
			padrinho_associado="A2",
			justificativa="Porque sim",
			alinhamento_com_escotismo="Aprender fazendo",
			objetivos=[frappe._dict(objetivo="Plantar", metrica_de_sucesso="6 canteiros")],
			ods=[frappe._dict(ods="ODS-2")],
			cronograma=[frappe._dict(data_inicio="2027-02-06", data_termino="2027-02-28", tarefa="Limpar")],
			recursos=[frappe._dict(recurso="Madeira")],
			riscos=[frappe._dict(risco="Chuva", mitigacao="Sábado extra")],
		)
		self.assertEqual(pend, [])

	def test_envio_lanca_com_a_lista_inteira(self):
		with patch.object(
			P,
			"_coletar_pendencias_envio",
			return_value=[
				P._pendencia("cronograma", "nenhuma etapa"),
				P._pendencia("riscos", "nenhum risco"),
			],
		):
			with self.assertRaises(frappe.ValidationError) as erro:
				P._assert_termo_completo(frappe._dict())
		self.assertIn("Cronograma: nenhuma etapa", str(erro.exception))
		self.assertIn("Riscos: nenhum risco", str(erro.exception))


class TestTransicoes(FrappeTestCase):
	def test_iniciar_execucao_exige_envolvimento(self):
		doc = _Doc(P.STATUS_APROVADO)

		def recusa(_doc, *, user=None):
			raise frappe.PermissionError

		with (
			patch.object(P, "_require_project_editor_access", return_value="editor@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_require_project_execution_edit_access", side_effect=recusa),
		):
			with self.assertRaises(frappe.PermissionError):
				P.iniciar_execucao_projeto(doc.name)
		self.assertFalse(doc.salvo)
		self.assertEqual(doc.status, P.STATUS_APROVADO)

	def test_iniciar_execucao_registra_evento(self):
		doc = _Doc(P.STATUS_APROVADO)
		with (
			patch.object(P, "_require_project_editor_access", return_value="editor@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_require_project_execution_edit_access", return_value="editor@x"),
			patch.object(P, "_registrar_evento") as registrar,
		):
			P.iniciar_execucao_projeto(doc.name)
		self.assertEqual(doc.status, P.STATUS_EM_EXECUCAO)
		self.assertEqual(registrar.call_args.args[1], P.EVENTO_INICIO)

	def _concluir(self, situacao, confirmar=0):
		doc = _Doc(P.STATUS_EM_EXECUCAO)
		with (
			patch.object(P, "_require_project_editor_access", return_value="editor@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_require_project_execution_edit_access", return_value="editor@x"),
			patch.object(P, "_situacao_encerramento", return_value=situacao),
			patch.object(P, "_registrar_evento"),
		):
			return doc, P.concluir_projeto_execucao(doc.name, confirmar_sem_avaliacao=confirmar)

	def test_concluir_sem_avaliacao_pede_confirmacao(self):
		incompleta = {"avaliacao_iniciada": True, "respostas": 3, "total": 5, "completo": False}
		doc, resultado = self._concluir(incompleta)
		self.assertFalse(resultado["ok"])
		self.assertTrue(resultado["requer_confirmacao"])
		self.assertEqual(resultado["encerramento"]["respostas"], 3)
		self.assertFalse(doc.salvo)
		self.assertEqual(doc.status, P.STATUS_EM_EXECUCAO)

	def test_concluir_sem_avaliacao_com_confirmacao_conclui(self):
		doc, resultado = self._concluir({"completo": False}, confirmar=1)
		self.assertTrue(resultado["ok"])
		self.assertTrue(doc.salvo)
		self.assertEqual(doc.status, P.STATUS_CONCLUIDO)


class _Linha(frappe._dict):
	pass


class _Avaliacao(frappe._dict):
	def get(self, key, default=None):
		return super().get(key, default)


class TestEncerramento(FrappeTestCase):
	def test_situacao_sem_avaliacao(self):
		with patch.object(P, "_get_avaliacao_for_projeto", return_value=None):
			situacao = P._situacao_encerramento("PROJ-T-001")
		self.assertFalse(situacao["avaliacao_iniciada"])
		self.assertFalse(situacao["completo"])

	def test_situacao_conta_respostas_e_avaliacao_geral(self):
		avaliacao = _Avaliacao(
			avaliacoes_individuais=[
				_Linha(avaliacao_concluida=1),
				_Linha(avaliacao_concluida=0),
			],
			objetivos_atingidos=[_Linha(objetivo_atingido="")],
			maior_aprendizado_gerado="Planejar a compra antes",
		)
		situacao = P._situacao_encerramento("PROJ-T-001", avaliacao)
		self.assertEqual((situacao["respostas"], situacao["total"]), (1, 2))
		self.assertTrue(situacao["geral_preenchida"])
		self.assertFalse(situacao["completo"])

		avaliacao.avaliacoes_individuais[1].avaliacao_concluida = 1
		self.assertTrue(P._situacao_encerramento("PROJ-T-001", avaliacao)["completo"])

	def test_media_ignora_respostas_pendentes(self):
		individuais = [
			{"avaliacao_concluida": 1, "resultado_projeto": "8"},
			{"avaliacao_concluida": 1, "resultado_projeto": "9"},
			# Pendente: o Select guarda "0" e não pode entrar na média.
			{"avaliacao_concluida": 0, "resultado_projeto": "0"},
		]
		self.assertEqual(P._media_das_respostas(individuais, "resultado_projeto"), 8.5)
		self.assertIsNone(P._media_das_respostas([], "resultado_projeto"))

	def _flags_avaliacao(self, status):
		doc = _Doc(status)
		with (
			patch.object(P, "_require_project_read_access", return_value="coord@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_get_avaliacao_for_projeto", return_value=frappe._dict(name="AV-1")),
			patch.object(P, "_serialize_avaliacao", return_value={"name": "AV-1"}),
			patch.object(P, "_can_user_edit_project_execution_context", return_value=True),
			patch.object(P, "_is_user_coordinator", return_value=True),
		):
			return P.get_avaliacao_projeto_data(doc.name)

	def test_avaliacao_geral_editavel_depois_de_concluido(self):
		self.assertTrue(self._flags_avaliacao(P.STATUS_EM_EXECUCAO)["can_edit_general"])
		self.assertTrue(self._flags_avaliacao(P.STATUS_CONCLUIDO)["can_edit_general"])
		self.assertFalse(self._flags_avaliacao(P.STATUS_CANCELADO)["can_edit_general"])

	def test_salvar_avaliacao_geral_recusa_cancelado(self):
		doc = _Doc(P.STATUS_CANCELADO)
		with (
			patch.object(P, "_require_project_editor_access", return_value="coord@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_require_project_execution_edit_access", return_value="coord@x"),
			patch.object(P, "_get_avaliacao_for_projeto") as buscar,
		):
			with self.assertRaises(frappe.ValidationError):
				P.salvar_avaliacao_geral_projeto(doc.name, {})
		buscar.assert_not_called()

	def test_iniciar_avaliacao_so_em_execucao(self):
		doc = _Doc(P.STATUS_CONCLUIDO)
		with (
			patch.object(P, "_require_project_editor_access", return_value="coord@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_require_project_execution_edit_access", return_value="coord@x"),
			patch.object(P, "_is_user_coordinator", return_value=True),
		):
			with self.assertRaises(frappe.ValidationError):
				P.iniciar_avaliacao_projeto(doc.name)

	def test_consultar_resumo_exige_leitura_do_projeto(self):
		doc = _Doc(P.STATUS_EM_EXECUCAO, permitido=False)
		with (
			patch.object(P, "_require_project_read_access", return_value="x@x"),
			patch.object(P.frappe, "get_doc", _get_doc_de(doc)),
			patch.object(P, "_get_avaliacao_for_projeto") as buscar,
		):
			with self.assertRaises(frappe.PermissionError):
				P.consultar_resumo_avaliacao(doc.name)
		buscar.assert_not_called()


class TestPipeline(FrappeTestCase):
	def _pipeline(self, aprovados):
		etapa = {
			"key": P.STAGE_APROVADORES_INICIAIS,
			"label": "Padrinho",
			"approvers": [{"key": "Associado:A1", "nome": "Ana"}, {"key": "Associado:A2", "nome": "Beto"}],
		}
		with (
			patch.object(P, "_build_approval_pipeline", return_value=[etapa]),
			patch.object(P, "_get_approved_keys_by_stage", return_value={etapa["key"]: aprovados}),
			patch.object(P, "_get_approval_dates_by_stage", return_value={}),
			patch.object(P, "_get_current_approval_stage", return_value=etapa),
			patch.object(P, "_get_stage_user_approver", return_value=etapa["approvers"][0]),
		):
			return P._serialize_pipeline(frappe._dict(), "ana@x")

	def test_quem_ja_aprovou_nao_decide_de_novo(self):
		self.assertTrue(self._pipeline(set())["can_decide"])
		pipeline = self._pipeline({"Associado:A1"})
		self.assertFalse(pipeline["can_decide"])
		aprovou = [a["aprovou"] for a in pipeline["stages"][0]["approvers"]]
		self.assertEqual(aprovou, [True, False])
