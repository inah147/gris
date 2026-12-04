# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt
"""Dados das páginas de Projetos: fase, próximo passo, permissões, abas e entrada."""

from unittest.mock import patch

import frappe
from frappe import _
from frappe.tests.utils import FrappeTestCase

from gris.api.gestao_de_projetos import pagina as PG
from gris.api.gestao_de_projetos import rotas as R
from gris.gestao_de_projetos.doctype.projeto import projeto as P


class _Doc(frappe._dict):
	def has_permission(self, _perm):
		return True


def _perm(**ligadas):
	base = {
		"pode_editar_termo": False,
		"pode_resolver_ajustes": False,
		"pode_decidir": False,
		"pode_iniciar": False,
		"pode_editar_execucao": False,
		"pode_encerrar": False,
		"pode_concluir": False,
		"pode_editar_avaliacao_geral": False,
		"pode_reenviar_convites": False,
		"pode_cancelar": False,
	}
	return {**base, **ligadas}


class TestFasesEAbas(FrappeTestCase):
	def test_etapa_e_fase(self):
		self.assertEqual(PG._etapa_ui(P.STATUS_EM_EXECUCAO, None), "execucao")
		self.assertEqual(PG._etapa_ui(P.STATUS_EM_EXECUCAO, object()), "encerramento")
		self.assertEqual(PG._indice_da_fase("aprovado"), PG.FASES.index("execucao"))
		self.assertEqual(PG._indice_da_fase("cancelado"), -1)
		self.assertEqual(PG._indice_da_fase("concluido"), 4)

	def test_abas_aparecem_conforme_a_fase(self):
		vazio = {"total": 0}
		aprovacao = _Doc(status=P.STATUS_EM_APROVACAO, reunioes=[])
		self.assertEqual(PG._abas(aprovacao, None, vazio), ["resumo", "pessoas", "historico"])

		execucao = _Doc(status=P.STATUS_EM_EXECUCAO, reunioes=[])
		abas = PG._abas(execucao, object(), vazio)
		self.assertEqual(abas, ["resumo", "tarefas", "reunioes", "pessoas", "avaliacao", "historico"])

		# Cancelado antes de executar não mostra quadro vazio.
		cancelado = _Doc(status=P.STATUS_CANCELADO, reunioes=[])
		self.assertNotIn("tarefas", PG._abas(cancelado, None, vazio))
		self.assertIn("tarefas", PG._abas(cancelado, None, {"total": 3}))

	def test_aba_padrao(self):
		todas = ["resumo", "tarefas", "reunioes", "pessoas", "avaliacao", "historico"]
		self.assertEqual(PG._aba_padrao("execucao", todas), "tarefas")
		self.assertEqual(PG._aba_padrao("encerramento", todas), "avaliacao")
		self.assertEqual(PG._aba_padrao("aprovacao", todas), "resumo")


