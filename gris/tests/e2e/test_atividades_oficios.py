"""Validação ponta a ponta dos ofícios (fase 5 das atividades do calendário).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_oficios.py \
        [--prints DIR] [--pdf ARQUIVO] [--previa]

Cobre, com uma coordenadora sem papel do calendário:
  - página da atividade: item "Ofícios" no cartão Preparação e a ação "Gerar ofício", que abre
    o formulário com a atividade já escolhida;
  - formulário no computador: dados da atividade preenchidos (3 crianças, 3 adultos, pela idade
    na data de início), destinatário livre, campo alterado com a marca e "voltar ao automático",
    total seguindo a soma, prévia destacando o que mudou, troca de modelo;
  - "Baixar PDF": número na primeira exportação, URL do ofício, PDF baixado com o valor
    alterado; participantes intactos; exportar de novo mantém o número;
  - "Abrir no Google Docs" com a pasta dos ofícios vazia: o erro volta como aviso, sem chamar o
    Google; o caminho com o Google roda em processo, com o cliente simulado;
  - lista /administracao/oficios: modelos, ofício gerado, busca e "Duplicar" (que recebe o número
    seguinte);
  - celular: "Preencher" e "Prévia" em abas e as ações no rodapé;
  - quem não gere: sem papel recebe 403; a coordenadora não abre o ofício de outra atividade.

Nada vai para o Google, o WhatsApp ou o e-mail. Dados fictícios ("Exemplo"), apagados no fim;
o contador de números do ano volta ao que era. Os dados reais da UEL que a folha mostra são
trocados por "Exemplo" no navegador antes de cada print, e a conferência recusa o print se
sobrar algum.
"""

import base64
import json
import pathlib
import sys
from unittest.mock import MagicMock, patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-oficios.teste.gris"
MARCA = "e2eofc"
SECOES = (("Tropa Exemplo", "Escoteiro"), ("Clã Exemplo", "Pioneiro"))

PRESIDENTE = "Diretora Presidente Exemplo"

CELULAR = {"width": 390, "height": 844}
DESKTOP = {"width": 1360, "height": 960}

UEL_EXEMPLO = {
	"nome": "Grupo Escoteiro Exemplo",
	"numeral": "000/PR",
	"cnpj": "00.000.000/0001-00",
	"endereco": "Rua Exemplo, 100 \u2013 Centro",
	"cidade": "Curitiba",
	"cidade_uf": "Curitiba \u2013 PR",
}

falhas = []
proibidos = []  # textos reais do dev.gris que não podem sair num print
trocas = {}  # real → exemplo, aplicadas no navegador antes do print
estado_inicial = {}


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def verdade(rotulo, valor):
	checa(rotulo, bool(valor), True)


def preparar_anonimizacao():
	import frappe

	from gris.api.atividades import oficios

	uel = oficios.dados_da_uel()
	pares = {
		uel["nome"]: UEL_EXEMPLO["nome"],
		uel["numeral"]: UEL_EXEMPLO["numeral"],
		uel["cnpj"]: UEL_EXEMPLO["cnpj"],
		uel["endereco"]: UEL_EXEMPLO["endereco"],
		uel["cidade_uf"]: UEL_EXEMPLO["cidade_uf"],
		uel["cidade"]: UEL_EXEMPLO["cidade"],
	}
	trocas.clear()
	# Os mais longos primeiro: "Santo André - SP" antes de "Santo André".
	for real in sorted((r for r in pares if r and r.strip()), key=len, reverse=True):
		trocas[real] = pares[real]
	secoes = frappe.db.sql(
		"select distinct secao from tabAssociado where ifnull(secao, '') != ''", pluck=True
	)
	ficticias = {s for s, _ in SECOES}
	proibidos[:] = [t for t in [*secoes, *trocas] if t and t not in ficticias and len(t) > 3]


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


