"""Validação ponta a ponta da lista e da página da atividade (fase 2 das atividades).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_pagina.py [--prints DIR]

Cobre o que só o navegador prova, em 1280 e 390 px:
  - a lista mostra uma linha por atividade (mesmo com duas seções) e os filtros rápidos;
  - a página abre na aba da URL, só com as abas que a atividade usa e que a pessoa vê;
  - gerar, adicionar e remover participantes, e o recarregamento preserva o estado;
  - "Editar dados gerais" chega à prévia (sem confirmar: gravar o Calendario avisa Métodos
    no WhatsApp de verdade);
  - visualizador só com Dados gerais e Segurança; coordenadora sem papel gere a dela;
  - o modal do /calendario leva à página.

Dados todos fictícios (nomes "Exemplo"), apagados no fim. As sessões são criadas em processo,
sem senha. Detalhes do devcontainer: browser em `executable_path` explícito e `dev.gris`
mapeado no resolver (ver test_administracao_organograma.py).
"""

import pathlib
import random
import sys
from unittest.mock import patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-atividades.teste.gris"
MARCA = "e2eatv"
SECOES = (("Tropa Exemplo", "Escoteiro"), ("Clã Exemplo", "Pioneiro"))

DESKTOP = {"width": 1280, "height": 900}
CELULAR = {"width": 390, "height": 844}

falhas = []
criados = {"Associado": [], "Responsavel": [], "Calendario": [], "User": []}


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def verdade(rotulo, valor):
	checa(rotulo, bool(valor), True)


# ---------------------------------------------------------------------------
# Semeadura
# ---------------------------------------------------------------------------


def _cpf() -> str:
	base = [random.randint(0, 9) for _ in range(9)]
	for _ in range(2):
		soma = sum(d * p for d, p in zip(base, range(len(base) + 1, 1, -1), strict=False))
		resto = (soma * 10) % 11
		base.append(0 if resto == 10 else resto)
	return "".join(map(str, base))


def _usuario(email, papeis=()):
	import frappe

	doc = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": "Teste", "send_welcome_email": 0}
	).insert(ignore_permissions=True)
	for papel in papeis:
		doc.append("roles", {"role": papel})
	doc.save(ignore_permissions=True)
	criados["User"].append(email)
	return email


def _associado(nome, categoria, nascimento, secao, ramo="", usuario=None, validade="2027-12-31"):
	import frappe

	doc = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": nome,
			"cpf": f"{MARCA}{frappe.generate_hash(length=20)}",
			"data_de_nascimento": nascimento,
			"categoria": categoria,
			"secao": secao,
			"ramo": ramo or "Não se aplica",
			"telefone": "11 90000-0000",
			"validade_registro": validade,
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	if usuario:
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", usuario, update_modified=False)
	criados["Associado"].append(doc.name)
	return doc.name


def _atividade(id_, **campos):
	import frappe

	doc = frappe.get_doc({"doctype": "Calendario", "id": f"{MARCA}-{id_}", **campos}).insert(
		ignore_permissions=True
	)
	criados["Calendario"].append(doc.name)
	return doc.name


