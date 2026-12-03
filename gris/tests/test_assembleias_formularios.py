# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Formulários de candidatura e de assuntos gerais e a página pública (spec RF-09, RF-12, RF-13)."""

from __future__ import annotations

import json
import random
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_years, getdate

from gris.api.assembleias import constantes as c
from gris.api.assembleias import formularios as f
from gris.tests.test_assembleias_criacao import _criar, _usuario

PREFIXO = "ZZ Teste Assembleia"


def _cpf() -> str:
	"""CPF válido aleatório, para não colidir com cadastros do site."""
	base = [random.randint(0, 9) for _ in range(9)]
	for _ in range(2):
		soma = sum(d * p for d, p in zip(base, range(len(base) + 1, 1, -1), strict=False))
		resto = (soma * 10) % 11
		base.append(0 if resto == 10 else resto)
	return "".join(map(str, base))


def _associado(sufixo, anos=30, categoria="Dirigente", status="Válido", ativo=True, usuario=None) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": f"{PREFIXO} {sufixo}",
			"cpf": _cpf(),
			"data_de_nascimento": add_years(getdate(), -anos),
			"categoria": categoria,
			"status_no_grupo": "Ativo" if ativo else "Inativo",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	# Direto no banco: salvar id_escoteiros/registro pelo doc dispara integrações reais.
	frappe.db.set_value(
		"Associado",
		doc.name,
		{
			"status": status,
			"validade_registro": add_years(getdate(), 1),
			"registro": f"R{sufixo}",
			# O controller deriva a situação do histórico; o teste a força direto.
			"status_no_grupo": "Ativo" if ativo else "Inativo",
		},
	)
	if usuario:
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", _usuario(usuario))
	return doc.name


def _responsavel(sufixo, usuario=None) -> str:
	doc = frappe.get_doc(
		{"doctype": "Responsavel", "nome_completo": f"{PREFIXO} Resp {sufixo}", "cpf": _cpf()}
	).insert(ignore_permissions=True)
	if usuario:
		frappe.db.set_value("Responsavel", doc.name, "email", _usuario(usuario))
	return doc.name


def _dia_livre(minimo: int, maximo: int):
	"""Uma data entre `minimo` e `maximo` dias à frente sem outra assembleia (a data é única)."""
	for dias in range(minimo, maximo + 1):
		data = add_days(getdate(), dias)
		if not frappe.db.exists(c.DOCTYPE_ASSEMBLEIA, {"data": data}):
			return data
	raise AssertionError("nenhum dia livre para a assembleia de teste")


class _Base(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.name = _criar(add_days(getdate(), 30))["name"]
		# As inscrições abrem com o edital publicado.
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "edital_publicado", 1)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _como(self, usuario):
		frappe.set_user(usuario)


class TestPessoaEElegibilidade(_Base):
	def test_pessoa_do_usuario(self):
		associado = _associado("A1", usuario="zz-asm-a1@example.com")
		responsavel = _responsavel("R1", usuario="zz-asm-r1@example.com")
		_usuario("zz-asm-ninguem@example.com")

		self.assertEqual(f.pessoa_do_usuario("zz-asm-a1@example.com").name, associado)
		self.assertEqual(f.pessoa_do_usuario("zz-asm-r1@example.com").tipo, "Responsavel")
		self.assertEqual(f.pessoa_do_usuario("zz-asm-r1@example.com").name, responsavel)
		self.assertIsNone(f.pessoa_do_usuario("zz-asm-ninguem@example.com"))
		self.assertIsNone(f.pessoa_do_usuario("Guest"))

	def test_regras_por_cargo(self):
		data = getdate()
		jovem = f._pessoa("Associado", _associado("J17", anos=17, categoria="Beneficiário"))
		vencido = f._pessoa("Associado", _associado("V", status="Vencido"))
		inativo = f._pessoa("Associado", _associado("I", ativo=False))
		resp = f._pessoa("Responsavel", _responsavel("R2"))

		self.assertTrue(f.elegibilidade(c.FORMULARIO_MESA, jovem, data)["ok"])
		self.assertFalse(f.elegibilidade(c.FORMULARIO_DELEGADO, jovem, data)["ok"])
		self.assertFalse(f.elegibilidade(c.FORMULARIO_DELEGADO, vencido, data)["ok"])
		cf = f.elegibilidade(c.FORMULARIO_COMISSAO_FISCAL, vencido, data)
		self.assertTrue(cf["ok"])
		self.assertIn("até a posse", cf["aviso"])
		self.assertFalse(f.elegibilidade(c.FORMULARIO_MESA, inativo, data)["ok"])
		self.assertFalse(f.elegibilidade(c.FORMULARIO_DELEGADO, resp, data)["ok"])
		self.assertTrue(f.elegibilidade(c.FORMULARIO_DIRETORIA, resp, data)["aviso"])
		self.assertTrue(f.elegibilidade(c.FORMULARIO_MESA, resp, data)["ok"])
		self.assertFalse(f.elegibilidade(c.FORMULARIO_MESA, None, data)["ok"])


