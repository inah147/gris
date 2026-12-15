"""Jornada completa de uma atividade com cobrança (fase 9 das atividades do calendário).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_jornada.py \
        [--prints DIR] [--so desktop|celular]

A jornada roda inteira duas vezes, uma em 1280 px e outra em 390 px, cada uma com a sua
atividade (semeada, percorrida e apagada antes da seguinte):

  1. quem edita o calendário cria a atividade no /calendario e, na página dela, põe o
     endereço (busca do Google Maps de verdade), a coordenação e a cobrança;
  2. a coordenação (sem papel do calendário) gera os participantes, monta o plano de
     segurança (serviços próximos e rotas do Google de verdade), gera o ofício (PDF) e
     configura e agenda a cobrança;
  3. o job da janela abre o pagamento (em processo: uma mensagem por família);
  4. dois pagamentos pelo link sem login, com o webhook simulado duas vezes cada: a Joana paga
     a Ana, e a Sara (escotista e responsável da Carla, mesma chave de CPF) paga a Carla no
     mesmo link em que aparece a inscrição dela;
  5. a responsável vê /responsavel/atividades com login emprestado (transação desfeita);
  6. o job encerra a janela (uma mensagem ao grupo do financeiro, pendentes canceladas);
  7. o financeiro (Gestor) registra o repasse sugerido e um aporte acima do saldo (com
     confirmação, excedente em violeta) e finaliza;
  8. o Visualizador do calendário e o do financeiro só leem.

No fim, a contagem do Extrato Geral: as únicas transações novas são os créditos
`COBIP-<cobrança>` dos dois pagamentos (um por pagamento, mesmo com o webhook duas vezes).

O que sai de verdade e o que não sai:
  - Google Maps é real no servidor: busca de endereço (pelo navegador, via proxy), rota da sede,
    serviços próximos e rotas até eles (em processo, como o worker faria: o dev.gris não tem
    worker). No dev.gris a Route Matrix dá 403 e o Gris cai para a rota uma a uma. A sede
    ganha coordenadas fictícias durante o teste e volta ao que era. O navegador não fala com o
    Google (o mapa embutido é bloqueado), então os prints não mostram mapa;
  - InfinitePay sempre falsa: `handle` vazio no site, checkout e payment_check só em processo
    com `requests.post` trocado; o navegador vai a um checkout simulado;
  - WhatsApp: aborta se a integração estiver ligada. Os jobs rodam em processo com uma
    Evolution falsa local e `frappe.enqueue` bloqueado; as linhas do Log de Mensagem que eles
    criam são conferidas e apagadas antes do commit, e a Evolution falsa confere que nada
    chegou nela;
  - e-mail: `mute_emails` ligado e restaurado no fim;
  - Google Docs do ofício: só em processo, com o cliente do Drive simulado.

Dados com marca própria ("Exemplo", e-mails @e2e-jornada.teste.gris, transações `E2EJOR-…`),
apagados no fim. A carteira de recebimento das atividades aponta para a carteira de teste
durante o teste e volta ao que era; o mesmo para a série dos ofícios e o `handle`.
"""

import json
import os
import pathlib
import re
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar
from unittest.mock import MagicMock, patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-jornada.teste.gris"
MARCA = "e2ejor"
PREFIXO_TX = "E2EJOR-"
SECAO = "Tropa Exemplo"
PRESIDENTE = "Diretora Presidente Exemplo"

INST_RECEB = "Banco Exemplo Recebimento"
INST_DESTINO = "Banco Exemplo"
RECEB = "Recebimento Exemplo"
TROPA = "Caixa da Tropa Exemplo"

# Ponto de partida fictício para a rota da sede (Praça da Sé, São Paulo): a sede real não
# aparece em lugar nenhum. O endereço da atividade é um lugar público, buscado no Google.
SEDE_FICTICIA = {"latitude": -23.5503, "longitude": -46.6339, "cidade": "São Paulo", "uf": "SP"}
BUSCA_ENDERECO = "Parque do Pedroso Santo André"

RECIBO = "https://recibo.infinitepay.io/exemplo-e2e"
GRUPO_FINANCEIRO = "120363000000000000@g.us"

DESKTOP = {"width": 1280, "height": 900}
CELULAR = {"width": 390, "height": 844}

UEL_EXEMPLO = {
	"nome": "Grupo Escoteiro Exemplo",
	"numeral": "000",
	"cnpj": "00.000.000/0001-00",
	"endereco": "Rua Exemplo, 100",
	"cidade_uf": "Cidade Exemplo - SP",
	"cidade": "Cidade Exemplo",
}

falhas = []
avisos = []  # o que o ambiente impediu de conferir (cota do Google), listado no fim
proibidos = []  # textos reais do dev.gris que não podem sair num print
trocas = {}  # texto real (Google, UEL) → marcador, aplicado no DOM antes de cada print
estado_inicial = {}


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def verdade(rotulo, valor):
	checa(rotulo, bool(valor), True)


def etapa(texto):
	print(f"\n[{texto}]")


def cota_de_rotas_esgotada() -> bool:
	"""O projeto do Google tem cota diária de rotas; esgotada, o Gris segue sem elas (e avisa).

	Sem a Route Matrix (403 no dev.gris), cada busca de serviços faz uma rota por serviço:
	algumas rodadas no mesmo dia bastam para esgotar a cota. Isso não é falha da jornada,
	mas também não é sucesso: vai para os avisos do fim.
	"""
	import frappe

	erro = frappe.db.get_single_value("Configuracoes de Localizacao", "ultimo_erro") or ""
	esgotada = "429" in erro and "computeRoutes" in erro
	if esgotada:
		avisos.append(f"cota diária de rotas do Google esgotada: {erro[:160]}")
	return esgotada


# ---------------------------------------------------------------------------
# Saídas travadas e configurações guardadas
# ---------------------------------------------------------------------------


def travar_saidas():
	import frappe
	from frappe.installer import update_site_config
	from frappe.utils import getdate

	if frappe.db.get_single_value("Configuracoes WhatsApp", "habilitar_integracao"):
		sys.exit("A integração de WhatsApp está ligada: este teste poderia mandar mensagens. Abortado.")
	if not frappe.db.get_single_value("Configuracoes de Localizacao", "habilitar_google_maps"):
		sys.exit("O Google Maps está desligado no site: a jornada pede a busca de verdade. Abortado.")
	if (frappe.db.get_singles_dict("Configuracoes de Atividades").get("pasta_oficios_drive") or "").strip():
		sys.exit("A pasta dos ofícios está configurada: o botão do Google Docs iria ao Drive. Abortado.")
	uel = frappe.db.get_singles_dict("Definicao da UEL")
	estado_inicial["sede"] = {k: uel.get(k) for k in SEDE_FICTICIA}
	estado_inicial["handle"] = frappe.db.get_singles_dict("Configuracao infinitepay").get("handle")
	estado_inicial["carteira"] = frappe.db.get_singles_dict("Configuracoes de Atividades").get(
		"carteira_recebimento"
	)
	chave = f"OFICIO-{getdate().year}"
	linha = frappe.db.sql("select `current` from `tabSeries` where name = %s", (chave,))
	estado_inicial["serie"] = (chave, linha[0][0] if linha else None)
	estado_inicial["mute"] = frappe.conf.get("mute_emails")
	estado_inicial["inicio"] = frappe.utils.now_datetime() - timedelta(seconds=5)
	for campo, valor in SEDE_FICTICIA.items():
		frappe.db.set_single_value("Definicao da UEL", campo, valor)
	frappe.db.set_single_value("Configuracao infinitepay", "handle", "")
	frappe.db.set_single_value("Configuracoes de Atividades", "carteira_recebimento", RECEB)
	frappe.db.commit()
	update_site_config("mute_emails", 1)


def destravar_saidas():
	import frappe
	from frappe.installer import update_site_config

	frappe.db.rollback()
	if "sede" in estado_inicial:
		for campo, valor in estado_inicial["sede"].items():
			frappe.db.set_single_value("Definicao da UEL", campo, valor)
	if "handle" in estado_inicial:
		frappe.db.set_single_value("Configuracao infinitepay", "handle", estado_inicial["handle"] or "")
	if "carteira" in estado_inicial:
		frappe.db.set_single_value(
			"Configuracoes de Atividades", "carteira_recebimento", estado_inicial["carteira"] or ""
		)
	if "serie" in estado_inicial:
		chave, atual = estado_inicial["serie"]
		if atual is None:
			frappe.db.delete("Series", {"name": chave})
		else:
			frappe.db.sql("update `tabSeries` set `current` = %s where name = %s", (atual, chave))
	frappe.db.commit()
	if "mute" in estado_inicial:
		update_site_config("mute_emails", estado_inicial["mute"] if estado_inicial["mute"] else "None")


def preparar_anonimizacao():
	import frappe

	from gris.api.oficios.documento import dados_da_uel

	uel = dados_da_uel()
	for chave, ficticio in UEL_EXEMPLO.items():
		real = (uel.get(chave) or "").strip()
		if real and len(real) > 3:
			trocas[real] = ficticio
	secoes = frappe.db.sql(
		"select distinct secao from tabAssociado where ifnull(secao, '') != ''", pluck=True
	)
	carteiras = frappe.get_all("Carteira", filters={"name": ["not like", "%Exemplo%"]}, pluck="name")
	contas = frappe.get_all(
		"Instituicao Financeira", filters={"name": ["not like", "%Exemplo%"]}, pluck="name"
	)
	atividades = frappe.get_all("Calendario", filters={"tem_cobranca": 1}, pluck="atividade")
	proibidos[:] = sorted(
		{t for t in (*secoes, *carteiras, *contas, *atividades) if t and "Exemplo" not in t and len(t) > 3},
		key=len,
		reverse=True,
	)