def _associado(nome, categoria, nascimento, secao="", ramo="", telefone="", usuario=None):
	import frappe

	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": nome,
			"cpf": f"{MARCA}{frappe.generate_hash(length=20)}",
			"data_de_nascimento": nascimento,
			"categoria": categoria,
			"secao": secao,
			"ramo": ramo,
			"telefone": telefone or "41 90000-0099",
			"validade_registro": "2027-12-31",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	if usuario:
		# Direto no banco: pelo save, o id@escoteiros chamaria o Workspace Google de verdade.
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", usuario, update_modified=False)
	return doc.name


def _presidente_exemplo():
	"""Lotação de presidente começando hoje (a mais recente vence): assina "Diretora Exemplo".

	Linha crua, sem save do Associado: o save dispara a sincronização de funções.
	"""
	import frappe
	from frappe.utils import today

	from gris.utils.diretoria import funcao_do_presidente

	associado = _associado(PRESIDENTE, "Dirigente", "1975-05-05")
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
	return associado


def _atividade(id_, **campos):
	import frappe

	return (
		frappe.get_doc({"doctype": "Calendario", "id": f"{MARCA}-{id_}", **campos})
		.insert(ignore_permissions=True)
		.name
	)


def semear():
	import frappe

	from gris.api.atividades import participantes

	frappe.set_user("Administrator")
	coord_user = _usuario(f"coordenadora@{DOMINIO}", "Marina")
	outra_user = _usuario(f"outra@{DOMINIO}")
	sem_papel = _usuario(f"sem-papel@{DOMINIO}")
	coordenadora = _associado(
		"Marina Exemplo", "Escotista", "1986-04-02", "Tropa Exemplo", "Escoteiro", "41 90000-0001", coord_user
	)
	outra = _associado("Rafael Exemplo", "Escotista", "1991-08-15", "Clã Exemplo", "Pioneiro", "", outra_user)
	_associado("Sara Exemplo", "Escotista", "1995-01-20", "Tropa Exemplo", "Escoteiro")
	for nome, nascimento in (
		("Ana Exemplo", "2014-02-10"),
		("Bruno Exemplo", "2013-07-21"),
		("Carla Exemplo", "2015-01-30"),
	):
		# Sem ramo: senão os escotistas reais do ramo entram na lista pelo ramo.
		_associado(nome, "Beneficiário", nascimento, "Tropa Exemplo")
	_presidente_exemplo()

	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		acampamento = _atividade(
			"acampamento",
			atividade="Acampamento de Outono",
			inicio="2027-03-13 07:30:00",
			termino="2027-03-15 16:00:00",
			local="Sítio Recanto Exemplo",
			nivel="Local",
			endereco="Estrada do Exemplo, km 12, Campo Largo - PR",
			cidade="Campo Largo",
			uf="PR",
			tem_participantes=1,
			secoes=[{"secao": s} for s, _ in SECOES],
			coordenadores=[{"associado": coordenadora}],
		)
		alheia = _atividade(
			"alheia",
			atividade="Excursão Exemplo do Clã",
			inicio="2027-04-10 08:00:00",
			termino="2027-04-10 18:00:00",
			local="Parque Exemplo",
			tem_participantes=0,
			secoes=[{"secao": "Clã Exemplo"}],
			coordenadores=[{"associado": outra}],
		)
	participantes.gerar_participantes(acampamento, previa=0)
	frappe.db.commit()
	return {
		"acampamento": acampamento,
		"alheia": alheia,
		"coord_user": coord_user,
		"outra_user": outra_user,
		"sem_papel": sem_papel,
	}


def guardar_estado_inicial():
	import frappe
	from frappe.utils import getdate

	chave = f"OFICIO-{getdate().year}"
	linha = frappe.db.sql("select `current` from `tabSeries` where name = %s", (chave,))
	estado_inicial["serie"] = (chave, linha[0][0] if linha else None)
	estado_inicial["pasta"] = frappe.db.get_singles_dict("Configuracoes de Atividades").get(
		"pasta_oficios_drive"
	)


