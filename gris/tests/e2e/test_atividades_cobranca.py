"""Validação ponta a ponta da cobrança da atividade (fase 6 das atividades do calendário).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_cobranca.py \
        [--prints DIR]

Cobre, com uma coordenadora sem papel do calendário nem do financeiro:
  - aba Pagamentos em rascunho: valores por categoria (currency-input), resumo refeito pela
    prévia do servidor, "Salvar rascunho";
  - aba Participantes: coluna Valor e o diálogo "Isenção ou valor reduzido" (um isento, um
    reduzido); o resumo da aba Pagamentos fecha com 2 categorias, 1 isento e 1 reduzido;
  - "Revisar e agendar": o que vai acontecer (abre em, mensagens, fecha em) e o status Agendado;
  - "Editar" com o início no passado: "O pagamento abre agora" e o status Recebendo;
  - pagamento simulado em processo (link + webhook duas vezes): Pago, um crédito no extrato e o
    acompanhamento no navegador (arrecadado, pagos, quem falta);
  - lista /calendario/atividades: atalho "Cobrança aberta" e o selo com o status;
  - financeiro só acompanha (sem Editar); sem papel recebe 403;
  - celular: acompanhamento e a folha da pessoa com "Isenção ou valor reduzido".

Nada sai de verdade:
  - a InfinitePay nunca é chamada. O navegador só faz o que a coordenação faz, e nada disso pede
    link; mesmo assim o `handle` fica vazio durante o teste (o servidor recusa antes de chamar).
    O link e o webhook rodam neste processo, com `requests.post` trocado por uma InfinitePay
    falsa (checkout e payment_check);
  - WhatsApp: o teste aborta se a integração estiver ligada; nada da fase manda mensagem;
  - e-mail: `mute_emails` ligado durante o teste e restaurado no fim.

Dados fictícios ("Exemplo"), apagados no fim. Seções reais do dev.gris que os chips mostram
são tiradas da tela antes de cada print, e a conferência recusa o print se sobrar alguma.
"""

import json
import pathlib
import sys
from datetime import timedelta
from unittest.mock import MagicMock, patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-cobranca.teste.gris"
MARCA = "e2ecob"
SECAO = "Tropa Exemplo"
TITULO = "Acampamento de Verão Exemplo"

CELULAR = {"width": 390, "height": 844}
DESKTOP = {"width": 1360, "height": 960}

falhas = []
proibidos = []  # textos reais do dev.gris que não podem sair num print
estado_inicial = {}


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def verdade(rotulo, valor):
	checa(rotulo, bool(valor), True)


def preparar_anonimizacao():
	import frappe

	secoes = frappe.db.sql(
		"select distinct secao from tabAssociado where ifnull(secao, '') != ''", pluck=True
	)
	proibidos[:] = [s for s in secoes if s and s != SECAO and len(s) > 3]


# ---------------------------------------------------------------------------
# InfinitePay falsa (só neste processo)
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


def pagar_em_processo(participante):
	"""Link e webhook (duas vezes) como a InfinitePay faria, com o handle e o HTTP falsos."""
	import frappe

	from gris.api.atividades import cobranca
	from gris.api.financeiro.infinitepay_checkout import webhook_infinitepay

	falsa = InfinitePayFalsa()
	original = frappe.db.get_single_value

	def handle(doctype, campo, *a, **k):
		if doctype == "Configuracao infinitepay" and campo == "handle":
			return "handle-falso-e2e"
		return original(doctype, campo, *a, **k)

	with (
		patch("requests.post", side_effect=falsa),
		patch("frappe.enqueue"),
		patch.object(frappe.db, "get_single_value", side_effect=handle),
	):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		emitida = cobranca.emitir_para_participante(participante)
		frappe.db.commit()
		respostas = []
		for _ in range(2):
			frappe.local.request = _RequisicaoFalsa(
				{"order_nsu": emitida["cobranca"], "transaction_nsu": "tx-e2e", "invoice_slug": "slug-e2e"}
			)
			try:
				respostas.append(webhook_infinitepay())
			finally:
				frappe.local.request = None
			frappe.db.commit()
	checa("webhook duas vezes: as duas respondem ok", [r.get("ok") for r in respostas], [True, True])
	checa("InfinitePay falsa: 1 checkout e 1 payment_check", len(falsa.chamadas), 2)
	return emitida["cobranca"]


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


