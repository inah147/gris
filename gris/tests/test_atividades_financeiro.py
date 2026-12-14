# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Financeiro das atividades (fase 8): lista, sugestão do par, repasses, job e finalização.

Nenhuma transação real é tocada: a carteira de recebimento e os destinos são carteiras de teste
(prefixo ZZ), e as transações semeadas têm id ``ZZFIN-…``. ``frappe.enqueue`` é trocado (nada
de WhatsApp nem e-mail) e ``frappe.db.commit`` vira no-op, menos na classe de corrida, que usa
conexões próprias, commit de verdade e apaga tudo o que criou no fim.
"""

import json
import threading
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, now_datetime

from gris.api.atividades import cobranca as cob
from gris.api.atividades import financeiro as fin
from gris.api.atividades import pagina, participantes
from gris.tests.test_atividades_cobranca import (
	_apagar_cru,
	_associado,
	_atividade,
	_dados,
	_usuario,
)

DOMINIO = "example.com"
GESTOR = f"zz-fin-gestor@{DOMINIO}"
GESTOR_2 = f"zz-fin-gestor2@{DOMINIO}"
VISUALIZADOR = f"zz-fin-visualizador@{DOMINIO}"
COORDENADORA = f"zz-fin-coordenadora@{DOMINIO}"
SEM_PAPEL = f"zz-fin-sem-papel@{DOMINIO}"
SECAO = "ZZ Tropa Financeiro"

INST_RECEB = "ZZ Inst Recebimento"
INST_DESTINO = "ZZ Inst Destino"
RECEB = "ZZ Carteira Recebimento"
DESTINO = "ZZ Carteira Tropa"
OUTRA = "ZZ Carteira Outra"


# ------------------------------------------------------------------ funções puras


def _c(nome, valor, data, descricao=""):
	return {"name": nome, "valor": valor, "data": data, "descricao": descricao}


class TestRanking(TestCase):
	def test_saidas_valor_igual_ao_saldo_primeiro_depois_diferenca_e_data(self):
		ranqueadas = fin.ranquear_saidas(
			[
				_c("menor-longe", -400, "2027-01-01"),
				_c("igual", -450, "2027-01-01"),
				_c("menor-perto", -400, "2027-03-05"),
				_c("bem-menor", -100, "2027-03-05"),
			],
			450,
			"2027-03-05",
		)
		self.assertEqual(
			[c["name"] for c in ranqueadas], ["igual", "menor-perto", "menor-longe", "bem-menor"]
		)
		self.assertTrue(ranqueadas[0]["igual"])

	def test_saidas_desempata_pela_descricao_do_destino(self):
		ranqueadas = fin.ranquear_saidas(
			[
				_c("outra", -450, "2027-03-05", "Pagamento fornecedor"),
				_c("pix-tropa", -450, "2027-03-05", "Pix enviado Tropa Senior"),
			],
			450,
			"2027-03-05",
			"Tropa Senior",
		)
		self.assertEqual(ranqueadas[0]["name"], "pix-tropa")

	def test_chegadas_por_diferenca_de_valor_e_dias(self):
		ranqueadas = fin.ranquear_chegadas(
			[
				_c("tarifa", 448, "2027-02-05"),
				_c("igual-depois", 450, "2027-02-08"),
				_c("igual-mesmo-dia", 450, "2027-02-05"),
			],
			-450,
			"2027-02-05",
		)
		self.assertEqual([c["name"] for c in ranqueadas], ["igual-mesmo-dia", "igual-depois", "tarifa"])
		self.assertEqual(ranqueadas[2]["diferenca"], -2)
		self.assertEqual(fin.explicar_chegada(ranqueadas[0], "2027-02-05"), "Mesmo valor · mesmo dia")
		self.assertEqual(fin.explicar_chegada(ranqueadas[1], "2027-02-05"), "Mesmo valor · 3 dias depois")
		self.assertEqual(fin.explicar_chegada(ranqueadas[2], "2027-02-05"), "R$ 2,00 a menos · mesmo dia")

	def test_pre_selecao_so_com_uma_candidata_de_valor_igual(self):
		unica = fin.ranquear_chegadas(
			[_c("a", 450, "2027-02-05"), _c("b", 449.5, "2027-02-05")], -450, "2027-02-05"
		)
		self.assertEqual(fin.sugestao(unica), {"pre_selecionada": "a", "mais_provavel": None})

		duas = fin.ranquear_chegadas(
			[_c("a", 450, "2027-02-06"), _c("b", 450, "2027-02-05")], -450, "2027-02-05"
		)
		self.assertEqual(fin.sugestao(duas), {"pre_selecionada": None, "mais_provavel": "b"})

		nenhuma = fin.ranquear_chegadas([_c("a", 449, "2027-02-05")], -450, "2027-02-05")
		self.assertEqual(fin.sugestao(nenhuma), {"pre_selecionada": None, "mais_provavel": "a"})
		self.assertEqual(fin.sugestao([]), {"pre_selecionada": None, "mais_provavel": None})

	def test_saida_acima_do_saldo_vem_depois_e_nunca_e_mais_provavel(self):
		ranqueadas = fin.ranquear_saidas(
			[_c("acima", -460, "2027-01-01"), _c("menor", -300, "2027-01-01")], 450
		)
		self.assertEqual([c["name"] for c in ranqueadas], ["menor", "acima"])
		self.assertEqual(fin.sugestao(ranqueadas)["mais_provavel"], "menor")
		# Saldo zerado: tudo é aporte, e o financeiro escolhe sem palpite do Gris.
		so_acima = fin.ranquear_saidas([_c("aporte", -80, "2027-01-01")], 0)
		self.assertEqual(fin.sugestao(so_acima), {"pre_selecionada": None, "mais_provavel": None})
		self.assertEqual(fin.excedente(450, 530), 80)
		self.assertEqual(fin.excedente(450, 450.004), 0)

	def test_motivo_para_nao_finalizar(self):
		self.assertIn("encerramento", fin.motivo_para_nao_finalizar("Recebendo", 0, 0, "", 1))
		self.assertIn("já foi finalizada", fin.motivo_para_nao_finalizar("Finalizado", 0, 0, "", 1))
		self.assertIn("aguardando", fin.motivo_para_nao_finalizar("Encerrado", 0, 1, "", 1))
		self.assertIn("Confirme", fin.motivo_para_nao_finalizar("Encerrado", 0, 0, "", 0))
		self.assertIn("justificativa", fin.motivo_para_nao_finalizar("Encerrado", 120, 0, "curta", 1))
		self.assertIsNone(fin.motivo_para_nao_finalizar("Encerrado", 120, 0, "Fica no caixa da seção", 1))
		self.assertIsNone(fin.motivo_para_nao_finalizar("Encerrado", 0, 0, "", 1))

	def test_interpretar_busca(self):
		self.assertEqual(fin.interpretar_busca("05/02/2027"), {"data": date(2027, 2, 5)})
		self.assertEqual(fin.interpretar_busca("1.920,00"), {"valor": 1920.0})
		self.assertEqual(fin.interpretar_busca("R$ 1.920"), {"valor": 1920.0})
		self.assertEqual(fin.interpretar_busca("450"), {"valor": 450.0})
		self.assertEqual(fin.interpretar_busca("12,5"), {"valor": 12.5})
		self.assertEqual(fin.interpretar_busca("  pix   enviado "), {"texto": "pix enviado"})
		self.assertEqual(fin.interpretar_busca("31/02/2027"), {"texto": "31/02/2027"})
		self.assertEqual(fin.interpretar_busca(""), {})

	def test_periodo_e_situacao(self):
		self.assertEqual(fin.periodo("2027-03-13 08:00:00", "2027-03-15 18:00:00"), "13 a 15/03")
		self.assertEqual(fin.periodo("2027-03-30", "2027-04-02"), "30/03 a 02/04")
		self.assertEqual(fin.periodo("2027-03-27 08:00:00", "2027-03-27 17:00:00"), "27/03")
		self.assertEqual(fin.situacao("Encerrado", "", "", None, 1)["texto"], "Aguardando chegada")
		self.assertEqual(
			fin.situacao("Recebendo", "", "05/03 às 23h59", None, 0)["texto"], "Recebendo até 05/03"
		)


# ------------------------------------------------------------------ fixtures


def _destinos_de_teste():
	for nome in (INST_RECEB, INST_DESTINO):
		if not frappe.db.exists("Instituicao Financeira", nome):
			frappe.get_doc({"doctype": "Instituicao Financeira", "nome": nome, "ativa": 1}).insert(
				ignore_permissions=True
			)
	for nome, instituicao in ((RECEB, INST_RECEB), (DESTINO, INST_DESTINO), (OUTRA, INST_DESTINO)):
		if not frappe.db.exists("Carteira", nome):
			frappe.get_doc(
				{"doctype": "Carteira", "nome": nome, "ativa": 1, "instituicao_financeira": instituicao}
			).insert(ignore_permissions=True)


def _transacao(carteira, valor, data, descricao="Pix", nome=None, **extras) -> str:
	"""Transação semeada (id ``ZZFIN-…``), como a importação do extrato traria."""
	nome = nome or f"ZZFIN-{frappe.generate_hash(length=10)}"
	instituicao = frappe.db.get_value("Carteira", carteira, "instituicao_financeira")
	frappe.get_doc(
		{
			"doctype": "Transacao Extrato Geral",
			"id": nome,
			"descricao": descricao,
			"debito_credito": "Débito" if valor < 0 else "Crédito",
			"valor": valor,
			"valor_absoluto": abs(valor),
			"data_transacao": data,
			"carteira": carteira,
			"instituicao": instituicao,
			"fonte": "Planilha",
			**extras,
		}
	).insert(ignore_permissions=True)
	return nome


def _total_de_transacoes() -> int:
	return frappe.db.count("Transacao Extrato Geral")


class _Base(FrappeTestCase):
	"""Atividade recebendo, com 3 pagos (180 + 180 + 90 = R$ 450) e carteiras de teste."""

	ARRECADADO = 450

	def setUp(self):
		for alvo in (
			"gris.api.calendario_notificacoes.notificar_alteracao_calendario",
			"frappe.enqueue",
			"frappe.db.commit",
		):
			patcher = patch(alvo)
			self.addCleanup(patcher.stop)
			patcher.start()
		patcher = patch.object(fin, "_configuracoes", return_value={"carteira_recebimento": RECEB})
		self.addCleanup(patcher.stop)
		patcher.start()

		frappe.set_user("Administrator")
		_usuario(GESTOR, ("Gestor Financeiro",))
		_usuario(VISUALIZADOR, ("Visualizador Financeiro",))
		_usuario(COORDENADORA)
		_usuario(SEM_PAPEL)
		_destinos_de_teste()

		self.coordenadora = _associado(
			"ZZ Coordenadora Financeiro", "Escotista", "1985-01-01", secao="", usuario=COORDENADORA
		)
		self.jovem1 = _associado("ZZ Jovem Um Financeiro", "Beneficiário", "2014-01-01", secao=SECAO)
		self.jovem2 = _associado("ZZ Jovem Dois Financeiro", "Beneficiário", "2013-01-01", secao=SECAO)
		self.chefe = _associado("ZZ Chefe Financeiro", "Escotista", "1990-01-01", secao=SECAO)
		self.atividade = _atividade(
			"ZZ Acampamento Financeiro",
			secoes=[{"secao": SECAO}],
			coordenadores=[{"associado": self.coordenadora}],
			tem_cobranca=1,
		)
		frappe.set_user(COORDENADORA)
		participantes.gerar_participantes(self.atividade, previa=0)
		agora = now_datetime()
		self.inicio = agora - timedelta(days=10)
		cob.salvar_cobranca(
			self.atividade,
			_dados(
				{"Beneficiário": 180, "Escotista": 90}, self.inicio, agora + timedelta(days=5), secoes=[SECAO]
			),
			previa=0,
			agendar=1,
		)
		frappe.set_user("Administrator")
		for pessoa in (self.jovem1, self.jovem2, self.chefe):
			self._pagar(pessoa)
		self.hoje = getdate()
		self.ontem = add_days(self.hoje, -1)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	# -------------------------------------------------- atalhos

	def _pagar(self, pessoa):
		nome = frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": pessoa}
		)
		frappe.db.set_value(
			"Participante da Atividade", nome, {"status_pagamento": "Pago", "pago_em": now_datetime()}
		)
		cob.gravar_totais(self.atividade)

	def _como(self, usuario, funcao, *args, **kwargs):
		frappe.set_user(usuario)
		try:
			return funcao(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def _registrar(self, saida, chegada=None, destino=DESTINO, tipo="Carteira", como=GESTOR, **kwargs):
		return self._como(
			como,
			fin.registrar_repasse,
			self.atividade,
			tipo,
			destino,
			saida,
			chegada,
			**kwargs,
		)

	def _encerrar(self):
		frappe.db.set_value("Financeiro da Atividade", self.atividade, "status", "Encerrado")

	def _marcas(self, nome) -> dict:
		return frappe.db.get_value(
			"Transacao Extrato Geral",
			nome,
			["repasse_entre_contas", "nome_atividade", "transacao_revisada", "repasse_atividade"],
			as_dict=True,
		)

	def _repasses(self):
		return frappe.get_all(
			"Repasse da Atividade",
			filters={"parent": self.atividade, "parenttype": "Financeiro da Atividade"},
			fields=[
				"name",
				"status",
				"valor",
				"diferenca",
				"transacao_saida",
				"transacao_chegada",
				"vinculado_por",
				"estado_anterior",
			],
			order_by="idx asc",
		)

	def _repassado(self) -> float:
		return frappe.db.get_value("Financeiro da Atividade", self.atividade, "total_repassado")


# ------------------------------------------------------------------ sugestões


class TestSugestoes(_Base):
	def test_saidas_regras_de_carteira_sinal_data_saldo_e_outro_repasse(self):
		dia = add_days(self.hoje, -2)
		igual = _transacao(RECEB, -450, dia, "Pix enviado Tropa")
		menor = _transacao(RECEB, -200, dia, "Transferência enviada")
		acima = _transacao(RECEB, -452, dia, "Acima do saldo + R$ 1")
		_transacao(RECEB, 450, dia, "Crédito na carteira certa")
		_transacao(OUTRA, -450, dia, "Débito em outra carteira")
		_transacao(RECEB, -450, add_days(self.inicio, -1), "Antes do início do pagamento")
		_transacao(RECEB, -450, dia, "Duplicata", excluir_do_total=1)
		ja_usada = _transacao(RECEB, -100, dia, "Já está em outro repasse")
		frappe.db.set_value("Transacao Extrato Geral", ja_usada, "repasse_atividade", self.atividade)

		r = self._como(GESTOR, fin.sugerir_saidas, self.atividade)

		# Acima do saldo também é candidata (aporte), mas depois das que cabem.
		self.assertEqual([c["name"] for c in r["candidatas"]], [igual, menor, acima])
		self.assertEqual(r["pre_selecionada"], igual)
		self.assertEqual(r["saldo"], self.ARRECADADO)
		self.assertEqual(r["candidatas"][0]["sub"], "Valor igual ao saldo · única na janela")
		self.assertEqual(r["candidatas"][2]["sub"], "R$ 2,00 acima do saldo")

	def test_duas_saidas_de_valor_igual_nao_pre_seleciona(self):
		_transacao(RECEB, -450, add_days(self.hoje, -2))
		mais_perto = _transacao(RECEB, -450, self.hoje)

		r = self._como(GESTOR, fin.sugerir_saidas, self.atividade)

		self.assertIsNone(r["pre_selecionada"])
		self.assertEqual(r["mais_provavel"], mais_perto)

	def test_chegadas_janela_destino_sinal_e_cobip_fora(self):
		saida = _transacao(RECEB, -450, self.hoje)
		igual = _transacao(DESTINO, 450, self.hoje, "Pix recebido")
		perto = _transacao(DESTINO, 449.5, add_days(self.hoje, 1), "Pix recebido")
		_transacao(DESTINO, 450, add_days(self.hoje, 6), "Depois da janela")
		_transacao(DESTINO, 450, add_days(self.hoje, -2), "Antes da janela")
		_transacao(DESTINO, 448.5, self.hoje, "Fora da tolerância")
		_transacao(OUTRA, 450, self.hoje, "Outra carteira")
		_transacao(DESTINO, -450, self.hoje, "Débito no destino")
		_transacao(
			DESTINO,
			450,
			self.hoje,
			"Crédito de cobrança",
			nome=f"COBIP-ZZFIN-{frappe.generate_hash(length=6)}",
		)

		r = self._como(GESTOR, fin.sugerir_chegadas, self.atividade, saida, "Carteira", DESTINO)

		self.assertEqual([c["name"] for c in r["candidatas"]], [igual, perto])
		self.assertEqual(r["pre_selecionada"], igual)
		self.assertEqual(r["valor_saida"], 450)

	def test_chegada_por_instituicao(self):
		saida = _transacao(RECEB, -450, self.hoje)
		na_tropa = _transacao(DESTINO, 450, self.hoje)
		na_outra = _transacao(OUTRA, 450, self.hoje)

		r = self._como(
			GESTOR, fin.sugerir_chegadas, self.atividade, saida, "Instituicao Financeira", INST_DESTINO
		)

		self.assertEqual({c["name"] for c in r["candidatas"]}, {na_tropa, na_outra})
		self.assertIsNone(r["pre_selecionada"])

	def test_destino_nao_pode_ser_a_carteira_de_recebimento(self):
		saida = _transacao(RECEB, -450, self.hoje)
		destinos = {(d["tipo"], d["nome"]) for d in fin.destinos_de_repasse()}
		self.assertNotIn(("Carteira", RECEB), destinos)
		self.assertNotIn(("Instituicao Financeira", INST_RECEB), destinos)
		self.assertIn(("Carteira", DESTINO), destinos)
		with self.assertRaises(frappe.ValidationError):
			self._registrar(saida, destino=RECEB)

	def test_buscar_outra_transacao_fora_da_janela_mas_na_mesma_carteira(self):
		saida = _transacao(RECEB, -450, self.hoje)
		longe = _transacao(DESTINO, 450, add_days(self.hoje, 20), "Pix atrasado da Tropa")
		_transacao(OUTRA, 450, add_days(self.hoje, 20), "Pix atrasado da Tropa")

		por_texto = self._como(
			GESTOR, fin.buscar_transacoes, self.atividade, "chegada", "atrasado", "Carteira", DESTINO, saida
		)
		por_data = self._como(
			GESTOR,
			fin.buscar_transacoes,
			self.atividade,
			"chegada",
			add_days(self.hoje, 20).strftime("%d/%m/%Y"),
			"Carteira",
			DESTINO,
			saida,
		)
		saidas = self._como(GESTOR, fin.buscar_transacoes, self.atividade, "saida", "450")

		self.assertEqual([c["name"] for c in por_texto["candidatas"]], [longe])
		self.assertEqual([c["name"] for c in por_data["candidatas"]], [longe])
		self.assertEqual([c["name"] for c in saidas["candidatas"]], [saida])


# ------------------------------------------------------------------ registrar e desfazer


class TestRepasse(_Base):
	def test_registrar_marca_as_duas_e_nao_cria_transacao(self):
		saida = _transacao(RECEB, -450, self.hoje)
		chegada = _transacao(DESTINO, 450, self.hoje)
		antes = _total_de_transacoes()

		r = self._registrar(saida, chegada, observacao="Repasse final")

		self.assertTrue(r["ok"])
		self.assertEqual(r["status"], "Vinculado")
		self.assertEqual(_total_de_transacoes(), antes)
		for nome in (saida, chegada):
			self.assertEqual(
				self._marcas(nome),
				{
					"repasse_entre_contas": 1,
					"nome_atividade": "ZZ Acampamento Financeiro",
					"transacao_revisada": 1,
					"repasse_atividade": self.atividade,
				},
			)
		[linha] = self._repasses()
		self.assertEqual((linha.valor, linha.diferenca, linha.vinculado_por), (450, 0, GESTOR))
		self.assertEqual(json.loads(linha.estado_anterior)["saida"]["repasse_entre_contas"], 0)
		self.assertEqual(self._repassado(), 450)

	def test_dois_repasses_parciais_e_finalizar(self):
		"""Critério de aceite: 2 repasses parciais, finalizar, 4 transações marcadas, nenhuma nova."""
		s1, c1 = _transacao(RECEB, -200, self.ontem), _transacao(DESTINO, 200, self.ontem)
		s2, c2 = _transacao(RECEB, -250, self.hoje), _transacao(OUTRA, 250, self.hoje)
		antes = _total_de_transacoes()

		self._registrar(s1, c1)
		self._registrar(s2, c2, destino=OUTRA)
		self._encerrar()
		r = self._como(GESTOR, fin.finalizar, self.atividade, "", 1)

		self.assertTrue(r["ok"])
		self.assertEqual(_total_de_transacoes(), antes)
		marcadas = frappe.get_all(
			"Transacao Extrato Geral",
			filters={"repasse_atividade": self.atividade, "repasse_entre_contas": 1, "transacao_revisada": 1},
			pluck="name",
		)
		self.assertEqual(set(marcadas), {s1, c1, s2, c2})
		dados = frappe.db.get_value(
			"Financeiro da Atividade",
			self.atividade,
			["status", "finalizado_por", "finalizado_em", "total_repassado"],
			as_dict=True,
		)
		self.assertEqual(
			(dados.status, dados.finalizado_por, dados.total_repassado), ("Finalizado", GESTOR, 450)
		)
		self.assertIsNotNone(dados.finalizado_em)

		# Finalizada: nada de repasse, desfazer nem mudar a cobrança.
		outra = _transacao(RECEB, -1, self.hoje)
		with self.assertRaises(frappe.ValidationError):
			self._registrar(outra)
		with self.assertRaises(frappe.ValidationError):
			self._como(GESTOR, fin.desfazer_repasse, self.atividade, self._repasses()[0].name)
		with self.assertRaises(frappe.ValidationError):
			self._como(
				COORDENADORA,
				cob.salvar_cobranca,
				self.atividade,
				_dados(
					{"Beneficiário": 180, "Escotista": 90},
					self.inicio,
					now_datetime() + timedelta(days=9),
					secoes=[SECAO],
				),
				previa=0,
			)

	def test_repasse_maior_que_o_saldo_pede_confirmacao_e_fica_a_vista(self):
		limite = _transacao(RECEB, -451, self.hoje)  # saldo + R$ 1,00: arredondamento, sem pergunta
		self.assertTrue(self._registrar(limite)["ok"])
		self._como(GESTOR, fin.desfazer_repasse, self.atividade, self._repasses()[0].name)

		self._registrar(_transacao(RECEB, -200, self.hoje), _transacao(DESTINO, 200, self.hoje))
		aporte = _transacao(RECEB, -300, self.hoje, "Pix enviado com aporte")
		chegada = _transacao(DESTINO, 300, self.hoje)
		antes = self._marcas(aporte)
		pedido = self._registrar(aporte, chegada)
		self.assertEqual((pedido["ok"], pedido["precisa_confirmar"], pedido["excedente"]), (False, True, 50))
		self.assertIn("R$ 50,00 acima do arrecadado", pedido["mensagem"])
		# Sem a confirmação nada muda: nem o repasse, nem o total, nem a transação.
		self.assertEqual(len(self._repasses()), 1)
		self.assertEqual(self._repassado(), 200)
		self.assertEqual(self._marcas(aporte), antes)

		feito = self._registrar(aporte, chegada, confirmar_excedente=1, observacao="Aporte do caixa da seção")
		self.assertTrue(feito["ok"])
		self.assertEqual(feito["excedente"], 50)
		self.assertIn("R$ 50,00 a mais que o arrecadado", feito["mensagem"])
		self.assertEqual(self._repassado(), 500)

		aba = self._como(GESTOR, fin.abrir_financeiro, self.atividade)
		self.assertEqual((aba["fechamento"]["saldo"], aba["fechamento"]["excedente"]), (-50, 50))
		self.assertIn(
			{"texto": "Repassado R$ 50,00 a mais que o arrecadado", "bloqueia": False}, aba["pendencias"]
		)
		lista = self._como(GESTOR, fin.listar_atividades_financeiro, "recebendo")
		[linha] = [a for a in lista["atividades"]["recebendo"] if a["name"] == self.atividade]
		self.assertEqual((linha["saldo_texto"], linha["excedente"]), ("R$ 50,00 a mais", 50))
		self.assertGreaterEqual(lista["cartoes"]["acima_do_arrecadado"], 1)

		# Acima do arrecadado não pede justificativa para finalizar (não sobrou saldo).
		self._encerrar()
		self.assertTrue(self._como(GESTOR, fin.finalizar, self.atividade, "", 1)["ok"])

	def test_mesma_transacao_em_dois_repasses(self):
		saida = _transacao(RECEB, -200, self.hoje)
		outra_saida = _transacao(RECEB, -100, self.hoje)
		chegada = _transacao(DESTINO, 200, self.hoje)
		self._registrar(saida, chegada)

		with self.assertRaises(frappe.ValidationError) as erro:
			self._registrar(saida)
		self.assertIn("já está em outro repasse", str(erro.exception))
		with self.assertRaises(frappe.ValidationError):
			self._registrar(outra_saida, chegada, confirmar_diferenca=1)
		with self.assertRaises(frappe.ValidationError):
			self._registrar(saida, saida)
		self.assertEqual(len(self._repasses()), 1)
		self.assertEqual(self._repassado(), 200)

	def test_saida_e_chegada_com_sinal_ou_lugar_errado(self):
		credito_no_receb = _transacao(RECEB, 300, self.hoje)
		saida = _transacao(RECEB, -300, self.hoje)
		debito_no_destino = _transacao(DESTINO, -300, self.hoje)
		cobip = _transacao(DESTINO, 300, self.hoje, nome=f"COBIP-ZZFIN-{frappe.generate_hash(length=6)}")
		em_outra = _transacao(OUTRA, 300, self.hoje)
		for args in (
			(credito_no_receb, None),
			(saida, debito_no_destino),
			(saida, cobip),
			(saida, em_outra),
		):
			with self.assertRaises(frappe.ValidationError):
				self._registrar(*args)
		self.assertEqual(self._repasses(), [])

	def test_diferenca_de_tarifa_pede_confirmacao(self):
		saida = _transacao(RECEB, -450, self.hoje)
		chegada = _transacao(DESTINO, 448, self.hoje)

		r = self._registrar(saida, chegada)

		self.assertFalse(r["ok"])
		self.assertTrue(r["precisa_confirmar"])
		self.assertEqual(r["diferenca"], -2)
		self.assertEqual(self._repasses(), [])
		self.assertEqual(self._marcas(saida).repasse_entre_contas, 0)

		r = self._registrar(saida, chegada, confirmar_diferenca=1)

		self.assertTrue(r["ok"])
		[linha] = self._repasses()
		self.assertEqual((linha.valor, linha.diferenca), (450, -2))

	def test_desfazer_restaura_o_estado_anterior(self):
		saida = _transacao(
			RECEB, -450, self.hoje, nome_atividade="Anotação antiga", categoria="Transferência entre Contas"
		)
		chegada = _transacao(DESTINO, 450, self.hoje)
		antes = {n: self._marcas(n) for n in (saida, chegada)}
		self.assertEqual(antes[saida].repasse_entre_contas, 1)  # pela categoria
		self._registrar(saida, chegada)
		[linha] = self._repasses()

		r = self._como(GESTOR, fin.desfazer_repasse, self.atividade, linha.name)

		self.assertTrue(r["ok"])
		self.assertEqual({n: self._marcas(n) for n in (saida, chegada)}, antes)
		self.assertEqual(self._repasses(), [])
		self.assertEqual(self._repassado(), 0)
		# Soltas, voltam a ser candidatas.
		sugestao = self._como(GESTOR, fin.sugerir_saidas, self.atividade)
		self.assertEqual(sugestao["pre_selecionada"], saida)

	def test_recategorizar_no_extrato_mantem_a_marca_de_repasse(self):
		saida = _transacao(RECEB, -450, self.hoje)
		self._registrar(saida)
		doc = frappe.get_doc("Transacao Extrato Geral", saida)
		doc.categoria = None
		doc.descricao_reduzida = "Repasse"
		doc.save(ignore_permissions=True)
		self.assertEqual(self._marcas(saida).repasse_entre_contas, 1)

	def test_configuracao_da_coordenacao_nao_apaga_repasse(self):
		saida = _transacao(RECEB, -200, self.hoje)
		self._registrar(saida)

		self._como(
			COORDENADORA,
			cob.salvar_cobranca,
			self.atividade,
			_dados(
				{"Beneficiário": 180, "Escotista": 90},
				self.inicio,
				now_datetime() + timedelta(days=9),
				secoes=[SECAO],
			),
			previa=0,
		)

		self.assertEqual(len(self._repasses()), 1)
		self.assertEqual(self._repassado(), 200)

	def test_desk_nao_edita_a_tabela_de_repasses(self):
		self._registrar(_transacao(RECEB, -200, self.hoje))
		doc = frappe.get_doc("Financeiro da Atividade", self.atividade)
		doc.set("repasses", [])
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)
		doc = frappe.get_doc("Financeiro da Atividade", self.atividade)
		doc.repasses[0].valor = 1
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)
		# Sem mexer nos repasses, salvar pelo Desk continua possível.
		doc = frappe.get_doc("Financeiro da Atividade", self.atividade)
		doc.enviar_mensagens = 0
		doc.save(ignore_permissions=True)

	def test_so_repassa_depois_que_o_pagamento_abre(self):
		frappe.db.set_value("Financeiro da Atividade", self.atividade, "status", "Agendado")
		with self.assertRaises(frappe.ValidationError):
			self._registrar(_transacao(RECEB, -100, self.hoje))


# ------------------------------------------------------------------ "Aguardando chegada" e o job


class TestChegadaPendente(_Base):
	def test_so_a_saida_e_o_job_vincula_com_candidata_unica(self):
		saida = _transacao(RECEB, -450, self.hoje)
		r = self._registrar(saida)
		self.assertEqual(r["status"], "Aguardando chegada")
		self.assertEqual(self._repassado(), 450)

		self.assertEqual(fin.vincular_chegadas_pendentes(), 0)  # nada importado ainda

		chegada = _transacao(DESTINO, 450, add_days(self.hoje, 1), "Pix recebido")
		antes = _total_de_transacoes()
		self.assertEqual(fin.vincular_chegadas_pendentes(), 1)

		[linha] = self._repasses()
		self.assertEqual(
			(linha.status, linha.transacao_chegada, linha.vinculado_por), ("Vinculado", chegada, "Sistema")
		)
		self.assertEqual(self._marcas(chegada).repasse_atividade, self.atividade)
		self.assertIn("chegada", json.loads(linha.estado_anterior))
		modificado = frappe.db.get_value("Transacao Extrato Geral", chegada, "modified")

		# Rodar de novo não muda nada.
		self.assertEqual(fin.vincular_chegadas_pendentes(), 0)
		self.assertEqual(frappe.db.get_value("Transacao Extrato Geral", chegada, "modified"), modificado)
		self.assertEqual(_total_de_transacoes(), antes)

	def test_job_nao_vincula_com_duas_candidatas(self):
		self._registrar(_transacao(RECEB, -450, self.hoje))
		_transacao(DESTINO, 450, self.hoje)
		_transacao(DESTINO, 450, add_days(self.hoje, 1))
		_transacao(DESTINO, 449.5, self.hoje)  # perto, mas não igual: não conta

		self.assertEqual(fin.vincular_chegadas_pendentes(), 0)
		self.assertEqual(self._repasses()[0].status, "Aguardando chegada")

	def test_job_nao_vincula_candidata_disputada_por_dois_pendentes(self):
		self._registrar(_transacao(RECEB, -200, self.hoje))
		self._registrar(_transacao(RECEB, -200, self.hoje))
		_transacao(DESTINO, 200, self.hoje)

		self.assertEqual(fin.vincular_chegadas_pendentes(), 0)
		self.assertEqual({r.status for r in self._repasses()}, {"Aguardando chegada"})

	def test_vincular_chegada_a_mao(self):
		self._registrar(_transacao(RECEB, -450, self.hoje))
		[linha] = self._repasses()
		chegada = _transacao(DESTINO, 448, self.hoje)

		r = self._como(GESTOR, fin.vincular_chegada, self.atividade, linha.name, chegada)
		self.assertTrue(r["precisa_confirmar"])
		r = self._como(GESTOR, fin.vincular_chegada, self.atividade, linha.name, chegada, 1)

		self.assertTrue(r["ok"])
		[linha] = self._repasses()
		self.assertEqual((linha.status, linha.vinculado_por, linha.diferenca), ("Vinculado", GESTOR, -2))

	def test_finalizar_recusado_com_aguardando_chegada_e_fora_do_status(self):
		self._registrar(_transacao(RECEB, -450, self.hoje))

		with self.assertRaises(frappe.ValidationError) as erro:
			self._como(GESTOR, fin.finalizar, self.atividade, "", 1)
		self.assertIn("encerramento", str(erro.exception))

		self._encerrar()
		with self.assertRaises(frappe.ValidationError) as erro:
			self._como(GESTOR, fin.finalizar, self.atividade, "", 1)
		self.assertIn("aguardando", str(erro.exception))
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "status"), "Encerrado"
		)

		# Desfeito o pendente, sobra saldo: exige justificativa e a conferência.
		self._como(GESTOR, fin.desfazer_repasse, self.atividade, self._repasses()[0].name)
		with self.assertRaises(frappe.ValidationError):
			self._como(GESTOR, fin.finalizar, self.atividade, "", 1)
		with self.assertRaises(frappe.ValidationError):
			self._como(GESTOR, fin.finalizar, self.atividade, "Fica no caixa para a próxima saída", 0)
		self._como(GESTOR, fin.finalizar, self.atividade, "Fica no caixa para a próxima saída", 1)
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "justificativa_finalizacao"),
			"Fica no caixa para a próxima saída",
		)


# ------------------------------------------------------------------ permissões e lista


class TestPermissoesELista(_Base):
	def test_pagina_da_lista_renderiza_as_tres_abas_com_a_atividade(self):
		"""A lista nasce pronta no HTML: abas com contagem e a linha que leva à atividade."""
		from frappe.website.serve import get_response_content

		frappe.set_user(VISUALIZADOR)
		try:
			frappe.local.form_dict = frappe._dict(aba="recebendo")
			conteudo = get_response_content("/financeiro/atividades")
		finally:
			frappe.set_user("Administrator")
		for chave in ("recebendo", "a_finalizar", "finalizadas"):
			self.assertIn(f'data-fatv-aba="{chave}"', conteudo)
		self.assertIn("ZZ Acampamento Financeiro", conteudo)
		self.assertIn(f"/calendario/atividades/{self.atividade}?aba=pagamentos&amp;de=financeiro", conteudo)

	def test_visualizador_so_le(self):
		saida = _transacao(RECEB, -200, self.hoje)
		self._registrar(saida)
		self._encerrar()
		[linha] = self._repasses()

		aba = self._como(VISUALIZADOR, fin.abrir_financeiro, self.atividade)
		self.assertEqual(
			(aba["pode_registrar"], aba["pode_desfazer"], aba["pode_finalizar"]), (False, False, False)
		)
		self.assertEqual(aba["destinos"], [])
		self.assertEqual(len(aba["repasses"]), 1)
		lista = self._como(VISUALIZADOR, fin.listar_atividades_financeiro, "a_finalizar")
		self.assertIn(self.atividade, [a["name"] for a in lista["atividades"]["a_finalizar"]])

		chamadas = (
			(fin.sugerir_saidas, (self.atividade,)),
			(fin.sugerir_chegadas, (self.atividade, saida, "Carteira", DESTINO)),
			(fin.buscar_transacoes, (self.atividade, "saida", "200")),
			(fin.registrar_repasse, (self.atividade, "Carteira", DESTINO, _transacao(RECEB, -10, self.hoje))),
			(fin.vincular_chegada, (self.atividade, linha.name, _transacao(DESTINO, 200, self.hoje))),
			(fin.desfazer_repasse, (self.atividade, linha.name)),
			(fin.finalizar, (self.atividade, "Justificativa longa o bastante", 1)),
		)
		for funcao, args in chamadas:
			with self.subTest(funcao=funcao.__name__), self.assertRaises(frappe.PermissionError):
				self._como(VISUALIZADOR, funcao, *args)
		self.assertEqual(len(self._repasses()), 1)

	def test_coordenacao_nao_ve_os_controles_do_financeiro(self):
		saida = _transacao(RECEB, -200, self.hoje)
		for funcao, args in (
			(fin.abrir_financeiro, (self.atividade,)),
			(fin.sugerir_saidas, (self.atividade,)),
			(fin.registrar_repasse, (self.atividade, "Carteira", DESTINO, saida)),
		):
			with self.subTest(funcao=funcao.__name__), self.assertRaises(frappe.PermissionError):
				self._como(COORDENADORA, funcao, *args)
		with self.assertRaises(frappe.PermissionError):
			self._como(COORDENADORA, fin.listar_atividades_financeiro)
		with self.assertRaises(frappe.PermissionError):
			self._como(SEM_PAPEL, fin.listar_atividades_financeiro)

		contexto = self._como(COORDENADORA, pagina.contexto_da_atividade, self.atividade, "pagamentos")
		self.assertFalse(contexto["eh_financeiro"])
		self.assertFalse(contexto["eh_gestor_financeiro"])
		contexto = self._como(GESTOR, pagina.contexto_da_atividade, self.atividade, "pagamentos")
		self.assertTrue(contexto["eh_financeiro"])
		self.assertTrue(contexto["eh_gestor_financeiro"])
		contexto = self._como(VISUALIZADOR, pagina.contexto_da_atividade, self.atividade, "pagamentos")
		self.assertTrue(contexto["eh_financeiro"])
		self.assertFalse(contexto["eh_gestor_financeiro"])

	def test_lista_bate_com_a_soma_dos_participantes_pagos(self):
		self._registrar(_transacao(RECEB, -200, self.hoje))
		soma = frappe.db.sql(
			"""SELECT SUM(valor_final) FROM `tabParticipante da Atividade`
			WHERE atividade = %s AND status_pagamento = 'Pago'""",
			self.atividade,
		)[0][0]

		lista = self._como(GESTOR, fin.listar_atividades_financeiro)
		[linha] = [a for a in lista["atividades"]["recebendo"] if a["name"] == self.atividade]

		self.assertEqual(linha["arrecadado"], soma)
		self.assertEqual(linha["arrecadado"], self.ARRECADADO)
		self.assertEqual((linha["repassado"], linha["saldo"]), (200, 250))
		self.assertEqual((linha["pagos"], linha["cobraveis"], linha["aguardando"]), (3, 3, 1))
		self.assertEqual(
			linha["url"], f"/calendario/atividades/{self.atividade}?aba=pagamentos&de=financeiro"
		)
		aba = self._como(GESTOR, fin.abrir_financeiro, self.atividade)
		self.assertEqual(
			(aba["fechamento"]["arrecadado"], aba["fechamento"]["repassado"], aba["fechamento"]["saldo"]),
			(self.ARRECADADO, 200, 250),
		)

		self._encerrar()
		lista = self._como(GESTOR, fin.listar_atividades_financeiro, "a_finalizar")
		self.assertEqual(lista["aba"], "a_finalizar")
		self.assertIn(self.atividade, [a["name"] for a in lista["atividades"]["a_finalizar"]])
		self.assertNotIn(self.atividade, [a["name"] for a in lista["atividades"]["recebendo"]])

	def test_lista_em_consulta_agregada_sem_consulta_por_atividade(self):
		def contar():
			with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
				self._como(GESTOR, fin.listar_atividades_financeiro)
			return sql.call_count

		contar()  # aquece papéis e metadados
		uma = contar()
		frappe.set_user(COORDENADORA)
		for i in range(3):
			outra = _atividade(
				f"ZZ Outra Financeiro {i}",
				secoes=[{"secao": SECAO}],
				coordenadores=[{"associado": self.coordenadora}],
				tem_cobranca=1,
			)
			participantes.gerar_participantes(outra, previa=0)
			frappe.db.set_value("Financeiro da Atividade", outra, "status", "Recebendo")
		frappe.set_user("Administrator")

		self.assertEqual(contar(), uma)


# ------------------------------------------------------------------ corrida


def _em_outra_conexao(site, sites_path, barreira, usuario, alvo, saida, erros):
	frappe.init(site=site, sites_path=sites_path)
	frappe.connect()
	try:
		frappe.set_user(usuario)
		barreira.wait(timeout=10)
		saida.append(alvo())
		frappe.db.commit()  # nosemgrep
	except Exception as erro:
		erros.append(type(erro).__name__)
		frappe.db.rollback()
	finally:
		frappe.destroy()


class TestRepasseSemCorrida(FrappeTestCase):
	"""Dois financeiros registrando ao mesmo tempo, cada um na sua conexão, com commit.

	Tudo o que é criado aqui (prefixo ZZ e ids ``ZZFIN-``) é apagado no fim.
	"""

	def setUp(self):
		self.patchers = [
			patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"),
			patch("frappe.enqueue"),
			patch.object(fin, "_configuracoes", return_value={"carteira_recebimento": RECEB}),
		]
		for p in self.patchers:
			p.start()
		frappe.set_user("Administrator")
		_usuario(GESTOR, ("Gestor Financeiro",))
		_usuario(GESTOR_2, ("Gestor Financeiro",))
		self.criadas = {"Instituicao Financeira": [], "Carteira": []}
		for nome in (INST_RECEB, INST_DESTINO):
			if not frappe.db.exists("Instituicao Financeira", nome):
				self.criadas["Instituicao Financeira"].append(nome)
		for nome in (RECEB, DESTINO, OUTRA):
			if not frappe.db.exists("Carteira", nome):
				self.criadas["Carteira"].append(nome)
		_destinos_de_teste()
		self.jovem = _associado("ZZ Corrida Repasse", "Beneficiário", "2014-01-01", secao=f"{SECAO} Corrida")
		self.atividade = _atividade(
			"ZZ Corrida Repasse", secoes=[{"secao": f"{SECAO} Corrida"}], tem_cobranca=1
		)
		participantes.gerar_participantes(self.atividade, previa=0)
		agora = now_datetime()
		cob.salvar_cobranca(
			self.atividade,
			_dados(
				{"Beneficiário": 400},
				agora - timedelta(days=3),
				agora + timedelta(days=5),
				secoes=[f"{SECAO} Corrida"],
			),
			previa=0,
			agendar=1,
		)
		self.participante = frappe.db.get_value("Participante da Atividade", {"atividade": self.atividade})
		frappe.db.set_value("Participante da Atividade", self.participante, "status_pagamento", "Pago")
		cob.gravar_totais(self.atividade)
		hoje = getdate()
		self.saida = _transacao(RECEB, -300, hoje)
		self.saida_2 = _transacao(RECEB, -100, hoje)
		self.chegadas = [_transacao(DESTINO, 300, hoje), _transacao(OUTRA, 300, hoje)]
		frappe.db.commit()  # nosemgrep

	def tearDown(self):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		frappe.db.delete("Transacao Extrato Geral", {"name": ["like", "ZZFIN-%"]})
		_apagar_cru("Financeiro da Atividade", self.atividade)
		_apagar_cru("Participante da Atividade", self.participante)
		_apagar_cru("Calendario", self.atividade)
		_apagar_cru("Associado", self.jovem)
		for doctype, nomes in self.criadas.items():
			for nome in nomes:
				_apagar_cru(doctype, nome)
		frappe.db.commit()  # nosemgrep
		for p in self.patchers:
			p.stop()

	def _em_paralelo(self, tarefas):
		barreira = threading.Barrier(len(tarefas))
		saida, erros = [], []
		threads = [
			threading.Thread(
				target=_em_outra_conexao,
				args=(frappe.local.site, frappe.local.sites_path, barreira, usuario, alvo, saida, erros),
			)
			for usuario, alvo in tarefas
		]
		for t in threads:
			t.start()
		for t in threads:
			t.join(timeout=60)
		return saida, erros

	def test_mesma_saida_ao_mesmo_tempo_entra_em_um_repasse_so(self):
		atividade, saida = self.atividade, self.saida

		def registrar(chegada, destino):
			return lambda: fin.registrar_repasse(atividade, "Carteira", destino, saida, chegada)

		resultados, erros = self._em_paralelo(
			[(GESTOR, registrar(self.chegadas[0], DESTINO)), (GESTOR_2, registrar(self.chegadas[1], OUTRA))]
		)

		self.assertEqual(len(resultados), 1, (resultados, erros))
		self.assertEqual(erros, ["ValidationError"])
		frappe.db.rollback()
		self.assertEqual(
			frappe.db.count("Repasse da Atividade", {"parent": atividade, "transacao_saida": saida}), 1
		)
		self.assertEqual(frappe.db.get_value("Financeiro da Atividade", atividade, "total_repassado"), 300)

	def test_duas_saidas_que_juntas_passam_do_saldo_pedem_confirmacao_a_uma(self):
		"""Arrecadado R$ 400: cada saída de R$ 300 cabe sozinha, as duas juntas não. Com a linha
		travada, a segunda enxerga a primeira e pede confirmação em vez de passar calada."""
		atividade = self.atividade
		outra = _transacao(RECEB, -300, getdate())
		frappe.db.commit()  # nosemgrep

		def registrar(saida):
			return lambda: fin.registrar_repasse(atividade, "Carteira", DESTINO, saida)

		resultados, erros = self._em_paralelo([(GESTOR, registrar(self.saida)), (GESTOR_2, registrar(outra))])

		self.assertEqual(erros, [])
		self.assertEqual(sorted(r["ok"] for r in resultados), [False, True])
		[pedido] = [r for r in resultados if not r["ok"]]
		self.assertEqual((pedido["precisa_confirmar"], pedido["excedente"]), (True, 200))
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value("Financeiro da Atividade", atividade, "total_repassado"), 300)
		self.assertEqual(frappe.db.count("Repasse da Atividade", {"parent": atividade}), 1)

	def test_duas_saidas_ao_mesmo_tempo_somam_as_duas(self):
		atividade = self.atividade

		def registrar(saida):
			return lambda: fin.registrar_repasse(atividade, "Carteira", DESTINO, saida)

		resultados, erros = self._em_paralelo(
			[(GESTOR, registrar(self.saida)), (GESTOR_2, registrar(self.saida_2))]
		)

		self.assertEqual(erros, [])
		self.assertEqual(len(resultados), 2)
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value("Financeiro da Atividade", atividade, "total_repassado"), 400)
		self.assertEqual(frappe.db.count("Repasse da Atividade", {"parent": atividade}), 2)