def limpar():
	import frappe

	frappe.db.rollback()
	frappe.set_user("Administrator")
	atividades = frappe.get_all("Calendario", filters={"id": ["like", f"{MARCA}-%"]}, pluck="name")
	for oficio in frappe.get_all("Oficio", filters={"atividade": ["in", atividades or [""]]}, pluck="name"):
		for arquivo in frappe.get_all(
			"File", filters={"attached_to_doctype": "Oficio", "attached_to_name": oficio}, pluck="name"
		):
			frappe.delete_doc("File", arquivo, force=True, ignore_permissions=True)
		frappe.delete_doc("Oficio", oficio, force=True, ignore_permissions=True)
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		for nome in atividades:
			frappe.delete_doc("Calendario", nome, force=True, ignore_permissions=True)
	# Pela seção e pelo nome: o CPF não serve de marca (o Associado o transforma ao salvar).
	associados = frappe.get_all("Associado", filters={"secao": ["in", [s for s, _ in SECOES]]}, pluck="name")
	associados += frappe.get_all("Associado", filters={"nome_completo": PRESIDENTE}, pluck="name")
	for nome in associados:
		frappe.db.delete("Participante da Atividade", {"pessoa": nome})
		frappe.db.delete("Funcao do Associado", {"parent": nome, "parenttype": "Associado"})
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
	for email in frappe.get_all("User", filters={"name": ["like", f"%@{DOMINIO}"]}, pluck="name"):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	if "serie" in estado_inicial:
		chave, atual = estado_inicial["serie"]
		if atual is None:
			frappe.db.delete("Series", {"name": chave})
		else:
			frappe.db.sql("update `tabSeries` set `current` = %s where name = %s", (atual, chave))
	frappe.db.commit()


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
		self.contexto = browser.new_context(
			viewport=viewport, service_workers="block", has_touch=True, accept_downloads=True
		)
		self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		# Nada sai para o Google pelo navegador.
		for padrao in ("**://*.google.com/**", "**://*.googleapis.com/**", "**://*.gstatic.com/**"):
			self.contexto.route(padrao, lambda r: r.abort())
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
			"""([trocas, logo]) => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = 'none'));
				const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
				trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
				trocar('.portal-user-trigger__name', 'Marina Exemplo');
				trocar('.portal-user-trigger__email', 'marina@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
				document.querySelectorAll('.ofc-logo, .portal-brand img').forEach((e) => (e.src = logo));
				const troca = (texto) => {
					let v = texto;
					for (const [real, exemplo] of trocas) v = v.split(real).join(exemplo);
					return v.replace(/[\\w.-]+@e2e-oficios\\.teste\\.gris/g, 'marina@exemplo.teste');
				};
				const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
				while (w.nextNode()) {
					const v = troca(w.currentNode.nodeValue);
					if (v !== w.currentNode.nodeValue) w.currentNode.nodeValue = v;
				}
				document.querySelectorAll('input.input, textarea').forEach((e) => (e.value = troca(e.value)));
			}""",
			[list(trocas.items()), "/assets/gris/images/icons/logo_gris.png"],
		)
		self.page.wait_for_timeout(200)

	def foto(self, nome, alvo="main"):
		if not self.prints:
			return
		self.page.mouse.move(0, 0)  # sem tooltip de hover no print
		self.page.evaluate(
			"() => document.querySelectorAll('input, textarea').forEach((e) => (e.spellcheck = false))"
		)
		self.anonimizar()
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{nome}-{sufixo}.png"
		local = self.page.locator("body" if alvo == "tela" else alvo).first
		visivel = local.inner_text() + " ".join(
			self.page.eval_on_selector_all("input.input, textarea", "(els) => els.map((e) => e.value)")
		)
		for termo in proibidos:
			if termo in visivel:
				falhas.append(f"print {caminho.name} mostraria {termo!r}")
		if alvo == "tela":
			self.page.screenshot(path=str(caminho))
		else:
			# Barra do topo e prévia são sticky: no print de um elemento mais alto
			# que a janela elas saem no meio, por cima do conteúdo.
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