def _associado(nome, categoria, nascimento, usuario=None):
	import frappe

	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": nome,
			"cpf": f"{MARCA}{frappe.generate_hash(length=20)}",
			"data_de_nascimento": nascimento,
			"categoria": categoria,
			"secao": SECAO,
			# Jovem sem ramo: senão os escotistas reais do ramo entram na lista pelo ramo.
			"ramo": "" if categoria == "Beneficiário" else "Escoteiro",
			"telefone": "41 90000-0099",
			"validade_registro": "2027-12-31",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	if usuario:
		# Direto no banco: pelo save, o id@escoteiros chamaria o Workspace Google de verdade.
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", usuario, update_modified=False)
	return doc.name


def _responsavel(nome, jovens):
	import frappe

	doc = frappe.get_doc(
		{"doctype": "Responsavel", "nome_completo": nome, "cpf": f"{MARCA}{frappe.generate_hash(length=20)}"}
	).insert(ignore_permissions=True)
	frappe.db.set_value(
		"Responsavel",
		doc.name,
		{"email": f"joana@{DOMINIO}", "celular": "41 90000-0055"},
		update_modified=False,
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


def semear():
	import frappe

	from gris.api.atividades import participantes

	frappe.set_user("Administrator")
	coord_user = _usuario(f"coordenadora@{DOMINIO}", "Marina")
	financeiro_user = _usuario(f"financeiro@{DOMINIO}", "Paula", ("Visualizador Financeiro",))
	sem_papel = _usuario(f"sem-papel@{DOMINIO}")
	coordenadora = _associado("Marina Exemplo", "Escotista", "1986-04-02", coord_user)
	_associado("Sara Exemplo", "Escotista", "1995-01-20")
	ana = _associado("Ana Exemplo", "Beneficiário", "2014-02-10")
	bruno = _associado("Bruno Exemplo", "Beneficiário", "2013-07-21")
	carla = _associado("Carla Exemplo", "Beneficiário", "2015-01-30")
	responsavel = _responsavel("Joana Exemplo", [ana, bruno])

	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		atividade = (
			frappe.get_doc(
				{
					"doctype": "Calendario",
					"id": f"{MARCA}-acampamento",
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
	frappe.db.commit()
	nome_de = lambda pessoa: frappe.db.get_value(  # noqa: E731
		"Participante da Atividade", {"atividade": atividade, "pessoa": pessoa}
	)
	return {
		"atividade": atividade,
		"coord_user": coord_user,
		"financeiro_user": financeiro_user,
		"sem_papel": sem_papel,
		"responsavel": responsavel,
		"ana": nome_de(ana),
		"bruno": nome_de(bruno),
		"carla": nome_de(carla),
	}


def _apagar_cru(doctype, nome):
	"""Sem hooks: o on_trash da atividade recusa quem já tem pagamento."""
	import frappe

	for campo in frappe.get_meta(doctype).get_table_fields():
		frappe.db.delete(campo.options, {"parent": nome, "parenttype": doctype})
	frappe.db.delete("Version", {"ref_doctype": doctype, "docname": nome})
	frappe.db.delete("Comment", {"reference_doctype": doctype, "reference_name": nome})
	frappe.db.delete(doctype, {"name": nome})


def limpar():
	import frappe

	frappe.db.rollback()
	frappe.set_user("Administrator")
	for atividade in frappe.get_all("Calendario", filters={"id": ["like", f"{MARCA}-%"]}, pluck="name"):
		linhas = frappe.get_all("Participante da Atividade", filters={"atividade": atividade}, pluck="name")
		for cobranca in frappe.get_all(
			"Cobranca Infinitepay", filters={"participante_atividade": ["in", linhas or [""]]}, pluck="name"
		):
			frappe.db.delete("Transacao Extrato Geral", {"name": f"COBIP-{cobranca}"})
			_apagar_cru("Cobranca Infinitepay", cobranca)
		for linha in linhas:
			_apagar_cru("Participante da Atividade", linha)
		_apagar_cru("Financeiro da Atividade", atividade)
		_apagar_cru("Calendario", atividade)
	for nome in frappe.get_all("Associado", filters={"secao": SECAO}, pluck="name"):
		frappe.db.delete("Responsavel Vinculo", {"beneficiario_associado": nome})
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
	for nome in frappe.get_all("Responsavel", filters={"email": ["like", f"%@{DOMINIO}"]}, pluck="name"):
		frappe.db.delete("Responsavel Vinculo", {"responsavel": nome})
		frappe.delete_doc("Responsavel", nome, force=True, ignore_permissions=True)
	for email in frappe.get_all("User", filters={"name": ["like", f"%@{DOMINIO}"]}, pluck="name"):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	frappe.db.commit()


def travar_saidas():
	"""Handle da InfinitePay vazio e e-mail mudo, guardando o que era."""
	import frappe
	from frappe.installer import update_site_config

	if frappe.db.get_single_value("Configuracoes WhatsApp", "habilitar_integracao"):
		sys.exit("A integração de WhatsApp está ligada: este teste poderia mandar mensagens. Abortado.")
	estado_inicial["handle"] = frappe.db.get_singles_dict("Configuracao infinitepay").get("handle")
	estado_inicial["mute"] = frappe.conf.get("mute_emails")
	frappe.db.set_single_value("Configuracao infinitepay", "handle", "")
	frappe.db.commit()
	update_site_config("mute_emails", 1)


def destravar_saidas():
	import frappe
	from frappe.installer import update_site_config

	if "handle" in estado_inicial:
		frappe.db.set_single_value("Configuracao infinitepay", "handle", estado_inicial["handle"] or "")
		frappe.db.commit()
	if "mute" in estado_inicial:
		update_site_config("mute_emails", estado_inicial["mute"] if estado_inicial["mute"] else "None")


def sid_de(usuario):
	"""Sessão criada em processo: não depende da senha de ninguém."""
	import frappe
	import frappe.app
	from frappe.sessions import Session, generate_csrf_token
	from werkzeug.test import EnvironBuilder

	frappe.local.request = frappe.app.Request(EnvironBuilder(path="/", headers={"Host": SITE}).get_environ())
	sessao = Session(user=usuario, resume=False, full_name=usuario, user_type="System User")
	# Como no login de verdade: com token CSRF na sessão, POST sem o cabeçalho volta 400.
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
# Navegador
# ---------------------------------------------------------------------------


class Tela:
	def __init__(self, browser, sid, viewport, prints):
		self.contexto = browser.new_context(viewport=viewport, service_workers="block", has_touch=True)
		self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		for padrao in ("**://*.google.com/**", "**://*.googleapis.com/**", "**://*.gstatic.com/**"):
			self.contexto.route(padrao, lambda r: r.abort())
		# Nada de checkout pelo navegador.
		self.contexto.route("**://*.infinitepay.io/**", lambda r: r.abort())
		self.page = self.contexto.new_page()
		self.page.on("pageerror", lambda erro: falhas.append(f"erro de JS na página: {erro}"))
		self.celular = viewport["width"] < 768
		self.prints = prints

	def abrir(self, rota):
		resposta = self.page.goto(f"{BASE}{rota}", wait_until="networkidle")
		self.page.wait_for_timeout(300)
		return resposta

	def anonimizar(self):
		self.page.evaluate(
			"""([secao, proibidos]) => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = 'none'));
				const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
				trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
				trocar('.portal-user-trigger__name', 'Marina Exemplo');
				trocar('.portal-user-trigger__email', 'marina@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
				// Chips das seções reais do grupo: só ficam a seção fictícia e a Diretoria.
				document.querySelectorAll('[data-pg-secao]').forEach((b) => {
					if (b.dataset.pgSecao !== secao && b.dataset.pgSecao !== 'Diretoria') b.remove();
				});
				document.querySelectorAll('#pg-secoes .atv-chips__linha').forEach((l) => {
					if (!l.querySelector('[data-pg-secao]')) l.remove();
				});
				// Lista de atividades: só a do teste.
				document.querySelectorAll('.atvs-linha').forEach((a) => {
					if (!a.textContent.includes('Exemplo')) a.remove();
				});
				const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
				while (w.nextNode()) {
					let v = w.currentNode.nodeValue;
					for (const real of proibidos) v = v.split(real).join('Seção Exemplo');
					v = v.replace(/[\\w.-]+@e2e-cobranca\\.teste\\.gris/g, 'marina@exemplo.teste');
					if (v !== w.currentNode.nodeValue) w.currentNode.nodeValue = v;
				}
			}""",
			[SECAO, proibidos],
		)
		self.page.wait_for_timeout(200)

	def foto(self, nome, alvo="main"):
		if not self.prints:
			return
		self.page.mouse.move(0, 0)
		self.anonimizar()
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{nome}-{sufixo}.png"
		local = self.page.locator("body" if alvo == "tela" else alvo).first
		visivel = local.inner_text()
		for termo in proibidos:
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
				document.querySelectorAll('[data-e2e-sticky]').forEach((e) => {
					e.style.removeProperty('position');
					delete e.dataset.e2eSticky;
				});
			}"""
		)
		print(f"  print: {caminho.name}")

	def fechar(self):
		self.contexto.close()


def _esperar(page, metodo, acao, timeout=20000):
	with page.expect_response(lambda r: metodo in r.url, timeout=timeout) as info:
		acao()
	resposta = info.value
	corpo = resposta.json() if resposta.ok else {}
	return resposta, corpo.get("message")


def _previa(page, acao):
	"""Ação que muda o formulário: espera a prévia (com a pausa de digitação) voltar."""
	_esperar(page, "salvar_cobranca", acao)
	page.wait_for_timeout(250)


def _valor(page, categoria, digitos):
	linha = page.locator(".pg-cat", has_text=categoria)
	_previa(page, lambda: linha.locator(".currency-input__display").fill(digitos))


def _data(page, raiz, dia, hora):
	"""Datepicker e timepicker pelo `value` do componente (o calendário em si é do design system)."""
	page.evaluate(
		"""([raiz, dia, hora]) => {
			document.querySelector(`${raiz}-hora`).value = hora;
			const d = document.querySelector(`${raiz}-dia`);
			d.value = dia;
			d.querySelector('input[type=hidden]').dispatchEvent(new Event('change', { bubbles: true }));
		}""",
		[raiz, dia, hora],
	)


def _texto(page, seletor):
	return " ".join(page.locator(seletor).first.inner_text().split())


def _ajustar(t, nome, tipo, valor=None, justificativa="Combinado com a família."):
	page = t.page
	if t.celular:
		page.locator(".atv-lista-pessoas [data-folha]", has_text=nome).click()
		page.locator("#atv-dlg [data-pg-ajustar]").click()
	else:
		page.locator(".atv-tabela tr", has_text=nome).locator("[data-pg-ajustar]").click()
	page.wait_for_selector("#atv-dlg [data-pg-aj-tipo]", timeout=10000)
	page.locator(f'#atv-dlg [data-pg-aj-tipo="{tipo}"]').click()
	if valor:
		page.locator("#pg-aj-valor-campo").fill(valor)
	if tipo != "Integral":
		page.locator("#pg-aj-justificativa").fill(justificativa)


def configurar_e_agendar(t, ctx):
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=pagamentos")
	page.wait_for_selector("#pg-form:not([hidden]) .pg-cat", timeout=20000)
	checa("selo do cabeçalho em rascunho", _texto(page, "#atv-selo-cobranca"), "Cobrança em rascunho")
	verdade("timeline no rascunho", "Rascunho" in _texto(page, "#pg-tempo-form"))
	checa(
		"categorias padrão",
		[" ".join(x.split()) for x in page.locator(".pg-cat__texto b").all_inner_texts()],
		["Beneficiário", "Escotista"],
	)

	_valor(page, "Beneficiário", "18000")
	_valor(page, "Escotista", "12000")
	checa(
		"valor formatado pelo currency-input",
		page.locator(".pg-cat", has_text="Beneficiário").locator(".currency-input__display").input_value(),
		"R$ 180,00",
	)
	verdade("resumo da prévia: previsto R$ 780", "R$ 780" in _texto(page, "#pg-resumo"))

	inicio = (datetime_agora() + timedelta(days=3)).strftime("%Y-%m-%d")
	limite = (datetime_agora() + timedelta(days=20)).strftime("%Y-%m-%d")
	_previa(page, lambda: _data(page, "#pg-inicio", inicio, "08:00"))
	_previa(page, lambda: _data(page, "#pg-limite", limite, "23:59"))
	verdade("resumo avisa quem recebe o link", "recebem o link do Gris" in _texto(page, "#pg-resumo"))

	_, r = _esperar(page, "salvar_cobranca", lambda: page.locator("#pg-salvar-rascunho").click())
	checa("salvar rascunho: status", r and r.get("status"), "Rascunho")
	page.wait_for_selector("#pg-form:not([hidden]) .pg-cat", timeout=10000)

	# Participantes: coluna Valor e o diálogo de isenção.
	page.locator("#atv-aba-participantes").click()
	page.wait_for_selector(".atv-tabela tbody tr", timeout=15000)
	verdade(
		"valor na coluna Pagamento", page.locator(".atv-tabela tbody .pg-pagamento .pg-valor").count() == 5
	)
	_ajustar(t, "Carla Exemplo", "Isento")
	t.foto("isencao-dialogo", "#atv-dlg .atv-dlg__caixa")
	_esperar(page, "ajustar_valor", lambda: page.locator('#atv-dlg [data-pg-acao="salvar-ajuste"]').click())
	page.wait_for_timeout(600)
	_ajustar(t, "Bruno Exemplo", "Reduzido", "9000")
	verdade(
		"ajuda do valor reduzido com o preço",
		"menor que R$ 180,00" in _texto(page, "#pg-aj-valor-ajuda"),
	)
	_esperar(page, "ajustar_valor", lambda: page.locator('#atv-dlg [data-pg-acao="salvar-ajuste"]').click())
	page.wait_for_selector(".atv-tabela tr:has-text('Bruno Exemplo') .pg-valor small", timeout=10000)
	checa(
		"linha do reduzido",
		_texto(page, ".atv-tabela tr:has-text('Bruno Exemplo') .pg-valor"),
		"R$ 90,00 reduzido, de R$ 180,00",
	)
	checa(
		"linha do isento",
		_texto(page, ".atv-tabela tr:has-text('Carla Exemplo') .pg-valor"),
		"R$ 0,00 isento",
	)
	t.foto("participantes-valores")

	# De volta à cobrança: 2 categorias, 1 isento e 1 reduzido.
	page.locator("#atv-aba-pagamentos").click()
	page.wait_for_selector("#pg-form:not([hidden]) .pg-cat", timeout=15000)
	page.wait_for_function(
		"() => (document.querySelector('#pg-resumo') || {}).textContent.includes('isento')", timeout=15000
	)
	resumo = _texto(page, "#pg-resumo")
	verdade("resumo: 3 \u00d7 R$ 180,00", "3 \u00d7 R$ 180,00" in resumo)
	verdade("resumo: 2 \u00d7 R$ 120,00", "2 \u00d7 R$ 120,00" in resumo)
	verdade(
		"resumo: 1 isento · 1 reduzido \u2212 R$ 270,00", "1 isento · 1 reduzido \u2212 R$ 270,00" in resumo
	)
	verdade("resumo: previsto R$ 510", "Previsto R$ 510" in resumo)
	t.foto("config-rascunho")

	_esperar(page, "salvar_cobranca", lambda: page.locator("#pg-revisar").click())
	page.wait_for_selector("#atv-dlg .pg-plano", timeout=10000)
	dialogo = _texto(page, "#atv-dlg [data-passo=dinamico]")
	verdade("confirmação: título", "Agendar a cobrança?" in dialogo)
	verdade("confirmação: abre em", "Abre em" in dialogo)
	verdade("confirmação: mensagens (irmãos juntos)", "3 mensagens no WhatsApp" in dialogo)
	verdade("confirmação: fecha em", "Fecha em" in dialogo)
	t.foto("confirmar-agendamento", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(
		page, "salvar_cobranca", lambda: page.locator('#atv-dlg [data-pg-acao="confirmar"]').click()
	)
	checa("agendar: status", r and r.get("status"), "Agendado")
	page.wait_for_selector("#pg-vista:not([hidden]) .pg-numeros", timeout=15000)
	checa("selo do cabeçalho agendado", _texto(page, "#atv-selo-cobranca"), "Cobrança agendada")
	checa(
		"banco: Agendado",
		_banco().db.get_value("Financeiro da Atividade", ctx["atividade"], "status"),
		"Agendado",
	)
	checa(
		"banco: ninguém liberado antes da abertura",
		sorted(
			set(
				_banco().get_all(
					"Participante da Atividade",
					filters={"atividade": ctx["atividade"]},
					pluck="status_pagamento",
				)
			)
		),
		["Isento", "Não liberado"],
	)
	t.foto("agendada")

	# Editar: início ontem → abre agora.
	page.locator('[data-pg-acao="editar"]').click()
	page.wait_for_selector("#pg-form:not([hidden]) .pg-cat", timeout=10000)
	checa("editar: botão", _texto(page, "#pg-revisar"), "Revisar e salvar")
	ontem = (datetime_agora() - timedelta(days=1)).strftime("%Y-%m-%d")
	_previa(page, lambda: _data(page, "#pg-inicio", ontem, "08:00"))
	_esperar(page, "salvar_cobranca", lambda: page.locator("#pg-revisar").click())
	page.wait_for_selector("#atv-dlg .pg-plano", timeout=10000)
	dialogo = _texto(page, "#atv-dlg [data-passo=dinamico]")
	verdade("editar: o pagamento abre agora", "O pagamento abre agora" in dialogo)
	_, r = _esperar(
		page, "salvar_cobranca", lambda: page.locator('#atv-dlg [data-pg-acao="confirmar"]').click()
	)
	checa("editar: status", r and r.get("status"), "Recebendo")
	page.wait_for_selector("#pg-vista:not([hidden]) .pg-numeros", timeout=15000)
	checa(
		"banco: Ana aguardando",
		_banco().db.get_value("Participante da Atividade", ctx["ana"], "status_pagamento"),
		"Aguardando",
	)


def datetime_agora():
	from frappe.utils import now_datetime

	return now_datetime()


def acompanhar(t, ctx):
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=pagamentos")
	page.wait_for_selector("#pg-vista:not([hidden]) .pg-numeros", timeout=20000)
	numeros = _texto(page, ".pg-numeros")
	verdade("acompanhamento: arrecadado R$ 180", "Arrecadado R$ 180" in numeros)
	verdade("acompanhamento: 1 de 4 pagos + 1 isento", "1 de 4" in numeros and "+ 1 isento" in numeros)
	verdade("acompanhamento: falta R$ 330", "Falta receber R$ 330" in numeros)
	pendentes = _texto(page, ".pg-pendentes")
	verdade("quem falta: Bruno, Marina e Sara", all(n in pendentes for n in ("Bruno", "Marina", "Sara")))
	verdade("quem falta: Ana pagou", "Ana Exemplo" not in pendentes)
	checa("selo do cabeçalho", _texto(page, "#atv-selo-cobranca"), "Cobrança aberta")
	t.foto("recebendo")
	page.locator("#atv-aba-participantes").click()
	if t.celular:
		page.wait_for_selector(".atv-lista-pessoas li", timeout=15000)
		page.locator(".atv-lista-pessoas [data-folha]", has_text="Sara Exemplo").click()
		page.wait_for_selector("#atv-dlg .atv-folha", timeout=10000)
		verdade(
			"folha: Isenção ou valor reduzido",
			page.locator("#atv-dlg .atv-folha [data-pg-ajustar]").count() == 1,
		)
		t.foto("folha-pessoa", "#atv-dlg .atv-dlg__caixa")
	else:
		page.wait_for_selector(".atv-tabela tbody tr", timeout=15000)
		checa(
			"Ana paga na lista",
			_texto(page, ".atv-tabela tr:has-text('Ana Exemplo') .atv-status"),
			"Pago",
		)
		verdade(
			"quem pagou não tem ajuste",
			page.locator(".atv-tabela tr:has-text('Ana Exemplo') [data-pg-ajustar]").count() == 0,
		)
		verdade(
			"resumo da lista em dinheiro",
			"R$ 180,00 recebidos de R$ 510,00" in _texto(page, ".atv-resumo-lista"),
		)
		t.foto("participantes-pago")


def lista(t, ctx):
	page = t.page
	t.abrir("/calendario/atividades")
	chip = page.locator('[data-rapido="cobranca"]')
	checa("atalho da lista (com a contagem)", _texto(page, '[data-rapido="cobranca"]'), "Cobrança aberta 1")
	chip.click()
	page.wait_for_timeout(300)
	linha = page.locator(".atvs-linha", has_text=TITULO)
	checa("lista: atividade no atalho", linha.count(), 1)
	verdade("lista: selo com o status", "Cobrança aberta" in " ".join(linha.inner_text().split()))
	t.foto("lista-cobranca-aberta")


def financeiro_so_acompanha(browser, sids, ctx, prints):
	t = Tela(browser, sids["financeiro"], DESKTOP, None)
	try:
		t.abrir(f"/calendario/atividades/{ctx['atividade']}?aba=pagamentos")
		t.page.wait_for_selector("#pg-vista:not([hidden]) .pg-numeros", timeout=20000)
		checa("financeiro: sem Editar", t.page.locator('[data-pg-acao="editar"]').count(), 0)
		checa("financeiro: sem formulário", t.page.locator("#pg-form").count(), 0)
	finally:
		t.fechar()
	t = Tela(browser, sids["sem"], DESKTOP, None)
	try:
		t.abrir("/calendario/atividades")
		r = t.page.request.post(
			f"{BASE}/api/method/gris.api.atividades.cobranca.abrir_cobranca",
			data={"atividade": ctx["atividade"]},
			headers={
				"X-Frappe-CSRF-Token": t.page.evaluate("() => (window.frappe && frappe.csrf_token) || ''")
			},
		)
		checa("sem papel: abrir_cobranca", r.status, 403)
		r = t.page.request.post(
			f"{BASE}/api/method/gris.api.atividades.cobranca.gerar_link_pagamento",
			data={"participante": ctx["bruno"]},
			headers={
				"X-Frappe-CSRF-Token": t.page.evaluate("() => (window.frappe && frappe.csrf_token) || ''")
			},
		)
		checa("sem papel: gerar link de outra pessoa", r.status, 403)
	finally:
		t.fechar()


def conferir_pagamento(ctx, cobranca):
	frappe = _banco()
	checa(
		"banco: Ana paga pela cobrança",
		frappe.db.get_value("Participante da Atividade", ctx["ana"], ["status_pagamento", "cobranca"]),
		("Pago", cobranca),
	)
	checa(
		"banco: um crédito no extrato",
		frappe.get_all(
			"Transacao Extrato Geral", filters={"name": ["like", f"COBIP-{cobranca}%"]}, pluck="name"
		),
		[f"COBIP-{cobranca}"],
	)
	checa(
		"banco: arrecadado",
		frappe.db.get_value("Financeiro da Atividade", ctx["atividade"], "total_arrecadado"),
		180,
	)
	checa("banco: order_nsu da atividade", cobranca.startswith("AT-"), True)


def _navegador(pw):
	return pw.chromium.launch(
		executable_path=CHROME, args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"]
	)


def cenarios(ctx, prints):
	from playwright.sync_api import sync_playwright

	sids = {
		"coord": sid_de(ctx["coord_user"]),
		"financeiro": sid_de(ctx["financeiro_user"]),
		"sem": sid_de(ctx["sem_papel"]),
	}
	with sync_playwright() as pw:
		browser = _navegador(pw)

		def rodar(viewport, cenario):
			t = Tela(browser, sids["coord"], viewport, prints)
			try:
				cenario(t, ctx)
				return True
			except Exception as erro:
				falhas.append(f"{cenario.__name__}: {erro!r}")
				if prints:
					t.page.screenshot(path=str(prints / f"falha-{cenario.__name__}.png"), full_page=True)
				return False
			finally:
				t.fechar()

		if rodar(DESKTOP, configurar_e_agendar):
			cobranca = pagar_em_processo(ctx["ana"])
			conferir_pagamento(ctx, cobranca)
			rodar(DESKTOP, acompanhar)
			rodar(CELULAR, acompanhar)
			rodar(DESKTOP, lista)
			financeiro_so_acompanha(browser, sids, ctx, prints)
		browser.close()


def main():
	import frappe

	prints = None
	if "--prints" in sys.argv:
		prints = pathlib.Path(sys.argv[sys.argv.index("--prints") + 1])
		prints.mkdir(parents=True, exist_ok=True)
	frappe.init(site=SITE, sites_path="/workspace/frappe-bench/sites")
	frappe.connect()
	try:
		limpar()
		travar_saidas()
		preparar_anonimizacao()
		ctx = semear()
		cenarios(ctx, prints)
	finally:
		limpar()
		destravar_saidas()
		frappe.destroy()
	if falhas:
		print("\nFALHAS:")
		for f in falhas:
			print(" -", f)
		sys.exit(1)
	print("\nTudo certo.")


if __name__ == "__main__":
	main()
