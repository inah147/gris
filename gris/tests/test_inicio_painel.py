# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Painel pessoal da página inicial (gris.api.inicio_painel)."""

from __future__ import annotations

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, get_datetime, get_time, getdate, nowdate

from gris.api import inicio_painel


def _pessoa(name, nome, validade, ramo="Lobinho", isento="Não", secao="Alcateia", categoria="Beneficiário"):
	return frappe._dict(
		name=name,
		nome_completo=nome,
		ramo=ramo,
		secao=secao,
		categoria=categoria,
		status="Válido",
		validade_registro=validade,
		registro_isento=isento,
	)


class TestEstadoRegistro(FrappeTestCase):
	def setUp(self):
		self.hoje = getdate(nowdate())

	def test_estados_pela_validade(self):
		casos = {
			"vencido": add_days(self.hoje, -3),
			"vence": add_days(self.hoje, 12),
			"valido": add_days(self.hoje, 90),
		}
		for esperado, validade in casos.items():
			r = inicio_painel._estado_registro(_pessoa("A", "Ana Souza", validade), self.hoje)
			self.assertEqual(r.estado, esperado)
		self.assertEqual(
			inicio_painel._estado_registro(_pessoa("A", "Ana", None), self.hoje).estado, "desconhecido"
		)
		isento = inicio_painel._estado_registro(
			_pessoa("A", "Ana", add_days(self.hoje, -10), isento="Sim"), self.hoje
		)
		self.assertEqual(isento.estado, "isento")

	def test_dias_e_ramo(self):
		r = inicio_painel._estado_registro(_pessoa("A", "Pedro Lima", add_days(self.hoje, 5)), self.hoje)
		self.assertEqual(r.dias, 5)
		self.assertEqual(r.ramo_key, "lobinho")
		self.assertEqual(r.primeiro_nome, "Pedro")


