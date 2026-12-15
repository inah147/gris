"""Validação ponta a ponta de Locais e visitas técnicas (fase 3 das atividades).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_locais.py [--prints DIR]

Cobre o aceite da fase, num celular de 390 px:
  - criar um local pelo formulário (contato sem telefone nem e-mail é barrado);
  - fazer a visita inteira, com 2 fotos, recarregando a página no meio;
  - sem conexão, a resposta fica no aparelho e sobe quando a rede volta;
  - "Atualizar visita técnica" cria outra já preenchida; o histórico mostra as duas e a
    anterior continua intacta;
  - o local salvo aparece no Endereço da atividade e, escolhido, na página dela;
  - "Salvar como local" na atividade; a aba Atividades do local lista as duas;
  - visualizador só lê; quem não vê o calendário não abre a foto.

Nada sai para o Google: sugestões de endereço simuladas com page.route, mapa embutido
bloqueado, e local sem coordenadas (o job de rota não chama a API). Gravar o Calendario pelo
navegador avisaria Métodos no WhatsApp: a escolha do local na atividade vai até a prévia, e a
gravação é feita em processo com o aviso desligado. Dados fictícios ("Exemplo"), apagados no fim.
"""

import io
import pathlib
import random
import sys
from unittest.mock import patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-locais.teste.gris"
MARCA = "e2elcl"
NOME_LOCAL = "Sítio Recanto Exemplo"

MAPA_FALSO = (
	"<body style='margin:0;display:grid;place-items:center;height:100vh;font:14px sans-serif;color:#5b6b73;"
	"background:repeating-linear-gradient(45deg,#e6efe9 0 22px,#dfe9e2 22px 44px)'>Mapa do Google (fora do teste)</body>"
)

CELULAR = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 900}

falhas = []


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def verdade(rotulo, valor):
	checa(rotulo, bool(valor), True)


# ---------------------------------------------------------------------------
# Semeadura
# ---------------------------------------------------------------------------


def _usuario(email, papeis=()):
	import frappe

	doc = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": "Teste", "send_welcome_email": 0}
	).insert(ignore_permissions=True)
	for papel in papeis:
		doc.append("roles", {"role": papel})
	doc.save(ignore_permissions=True)
	return email


def _atividade(id_, **campos):
	import frappe

	return (
		frappe.get_doc({"doctype": "Calendario", "id": f"{MARCA}-{id_}", **campos})
		.insert(ignore_permissions=True)
		.name
	)


def semear():
	import frappe

	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		acampamento = _atividade(
			"acampamento",
			atividade="Acampamento de Outono",
			inicio="2027-03-13 07:30:00",
			termino="2027-03-15 16:00:00",
			local="Sítio Exemplo",
			endereco="Estrada do Exemplo, km 12, Campo Largo - PR",
			cidade="Campo Largo",
			uf="PR",
			todo_o_grupo=1,
		)
		excursao = _atividade(
			"excursao",
			atividade="Excursão ao Parque Exemplo",
			inicio="2027-04-10 06:30:00",
			termino="2027-04-10 19:00:00",
			local="Parque Exemplo",
			endereco="Parque Exemplo, s/n, Curitiba - PR",
			cidade="Curitiba",
			uf="PR",
			todo_o_grupo=1,
		)
	ctx = {
		"acampamento": acampamento,
		"excursao": excursao,
		"visu_user": _usuario(f"visualizador@{DOMINIO}", ("Visualizador Calendario",)),
		"sem_papel": _usuario(f"sem-papel@{DOMINIO}"),
		# Locais de verdade já cadastrados no site: as contagens são relativas a eles.
		"locais_antes": frappe.db.count("Local de Atividade"),
	}
	frappe.db.commit()
	return ctx


def limpar():
	import frappe

	frappe.db.rollback()
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		for nome in frappe.get_all("Calendario", filters={"name": ["like", f"{MARCA}-%"]}, pluck="name"):
			frappe.delete_doc("Calendario", nome, force=True, ignore_permissions=True)
	locais = frappe.get_all("Local de Atividade", filters={"nome": ["like", "%Exemplo%"]}, pluck="name")
	for visita in frappe.get_all("Visita Tecnica", filters={"local": ["in", locais or [""]]}, pluck="name"):
		for arquivo in frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Visita Tecnica", "attached_to_name": visita},
			pluck="name",
		):
			frappe.delete_doc("File", arquivo, force=True, ignore_permissions=True)
		frappe.delete_doc("Visita Tecnica", visita, force=True, ignore_permissions=True)
	for local in locais:
		frappe.delete_doc("Local de Atividade", local, force=True, ignore_permissions=True)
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