def _resposta(page, metodo, acao):
	with page.expect_response(lambda r: metodo in r.url, timeout=30000) as info:
		acao()
	return info.value


def _escolher(page, select_id, texto):
	"""Select do Basecoat: abre o gatilho e clica a opção pelo texto."""
	page.locator(f"#{select_id}-trigger").click()
	page.locator(f"#{select_id} [role=option]", has_text=texto).first.click()


def _campo(page, chave):
	return page.locator(f'[data-campo="{chave}"]')


def _digitar(page, chave, valor):
	"""Digita num campo automático e espera a prévia voltar do servidor."""
	entrada = page.locator(f'[data-auto="{chave}"]')
	with page.expect_response(lambda r: "oficios.montar" in r.url, timeout=15000):
		entrada.fill(valor)
	page.wait_for_timeout(250)


def _valor(page, chave):
	return page.locator(f'[data-auto="{chave}"]').input_value()


# ---------------------------------------------------------------------------
# Cenários
# ---------------------------------------------------------------------------


def da_pagina_da_atividade(t, ctx):
	print("\n[coordenadora, computador] página da atividade → aba Ofícios → Novo ofício")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}")
	verdade("capa sem Gerar ofício", page.locator(".atv-cabeca", has_text="Gerar ofício").count() == 0)
	item = page.locator(".atv-prep__item", has_text="Ofícios")
	checa("Preparação: item Ofícios", item.locator(".atv-prep__estado").inner_text().strip(), "Nenhum gerado")
	checa("item abre a aba Ofícios", item.get_attribute("data-ir-aba"), "oficios")
	t.foto("preparacao", ".atv-prep")
	item.click()
	page.wait_for_selector("#atv-oficios", state="visible", timeout=10000)
	verdade("aba vazia com o mascote", page.locator("#atv-oficios .empty img").count() == 1)
	verdade(
		"link para a lista geral",
		page.locator('#atv-oficios a[href="/administracao/oficios"]').count() == 1,
	)
	t.foto("aba-oficios-vazia", "#atv-oficios")
	novo = page.locator("#atv-oficios .empty-actions").get_by_text("Novo ofício")
	if page.locator("#atv-oficios .empty-actions [role=menu], #atv-oficios .empty-actions [popover]").count():
		novo.click()
		page.locator("#atv-oficios [role=menuitem]", has_text="Acampamento").first.click()
	else:
		novo.click()
	page.wait_for_selector("#ofc-automaticos [data-campo]", timeout=15000)
	checa(
		"atividade já escolhida",
		page.locator("#ofc-atividade-trigger").inner_text().strip()[:21],
		"Acampamento de Outono",
	)
	checa("modelo padrão", page.locator("#ofc-modelo-trigger").inner_text().strip(), "Acampamento")
	checa("crianças pela idade", _valor(page, "qtd_criancas"), "3")
	checa("adultos", _valor(page, "qtd_adultos"), "3")
	checa("total", _valor(page, "qtd_total"), "6")
	checa("período", _valor(page, "periodo"), "13 a 15 de março de 2027")
	checa("quem assina", _valor(page, "assinante_nome"), "Diretora Presidente Exemplo")
	previa = page.locator("#ofc-previa").inner_text()
	verdade("prévia com a atividade", "Acampamento de Outono" in previa)
	verdade("prévia com o número provisório", "Ofício nº" in previa)
	verdade("nota do número", "é reservado quando você exportar" in page.locator("#ofc-nota").inner_text())


