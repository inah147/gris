"""Validação ponta a ponta do pagamento e das mensagens da atividade (fase 7).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_pagamento.py \
        [--prints DIR]

Cobre:
  - link sem login no celular (390 px): lista da família → Pagar → "Indo para o pagamento…" →
    checkout simulado → volta com ?pago= → "Confirmando seu pagamento…" → webhook →
    "Pagamento confirmado!" → Abrir comprovante (URL segura da InfinitePay);
  - o mesmo link no desktop; código inválido mostra a página amigável;
  - /responsavel/atividades (os filhos, um pago com comprovante e um com Pagar);
  - /meu_painel/atividades do adulto, que paga por si;
  - coordenação: "Reenviar link" em "Quem ainda não pagou";
  - aceite das mensagens (em processo, transação desfeita no fim): abertura gera uma
    mensagem por família, rodar de novo não manda nada, encerramento manda uma ao grupo do
    financeiro e cancela as cobranças pendentes.

Nada sai de verdade:
  - InfinitePay: o checkout e o payment_check só rodam neste processo, com `requests.post`
    falso; o navegador nunca chega à InfinitePay (o checkout é uma página simulada e
    `*.infinitepay.io` é abortado). O `handle` fica vazio durante o teste;
  - WhatsApp: aborta se a integração estiver ligada. No aceite das mensagens, `_get_config`
    aponta para uma Evolution falsa local, `frappe.enqueue` e `frappe.db.commit` são
    bloqueados e a fila não é drenada: as mensagens só existem como linhas "Na fila" do Log de
    Mensagem, desfeitas no rollback; a Evolution falsa confere que nenhuma requisição chegou;
  - e-mail: `mute_emails` ligado durante o teste e restaurado no fim.

Dados fictícios ("Exemplo"), apagados no fim.
"""

import json
import pathlib
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).parent))

import test_atividades_cobranca as base

CELULAR, DESKTOP, DOMINIO, SECAO, TITULO = base.CELULAR, base.DESKTOP, base.DOMINIO, base.SECAO, base.TITULO
checa, verdade, falhas = base.checa, base.verdade, base.falhas

RECIBO = "https://recibo.infinitepay.io/exemplo-e2e"
GRUPO_FINANCEIRO = "120363000000000000@g.us"


# ---------------------------------------------------------------------------
# Evolution falsa: só para provar que nada saiu
# ---------------------------------------------------------------------------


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


def evolution_falsa():
	servidor = HTTPServer(("127.0.0.1", 0), _Evolution)
	threading.Thread(target=servidor.serve_forever, daemon=True).start()
	return servidor


# ---------------------------------------------------------------------------
# Semeadura
# ---------------------------------------------------------------------------