def _foto_png(cor, rotulo):
	"""Foto fictícia: um quadro colorido com faixas, conteúdo único por chamada."""
	from PIL import Image, ImageDraw

	img = Image.new("RGB", (1200, 900), cor)
	desenho = ImageDraw.Draw(img)
	for i in range(0, 1200, 120):
		desenho.rectangle([i, 600 + random.randint(0, 80), i + 60, 900], fill=(250, 250, 245))
	desenho.text((40, 40), rotulo, fill=(255, 255, 255))
	saida = io.BytesIO()
	img.save(saida, "PNG")
	return saida.getvalue()


# ---------------------------------------------------------------------------
# Navegador
# ---------------------------------------------------------------------------


class Tela:
	def __init__(self, browser, sid, viewport, prints):
		self.contexto = browser.new_context(viewport=viewport, service_workers="block", has_touch=True)
		self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		# O mapa embutido é do Google: nada sai daqui. No lugar dele, um quadro neutro.
		self.contexto.route(
			"**://www.google.com/maps/**", lambda r: r.fulfill(content_type="text/html", body=MAPA_FALSO)
		)
		for padrao in ("**://maps.googleapis.com/**", "**://maps.gstatic.com/**"):
			self.contexto.route(padrao, lambda r: r.abort())
		self.page = self.contexto.new_page()
		self.page.on("pageerror", lambda erro: falhas.append(f"erro de JS na página: {erro}"))
		self.celular = viewport["width"] < 768
		self.prints = prints

	def abrir(self, rota):
		self.page.goto(f"{BASE}{rota}", wait_until="networkidle")
		self.page.wait_for_timeout(300)

	def recarregar(self):
		self.page.reload(wait_until="networkidle")
		self.page.wait_for_timeout(300)

	def foto(self, nome, alvo="main", pagina_toda=False):
		if not self.prints:
			return
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = 'none'));
				// Print da página toda: a barra do topo, grudada, sairia repetida no meio.
				document.querySelectorAll('.portal-topbar').forEach((e) => (e.style.position = 'static'));
				const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
				trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
				trocar('.portal-user-trigger__name', 'Pessoa Exemplo');
				trocar('.portal-user-trigger__email', 'pessoa@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
				// Quem fez a visita é o Administrator; no print, um nome fictício.
				const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
				while (w.nextNode()) w.currentNode.nodeValue = w.currentNode.nodeValue.replace(/Administrator/g, 'Marina Exemplo');
			}"""
		)
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{nome}-{sufixo}.png"
		if alvo == "dialogo":
			self.page.wait_for_timeout(350)
			self.page.screenshot(path=str(caminho))
		elif pagina_toda:
			self.page.screenshot(path=str(caminho), full_page=True)
		else:
			self.page.locator(alvo).first.screenshot(path=str(caminho))
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = ''));
				document.querySelectorAll('.portal-topbar').forEach((e) => (e.style.position = ''));
			}"""
		)
		print(f"  print: {caminho.name}")

	def fechar(self):
		self.contexto.close()


def esperar_salvo(page):
	page.wait_for_function(
		"() => /^\\s*(Tudo salvo|Salvo às)/.test(document.querySelector('#vst-salvo')?.textContent || '')",
		timeout=8000,
	)


def responder(page, campo, resposta):
	page.locator(f'[data-campo-sn="{campo}"] [data-resposta="{resposta}"]').click()


def pressionado(page, campo):
	return page.locator(f'[data-campo-sn="{campo}"] [aria-pressed="true"]').get_attribute("data-resposta")


def proximo(page):
	page.locator('[data-acao="proximo"]').click()
	page.wait_for_timeout(250)


# ---------------------------------------------------------------------------
# Cenários
# ---------------------------------------------------------------------------