def anonimizar_google(atividade):
	"""O que veio do Google (endereço, lugar, serviços) vira marcador nos prints."""
	import frappe

	frappe.db.rollback()
	dados = frappe.db.get_value("Calendario", atividade, ["endereco", "local", "cidade"], as_dict=True)
	if dados.endereco:
		trocas[dados.endereco] = "Estrada Exemplo, 1000 - Cidade Exemplo - SP"
		# A primeira parte do endereço formatado (rua) também aparece sozinha.
		primeira = dados.endereco.split(" - ")[0].split(",")[0].strip()
		if len(primeira) > 5:
			trocas.setdefault(primeira, "Estrada Exemplo")
	if dados.local and "Exemplo" not in dados.local:
		trocas[dados.local] = "Parque Exemplo"
	if dados.cidade and "Exemplo" not in dados.cidade:
		trocas[dados.cidade] = "Cidade Exemplo"
	if not frappe.db.exists("Plano de Seguranca", atividade):
		return
	plano = frappe.get_doc("Plano de Seguranca", atividade)
	for i, s in enumerate(plano.servicos, start=1):
		if s.nome and "Exemplo" not in s.nome:
			trocas[s.nome] = f"{s.tipo or 'Serviço'} Exemplo {i}"
		if s.endereco:
			trocas[s.endereco] = f"Rua Exemplo, {i}0 - Cidade Exemplo"
		if s.telefone:
			trocas[s.telefone] = f"(11) 0000-00{i:02d}"


# ---------------------------------------------------------------------------
# Semeadura
# ---------------------------------------------------------------------------


def _usuario(email, nome="Exemplo", papeis=()):
	import frappe

	doc = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": nome, "send_welcome_email": 0}
	).insert(ignore_permissions=True)
	for papel in papeis:
		doc.append("roles", {"role": papel})
	doc.save(ignore_permissions=True)
	return email


def _associado(nome, categoria, nascimento, usuario=None, telefone="11 90000-0099", secao=SECAO):
	import frappe

	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": nome,
			"cpf": f"{MARCA}{frappe.generate_hash(length=20)}",
			"data_de_nascimento": nascimento,
			"categoria": categoria,
			"secao": secao,
			# Jovem sem ramo: a seção fictícia não ganha ramo, e os escotistas reais do ramo
			# (que entram em atividade de jovens pelo ramo) ficam fora da lista do teste.
			"ramo": "Escoteiro" if secao and categoria != "Beneficiário" else "",
			"telefone": telefone,
			"validade_registro": "2027-12-31",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	if usuario:
		# Direto no banco: pelo save, o id@escoteiros chamaria o Workspace Google de verdade.
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", usuario, update_modified=False)
	return doc.name


def _responsavel(nome, email, celular):
	import frappe

	doc = frappe.get_doc(
		{"doctype": "Responsavel", "nome_completo": nome, "cpf": f"{MARCA}{frappe.generate_hash(length=20)}"}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Responsavel", doc.name, {"email": email, "celular": celular}, update_modified=False)
	return doc.name


def _vincular(responsavel, jovem):
	import frappe

	frappe.get_doc(
		{
			"doctype": "Responsavel Vinculo",
			"responsavel": responsavel,
			"beneficiario_associado": jovem,
			"primeiro_responsavel": 1,
		}
	).insert(ignore_permissions=True)


def _presidente_exemplo():
	"""Lotação de presidente começando hoje (a mais recente vence): o ofício assina "Exemplo"."""
	import frappe
	from frappe.utils import today

	from gris.utils.diretoria import funcao_do_presidente

	associado = _associado(PRESIDENTE, "Dirigente", "1975-05-05", secao="")
	frappe.get_doc(
		{
			"doctype": "Funcao do Associado",
			"parent": associado,
			"parenttype": "Associado",
			"parentfield": "funcoes_internas",
			"funcao": funcao_do_presidente(),
			"data_inicio": today(),
			"idx": 99,
		}
	).db_insert()


def _carteiras():
	import frappe

	for nome in (INST_RECEB, INST_DESTINO):
		frappe.get_doc({"doctype": "Instituicao Financeira", "nome": nome, "ativa": 1}).insert(
			ignore_permissions=True
		)
	for nome, instituicao in ((RECEB, INST_RECEB), (TROPA, INST_DESTINO)):
		frappe.get_doc(
			{"doctype": "Carteira", "nome": nome, "ativa": 1, "instituicao_financeira": instituicao}
		).insert(ignore_permissions=True)


def transacao(carteira, valor, data, descricao):
	"""Transação de extrato como a importação traria (id com a marca do teste)."""
	import frappe

	nome = f"{PREFIXO_TX}{frappe.generate_hash(length=10)}"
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
			"instituicao": frappe.db.get_value("Carteira", carteira, "instituicao_financeira"),
			"fonte": "Planilha",
		}
	).insert(ignore_permissions=True)
	return nome


def semear(titulo):
	import frappe

	frappe.set_user("Administrator")
	_carteiras()
	agenda = _usuario(f"agenda@{DOMINIO}", "Lúcia", ("Editor Calendario",))
	coord_user = _usuario(f"coordenadora@{DOMINIO}", "Marina")
	gestor = _usuario(f"financeiro@{DOMINIO}", "Paula", ("Gestor Financeiro",))
	vis_fin = _usuario(f"conselho@{DOMINIO}", "Renato", ("Visualizador Financeiro",))
	vis_cal = _usuario(f"consulta@{DOMINIO}", "Tiago", ("Visualizador Calendario",))
	coordenadora = _associado("Marina Exemplo", "Escotista", "1986-04-02", coord_user, "11 90000-0001")
	sara = _associado("Sara Exemplo", "Escotista", "1995-01-20", telefone="11 90000-0066")
	ana = _associado("Ana Exemplo", "Beneficiário", "2014-02-10")
	bruno = _associado("Bruno Exemplo", "Beneficiário", "2013-07-21")
	carla = _associado("Carla Exemplo", "Beneficiário", "2015-01-30")
	_presidente_exemplo()
	joana = _responsavel("Joana Exemplo", f"joana@{DOMINIO}", "11 90000-0055")
	_vincular(joana, ana)
	_vincular(joana, bruno)
	# Sara é escotista e também responsável da Carla: os dois cadastros com a mesma chave.
	sara_resp = _responsavel("Sara Exemplo", f"sara@{DOMINIO}", "11 90000-0066")
	frappe.db.set_value("Associado", sara, "cpf", sara_resp, update_modified=False)
	_vincular(sara_resp, carla)
	frappe.db.commit()
	return {
		"titulo": titulo,
		"agenda": agenda,
		"coord_user": coord_user,
		"gestor": gestor,
		"vis_fin": vis_fin,
		"vis_cal": vis_cal,
		"coordenadora": coordenadora,
		"pessoas": {"ana": ana, "bruno": bruno, "carla": carla, "sara": sara},
		"joana": joana,
		"sara_resp": sara_resp,
		"tx": {},
	}


def _apagar_cru(doctype, nome):
	"""Sem hooks: o on_trash da atividade recusa quem já tem pagamento."""
	import frappe

	for campo in frappe.get_meta(doctype).get_table_fields():
		frappe.db.delete(campo.options, {"parent": nome, "parenttype": doctype})
	frappe.db.delete("Version", {"ref_doctype": doctype, "docname": nome})
	frappe.db.delete("Comment", {"reference_doctype": doctype, "reference_name": nome})
	frappe.db.delete(doctype, {"name": nome})


def atividades_do_teste():
	"""As criadas pelo navegador do teste: pelo dono (o usuário fictício que edita o calendário)."""
	import frappe

	return frappe.get_all(
		"Calendario",
		filters={"owner": ["like", f"%@{DOMINIO}"], "atividade": ["like", "%Exemplo%"]},
		pluck="name",
	)


def limpar():
	import frappe

	frappe.db.rollback()
	frappe.set_user("Administrator")
	atividades = atividades_do_teste()
	for atividade in atividades:
		linhas = frappe.get_all("Participante da Atividade", filters={"atividade": atividade}, pluck="name")
		for cobranca in frappe.get_all(
			"Cobranca Infinitepay", filters={"participante_atividade": ["in", linhas or [""]]}, pluck="name"
		):
			_apagar_cru("Transacao Extrato Geral", f"COBIP-{cobranca}")
			_apagar_cru("Cobranca Infinitepay", cobranca)
		for linha in linhas:
			_apagar_cru("Participante da Atividade", linha)
		for oficio in frappe.get_all("Oficio", filters={"atividade": atividade}, pluck="name"):
			for arquivo in frappe.get_all(
				"File", filters={"attached_to_doctype": "Oficio", "attached_to_name": oficio}, pluck="name"
			):
				frappe.delete_doc("File", arquivo, force=True, ignore_permissions=True)
			_apagar_cru("Oficio", oficio)
		if frappe.db.exists("Plano de Seguranca", atividade):
			_apagar_cru("Plano de Seguranca", atividade)
		_apagar_cru("Financeiro da Atividade", atividade)
		frappe.db.delete("Log de Mensagem", {"referencia_name": atividade})
		_apagar_cru("Calendario", atividade)
	# Os avisos "Alteração no calendário" que a criação tentou mandar (a integração está
	# desligada, então nascem "Falhou"): só os deste teste, pelo nome da atividade.
	if "inicio" in estado_inicial:
		frappe.db.sql(
			"""delete from `tabLog de Mensagem`
			where creation >= %s and conteudo like %s and conteudo like %s""",
			(estado_inicial["inicio"], "%Exemplo%", "%Atividade:%"),
		)
	for nome in frappe.get_all(
		"Transacao Extrato Geral", filters={"name": ["like", f"{PREFIXO_TX}%"]}, pluck="name"
	):
		_apagar_cru("Transacao Extrato Geral", nome)
	for nome in (RECEB, TROPA):
		if frappe.db.exists("Carteira", nome):
			_apagar_cru("Carteira", nome)
	for nome in (INST_RECEB, INST_DESTINO):
		if frappe.db.exists("Instituicao Financeira", nome):
			_apagar_cru("Instituicao Financeira", nome)
	donos = frappe.get_all("Responsavel", filters={"email": ["like", f"%@{DOMINIO}"]}, pluck="name")
	associados = frappe.get_all("Associado", filters={"secao": SECAO}, pluck="name")
	associados += frappe.get_all("Associado", filters={"nome_completo": PRESIDENTE}, pluck="name")
	if donos or associados:
		frappe.db.delete("Token de Pagamento de Atividade", {"destinatario": ["in", donos + associados]})
	for nome in associados:
		frappe.db.delete("Responsavel Vinculo", {"beneficiario_associado": nome})
		frappe.db.delete("Participante da Atividade", {"pessoa": nome})
		frappe.db.delete("Funcao do Associado", {"parent": nome, "parenttype": "Associado"})
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
	for nome in donos:
		frappe.db.delete("Responsavel Vinculo", {"responsavel": nome})
		frappe.delete_doc("Responsavel", nome, force=True, ignore_permissions=True)
	for email in frappe.get_all("User", filters={"name": ["like", f"%@{DOMINIO}"]}, pluck="name"):
		frappe.db.delete("Sessions", {"user": email})
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	frappe.db.commit()