class TestProximoPasso(FrappeTestCase):
	def _passo(self, doc, etapa, permissoes, aprovacao=None, encerramento=None, eventos=None, **extra):
		with patch.object(PG, "_proxima_reuniao", return_value=None):
			return PG._proximo_passo(
				doc,
				etapa,
				permissoes,
				aprovacao or {},
				encerramento or {},
				{"total": 0, "concluidas": 0, "atrasadas": 0},
				eventos or [],
			)

	def test_rascunho_mostra_checklist_para_quem_edita(self):
		doc = _Doc(status=P.STATUS_RASCUNHO, comentarios_revisao_aprovacao=[])
		with (
			patch.object(
				P, "_coletar_pendencias_envio", return_value=[P._pendencia("riscos", "nenhum risco")]
			),
			patch.object(P, "_assert_aprovadores_rules"),
		):
			passo = self._passo(doc, "rascunho", _perm(pode_editar_termo=True))
		self.assertEqual(passo["tipo"], "termo")
		self.assertEqual(passo["faltam"], 1)
		self.assertFalse(passo["pode_enviar"])
		riscos = next(item for item in passo["checklist"] if item["secao"] == "riscos")
		self.assertEqual((riscos["ok"], riscos["faltando"]), (False, ["nenhum risco"]))

	def test_checklist_inclui_problema_de_aprovadores(self):
		"""Sem isso o checklist dizia "tudo pronto" e o envio falhava (visto no E2E)."""
		doc = _Doc(status=P.STATUS_RASCUNHO, comentarios_revisao_aprovacao=[])

		def recusa(_doc):
			frappe.throw(_("O cadastro de Ana está sem e-mail ou telefone."))

		with (
			patch.object(P, "_coletar_pendencias_envio", return_value=[]),
			patch.object(P, "_assert_aprovadores_rules", side_effect=recusa),
		):
			passo = self._passo(doc, "rascunho", _perm(pode_editar_termo=True))
		self.assertFalse(passo["pode_enviar"])
		pessoas = next(item for item in passo["checklist"] if item["secao"] == "pessoas")
		self.assertEqual(pessoas["faltando"], ["O cadastro de Ana está sem e-mail ou telefone."])

	def test_rascunho_so_leitura(self):
		doc = _Doc(status=P.STATUS_RASCUNHO, comentarios_revisao_aprovacao=[])
		self.assertEqual(self._passo(doc, "rascunho", _perm())["tipo"], "rascunho_consulta")

	def test_ajustes_abertos_vem_antes_do_checklist(self):
		ajuste = frappe._dict(
			name="REV-1",
			tipo_revisao=P.REVIEW_TYPE_AJUSTE,
			resolvido=0,
			data_da_revisao="2026-12-01 10:00:00",
			comentarios="Inclua o orçamento da madeira",
			aprovador_label="Ana",
			etapa_aprovacao=P.STAGE_DIRETOR,
		)
		doc = _Doc(status=P.STATUS_RASCUNHO, comentarios_revisao_aprovacao=[ajuste])
		with (
			patch.object(P, "_resolve_associado_names", return_value={}),
			patch.object(P, "_resolve_responsavel_names", return_value={}),
		):
			coordenacao = self._passo(
				doc, "rascunho", _perm(pode_resolver_ajustes=True, pode_editar_termo=True)
			)
			outra_pessoa = self._passo(doc, "rascunho", _perm())
		self.assertEqual(coordenacao["tipo"], "ajustes")
		self.assertEqual(coordenacao["abertos"], 1)
		self.assertEqual(coordenacao["ajustes"][0]["comentarios"], "Inclua o orçamento da madeira")
		self.assertEqual(outra_pessoa["tipo"], "ajustes_consulta")

	def test_aprovacao_decidir_ou_aguardar(self):
		aprovacao = {
			"stages": [
				{
					"label": "Chefe de Seção",
					"is_current": True,
					"approvers": [{"label": "Rafa", "aprovou": False}, {"label": "Lu", "aprovou": True}],
				}
			]
		}
		doc = _Doc(status=P.STATUS_EM_APROVACAO)
		decidir = self._passo(doc, "aprovacao", _perm(pode_decidir=True), aprovacao)
		self.assertEqual(decidir["tipo"], "decidir")
		self.assertEqual(decidir["etapa"], "Chefe de Seção")
		aguardar = self._passo(doc, "aprovacao", _perm(), aprovacao)
		self.assertEqual(aguardar["tipo"], "aguardar_aprovacao")
		self.assertEqual(aguardar["aguardando"], ["Rafa"])

	def test_aprovado(self):
		doc = _Doc(status=P.STATUS_APROVADO)
		self.assertEqual(self._passo(doc, "aprovado", _perm(pode_iniciar=True))["tipo"], "iniciar")
		self.assertEqual(self._passo(doc, "aprovado", _perm())["tipo"], "aprovado_consulta")

	def test_execucao_avisa_quando_o_prazo_passou(self):
		doc = _Doc(status=P.STATUS_EM_EXECUCAO, data_de_termino="2020-01-31", reunioes=[])
		passo = self._passo(doc, "execucao", _perm(pode_encerrar=True))
		self.assertEqual(passo["tipo"], "execucao")
		self.assertTrue(passo["prazo_passou"])
		self.assertTrue(passo["pode_encerrar"])

	def test_concluido_usa_a_data_do_evento(self):
		doc = _Doc(status=P.STATUS_CONCLUIDO, modified="2026-12-04 08:00:00")
		eventos = [{"tipo": P.EVENTO_CONCLUSAO, "quando": "2026-12-02 09:00:00", "por": "Bia", "texto": ""}]
		passo = self._passo(
			doc, "concluido", _perm(), encerramento={"geral_preenchida": False}, eventos=eventos
		)
		self.assertEqual(passo["tipo"], "concluido")
		self.assertEqual(passo["quando"], "2026-12-02 09:00:00")
		self.assertEqual(passo["por"], "Bia")