def semear():
	import frappe

	admin_ctx = {}
	coord_user = _usuario(f"coordenadora@{DOMINIO}")
	visu_user = _usuario(f"visualizador@{DOMINIO}", ("Visualizador Calendario",))
	coordenadora = _associado(
		"Marina Exemplo", "Escotista", "1986-04-02", "Tropa Exemplo", "Escoteiro", coord_user
	)
	# Registro: Rafael vence no último dia do acampamento (15/03) e Davi já venceu.
	_associado("Rafael Exemplo", "Escotista", "1991-08-15", "Clã Exemplo", "Pioneiro", validade="2027-03-15")
	for nome, nascimento, validade in (
		("Ana Exemplo", "2014-02-10", "2027-12-31"),
		("Bruno Exemplo", "2013-07-21", "2027-12-31"),
		("Carla Exemplo", "2015-01-30", "2027-12-31"),
		("Davi Exemplo", "2012-11-05", "2026-11-30"),
	):
		_associado(nome, "Beneficiário", nascimento, "Tropa Exemplo", "Escoteiro", validade=validade)
	_associado("Elisa Exemplo", "Beneficiário", "2008-03-01", "Clã Exemplo", "Pioneiro")
	responsavel = frappe.get_doc(
		{"doctype": "Responsavel", "nome_completo": "Paulo Exemplo", "cpf": _cpf()}
	).insert(ignore_permissions=True)
	criados["Responsavel"].append(responsavel.name)

	# O aviso de Métodos no WhatsApp não pode sair de teste.
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		acampamento = _atividade(
			"acampamento",
			atividade="Acampamento de Outono",
			inicio="2027-03-13 07:30:00",
			termino="2027-03-15 16:00:00",
			local="Sítio Recanto Exemplo",
			nivel="Local",
			descricao="Três dias de acampamento com pioneirias, jogo noturno e trilha até a cachoeira. "
			"Trazer saco de dormir, lanterna e cantil.",
			ponto_de_encontro="Sede, sáb 7h30 · retorno dom 16h",
			endereco="Estrada do Exemplo, km 12, Campo Largo - PR",
			cidade="Campo Largo",
			uf="PR",
			tem_participantes=1,
			secoes=[{"secao": s} for s, _ in SECOES],
			coordenadores=[{"associado": coordenadora}],
		)
		excursao = _atividade(
			"excursao",
			atividade="Excursão ao Parque Exemplo",
			inicio="2027-04-10 06:30:00",
			termino="2027-04-10 19:00:00",
			tem_participantes=1,
			secoes=[{"secao": "Tropa Exemplo"}],
		)
		abertura = _atividade(
			"abertura",
			atividade="Abertura Geral",
			inicio="2027-03-20 14:00:00",
			termino="2027-03-20 17:30:00",
			abertura_geral=1,
			todo_o_grupo=1,
			local="Sede",
		)
	# Coordenadas e rota direto no banco: pelo save, o job chamaria o Google.
	frappe.db.set_value(
		"Calendario",
		acampamento,
		{"latitude": -25.4583, "longitude": -49.5276, "distancia_sede_km": 38.2, "duracao_sede_min": 52},
		update_modified=False,
	)
	frappe.db.commit()
	admin_ctx.update(
		acampamento=acampamento,
		excursao=excursao,
		abertura=abertura,
		coord_user=coord_user,
		visu_user=visu_user,
		responsavel=responsavel.name,
	)
	return admin_ctx


def limpar():
	import frappe

	frappe.db.rollback()
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		for nome in frappe.get_all("Calendario", filters={"name": ["like", f"{MARCA}-%"]}, pluck="name"):
			frappe.delete_doc("Calendario", nome, force=True, ignore_permissions=True)
	# O CPF é gravado como hash: a marca está nas seções, que só existem neste teste.
	for nome in frappe.get_all("Associado", filters={"secao": ["in", [s for s, _ in SECOES]]}, pluck="name"):
		frappe.db.delete("Participante da Atividade", {"pessoa": nome})
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
	for nome in criados["Responsavel"]:
		frappe.db.delete("Participante da Atividade", {"pessoa": nome})
		frappe.delete_doc("Responsavel", nome, force=True, ignore_permissions=True)
	for email in frappe.get_all("User", filters={"name": ["like", f"%@{DOMINIO}"]}, pluck="name"):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	frappe.db.commit()


def sid_de(usuario):
	"""Sessão criada em processo: não depende da senha de ninguém."""
	import frappe
	import frappe.app
	from frappe.sessions import Session
	from werkzeug.test import EnvironBuilder

	frappe.local.request = frappe.app.Request(EnvironBuilder(path="/", headers={"Host": SITE}).get_environ())
	sessao = Session(user=usuario, resume=False, full_name=usuario, user_type="System User")
	frappe.db.commit()
	frappe.set_user("Administrator")
	return sessao.sid


# ---------------------------------------------------------------------------
# Navegador
# ---------------------------------------------------------------------------


