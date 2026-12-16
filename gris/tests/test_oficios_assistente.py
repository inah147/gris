# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofícios: assistente de redação por IA. Quem vê, o que vai para o modelo (sem telefone,
e-mail nem CPF), o job que grava a sugestão, quem lê a sugestão e o tratamento da resposta.
Nunca chama um modelo de verdade: `gerar_resposta_modelo` é sempre simulado."""

import json
from unittest import TestCase
from unittest.mock import patch

import frappe

from gris.api.llm.errors import LLMBudgetError, LLMRequestError
from gris.api.oficios import api, assistente, ciclo
from gris.tests import llm_apoio
from gris.tests.test_oficios_ciclo import COORDENADORA, DOMINIO, OUTRA_COORDENADORA, _Base, _usuario

COM_IA = f"zz-ofc-ia@{DOMINIO}"
SEM_IA = f"zz-ofc-sem-ia@{DOMINIO}"
MODELO = "gris.api.llm.gerar_resposta_modelo"


class TestTratamentoDaResposta(TestCase):
	def test_markdown_do_modelo_vira_o_da_folha(self):
		resposta = "```markdown\n## Título\nTexto *novo* e **forte**.\n\n> citado\n\n* um\n* dois\n```"
		md, aviso = assistente.tratar_texto(resposta, "Texto velho.", {})
		self.assertEqual(md, "Título\nTexto _novo_ e **forte**.\n\ncitado\n\n* um\n* dois")
		self.assertEqual(aviso, "")

	def test_tira_saudacao_e_encerramento_que_o_modelo_inventou(self):
		resposta = "Prezado(a) Senhor(a),\n\nComunicamos a atividade.\n\nAtenciosamente,"
		md, _aviso = assistente.tratar_texto(resposta, "Comunicamos.", {})
		self.assertEqual(md, "Comunicamos a atividade.")
		# Se já estava no texto enviado, fica.
		md, _aviso = assistente.tratar_texto(
			"Senhora Comandante,\n\nCorpo.", "Senhora Comandante,\n\nOutro.", {}
		)
		self.assertTrue(md.startswith("Senhora Comandante,"))

	def test_link_vira_texto_e_tamanho_limitado(self):
		md, _aviso = assistente.tratar_texto("Veja [o site](https://exemplo.org).", "x", {})
		self.assertEqual(md, "Veja o site.")
		md, _aviso = assistente.tratar_texto("a" * 30000, "x", {})
		self.assertEqual(len(md), assistente.LIMITE_SUGESTAO)

	def test_completar_preservado_e_avisos(self):
		enviado = "A atividade começa [completar: horário de chegada]."
		md, aviso = assistente.tratar_texto(
			"A atividade terá início [completar: horário de chegada].", enviado, {}
		)
		self.assertIn("[completar: horário de chegada]", md)
		self.assertEqual(aviso, "")
		_md, aviso = assistente.tratar_texto("A atividade começa às 8h.", enviado, {})
		self.assertIn("tirou trechos marcados com [completar", aviso)
		_md, aviso = assistente.tratar_texto("Levaremos [completar: quantos extintores].", "Levaremos.", {})
		self.assertIn("só é emitido depois de completar", aviso)

	def test_marcadores_voltam_e_perda_avisa(self):
		valores = {"⟦D1⟧": "(41) 90000-0001", "⟦D2⟧": "contato@exemplo.org"}
		md, aviso = assistente.tratar_texto("Ligue ⟦D1⟧ ou ⟦D3⟧.", "Ligue ⟦D1⟧ ou escreva ⟦D2⟧.", valores)
		self.assertEqual(md, "Ligue (41) 90000-0001 ou .")
		self.assertIn("tirou um telefone ou e-mail", aviso)

	def test_assunto_numa_linha(self):
		self.assertEqual(
			assistente.tratar_assunto('Assunto: **"Comunicação de acampamento."**\nOutra linha', {}),
			"Comunicação de acampamento",
		)
		self.assertEqual(assistente.tratar_assunto("\n\n", {}), "")

	def test_o_que_esta_faltando_vira_lista(self):
		resposta = (
			"- **Horário de chegada** — Os bombeiros costumam pedir. (campo: quando)\n"
			"- Contato no local: o texto não traz telefone ⟦D1⟧.\n"
			"3. Distância da fogueira"
		)
		itens = assistente.tratar_lista(resposta, {"⟦D1⟧": "(41) 90000-0001"})
		self.assertEqual(
			itens,
			[
				{
					"titulo": "Horário de chegada",
					"detalhe": "Os bombeiros costumam pedir.",
					"campo": "quando",
				},
				{
					"titulo": "Contato no local",
					"detalhe": "o texto não traz telefone (41) 90000-0001.",
					"campo": "",
				},
				{"titulo": "Distância da fogueira", "detalhe": "", "campo": ""},
			],
		)
		self.assertEqual(assistente.tratar_lista("NADA.", {}), [])
		muitos = "\n".join(f"- Ponto {i} — detalhe" for i in range(20))
		self.assertEqual(len(assistente.tratar_lista(muitos, {})), assistente.LIMITE_ITENS)

	def test_mascara_pega_contato_e_poupa_o_resto(self):
		mascara = assistente.Mascara()
		texto = (
			"Fale com Marina, telefone (11) 99999-0000 ou 41 90000-0001, e-mail ana.b@ex.org.br, "
			"CPF 123.456.789-09. CNPJ 10.355.908/0001-71, CEP 09210-000, Lei 10666, desde 1961, 32 jovens."
		)
		saida = mascara.aplicar(texto)
		for dado in ("99999-0000", "90000-0001", "ana.b@ex.org.br", "123.456.789-09"):
			self.assertNotIn(dado, saida)
		for publico in ("10.355.908/0001-71", "09210-000", "10666", "1961", "32 jovens"):
			self.assertIn(publico, saida)
		self.assertEqual(assistente.desmascarar(saida, mascara.valores), texto)
		# O mesmo valor ganha sempre o mesmo marcador.
		self.assertEqual(mascara.aplicar("(11) 99999-0000"), mascara.aplicar("(11) 99999-0000"))


class TestAssistente(_Base):
	def setUp(self):
		super().setUp()
		patcher = patch("frappe.enqueue")
		self.addCleanup(patcher.stop)
		self.enqueue = patcher.start()
		# As falhas simuladas do job não ficam no Error Log do site.
		patcher = patch("frappe.log_error")
		self.addCleanup(patcher.stop)
		patcher.start()
		llm_apoio.configurar(axon_assistant_oficio="zz-resumos")
		_usuario(COM_IA, ("Oficios", llm_apoio.PAPEL))
		_usuario(SEM_IA, ("Oficios",))
		_usuario(COORDENADORA, (llm_apoio.PAPEL,))
		_usuario(OUTRA_COORDENADORA, (llm_apoio.PAPEL,))

	def _pedir(self, acao="melhorar", usuario=COM_IA, trecho="", **extra):
		frappe.set_user(usuario)
		return api.assistir(acao, self._dados(**extra), trecho)

	def _gerar(self, nome, resposta=None, erro=None):
		frappe.set_user("Administrator")
		alvo = {"side_effect": erro} if erro else {"return_value": resposta}
		with patch(MODELO, **alvo) as modelo:
			assistente.gerar_sugestao(nome)
		return modelo

	# ---------------------------------------------------------- quem vê

	def test_visivel_so_com_acesso_e_assistant(self):
		self.assertTrue(assistente.disponivel(COM_IA))
		self.assertFalse(assistente.disponivel(SEM_IA))
		frappe.set_user(SEM_IA)
		self.assertEqual(assistente.para_a_tela(), {})
		with self.assertRaises(frappe.PermissionError):
			api.assistir("melhorar", self._dados())

		llm_apoio.configurar(axon_assistant_oficio="")
		self.assertFalse(assistente.disponivel(COM_IA))
		frappe.set_user(COM_IA)
		self.assertEqual(assistente.para_a_tela(), {})
		with self.assertRaises(frappe.PermissionError):
			api.assistir("melhorar", self._dados())

	def test_menu_da_tela_tem_as_dez_acoes(self):
		frappe.set_user(COM_IA)
		tela = assistente.para_a_tela()
		self.assertEqual([a["chave"] for a in tela["acoes"]], list(assistente.ICONES))
		self.assertEqual(set(assistente.ICONES), set(assistente.ACOES))

	def test_oficio_de_outra_atividade_nao_recebe_sugestao(self):
		frappe.set_user(OUTRA_COORDENADORA)
		with self.assertRaises(frappe.PermissionError):
			api.assistir("melhorar", self._dados())
		frappe.set_user("Administrator")
		doc = ciclo.salvar(self._dados())
		frappe.set_user(OUTRA_COORDENADORA)
		with self.assertRaises(frappe.PermissionError):
			api.assistir("melhorar", {"oficio": doc.name})
		# Quem coordena a atividade pede.
		frappe.set_user(COORDENADORA)
		self.assertEqual(api.assistir("melhorar", {"oficio": doc.name})["situacao"], "Gerando")

	def test_emitido_nao_recebe_sugestao(self):
		doc = self._emitido()
		frappe.set_user(COM_IA)
		with self.assertRaises(frappe.ValidationError):
			api.assistir("melhorar", {"oficio": doc.name})

	def test_acao_desconhecida(self):
		with self.assertRaises(frappe.ValidationError):
			self._pedir("inventar")

	# ---------------------------------------------------------- pedido e contexto

	def test_pedido_grava_gerando_e_enfileira(self):
		r = self._pedir()
		self.assertEqual((r["situacao"], r["tipo"], r["alvo"]), ("Gerando", "texto", "Texto inteiro"))
		self.assertIn("Acampamento com trilha curta", r["texto_base"])
		sugestao = frappe.get_doc(assistente.DOCTYPE, r["nome"])
		self.assertEqual((sugestao.usuario, sugestao.acao), (COM_IA, "melhorar"))
		self.assertFalse(sugestao.oficio)
		jobs = [
			c
			for c in self.enqueue.call_args_list
			if c.args[:1] == ("gris.api.oficios.assistente.gerar_sugestao",)
		]
		self.assertEqual(len(jobs), 1)
		kwargs = jobs[0].kwargs
		self.assertEqual((kwargs["sugestao"], kwargs["queue"]), (r["nome"], "long"))
		self.assertTrue(kwargs["enqueue_after_commit"])

	def test_contexto_sem_telefone_email_nem_cpf(self):
		dados = self._dados(
			destinatario={
				"nome": "Paula Exemplo",
				"tratamento": "Senhora",
				"entidade": "Prefeitura Exemplo",
				"email": "paula@prefeitura.example.com",
				"endereco": "Rua Secreta, 99",
			},
			campos={
				"caracteristicas": "Acampamento com trilha curta. CPF do responsável 123.456.789-09.",
				"seguranca_info": "Contato: (41) 98888-7777 ou escotista@grupo.example.com.",
			},
		)
		frappe.set_user(COM_IA)
		r = api.assistir("melhorar", dados)
		sugestao = frappe.get_doc(assistente.DOCTYPE, r["nome"])
		enviado = sugestao.contexto + sugestao.trecho
		for dado in (
			"paula@prefeitura.example.com",
			"Rua Secreta",
			"123.456.789-09",
			"98888-7777",
			"escotista@grupo.example.com",
			"90000-0001",  # telefone da coordenadora, que vai no fato "responsável"
		):
			self.assertNotIn(dado, enviado)
		self.assertIn("⟦D", sugestao.contexto)
		self.assertIn("Paula Exemplo", sugestao.contexto)
		self.assertIn("Prefeitura Exemplo", sugestao.contexto)
		self.assertIn("ZZ Acampamento de Ofício", sugestao.contexto)
		self.assertIn("O Grupo Escoteiro Exemplo atua desde 1961.", sugestao.contexto)
		marcadores = json.loads(sugestao.mascaras)
		self.assertIn("(41) 98888-7777", marcadores.values())

		# A sugestão volta com o telefone de verdade e o mapa dos marcadores some.
		marcador = next(m for m, v in marcadores.items() if v == "(41) 98888-7777")
		self._gerar(r["nome"], f"Para contato, ligue {marcador}.")
		sugestao.reload()
		self.assertEqual(sugestao.situacao, "Pronta")
		self.assertEqual(sugestao.resultado, "Para contato, ligue (41) 98888-7777.")
		self.assertFalse(sugestao.mascaras)

	def test_trecho_vai_como_texto_a_trabalhar(self):
		r = self._pedir("formal", trecho="contaremos com *dois* extintores")
		self.assertEqual(r["alvo"], "Trecho")
		sugestao = frappe.get_doc(assistente.DOCTYPE, r["nome"])
		self.assertEqual(sugestao.trecho, "contaremos com _dois_ extintores")
		self.assertIn("TEXTO A TRABALHAR:\ncontaremos com _dois_ extintores", sugestao.contexto)
		self.assertIn("TEXTO ATUAL DO OFÍCIO", sugestao.contexto)

	def test_assunto_e_faltando_nao_mandam_trecho(self):
		r = self._pedir("assunto", trecho="um trecho")
		sugestao = frappe.get_doc(assistente.DOCTYPE, r["nome"])
		self.assertEqual((sugestao.alvo, sugestao.trecho or ""), ("Texto inteiro", ""))
		self.assertNotIn("TEXTO A TRABALHAR", sugestao.contexto)

	def test_limite_de_pedidos_em_andamento(self):
		for _ in range(assistente.LIMITE_EM_ANDAMENTO):
			self._pedir()
		with self.assertRaises(frappe.ValidationError):
			self._pedir()

	# ---------------------------------------------------------- job

	def test_job_grava_pronta_com_o_markdown_da_folha(self):
		r = self._pedir()
		modelo = self._gerar(r["nome"], "Texto *melhor* com [completar: horário].")
		self.assertEqual(modelo.call_args.kwargs["funcionalidade"], "oficio")
		self.assertEqual(modelo.call_args.kwargs["usuario"], COM_IA)
		self.assertIn("NUNCA invente fatos", modelo.call_args.kwargs["system_prompt"])
		frappe.set_user(COM_IA)
		estado = api.status_da_sugestao(r["nome"])
		self.assertEqual(estado["situacao"], "Pronta")
		self.assertEqual(estado["resultado"], "Texto _melhor_ com [completar: horário].")
		self.assertIn("só é emitido depois de completar", estado["aviso"])
		self.assertEqual(estado["erro"], "")

	def test_job_grava_falhou_com_erro_amigavel(self):
		r = self._pedir()
		self._gerar(r["nome"], erro=LLMRequestError("HTTP 429"))
		frappe.set_user(COM_IA)
		estado = api.status_da_sugestao(r["nome"])
		self.assertEqual((estado["situacao"], estado["erro"]), ("Falhou", assistente.ERRO_LIMITE))

		r = self._pedir()
		self._gerar(r["nome"], erro=RuntimeError("caiu"))
		frappe.set_user(COM_IA)
		self.assertEqual(api.status_da_sugestao(r["nome"])["erro"], assistente.ERRO_GENERICO)

		r = self._pedir()
		self._gerar(r["nome"], erro=LLMBudgetError("Acabou o orçamento."))
		frappe.set_user(COM_IA)
		self.assertEqual(api.status_da_sugestao(r["nome"])["erro"], "Acabou o orçamento.")

		r = self._pedir()
		self._gerar(r["nome"], "   ")
		frappe.set_user(COM_IA)
		self.assertEqual(api.status_da_sugestao(r["nome"])["erro"], assistente.ERRO_VAZIO)

	def test_job_de_faltando_devolve_lista(self):
		r = self._pedir("faltando")
		self._gerar(r["nome"], "- Horário de saída — Não está no texto. (campo: quando)")
		frappe.set_user(COM_IA)
		estado = api.status_da_sugestao(r["nome"])
		self.assertEqual(estado["tipo"], "lista")
		self.assertEqual(
			estado["resultado"],
			[{"titulo": "Horário de saída", "detalhe": "Não está no texto.", "campo": "quando"}],
		)
		r = self._pedir("faltando")
		self._gerar(r["nome"], "NADA")
		frappe.set_user(COM_IA)
		estado = api.status_da_sugestao(r["nome"])
		self.assertEqual((estado["situacao"], estado["resultado"]), ("Pronta", []))

	def test_job_de_assunto(self):
		r = self._pedir("assunto")
		self._gerar(r["nome"], "Assunto: Comunicação de acampamento.")
		frappe.set_user(COM_IA)
		self.assertEqual(api.status_da_sugestao(r["nome"])["resultado"], "Comunicação de acampamento")

	def test_job_nao_refaz_sugestao_que_ja_terminou(self):
		r = self._pedir()
		self._gerar(r["nome"], "Primeira.")
		modelo = self._gerar(r["nome"], "Segunda.")
		modelo.assert_not_called()

	# ---------------------------------------------------------- quem lê

	def test_status_so_para_o_dono(self):
		r = self._pedir()
		frappe.set_user(COORDENADORA)
		with self.assertRaises(frappe.DoesNotExistError):
			api.status_da_sugestao(r["nome"])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			api.status_da_sugestao(r["nome"])
		frappe.set_user(COM_IA)
		with self.assertRaises(frappe.DoesNotExistError):
			api.status_da_sugestao("nao-existe")
		self.assertEqual(api.status_da_sugestao(r["nome"])["situacao"], "Gerando")