class TestPermissoes(FrappeTestCase):
	def _perms(self, status, *, roles, coordena=False, contexto=False, avaliacao=None, decide=False):
		doc = _Doc(status=status)
		with (
			patch.object(PG.frappe, "get_roles", return_value=roles),
			patch.object(P, "_is_user_coordinator", return_value=coordena),
			patch.object(P, "_can_user_edit_project_execution_context", return_value=contexto),
			patch.object(P, "_is_user_involved_in_project", return_value=contexto),
		):
			return PG._permissoes("u@x", doc, {"can_decide": decide}, avaliacao)

	def test_visualizador_nao_age(self):
		for status in (P.STATUS_RASCUNHO, P.STATUS_APROVADO, P.STATUS_EM_EXECUCAO):
			perms = self._perms(status, roles=["Visualizador de projetos"])
			acoes = {k: v for k, v in perms.items() if k.startswith("pode_")}
			self.assertFalse(any(acoes.values()), (status, acoes))

	def test_visualizador_aprovador_decide(self):
		perms = self._perms(P.STATUS_EM_APROVACAO, roles=["Visualizador de projetos"], decide=True)
		self.assertTrue(perms["pode_decidir"])
		self.assertFalse(perms["pode_cancelar"])

	def test_coordenacao_na_execucao(self):
		perms = self._perms(P.STATUS_EM_EXECUCAO, roles=["Editor de projetos"], coordena=True, contexto=True)
		self.assertTrue(perms["pode_encerrar"])
		self.assertTrue(perms["pode_concluir"])
		self.assertTrue(perms["pode_cancelar"])
		self.assertFalse(perms["pode_editar_termo"])

		com_avaliacao = self._perms(
			P.STATUS_EM_EXECUCAO,
			roles=["Editor de projetos"],
			coordena=True,
			contexto=True,
			avaliacao=object(),
		)
		self.assertFalse(com_avaliacao["pode_encerrar"])
		self.assertTrue(com_avaliacao["pode_editar_avaliacao_geral"])
		self.assertTrue(com_avaliacao["pode_reenviar_convites"])

	def test_editor_fora_do_projeto_nao_inicia_nem_cancela(self):
		perms = self._perms(P.STATUS_APROVADO, roles=["Editor de projetos"], contexto=False)
		self.assertFalse(perms["pode_iniciar"])
		self.assertFalse(perms["pode_cancelar"])

	def test_avaliacao_geral_em_concluido_e_nao_em_cancelado(self):
		kw = {"roles": ["Editor de projetos"], "coordena": True, "contexto": True, "avaliacao": object()}
		self.assertTrue(self._perms(P.STATUS_CONCLUIDO, **kw)["pode_editar_avaliacao_geral"])
		self.assertFalse(self._perms(P.STATUS_CANCELADO, **kw)["pode_editar_avaliacao_geral"])


class TestRotas(FrappeTestCase):
	def test_url_unica_e_rotulos(self):
		self.assertEqual(R.url_projeto("PROJ-00001"), "/projetos/projeto?projeto=PROJ-00001")
		self.assertEqual(R.url_edicao(), "/projetos/cadastrar_novo_projeto")
		self.assertEqual(R.rotulo_status(P.STATUS_EM_APROVACAO), "Em aprovação")

	def test_periodo(self):
		self.assertEqual(PG._periodo("2027-02-06", "2027-07-31"), f"fev{PG.TRACO}jul/2027")
		self.assertEqual(PG._periodo("2026-08-01", "2027-03-31"), f"ago/2026{PG.TRACO}mar/2027")
		self.assertEqual(PG._periodo("2027-01-05", "2027-01-20"), "jan/2027")
		self.assertEqual(PG._periodo(None, None), "")

	def test_projetos_do_usuario_por_email_e_por_associado(self):
		linhas = [
			frappe._dict(parent="PROJ-1", coordenador=1, padrinho_orientador=0, aprovador=0),
			frappe._dict(parent="PROJ-2", coordenador=0, padrinho_orientador=0, aprovador=1),
			frappe._dict(parent="PROJ-3", coordenador=0, padrinho_orientador=0, aprovador=0),
		]
		legado = [
			frappe._dict(name="PROJ-4", coordenador="A1", padrinho_associado="", padrinho_responsavel="")
		]

		def fake_get_all(doctype, **kwargs):
			return linhas if doctype == "Envolvido no Projeto" else legado

		with (
			patch.object(P, "_get_user_associados", return_value=[{"name": "A1"}]),
			patch.object(P, "_get_user_responsaveis", return_value=[]),
			patch.object(R.frappe, "get_all", side_effect=fake_get_all) as get_all,
		):
			papeis = R.projetos_do_usuario("bia@exemplo.org")

		self.assertEqual(papeis["PROJ-1"], {R.PAPEL_COORDENA})
		self.assertEqual(papeis["PROJ-2"], {R.PAPEL_APROVA})
		self.assertEqual(papeis["PROJ-3"], {R.PAPEL_EQUIPE})
		self.assertEqual(papeis["PROJ-4"], {R.PAPEL_COORDENA})
		# Pessoa achada por e-mail OU pelo associado do id@escoteiros.
		or_filters = get_all.call_args_list[0].kwargs["or_filters"]
		self.assertIn(["email", "=", "bia@exemplo.org"], or_filters)
		self.assertIn(["associado", "in", ["A1"]], or_filters)
		self.assertEqual(R.papel_principal({R.PAPEL_EQUIPE, R.PAPEL_APROVA}), R.PAPEL_APROVA)

	def test_guest_nao_tem_projetos(self):
		self.assertEqual(R.projetos_do_usuario("Guest"), {})