class Tela:
	def __init__(self, browser, sid, viewport, prints):
		self.contexto = browser.new_context(viewport=viewport, service_workers="block")
		self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		self.page = self.contexto.new_page()
		self.page.on("pageerror", self._erro_de_js)
		self.celular = viewport["width"] < 768
		self.prints = prints

	@staticmethod
	def _erro_de_js(erro):
		falhas.append(f"erro de JS na página: {erro}")

	def abrir(self, rota):
		self.page.goto(f"{BASE}{rota}", wait_until="networkidle")
		self.page.wait_for_timeout(400)

	def foto(self, nome, alvo="main"):
		if not self.prints:
			return
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('.bottom-bar-wrapper, #toaster').forEach((e) => (e.style.display = 'none'));
				// Prints de diálogo pegam a tela toda: o repositório é público.
				const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
				trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
				trocar('.portal-user-trigger__name', 'Pessoa Exemplo');
				trocar('.portal-user-trigger__email', 'pessoa@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
			}"""
		)
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{nome}-{sufixo}.png"
		if alvo == "dialogo":
			self.page.wait_for_timeout(350)
			self.page.screenshot(path=str(caminho))
		else:
			self.page.locator(alvo).first.screenshot(path=str(caminho))
		self.page.evaluate(
			"() => { const t = document.querySelector('#toaster'); if (t) t.style.display = ''; }"
		)
		print(f"  print: {caminho.name}")

	def fechar(self):
		self.contexto.close()


def abas(page):
	return [
		t.strip().split("\n")[0].strip() for t in page.locator('#atv-abas [role="tab"]').all_inner_texts()
	]


def cenario_lista(t, ctx):
	print(f"\nLista ({'celular' if t.celular else 'desktop'})")
	t.abrir("/calendario/atividades")
	titulos = [x.split("\n")[0] for x in t.page.locator(".atvs-linha__titulo").all_inner_texts()]
	ficticias = ("Acampamento de Outono", "Excursão ao Parque Exemplo", "Abertura Geral")
	nossos = [x for x in titulos if any(x.startswith(f) for f in ficticias)]
	checa("acampamento de duas seções aparece uma vez", sum("Acampamento de Outono" in x for x in titulos), 1)
	# Abertura geral não entra na lista de atividades (#214).
	verdade("duas atividades fictícias na lista", len(nossos) >= 2)
	checa("abertura geral fora da lista", sum("Abertura Geral" in x for x in titulos), 0)
	if len(titulos) != len(nossos):
		# Há atividades reais no site: saem do DOM antes do print (o repositório é público).
		t.page.evaluate(
			"""(ficticias) => document.querySelectorAll('.atvs-linha').forEach((linha) => {
				const titulo = linha.querySelector('.atvs-linha__titulo').textContent.trim();
				if (!ficticias.some((f) => titulo.startsWith(f))) linha.remove();
			})""",
			list(ficticias),
		)
		t.page.wait_for_timeout(400)
	t.foto("01-lista")
	if not t.celular:
		t.page.locator('[data-rapido="pendentes"]').click()
		t.page.wait_for_timeout(200)
		pendentes = t.page.locator(".atvs-linha__titulo").all_inner_texts()
		verdade(
			"filtro de pendências mostra a excursão sem endereço", any("Excursão" in x for x in pendentes)
		)
		verdade("filtro de pendências tira a abertura geral", not any("Abertura" in x for x in pendentes))


def cenario_pagina(t, ctx):
	print(f"\nPágina do acampamento ({'celular' if t.celular else 'desktop'})")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}")
	checa("abas do gestor", abas(t.page), ["Dados gerais", "Participantes", "Segurança"])
	verdade("cartão Preparação", t.page.locator(".atv-prep").count())
	whatsapp = t.page.locator("#atv-coordenacao .atv-whatsapp, .atv-pessoas .atv-whatsapp").first
	checa("WhatsApp da coordenação", whatsapp.get_attribute("href"), "https://wa.me/5511900000000")
	checa("WhatsApp abre em outra aba", whatsapp.get_attribute("target"), "_blank")
	verdade("rota da sede no Local", "38 km · 52 min" in t.page.locator("#atv-local").inner_text())
	# A troca Local/Rota só aparece com a sede localizada (Definicao da UEL) e a chave do mapa.
	rota = t.page.locator('[data-mapa="rota"]')
	if rota.count():
		verdade(
			"troca fora do mapa (o Google ocupa os cantos)",
			not t.page.locator(".atv-mapa [data-mapa]").count(),
		)
		rota.click()
		verdade("Rota da sede troca o mapa", "/directions?" in t.page.get_attribute("#atv-mapa", "src"))
		checa("Rota da sede marcada", rota.get_attribute("aria-pressed"), "true")
		t.page.locator('[data-mapa="lugar"]').click()
	else:
		print("  (sede sem localização no site: troca Local/Rota não testada)")
	t.foto("02-dados-gerais")


def cenario_participantes(t, ctx):
	page = t.page
	print("\nParticipantes")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=participantes")
	page.wait_for_selector('#atv-participantes [data-acao="gerar"]')
	vazio = page.locator("#atv-participantes").inner_text()
	verdade("primeira vez oferece a geração com a contagem", "4 jovens" in vazio and "3 adultos" in vazio)
	t.foto("03-participantes-vazio")

	page.locator('#atv-participantes [data-acao="gerar"]').click()
	page.wait_for_selector("#atv-participantes .atv-tabela tbody tr")
	linhas = "#atv-participantes .atv-tabela tbody tr"
	checa("7 pessoas geradas", page.locator(linhas).count(), 7)

	aviso = page.locator("#atv-participantes .atv-aviso--atencao").inner_text()
	verdade("aviso de registro com 2 não autorizados", "2 pessoas não estão autorizadas" in aviso)
	verdade("aviso diz o último dia", "15/03/2027" in aviso)
	davi = page.locator(linhas, has_text="Davi Exemplo").inner_text()
	verdade("Davi: vencido e não autorizado", "Vencido desde 30/11/2026" in davi and "Não" in davi)
	rafael = page.locator(linhas, has_text="Rafael Exemplo").inner_text()
	verdade("Rafael: vence no último dia, antes do fim", "Vence em 15/03/2027" in rafael)
	ana = page.locator(linhas, has_text="Ana Exemplo").inner_text()
	verdade("Ana: válido e autorizada", "Válido até 31/12/2027" in ana and "Sim" in ana)
	page.locator('#atv-participantes [data-acao="so-nao-autorizados"]').click()
	checa("Ver quem filtra os não autorizados", page.locator(linhas).count(), 2)
	page.locator('#atv-participantes [data-acao="so-nao-autorizados"]').click()
	checa("Mostrar todos volta a lista", page.locator(linhas).count(), 7)

	page.locator('#atv-participantes [data-acao="adicionar"]').click()
	page.wait_for_selector("#atv-add-busca", state="visible")
	page.fill("#atv-add-busca", "Paulo Exem")
	page.wait_for_selector("#atv-add-resultados [data-resultado]:not([disabled])")
	page.locator("#atv-add-resultados [data-resultado]:not([disabled])").first.click()
	page.wait_for_selector("#atv-add-categoria [data-cat]")
	checa(
		"categoria sugerida para o responsável",
		page.locator('#atv-add-categoria [aria-pressed="true"]').inner_text().strip(),
		"Responsável",
	)
	t.foto("04-adicionar", alvo="dialogo")
	page.locator('[data-acao="confirmar-adicionar"]').click()
	page.wait_for_timeout(900)
	checa("8 pessoas depois de adicionar", page.locator("#atv-participantes .atv-tabela tbody tr").count(), 8)

	linha = page.locator("#atv-participantes .atv-tabela tbody tr", has_text="Bruno Exemplo")
	linha.locator("[data-remover]").click()
	page.wait_for_selector("#atv-remover-motivo", state="visible")
	page.locator('[data-acao="confirmar-remover"]').click()
	page.wait_for_timeout(300)
	verdade(
		"remover sem motivo é recusado",
		page.locator("#atv-remover-motivo").get_attribute("aria-invalid") == "true",
	)
	page.fill("#atv-remover-motivo", "Não vai poder ir (viagem da família).")
	t.foto("05-remover", alvo="dialogo")
	page.locator('[data-acao="confirmar-remover"]').click()
	page.wait_for_timeout(900)
	checa("7 na lista depois de remover", page.locator("#atv-participantes .atv-tabela tbody tr").count(), 7)

	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=participantes")
	page.wait_for_selector("#atv-participantes .atv-tabela tbody tr")
	checa("recarregar preserva a lista", page.locator("#atv-participantes .atv-tabela tbody tr").count(), 7)
	verdade(
		"removido fica no histórico",
		"1 removida" in page.locator("#atv-participantes .atv-rodape").inner_text(),
	)
	checa("aba da URL vem selecionada", abas(page)[1], "Participantes")
	verdade(
		"Preparação avisa os não autorizados",
		"2 não autorizados (registro)" in page.locator(".atv-prep").inner_text(),
	)
	verdade(
		"coluna Equipe responsável", "Equipe responsável" in page.locator(".atv-tabela thead").inner_text()
	)
	t.foto("06-participantes")


def cenario_filtro_pagamento(t, ctx):
	import frappe

	page = t.page
	print("\nFiltro por status de pagamento")
	# Cobrança ligada direto no banco (pelo save sairia o aviso de Métodos) e uma pessoa isenta.
	frappe.db.set_value("Calendario", ctx["acampamento"], "tem_cobranca", 1, update_modified=False)
	isenta = frappe.db.get_value(
		"Participante da Atividade", {"atividade": ctx["acampamento"], "nome": "Ana Exemplo"}
	)
	frappe.db.set_value("Participante da Atividade", isenta, "status_pagamento", "Isento")
	frappe.db.commit()
	try:
		t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=participantes")
		page.wait_for_selector("#atv-part-status")
		checa("select do design system, não o nativo", page.locator("#atv-participantes select").count(), 0)
		opcoes = page.locator('#atv-part-status [role="option"]').all_inner_texts()
		checa(
			"select com todos os status",
			[o.split(" (")[0].strip() for o in opcoes],
			["Todos os pagamentos", "Não liberado", "Aguardando", "Pago", "Isento"],
		)

		def escolher(valor):
			page.locator("#atv-part-status-trigger").click()
			page.locator(f'#atv-part-status [role="option"][data-value="{valor}"]').click()

		escolher("Isento")
		linhas = page.locator("#atv-participantes .atv-tabela tbody tr")
		checa("só a isenta", linhas.count(), 1)
		verdade("é a Ana", "Ana Exemplo" in linhas.first.inner_text())
		verdade(
			"rótulo mostra o filtro",
			page.locator("#atv-part-status-trigger").inner_text().startswith("Isento"),
		)
		page.locator("#atv-part-status-trigger").click()
		page.wait_for_selector('#atv-part-status [role="listbox"]', state="visible")
		t.foto("06b-filtro-pagamento")
		page.keyboard.press("Escape")
		escolher("")
		checa("todos de volta", linhas.count(), 7)
	finally:
		frappe.db.set_value("Calendario", ctx["acampamento"], "tem_cobranca", 0, update_modified=False)
		frappe.db.set_value("Participante da Atividade", isenta, "status_pagamento", "Não liberado")
		frappe.db.commit()


def cenario_endereco(t, ctx):
	page = t.page
	print("\nSó o endereço")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}")
	page.locator('#atv-local [data-acao="editar-endereco"]').click()
	page.wait_for_selector("#atv-f-endereco", state="visible")
	checa("título do diálogo", page.locator("#atv-form-titulo").inner_text().strip(), "Alterar endereço")
	verdade("descrição escondida", page.locator("#atv-f-descricao").is_hidden())
	verdade("saída e retorno escondida", page.locator("#atv-f-ponto").is_hidden())
	verdade("nome do lugar à vista", page.locator("#atv-f-local").is_visible())
	t.foto("08b-endereco", alvo="dialogo")
	page.fill("#atv-f-endereco", "Estrada do Exemplo, km 14, Campo Largo - PR")
	page.locator('[data-acao="revisar"]').click()
	page.wait_for_selector('[data-acao="confirmar"]', state="visible")
	previa = page.locator('[data-passo="dinamico"] .atv-diff').inner_text()
	verdade("prévia só com o endereço", "Endereço" in previa and "Descrição" not in previa)
	page.locator('#atv-dlg [data-acao="fechar"]').first.click()

	# Escolher uma sugestão, digitar a mais e apagar de volta: o lugar do Google volta junto.
	# O Google é falso (page.route): nada sai daqui para a API de verdade.
	lugar = {
		"place_id": "ChIJ-e2e-exemplo-0123456789",
		"nome": "Recanto Exemplo",
		"endereco": "Estrada do Exemplo, km 14 - Campo Largo - PR",
		"cidade": "Campo Largo",
		"uf": "PR",
		"latitude": -25.45,
		"longitude": -49.52,
	}
	sugestao = {"place_id": lugar["place_id"], "titulo": lugar["nome"], "detalhe": "Campo Largo - PR"}
	page.route(
		"**/gris.api.atividades.mapas.sugerir_enderecos*",
		lambda r: r.fulfill(json={"message": {"ok": True, "sugestoes": [sugestao]}}),
	)
	page.route(
		"**/gris.api.atividades.mapas.detalhar_endereco*",
		lambda r: r.fulfill(json={"message": {"ok": True, "lugar": lugar}}),
	)
	page.locator('#atv-local [data-acao="editar-endereco"]').click()
	page.wait_for_selector("#atv-f-endereco", state="visible")
	page.fill("#atv-f-endereco", "")
	page.type("#atv-f-endereco", "Recanto", delay=20)
	page.locator(".atv-sugestao").first.click()
	page.wait_for_selector("#atv-f-endereco-escolhido", state="visible")
	page.type("#atv-f-endereco", "Mus", delay=20)
	verdade("digitar a mais tira do mapa", page.locator("#atv-f-endereco-escolhido").is_hidden())
	for _ in range(3):
		page.keyboard.press("Backspace")
	verdade("apagar de volta põe no mapa", page.locator("#atv-f-endereco-escolhido").is_visible())
	page.wait_for_timeout(500)  # as sugestões do texto apagado abrem; um clique fora fecha
	page.locator("#atv-form-titulo").click()
	page.locator('[data-acao="revisar"]').click()
	page.wait_for_selector('[data-acao="confirmar"]', state="visible")
	previa = page.locator('[data-passo="dinamico"] .atv-diff').inner_text()
	verdade("prévia diz que vai para o mapa", "Ponto no mapa" in previa)
	page.locator('#atv-dlg [data-acao="fechar"]').first.click()
	page.unroute("**/gris.api.atividades.mapas.*")

	page.locator('.atv-prep [data-acao="editar-endereco"]').click()
	page.wait_for_selector("#atv-f-endereco", state="visible")
	verdade("Preparação abre o mesmo diálogo", page.locator("#atv-f-descricao").is_hidden())
	page.locator('#atv-dlg [data-acao="fechar"]').first.click()
	page.locator('.atv-cabeca [data-acao="editar"]').click()
	page.wait_for_selector("#atv-f-descricao", state="visible")
	checa(
		"Editar dados gerais volta completo",
		page.locator("#atv-form-titulo").inner_text().strip(),
		"Editar dados gerais",
	)
	page.locator('#atv-dlg [data-acao="fechar"]').first.click()


def cenario_participantes_celular(t, ctx):
	page = t.page
	print("\nParticipantes no celular")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=participantes")
	page.wait_for_selector("#atv-participantes .atv-lista-pessoas [data-folha]")
	verdade("tabela vira lista", page.locator("#atv-participantes .atv-tabela-caixa").is_hidden())
	t.foto("06-participantes")
	page.locator("#atv-participantes [data-folha]", has_text="Marina Exemplo").click()
	page.wait_for_selector(".atv-folha", state="visible")
	t.foto("07-folha", alvo="dialogo")
	page.locator('#atv-dlg footer [data-acao="fechar"]').first.click()


def cenario_editar(t, ctx):
	page = t.page
	print("\nEditar dados gerais (até a prévia)")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}")
	page.locator('.atv-cabeca [data-acao="editar"]').click()
	page.wait_for_selector("#atv-f-descricao", state="visible")
	checa(
		"endereço preenchido",
		page.input_value("#atv-f-endereco"),
		"Estrada do Exemplo, km 12, Campo Largo - PR",
	)
	page.locator("#atv-f-cobranca input").check()
	page.evaluate(
		"() => document.querySelectorAll('#atv-dlg *').forEach((e) => { if (e.scrollTop) e.scrollTop = 0; })"
	)
	t.foto("08-form", alvo="dialogo")
	page.fill("#atv-f-descricao", "Três dias de acampamento. Trazer saco de dormir, lanterna e cantil.")
	page.locator('[data-acao="revisar"]').click()
	page.wait_for_selector('[data-acao="confirmar"]', state="visible")
	previa = page.locator('[data-passo="dinamico"]').inner_text()
	verdade("prévia mostra a cobrança ligando", "Cobrança pelo Gris" in previa and "ligada" in previa)
	verdade("prévia mostra a descrição", "Descrição" in previa)
	t.foto("09-previa", alvo="dialogo")


def cenario_abertura(t, ctx):
	print("\nAbertura geral")
	t.abrir(f"/calendario/atividades/{ctx['abertura']}")
	checa("abertura geral só com Dados gerais e Segurança", abas(t.page), ["Dados gerais", "Segurança"])


def cenario_visualizador(t, ctx):
	print("\nVisualizador")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=participantes")
	checa("abas do visualizador", abas(t.page), ["Dados gerais", "Segurança"])
	checa("sem Editar", t.page.locator('[data-acao="editar"], [data-acao="editar-endereco"]').count(), 0)
	checa("sem Preparação", t.page.locator(".atv-prep").count(), 0)
	checa("sem WhatsApp nem telefone", t.page.locator('.atv-whatsapp, a[href^="tel:"]').count(), 0)
	t.foto("10-visualizador")


def cenario_coordenadora(t, ctx):
	print("\nCoordenadora sem papel do calendário")
	t.abrir("/calendario/atividades")
	titulos = t.page.locator(".atvs-linha__titulo").all_inner_texts()
	checa("só a atividade que coordena", len(titulos), 1)
	verdade(
		"marcada como 'você coordena'",
		"Acampamento de Outono" in titulos[0] and "você coordena" in titulos[0],
	)
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=participantes")
	t.page.wait_for_selector("#atv-participantes .atv-tabela tbody tr")
	checa("abas da coordenadora", abas(t.page), ["Dados gerais", "Participantes", "Segurança"])
	resposta = t.page.goto(f"{BASE}/calendario/atividades/{ctx['excursao']}")
	checa("outra atividade é recusada", resposta.status, 403)


def cenario_calendario(t, ctx):
	print("\nModal do /calendario")
	t.abrir(f"/calendario?ano=2027&atividade={ctx['acampamento']}")
	t.page.wait_for_selector(".cal-abrir-pagina", state="visible")
	checa(
		"link para a página",
		t.page.locator(".cal-abrir-pagina").get_attribute("href"),
		f"/calendario/atividades/{ctx['acampamento']}",
	)
	t.foto("11-modal-calendario", alvo="dialogo")


def rodar(ctx, prints):
	from playwright.sync_api import sync_playwright

	sids = {
		"admin": sid_de("Administrator"),
		"visu": sid_de(ctx["visu_user"]),
		"coord": sid_de(ctx["coord_user"]),
	}
	with sync_playwright() as p:
		browser = p.chromium.launch(
			executable_path=CHROME,
			args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"],
		)
		t = Tela(browser, sids["admin"], DESKTOP, prints)
		cenario_lista(t, ctx)
		cenario_pagina(t, ctx)
		cenario_participantes(t, ctx)
		cenario_filtro_pagamento(t, ctx)
		cenario_endereco(t, ctx)
		cenario_editar(t, ctx)
		cenario_abertura(t, ctx)
		cenario_calendario(t, ctx)
		t.fechar()

		t = Tela(browser, sids["admin"], CELULAR, prints)
		cenario_lista(t, ctx)
		cenario_pagina(t, ctx)
		cenario_participantes_celular(t, ctx)
		cenario_editar(t, ctx)
		t.fechar()

		for viewport in (DESKTOP, CELULAR):
			t = Tela(browser, sids["visu"], viewport, prints if viewport is DESKTOP else None)
			cenario_visualizador(t, ctx)
			t.fechar()

		t = Tela(browser, sids["coord"], DESKTOP, None)
		cenario_coordenadora(t, ctx)
		t.fechar()
		browser.close()


def main():
	import frappe

	prints = None
	if "--prints" in sys.argv:
		prints = pathlib.Path(sys.argv[sys.argv.index("--prints") + 1])
		prints.mkdir(parents=True, exist_ok=True)

	frappe.init(site=SITE, sites_path="/workspace/frappe-bench/sites")
	frappe.connect()
	frappe.set_user("Administrator")
	try:
		limpar()
		ctx = semear()
		rodar(ctx, prints)
	finally:
		limpar()
		frappe.destroy()

	if falhas:
		print("\nFALHOU:\n- " + "\n- ".join(falhas))
		return 1
	print("\nTUDO OK")
	return 0


if __name__ == "__main__":
	sys.exit(main())