def cenario_novo_local(t, ctx):
	page = t.page
	print("\nNovo local (formulário)")
	t.abrir("/calendario/locais")
	if ctx["locais_antes"]:
		checa(
			"lista com os locais do site",
			page.locator("#lcls-lista .lcls-linha").count(),
			ctx["locais_antes"],
		)
	else:
		verdade("lista vazia com mascote", page.locator("#lcls-lista img").count() >= 1)
	page.locator('[data-acao="novo"]').first.click()
	page.wait_for_selector("#lcl-f-nome", state="visible")
	page.fill("#lcl-f-nome", NOME_LOCAL)
	page.locator('[data-tipo="Particular"]').click()

	sugestao = {"place_id": "ChIJ-e2e-nao-usar", "titulo": "Recanto Exemplo", "detalhe": "Campo Largo - PR"}
	page.route(
		"**/gris.api.atividades.mapas.sugerir_enderecos*",
		lambda r: r.fulfill(json={"message": {"ok": True, "sugestoes": [sugestao]}}),
	)
	# Texto livre, sem escolher a sugestão: sem coordenadas, o job de rota não chama o Google.
	page.type("#lcl-f-endereco", "Estrada do Exemplo, km 12, Campo Largo - PR", delay=5)
	page.wait_for_timeout(500)
	page.locator("#lcl-dlg-titulo").click()

	# O formulário novo já abre com uma linha de contato.
	page.fill("#lcl-c1-pessoa", "Sr. Exemplo")
	page.fill("#lcl-c1-funcao", "Caseiro")
	page.locator("[data-salvar]").click()
	page.wait_for_timeout(300)
	verdade("contato sem telefone nem e-mail marcado", page.locator(".lcl-contato--erro").count() == 1)
	page.fill("#lcl-c1-tel", "(41) 90000-0010")
	page.locator("[data-adicionar-contato]").click()
	page.fill("#lcl-c2-funcao", "Reservas")
	page.fill("#lcl-c2-email", "reservas@exemplo.teste")
	page.fill("#lcl-f-info", "Portão fecha às 22h. Lenha à venda na entrada. Reservar com 30 dias.")
	t.foto("01-form-local", alvo="dialogo")
	with page.expect_navigation(wait_until="networkidle"):
		page.locator("[data-salvar]").click()
	page.unroute("**/gris.api.atividades.mapas.*")
	verdade("abre a página do local", "/calendario/locais/LOC-" in page.url)
	ctx["local"] = page.url.rsplit("/", 1)[1].split("?")[0]
	checa("título", page.locator("#lcl-titulo").inner_text().strip(), NOME_LOCAL)
	verdade("selo sem visita", "Sem visita" in page.locator("main").inner_text())
	verdade("WhatsApp do caseiro", page.locator('a[href^="https://wa.me/"]').count() >= 1)
	t.foto("02-local-dados", pagina_toda=True)