def preencher_e_exportar(t, ctx):
	import frappe

	print("\n[coordenadora, computador] preencher, alterar, voltar e baixar PDF")
	page = t.page
	t.abrir(f"/administracao/oficios/novo?atividade={ctx['acampamento']}")
	page.wait_for_selector("#ofc-automaticos [data-campo]", timeout=15000)
	antes = frappe.get_all(
		"Participante da Atividade",
		filters={"atividade": ctx["acampamento"]},
		fields=["name", "adulto", "removido"],
	)

	with page.expect_response(lambda r: "oficios.montar" in r.url, timeout=15000):
		page.fill("#ofc-l-destinatario_nome", "Fulano Exemplo")
	page.fill("#ofc-l-destinatario_cargo", "Secretário de Meio Ambiente")
	with page.expect_response(lambda r: "oficios.montar" in r.url, timeout=15000):
		page.fill("#ofc-l-destinatario_orgao", "Prefeitura de Campo Largo")
	page.wait_for_timeout(300)

	_digitar(page, "qtd_adultos", "4")
	checa(
		"adultos alterado", _campo(page, "qtd_adultos").locator(".ofc-tag").inner_text().strip(), "alterado"
	)
	checa("total segue a soma", _valor(page, "qtd_total"), "7")
	verdade("dica 'era 3'", "era 3" in _campo(page, "qtd_adultos").inner_text())
	verdade(
		"prévia destaca o que mudou", page.locator("#ofc-previa mark.ofc-mudou", has_text="4").count() >= 1
	)

	_campo(page, "qtd_adultos").locator("[data-voltar]").click()
	page.wait_for_timeout(700)
	checa("voltou ao automático", _valor(page, "qtd_adultos"), "3")
	checa("total voltou", _valor(page, "qtd_total"), "6")
	checa("sem marca", _campo(page, "qtd_adultos").locator(".ofc-tag").inner_text().strip(), "da atividade")

	_digitar(page, "qtd_adultos", "4")
	page.fill("#ofc-l-texto_adicional", "Informamos que haverá uso de fogareiro a gás em área isolada.")
	_digitar(page, "local", "Sítio Recanto Exemplo, área das barracas")
	page.wait_for_timeout(400)
	t.foto("formulario", "main")

	with page.expect_download(timeout=60000) as download:
		r = _resposta(
			page, "oficios.exportar_pdf", lambda: page.locator("#ofc-acoes-topo [data-exportar=pdf]").click()
		)
	checa("exportar_pdf HTTP", r.status, 200)
	dados = r.json()["message"]
	arquivo = download.value.path()
	conteudo = pathlib.Path(arquivo).read_bytes()
	verdade("PDF baixado", conteudo.startswith(b"%PDF"))
	import fitz

	with fitz.open(stream=conteudo, filetype="pdf") as pdf:
		texto = " ".join(p.get_text() for p in pdf)
	texto = " ".join(texto.split())
	verdade("PDF com o número", f"Ofício nº {dados['numero']}" in texto)
	verdade("PDF com o valor alterado (fiel à prévia)", "área das barracas" in texto and "4 adultos" in texto)
	verdade("PDF com o destinatário", "Prefeitura de Campo Largo" in texto)
	verdade("PDF com o texto adicional", "fogareiro a gás" in texto)

	page.wait_for_timeout(800)
	checa("URL do ofício", page.url.endswith(f"/administracao/oficios/{dados['oficio']}"), True)
	checa(
		"título com o número",
		page.locator("#ofc-titulo").inner_text().strip(),
		f"Ofício nº {dados['numero']}",
	)
	verdade("modelo travado", page.locator("#ofc-modelo-trigger").is_disabled())

	_banco()
	doc = frappe.get_doc("Oficio", dados["oficio"])
	checa("Oficio.numero", doc.numero, dados["numero"])
	checa("alterados", sorted(json.loads(doc.alterados)), ["local", "qtd_adultos", "qtd_total"])
	depois = frappe.get_all(
		"Participante da Atividade",
		filters={"atividade": ctx["acampamento"]},
		fields=["name", "adulto", "removido"],
	)
	checa("participantes intactos", sorted(map(str, depois)), sorted(map(str, antes)))
	ctx["oficio"] = dados["oficio"]
	ctx["numero"] = dados["numero"]

	print("\n  exportar de novo")
	t.abrir(f"/administracao/oficios/{dados['oficio']}")
	checa("reaberto com o valor alterado", _valor(page, "qtd_adultos"), "4")
	with page.expect_download(timeout=60000):
		r = _resposta(
			page, "oficios.exportar_pdf", lambda: page.locator("#ofc-acoes-topo [data-exportar=pdf]").click()
		)
	checa("mesmo número", r.json()["message"]["numero"], dados["numero"])

	print("\n  Google Docs sem pasta configurada: aviso, sem Google")
	if (frappe.db.get_singles_dict("Configuracoes de Atividades").get("pasta_oficios_drive") or "").strip():
		falhas.append("pasta dos ofícios configurada no dev.gris: o botão do Google não foi clicado")
		return
	r = _resposta(
		page,
		"oficios.exportar_google_docs",
		lambda: page.locator("#ofc-acoes-topo [data-exportar=docs]").click(),
	)
	corpo = r.json()["message"]
	checa("Google: ok", corpo["ok"], False)
	verdade("Google: mensagem da pasta", "pasta dos ofícios" in corpo["erro"])
	page.wait_for_selector("#toaster .toast", timeout=5000)
	verdade("aviso na tela", "pasta dos ofícios" in page.locator("#toaster").inner_text())
	page.wait_for_timeout(300)
	if t.prints:
		page.locator("#toaster").screenshot(path=str(t.prints / "aviso-google-desktop.png"))