def semear():
	import frappe
	from frappe.utils import now_datetime

	from gris.api.atividades import cobranca, pagamento_publico, participantes

	frappe.set_user("Administrator")
	coord_user = base._usuario(f"coordenadora@{DOMINIO}", "Marina")
	resp_user = base._usuario(f"joana@{DOMINIO}", "Joana", ("Responsavel",))
	sara_user = base._usuario(f"sara@{DOMINIO}", "Sara")
	coordenadora = base._associado("Marina Exemplo", "Escotista", "1986-04-02", coord_user)
	sara = base._associado("Sara Exemplo", "Escotista", "1995-01-20", sara_user)
	ana = base._associado("Ana Exemplo", "Beneficiário", "2014-02-10")
	bruno = base._associado("Bruno Exemplo", "Beneficiário", "2013-07-21")
	carla = base._associado("Carla Exemplo", "Beneficiário", "2015-01-30")
	frappe.db.set_value(
		"Associado",
		carla,
		{"nome_responsavel_1": "Paulo Exemplo", "telefone_responsavel_1": "41 90000-0077"},
		update_modified=False,
	)
	responsavel = base._responsavel("Joana Exemplo", [ana, bruno])
	# Sara é escotista e também responsável da Carla: os dois cadastros com a mesma chave.
	sara_responsavel = (
		frappe.get_doc(
			{
				"doctype": "Responsavel",
				"nome_completo": "Sara Exemplo",
				"cpf": f"{base.MARCA}{frappe.generate_hash(length=20)}",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
	frappe.db.set_value(
		"Responsavel",
		sara_responsavel,
		{"email": sara_user, "celular": "41 90000-0066"},
		update_modified=False,
	)
	frappe.db.set_value("Associado", sara, "cpf", sara_responsavel, update_modified=False)
	frappe.get_doc(
		{
			"doctype": "Responsavel Vinculo",
			"responsavel": sara_responsavel,
			"beneficiario_associado": carla,
			"primeiro_responsavel": 1,
		}
	).insert(ignore_permissions=True)

	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		atividade = (
			frappe.get_doc(
				{
					"doctype": "Calendario",
					"id": f"{base.MARCA}-acampamento",
					"atividade": TITULO,
					"inicio": "2027-03-13 07:30:00",
					"termino": "2027-03-15 16:00:00",
					"local": "Sítio Recanto Exemplo",
					"nivel": "Local",
					"tem_participantes": 1,
					"tem_cobranca": 1,
					"secoes": [{"secao": SECAO}],
					"coordenadores": [{"associado": coordenadora}],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	participantes.gerar_participantes(atividade, previa=0)
	agora = now_datetime()
	dados = {
		"categorias": [{"nome": "Beneficiário", "valor": 180}, {"nome": "Escotista", "valor": 90}],
		"inicio_pagamento": str(agora - timedelta(hours=1))[:16],
		"limite_vendas": str(agora + timedelta(days=10))[:16],
		"secoes_elegiveis": [SECAO],
		"responsaveis_participam": 0,
		"enviar_mensagens": 1,
	}
	frappe.set_user(coord_user)
	with patch("frappe.enqueue"):
		cobranca.salvar_cobranca(atividade, dados, previa=0, agendar=1)
	frappe.set_user("Administrator")
	frappe.db.commit()
	nome_de = lambda pessoa: frappe.db.get_value(  # noqa: E731
		"Participante da Atividade", {"atividade": atividade, "pessoa": pessoa}
	)
	return {
		"atividade": atividade,
		"coord_user": coord_user,
		"resp_user": resp_user,
		"sara_user": sara_user,
		"responsavel": responsavel,
		"token": pagamento_publico.obter_token("Responsavel", responsavel),
		"ana": nome_de(ana),
		"bruno": nome_de(bruno),
		"carla": nome_de(carla),
		"sara": nome_de(sara),
	}


def limpar():
	"""Códigos e logs das pessoas do teste, depois o resto pela limpeza da fase 6."""
	import frappe

	frappe.db.rollback()
	donos = frappe.get_all("Responsavel", filters={"email": ["like", f"%@{DOMINIO}"]}, pluck="name")
	donos += frappe.get_all("Associado", filters={"secao": SECAO}, pluck="name")
	if donos:
		frappe.db.delete("Token de Pagamento de Atividade", {"destinatario": ["in", donos]})
	for atividade in frappe.get_all("Calendario", filters={"id": ["like", f"{base.MARCA}-%"]}, pluck="name"):
		frappe.db.delete("Log de Mensagem", {"referencia_name": atividade})
	frappe.db.commit()
	base.limpar()


# ---------------------------------------------------------------------------
# Em processo: link, webhook e aceite das mensagens
# ---------------------------------------------------------------------------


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

	falsa = base.InfinitePayFalsa()
	with (
		patch("requests.post", side_effect=falsa),
		patch("frappe.enqueue"),
		patch.object(frappe.db, "get_single_value", side_effect=_handle(frappe)),
	):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		emitida = cobranca.emitir_para_participante(participante, origem)
		frappe.db.commit()
	from gris.financeiro.doctype.cobranca_infinitepay.cobranca_infinitepay import INFINITEPAY_CHECKOUT_URL

	checa("InfinitePay falsa: 1 checkout", falsa.chamadas.count(INFINITEPAY_CHECKOUT_URL), 1)
	return emitida


def webhook_em_processo(cobranca_nome):
	import frappe

	from gris.api.financeiro.infinitepay_checkout import webhook_infinitepay

	falsa = base.InfinitePayFalsa()
	with (
		patch("requests.post", side_effect=falsa),
		patch("frappe.enqueue"),
		patch.object(frappe.db, "get_single_value", side_effect=_handle(frappe)),
	):
		frappe.db.rollback()
		frappe.local.request = base._RequisicaoFalsa(
			{
				"order_nsu": cobranca_nome,
				"transaction_nsu": "tx-e2e",
				"invoice_slug": "slug-e2e",
				"receipt_url": RECIBO,
			}
		)
		try:
			resposta = webhook_infinitepay()
		finally:
			frappe.local.request = None
		frappe.db.commit()
	checa("webhook: ok", resposta.get("ok"), True)


def aceite_das_mensagens(ctx):
	"""N famílias → N mensagens; de novo → nada; encerramento → 1 ao grupo. Tudo desfeito no fim."""
	import frappe
	from frappe.utils import now_datetime

	from gris.api.atividades import cobranca, mensagens

	servidor = evolution_falsa()
	evolution = {
		"url_api": f"http://127.0.0.1:{servidor.server_port}",
		"api_key": "e2e",
		"nome_instancia": "e2e",
	}
	config = {**mensagens.configuracoes(), "grupo_financeiro_whatsapp": GRUPO_FINANCEIRO}
	atividade = ctx["atividade"]
	textos = {}
	try:
		with (
			patch("gris.utils.whatsapp._get_config", return_value=evolution),
			patch.object(mensagens, "configuracoes", return_value=config),
			patch("frappe.enqueue") as enqueue,
			patch("frappe.db.commit"),
		):
			frappe.db.rollback()
			frappe.set_user("Administrator")
			linhas = mensagens._participantes_da_atividade(atividade)
			familias = len(mensagens.mensagens_de_abertura(linhas, cobranca._vinculos(linhas)))

			def logs(assunto):
				return frappe.get_all(
					"Log de Mensagem",
					filters={"referencia_name": atividade, "assunto": assunto},
					fields=[
						"destinatario_tipo",
						"destinatario_nome",
						"destinatario_numero",
						"status",
						"conteudo",
					],
				)

			mensagens.processar_atividade(atividade)
			abertura = logs(mensagens.ASSUNTO[mensagens.ABERTURA])
			# Joana (Bruno; Ana já pagou), Sara (ela e a Carla, numa mensagem só) e Marina.
			checa("aceite: famílias com pagamento a fazer", familias, 3)
			checa("aceite: uma mensagem de abertura por família", len(abertura), familias)
			checa(
				"aceite: quem recebe",
				sorted(x.destinatario_nome for x in abertura),
				["Joana Exemplo", "Marina Exemplo", "Sara Exemplo"],
			)
			da_sara = next(x.conteudo for x in abertura if x.destinatario_nome == "Sara Exemplo")
			verdade(
				"aceite: Sara e Carla na mesma mensagem",
				"Carla Exemplo" in da_sara and "Sara Exemplo" in da_sara,
			)
			checa("aceite: todas na fila", {x.status for x in abertura}, {"Na fila"})
			da_joana = [x for x in abertura if x.destinatario_nome == "Joana Exemplo"]
			checa("aceite: Joana recebe uma mensagem", len(da_joana), 1)
			verdade("aceite: Bruno na mensagem da Joana", "Bruno Exemplo" in da_joana[0].conteudo)
			verdade(
				"aceite: link do Gris na mensagem",
				f"/atividade/pagar/{ctx['token']}" in da_joana[0].conteudo,
			)
			verdade("aceite: sem link da InfinitePay", "checkout" not in da_joana[0].conteudo)
			textos["abertura"] = da_joana[0].conteudo

			mensagens.processar_atividade(atividade)
			checa(
				"aceite: rodar de novo não manda", len(logs(mensagens.ASSUNTO[mensagens.ABERTURA])), familias
			)

			pendente = frappe.db.get_value("Participante da Atividade", ctx["bruno"], "cobranca")
			depois = now_datetime() + timedelta(days=11)
			mensagens.processar_atividade(atividade, depois)
			mensagens.processar_atividade(atividade, depois + timedelta(hours=1))
			encerramento = logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO])
			checa("aceite: um encerramento", len(encerramento), 1)
			checa("aceite: para o grupo do financeiro", encerramento[0].destinatario_numero, GRUPO_FINANCEIRO)
			checa(
				"aceite: Bruno cancelado no encerramento",
				frappe.db.get_value("Participante da Atividade", ctx["bruno"], "status_pagamento"),
				"Cancelado",
			)
			if pendente:
				checa(
					"aceite: cobrança pendente cancelada",
					frappe.db.get_value("Cobranca Infinitepay", pendente, "status"),
					"Cancelada",
				)
			textos["encerramento"] = encerramento[0].conteudo
			# A virada para Encerrado pelo processamento não agenda outro job (avisar=False).
			checa("aceite: nenhum job enfileirado", enqueue.called, False)
	finally:
		frappe.db.rollback()
		servidor.shutdown()
	checa("aceite: nenhuma requisição na Evolution falsa", _Evolution.recebidas, [])
	checa(
		"aceite: rollback desfez as mensagens",
		frappe.db.count("Log de Mensagem", {"referencia_name": atividade}),
		0,
	)
	return textos


# ---------------------------------------------------------------------------
# Navegador
# ---------------------------------------------------------------------------


class Tela(base.Tela):
	def __init__(self, browser, sid, viewport, prints):
		super().__init__(browser, sid, viewport, prints)
		# Checkout simulado: a página que a InfinitePay mostraria, com o botão de voltar.
		self.contexto.route("https://checkout.example.com/**", self._checkout)
		self.retorno = ""

	def _checkout(self, rota):
		rota.fulfill(
			status=200,
			content_type="text/html; charset=utf-8",
			body=f"""<!doctype html><html lang="pt-BR"><meta name="viewport" content="width=device-width">
			<body style="font-family:system-ui;padding:24px;max-width:420px;margin:auto">
			<p style="color:#666">Checkout simulado (teste E2E)</p>
			<h1 style="font-size:20px">Pagar R$ 180,00 com Pix</h1>
			<a id="voltar" href="{self.retorno}" style="display:block;padding:14px;background:#111;color:#fff;
			text-align:center;border-radius:8px;text-decoration:none">Pagar</a></body></html>""",
		)

	def anonimizar(self):
		super().anonimizar()
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('.ap-publica__logo').forEach((e) => (e.src = '/assets/gris/images/gris-character/gris-logo.png'));
				document.querySelectorAll('.ap-contato').forEach((e) => (e.lastChild.nodeValue = ' Administrativo Exemplo · (41) 90000-0000'));
			}"""
		)


def _sem_login(browser, viewport, prints):
	t = Tela(browser, "", viewport, prints)
	t.contexto.clear_cookies()
	return t


def link_no_celular(browser, ctx, prints):
	t = _sem_login(browser, CELULAR, prints)
	page = t.page
	try:
		rota = f"/atividade/pagar/{ctx['token']}"
		resposta = t.abrir(rota)
		checa("token: 200", resposta.status, 200)
		checa("token: Referrer-Policy", resposta.headers.get("referrer-policy"), "no-referrer")
		verdade("token: saudação", "Olá, Joana!" in base._texto(page, ".ap-cabeca"))
		nomes = base._texto(page, "#ap-cartoes")
		verdade("token: Ana e Bruno", "Ana Exemplo" in nomes and "Bruno Exemplo" in nomes)
		verdade("token: outra família não aparece", "Carla" not in nomes and "Sara" not in nomes)
		largura = page.evaluate("document.documentElement.scrollWidth")
		checa("celular: sem rolagem lateral", largura <= 390, True)
		botao = page.locator(f'[data-ap-pagar="{ctx["ana"]}"]')
		caixa = botao.bounding_box()
		verdade("celular: botão Pagar em largura quase total", caixa and caixa["width"] > 300)
		verdade("celular: alvo de toque ≥ 44 px", caixa and caixa["height"] >= 44)
		t.foto("01-link-familia", ".ap-publica")

		emitida = emitir_em_processo(ctx["ana"], rota)
		t.retorno = f"{base.BASE}{rota}?pago={ctx['ana']}"
		presas = []
		page.route(
			"**/api/method/gris.api.atividades.pagamento_publico.gerar_link_pelo_token",
			lambda r: presas.append(r),
		)
		botao.click()
		page.wait_for_selector("#ap-folha[open] #ap-folha-titulo", timeout=5000)
		page.wait_for_timeout(400)
		verdade("folha: Indo para o pagamento…", "Indo para o pagamento" in base._texto(page, "#ap-folha"))
		t.foto("02-indo-para-o-pagamento", "tela")
		page.wait_for_timeout(200)
		with page.expect_navigation(url="https://checkout.example.com/**", timeout=15000):
			for presa in presas:
				presa.continue_()
		checa("checkout: link reaproveitado", page.url, emitida["link"])
		page.unroute("**/api/method/gris.api.atividades.pagamento_publico.gerar_link_pelo_token")

		page.locator("#voltar").click()
		page.wait_for_selector("#ap-confirmando:not([hidden])", timeout=10000)
		verdade("retorno: cartões escondidos", page.locator("#ap-cartoes").is_hidden())
		page.wait_for_timeout(300)
		t.foto("03-confirmando", ".ap-publica")

		webhook_em_processo(emitida["cobranca"])
		page.wait_for_url("**confirmado=**", timeout=20000)
		page.wait_for_selector("#ap-pago", timeout=10000)
		page.wait_for_timeout(500)
		verdade("pago: Pagamento confirmado!", "Pagamento confirmado!" in base._texto(page, "#ap-pago"))
		verdade("pago: valor", "R$ 180,00" in base._texto(page, "#ap-pago"))
		checa(
			"pago: comprovante seguro",
			page.locator("#ap-pago a", has_text="Abrir comprovante").get_attribute("href"),
			RECIBO,
		)
		t.foto("04-pago", ".ap-publica")

		page.locator("#ap-pago a", has_text="Voltar às atividades").click()
		page.wait_for_selector("#ap-cartoes:not([hidden])", timeout=10000)
		linha_ana = page.locator(f'.ap-pessoa[data-participante="{ctx["ana"]}"]')
		checa("lista: Ana paga", linha_ana.get_attribute("data-estado"), "pago")
		checa(
			"lista: Abrir comprovante",
			linha_ana.locator("a", has_text="Abrir comprovante").get_attribute("href"),
			RECIBO,
		)
		t.foto("05-link-depois-de-pagar", ".ap-publica")
	finally:
		t.fechar()


def link_desktop_e_invalido(browser, ctx, prints):
	t = _sem_login(browser, DESKTOP, prints)
	try:
		t.abrir(f"/atividade/pagar/{ctx['token']}")
		verdade("desktop: dois cartões de pessoa", t.page.locator(".ap-pessoa").count() == 2)
		t.foto("06-link-familia", ".ap-publica")
	finally:
		t.fechar()
	t = _sem_login(browser, CELULAR, prints)
	try:
		resposta = t.abrir("/atividade/pagar/" + "x" * 32)
		checa("inválido: 200 amigável", resposta.status, 200)
		verdade("inválido: texto", "não está mais valendo" in base._texto(t.page, ".ap-publica"))
		t.foto("07-link-invalido", ".ap-publica")
	finally:
		t.fechar()


def responsavel(browser, sid, ctx, prints):
	for viewport, nome in ((DESKTOP, "08-responsavel"), (CELULAR, "09-responsavel")):
		t = Tela(browser, sid, viewport, prints)
		try:
			resposta = t.abrir("/responsavel/atividades")
			checa(f"{nome}: 200", resposta.status, 200)
			ana = t.page.locator(f'.ap-pessoa[data-participante="{ctx["ana"]}"]')
			bruno = t.page.locator(f'.ap-pessoa[data-participante="{ctx["bruno"]}"]')
			checa(f"{nome}: Ana paga", ana.get_attribute("data-estado"), "pago")
			checa(f"{nome}: Bruno aguardando", bruno.get_attribute("data-estado"), "aguardando")
			verdade(f"{nome}: Bruno com Pagar", bruno.locator("[data-ap-pagar]").count() == 1)
			verdade(f"{nome}: só a família", t.page.locator(".ap-pessoa").count() == 2)
			t.foto(nome)
		finally:
			t.fechar()


def meu_painel(browser, sid, ctx, prints):
	t = Tela(browser, sid, CELULAR, prints)
	try:
		resposta = t.abrir("/meu_painel/atividades")
		checa("meu painel: 200", resposta.status, 200)
		propria = t.page.locator("#ap-secao-proprias").locator("..")
		beneficiarios = t.page.locator("#ap-secao-beneficiarios").locator("..")
		sara = propria.locator(f'.ap-pessoa[data-participante="{ctx["sara"]}"]')
		checa("meu painel: Sara aguardando", sara.get_attribute("data-estado"), "aguardando")
		verdade("meu painel: adulto paga por si", sara.locator("[data-ap-pagar]").count() == 1)
		carla = beneficiarios.locator(f'.ap-pessoa[data-participante="{ctx["carla"]}"]')
		verdade("meu painel: Carla em Dos seus beneficiários", carla.locator("[data-ap-pagar]").count() == 1)
		checa("meu painel: título", base._texto(t.page, "#ap-titulo"), "Atividades")
		t.foto("10-meu-painel")
	finally:
		t.fechar()


def coordenacao(browser, sid, ctx, prints):
	t = Tela(browser, sid, DESKTOP, prints)
	page = t.page
	try:
		t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=pagamentos")
		page.wait_for_selector("#pg-vista:not([hidden]) .pg-pendentes", timeout=20000)
		botoes = page.locator('.pg-pendentes [data-pg-acao="reenviar"]')
		verdade("coordenação: Reenviar link nos pendentes", botoes.count() >= 2)
		t.foto("11-coordenacao-reenviar")
		# Com o WhatsApp do dev desligado, o reenvio volta avisando e nada entra na fila.
		with page.expect_response(lambda r: "reenviar_link" in r.url, timeout=15000) as info:
			page.locator(".pg-pendentes li", has_text="Bruno Exemplo").locator(
				"[data-pg-acao=reenviar]"
			).click()
		mensagem = (info.value.json().get("message") or {}).get("mensagem", "")
		verdade("reenvio: WhatsApp desligado avisa", "desligado" in mensagem)
	finally:
		t.fechar()


def cenarios(ctx, prints):
	from playwright.sync_api import sync_playwright

	sids = {
		"resp": base.sid_de(ctx["resp_user"]),
		"sara": base.sid_de(ctx["sara_user"]),
		"coord": base.sid_de(ctx["coord_user"]),
	}
	with sync_playwright() as pw:
		browser = base._navegador(pw)

		def rodar(funcao, *args):
			try:
				funcao(browser, *args)
			except Exception as erro:
				falhas.append(f"{funcao.__name__}: {erro!r}")

		rodar(link_no_celular, ctx, prints)
		rodar(link_desktop_e_invalido, ctx, prints)
		rodar(responsavel, sids["resp"], ctx, prints)
		rodar(meu_painel, sids["sara"], ctx, prints)
		rodar(coordenacao, sids["coord"], ctx, prints)
		browser.close()


def main():
	import frappe

	prints = None
	if "--prints" in sys.argv:
		prints = pathlib.Path(sys.argv[sys.argv.index("--prints") + 1])
		prints.mkdir(parents=True, exist_ok=True)
	frappe.init(site=base.SITE, sites_path="/workspace/frappe-bench/sites")
	frappe.connect()
	textos = {}
	try:
		limpar()
		base.travar_saidas()
		base.preparar_anonimizacao()
		ctx = semear()
		cenarios(ctx, prints)
		textos = aceite_das_mensagens(ctx)
	finally:
		limpar()
		base.destravar_saidas()
		frappe.destroy()
	if prints and textos:
		(prints / "mensagens.json").write_text(json.dumps(textos, ensure_ascii=False, indent=2))
	if falhas:
		print("\nFALHAS:")
		for f in falhas:
			print(" -", f)
		sys.exit(1)
	print("\nTudo certo.")


if __name__ == "__main__":
	main()