def cenario_primeira_visita(t, ctx):
	page = t.page
	print("\nPrimeira visita (com recarga no meio e 2 fotos)")
	t.abrir(f"/calendario/locais/{ctx['local']}")
	with page.expect_navigation(wait_until="networkidle"):
		page.locator('.lcl-cabeca [data-acao="visita"], header [data-acao="visita"]').first.click()
	verdade("abre a visita", "/visita?v=VT-" in page.url)
	ctx["visita1"] = page.url.split("v=")[1].split("&")[0]

	# Passo 1 · Acesso
	page.fill("#vst-condicoes_acesso", "Asfalto até o km 10, depois 2 km de terra batida.")
	responder(page, "estacionamento", "Sim")
	page.locator('[data-obs-abrir="estacionamento_obs"]').click()
	page.fill("#vst-estacionamento_obs", "Cabem 2 ônibus no pátio.")
	responder(page, "embarque_seguro", "Sim")
	esperar_salvo(page)
	t.foto("03-visita-passo1", pagina_toda=True)
	proximo(page)

	# Passo 2 · Estrutura
	page.locator('[data-num="1"][data-alvo="qtd_banheiros"]').click()
	page.fill("#vst-qtd_banheiros", "4")
	page.fill("#vst-qtd_chuveiros", "3")
	responder(page, "chuveiros_ok", "Não")
	page.locator('[data-obs-abrir="chuveiros_obs"]').click()
	page.fill("#vst-chuveiros_obs", "Só 1 dos 3 chuveiros aquece.")
	responder(page, "agua_potavel", "Sim")
	responder(page, "sinal_vivo", "Bom")
	responder(page, "sinal_claro", "Fraco")
	responder(page, "sinal_tim", "Sem")
	esperar_salvo(page)
	t.foto("04-visita-passo2", pagina_toda=True)

	# Recarga no meio: tudo volta do servidor, no mesmo passo.
	t.recarregar()
	checa("passo depois da recarga", page.locator("#vst-passo-n").inner_text().strip(), "passo 2 de 5")
	checa("chuveiros depois da recarga", pressionado(page, "chuveiros_ok"), "Não")
	checa("banheiros depois da recarga", page.input_value("#vst-qtd_banheiros"), "4")
	checa("sinal depois da recarga", pressionado(page, "sinal_claro"), "Fraco")
	verdade("observação aberta", page.locator("#vst-chuveiros_obs").is_visible())
	responder(page, "abrigo_chuva", "Sim")

	# Sem rede: a resposta fica no aparelho e sobe quando a rede volta.
	t.contexto.set_offline(True)
	responder(page, "abrigo_chuva", "Não")
	page.wait_for_function(
		"() => /conexão/i.test(document.querySelector('#vst-salvo')?.textContent || '')", timeout=6000
	)
	verdade("aviso de sem conexão", "conexão" in page.locator("#vst-salvo").inner_text())
	t.foto("05-visita-sem-conexao", alvo=".vst-topo")
	t.contexto.set_offline(False)
	page.evaluate("() => window.dispatchEvent(new Event('online'))")
	esperar_salvo(page)
	# O "Connection lost" do Frappe fica por cima do rodapé depois da queda.
	page.evaluate("() => document.querySelectorAll('#toaster .toast').forEach((e) => e.remove())")
	proximo(page)

	# Passo 3 · Segurança
	responder(page, "areas_risco", "Sim")
	page.locator('[data-obs-abrir="areas_risco_obs"]').click()
	page.fill("#vst-areas_risco_obs", "Açude sem cerca a 200 m da área de barracas.")
	for campo, resposta in (
		("sinalizacao_necessaria", "Sim"),
		("animais_perigosos", "Não"),
		("socorro_proximo", "Sim"),
		("regras_locais", "Sim"),
		("autorizacao_responsavel", "Sim"),
		("cuidados_ambientais", "Sim"),
		("alternativa_chuva", "Sim"),
	):
		responder(page, campo, resposta)
	esperar_salvo(page)
	t.foto("06-visita-passo3", pagina_toda=True)
	proximo(page)

	# Passo 4 · Fotos
	page.locator("#vst-upload [data-file-upload-open]").click()
	page.wait_for_selector("#vst-uploadDialog[open]", state="attached")
	page.locator("#vst-upload [data-file-upload-input]").set_input_files(
		[
			{
				"name": "banheiros.png",
				"mimeType": "image/png",
				"buffer": _foto_png((60, 110, 150), "Banheiros"),
			},
			{"name": "acude.png", "mimeType": "image/png", "buffer": _foto_png((70, 120, 60), "Açude")},
		]
	)
	page.locator("#vst-upload [data-file-upload-submit]").click()
	page.wait_for_function(
		"() => document.querySelectorAll('#vst-fotos [data-foto]').length === 2", timeout=15000
	)
	page.wait_for_timeout(400)
	if page.locator("#vst-uploadDialog[open]").count():
		page.locator("#vst-uploadDialog footer [data-file-upload-close]").click()
	page.locator("#vst-fotos [data-foto] [data-legenda]").nth(1).fill("Açude sem cerca")
	page.wait_for_timeout(1200)
	t.foto("07-visita-fotos", pagina_toda=True)

	# Outra recarga, agora com as fotos: continuam lá, com a legenda.
	t.recarregar()
	page.wait_for_selector("#vst-fotos [data-foto]")
	checa("fotos depois da recarga", page.locator("#vst-fotos [data-foto]").count(), 2)
	checa(
		"legenda depois da recarga",
		page.locator("#vst-fotos [data-foto] [data-legenda]").nth(1).input_value(),
		"Açude sem cerca",
	)
	proximo(page)

	# Passo 5 · Revisão
	revisao = page.locator("#vst-revisao").inner_text()
	verdade("revisão lista o açude", "Açude" in revisao or "risco" in revisao.lower())
	page.fill("#vst-comentarios", "Bom local para acampamento de tropa. Combinar o açude com o caseiro.")
	esperar_salvo(page)
	t.foto("08-visita-revisao", pagina_toda=True)
	with page.expect_navigation(wait_until="networkidle"):
		page.locator('[data-acao="concluir"]').click()
	verdade("volta para a aba Visita técnica", "aba=visita" in page.url)
	page.wait_for_timeout(400)
	t.foto("09-local-visita", pagina_toda=True)