class TestMontarPainel(FrappeTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def _montar(self, perfil, tarefas=(), contribuicoes=None):
		with (
			patch.object(inicio_painel, "_perfil", return_value=perfil),
			patch.object(inicio_painel, "_contribuicoes", return_value=contribuicoes),
			patch.object(inicio_painel, "_tarefas", return_value=list(tarefas)),
			patch.object(inicio_painel, "_pedidos", return_value=[]),
			patch.object(inicio_painel, "_sugestoes_aguardando", return_value=[]),
			patch.object(inicio_painel, "_agenda", return_value=[]),
			patch.object(inicio_painel, "_grupo", return_value=[]),
		):
			return inicio_painel.montar_painel("Administrator")

	def test_responsavel_ve_registro_dos_dependentes_com_nome(self):
		hoje = getdate(nowdate())
		perfil = frappe._dict(
			proprio=None,
			dependentes=[
				_pessoa("P1", "Pedro Mendes", add_days(hoje, 200)),
				_pessoa("P2", "Lia Mendes", add_days(hoje, 20), ramo="Escoteiro"),
			],
			responsavel="R1",
		)
		painel = self._montar(perfil)
		self.assertEqual([r.rotulo for r in painel.registro], ["Pedro", "Lia"])
		titulos = [a.titulo for a in painel.atencao]
		self.assertIn("Registro de Lia vence em 20 dias", titulos)
		self.assertTrue(painel.registro_pendente)

	def test_proprio_registro_vencido_vem_primeiro_e_deixa_o_mascote_triste(self):
		hoje = getdate(nowdate())
		perfil = frappe._dict(
			proprio=_pessoa("A1", "Marina Duarte", add_days(hoje, -5), categoria="Escotista"),
			dependentes=[],
			responsavel=None,
		)
		painel = self._montar(perfil)
		self.assertEqual(painel.registro[0].rotulo, "Você")
		self.assertEqual(painel.atencao[0].sev, "destructive")
		self.assertTrue(painel.atencao[0].titulo.startswith("Seu registro venceu há 5 dias"))
		self.assertEqual(painel.mascote, "sad")

	def test_muitas_tarefas_atrasadas_viram_um_item(self):
		perfil = frappe._dict(proprio=None, dependentes=[], responsavel=None)
		tarefas = [
			frappe._dict(
				titulo=f"Tarefa {i}",
				quadro="Diretoria",
				prazo="01/12/2026",
				atrasada=True,
				selo=("destructive", "Atrasada"),
				url="/gestao_tarefas/tarefas",
			)
			for i in range(4)
		]
		painel = self._montar(perfil, tarefas=tarefas)
		atrasadas = [a for a in painel.atencao if "atrasad" in a.titulo]
		self.assertEqual(len(atrasadas), 1)
		self.assertEqual(atrasadas[0].titulo, "4 tarefas atrasadas")

	def test_sem_pendencias_mostra_mascote_animado(self):
		perfil = frappe._dict(proprio=None, dependentes=[], responsavel=None)
		painel = self._montar(perfil)
		self.assertEqual(painel.atencao, [])
		self.assertEqual(painel.mascote, "excited")


class TestSalvarAtalhos(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.defaults.clear_user_default(inicio_painel.CHAVE_ATALHOS, user="Administrator")
		frappe.db.rollback()

	def test_descarta_modulo_sem_acesso_duplicado_e_excesso(self):
		frappe.set_user("Administrator")
		acessiveis = [m.chave for m in inicio_painel.modulos_acessiveis("Administrator")]
		pedido = ["modulo-inexistente", acessiveis[0], acessiveis[0], *acessiveis[1:9]]
		resposta = inicio_painel.salvar_atalhos(json.dumps(pedido))
		self.assertNotIn("modulo-inexistente", resposta["atalhos"])
		self.assertEqual(resposta["atalhos"][0], acessiveis[0])
		self.assertEqual(len(resposta["atalhos"]), inicio_painel.MAX_ATALHOS)
		self.assertEqual(len(set(resposta["atalhos"])), len(resposta["atalhos"]))
		self.assertEqual(inicio_painel._atalhos_salvos("Administrator"), resposta["atalhos"])

	def test_visitante_nao_salva(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			inicio_painel.salvar_atalhos(["associados"])


class TestTituloSemData(FrappeTestCase):
	def test_tira_a_data_do_fim_do_titulo(self):
		self.assertEqual(
			inicio_painel._sem_data_no_fim("Assembleia Ordinária — 05/12/2026"), "Assembleia Ordinária"
		)
		self.assertEqual(inicio_painel._sem_data_no_fim("Assembleia - 05/12/2026"), "Assembleia")
		self.assertEqual(inicio_painel._sem_data_no_fim("Plano 2026/2027"), "Plano 2026/2027")
		self.assertEqual(inicio_painel._sem_data_no_fim(None), "")


# Segunda-feira longe do calendário real do site: a busca não esbarra em atividade gravada.
SEGUNDA = getdate("2031-03-03")
SABADO = getdate("2031-03-08")
REGULAR = frappe._dict(
	dia=5, inicio=get_time("14:00:00"), termino=get_time("18:00:00"), local="Sede, Rua X, 1"
)


class TestProximaAtividade(FrappeTestCase):
	def setUp(self):
		self.regular = patch.object(inicio_painel, "_atividade_regular", return_value=REGULAR)
		self.regular.start()

	def tearDown(self):
		self.regular.stop()
		frappe.db.rollback()

	def _calendario(self, dia, atividade="Atividade", secao="Tropa Teste Início", **extra):
		frappe.get_doc(
			{
				"doctype": "Calendario",
				"id": frappe.generate_hash(length=12),
				"atividade": atividade,
				"inicio": f"{dia} 09:00:00",
				"termino": f"{dia} 12:00:00",
				"secao": secao,
				**extra,
			}
		).insert(ignore_permissions=True)

	def _proxima(self, agora=None):
		return inicio_painel._proxima_atividade(
			{"Tropa Teste Início"}, SEGUNDA, agora or get_datetime(f"{SEGUNDA} 10:00:00")
		)

	def test_sem_nada_no_calendario_e_atividade_em_sede(self):
		proxima = self._proxima()
		self.assertFalse(proxima.vazia)
		self.assertEqual(proxima.titulo, "Atividade em sede")
		self.assertEqual(proxima.quando, "sáb., 8 de mar., 14h")
		self.assertEqual(proxima.local, "Sede, Rua X, 1")

	def test_atividade_do_calendario_no_dia_substitui_a_da_sede(self):
		self._calendario(SABADO, "Jornada de Orientação", local="Parque do Pedroso")
		proxima = self._proxima()
		self.assertEqual(proxima.titulo, "Jornada de Orientação")
		self.assertEqual(proxima.quando, "sáb., 8 de mar., 9h")
		self.assertEqual(proxima.local, "Parque do Pedroso")

	def test_atividade_de_outra_secao_nao_conta(self):
		self._calendario(SABADO, "Acantonamento da Alcateia", secao="Alcateia Teste Início")
		self.assertEqual(self._proxima().titulo, "Atividade em sede")

	def test_dia_sem_atividade_avisa_e_diz_quando_volta(self):
		self._calendario(SABADO, "Recesso", sem_atividade=1)
		proxima = self._proxima()
		self.assertTrue(proxima.vazia)
		self.assertEqual(proxima.titulo, "Sem atividade esta semana")
		self.assertEqual(proxima.quando, "Volta sáb., 15 de mar., 14h")

	def test_sem_atividade_sem_secao_vale_para_o_grupo_todo(self):
		self._calendario(SABADO, "Feriado", secao=None, sem_atividade=1)
		self.assertTrue(self._proxima().vazia)

	def test_atividade_em_outro_dia_antes_do_sabado_vem_primeiro(self):
		self._calendario(add_days(SABADO, -2), "Reunião de pais")
		proxima = self._proxima()
		self.assertEqual(proxima.titulo, "Reunião de pais")
		self.assertEqual(proxima.quando, "qui., 6 de mar., 9h")

	def test_no_proprio_dia_depois_do_termino_pula_para_a_semana_seguinte(self):
		proxima = inicio_painel._proxima_atividade(
			{"Tropa Teste Início"}, SABADO, get_datetime(f"{SABADO} 19:00:00")
		)
		self.assertEqual(proxima.quando, "sáb., 15 de mar., 14h")
		durante = inicio_painel._proxima_atividade(
			{"Tropa Teste Início"}, SABADO, get_datetime(f"{SABADO} 15:00:00")
		)
		self.assertEqual(durante.quando, "Hoje, 14h")