def google_simulado(ctx):
	"""Caminho do Google em processo, com o cliente simulado (o servidor web chamaria o real)."""
	import frappe

	from gris.api.atividades import oficios
	from gris.api.google_workspace import oficio_drive

	print("\n[em processo] Google Docs com o cliente simulado")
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
			r = oficios.exportar_google_docs({"oficio": ctx["oficio"]})
		frappe.db.commit()
	finally:
		frappe.set_user("Administrator")
	checa("Google simulado: ok", r["ok"], True)
	checa("Google simulado: mesmo número", r["numero"], ctx["numero"])
	checa(
		"cópia na pasta",
		drive.files.return_value.copy.call_args.kwargs["body"]["parents"],
		["1PastaExemploABCDEFGHIJKL"],
	)


def lista_e_duplicar(t, ctx):
	print("\n[coordenadora, computador] lista, busca e duplicar")
	page = t.page
	t.abrir("/administracao/oficios")
	checa(
		"modelos",
		page.locator(".ofcs-modelo h3").all_inner_texts()[:4],
		[
			"Acampamento",
			"Excursão / passeio",
			"Uso de espaço público",
			"Comunicação a autoridades",
		],
	)
	linhas = page.locator(".ofcs-linha[data-busca]")
	checa("um ofício gerado", linhas.count(), 1)
	verdade("ícone do Google Docs na linha", linhas.first.locator('a[target="_blank"]').count() == 1)
	t.foto("lista", "main")
	page.fill("#ofcs-busca", "nada disso")
	page.wait_for_timeout(150)
	verdade("busca sem resultado mostra o vazio", page.locator("#ofcs-sem-resultado").is_visible())
	page.fill("#ofcs-busca", "prefeitura")
	page.wait_for_timeout(150)
	checa("busca encontra", linhas.first.is_visible(), True)

	linhas.first.locator('a[aria-label^="Duplicar"]').click()
	page.wait_for_selector("#ofc-automaticos [data-campo]", timeout=15000)
	checa("duplicado: título", page.locator("#ofc-titulo").inner_text().strip(), "Novo ofício")
	checa("duplicado: valor alterado vem junto", _valor(page, "qtd_adultos"), "4")
	checa(
		"duplicado: destinatário vem junto",
		page.input_value("#ofc-l-destinatario_orgao"),
		"Prefeitura de Campo Largo",
	)
	_escolher(page, "ofc-modelo", "Comunicação a autoridades")
	page.wait_for_timeout(900)
	verdade(
		"troca de modelo muda a prévia",
		"comunicação de atividade com crianças e adolescentes" in page.locator("#ofc-previa").inner_text(),
	)
	with page.expect_download(timeout=60000):
		r = _resposta(
			page, "oficios.exportar_pdf", lambda: page.locator("#ofc-acoes-topo [data-exportar=pdf]").click()
		)
	novo = r.json()["message"]["numero"]
	seq = lambda n: int(n.split("/")[0])  # noqa: E731
	checa("duplicado recebe o número seguinte", seq(novo), seq(ctx["numero"]) + 1)

	t.abrir(f"/calendario/atividades/{ctx['acampamento']}")
	checa(
		"Preparação depois",
		t.page.locator(".atv-prep__item", has_text="Ofícios")
		.locator(".atv-prep__estado")
		.inner_text()
		.strip(),
		"2 gerados",
	)