class TestEnvios(_Base):
	def test_candidatura_a_mesa_e_duplicidade(self):
		_associado("M", usuario="zz-asm-m@example.com")
		self._como("zz-asm-m@example.com")
		resposta = f.enviar_candidatura(self.name, c.CARGO_PRESIDENTE_MESA, 1, "Bio", "Quero ajudar")
		self.assertEqual(resposta["cargo"], c.CARGO_PRESIDENTE_MESA)
		with self.assertRaisesRegex(frappe.ValidationError, "já se candidatou"):
			f.enviar_candidatura(self.name, c.CARGO_PRESIDENTE_MESA, 1)
		# O mesmo pode concorrer a secretário.
		f.enviar_candidatura(self.name, c.CARGO_SECRETARIO_MESA, 1)
		frappe.set_user("Administrator")
		self.assertEqual(f.contar_inscricoes(self.name)[c.CARGO_SECRETARIO_MESA], 1)

	def test_inscricao_so_abre_com_o_edital_publicado(self):
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "edital_publicado", 0)
		doc = frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, self.name)
		situacao = f.situacao_agora(doc, c.FORMULARIO_MESA)
		self.assertTrue(situacao["aguardando_edital"])
		self.assertFalse(situacao["aberto"])
		_associado("AE", usuario="zz-asm-ae@example.com")
		self._como("zz-asm-ae@example.com")
		with self.assertRaisesRegex(frappe.ValidationError, "publicação do edital"):
			f.enviar_candidatura(self.name, c.CARGO_PRESIDENTE_MESA, 1)
		with self.assertRaisesRegex(frappe.ValidationError, "publicação do edital"):
			f.enviar_assunto_geral(self.name, "Assunto", 1)

	def test_sem_confirmacao(self):
		_associado("SC", usuario="zz-asm-sc@example.com")
		self._como("zz-asm-sc@example.com")
		with self.assertRaisesRegex(frappe.ValidationError, "Confirme"):
			f.enviar_candidatura(self.name, c.CARGO_DELEGADO, 0)

	def test_sem_cadastro_e_visitante(self):
		self._como(_usuario("zz-asm-sem@example.com"))
		with self.assertRaisesRegex(frappe.ValidationError, "não está ligado"):
			f.enviar_candidatura(self.name, c.CARGO_PRESIDENTE_MESA, 1)
		frappe.set_user("Guest")
		with self.assertRaises(frappe.ValidationError):
			f.enviar_assunto_geral(self.name, "Assunto", 1)

	def test_prazo_encerrado(self):
		# Diretoria e comissão fiscal fecham 8 dias antes; a assembleia é em menos de 8 dias.
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "data", _dia_livre(2, 7))
		config = frappe.get_single(c.DOCTYPE_CONFIGURACOES)
		config.manter_aberto_sem_candidatos = 0
		config.save()
		_associado("P", usuario="zz-asm-p@example.com")
		self._como("zz-asm-p@example.com")
		with self.assertRaisesRegex(frappe.ValidationError, "Inscrições encerradas"):
			f.enviar_candidatura(self.name, c.CARGO_COMISSAO_FISCAL, 1)

	def test_reaberto_sem_candidatos(self):
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "data", _dia_livre(2, 7))
		_associado("RA", usuario="zz-asm-ra@example.com")
		self._como("zz-asm-ra@example.com")
		f.enviar_candidatura(self.name, c.CARGO_COMISSAO_FISCAL, 1)

	def test_fora_da_pauta(self):
		# A pauta muda antes da publicação; depois, trava.
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "edital_publicado", 0)
		doc = frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, self.name)
		doc.set("pauta", [i for i in doc.pauta if i.finalidade != c.FINALIDADE_DELEGADOS])
		doc.save()
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "edital_publicado", 1)
		_associado("FP", usuario="zz-asm-fp@example.com")
		self._como("zz-asm-fp@example.com")
		with self.assertRaisesRegex(frappe.ValidationError, "não tem eleição"):
			f.enviar_candidatura(self.name, c.CARGO_DELEGADO, 1)

	def test_assunto_geral(self):
		_associado("AG", usuario="zz-asm-ag@example.com")
		self._como("zz-asm-ag@example.com")
		self.assertEqual(
			f.enviar_assunto_geral(self.name, "  Taxa do acampamento  ", 1)["conteudo"], "Taxa do acampamento"
		)
		with self.assertRaises(frappe.ValidationError):
			f.enviar_assunto_geral(self.name, "   ", 1)
		with self.assertRaisesRegex(frappe.ValidationError, "2000"):
			f.enviar_assunto_geral(self.name, "x" * 2001, 1)