def sid_de(usuario):
	"""Sessão criada em processo: não depende da senha de ninguém."""
	import frappe
	import frappe.app
	from frappe.sessions import Session, generate_csrf_token
	from werkzeug.test import EnvironBuilder

	frappe.local.request = frappe.app.Request(EnvironBuilder(path="/", headers={"Host": SITE}).get_environ())
	sessao = Session(user=usuario, resume=False, full_name=usuario, user_type="System User")
	frappe.local.session_obj = sessao
	generate_csrf_token()
	frappe.db.commit()
	frappe.local.request = None
	frappe.set_user("Administrator")
	return sessao.sid


def _banco():
	"""O navegador gravou em outra transação: sem rollback, a leitura vem do snapshot velho."""
	import frappe

	frappe.db.rollback()
	return frappe


# ---------------------------------------------------------------------------
# InfinitePay e Evolution falsas
# ---------------------------------------------------------------------------


class InfinitePayFalsa:
	def __init__(self):
		self.chamadas = []

	def __call__(self, url, json=None, **kwargs):
		import frappe
		from frappe.utils import flt

		from gris.api.financeiro.infinitepay_checkout import INFINITEPAY_PAYMENT_CHECK_URL
		from gris.financeiro.doctype.cobranca_infinitepay.cobranca_infinitepay import (
			INFINITEPAY_CHECKOUT_URL,
		)

		self.chamadas.append(url)
		resposta = MagicMock()
		resposta.raise_for_status.return_value = None
		if url == INFINITEPAY_CHECKOUT_URL:
			resposta.json.return_value = {"checkout_url": f"https://checkout.example.com/{json['order_nsu']}"}
			return resposta
		if url == INFINITEPAY_PAYMENT_CHECK_URL:
			centavos = sum(
				int(q) * round(flt(p) * 100)
				for q, p in frappe.db.sql(
					"select quantidade, preco from `tabItem Cobranca Infinitepay` where parent = %s",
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
		raise AssertionError(f"chamada HTTP inesperada: {url}")


class _RequisicaoFalsa:
	host = SITE
	method = "POST"

	def __init__(self, payload):
		self.payload = payload

	def get_data(self, *, as_text=False):
		return json.dumps(self.payload)


def _handle(frappe):
	original = frappe.db.get_single_value

	def handle(doctype, campo, *a, **k):
		if doctype == "Configuracao infinitepay" and campo == "handle":
			return "handle-falso-e2e"
		return original(doctype, campo, *a, **k)

	return handle


def emitir_em_processo(participante, origem):
	"""O checkout que a InfinitePay criaria: o clique no navegador reaproveita esta cobrança."""
	import frappe

	from gris.api.atividades import cobranca

	falsa = InfinitePayFalsa()
	with (
		patch("requests.post", side_effect=falsa),
		patch("frappe.enqueue"),
		patch.object(frappe.db, "get_single_value", side_effect=_handle(frappe)),
	):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		emitida = cobranca.emitir_para_participante(participante, origem)
		frappe.db.commit()
	return emitida


def webhook_duas_vezes(cobranca_nome):
	"""O webhook como a InfinitePay manda, repetido: o segundo não pode duplicar nada."""
	import frappe

	from gris.api.financeiro.infinitepay_checkout import webhook_infinitepay

	falsa = InfinitePayFalsa()
	respostas = []
	with (
		patch("requests.post", side_effect=falsa),
		patch("frappe.enqueue"),
		patch.object(frappe.db, "get_single_value", side_effect=_handle(frappe)),
	):
		for _ in range(2):
			frappe.db.rollback()
			frappe.local.request = _RequisicaoFalsa(
				{
					"order_nsu": cobranca_nome,
					"transaction_nsu": f"tx-{cobranca_nome}",
					"invoice_slug": "slug-e2e",
					"receipt_url": RECIBO,
				}
			)
			try:
				respostas.append(webhook_infinitepay())
			finally:
				frappe.local.request = None
			frappe.db.commit()
	checa("webhook duas vezes: as duas respondem ok", [r.get("ok") for r in respostas], [True, True])


class _Evolution(BaseHTTPRequestHandler):
	recebidas: ClassVar[list] = []

	def do_POST(self):
		_Evolution.recebidas.append(self.path)
		self.send_response(201)
		self.end_headers()
		self.wfile.write(b"{}")

	do_GET = do_POST

	def log_message(self, *args):
		pass


def rodar_job(atividade, assunto_esperado):
	"""O job da janela, só para esta atividade: o que ele põe na fila é conferido e apagado
	antes do commit (nada fica para um worker mandar), e o status novo é gravado."""
	import frappe

	from gris.api.atividades import mensagens

	servidor = HTTPServer(("127.0.0.1", 0), _Evolution)
	threading.Thread(target=servidor.serve_forever, daemon=True).start()
	evolution = {
		"url_api": f"http://127.0.0.1:{servidor.server_port}",
		"api_key": "e2e",
		"nome_instancia": "e2e",
	}
	config = {**mensagens.configuracoes(), "grupo_financeiro_whatsapp": GRUPO_FINANCEIRO}
	try:
		with (
			patch("gris.utils.whatsapp._get_config", return_value=evolution),
			patch.object(mensagens, "configuracoes", return_value=config),
			patch("frappe.enqueue") as enqueue,
		):
			frappe.set_user("Administrator")
			feito = mensagens.processar_atividade(atividade)
			logs = frappe.get_all(
				"Log de Mensagem",
				filters={"referencia_name": atividade, "assunto": assunto_esperado},
				fields=["name", "destinatario_nome", "destinatario_numero", "status", "conteudo"],
			)
			checa("job: nenhum outro job enfileirado", enqueue.called, False)
		frappe.db.delete("Log de Mensagem", {"referencia_name": atividade})
		frappe.db.commit()
	finally:
		servidor.shutdown()
	checa("job: nada chegou à Evolution falsa", _Evolution.recebidas, [])
	return feito, logs


# ---------------------------------------------------------------------------
# Navegador
# ---------------------------------------------------------------------------


ANONIMIZAR_JS = """([secao, proibidos, trocas, dominio]) => {
	const problemas = [];
	document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = 'none'));
	const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
	trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
	trocar('.portal-user-trigger__name', 'Pessoa Exemplo');
	trocar('.portal-user-trigger__email', 'pessoa@exemplo.teste');
	document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
	document.querySelectorAll('.ap-publica__logo').forEach((e) => (e.src = '/assets/gris/images/icons/logo_gris.png'));
	document.querySelectorAll('.ap-contato').forEach((e) => { if (e.lastChild) e.lastChild.nodeValue = ' Administrativo Exemplo · (11) 90000-0000'; });
	// Seções reais dos chips e opções reais dos combobox (coordenação, destino do repasse).
	document.querySelectorAll('[data-pg-secao],[data-secao-chip],#cal-f-chips [data-secao]').forEach((b) => {
		const s = b.dataset.pgSecao || b.dataset.secaoChip || b.dataset.secao;
		if (s !== secao && s !== 'Diretoria') b.remove();
	});
	document.querySelectorAll('.atv-chips__linha, .cal-chips__linha').forEach((l) => {
		if (!l.querySelector('[data-pg-secao],[data-secao-chip],[data-secao]')) l.remove();
	});
	document.querySelectorAll('#atv-f-coord [role=option], #fin-destino [role=option]').forEach((o) => {
		if (o.dataset.value && !o.textContent.includes('Exemplo')) o.remove();
	});
	document.querySelectorAll('#atv-f-coord [role=group], #fin-destino [role=group]').forEach((g) => {
		if (!g.querySelector('[role=option]')) g.remove();
	});
	const tiradas = new Set();
	document.querySelectorAll('.fatv-linha').forEach((l) => {
		if (!l.textContent.includes('Exemplo')) {
			tiradas.add(l.closest('[role=tabpanel]'));
			l.remove();
		}
	});
	const linhasDa = (chave) => {
		const aba = document.querySelector(`[data-fatv-aba="${chave}"]`);
		const painel = aba && document.getElementById(aba.getAttribute('aria-controls'));
		return { painel, linhas: painel ? [...painel.querySelectorAll('.fatv-linha')] : [] };
	};
	document.querySelectorAll('[data-fatv-aba]').forEach((aba) => {
		const c = aba.querySelector('.fatv-contagem');
		if (c) c.textContent = String(linhasDa(aba.dataset.fatvAba).linhas.length);
	});
	// Os cartões do topo somam as atividades reais também: refaz pelas linhas que ficaram.
	const valor = (l, rotulo) => Number((l.querySelector(`[data-label="${rotulo}"]`)?.textContent || '').replace(/[^\\d,]/g, '').replace(',', '.')) || 0;
	const curta = (v) => 'R$ ' + Math.round(v).toLocaleString('pt-BR');
	const cartoes = [...document.querySelectorAll('.fatv-cartao')];
	const fin = linhasDa('finalizadas');
	if (cartoes[2] && tiradas.has(fin.painel)) {
		cartoes[2].querySelector('.fatv-grande').textContent = String(fin.linhas.length);
		cartoes[2].querySelector('.fatv-meta').textContent = curta(fin.linhas.reduce((t, l) => t + valor(l, 'Repassado'), 0)) + ' repassados';
	}
	const rec = linhasDa('recebendo');
	if (cartoes[0] && tiradas.has(rec.painel)) {
		cartoes[0].querySelector('.fatv-grande').textContent = curta(rec.linhas.reduce((t, l) => t + valor(l, 'Arrecadado'), 0));
		cartoes[0].querySelector('.fatv-meta').textContent = `${rec.linhas.length} ${rec.linhas.length === 1 ? 'atividade' : 'atividades'}`;
	}
	if (cartoes[1] && (tiradas.has(rec.painel) || tiradas.has(linhasDa('a_finalizar').painel))) {
		problemas.push('cartão A repassar soma atividade real escondida');
	}
	// O mapa embutido é bloqueado no navegador do teste: no print fica o espaço vazio.
	document.querySelectorAll('.atv-mapa iframe').forEach((f) => (f.style.visibility = 'hidden'));
	const pares = Object.entries(trocas).sort((a, b) => b[0].length - a[0].length);
	const re = new RegExp('[\\\\w.-]+@' + dominio.replace(/\\./g, '\\\\.'), 'g');
	const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
	while (w.nextNode()) {
		let v = w.currentNode.nodeValue;
		for (const [real, ficticio] of pares) v = v.split(real).join(ficticio);
		for (const real of proibidos) v = v.split(real).join('Exemplo');
		v = v.replace(re, 'pessoa@exemplo.teste');
		if (v !== w.currentNode.nodeValue) w.currentNode.nodeValue = v;
	}
	// O valor original fica guardado: o print não pode mudar o que o formulário vai gravar.
	document.querySelectorAll('input[type=text], input:not([type]), textarea').forEach((i) => {
		let v = i.value || '';
		for (const [real, ficticio] of pares) v = v.split(real).join(ficticio);
		if (v !== i.value) {
			i.dataset.e2eValor = i.value;
			i.value = v;
		}
	});
	return problemas;
}"""


class Tela:
	def __init__(self, browser, sid, viewport, prints, prefixo=""):
		self.contexto = browser.new_context(
			viewport=viewport, service_workers="block", has_touch=True, accept_downloads=True
		)
		if sid:
			self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		# O Google fica no servidor: o navegador do teste não chama nada dele (nem o mapa).
		for padrao in ("**://*.google.com/**", "**://*.googleapis.com/**", "**://*.gstatic.com/**"):
			self.contexto.route(padrao, lambda r: r.abort())
		self.contexto.route("**://*.infinitepay.io/**", lambda r: r.abort())
		self.contexto.route("https://checkout.example.com/**", self._checkout)
		self.retorno = ""
		self.page = self.contexto.new_page()
		self.page.on("pageerror", lambda erro: falhas.append(f"erro de JS na página: {erro}"))
		self.celular = viewport["width"] < 768
		self.prints = prints
		self.prefixo = prefixo

	def _checkout(self, rota):
		rota.fulfill(
			status=200,
			content_type="text/html; charset=utf-8",
			body=f"""<!doctype html><html lang="pt-BR"><meta name="viewport" content="width=device-width">
			<body style="font-family:system-ui;padding:24px;max-width:420px;margin:auto">
			<p style="color:#666">Checkout simulado (teste E2E)</p>
			<a id="voltar" href="{self.retorno}" style="display:block;padding:14px;background:#111;color:#fff;
			text-align:center;border-radius:8px;text-decoration:none">Pagar</a></body></html>""",
		)

	def abrir(self, rota):
		resposta = self.page.goto(f"{BASE}{rota}", wait_until="networkidle")
		self.page.wait_for_timeout(300)
		return resposta

	def anonimizar(self):
		for problema in self.page.evaluate(ANONIMIZAR_JS, [SECAO, proibidos, trocas, DOMINIO]) or []:
			falhas.append(f"anonimização: {problema}")
		self.page.wait_for_timeout(150)

	def foto(self, nome, alvo="main"):
		if not self.prints:
			return
		self.page.mouse.move(0, 0)
		self.anonimizar()
		# O logo trocado precisa ter carregado: senão o print sai com o texto alternativo.
		# Só as imagens do próprio site: as do Google estão bloqueadas de propósito.
		quebradas = "[...document.images].filter((i) => i.src.startsWith(location.origin) && i.loading !== 'lazy' && !(i.complete && i.naturalWidth > 0)).map((i) => i.src)"
		try:
			self.page.wait_for_function(f"({quebradas}).length === 0", timeout=10000)
		except Exception:
			falhas.append(f"print {nome}: imagem quebrada {self.page.evaluate(quebradas)}")
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{self.prefixo}{nome}-{sufixo}.png"
		local = self.page.locator("body" if alvo == "tela" else alvo).first
		visivel = local.inner_text()
		for termo in (*proibidos, *trocas):
			if termo in visivel:
				falhas.append(f"print {caminho.name} mostraria {termo!r}")
		if alvo == "tela":
			self.page.screenshot(path=str(caminho))
		else:
			self.page.evaluate(
				"""() => document.querySelectorAll('body *').forEach((e) => {
					if (getComputedStyle(e).position === 'sticky') {
						e.style.setProperty('position', 'static');
						e.dataset.e2eSticky = '1';
					}
				})"""
			)
			local.screenshot(path=str(caminho))
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = ''));
				document.querySelectorAll('[data-e2e-valor]').forEach((i) => {
					i.value = i.dataset.e2eValor;
					delete i.dataset.e2eValor;
				});
				document.querySelectorAll('[data-e2e-sticky]').forEach((e) => {
					e.style.removeProperty('position');
					delete e.dataset.e2eSticky;
				});
			}"""
		)
		print(f"  print: {caminho.name}")

	def fechar(self):
		self.contexto.close()


def _esperar(page, metodo, acao, timeout=30000):
	with page.expect_response(lambda r: metodo in r.url, timeout=timeout) as info:
		acao()
	resposta = info.value
	corpo = resposta.json() if resposta.ok else {}
	return resposta, corpo.get("message")


def _abrir_cartao(page, cartao):
	page.locator(f"#{cartao} [data-editar-cartao]").first.click()
	page.wait_for_selector(f"#{cartao}[data-editando]")


def _salvar_confirmando(page, cartao):
	"""Salva o cartão; se a prévia trouxer avisos (Métodos, feriado...), confirma no próprio cartão."""
	page.locator(f"#{cartao} [data-cartao-salvar]").click()
	page.wait_for_function(
		"""(id) => {
			const c = document.getElementById(id);
			const aviso = c.querySelector('[data-cartao-aviso]');
			return !c.hasAttribute('data-editando') || (aviso && !aviso.hidden && c.getAttribute('aria-busy') !== 'true');
		}""",
		arg=cartao,
		timeout=20000,
	)
	if page.locator(f"#{cartao}[data-editando]").count():
		page.locator(f"#{cartao} [data-cartao-salvar]").click()
	page.wait_for_selector(f"#{cartao}:not([data-editando])", timeout=20000)
	page.wait_for_timeout(200)


def _texto(page, seletor):
	return " ".join(page.locator(seletor).first.inner_text().split())


def _csrf(page):
	return page.evaluate("() => (window.frappe && frappe.csrf_token) || ''")


def _escolher(page, select_id, texto):
	"""Select do Basecoat: abre o gatilho e clica a opção pelo texto."""
	page.locator(f"#{select_id}-trigger").click()
	page.locator(f"#{select_id} [role=option]", has_text=texto).first.click()


def _sem_rolagem_lateral(t, rotulo):
	if t.celular:
		verdade(
			f"celular: {rotulo} sem rolagem lateral",
			t.page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
		)


# ------------------------------------------------------------- 1. criar a atividade


def criar_no_calendario(t, ctx):
	etapa("1a. quem edita o calendário cria a atividade no /calendario")
	from frappe.utils import add_days, getdate

	page = t.page
	t.abrir("/calendario")
	page.locator('[data-acao="nova"]').first.click()
	page.wait_for_selector("#cal-f-nome", state="visible")
	page.fill("#cal-f-nome", ctx["titulo"])
	ini = str(add_days(getdate(), 20))
	fim = str(add_days(getdate(), 22))
	page.evaluate(
		"""([ini, fim]) => {
			document.querySelector('#cal-f-ini').value = ini;
			document.querySelector('#cal-f-fim').value = fim;
			document.querySelector('#cal-f-hi').value = '07:30';
			document.querySelector('#cal-f-hf').value = '16:00';
		}""",
		[ini, fim],
	)
	page.locator(f'#cal-f-chips [data-secao="{SECAO}"]').click()
	page.fill("#cal-f-local", "")
	t.foto("01-criar-no-calendario", "#cal-dlg .cal-dlg__caixa")
	_esperar(page, "salvar_atividade", lambda: page.locator('#cal-dlg [data-acao="revisar"]').click())
	page.wait_for_selector('#cal-dlg [data-acao="confirmar"]', state="visible", timeout=15000)
	_, r = _esperar(
		page, "salvar_atividade", lambda: page.locator('#cal-dlg [data-acao="confirmar"]').click()
	)
	verdade("calendário: atividade criada", r and r.get("ok") is not False)
	frappe = _banco()
	nomes = frappe.get_all(
		"Calendario", filters={"atividade": ctx["titulo"], "owner": ctx["agenda"]}, pluck="name"
	)
	checa("uma atividade criada pelo navegador", len(nomes), 1)
	ctx["atividade"] = nomes[0] if nomes else None
	checa(
		"criada com a seção e sem cobrança",
		frappe.db.get_value("Calendario", ctx["atividade"], ["tem_participantes", "tem_cobranca"]),
		(1, 0),
	)


def endereco_coordenacao_cobranca(t, ctx):
	etapa("1b. página da atividade: endereço (Google de verdade), coordenação e cobrança")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}")
	# Cada cartão de Dados gerais tem o próprio lápis e grava sozinho, sem recarregar.
	_abrir_cartao(page, "atv-local")
	campo = page.locator("#atv-f-endereco")
	campo.fill("")
	with page.expect_response(lambda r: "sugerir_enderecos" in r.url, timeout=20000) as info:
		campo.type(BUSCA_ENDERECO, delay=40)
	page.wait_for_timeout(1200)
	corpo = info.value.json().get("message") or {}
	verdade("Google: sugestões de verdade", corpo.get("ok") and corpo.get("sugestoes"))
	page.wait_for_selector(".atv-sugestao[data-lugar]", timeout=15000)
	_, detalhe = _esperar(
		page, "detalhar_endereco", lambda: page.locator(".atv-sugestao[data-lugar]").first.click()
	)
	page.wait_for_selector("#atv-f-endereco-escolhido", state="visible", timeout=15000)
	lugar = (detalhe or {}).get("lugar") or {}
	for chave, ficticio in (
		("endereco", "Estrada Exemplo, 1000 - Cidade Exemplo - SP"),
		("nome", "Parque Exemplo"),
		("cidade", "Cidade Exemplo"),
	):
		if lugar.get(chave) and "Exemplo" not in lugar[chave]:
			trocas[lugar[chave]] = ficticio
	for real in (page.locator("#atv-f-endereco").input_value(), page.locator("#atv-f-local").input_value()):
		if real and "Exemplo" not in real:
			trocas.setdefault(real, "Parque Exemplo")
	t.foto("02-editar-dados-gerais", "#atv-local")
	_salvar_confirmando(page, "atv-local")

	_abrir_cartao(page, "atv-c-coord")
	page.locator("#atv-f-coord-trigger").click()
	busca = page.locator("#atv-f-coord-popover input[type=text]")
	busca.fill("Marina Exemplo")
	page.locator("#atv-f-coord [role=option]", has_text="Marina Exemplo").first.click()
	page.keyboard.press("Escape")
	page.wait_for_timeout(200)
	_salvar_confirmando(page, "atv-c-coord")

	_abrir_cartao(page, "atv-c-sobre")
	page.fill("#atv-f-ponto", "Sede Exemplo, sáb 7h · retorno seg 16h")
	page.fill("#atv-f-descricao", "Três dias de acampamento. Trazer saco de dormir, lanterna e cantil.")
	_salvar_confirmando(page, "atv-c-sobre")

	# "Nesta atividade": ligar grava na hora e recarrega a página (as abas mudam).
	if not page.locator("#atv-f-participantes input").is_checked():
		with page.expect_navigation(timeout=30000):
			page.locator("#atv-f-participantes").click()
		page.wait_for_load_state("networkidle")
	with page.expect_navigation(timeout=30000):
		page.locator("#atv-f-cobranca").click()
	page.wait_for_load_state("networkidle")

	frappe = _banco()
	cal = frappe.db.get_value(
		"Calendario",
		ctx["atividade"],
		["latitude", "longitude", "place_id", "endereco", "tem_cobranca"],
		as_dict=True,
	)
	verdade("endereço com coordenadas do Google", cal.latitude and cal.longitude and cal.place_id)
	checa("cobrança ligada", cal.tem_cobranca, 1)
	checa(
		"coordenação",
		frappe.get_all("Calendario Coordenador", filters={"parent": ctx["atividade"]}, pluck="associado"),
		[ctx["coordenadora"]],
	)
	checa(
		"Financeiro da Atividade em rascunho",
		frappe.db.get_value("Financeiro da Atividade", ctx["atividade"], "status"),
		"Rascunho",
	)

	# A rota da sede vai para a fila no save; o dev.gris não tem worker, então roda aqui.
	from gris.api.atividades.mapas import calcular_rota_da_sede

	rota = calcular_rota_da_sede(ctx["atividade"])
	frappe.db.commit()
	anonimizar_google(ctx["atividade"])
	t.abrir(f"/calendario/atividades/{ctx['atividade']}")
	if rota.get("ok") or not cota_de_rotas_esgotada():
		verdade(f"Google: rota da sede ({rota})", rota.get("ok"))
		dist = frappe.db.get_value("Calendario", ctx["atividade"], ["distancia_sede_km", "duracao_sede_min"])
		verdade(f"distância e tempo gravados {dist}", dist and dist[0] and dist[1])
		verdade("página mostra km e min a partir da sede", "a partir da sede" in _texto(page, "#atv-local"))
	else:
		checa("sem a rota: nada de distância inventada", rota.get("ok"), False)
	t.foto("03-dados-gerais")


# --------------------------------------------------------- 2. coordenação prepara


def gerar_participantes(t, ctx):
	etapa("2a. coordenação gera os participantes")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=participantes")
	page.wait_for_selector('#atv-participantes [data-acao="gerar"]', timeout=20000)
	verdade("aba oferece gerar a partir das seções", "Gerar" in _texto(page, "#atv-participantes"))
	t.foto("04-gerar-participantes")
	# Na primeira vez gera direto (não há lista para comparar); depois, "Atualizar" pede confirmação.
	_esperar(
		page,
		"gerar_participantes",
		lambda: page.locator('#atv-participantes [data-acao="gerar"]').first.click(),
	)
	if t.celular:
		page.wait_for_selector("#atv-participantes .atv-lista-pessoas li", timeout=15000)
		checa("5 pessoas na lista", page.locator("#atv-participantes .atv-lista-pessoas li").count(), 5)
	else:
		page.wait_for_selector("#atv-participantes .atv-tabela tbody tr", timeout=15000)
		checa("5 pessoas na lista", page.locator("#atv-participantes .atv-tabela tbody tr").count(), 5)
	_sem_rolagem_lateral(t, "participantes")
	t.foto("05-participantes")
	frappe = _banco()
	linhas = frappe.get_all(
		"Participante da Atividade",
		filters={"atividade": ctx["atividade"], "removido": 0},
		fields=["name", "pessoa", "categoria", "adulto"],
	)
	adultos = sorted(x.pessoa for x in linhas if x.adulto)
	checa(
		"adulto pela categoria (Marina e Sara)",
		adultos,
		sorted([ctx["coordenadora"], ctx["pessoas"]["sara"]]),
	)
	ctx["linhas"] = {x.pessoa: x.name for x in linhas}


def plano_de_seguranca(t, ctx):
	etapa("2b. coordenação monta o plano de segurança (serviços e rotas do Google de verdade)")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=seguranca")
	page.wait_for_selector("#atv-seguranca .seg-emergencia", timeout=20000)
	page.locator("#seg-nav .seg-nav__item[data-secao=servicos]").click()
	page.wait_for_selector("#seg-servicos [data-seg=buscar]", timeout=10000)
	r, corpo = _esperar(
		page, "buscar_servicos", lambda: page.locator("#seg-servicos [data-seg=buscar]").first.click(), 120000
	)
	checa("buscar_servicos: HTTP", r.status, 200)
	verdade(f"Google: serviços encontrados ({(corpo or {}).get('erro')})", corpo and corpo.get("ok"))
	page.wait_for_function(
		"() => document.querySelectorAll('#seg-servicos .seg-lista > li').length > 0", timeout=20000
	)
	frappe = _banco()
	plano = frappe.get_doc("Plano de Seguranca", ctx["atividade"])
	tipos = sorted({s.tipo for s in plano.servicos})
	verdade(f"serviços de vários tipos {tipos}", len(plano.servicos) >= 3 and len(tipos) >= 2)
	com_rota = [s for s in plano.servicos if s.duracao_min]
	if com_rota or not cota_de_rotas_esgotada():
		verdade(
			f"rotas de carro calculadas uma a uma ({len(com_rota)} de {len(plano.servicos)})",
			len(com_rota) >= 1,
		)
	else:
		verdade(
			"sem rotas: distância em linha reta e o aviso na busca",
			all(x.distancia_km for x in plano.servicos) and (corpo or {}).get("aviso"),
		)
	from gris.api.atividades.seguranca import hospital_mais_proximo

	referencia = hospital_mais_proximo([x.as_dict() for x in plano.servicos])
	verdade("hospital de referência: o mais próximo", referencia and referencia.get("tipo") == "Hospital")
	anonimizar_google(ctx["atividade"])
	t.foto("06-servicos-proximos", "#seg-servicos")

	page.locator("#seg-nav .seg-nav__item[data-secao=checklist]").click()
	page.wait_for_selector("#seg-checklist .seg-checklist > li", timeout=10000)
	primeiro = page.locator("#seg-checklist .seg-checklist > li").first
	_esperar(page, "responder_item", lambda: primeiro.locator("[data-valor=Sim]").click())

	page.locator("#seg-nav .seg-nav__item[data-secao=transporte]").click()
	page.wait_for_selector("#seg-transporte", timeout=10000)
	descricao = page.locator("#seg-transporte_descricao")
	if descricao.count():
		descricao.fill("Carros das famílias, saída da sede.")
		_esperar(
			page, "salvar_campos", lambda: page.locator("#seg-transporte").click(position={"x": 5, "y": 5})
		)

	page.locator("#seg-nav .seg-nav__item[data-secao=resumo]").click()
	page.wait_for_selector("#atv-seguranca a.seg-pdf", state="attached", timeout=10000)
	_sem_rolagem_lateral(t, "segurança")
	t.foto("07-plano-de-seguranca")
	href = page.locator("#atv-seguranca a.seg-pdf").first.get_attribute("href")
	pdf = page.request.get(f"{BASE}{href}")
	checa("PDF do plano: status", pdf.status, 200)
	verdade("PDF do plano: assinatura", pdf.body()[:4] == b"%PDF")


def oficio(t, ctx):
	etapa("2c. coordenação emite o ofício (PDF) a partir da página")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=oficios")
	page.locator("#atv-oficios a", has_text="Novo ofício").first.click()
	page.wait_for_selector(".ofp-modelo", timeout=20000)
	page.locator(".ofp-modelo", has_text="Comunicação à segurança pública").click()
	page.wait_for_selector("#ofp-form [data-campo=qtd_jovens]", timeout=20000)
	checa(
		"ofício: crianças e jovens (Ana, Bruno e Carla)",
		page.locator("[data-campo=qtd_jovens] input").input_value(),
		"3",
	)
	checa(
		"ofício: adultos (Marina e Sara)", page.locator("[data-campo=qtd_adultos] input").input_value(), "2"
	)
	with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
		page.fill("#ofp-d-nome", "Fulano Exemplo")
	page.fill("#ofp-d-cargo", "Administração do parque")
	with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
		page.fill("#ofp-d-entidade", "Prefeitura Exemplo")
	if page.locator("#ofp-signatarios li").count() == 0:
		page.locator("#ofp-bloco-signatarios > summary").click()
		page.locator("#ofp-add-signatario > button").click()
		with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
			page.locator("#ofp-add-signatario [role=option]:not([data-value=''])").first.click()
	page.wait_for_timeout(400)
	t.foto("08-oficio")
	# no celular as ações ficam na barra flutuante (.ofp-barra), não no cabeçalho
	page.locator("[data-acao=emitir]:visible").first.click()
	page.wait_for_selector("#ofp-dlg-emitir[open] #ofp-confirmar-emitir", timeout=15000)
	verdade("ofício: sem pendência para emitir", page.locator("#ofp-confirmar-emitir").is_enabled())
	with page.expect_navigation(timeout=90000):
		page.locator("#ofp-confirmar-emitir").click()
	page.wait_for_selector(".ofp-ficha", timeout=20000)
	ctx["oficio"] = page.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
	href = page.locator("a[download]", has_text="Baixar PDF").get_attribute("href")
	pdf = page.request.get(f"{BASE}{href}")
	checa("ofício: PDF HTTP", pdf.status, 200)
	verdade("ofício: PDF baixado", pdf.body()[:4] == b"%PDF")
	google_docs_simulado(ctx)


def google_docs_simulado(ctx):
	"""O mesmo ofício no Google Docs, em processo e com o Drive simulado."""
	import frappe

	from gris.api.google_workspace import oficio_drive
	from gris.api.oficios import api as oficios

	_banco()
	drive = MagicMock()
	drive.files.return_value.copy.return_value.execute.return_value = {"id": "1DocDoOficioExemploABCDEF"}
	docs = MagicMock()
	docs.documents.return_value.get.return_value.execute.return_value = {
		"body": {"content": [{"endIndex": 2}]}
	}
	frappe.set_user(ctx["coord_user"])
	try:
		with (
			patch.object(oficio_drive, "_timbrado_id", return_value="1TimbradoExemploABCDEFGHIJ"),
			patch.object(oficio_drive, "_pasta_id", return_value="1PastaExemploABCDEFGHIJKL"),
			patch.object(oficio_drive, "_get_google_drive_service", return_value=drive),
			patch.object(oficio_drive, "_get_docs_service", return_value=docs),
			patch.object(oficio_drive, "_execute_with_retry", side_effect=lambda fn: fn()),
		):
			r = oficios.exportar_google_docs(ctx["oficio"])
		frappe.db.commit()
	finally:
		frappe.set_user("Administrator")
	checa("ofício no Google Docs (Drive simulado)", r.get("ok"), True)


def _valor(page, categoria, digitos):
	linha = page.locator(".pg-cat", has_text=categoria)
	_esperar(page, "salvar_cobranca", lambda: linha.locator(".currency-input__display").fill(digitos))
	page.wait_for_timeout(250)


def _data(page, raiz, dia, hora):
	with page.expect_response(lambda r: "salvar_cobranca" in r.url, timeout=20000):
		page.evaluate(
			"""([raiz, dia, hora]) => {
				document.querySelector(`${raiz}-hora`).value = hora;
				const d = document.querySelector(`${raiz}-dia`);
				d.value = dia;
				d.querySelector('input[type=hidden]').dispatchEvent(new Event('change', { bubbles: true }));
			}""",
			[raiz, dia, hora],
		)
	page.wait_for_timeout(250)


def configurar_cobranca(t, ctx):
	etapa("2d. coordenação configura e agenda a cobrança")
	from frappe.utils import add_days, getdate

	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=pagamentos")
	page.wait_for_selector("#pg-form:not([hidden]) .pg-cat", timeout=20000)
	_valor(page, "Beneficiário", "18000")
	_valor(page, "Escotista", "9000")
	_data(page, "#pg-inicio", str(add_days(getdate(), 1)), "08:00")
	_data(page, "#pg-limite", str(add_days(getdate(), 10)), "23:59")
	verdade("resumo: previsto R$ 720", "R$ 720" in _texto(page, "#pg-resumo"))
	_sem_rolagem_lateral(t, "pagamentos")
	t.foto("09-configurar-cobranca")
	_esperar(page, "salvar_cobranca", lambda: page.locator("#pg-revisar").click())
	page.wait_for_selector("#atv-dlg .pg-plano", timeout=15000)
	dialogo = _texto(page, "#atv-dlg [data-passo=dinamico]")
	verdade("confirmação: abre em e fecha em", "Abre em" in dialogo and "Fecha em" in dialogo)
	# Joana (Ana e Bruno), Sara (ela e a Carla) e Marina: três mensagens.
	verdade("confirmação: 3 mensagens no WhatsApp", "3 mensagens no WhatsApp" in dialogo)
	t.foto("10-agendar", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(
		page, "salvar_cobranca", lambda: page.locator('#atv-dlg [data-pg-acao="confirmar"]').click()
	)
	checa("cobrança agendada", r and r.get("status"), "Agendado")
	page.wait_for_selector("#pg-vista:not([hidden]) .pg-numeros", timeout=15000)


# ----------------------------------------------------------- 3. o job abre a janela


def abrir_janela(ctx):
	etapa("3. job da janela abre o pagamento (em processo)")
	import frappe
	from frappe.utils import now_datetime

	from gris.api.atividades import mensagens

	_banco()
	# O relógio chegou ao início do pagamento.
	frappe.db.set_value(
		"Financeiro da Atividade",
		ctx["atividade"],
		"inicio_pagamento",
		now_datetime() - timedelta(minutes=5),
		update_modified=False,
	)
	feito, logs = rodar_job(ctx["atividade"], mensagens.ASSUNTO[mensagens.ABERTURA])
	checa(
		"abertura: status Recebendo",
		frappe.db.get_value("Financeiro da Atividade", ctx["atividade"], "status"),
		"Recebendo",
	)
	checa("abertura: uma mensagem por família", feito["abertura"], 3)
	checa(
		"abertura: quem recebe",
		sorted(x.destinatario_nome for x in logs),
		["Joana Exemplo", "Marina Exemplo", "Sara Exemplo"],
	)
	da_sara = next((x.conteudo for x in logs if x.destinatario_nome == "Sara Exemplo"), "")
	verdade(
		"abertura: Sara e Carla na mesma mensagem", "Carla Exemplo" in da_sara and "Sara Exemplo" in da_sara
	)
	verdade(
		"abertura: link do Gris, nunca o da InfinitePay", all("/atividade/pagar/" in x.conteudo for x in logs)
	)
	feito, _ = rodar_job(ctx["atividade"], mensagens.ASSUNTO[mensagens.ABERTURA])
	checa("abertura: rodar de novo não manda", feito["abertura"], 0)


# --------------------------------------------------------- 4. pagar pelo token


def pagar_pelo_link(browser, ctx, prints, viewport, quem, pessoa, tag):
	import frappe

	from gris.api.atividades import pagamento_publico

	_banco()
	token = pagamento_publico.obter_token("Responsavel", ctx[quem])
	frappe.db.commit()
	participante = ctx["linhas"][ctx["pessoas"][pessoa]]
	t = Tela(browser, "", viewport, prints, ctx["prefixo"])
	page = t.page
	try:
		rota = f"/atividade/pagar/{token}"
		resposta = t.abrir(rota)
		checa(f"{tag}: link sem login 200", resposta.status, 200)
		cartoes = _texto(page, "#ap-cartoes")
		if quem == "sara_resp":
			verdade(
				"Sara (adulta e responsável) paga ela e a Carla no mesmo link",
				"Sara Exemplo" in cartoes and "Carla Exemplo" in cartoes,
			)
		else:
			verdade("Joana vê Ana e Bruno", "Ana Exemplo" in cartoes and "Bruno Exemplo" in cartoes)
			verdade("outra família não aparece", "Carla" not in cartoes and "Sara" not in cartoes)
		botao = page.locator(f'[data-ap-pagar="{participante}"]')
		if t.celular:
			caixa = botao.bounding_box()
			verdade(f"{tag}: alvo de toque ≥ 44 px", caixa and caixa["height"] >= 44)
		_sem_rolagem_lateral(t, "link de pagamento")
		t.foto(f"{tag}-a-link", ".ap-publica")

		emitida = emitir_em_processo(participante, rota)
		t.retorno = f"{BASE}{rota}?pago={participante}"
		with page.expect_navigation(url="https://checkout.example.com/**", timeout=20000):
			botao.click()
		checa(f"{tag}: checkout reaproveita a cobrança", page.url, emitida["link"])
		page.locator("#voltar").click()
		page.wait_for_selector("#ap-confirmando:not([hidden])", timeout=10000)
		webhook_duas_vezes(emitida["cobranca"])
		page.wait_for_url("**confirmado=**", timeout=30000)
		page.wait_for_selector("#ap-pago", timeout=10000)
		page.wait_for_timeout(400)
		verdade(f"{tag}: Pagamento confirmado!", "Pagamento confirmado!" in _texto(page, "#ap-pago"))
		checa(
			f"{tag}: comprovante",
			page.locator("#ap-pago a", has_text="Abrir comprovante").get_attribute("href"),
			RECIBO,
		)
		t.foto(f"{tag}-b-pago", ".ap-publica")
	finally:
		t.fechar()
	ctx.setdefault("cobrancas", []).append(emitida["cobranca"])
	frappe = _banco()
	checa(
		f"{tag}: participante Pago",
		frappe.db.get_value("Participante da Atividade", participante, "status_pagamento"),
		"Pago",
	)
	checa(
		f"{tag}: um crédito COBIP no extrato",
		frappe.db.count("Transacao Extrato Geral", {"name": f"COBIP-{emitida['cobranca']}"}),
		1,
	)


# --------------------------------------------- 5. responsável com login emprestado


def responsavel_com_login_emprestado(browser, ctx, prints, viewport):
	"""/responsavel/atividades renderizada como a Joana, com o login de um responsável real
	emprestado numa transação desfeita; o HTML vai para o navegador por page.route."""
	etapa("5. responsável logada (login emprestado, transação desfeita)")
	import frappe
	import frappe.app
	from frappe.website.serve import get_response
	from werkzeug.test import EnvironBuilder

	frappe.db.rollback()
	emprestado = frappe.db.sql(
		"""select u.name, u.full_name from tabUser u
		join `tabHas Role` r on r.parent = u.name and r.role = 'Responsavel'
		where u.enabled = 1 and u.name not like %s order by u.creation limit 1""",
		(f"%@{DOMINIO}",),
		as_dict=True,
	)
	if not emprestado:
		falhas.append("nenhum usuário com o papel Responsavel para emprestar o login")
		return
	login, nome_real = emprestado[0].name, emprestado[0].full_name or ""
	pasta = os.getcwd()
	try:
		# O assets.json dos bundles é lido pelo caminho relativo à pasta sites.
		os.chdir("/workspace/frappe-bench/sites")
		frappe.db.sql("update tabResponsavel set email = NULL where email = %s", (login,))
		frappe.db.sql("update tabAssociado set id_escoteiros = NULL where id_escoteiros = %s", (login,))
		frappe.db.set_value("Responsavel", ctx["joana"], "email", login, update_modified=False)
		frappe.set_user(login)
		frappe.local.request = frappe.app.Request(
			EnvironBuilder(path="/responsavel/atividades", headers={"Host": SITE}).get_environ()
		)
		frappe.local.form_dict = frappe._dict()
		resposta = get_response("/responsavel/atividades")
		html = resposta.get_data(as_text=True)
		checa("responsável: render 200", resposta.status_code, 200)
	finally:
		os.chdir(pasta)
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.rollback()
	checa(
		"rollback devolveu o e-mail da Joana",
		frappe.db.get_value("Responsavel", ctx["joana"], "email"),
		f"joana@{DOMINIO}",
	)
	for real, ficticio in ((nome_real, "Joana Exemplo"), (login, f"joana@{DOMINIO}")):
		if real:
			html = html.replace(real, ficticio)
	verdade("HTML sem o login emprestado", login not in html and (not nome_real or nome_real not in html))
	t = Tela(browser, "", viewport, prints, ctx["prefixo"])
	page = t.page
	try:
		t.contexto.route(
			f"{BASE}/responsavel/atividades",
			lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=html),
		)
		t.contexto.route(f"{BASE}/api/method/**", lambda r: r.fulfill(json={"message": None}))
		t.abrir("/responsavel/atividades")
		ana = page.locator(f'.ap-pessoa[data-participante="{ctx["linhas"][ctx["pessoas"]["ana"]]}"]')
		bruno = page.locator(f'.ap-pessoa[data-participante="{ctx["linhas"][ctx["pessoas"]["bruno"]]}"]')
		checa("responsável: Ana paga", ana.get_attribute("data-estado"), "pago")
		checa("responsável: Bruno aguardando", bruno.get_attribute("data-estado"), "aguardando")
		verdade("responsável: Bruno com Pagar", bruno.locator("[data-ap-pagar]").count() == 1)
		_sem_rolagem_lateral(t, "responsável")
		t.foto("13-responsavel-atividades")
	finally:
		t.fechar()


# -------------------------------------------------------- 6. o job encerra


def encerrar(ctx):
	etapa("6. job encerra a janela (em processo)")
	import frappe
	from frappe.utils import now_datetime

	from gris.api.atividades import mensagens

	_banco()
	frappe.db.set_value(
		"Financeiro da Atividade",
		ctx["atividade"],
		"limite_vendas",
		now_datetime() - timedelta(minutes=1),
		update_modified=False,
	)
	_feito, logs = rodar_job(ctx["atividade"], mensagens.ASSUNTO[mensagens.ENCERRAMENTO])
	checa(
		"encerramento: status Encerrado",
		frappe.db.get_value("Financeiro da Atividade", ctx["atividade"], "status"),
		"Encerrado",
	)
	checa("encerramento: uma mensagem", len(logs), 1)
	checa(
		"encerramento: para o grupo do financeiro",
		logs[0].destinatario_numero if logs else None,
		GRUPO_FINANCEIRO,
	)
	verdade("encerramento: arrecadado R$ 360", logs and "360,00" in logs[0].conteudo)
	pendentes = frappe.get_all(
		"Participante da Atividade",
		filters={"atividade": ctx["atividade"], "status_pagamento": ["not in", ["Pago"]]},
		pluck="status_pagamento",
	)
	checa("encerramento: quem não pagou fica Cancelado", sorted(set(pendentes)), ["Cancelado"])
	_feito, logs = rodar_job(ctx["atividade"], mensagens.ASSUNTO[mensagens.ENCERRAMENTO])
	checa("encerramento: rodar de novo não manda", len(logs), 0)


# ------------------------------------------------------------ 7. financeiro


def _selecionada(page, ponta):
	return page.locator(f'#atv-dlg [data-fin-{ponta}][aria-pressed="true"]').count()


def _escolher_destino(page, nome):
	page.locator("#fin-destino-trigger").click()
	page.wait_for_selector('#fin-destino-popover[aria-hidden="false"]', timeout=5000)
	with page.expect_response(lambda r: "sugerir_saidas" in r.url, timeout=20000):
		page.locator("#fin-destino [role=option]", has_text=nome).click()
	page.wait_for_timeout(300)


def semear_extrato(ctx):
	"""O que a importação do extrato traria depois do encerramento: a saída da InfinitePay,
	a chegada na tropa e um aporte do grupo."""
	import frappe
	from frappe.utils import getdate

	_banco()
	hoje = getdate()
	ctx["tx"] = {
		"saida": transacao(RECEB, -360, hoje, "Pix enviado Tropa Exemplo"),
		"chegada": transacao(TROPA, 360, hoje, "Pix recebido Exemplo"),
		"saida_aporte": transacao(RECEB, -40, hoje, "Pix enviado aporte Exemplo"),
		"chegada_aporte": transacao(TROPA, 40, hoje, "Pix recebido aporte Exemplo"),
	}
	frappe.db.commit()


def repasse_e_finalizacao(t, ctx):
	etapa("7. financeiro: repasse sugerido, aporte acima do saldo e finalização")
	page = t.page
	t.abrir("/financeiro/atividades?aba=a_finalizar")
	linha = page.locator(".fatv-linha", has_text=ctx["titulo"])
	checa("lista A finalizar: a atividade", linha.count(), 1)
	verdade("lista: 2 pagos de 5", "2 de 5" in " ".join(linha.inner_text().split()))
	_sem_rolagem_lateral(t, "lista do financeiro")
	t.foto("14-financeiro-a-finalizar")
	linha.locator("a.fatv-link").click()
	page.wait_for_selector("#pg-fin .fin-numeros", timeout=20000)
	numeros = _texto(page, "#pg-fin .fin-numeros")
	verdade(
		"fechamento: arrecadado e saldo R$ 360", "Arrecadado R$ 360" in numeros and "Saldo R$ 360" in numeros
	)

	page.locator('#pg-fin [data-fin-acao="registrar"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-saida .fin-cand", timeout=15000)
	checa("saída de valor igual ao saldo entra marcada", _selecionada(page, "saida"), 1)
	_escolher_destino(page, TROPA)
	page.wait_for_selector("#atv-dlg #fin-ponta-chegada .fin-cand", timeout=15000)
	checa("chegada única de valor igual entra marcada", _selecionada(page, "chegada"), 1)
	t.foto("15-registrar-repasse", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(page, "registrar_repasse", lambda: page.locator("#fin-confirmar").click())
	verdade("repasse registrado", r and r.get("mensagem"))
	page.wait_for_selector("#pg-fin .fin-rep", timeout=15000)
	page.wait_for_timeout(400)

	# Aporte do grupo: R$ 40 acima do arrecadado, só com confirmação.
	page.locator('#pg-fin [data-fin-acao="registrar"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-saida .fin-cand", timeout=15000)
	checa("saldo zerado: nada pré-selecionado", _selecionada(page, "saida"), 0)
	_escolher_destino(page, TROPA)
	alvo = f'#atv-dlg [data-fin-saida="{ctx["tx"]["saida_aporte"]}"]'
	with page.expect_response(lambda r: "sugerir_chegadas" in r.url, timeout=20000):
		page.locator(alvo).click()
	page.wait_for_selector("#atv-dlg #fin-conf-exc", timeout=10000)
	verdade(
		"aviso: R$ 40 acima do arrecadado",
		"R$ 40,00 acima do arrecadado" in _texto(page, "#atv-dlg .fin-aviso-acima"),
	)
	page.locator("#atv-dlg #fin-obs").fill("Aporte do caixa da seção para o transporte.")
	page.locator("#fin-confirmar").click()
	page.wait_for_timeout(400)
	checa(
		"sem confirmar o excedente: nada gravado",
		_banco().db.get_value("Financeiro da Atividade", ctx["atividade"], "total_repassado"),
		360,
	)
	page.locator("#atv-dlg #fin-conf-exc").check()
	page.locator("#atv-dlg #fin-excedente").scroll_into_view_if_needed()
	t.foto("16-aporte-acima-do-saldo", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(page, "registrar_repasse", lambda: page.locator("#fin-confirmar").click())
	checa("aporte registrado com excedente", r and r.get("excedente"), 40)
	page.wait_for_timeout(600)
	numeros = _texto(page, "#pg-fin .fin-numeros")
	verdade("fechamento: Repassado a mais R$ 40", "Repassado a mais R$ 40" in numeros)
	cor = page.locator("#pg-fin .fin-numeros [class*=acima], #pg-fin .fin-numeros [class*=excedente]").first
	if cor.count():
		rgb = cor.evaluate("e => getComputedStyle(e).color")
		verdade(f"excedente em violeta ({rgb})", _eh_violeta(rgb))
	t.foto("17-repassado-a-mais")

	page.locator('#pg-fin [data-fin-acao="finalizar"]').click()
	page.wait_for_selector('#atv-dlg [data-fin-acao="confirmar-finalizar"]', timeout=10000)
	conferi = page.locator("#atv-dlg #fin-conferi")
	if conferi.count():
		conferi.check()
	justificativa = page.locator("#atv-dlg #fin-justificativa")
	if justificativa.count():
		justificativa.fill("Aporte do caixa da seção registrado.")
	t.foto("18-finalizar", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(
		page,
		"financeiro.finalizar",
		lambda: page.locator('#atv-dlg [data-fin-acao="confirmar-finalizar"]').click(),
	)
	verdade("finalizada", r and r.get("mensagem"))
	page.wait_for_timeout(600)
	frappe = _banco()
	checa(
		"status Finalizado",
		frappe.db.get_value("Financeiro da Atividade", ctx["atividade"], "status"),
		"Finalizado",
	)
	for ponta in ("saida", "chegada", "saida_aporte", "chegada_aporte"):
		m = frappe.db.get_value(
			"Transacao Extrato Geral",
			ctx["tx"][ponta],
			["repasse_entre_contas", "nome_atividade", "transacao_revisada"],
			as_dict=True,
		)
		checa(
			f"{ponta}: marcada como repasse da atividade",
			(m.repasse_entre_contas, m.nome_atividade, m.transacao_revisada),
			(1, ctx["titulo"], 1),
		)
	t.abrir("/financeiro/atividades?aba=finalizadas")
	checa("Finalizadas: a atividade", page.locator(".fatv-linha", has_text=ctx["titulo"]).count(), 1)
	verdade(
		"lista: R$ 40,00 a mais",
		"R$ 40,00 a mais"
		in " ".join(page.locator(".fatv-linha", has_text=ctx["titulo"]).inner_text().split()),
	)
	t.foto("19-finalizadas")


def _eh_violeta(rgb):
	numeros = [int(x) for x in re.findall(r"\d+", rgb)[:3]]
	if len(numeros) < 3:
		return False
	r, g, b = numeros
	return b > g and r > g


# ---------------------------------------------------------- 8. visualizadores


def visualizador_calendario(t, ctx):
	etapa("8a. Visualizador do calendário: Dados gerais e Segurança, sem telefones")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}")
	abas = [
		x.strip().split("\n")[0].strip() for x in page.locator('#atv-abas [role="tab"]').all_inner_texts()
	]
	checa("visualizador: só Dados gerais e Segurança", abas, ["Dados gerais", "Segurança"])
	checa(
		"visualizador: sem Editar",
		page.locator('[data-editar-cartao], [data-acao="editar-endereco"]').count(),
		0,
	)
	checa("visualizador: sem telefone", page.locator('.atv-whatsapp, a[href^="tel:"]').count(), 0)
	r = page.request.post(
		f"{BASE}/api/method/gris.api.atividades.participantes.gerar_participantes",
		data={"atividade": ctx["atividade"], "previa": 1},
		headers={"X-Frappe-CSRF-Token": _csrf(page)},
	)
	checa("visualizador: servidor recusa gerar participantes", r.status, 403)
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=seguranca")
	page.wait_for_selector("#atv-seguranca .seg-emergencia", timeout=20000)
	page.locator("#seg-nav .seg-nav__item[data-secao=pessoas]").click()
	page.wait_for_selector("#seg-escotistas", timeout=10000)
	checa("visualizador: escotistas sem telefone", page.locator("#seg-escotistas a[href^='tel:']").count(), 0)
	t.foto("20-visualizador-calendario")


def visualizador_financeiro(t, ctx):
	etapa("8b. Visualizador do financeiro: lê a cobrança e os repasses, sem botões")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=pagamentos&de=financeiro")
	page.wait_for_selector("#pg-fin .fin-numeros", timeout=20000)
	checa("visualizador: sem Registrar", page.locator('#pg-fin [data-fin-acao="registrar"]').count(), 0)
	checa("visualizador: sem Desfazer", page.locator('#pg-fin [data-fin-acao="desfazer"]').count(), 0)
	checa("visualizador: sem Editar a cobrança", page.locator('[data-pg-acao="editar"]').count(), 0)
	verdade("visualizador: vê os repasses", "Vinculado" in _texto(page, "#pg-fin .fin-reps"))
	r = page.request.post(
		f"{BASE}/api/method/gris.api.atividades.financeiro.desfazer_repasse",
		data={"atividade": ctx["atividade"], "repasse": "x"},
		headers={"X-Frappe-CSRF-Token": _csrf(page)},
	)
	checa("visualizador: servidor recusa desfazer", r.status, 403)
	t.foto("21-visualizador-financeiro")


# ------------------------------------------------------------------ jornada


def _navegador(pw):
	# A página da responsável vem por page.route: sem as flags, o Chromium recusa os assets
	# em 127.0.0.1 (rede local) e ela sai sem CSS.
	return pw.chromium.launch(
		executable_path=CHROME,
		args=[
			"--no-sandbox",
			f"--host-resolver-rules=MAP {SITE} 127.0.0.1",
			"--disable-features=BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessSendPreflights,LocalNetworkAccessChecks",
		],
	)


def jornada(viewport, prints, rotulo):
	import frappe
	from playwright.sync_api import sync_playwright

	titulo = "Acampamento de Verão Exemplo" if viewport is DESKTOP else "Acampamento de Inverno Exemplo"
	ctx = semear(titulo)
	ctx["prefixo"] = ""
	antes = set(frappe.db.sql("select name from `tabTransacao Extrato Geral`", pluck=True))
	sids = {k: sid_de(ctx[k]) for k in ("agenda", "coord_user", "gestor", "vis_fin", "vis_cal")}
	with sync_playwright() as pw:
		browser = _navegador(pw)

		def passo(quem, funcao):
			t = Tela(browser, sids[quem], viewport, prints)
			try:
				funcao(t, ctx)
				return True
			except Exception as erro:
				falhas.append(f"{rotulo} {funcao.__name__}: {erro!r}")
				if prints:
					t.page.screenshot(
						path=str(prints / f"falha-{funcao.__name__}-{rotulo}.png"), full_page=True
					)
				return False
			finally:
				t.fechar()

		def em_processo(funcao, *args):
			try:
				funcao(*args)
				return True
			except Exception as erro:
				falhas.append(f"{rotulo} {funcao.__name__}: {erro!r}")
				return False

		ok = passo("agenda", criar_no_calendario) and passo("agenda", endereco_coordenacao_cobranca)
		ok = ok and passo("coord_user", gerar_participantes)
		ok = ok and passo("coord_user", plano_de_seguranca)
		ok = ok and passo("coord_user", oficio)
		ok = ok and passo("coord_user", configurar_cobranca)
		ok = ok and em_processo(abrir_janela, ctx)
		if ok:
			etapa("4. pagamentos pelo link sem login (webhook simulado duas vezes)")
			ok = em_processo(
				pagar_pelo_link, browser, ctx, prints, viewport, "joana", "ana", "11-joana-paga-ana"
			)
			ok = ok and em_processo(
				pagar_pelo_link, browser, ctx, prints, viewport, "sara_resp", "carla", "12-sara-paga-carla"
			)
		ok = ok and em_processo(responsavel_com_login_emprestado, browser, ctx, prints, viewport)
		ok = ok and em_processo(encerrar, ctx)
		ok = ok and em_processo(semear_extrato, ctx)
		ok = ok and passo("gestor", repasse_e_finalizacao)
		if ok:
			passo("vis_cal", visualizador_calendario)
			passo("vis_fin", visualizador_financeiro)
		browser.close()

	frappe.db.rollback()
	depois = set(frappe.db.sql("select name from `tabTransacao Extrato Geral`", pluck=True))
	novas = sorted(depois - antes - set(ctx["tx"].values()))
	esperadas = sorted(f"COBIP-{c}" for c in ctx.get("cobrancas", []))
	checa(f"{rotulo}: extrato só ganhou os créditos COBIP dos pagamentos (contagem)", len(novas), 2)
	checa(f"{rotulo}: e são os dos dois pagamentos", novas, esperadas)


def main():
	import frappe

	prints = None
	if "--prints" in sys.argv:
		prints = pathlib.Path(sys.argv[sys.argv.index("--prints") + 1])
		prints.mkdir(parents=True, exist_ok=True)
	so = sys.argv[sys.argv.index("--so") + 1] if "--so" in sys.argv else ""
	frappe.init(site=SITE, sites_path="/workspace/frappe-bench/sites")
	frappe.connect()
	try:
		limpar()
		# Antes de trocar a sede: a cidade real da UEL entra na lista do que não pode sair.
		preparar_anonimizacao()
		travar_saidas()
		for viewport, rotulo in ((DESKTOP, "desktop"), (CELULAR, "celular")):
			if so and so != rotulo:
				continue
			print(f"\n===== jornada {rotulo} =====")
			try:
				jornada(viewport, prints, rotulo)
			finally:
				limpar()
	finally:
		limpar()
		destravar_saidas()
		frappe.destroy()
	if avisos:
		print("\nAVISOS (o ambiente impediu de conferir):")
		for a in dict.fromkeys(avisos):
			print(" -", a)
	if falhas:
		print("\nFALHAS:")
		for f in falhas:
			print(" -", f)
		sys.exit(1)
	print("\nTudo certo.")


if __name__ == "__main__":
	main()