def no_celular(t, ctx):
	print("\n[coordenadora, celular] preencher e prévia em abas")
	page = t.page
	t.abrir(f"/administracao/oficios/{ctx['oficio']}")
	page.wait_for_selector("#ofc-automaticos [data-campo]", timeout=15000)
	verdade("prévia escondida em Preencher", not page.locator("#ofc-previa").is_visible())
	verdade("ações no rodapé", page.locator("#ofc-acoes-baixo [data-exportar=pdf]").is_visible())
	largura = page.evaluate("document.documentElement.scrollWidth")
	checa("sem rolagem lateral", largura <= CELULAR["width"], True)
	t.foto("formulario", "tela")
	page.locator('.ofc-segmento [data-vista="previa"]').click()
	page.wait_for_timeout(200)
	verdade("prévia visível", page.locator("#ofc-previa").is_visible())
	t.foto("previa", "tela")
	t.abrir("/administracao/oficios")
	checa(
		"lista sem rolagem lateral",
		page.evaluate("document.documentElement.scrollWidth") <= CELULAR["width"],
		True,
	)
	t.foto("lista", "tela")


def sem_acesso(browser, sids, ctx):
	print("\n[sem papel e outra coordenadora] acesso")
	t = Tela(browser, sids["sem"], DESKTOP, None)
	try:
		r = t.abrir("/administracao/oficios")
		checa("sem papel: lista", r.status, 403)
		r = t.abrir(f"/administracao/oficios/{ctx['oficio']}")
		checa("sem papel: ofício", r.status, 403)
	finally:
		t.fechar()
	t = Tela(browser, sids["outra"], DESKTOP, None)
	try:
		r = t.abrir(f"/administracao/oficios/{ctx['oficio']}")
		checa("outra coordenadora: ofício alheio", r.status, 403)
		r = t.abrir("/administracao/oficios")
		checa("outra coordenadora: lista abre", r.status, 200)
		checa("outra coordenadora: nada na lista", t.page.locator(".ofcs-linha[data-busca]").count(), 0)
		r = t.page.request.get(
			f"{BASE}/api/method/gris.api.atividades.oficios.baixar_pdf?oficio={ctx['oficio']}"
		)
		checa("outra coordenadora: baixar PDF alheio", r.status, 403)
	finally:
		t.fechar()


def _navegador(pw):
	return pw.chromium.launch(
		executable_path=CHROME, args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"]
	)


def cenarios(ctx, prints):
	from playwright.sync_api import sync_playwright

	sids = {
		"coord": sid_de(ctx["coord_user"]),
		"outra": sid_de(ctx["outra_user"]),
		"sem": sid_de(ctx["sem_papel"]),
	}
	with sync_playwright() as pw:
		browser = _navegador(pw)
		roteiro = (
			(DESKTOP, da_pagina_da_atividade),
			(DESKTOP, preencher_e_exportar),
			(None, google_simulado),
			(DESKTOP, lista_e_duplicar),
			(CELULAR, no_celular),
		)
		for viewport, cenario in roteiro:
			if viewport is None:
				try:
					cenario(ctx)
				except Exception as erro:
					falhas.append(f"{cenario.__name__}: {erro!r}")
				continue
			t = Tela(browser, sids["coord"], viewport, prints)
			try:
				cenario(t, ctx)
			except Exception as erro:
				falhas.append(f"{cenario.__name__}: {erro!r}")
				if prints:
					t.page.screenshot(path=str(prints / f"falha-{cenario.__name__}.png"), full_page=True)
			finally:
				t.fechar()
			if "oficio" not in ctx and cenario is preencher_e_exportar:
				break
		if "oficio" in ctx:
			sem_acesso(browser, sids, ctx)
		browser.close()