class TestListarProjetos(FrappeTestCase):
	def test_cartoes_e_pendencias(self):
		projetos = [
			frappe._dict(
				name="PROJ-A",
				nome_do_projeto="Horta",
				status=P.STATUS_RASCUNHO,
				coordenador="A1",
				data_de_inicio="2027-02-06",
				data_de_termino="2027-07-31",
				board_tarefas=None,
				modified="2026-12-01 10:00:00",
			),
			frappe._dict(
				name="PROJ-B",
				nome_do_projeto="Acampamento",
				status=P.STATUS_EM_APROVACAO,
				coordenador="A9",
				data_de_inicio="2027-01-10",
				data_de_termino="2027-01-20",
				board_tarefas=None,
				modified="2026-12-01 10:00:00",
			),
			frappe._dict(
				name="PROJ-C",
				nome_do_projeto="Pintura",
				status=P.STATUS_EM_EXECUCAO,
				coordenador="A1",
				data_de_inicio="2020-01-01",
				data_de_termino="2020-02-01",
				board_tarefas="BOARD-C",
				modified="2026-12-01 10:00:00",
			),
		]
		ctx = {
			"envolvidos": [frappe._dict(parent="PROJ-A", nome="Bia Lima", associado="A1", coordenador=1)],
			"revisoes": [
				frappe._dict(
					parent="PROJ-A", tipo_revisao=P.REVIEW_TYPE_AJUSTE, resolvido=0, data_da_revisao=None
				),
				frappe._dict(
					parent="PROJ-A", tipo_revisao=P.REVIEW_TYPE_AJUSTE, resolvido=0, data_da_revisao=None
				),
			],
			"tarefas": [
				frappe._dict(board="BOARD-C", status="Concluido", prazo=None, responsavel="x"),
				frappe._dict(board="BOARD-C", status="Atrasado", prazo=None, responsavel="bia@x"),
			],
			"avaliacoes": {},
		}
		with (
			patch.object(PG.frappe, "get_list", return_value=projetos),
			patch.object(PG, "_carregar_contexto", return_value=ctx),
			patch.object(
				PG,
				"projetos_do_usuario",
				return_value={"PROJ-A": {R.PAPEL_COORDENA}, "PROJ-C": {R.PAPEL_COORDENA}},
			),
			patch.object(P, "_get_user_approver_keys", return_value=set()),
			patch.object(
				PG,
				"_aprovacao_resumida",
				return_value={
					"indice": 2,
					"total": 3,
					"rotulo": "Chefe de Seção",
					"sua_vez": True,
					"desde": "2026-12-01",
				},
			),
			patch.object(PG, "_minhas_avaliacoes_pendentes", return_value=[]),
			patch.object(P, "_resolve_associado_names", return_value={"A9": "João Pedro"}),
		):
			dados = PG.listar_projetos("bia@x")

		cartoes = {c["name"]: c for c in dados["projetos"]}
		self.assertEqual(cartoes["PROJ-A"]["andamento"], "2 ajustes pedidos")
		self.assertEqual(cartoes["PROJ-A"]["papel"], "Você coordena")
		self.assertTrue(cartoes["PROJ-A"]["sua_vez"])
		self.assertEqual(cartoes["PROJ-A"]["url"], "/projetos/projeto?projeto=PROJ-A")
		self.assertEqual(cartoes["PROJ-B"]["andamento"], "Etapa 2 de 3 · Chefe de Seção")
		self.assertEqual(cartoes["PROJ-B"]["coordenacao"], "João Pedro")
		self.assertFalse(cartoes["PROJ-B"]["meu"])
		self.assertIn("encerrar", cartoes["PROJ-C"]["andamento"])

		titulos = [p["titulo"] for p in dados["pendencias"]]
		self.assertIn("Ajustes pedidos em “Horta”", titulos)
		self.assertIn("Aprovar “Acampamento”", titulos)
		self.assertIn("Encerrar “Pintura”", titulos)
		self.assertIn("1 tarefa sua atrasada em “Pintura”", titulos)

	def test_sem_projetos(self):
		with patch.object(PG.frappe, "get_list", return_value=[]):
			self.assertEqual(PG.listar_projetos("u@x"), {"projetos": [], "pendencias": []})