def cenario_atualizar(t, ctx):
	page = t.page
	print("\nAtualizar visita técnica")
	t.abrir(f"/calendario/locais/{ctx['local']}?aba=visita")
	with page.expect_navigation(wait_until="networkidle"):
		page.locator('[data-acao="visita"]').first.click()
	ctx["visita2"] = page.url.split("v=")[1].split("&")[0]
	verdade("é outra visita", ctx["visita2"] != ctx["visita1"])
	verdade("aviso de cópia", page.locator("#vst-copiada").is_visible())
	checa("estacionamento copiado", pressionado(page, "estacionamento"), "Sim")
	t.foto("10-atualizar-copiada", pagina_toda=True)
	proximo(page)
	responder(page, "chuveiros_ok", "Sim")
	page.fill("#vst-chuveiros_obs", "Aquecedores trocados em 2027.")
	esperar_salvo(page)
	proximo(page)
	proximo(page)
	checa("sem fotos copiadas", page.locator("#vst-fotos [data-foto]").count(), 0)
	proximo(page)
	with page.expect_navigation(wait_until="networkidle"):
		page.locator('[data-acao="concluir"]').click()
	page.wait_for_timeout(400)
	historico = page.locator("main").inner_text()
	verdade("histórico com a mudança", "Chuveiros" in historico)
	t.foto("11-historico", pagina_toda=True)

	# A visita anterior, aberta pelo histórico, continua como foi concluída.
	t.abrir(f"/calendario/locais/{ctx['local']}/visita?v={ctx['visita1']}")
	verdade("anterior só leitura", page.locator("#vst").count() == 0)
	verdade("anterior com chuveiros Não", "Só 1 dos 3 chuveiros aquece." in page.locator("main").inner_text())
	checa("anterior com as 2 fotos", page.locator(".vst-galeria__foto").count(), 2)
	page.wait_for_function(
		"() => [...document.querySelectorAll('.vst-galeria img')].every((i) => i.complete && i.naturalWidth > 0)"
	)
	t.foto("12-visita-anterior", pagina_toda=True)


def cenario_atividade(t, ctx):
	page = t.page
	print("\nLocal na atividade")
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}")
	page.route(
		"**/gris.api.atividades.mapas.sugerir_enderecos*",
		lambda r: r.fulfill(json={"message": {"ok": True, "sugestoes": []}}),
	)
	page.locator("#atv-local [data-editar-cartao]").first.click()
	page.wait_for_selector("#atv-f-endereco", state="visible")
	page.fill("#atv-f-endereco", "")
	page.type("#atv-f-endereco", "Recanto", delay=20)
	page.wait_for_selector("[data-local]", state="visible")
	verdade("seção Locais salvos", "Locais salvos" in page.locator("#atv-f-endereco-lista").inner_text())
	t.foto("13-atividade-locais-salvos", alvo="dialogo")
	page.locator("[data-local]").first.click()
	page.wait_for_selector("#atv-f-endereco-escolhido", state="visible")
	verdade("escolhido diz Local salvo", NOME_LOCAL in page.locator("#atv-f-endereco-escolhido").inner_text())
	with page.expect_response(lambda r: "salvar_atividade" in r.url) as resp:
		page.locator("#atv-local [data-cartao-salvar]").click()
	mudancas = resp.value.json()["message"]["plano"]["mudancas"]
	verdade("prévia mostra o local salvo", any(NOME_LOCAL in str(m["depois"]) for m in mudancas))
	# O endereço avisa os Métodos: o cartão pede confirmação e o teste para aqui.
	page.wait_for_selector("#atv-local [data-cartao-aviso]:not([hidden])")
	page.locator("#atv-local [data-cartao-cancelar]").click()
	page.unroute("**/gris.api.atividades.mapas.*")

	# Confirmar pelo navegador avisaria Métodos no WhatsApp: grava em processo, com o aviso desligado.
	import frappe

	from gris.api.atividades.locais import endereco_do_local
	from gris.api.calendario.atividades import salvar_atividade, serializar

	frappe.db.rollback()
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		dados = serializar(frappe.get_doc("Calendario", ctx["acampamento"]))
		local = frappe.get_doc("Local de Atividade", ctx["local"])
		dados["endereco"] = {**endereco_do_local(local), "local_atividade": local.name}
		salvar_atividade(dados, previa=0, versao=dados["versao"])
	frappe.db.commit()

	t.recarregar()
	verdade("card do local salvo", page.locator("#atv-local-salvo").is_visible())
	verdade("com a data da visita", "Visita técnica em" in page.locator("#atv-local-salvo").inner_text())
	t.foto("14-atividade-local-salvo", alvo="#atv-local")

	print("\nSalvar como local")
	t.abrir(f"/calendario/atividades/{ctx['excursao']}")
	page.locator('[data-acao="salvar-como-local"]').click()
	page.wait_for_selector("#atv-l-nome", state="visible")
	checa("nome sugerido", page.input_value("#atv-l-nome"), "Parque Exemplo")
	page.locator('[data-tipo-local="Público"]').click()
	t.foto("15-salvar-como-local", alvo="dialogo")
	with page.expect_navigation(wait_until="networkidle"):
		page.locator('[data-acao="confirmar-salvar-local"]').click()
	page.wait_for_selector("#atv-local-salvo")
	verdade(
		"excursão ligada ao local novo", "Parque Exemplo" in page.locator("#atv-local-salvo").inner_text()
	)

	t.abrir(f"/calendario/locais/{ctx['local']}?aba=atividades")
	verdade(
		"aba Atividades lista o acampamento", "Acampamento de Outono" in page.locator("main").inner_text()
	)
	t.foto("16-local-atividades", pagina_toda=True)

	t.abrir("/calendario/locais")
	checa(
		"dois locais novos na lista",
		page.locator("#lcls-lista .lcls-linha").count() - ctx["locais_antes"],
		2,
	)
	t.foto("17-lista", pagina_toda=True)
	page.locator("#lcls-chips button", has_text="Precisa de visita").click()
	checa("só o parque precisa de visita", page.locator("#lcls-lista .lcls-linha").count(), 1)