def pdf_de_exemplo(ctx, destino):
	"""PDF das evidências: o ofício gerado pelo navegador, com a UEL e o logo de exemplo."""
	import fitz
	import frappe

	from gris.api.atividades import oficios

	_banco()
	frappe.set_user("Administrator")
	doc = frappe.get_doc("Oficio", ctx["oficio"])
	valores = json.loads(doc.valores)
	valores.update(
		nome_uel=UEL_EXEMPLO["nome"],
		numeral_uel=UEL_EXEMPLO["numeral"],
		cnpj_uel=UEL_EXEMPLO["cnpj"],
		cidade_data=valores["cidade_data"].replace(oficios.dados_da_uel()["cidade"], UEL_EXEMPLO["cidade"]),
	)
	doc.valores = json.dumps(valores, ensure_ascii=False)  # só em memória: não é salvo
	logo = pathlib.Path(
		frappe.get_app_path("gris", "public", "images", "icons", "logo_gris.png")
	).read_bytes()
	with (
		patch.object(oficios, "dados_da_uel", return_value=UEL_EXEMPLO),
		patch.object(
			oficios, "_logo_data_uri", return_value="data:image/png;base64," + base64.b64encode(logo).decode()
		),
	):
		conteudo = oficios.gerar_pdf(doc)
	destino.write_bytes(conteudo)
	with fitz.open(stream=conteudo, filetype="pdf") as pdf:
		texto = " ".join(p.get_text() for p in pdf)
		checa("PDF de exemplo: uma página", pdf.page_count, 1)
		for n, pagina in enumerate(pdf):
			pagina.get_pixmap(dpi=110).save(str(destino.with_name(f"{destino.stem}-p{n + 1}.png")))
	for termo in proibidos:
		if termo in texto:
			falhas.append(f"PDF de exemplo mostraria {termo!r}")
	print(f"  PDF: {destino}")


def previa(ctx, pasta):
	"""Só prints do formulário e da lista, para conferir o desenho (sem cenários)."""
	from playwright.sync_api import sync_playwright

	sid = sid_de(ctx["coord_user"])
	with sync_playwright() as pw:
		browser = _navegador(pw)
		for viewport in (DESKTOP, CELULAR):
			t = Tela(browser, sid, viewport, pasta)
			t.abrir(f"/administracao/oficios/novo?atividade={ctx['acampamento']}")
			t.page.wait_for_selector("#ofc-automaticos [data-campo]", timeout=15000)
			t.foto("previa-form", "tela" if t.celular else "main")
			t.abrir("/administracao/oficios")
			t.foto("previa-lista", "tela" if t.celular else "main")
			t.fechar()
		browser.close()


def main():
	import frappe

	prints = None
	if "--prints" in sys.argv:
		prints = pathlib.Path(sys.argv[sys.argv.index("--prints") + 1])
		prints.mkdir(parents=True, exist_ok=True)
	pdf = pathlib.Path(sys.argv[sys.argv.index("--pdf") + 1]) if "--pdf" in sys.argv else None
	frappe.init(site=SITE, sites_path="/workspace/frappe-bench/sites")
	frappe.connect()
	try:
		limpar()
		guardar_estado_inicial()
		preparar_anonimizacao()
		ctx = semear()
		if "--previa" in sys.argv:
			previa(ctx, prints)
		else:
			cenarios(ctx, prints)
			if pdf and "oficio" in ctx:
				pdf_de_exemplo(ctx, pdf)
	finally:
		limpar()
		frappe.destroy()
	if falhas:
		print("\nFALHAS:")
		for f in falhas:
			print(" -", f)
		sys.exit(1)
	print("\nTudo certo.")


if __name__ == "__main__":
	main()
