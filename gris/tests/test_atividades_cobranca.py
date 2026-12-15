# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Cobrança da atividade (fase 6): regras puras, configuração, link, webhook e crédito.

A InfinitePay nunca é chamada: ``requests.post`` é trocado por um falso que atende o checkout
e o ``payment_check`` e recusa qualquer outro endereço. ``frappe.enqueue`` também é trocado
(nada de WhatsApp nem e-mail) e ``frappe.db.commit`` vira no-op, menos na classe de corrida,
que usa conexões próprias, commit de verdade e apaga tudo no fim.
"""

import json
import random
import threading
import time
from datetime import timedelta
from typing import ClassVar
from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, flt, now_datetime

from gris.api.atividades import cobranca as cob
from gris.api.atividades import pagina, participantes
from gris.api.calendario import atividades as atividades_cal
from gris.api.financeiro.infinitepay_checkout import (
	INFINITEPAY_PAYMENT_CHECK_URL,
	webhook_infinitepay,
)
from gris.financeiro.doctype.cobranca_infinitepay.cobranca_infinitepay import INFINITEPAY_CHECKOUT_URL

DOMINIO = "example.com"
COORDENADORA = f"zz-cob-coordenadora@{DOMINIO}"
SEM_PAPEL = f"zz-cob-sem-papel@{DOMINIO}"
FINANCEIRO = f"zz-cob-financeiro@{DOMINIO}"
RESPONSAVEL_USER = f"zz-cob-responsavel@{DOMINIO}"
CHEFE_USER = f"zz-cob-chefe@{DOMINIO}"
SECAO = "ZZ Tropa Cobranca"
SECAO_2 = "ZZ Alcateia Cobranca"
HANDLE = "zz-handle-teste"


# ------------------------------------------------------------------ InfinitePay falsa


class InfinitePayFalsa:
	"""Atende o checkout (devolve um link) e o payment_check (pago, com o valor dos itens)."""

	def __init__(self, atraso: float = 0.0):
		self.atraso = atraso
		self.checkouts: list[dict] = []
		self.verificacoes: list[dict] = []

	def __call__(self, url, json=None, **kwargs):
		if self.atraso:
			time.sleep(self.atraso)
		resposta = MagicMock()
		resposta.raise_for_status.return_value = None
		if url == INFINITEPAY_CHECKOUT_URL:
			self.checkouts.append(json)
			resposta.json.return_value = {"checkout_url": f"https://checkout.example.com/{json['order_nsu']}"}
			return resposta
		if url == INFINITEPAY_PAYMENT_CHECK_URL:
			self.verificacoes.append(json)
			centavos = sum(
				int(i[0]) * round(flt(i[1]) * 100)
				for i in frappe.db.sql(
					"SELECT quantidade, preco FROM `tabItem Cobranca Infinitepay` WHERE parent = %s",
					(json["order_nsu"],),
				)
			)
			resposta.json.return_value = {
				"success": True,
				"paid": True,
				"amount": centavos,
				"paid_amount": centavos,
				"installments": 1,
				"capture_method": "pix",
			}
			return resposta
		raise AssertionError(f"chamada HTTP inesperada no teste: {url}")


def _handle_falso(original):
	def _get_single_value(doctype, fieldname, *args, **kwargs):
		if doctype == "Configuracao infinitepay" and fieldname == "handle":
			return HANDLE
		return original(doctype, fieldname, *args, **kwargs)

	return _get_single_value


class _RequisicaoFalsa:
	host = "dev.gris"
	method = "POST"

	def __init__(self, payload: dict):
		self.payload = payload

	def get_data(self, *, as_text: bool = False):
		return json.dumps(self.payload)


def _webhook(order_nsu: str, transaction_nsu: str = "tx-1") -> dict:
	"""Chama o webhook como a InfinitePay chamaria, e devolve a request ao normal."""
	anterior = getattr(frappe.local, "request", None)
	frappe.local.request = _RequisicaoFalsa(
		{
			"order_nsu": order_nsu,
			"invoice_slug": "slug-teste",
			"transaction_nsu": transaction_nsu,
			"receipt_url": "https://example.com/recibo",
		}
	)
	try:
		return webhook_infinitepay()
	finally:
		frappe.local.request = anterior


# ------------------------------------------------------------------ fixtures


def _usuario(email: str, papeis: tuple[str, ...] = ()) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "ZZ Teste", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.set("roles", [])
	for papel in papeis:
		user.append("roles", {"role": papel})
	user.save(ignore_permissions=True)
	return email


def _cpf() -> str:
	base = [random.randint(0, 9) for _ in range(9)]
	for _ in range(2):
		soma = sum(d * p for d, p in zip(base, range(len(base) + 1, 1, -1), strict=False))
		resto = (soma * 10) % 11
		base.append(0 if resto == 10 else resto)
	return "".join(map(str, base))


def _associado(nome, categoria, nascimento, secao=SECAO, usuario=None) -> str:
	nome_doc = (
		frappe.get_doc(
			{
				"doctype": "Associado",
				"nome_completo": nome,
				"cpf": frappe.generate_hash(length=32),
				"data_de_nascimento": nascimento,
				"categoria": categoria,
				"secao": secao,
				"email": f"{frappe.generate_hash(length=8)}@{DOMINIO}",
				"telefone": "11999990000",
				"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	if usuario:
		frappe.db.set_value("Associado", nome_doc, "id_escoteiros", usuario, update_modified=False)
	return nome_doc


def _responsavel(nome, jovens, usuario=None) -> str:
	doc = frappe.get_doc({"doctype": "Responsavel", "nome_completo": nome, "cpf": _cpf()}).insert(
		ignore_permissions=True
	)
	frappe.db.set_value(
		"Responsavel",
		doc.name,
		{"email": usuario or f"{frappe.generate_hash(length=8)}@{DOMINIO}", "celular": "11988887777"},
	)
	for jovem in jovens:
		frappe.get_doc(
			{
				"doctype": "Responsavel Vinculo",
				"responsavel": doc.name,
				"beneficiario_associado": jovem,
				"primeiro_responsavel": 1,
			}
		).insert(ignore_permissions=True)
	return doc.name


def _atividade(nome, **campos) -> str:
	return (
		frappe.get_doc(
			{
				"doctype": "Calendario",
				"atividade": nome,
				"inicio": "2027-03-13 08:00:00",
				"termino": "2027-03-14 18:00:00",
				"tem_participantes": 1,
				**campos,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _dados(valores: dict, inicio, limite, **extras) -> dict:
	return {
		"categorias": [{"nome": n, "valor": v} for n, v in valores.items()],
		"inicio_pagamento": str(inicio)[:16] if inicio else "",
		"limite_vendas": str(limite)[:16] if limite else "",
		**{campo: extras.pop(campo, 1) for campo in ("msg_abertura", "msg_inclusao", "msg_encerramento")},
	}


# ------------------------------------------------------------------ regras puras


class TestValoresEStatus(TestCase):
	def test_valor_final_integral_isento_reduzido(self):
		self.assertEqual(cob.valor_final(180, "Integral", 0), 180)
		self.assertEqual(cob.valor_final(180, None, 0), 180)
		self.assertEqual(cob.valor_final(180, "Isento", 180), 0)
		self.assertEqual(cob.valor_final(180, "Reduzido", 90), 90)
		# Preço da categoria caiu abaixo do reduzido: vale o menor.
		self.assertEqual(cob.valor_final(80, "Reduzido", 90), 80)

	def test_validar_ajuste(self):
		self.assertEqual(cob.validar_ajuste("Integral", 180, None, ""), 180)
		self.assertEqual(cob.validar_ajuste("Isento", 180, None, "Família pediu"), 0)
		self.assertEqual(cob.validar_ajuste("Reduzido", 180, "90", "Dois irmãos"), 90)
		for ajuste, valor, justificativa in (
			("Isento", None, ""),
			("Reduzido", 0, "x"),
			("Reduzido", 180, "x"),
			("Reduzido", 200, "x"),
			("Desconto", 10, "x"),
		):
			with self.subTest(ajuste=ajuste, valor=valor), self.assertRaises(frappe.ValidationError):
				cob.validar_ajuste(ajuste, 180, valor, justificativa)

	def test_status_do_participante(self):
		casos = [
			({"status_pagamento": "Pago", "removido": 1}, "Encerrado", 0, "Pago"),
			({"removido": 1, "valor_final": 10}, "Recebendo", 1, "Cancelado"),
			({"valor_final": 10}, "Recebendo", 0, "Não liberado"),
			({"ajuste": "Isento", "valor_final": 0}, "Rascunho", 1, "Isento"),
			({"valor_final": 0}, "Rascunho", 1, "Não liberado"),
			({"valor_final": 0}, "Agendado", 1, "Isento"),
			({"valor_final": 10}, "Agendado", 1, "Não liberado"),
			({"valor_final": 10}, "Recebendo", 1, "Aguardando"),
			({"valor_final": 10}, "Encerrado", 1, "Cancelado"),
		]
		for p, status, cobrar, esperado in casos:
			with self.subTest(p=p, status=status):
				self.assertEqual(cob.status_do_participante(p, status, cobrar), esperado)

	def test_status_pelo_relogio(self):
		inicio, limite = "2027-02-05 08:00", "2027-03-05 23:59"
		self.assertEqual(cob.status_pelo_relogio("Agendado", inicio, limite, "2027-02-01 00:00"), "Agendado")
		self.assertEqual(cob.status_pelo_relogio("Agendado", inicio, limite, "2027-02-05 08:00"), "Recebendo")
		self.assertEqual(
			cob.status_pelo_relogio("Recebendo", inicio, limite, "2027-03-05 23:59"), "Encerrado"
		)
		# Prazo estendido reabre.
		self.assertEqual(
			cob.status_pelo_relogio("Encerrado", inicio, limite, "2027-03-01 00:00"), "Recebendo"
		)
		self.assertEqual(cob.status_pelo_relogio("Rascunho", inicio, limite, "2027-03-01 00:00"), "Rascunho")
		self.assertEqual(
			cob.status_pelo_relogio("Finalizado", inicio, limite, "2027-02-01 00:00"), "Finalizado"
		)

	def test_resumo_conta_pagos_isentos_e_desconto(self):
		linhas = [
			{
				"categoria": "Beneficiário",
				"valor_categoria": 180,
				"valor_final": 180,
				"status_pagamento": "Pago",
			},
			{
				"categoria": "Beneficiário",
				"valor_categoria": 180,
				"valor_final": 180,
				"status_pagamento": "Aguardando",
			},
			{
				"categoria": "Beneficiário",
				"valor_categoria": 180,
				"valor_final": 90,
				"ajuste": "Reduzido",
				"status_pagamento": "Aguardando",
			},
			{
				"categoria": "Escotista",
				"valor_categoria": 90,
				"valor_final": 0,
				"ajuste": "Isento",
				"status_pagamento": "Isento",
			},
			{
				"categoria": "Beneficiário",
				"valor_categoria": 180,
				"valor_final": 180,
				"removido": 1,
				"status_pagamento": "Cancelado",
			},
		]
		r = cob.resumo_financeiro(linhas)
		self.assertEqual((r["previsto"], r["arrecadado"], r["pendente"]), (450, 180, 270))
		self.assertEqual(
			(r["pessoas"], r["pagos"], r["aguardando"], r["isentos"], r["reduzidos"]), (4, 1, 2, 1, 1)
		)
		self.assertEqual(r["desconto"], 180)

	def test_linha_do_tempo_marca_o_passo_atual(self):
		passos = cob.linha_do_tempo("Recebendo", "2027-02-05 08:00", "2027-03-05 23:59")
		self.assertEqual([p["estado"] for p in passos], ["feito", "feito", "agora", "depois", "depois"])
		self.assertEqual(passos[1]["texto"], "abre 05/02 às 8h")
		self.assertEqual(passos[2]["texto"], "até 05/03 às 23h59")


class TestRegrasDeCheckout(TestCase):
	def test_retorno_so_para_paginas_do_gris(self):
		padrao = "/calendario/atividades/ATV-1"
		self.assertEqual(
			cob.caminho_de_retorno("/responsavel/atividades?aba=x", "P1", padrao),
			"/responsavel/atividades?aba=x&pago=P1",
		)
		for origem in (
			"https://malicioso.example.com/responsavel/atividades",
			"//malicioso.example.com/responsavel/atividades",
			"javascript:alert(1)",
			"/app/financeiro",
			"/responsavel\\..\\x",
			None,
		):
			with self.subTest(origem=origem):
				self.assertEqual(cob.caminho_de_retorno(origem, "P1", padrao), f"{padrao}?pago=P1")
		# Um ?pago= vindo de fora não se repete.
		self.assertEqual(
			cob.caminho_de_retorno("/meu_painel/atividades?pago=X", "P1", padrao),
			"/meu_painel/atividades?pago=P1",
		)

	def test_descricao_do_produto(self):
		self.assertEqual(
			cob.descricao_do_produto("Acampamento  de Verão", "Ana  Exemplo"),
			"Acampamento de Verão - Ana Exemplo",
		)
		self.assertLessEqual(len(cob.descricao_do_produto("A" * 200, "B")), 120)

	def test_order_nsu_unico_no_mesmo_segundo(self):
		with patch.object(cob, "now_datetime", return_value=now_datetime()):
			nomes = {cob.novo_order_nsu("PART-1") for _ in range(50)}
		self.assertEqual(len(nomes), 50)
		self.assertTrue(all(n.startswith("AT-PART-1-") for n in nomes))


class TestDestinatarios(TestCase):
	VINCULOS: ClassVar[dict] = {
		"j1": [{"responsavel": "r-mae", "primeiro_responsavel": 1}],
		"j2": [{"responsavel": "r-mae", "primeiro_responsavel": 1}],
		"j3": [
			{"responsavel": "r-tio", "primeiro_responsavel": 0},
			{"responsavel": "r-pai", "primeiro_responsavel": 1, "é_guardiao_legal": 1},
		],
	}

	def _p(self, pessoa, adulto=0, tipo="Associado", valor=180):
		return {
			"tipo_pessoa": tipo,
			"pessoa": pessoa,
			"adulto": adulto,
			"valor_final": valor,
			"status_pagamento": "Aguardando",
		}

	def test_jovem_vai_para_o_responsavel_e_adulto_para_ele_mesmo(self):
		self.assertEqual(
			cob.destinatario_do_participante(self._p("j3"), self.VINCULOS), ("Responsavel", "r-pai")
		)
		self.assertEqual(
			cob.destinatario_do_participante(self._p("e1", 1), self.VINCULOS), ("Associado", "e1")
		)
		self.assertEqual(cob.destinatario_do_participante(self._p("j9"), self.VINCULOS), ("Associado", "j9"))

	def test_jovem_em_atividade_para_adultos_continua_com_o_responsavel(self):
		# Regra do Gris: quem paga é decidido pela categoria da pessoa (Beneficiário = jovem),
		# não pelo público da atividade.
		self.assertEqual(
			cob.destinatario_do_participante(self._p("j1"), self.VINCULOS), ("Responsavel", "r-mae")
		)
		self.assertEqual(
			cob.destinatario_do_participante(self._p("r-mae", tipo="Responsavel"), self.VINCULOS),
			("Responsavel", "r-mae"),
		)

	def test_irmaos_numa_mensagem_e_isentos_fora(self):
		linhas = [self._p("j1"), self._p("j2"), self._p("j3"), self._p("e1", 1), self._p("e2", 1, valor=0)]
		self.assertEqual(
			cob.contar_destinatarios(linhas, self.VINCULOS), {"total": 3, "familias": 2, "adultos": 1}
		)


class TestNormalizarConfiguracao(TestCase):
	def test_recusa_configuracao_invalida(self):
		casos = [
			{"categorias": [{"nome": "", "valor": 1}]},
			{"categorias": [{"nome": "A", "valor": 1}, {"nome": " a ", "valor": 2}]},
			{"categorias": [{"nome": "A", "valor": -1}]},
			{"categorias": [{"nome": f"C{i}", "valor": 1} for i in range(13)]},
			{"categorias": [], "inicio_pagamento": "2027-02-05 08:00", "limite_vendas": "2027-02-05 08:00"},
			{"categorias": [], "inicio_pagamento": "ontem"},
		]
		for dados in casos:
			with self.subTest(dados=dados), self.assertRaises(frappe.ValidationError):
				cob.normalizar_configuracao(dados)

	def test_nao_tira_categoria_em_uso(self):
		with self.assertRaises(frappe.ValidationError) as ctx:
			cob.normalizar_configuracao(
				{"categorias": [{"nome": "Escotista", "valor": 1}]}, {"Beneficiário": 3}
			)
		self.assertIn("3 pessoas", str(ctx.exception))

	def test_limpa_e_deduplica(self):
		config = cob.normalizar_configuracao(
			{
				"categorias": [{"nome": "  Beneficiário ", "valor": "180.004"}],
				"inicio_pagamento": "2027-02-05T08:00",
				"limite_vendas": "2027-03-05 23:59:41",
				# Quem participa é da atividade: a cobrança ignora o que vier.
				"secoes_elegiveis": ["Tropa"],
				"responsaveis_participam": "1",
			}
		)
		self.assertEqual(config["categorias"], [{"nome": "Beneficiário", "valor": 180.0}])
		self.assertEqual(str(config["limite_vendas"]), "2027-03-05 23:59:00")
		self.assertNotIn("secoes_elegiveis", config)
		self.assertNotIn("responsaveis_participam", config)

	def test_agendar_exige_valor_e_janela_no_futuro(self):
		agora = now_datetime()
		base = cob.normalizar_configuracao(
			{
				"categorias": [{"nome": "B", "valor": 0}],
				"inicio_pagamento": str(agora - timedelta(days=1)),
				"limite_vendas": str(agora + timedelta(days=1)),
			}
		)
		with self.assertRaises(frappe.ValidationError):
			cob.exigir_pronta_para_agendar(base, agora)
		base["categorias"][0]["valor"] = 10
		cob.exigir_pronta_para_agendar(base, agora)
		base["limite_vendas"] = agora - timedelta(minutes=1)
		with self.assertRaises(frappe.ValidationError):
			cob.exigir_pronta_para_agendar(base, agora)


# ------------------------------------------------------------------ banco


class _Base(FrappeTestCase):
	"""Atividade com cobrança, dois irmãos (mesmo responsável), um jovem sem vínculo e um chefe."""

	def setUp(self):
		for alvo, kwargs in (
			("gris.api.calendario_notificacoes.notificar_alteracao_calendario", {}),
			("frappe.enqueue", {}),
			("frappe.db.commit", {}),
		):
			patcher = patch(alvo, **kwargs)
			self.addCleanup(patcher.stop)
			patcher.start()
		self.infinitepay = InfinitePayFalsa()
		patcher = patch("requests.post", side_effect=self.infinitepay)
		self.addCleanup(patcher.stop)
		patcher.start()
		patcher = patch.object(
			frappe.db, "get_single_value", side_effect=_handle_falso(frappe.db.get_single_value)
		)
		self.addCleanup(patcher.stop)
		patcher.start()

		frappe.set_user("Administrator")
		_usuario(COORDENADORA)
		_usuario(SEM_PAPEL)
		_usuario(RESPONSAVEL_USER)
		_usuario(CHEFE_USER)
		_usuario(FINANCEIRO, ("Gestor Financeiro",))

		self.coordenadora = _associado(
			"ZZ Coordenadora Exemplo", "Escotista", "1985-01-01", secao="", usuario=COORDENADORA
		)
		self.irmao1 = _associado("ZZ Irmao Um Exemplo", "Beneficiário", "2014-01-01")
		self.irmao2 = _associado("ZZ Irmao Dois Exemplo", "Beneficiário", "2013-06-01")
		self.sem_vinculo = _associado("ZZ Jovem Sem Vinculo", "Beneficiário", "2012-02-01")
		self.chefe = _associado("ZZ Chefe Exemplo", "Escotista", "1990-01-01", usuario=CHEFE_USER)
		self.responsavel = _responsavel(
			"ZZ Responsavel Exemplo", [self.irmao1, self.irmao2], usuario=RESPONSAVEL_USER
		)

		self.atividade = _atividade(
			"ZZ Acampamento Cobranca",
			secoes=[{"secao": SECAO}],
			coordenadores=[{"associado": self.coordenadora}],
			tem_cobranca=1,
		)
		frappe.set_user(COORDENADORA)
		participantes.gerar_participantes(self.atividade, previa=0)
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.request = None
		frappe.db.rollback()

	# -------------------------------------------------- atalhos

	def _participante(self, pessoa) -> str:
		return frappe.db.get_value(
			"Participante da Atividade", {"atividade": self.atividade, "pessoa": pessoa}
		)

	def _linha(self, pessoa) -> frappe._dict:
		return frappe.db.get_value(
			"Participante da Atividade",
			self._participante(pessoa),
			[
				"name",
				"categoria",
				"valor_categoria",
				"valor_final",
				"ajuste",
				"status_pagamento",
				"cobranca",
				"pago_em",
			],
			as_dict=True,
		)

	def _salvar(
		self, valores=None, inicio=None, limite=None, agendar=1, previa=0, como=COORDENADORA, **extras
	):
		agora = now_datetime()
		inicio = inicio if inicio is not None else agora - timedelta(hours=1)
		limite = limite if limite is not None else agora + timedelta(days=10)
		frappe.set_user(como)
		try:
			return cob.salvar_cobranca(
				self.atividade,
				_dados(valores or {"Beneficiário": 180, "Escotista": 90}, inicio, limite, **extras),
				previa=previa,
				agendar=agendar,
			)
		finally:
			frappe.set_user("Administrator")

	def _abrir_recebendo(self, **kwargs):
		resultado = self._salvar(**kwargs)
		self.assertEqual(resultado["status"], "Recebendo")
		return resultado

	def _link(self, pessoa, como=COORDENADORA, origem=None) -> dict:
		frappe.set_user(como)
		try:
			return cob.gerar_link_pagamento(self._participante(pessoa), origem)
		finally:
			frappe.set_user("Administrator")

	def _creditos(self, cobranca) -> list[str]:
		return frappe.get_all("Transacao Extrato Geral", filters={"name": f"COBIP-{cobranca}"}, pluck="name")

	def _ajustar(self, pessoa, ajuste, valor=None, justificativa="Combinado com a família", categoria=None):
		frappe.set_user(COORDENADORA)
		try:
			return cob.ajustar_valor(self._participante(pessoa), ajuste, valor, justificativa, categoria)
		finally:
			frappe.set_user("Administrator")


class TestConfiguracao(_Base):
	def test_ligar_cobranca_cria_financeiro_em_rascunho(self):
		fin = frappe.get_doc("Financeiro da Atividade", self.atividade)
		self.assertEqual(fin.status, "Rascunho")
		self.assertEqual(fin.cobrar, 1)
		self.assertEqual([c.nome for c in fin.categorias], ["Beneficiário", "Escotista"])
		self.assertEqual(
			{self._linha(p).status_pagamento for p in (self.irmao1, self.chefe)}, {"Não liberado"}
		)

	def test_previa_nao_grava_e_resume_com_isento_e_reduzido(self):
		# No rascunho sem preço não há o que reduzir.
		with self.assertRaises(frappe.ValidationError):
			self._ajustar(self.irmao2, "Reduzido", 90)
		self._salvar(agendar=0)
		self._ajustar(self.sem_vinculo, "Isento")
		self._ajustar(self.irmao2, "Reduzido", 90)

		previa = self._salvar(previa=1)

		self.assertEqual(frappe.db.get_value("Financeiro da Atividade", self.atividade, "status"), "Rascunho")
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Não liberado")
		r = previa["resumo"]
		# 180 (irmão 1) + 90 (irmão 2 reduzido) + 0 (isento) + 90 (chefe)
		self.assertEqual((r["previsto"], r["isentos"], r["reduzidos"], r["desconto"]), (360, 1, 1, 270))
		# Irmãos numa mensagem, o chefe na dele; o isento não recebe.
		self.assertEqual(previa["destinatarios"], {"total": 2, "familias": 1, "adultos": 1})
		titulos = [i["titulo"] for i in previa["o_que_vai_acontecer"]]
		self.assertIn("O pagamento abre agora", titulos)
		self.assertIn("2 mensagens no WhatsApp", titulos)

	def test_agendar_com_inicio_no_futuro_nao_libera(self):
		agora = now_datetime()
		r = self._salvar(inicio=agora + timedelta(days=2), limite=agora + timedelta(days=9))

		self.assertEqual(r["status"], "Agendado")
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Não liberado")
		self.assertEqual(self._linha(self.irmao1).valor_final, 180)
		link = self._link(self.irmao1)
		self.assertFalse(link["ok"])
		self.assertIn("abre em", link["mensagem"])
		self.assertEqual(self.infinitepay.checkouts, [])
		fin = frappe.db.get_value(
			"Financeiro da Atividade", self.atividade, ["agendado_por", "total_previsto"], as_dict=True
		)
		self.assertEqual(fin.agendado_por, COORDENADORA)
		self.assertEqual(fin.total_previsto, 180 * 3 + 90)

	def test_inicio_no_passado_abre_e_libera(self):
		self._abrir_recebendo()
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Aguardando")
		self.assertEqual(self._linha(self.chefe).valor_final, 90)

	def test_salvar_rascunho_nao_exige_valores(self):
		r = self._salvar(valores={"Beneficiário": 0, "Escotista": 0}, inicio="", limite="", agendar=0)
		self.assertEqual(r["status"], "Rascunho")

	def test_categoria_sem_valor_isenta_ao_agendar_e_avisa(self):
		previa = self._salvar(valores={"Beneficiário": 180, "Escotista": 0}, previa=1)
		self.assertIn("Escotista sem valor", [i["titulo"] for i in previa["o_que_vai_acontecer"]])
		self._salvar(valores={"Beneficiário": 180, "Escotista": 0})
		self.assertEqual(self._linha(self.chefe).status_pagamento, "Isento")

	def test_conflito_quando_outro_salvou(self):
		r = self._salvar()
		frappe.set_user(COORDENADORA)
		conflito = cob.salvar_cobranca(
			self.atividade,
			_dados(
				{"Beneficiário": 200, "Escotista": 90}, now_datetime(), add_to_date(now_datetime(), days=3)
			),
			previa=0,
			modificado="2000-01-01 00:00:00",
		)
		self.assertTrue(conflito["conflito"])
		self.assertEqual(
			frappe.db.get_value(
				"Categoria de Participacao", {"parent": self.atividade, "nome": "Beneficiário"}, "valor"
			),
			180,
		)
		self.assertTrue(r["ok"])

	def test_categorias_mantem_as_linhas(self):
		antes = frappe.get_all(
			"Categoria de Participacao",
			filters={"parent": self.atividade},
			fields=["name", "nome"],
			order_by="idx",
		)
		self._salvar(valores={"Escotista": 90, "Beneficiário": 180, "Convidado": 50}, agendar=0)
		depois = frappe.get_all(
			"Categoria de Participacao",
			filters={"parent": self.atividade},
			fields=["name", "nome", "idx"],
			order_by="idx",
		)
		self.assertEqual([c.nome for c in depois], ["Escotista", "Beneficiário", "Convidado"])
		self.assertEqual([c.idx for c in depois], [1, 2, 3])
		self.assertEqual({c.name for c in antes}, {c.name for c in depois if c.nome != "Convidado"})

	def test_preco_novo_nao_muda_quem_pagou(self):
		self._abrir_recebendo()
		link = self._link(self.chefe)
		_webhook(link["cobranca"])

		self._salvar(valores={"Beneficiário": 200, "Escotista": 120})

		self.assertEqual(self._linha(self.chefe).valor_final, 90)
		self.assertEqual(self._linha(self.chefe).status_pagamento, "Pago")
		self.assertEqual(self._linha(self.irmao1).valor_final, 200)

	def test_prazo_vencido_encerra_cancela_links_e_estender_reabre(self):
		self._abrir_recebendo()
		link = self._link(self.irmao1)

		cob.atualizar_pelo_relogio(self.atividade, agora=now_datetime() + timedelta(days=11))

		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "status"), "Encerrado"
		)
		self.assertEqual(frappe.db.get_value("Cobranca Infinitepay", link["cobranca"], "status"), "Cancelada")
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Cancelado")

		# Estender a data-limite reabre e gera link novo.
		self._salvar(limite=now_datetime() + timedelta(days=20))
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "status"), "Recebendo"
		)
		novo = self._link(self.irmao1)
		self.assertTrue(novo["ok"])
		self.assertNotEqual(novo["cobranca"], link["cobranca"])

	def test_desligar_volta_ao_rascunho_e_recusa_com_pagamento(self):
		self._abrir_recebendo()
		frappe.set_user(COORDENADORA)
		cob.desligar_cobranca(self.atividade)
		frappe.set_user("Administrator")
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, ["status", "cobrar"]),
			("Rascunho", 0),
		)
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Não liberado")

		atividade = frappe.get_doc("Calendario", self.atividade)
		atividade.tem_cobranca = 1
		atividade.save(ignore_permissions=True)
		self._abrir_recebendo()
		_webhook(self._link(self.chefe)["cobranca"])
		frappe.set_user(COORDENADORA)
		with self.assertRaises(frappe.ValidationError):
			cob.desligar_cobranca(self.atividade)


class TestQuemParticipaDaAtividade(_Base):
	"""Seções e "responsáveis participam" são da atividade; a cobrança só lê."""

	def _quem(self, secoes=None, responsaveis=None, publico=None, como=COORDENADORA) -> dict:
		# Como coordenadora: o salvar junta o pedido com o que está gravado (o editor manda tudo).
		dados = {"name": self.atividade}
		if secoes is not None:
			dados["secoes"] = [{"secao": s} for s in secoes]
		if responsaveis is not None:
			dados["responsaveis_participam"] = responsaveis
		if publico is not None:
			dados["publico"] = publico
		versao = str(frappe.db.get_value("Calendario", self.atividade, "modified"))
		frappe.set_user(como)
		try:
			return atividades_cal.salvar_atividade(dados, previa=0, versao=versao)
		finally:
			frappe.set_user("Administrator")

	def test_secoes_e_responsaveis_vem_da_atividade(self):
		lobinho = _associado("ZZ Lobinho Exemplo", "Beneficiário", "2018-01-01", secao=SECAO_2)

		r = self._quem(secoes=[SECAO, SECAO_2], responsaveis=1)
		# A lista não muda sozinha: a página oferece "Atualizar lista" com o lobinho e o
		# responsável dos irmãos (um só).
		self.assertEqual(r["novos_na_lista"], 2)
		self.assertFalse(self._participante(lobinho))
		self.assertEqual(participantes.secoes_elegiveis(self.atividade), [SECAO, SECAO_2])

		frappe.set_user(COORDENADORA)
		aba = cob.abrir_cobranca(self.atividade)
		frappe.set_user("Administrator")
		self.assertEqual(aba["quem_participa"], f"{SECAO}, {SECAO_2} · responsáveis participam")
		# A categoria Responsável aparece no formulário antes de salvar a cobrança.
		self.assertIn("Responsável", [c["nome"] for c in aba["config"]["categorias"]])

		previa = self._salvar(agendar=0, previa=1)
		self.assertEqual(previa["novos"], 2)
		self._salvar(agendar=0)

		self.assertTrue(self._participante(lobinho))
		self.assertEqual(self._linha(self.responsavel).categoria, "Responsável")
		nomes = [c.nome for c in cob.categorias(self.atividade)]
		self.assertIn("Responsável", nomes)
		self.assertEqual(participantes.categorias_da_atividade(self.atividade), nomes)

	def test_mudar_so_os_responsaveis_salva_e_aparece_na_previa(self):
		frappe.set_user(COORDENADORA)
		previa = atividades_cal.salvar_atividade(
			{"name": self.atividade, "responsaveis_participam": 1}, previa=1
		)
		frappe.set_user("Administrator")
		self.assertFalse(previa["sem_mudanca"])
		self.assertEqual([m["campo"] for m in previa["plano"]["mudancas"]], ["responsaveis_participam"])
		self.assertFalse(previa["plano"]["avisa_metodos"])

	def test_responsavel_de_jovens_removidos_nao_entra(self):
		frappe.set_user(COORDENADORA)
		for irmao in (self.irmao1, self.irmao2):
			participantes.remover_participante(self._participante(irmao), "Desistiu")
		frappe.set_user("Administrator")

		self.assertEqual(self._quem(responsaveis=1)["novos_na_lista"], 0)
		self._salvar(agendar=0)
		self.assertFalse(self._participante(self.responsavel))

	def test_atividade_para_adultos_ignora_responsaveis(self):
		self._quem(responsaveis=1, publico="Adultos")
		self.assertEqual(frappe.db.get_value("Calendario", self.atividade, "responsaveis_participam"), 0)
		# Um valor antigo que ficou gravado também não conta.
		frappe.db.set_value("Calendario", self.atividade, "responsaveis_participam", 1)

		previa = self._salvar(agendar=0, previa=1)
		self.assertNotIn("Responsável", [c["nome"] for c in previa["config"]["categorias"]])
		self._salvar(agendar=0)
		self.assertFalse(self._participante(self.responsavel))

	def test_patch_leva_os_responsaveis_da_cobranca_para_a_atividade(self):
		from gris.patches import atividades_quem_participa_na_atividade as migracao

		if not frappe.db.has_column("Financeiro da Atividade", "responsaveis_participam"):
			self.skipTest("Banco novo, sem a coluna antiga.")
		frappe.db.sql(
			"UPDATE `tabFinanceiro da Atividade` SET responsaveis_participam = 1 WHERE name = %s",
			self.atividade,
		)
		for _vez in range(2):
			migracao._copiar_responsaveis({self.atividade})
		self.assertEqual(frappe.db.get_value("Calendario", self.atividade, "responsaveis_participam"), 1)
		# Atividade sem cobrança ligada: a configuração antiga não era lida e não é copiada.
		frappe.db.set_value("Calendario", self.atividade, "responsaveis_participam", 0)
		migracao._copiar_responsaveis(set())
		self.assertEqual(frappe.db.get_value("Calendario", self.atividade, "responsaveis_participam"), 0)

	def test_lista_nao_montada_nao_conta_novos(self):
		frappe.db.delete("Participante da Atividade", {"atividade": self.atividade})
		self.assertEqual(self._quem(secoes=[SECAO, SECAO_2])["novos_na_lista"], 0)

	def test_adicionar_respeita_as_categorias_da_cobranca(self):
		self._salvar(valores={"Beneficiário": 180, "Escotista": 90}, agendar=0)
		extra = _associado("ZZ Avulso Exemplo", "Contribuinte", "1970-01-01", secao="")
		frappe.set_user(COORDENADORA)
		with self.assertRaises(frappe.ValidationError):
			participantes.adicionar_participante(self.atividade, "Associado", extra, "Inventada")
		participantes.adicionar_participante(self.atividade, "Associado", extra)
		frappe.set_user("Administrator")
		self.assertEqual(self._linha(extra).categoria, "Escotista")
		self.assertEqual(self._linha(extra).valor_categoria, 90)


class TestAjuste(_Base):
	def test_isento_e_reduzido_mudam_valor_e_status(self):
		self._abrir_recebendo()

		r = self._ajustar(self.sem_vinculo, "Isento")
		self.assertEqual((r["participante"].valor_final, r["participante"].status_pagamento), (0, "Isento"))

		self._ajustar(self.irmao2, "Reduzido", 100)
		linha = frappe.db.get_value(
			"Participante da Atividade",
			self._participante(self.irmao2),
			["valor_final", "ajustado_por", "justificativa_ajuste"],
			as_dict=True,
		)
		self.assertEqual((linha.valor_final, linha.ajustado_por), (100, COORDENADORA))
		self.assertTrue(linha.justificativa_ajuste)

		self._ajustar(self.irmao2, "Integral")
		self.assertEqual(self._linha(self.irmao2).valor_final, 180)
		self.assertFalse(
			frappe.db.get_value(
				"Participante da Atividade", self._participante(self.irmao2), "justificativa_ajuste"
			)
		)

	def test_reduzido_invalido_e_sem_justificativa(self):
		self._abrir_recebendo()
		with self.assertRaises(frappe.ValidationError):
			self._ajustar(self.irmao1, "Reduzido", 180)
		with self.assertRaises(frappe.ValidationError):
			self._ajustar(self.irmao1, "Isento", justificativa=" ")

	def test_ajuste_cancela_link_de_outro_valor(self):
		self._abrir_recebendo()
		link = self._link(self.irmao1)

		self._ajustar(self.irmao1, "Reduzido", 120)

		self.assertEqual(frappe.db.get_value("Cobranca Infinitepay", link["cobranca"], "status"), "Cancelada")
		novo = self._link(self.irmao1)
		self.assertNotEqual(novo["cobranca"], link["cobranca"])
		self.assertEqual(cob._valor_da_cobranca(novo["cobranca"]), 120)

	def test_trocar_categoria_pelo_ajuste(self):
		self._abrir_recebendo()
		self._ajustar(self.chefe, "Integral", categoria="Beneficiário")
		self.assertEqual(
			(self._linha(self.chefe).categoria, self._linha(self.chefe).valor_final), ("Beneficiário", 180)
		)
		with self.assertRaises(frappe.ValidationError):
			self._ajustar(self.chefe, "Integral", categoria="Inexistente")

	def test_quem_pagou_nao_e_ajustado(self):
		self._abrir_recebendo()
		_webhook(self._link(self.chefe)["cobranca"])
		with self.assertRaises(frappe.ValidationError):
			self._ajustar(self.chefe, "Isento")


class TestLinkDePagamento(_Base):
	def test_reaproveita_a_pendente_e_substitui_quando_o_valor_muda(self):
		self._abrir_recebendo()

		primeiro = self._link(self.irmao1)
		segundo = self._link(self.irmao1)
		self.assertTrue(primeiro["ok"])
		self.assertEqual(primeiro["cobranca"], segundo["cobranca"])
		self.assertTrue(segundo["reaproveitada"])
		self.assertEqual(len(self.infinitepay.checkouts), 1)

		self._salvar(valores={"Beneficiário": 200, "Escotista": 90})
		terceiro = self._link(self.irmao1)

		self.assertNotEqual(terceiro["cobranca"], primeiro["cobranca"])
		self.assertEqual(
			frappe.db.get_value("Cobranca Infinitepay", primeiro["cobranca"], "status"), "Substituída"
		)
		self.assertEqual(self._linha(self.irmao1).cobranca, terceiro["cobranca"])
		nsus = [c["order_nsu"] for c in self.infinitepay.checkouts]
		self.assertEqual(len(nsus), len(set(nsus)))
		self.assertTrue(all(n.startswith("AT-") for n in nsus))

	def test_checkout_leva_valor_descricao_cliente_e_retorno(self):
		self._abrir_recebendo()
		self._link(self.irmao1, origem="/responsavel/atividades")
		payload = self.infinitepay.checkouts[-1]

		self.assertEqual(
			payload["items"],
			[{"description": "ZZ Acampamento Cobranca - Zz Irmao Um Exemplo", "quantity": 1, "price": 18000}],
		)
		self.assertEqual(payload["customer"]["name"], "ZZ Responsavel Exemplo")
		self.assertTrue(
			payload["redirect_url"].endswith(
				f"/responsavel/atividades?pago={self._participante(self.irmao1)}"
			)
		)
		cobranca = frappe.db.get_value(
			"Cobranca Infinitepay",
			payload["order_nsu"],
			["finalidade", "participante_atividade", "associado"],
			as_dict=True,
		)
		self.assertEqual(
			(cobranca.finalidade, cobranca.participante_atividade, cobranca.associado),
			("Atividade", self._participante(self.irmao1), self.irmao1),
		)

	def test_retorno_para_fora_cai_na_pagina_da_atividade(self):
		self._abrir_recebendo()
		self._link(self.irmao1, origem="https://malicioso.example.com/x")
		self.assertIn(
			f"/calendario/atividades/{self.atividade}?pago=", self.infinitepay.checkouts[-1]["redirect_url"]
		)

	def test_jovem_sem_vinculo_usa_o_contato_do_cadastro(self):
		frappe.db.set_value(
			"Associado",
			self.sem_vinculo,
			{"nome_responsavel_1": "Mae Exemplo", "telefone_responsavel_1": "11955554444"},
		)
		self._abrir_recebendo()
		self._link(self.sem_vinculo)
		self.assertEqual(self.infinitepay.checkouts[-1]["customer"]["name"], "Mae Exemplo")

	def test_atividade_para_adultos_cobra_o_adulto_e_o_responsavel_do_jovem(self):
		frappe.db.set_value("Calendario", self.atividade, "publico", "Adultos")
		self._abrir_recebendo()
		self._link(self.chefe)
		self.assertEqual(self.infinitepay.checkouts[-1]["customer"]["name"], "Zz Chefe Exemplo")
		self._link(self.irmao1)
		self.assertEqual(self.infinitepay.checkouts[-1]["customer"]["name"], "ZZ Responsavel Exemplo")

	def test_quem_pode_pedir_o_link(self):
		self._abrir_recebendo()
		# O responsável paga pelos filhos, não por outro jovem.
		self.assertTrue(self._link(self.irmao2, como=RESPONSAVEL_USER)["ok"])
		with self.assertRaises(frappe.PermissionError):
			self._link(self.sem_vinculo, como=RESPONSAVEL_USER)
		# O adulto paga por si.
		self.assertTrue(self._link(self.chefe, como=CHEFE_USER)["ok"])
		with self.assertRaises(frappe.PermissionError):
			self._link(self.irmao1, como=CHEFE_USER)
		with self.assertRaises(frappe.PermissionError):
			self._link(self.irmao1, como=SEM_PAPEL)

	def test_isento_e_pago_nao_geram_link(self):
		self._abrir_recebendo()
		self._ajustar(self.sem_vinculo, "Isento")
		self.assertFalse(self._link(self.sem_vinculo)["ok"])
		_webhook(self._link(self.chefe)["cobranca"])
		resposta = self._link(self.chefe)
		self.assertFalse(resposta["ok"])
		self.assertIn("já pagou", resposta["mensagem"])

	def test_infinitepay_fora_do_ar_volta_como_mensagem(self):
		self._abrir_recebendo()
		import requests

		with patch("requests.post", side_effect=requests.exceptions.ConnectionError("fora")):
			resposta = self._link(self.irmao1)
		self.assertFalse(resposta["ok"])
		self.assertIn("InfinitePay", resposta["mensagem"])
		self.assertFalse(self._linha(self.irmao1).cobranca)
		self.assertFalse(
			frappe.get_all(
				"Cobranca Infinitepay", filters={"participante_atividade": self._participante(self.irmao1)}
			)
		)


class TestWebhookECredito(_Base):
	def test_webhook_duas_vezes_marca_uma_vez_e_lanca_um_credito(self):
		self._abrir_recebendo()
		cobranca = self._link(self.irmao1)["cobranca"]

		self.assertTrue(_webhook(cobranca, "tx-1")["ok"])
		self.assertTrue(_webhook(cobranca, "tx-1")["ok"])

		linha = self._linha(self.irmao1)
		self.assertEqual((linha.status_pagamento, linha.cobranca), ("Pago", cobranca))
		self.assertTrue(linha.pago_em)
		self.assertEqual(self._creditos(cobranca), [f"COBIP-{cobranca}"])
		self.assertEqual(len(self.infinitepay.verificacoes), 1)
		fin = frappe.db.get_value(
			"Financeiro da Atividade", self.atividade, ["total_arrecadado", "total_previsto"], as_dict=True
		)
		self.assertEqual((fin.total_arrecadado, fin.total_previsto), (180, 180 * 3 + 90))

	def test_credito_no_extrato_com_configuracao(self):
		self._abrir_recebendo()
		cobranca = self._link(self.irmao1)["cobranca"]
		_webhook(cobranca)

		t = frappe.get_doc("Transacao Extrato Geral", f"COBIP-{cobranca}")
		self.assertEqual((t.debito_credito, flt(t.valor), t.metodo), ("Crédito", 180, "Pix"))
		self.assertEqual(t.beneficiario, self.irmao1)
		self.assertEqual(t.nome_atividade, "ZZ Acampamento Cobranca")
		config = frappe.db.get_singles_dict("Configuracoes de Atividades")
		if frappe.db.exists("Categoria de Transacao", config.get("categoria_credito_atividade")):
			self.assertEqual(t.categoria, config.get("categoria_credito_atividade"))
		if frappe.db.exists("Carteira", config.get("carteira_recebimento")):
			self.assertEqual(t.carteira, config.get("carteira_recebimento"))
		self.assertEqual(frappe.db.get_value("Cobranca Infinitepay", cobranca, "transacao_extrato"), t.name)

	def test_handlers_em_sequencia_gravam_por_campo_sem_regravar_o_pai(self):
		"""O handler da atividade grava por campo: o handler seguinte da mesma cobrança e o pai
		(Financeiro da Atividade) não perdem nada, e a cópia em memória da cobrança não é salva."""
		self._abrir_recebendo()
		cobranca = self._link(self.irmao1)["cobranca"]
		fin_antes = frappe.db.get_value("Financeiro da Atividade", self.atividade, "modified")
		categorias_antes = frappe.get_all(
			"Categoria de Participacao", filters={"parent": self.atividade}, pluck="name"
		)
		frappe.db.set_value(
			"Cobranca Infinitepay",
			cobranca,
			{"status": "Pago", "transaction_nsu": "tx-seq", "capture_method": "pix"},
		)
		doc = frappe.get_doc("Cobranca Infinitepay", cobranca)
		modificado = doc.modified

		def outro_handler(d, method=None):
			# Um consumidor vizinho (como o da festa) gravando o seu campo.
			frappe.db.set_value("Cobranca Infinitepay", d.name, "receipt_url", "https://example.com/vizinho")

		cob.on_cobranca_atualizada(doc, "on_update")
		outro_handler(doc)
		cob.on_cobranca_atualizada(doc, "on_update")

		gravado = frappe.db.get_value(
			"Cobranca Infinitepay", cobranca, ["transacao_extrato", "receipt_url", "modified"], as_dict=True
		)
		self.assertEqual(gravado.transacao_extrato, f"COBIP-{cobranca}")
		self.assertEqual(gravado.receipt_url, "https://example.com/vizinho")
		self.assertEqual(doc.modified, modificado)
		self.assertFalse(doc.transacao_extrato)  # a cópia em memória não foi tocada nem salva
		self.assertEqual(self._creditos(cobranca), [f"COBIP-{cobranca}"])
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "modified"), fin_antes
		)
		self.assertEqual(
			frappe.get_all("Categoria de Participacao", filters={"parent": self.atividade}, pluck="name"),
			categorias_antes,
		)
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "total_arrecadado"), 180
		)

	def test_save_de_novo_da_mesma_copia_reaponta_o_credito(self):
		"""Um handler seguinte que salva a mesma cópia (sem transacao_extrato) não perde o vínculo."""
		self._abrir_recebendo()
		cobranca = self._link(self.irmao1)["cobranca"]
		doc = frappe.get_doc("Cobranca Infinitepay", cobranca)
		doc.update({"status": "Pago", "transaction_nsu": "tx-1", "capture_method": "pix"})
		doc.save(ignore_permissions=True)
		self.assertEqual(
			frappe.db.get_value("Cobranca Infinitepay", cobranca, "transacao_extrato"), f"COBIP-{cobranca}"
		)
		self.assertFalse(doc.transacao_extrato)

		# O crédito gravou sem mexer no `modified`: a mesma cópia passa na conferência de
		# versão e, salva de novo, apagaria o vínculo, que o handler reaponta.
		doc.save(ignore_permissions=True)

		self.assertEqual(
			frappe.db.get_value("Cobranca Infinitepay", cobranca, "transacao_extrato"), f"COBIP-{cobranca}"
		)
		self.assertEqual(self._creditos(cobranca), [f"COBIP-{cobranca}"])
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "total_arrecadado"), 180
		)

	def test_segunda_cobranca_paga_registra_erro_e_nao_dobra_arrecadado(self):
		self._abrir_recebendo()
		primeira = self._link(self.irmao1)["cobranca"]
		self._salvar(valores={"Beneficiário": 200, "Escotista": 90})
		segunda = self._link(self.irmao1)["cobranca"]
		_webhook(segunda, "tx-2")
		# A família tinha guardado o link antigo e pagou também.
		frappe.db.set_value("Cobranca Infinitepay", primeira, "status", "Pendente")
		_webhook(primeira, "tx-1")

		self.assertEqual(self._linha(self.irmao1).cobranca, segunda)
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "total_arrecadado"), 200
		)
		self.assertTrue(frappe.db.exists("Error Log", {"method": "Atividade paga duas vezes"}))
		# O dinheiro entrou duas vezes: os dois créditos existem para o financeiro estornar.
		self.assertEqual(len(self._creditos(primeira)) + len(self._creditos(segunda)), 2)

	def test_falha_no_extrato_nao_desfaz_pagamento_e_job_lanca_depois(self):
		self._abrir_recebendo()
		cobranca = self._link(self.irmao1)["cobranca"]
		with patch.object(cob, "lancar_credito", side_effect=RuntimeError("extrato fora")):
			_webhook(cobranca)
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Pago")
		self.assertEqual(self._creditos(cobranca), [])

		self.assertGreaterEqual(cob.lancar_creditos_pendentes(), 1)
		self.assertEqual(self._creditos(cobranca), [f"COBIP-{cobranca}"])
		self.assertEqual(cob.lancar_creditos_pendentes(), 0)

	def test_baixa_de_cobranca_conciliada_inclui_atividade(self):
		from gris.api.financeiro import cobranca_contribuicao

		self.assertIn("Atividade", cobranca_contribuicao.FINALIDADES_COM_BAIXA)


class TestPermissoesDaAba(_Base):
	def test_quem_abre_e_quem_configura(self):
		frappe.set_user(COORDENADORA)
		self.assertTrue(cob.abrir_cobranca(self.atividade)["pode_configurar"])

		frappe.set_user(FINANCEIRO)
		aba = cob.abrir_cobranca(self.atividade)
		self.assertFalse(aba["pode_configurar"])
		with self.assertRaises(frappe.PermissionError):
			cob.salvar_cobranca(self.atividade, _dados({"Beneficiário": 1}, None, None), previa=1)

		frappe.set_user(SEM_PAPEL)
		with self.assertRaises(frappe.PermissionError):
			cob.abrir_cobranca(self.atividade)
		with self.assertRaises(frappe.PermissionError):
			cob.ajustar_valor(self._participante(self.irmao1), "Isento", None, "x")

	def test_lista_mostra_resumo_em_dinheiro(self):
		self._abrir_recebendo()
		frappe.set_user(COORDENADORA)
		lista = participantes.listar_participantes(self.atividade)
		self.assertEqual(lista["cobranca"]["status"], "Recebendo")
		self.assertEqual(lista["cobranca"]["resumo"]["previsto"], 180 * 3 + 90)
		self.assertTrue(lista["cobranca"]["pode_ajustar"])

	def test_preparacao_e_lista_de_atividades(self):
		self.assertEqual(cob.situacao_para_preparacao(self.atividade)["estado"], "pendente")
		self._abrir_recebendo()
		_webhook(self._link(self.chefe)["cobranca"])
		self.assertEqual(cob.situacao_para_preparacao(self.atividade)["texto"], "Recebendo · 1 de 4 pagos")
		self.assertEqual(cob.status_por_atividade([self.atividade]), {self.atividade: "Recebendo"})
		frappe.set_user(COORDENADORA)
		itens = {a["name"]: a for a in pagina.atividades_abertas()["atividades"]}
		self.assertEqual(itens[self.atividade]["cobranca_status"], "Recebendo")

	def test_excluir_atividade_leva_o_financeiro(self):
		frappe.delete_doc("Calendario", self.atividade, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Financeiro da Atividade", self.atividade))


# ------------------------------------------------------------------ corrida (commit de verdade)


def _em_outra_conexao(site, sites_path, barreira, alvo, saida, erros):
	frappe.init(site=site, sites_path=sites_path)
	frappe.connect()
	try:
		# `requests.post` e `frappe.enqueue` já estão trocados no módulo (vale para a thread);
		# o `frappe.db` é desta conexão e precisa do seu handle falso.
		with patch.object(
			frappe.db, "get_single_value", side_effect=_handle_falso(frappe.db.get_single_value)
		):
			barreira.wait(timeout=10)
			saida.append(alvo())
			frappe.db.commit()  # nosemgrep
	except Exception as erro:
		erros.append(type(erro).__name__)
		frappe.db.rollback()
	finally:
		frappe.local.request = None
		frappe.destroy()


def _apagar_cru(doctype: str, nome: str) -> None:
	"""Apaga o documento, as tabelas filhas e o histórico, sem hooks."""
	for campo in frappe.get_meta(doctype).get_table_fields():
		frappe.db.delete(campo.options, {"parent": nome, "parenttype": doctype})
	frappe.db.delete("Version", {"ref_doctype": doctype, "docname": nome})
	frappe.db.delete("Comment", {"reference_doctype": doctype, "reference_name": nome})
	frappe.db.delete(doctype, {"name": nome})


class TestPagamentoSemCorrida(FrappeTestCase):
	"""Dois cliques e dois webhooks ao mesmo tempo, cada um na sua conexão, com commit.

	Cria uma atividade de verdade (prefixo ZZ), grava, e apaga tudo no fim.
	"""

	def setUp(self):
		self.patchers = [
			patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"),
			patch("frappe.enqueue"),
		]
		for p in self.patchers:
			p.start()
		self.infinitepay = InfinitePayFalsa(atraso=0.3)
		self.requests = patch("requests.post", side_effect=self.infinitepay)
		self.requests.start()
		self.handle = patch.object(
			frappe.db, "get_single_value", side_effect=_handle_falso(frappe.db.get_single_value)
		)
		self.handle.start()
		frappe.set_user("Administrator")
		self.jovem = _associado("ZZ Corrida Exemplo", "Beneficiário", "2014-01-01", secao=f"{SECAO} Corrida")
		self.atividade = _atividade(
			"ZZ Corrida Cobranca", secoes=[{"secao": f"{SECAO} Corrida"}], tem_cobranca=1
		)
		participantes.gerar_participantes(self.atividade, previa=0)
		agora = now_datetime()
		cob.salvar_cobranca(
			self.atividade,
			_dados(
				{"Beneficiário": 150},
				agora - timedelta(hours=1),
				agora + timedelta(days=5),
				secoes=[f"{SECAO} Corrida"],
			),
			previa=0,
			agendar=1,
		)
		self.participante = frappe.db.get_value("Participante da Atividade", {"atividade": self.atividade})
		frappe.db.commit()  # nosemgrep

	def tearDown(self):
		frappe.db.rollback()
		frappe.local.request = None
		cobrancas = frappe.get_all(
			"Cobranca Infinitepay", filters={"participante_atividade": self.participante}, pluck="name"
		)
		for nome in cobrancas:
			frappe.db.delete("Transacao Extrato Geral", {"name": f"COBIP-{nome}"})
			frappe.db.delete("Item Cobranca Infinitepay", {"parent": nome})
			frappe.db.delete("Cobranca Infinitepay", {"name": nome})
		_apagar_cru("Financeiro da Atividade", self.atividade)
		for nome in frappe.get_all(
			"Participante da Atividade", filters={"atividade": self.atividade}, pluck="name"
		):
			_apagar_cru("Participante da Atividade", nome)
		# Sem `delete_doc`: o on_trash da atividade recusa quem já tem pagamento.
		_apagar_cru("Calendario", self.atividade)
		_apagar_cru("Associado", self.jovem)
		frappe.db.commit()  # nosemgrep
		self.handle.stop()
		self.requests.stop()
		for p in self.patchers:
			p.stop()

	def _em_paralelo(self, alvos):
		barreira = threading.Barrier(len(alvos))
		saida, erros = [], []
		threads = [
			threading.Thread(
				target=_em_outra_conexao,
				args=(frappe.local.site, frappe.local.sites_path, barreira, alvo, saida, erros),
			)
			for alvo in alvos
		]
		for t in threads:
			t.start()
		for t in threads:
			t.join(timeout=60)
		return saida, erros

	def test_dois_cliques_ao_mesmo_tempo_geram_uma_cobranca(self):
		participante = self.participante

		def clicar():
			return cob.emitir_para_participante(participante)

		saida, erros = self._em_paralelo([clicar, clicar])

		self.assertEqual(erros, [])
		self.assertEqual(len({s["cobranca"] for s in saida}), 1)
		self.assertEqual(sorted(s["reaproveitada"] for s in saida), [False, True])
		frappe.db.rollback()
		self.assertEqual(
			len(frappe.get_all("Cobranca Infinitepay", filters={"participante_atividade": participante})), 1
		)

	def test_dois_webhooks_ao_mesmo_tempo_lancam_um_credito(self):
		cobranca = cob.emitir_para_participante(self.participante)["cobranca"]
		frappe.db.commit()  # nosemgrep

		def notificar():
			frappe.local.request = _RequisicaoFalsa(
				{"order_nsu": cobranca, "transaction_nsu": "tx-corrida", "invoice_slug": "s"}
			)
			return webhook_infinitepay()

		saida, erros = self._em_paralelo([notificar, notificar])

		# O segundo espera o primeiro: ou vê o pagamento gravado (idempotente) ou perde na
		# conferência de versão do documento e a InfinitePay reenvia depois.
		self.assertTrue(set(erros) <= {"TimestampMismatchError"}, erros)
		self.assertGreaterEqual(len([s for s in saida if s.get("ok")]), 1)
		frappe.db.rollback()
		self.assertEqual(
			frappe.get_all("Transacao Extrato Geral", filters={"name": f"COBIP-{cobranca}"}, pluck="name"),
			[f"COBIP-{cobranca}"],
		)
		self.assertEqual(
			frappe.db.get_value("Participante da Atividade", self.participante, "status_pagamento"), "Pago"
		)
		self.assertEqual(
			frappe.db.get_value("Financeiro da Atividade", self.atividade, "total_arrecadado"), 150
		)