def cenario_visualizador(t, ctx):
	page = t.page
	print("\nVisualizador")
	t.abrir("/calendario/locais")
	checa("sem Novo local", page.locator('[data-acao="novo"]').count(), 0)
	t.abrir(f"/calendario/locais/{ctx['local']}?aba=visita")
	checa("sem botão de visita", page.locator('[data-acao="visita"]').count(), 0)
	checa("sem Editar", page.locator('[data-acao="editar"]').count(), 0)
	t.abrir(f"/calendario/locais/{ctx['local']}/visita?v={ctx['visita1']}")
	verdade("visita só leitura", page.locator(".vst-leitura").count() == 1)
	ctx["url_foto"] = page.locator(".vst-galeria__foto").first.get_attribute("href")
	r = page.request.get(f"{BASE}{ctx['url_foto']}")
	checa("visualizador abre a foto", r.status, 200)


def cenario_sem_papel(t, ctx):
	page = t.page
	print("\nSem papel no calendário")
	r = page.request.get(f"{BASE}{ctx['url_foto']}")
	checa("foto negada", r.status, 403)
	for rota in (
		"/calendario/locais",
		f"/calendario/locais/{ctx['local']}",
		f"/calendario/locais/{ctx['local']}/visita?v={ctx['visita1']}",
	):
		resposta = page.goto(f"{BASE}{rota}")
		verdade(
			f"{rota.split('?')[0]} negada",
			resposta.status == 403 or "acesso" in page.locator("main").inner_text().lower(),
		)


def cenario_desktop(t, ctx):
	page = t.page
	print("\nDesktop")
	t.abrir("/calendario/locais")
	t.foto("17-lista")
	t.abrir(f"/calendario/locais/{ctx['local']}?aba=visita")
	t.foto("09-local-visita", pagina_toda=True)
	page.locator('.lcl-cabeca [data-acao="editar"], header [data-acao="editar"]').first.click()
	page.wait_for_selector("#lcl-f-nome", state="visible")
	t.foto("01-form-local", alvo="dialogo")


def rodar(ctx, prints):
	from playwright.sync_api import sync_playwright

	sids = {
		"admin": sid_de("Administrator"),
		"visu": sid_de(ctx["visu_user"]),
		"sem": sid_de(ctx["sem_papel"]),
	}
	with sync_playwright() as p:
		browser = p.chromium.launch(
			executable_path=CHROME,
			args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"],
		)
		t = Tela(browser, sids["admin"], CELULAR, prints)
		cenario_novo_local(t, ctx)
		cenario_primeira_visita(t, ctx)
		cenario_atualizar(t, ctx)
		cenario_atividade(t, ctx)
		t.fechar()

		t = Tela(browser, sids["admin"], DESKTOP, prints)
		cenario_desktop(t, ctx)
		t.fechar()

		t = Tela(browser, sids["visu"], CELULAR, None)
		cenario_visualizador(t, ctx)
		t.fechar()

		t = Tela(browser, sids["sem"], CELULAR, None)
		cenario_sem_papel(t, ctx)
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