class TestChapa(_Base):
	def _membros(self, pessoas, **extra):
		return json.dumps(
			[
				{"funcao": funcao, "pessoa": f"Associado::{pessoa}", **extra}
				for funcao, pessoa in zip(f.funcoes_eleitas(), pessoas, strict=False)
			]
		)

	def setUp(self):
		super().setUp()
		self.funcoes = f.funcoes_eleitas()
		if len(self.funcoes) < 2:
			self.skipTest("o site precisa de ao menos duas funções eleitas")
		self.pessoas = [_associado(f"CH{i}") for i in range(len(self.funcoes) * 2)]
		_associado("CHR", usuario="zz-asm-chapa@example.com")
		self._como("zz-asm-chapa@example.com")

	def test_chapa_completa(self):
		resposta = f.enviar_chapa(self.name, self._membros(self.pessoas), 1)
		self.assertEqual(resposta["titulo"], "Chapa 1")
		self.assertEqual(len(resposta["membros"]), len(self.funcoes))

	def test_chapa_incompleta(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Preencha todas as funções"):
			f.enviar_chapa(self.name, self._membros(self.pessoas[:1]), 1)

	def test_pessoa_repetida_na_chapa(self):
		repetida = [self.pessoas[0]] * len(self.funcoes)
		with self.assertRaisesRegex(frappe.ValidationError, "mais de uma função"):
			f.enviar_chapa(self.name, self._membros(repetida), 1)

	def test_pessoa_em_duas_chapas(self):
		f.enviar_chapa(self.name, self._membros(self.pessoas), 1)
		outra = [self.pessoas[0], *self.pessoas[len(self.funcoes) + 1 :]]
		with self.assertRaisesRegex(frappe.ValidationError, "já está na Chapa 1"):
			f.enviar_chapa(self.name, self._membros(outra), 1)


class TestInscricoesEPublica(_Base):
	def test_retirar_e_pagina_publica(self):
		_associado("PB", usuario="zz-asm-pb@example.com")
		self._como("zz-asm-pb@example.com")
		f.enviar_candidatura(self.name, c.CARGO_DELEGADO, 1, "Bio <b>", "Motivo")
		frappe.set_user("Administrator")

		publica = f.dados_publicos(self.name)
		delegados = next(g for g in publica["cargos"] if g["cargo"] == c.CARGO_DELEGADO)
		self.assertEqual(set(delegados["candidaturas"][0]), {"nome", "registro", "biografia", "motivacao"})

		name = frappe.get_all(c.DOCTYPE_CANDIDATURA, filters={"assembleia": self.name}, pluck="name")[0]
		with self.assertRaises(frappe.ValidationError):
			f.retirar_inscricao("candidatura", name, "  ")
		f.retirar_inscricao("candidatura", name, "Desistência")
		publica = f.dados_publicos(self.name)
		self.assertFalse(next(g for g in publica["cargos"] if g["cargo"] == c.CARGO_DELEGADO)["candidaturas"])
		gestao = f.listar_inscricoes(self.name)
		self.assertEqual(
			next(g for g in gestao["cargos"] if g["cargo"] == c.CARGO_DELEGADO)["candidaturas"][0]["status"],
			"Retirada",
		)

	def test_retirar_exige_gestor(self):
		self._como(_usuario("zz-asm-x@example.com"))
		with self.assertRaises(frappe.PermissionError):
			f.retirar_inscricao("candidatura", "qualquer", "motivo")

	def test_pagina_publica_mostra_cada_cargo_mesmo_sem_candidatos(self):
		frappe.set_user("Guest")
		html = self._renderizar(f"/assembleias/candidaturas?assembleia={self.name}")
		for titulo in ("Presidente da mesa", "Secretário da mesa", "Comissão fiscal", "Diretoria"):
			self.assertIn(titulo, html)
		self.assertIn("Nenhum candidato até agora.", html)
		self.assertIn("Nenhuma chapa inscrita até agora.", html)
		self.assertIn("Inscrições abertas até", html)

	def test_pagina_publica_escapa_html(self):
		_associado("ESC", usuario="zz-asm-esc@example.com")
		self._como("zz-asm-esc@example.com")
		f.enviar_candidatura(self.name, c.CARGO_DELEGADO, 1, "<script>alert(1)</script>", "")
		frappe.set_user("Guest")
		html = self._renderizar(f"/assembleias/candidaturas?assembleia={self.name}")
		self.assertIn("Zz Teste Assembleia Esc", html)
		# O Frappe já guarda o texto escapado; o template escapa de novo. O que importa é
		# que nenhuma tag vinda do candidato chegue ao HTML.
		self.assertNotIn("<script>alert(1)</script>", html)
		self.assertIn("alert(1)", html)

	def _renderizar(self, caminho: str) -> str:
		import frappe.app
		from frappe.website.serve import get_response
		from werkzeug.test import EnvironBuilder

		anterior = getattr(frappe.local, "request", None)
		rota, _sep, consulta = caminho.partition("?")
		frappe.local.request = frappe.app.Request(
			EnvironBuilder(
				path=rota, query_string=consulta, headers={"Host": frappe.local.site}
			).get_environ()
		)
		frappe.local.form_dict = frappe._dict(
			dict(parte.split("=", 1) for parte in consulta.split("&") if "=" in parte)
		)
		try:
			return get_response(rota.lstrip("/")).get_data(as_text=True)
		finally:
			frappe.local.request = anterior


class TestInclusaoManual(_Base):
	"""Candidatura incluída à mão, fora do prazo, com o registro de quem incluiu."""

	def _fechar_prazos(self):
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "data", _dia_livre(2, 7))
		config = frappe.get_single(c.DOCTYPE_CONFIGURACOES)
		config.manter_aberto_sem_candidatos = 0
		config.save()

	def test_gestor_inclui_fora_do_prazo_e_fica_o_log(self):
		self._fechar_prazos()
		pessoa = _associado("MAN")
		resposta = f.adicionar_inscricao(
			self.name, c.CARGO_COMISSAO_FISCAL, f"Associado::{pessoa}", observacao="Inscrição feita na sessão"
		)
		cand = frappe.get_all(
			c.DOCTYPE_CANDIDATURA,
			filters={"assembleia": self.name, "candidato": pessoa},
			fields=["name", "origem", "incluida_por", "incluida_em", "observacao_inclusao"],
		)[0]
		self.assertEqual((cand.origem, cand.incluida_por), ("Manual", "Administrator"))
		self.assertTrue(cand.incluida_em)
		self.assertEqual(cand.observacao_inclusao, "Inscrição feita na sessão")
		comentario = frappe.get_all(
			"Comment",
			filters={"reference_doctype": c.DOCTYPE_CANDIDATURA, "reference_name": cand.name},
			pluck="content",
		)
		self.assertTrue(any("adicionada manualmente" in texto for texto in comentario))
		listada = next(g for g in resposta["cargos"] if g["cargo"] == c.CARGO_COMISSAO_FISCAL)[
			"candidaturas"
		][0]
		self.assertEqual(listada["origem"], "Manual")
		self.assertTrue(listada["incluida_por_nome"])

	def test_formulario_marca_a_origem(self):
		_associado("FO", usuario="zz-asm-fo@example.com")
		self._como("zz-asm-fo@example.com")
		f.enviar_candidatura(self.name, c.CARGO_PRESIDENTE_MESA, 1)
		frappe.set_user("Administrator")
		origem = frappe.db.get_value(c.DOCTYPE_CANDIDATURA, {"assembleia": self.name}, "origem")
		self.assertEqual(origem, "Formulário")

	def test_inclusao_manual_respeita_elegibilidade_e_duplicidade(self):
		vencido = _associado("VEN", status="Vencido")
		with self.assertRaisesRegex(frappe.ValidationError, "registro ativo"):
			f.adicionar_inscricao(self.name, c.CARGO_DELEGADO, f"Associado::{vencido}")
		pessoa = _associado("DUP")
		f.adicionar_inscricao(self.name, c.CARGO_DELEGADO, f"Associado::{pessoa}")
		with self.assertRaisesRegex(frappe.ValidationError, "já é candidato"):
			f.adicionar_inscricao(self.name, c.CARGO_DELEGADO, f"Associado::{pessoa}")

	def test_cargo_fora_da_pauta_e_recusado(self):
		frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, self.name, "edital_publicado", 0)
		doc = frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, self.name)
		doc.set("pauta", [i for i in doc.pauta if i.finalidade != c.FINALIDADE_DELEGADOS])
		doc.save()
		with self.assertRaisesRegex(frappe.ValidationError, "não tem eleição"):
			f.adicionar_inscricao(self.name, c.CARGO_DELEGADO, f"Associado::{_associado('FP2')}")

	def test_quem_nao_gerencia_nem_secretaria_nao_inclui(self):
		alvo = _associado("ALV")
		_associado("NAO", usuario="zz-asm-nao@example.com")
		self._como("zz-asm-nao@example.com")
		with self.assertRaises(frappe.PermissionError):
			f.adicionar_inscricao(self.name, c.CARGO_DELEGADO, f"Associado::{alvo}")

	def test_secretario_da_mesa_inclui(self):
		secretario = _associado("SEC", usuario="zz-asm-sec2@example.com")
		frappe.db.set_value(
			c.DOCTYPE_ASSEMBLEIA, self.name, {"secretario_tipo": "Associado", "secretario": secretario}
		)
		alvo = _associado("NAHORA")
		self._como("zz-asm-sec2@example.com")
		f.adicionar_inscricao(self.name, c.CARGO_DELEGADO, f"Associado::{alvo}", observacao="Na hora")
		frappe.set_user("Administrator")
		incluida_por = frappe.db.get_value(c.DOCTYPE_CANDIDATURA, {"candidato": alvo}, "incluida_por")
		self.assertEqual(incluida_por, "zz-asm-sec2@example.com")

	def test_chapa_manual(self):
		funcoes = f.funcoes_eleitas()
		if len(funcoes) < 2:
			self.skipTest("o site precisa de ao menos duas funções eleitas")
		pessoas = [_associado(f"CM{i}") for i in range(len(funcoes))]
		membros = json.dumps(
			[
				{"funcao": funcao, "pessoa": f"Associado::{p}"}
				for funcao, p in zip(funcoes, pessoas, strict=False)
			]
		)
		# Quem inclui fica como responsável pela chapa.
		# `_associado` recria o usuário sem papéis: o papel entra depois.
		responsavel = _associado("GCH", usuario="zz-asm-gestor-chapa@example.com")
		gestor = _usuario("zz-asm-gestor-chapa@example.com", (c.ROLE_GESTOR_ASSEMBLEIAS,))
		self._como(gestor)
		resposta = f.adicionar_inscricao(
			self.name, c.FORMULARIO_DIRETORIA, membros=membros, observacao="Chapa na sessão"
		)
		frappe.set_user("Administrator")
		chapa = frappe.get_all(
			c.DOCTYPE_CHAPA,
			filters={"assembleia": self.name},
			fields=["name", "origem", "responsavel_usuario", "responsavel_pessoa", "observacao_inclusao"],
		)[0]
		self.assertEqual(chapa.origem, "Manual")
		self.assertEqual((chapa.responsavel_usuario, chapa.responsavel_pessoa), (gestor, responsavel))
		self.assertEqual(chapa.observacao_inclusao, "Chapa na sessão")
		self.assertEqual(
			resposta["chapas"][0]["responsavel_nome"],
			frappe.db.get_value("Associado", responsavel, "nome_completo"),
		)

	def test_chapa_sem_funcao_eleita_explica_o_que_falta(self):
		with patch.object(f, "funcoes_eleitas", return_value=[]):
			with self.assertRaisesRegex(frappe.ValidationError, "Nenhuma função"):
				f.adicionar_inscricao(self.name, c.FORMULARIO_DIRETORIA, membros="[]")
		self.assertFalse(frappe.db.exists(c.DOCTYPE_CHAPA, {"assembleia": self.name}))

	def test_assunto_geral_manual(self):
		self._fechar_prazos()
		autor = _responsavel("AG")
		resposta = f.adicionar_inscricao(
			self.name,
			c.FORMULARIO_ASSUNTOS_GERAIS,
			f"Responsavel::{autor}",
			conteudo="Troca do telhado da sede",
			observacao="Levantado na sessão",
		)
		assunto = frappe.get_all(
			c.DOCTYPE_ASSUNTO,
			filters={"assembleia": self.name},
			fields=["name", "pessoa", "nome", "conteudo", "origem", "incluida_por", "observacao_inclusao"],
		)[0]
		self.assertEqual((assunto.pessoa, assunto.nome), (autor, f"{PREFIXO} Resp AG"))
		self.assertEqual(assunto.conteudo, "Troca do telhado da sede")
		self.assertEqual((assunto.origem, assunto.incluida_por), ("Manual", "Administrator"))
		self.assertEqual(assunto.observacao_inclusao, "Levantado na sessão")
		comentarios = frappe.get_all(
			"Comment",
			filters={"reference_doctype": c.DOCTYPE_ASSUNTO, "reference_name": assunto.name},
			pluck="content",
		)
		self.assertTrue(any("Assunto adicionado manualmente" in texto for texto in comentarios))
		listado = resposta["assuntos"][0]
		self.assertEqual((listado["origem"], listado["incluida_por_nome"]), ("Manual", "Administrator"))

	def test_assunto_geral_manual_exige_autor_e_texto(self):
		with self.assertRaisesRegex(frappe.ValidationError, "quem enviou"):
			f.adicionar_inscricao(self.name, c.FORMULARIO_ASSUNTOS_GERAIS, conteudo="Algo")
		autor = f"Associado::{_associado('AGV')}"
		with self.assertRaisesRegex(frappe.ValidationError, "Preencha"):
			f.adicionar_inscricao(self.name, c.FORMULARIO_ASSUNTOS_GERAIS, autor, conteudo="  ")

	def test_assunto_geral_pelo_formulario_marca_a_origem(self):
		_associado("AGF", usuario="zz-asm-agf@example.com")
		self._como("zz-asm-agf@example.com")
		f.enviar_assunto_geral(self.name, "Prestação de contas do acampamento", 1)
		frappe.set_user("Administrator")
		origem = frappe.db.get_value(c.DOCTYPE_ASSUNTO, {"assembleia": self.name}, "origem")
		self.assertEqual(origem, "Formulário")
