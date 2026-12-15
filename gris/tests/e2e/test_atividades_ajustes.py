"""Validação ponta a ponta dos ajustes de fotos, lista e público das atividades.

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_ajustes.py [--prints DIR]

Cobre, num celular de 390 px e no desktop:
  - aba Fotos do local: fotos de todas as visitas concluídas, agrupadas por item, com filtro
    por item e por "Última visita / Todas";
  - carrossel: abre na foto tocada, conta "N de M", anda pela seta e pelo teclado, fecha no Esc
    e devolve o foco; a faixa da aba Visita técnica e a galeria da visita abrem o mesmo carrossel;
  - lista de atividades sem "Abertura geral" nem "Sem atividade", com os selos "Para adultos"
    e "Distrital";
  - formulário do /calendario com Nível Distrital e "Para quem" (só para Atividade), até a prévia;
  - página da atividade para adultos: selo, "Para quem" (gravado no cartão e desfeito) e o
    aviso na lista de participantes;
  - os cartões Sobre, Quando e Quem participa com tudo (nome, datas, horário, seções, visitas e
    nível) para quem edita o calendário, até o aviso no cartão.

No Calendario, o navegador só grava o "Para quem", que não avisa os Métodos; o resto vai até o
aviso no cartão (confirmar mandaria o WhatsApp). Dados fictícios ("Exemplo"), apagados no fim.
"""

import io
import pathlib
import random
import sys
from unittest.mock import patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
MARCA = "e2eajs"
NOME_LOCAL = "Sítio Recanto Exemplo"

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


def _foto_png(ceu, chao, rotulo):
	"""Foto fictícia: céu, chão e um bloco, conteúdo único por chamada."""
	from PIL import Image, ImageDraw

	img = Image.new("RGB", (1200, 900), ceu)
	d = ImageDraw.Draw(img)
	horizonte = random.randint(420, 560)
	d.rectangle([0, horizonte, 1200, 900], fill=chao)
	x = random.randint(120, 700)
	d.rectangle([x, horizonte - 220, x + 360, horizonte + 40], fill=(236, 232, 222))
	d.polygon(
		[(x - 30, horizonte - 220), (x + 180, horizonte - 330), (x + 390, horizonte - 220)],
		fill=(150, 70, 55),
	)
	d.text((40, 40), rotulo, fill=(255, 255, 255))
	saida = io.BytesIO()
	img.save(saida, "PNG")
	return saida.getvalue()


FOTOS_ANTIGA = (
	("Acesso", "Portão da estrada", ((150, 190, 220), (120, 140, 90))),
	("Banheiros", "Banheiro masculino", ((170, 200, 225), (180, 170, 150))),
	("Geral", "Vista do campo", ((140, 185, 225), (95, 150, 80))),
)
FOTOS_NOVA = (
	("Banheiros", "Banheiro reformado", ((160, 195, 230), (175, 165, 140))),
	("Banheiros", "Chuveiros", ((175, 205, 230), (160, 160, 150))),
	("Áreas de risco", "Lago sem cerca", ((150, 185, 215), (80, 130, 110))),
	("Geral", "Área de barracas", ((145, 190, 230), (100, 155, 85))),
)


def _visita(local, data, fotos):
	import frappe

	from gris.api.atividades import visitas

	visita = visitas.iniciar_visita(local)["visita"]
	frappe.db.set_value("Visita Tecnica", visita, "data", data)
	for item, legenda, (ceu, chao) in fotos:
		frappe.form_dict = frappe._dict(visita=visita, legenda=legenda, item=item)
		frappe.local.uploaded_file = _foto_png(ceu, chao, legenda)
		frappe.local.uploaded_filename = "foto.png"
		visitas.receber_foto()
	modified = frappe.db.get_value("Visita Tecnica", visita, "modified")
	modified = visitas.salvar_visita(visita, {"estacionamento": "Sim", "qtd_banheiros": 4}, str(modified))[
		"modified"
	]
	r = visitas.concluir_visita(visita, str(modified))
	assert r["ok"], r
	return visita


def _atividade(id_, **campos):
	import frappe

	return (
		frappe.get_doc({"doctype": "Calendario", "id": f"{MARCA}-{id_}", **campos})
		.insert(ignore_permissions=True)
		.name
	)


def semear():
	import frappe

	from gris.api.atividades import locais

	frappe.set_user("Administrator")
	with patch("gris.api.atividades.mapas.enfileirar_rota_da_sede"):
		r = locais.salvar_local(
			{
				"nome": NOME_LOCAL,
				"tipo": "Particular",
				"endereco": {"texto": "Estrada do Exemplo, km 12", "cidade": "Campo Largo", "uf": "PR"},
				"contatos": [{"pessoa": "Sr. Exemplo", "funcao": "Caseiro", "telefone": "(41) 90000-0010"}],
			}
		)
	assert r["ok"], r
	local = r["name"]
	antiga = _visita(local, "2025-03-08", FOTOS_ANTIGA)
	nova = _visita(local, "2026-11-21", FOTOS_NOVA)

	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		ctx = {
			"local": local,
			"antiga": antiga,
			"nova": nova,
			"adultos": _atividade(
				"adultos",
				atividade="Encontro de Escotistas Exemplo",
				inicio="2027-02-06 08:00:00",
				termino="2027-02-06 17:00:00",
				local="Parque Exemplo",
				nivel="Distrital",
				publico="Adultos",
				todo_o_grupo=1,
				tem_participantes=1,
			),
			"jovens": _atividade(
				"jovens",
				atividade="Acampamento de Verão Exemplo",
				inicio="2027-02-13 07:30:00",
				termino="2027-02-14 16:00:00",
				local="Sítio Exemplo",
				nivel="Local",
				todo_o_grupo=1,
				tem_participantes=1,
			),
			"abertura": _atividade(
				"abertura",
				atividade="Abertura Exemplo",
				inicio="2027-02-20 14:00:00",
				termino="2027-02-20 17:00:00",
				abertura_geral=1,
				todo_o_grupo=1,
			),
			"sem": _atividade(
				"sem",
				atividade="Recesso Exemplo",
				inicio="2027-02-27 00:00:00",
				termino="2027-02-27 23:59:59",
				sem_atividade=1,
				todo_o_grupo=1,
			),
		}
	frappe.db.commit()
	return ctx


def limpar():
	import frappe

	frappe.db.rollback()
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		for nome in frappe.get_all("Calendario", filters={"id": ["like", f"{MARCA}-%"]}, pluck="name"):
			frappe.delete_doc("Calendario", nome, force=True, ignore_permissions=True)
	locais = frappe.get_all("Local de Atividade", filters={"nome": NOME_LOCAL}, pluck="name")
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
		self.contexto = browser.new_context(viewport=viewport, service_workers="block", has_touch=True)
		self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		for padrao in (
			"**://www.google.com/maps/**",
			"**://maps.googleapis.com/**",
			"**://maps.gstatic.com/**",
		):
			self.contexto.route(padrao, lambda r: r.abort())
		self.page = self.contexto.new_page()
		self.page.on("pageerror", lambda erro: falhas.append(f"erro de JS na página: {erro}"))
		self.celular = viewport["width"] < 768
		self.prints = prints

	def abrir(self, rota):
		self.page.goto(f"{BASE}{rota}", wait_until="networkidle")
		self.page.wait_for_timeout(300)

	def foto(self, nome, alvo="main", pagina_toda=False):
		if not self.prints:
			return
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = 'none'));
				document.querySelectorAll('.portal-topbar').forEach((e) => (e.style.position = 'static'));
				const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
				trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
				trocar('.portal-user-trigger__name', 'Pessoa Exemplo');
				trocar('.portal-user-trigger__email', 'pessoa@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
				// Seções do dev.gris têm nomes reais: no print, nomes fictícios (chips, visitas,
				// prévia), sempre o mesmo nome fictício para a mesma seção.
				const secoes = [...new Set(
					[...document.querySelectorAll('.cal-chip[data-secao], [data-secao-chip]')]
						.map((e) => e.dataset.secao || e.dataset.secaoChip)
						.filter((n) => n && !/Exemplo/.test(n))
				)];
				const ficticio = new Map(secoes.map((n, i) => [n, `Seção Exemplo ${i + 1}`]));
				const ordem = [...ficticio.keys()].sort((a, b) => b.length - a.length);
				const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
				while (w.nextNode()) {
					let v = w.currentNode.nodeValue.replace(/Administrator/g, 'Marina Exemplo');
					for (const n of ordem) if (v.includes(n)) v = v.split(n).join(ficticio.get(n));
					if (v !== w.currentNode.nodeValue) w.currentNode.nodeValue = v;
				}
			}"""
		)
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{nome}-{sufixo}.png"
		if alvo == "tela":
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


def contador(page):
	return page.locator("dialog.gfv .gfv__conta").inner_text().strip()


def carrossel_aberto(page):
	return page.evaluate("() => !!document.querySelector('dialog.gfv')?.open")


# ---------------------------------------------------------------------------
# Cenários
# ---------------------------------------------------------------------------


def cenario_fotos(t, ctx):
	print("aba Fotos e carrossel" + (" (celular)" if t.celular else " (desktop)"))
	p = t.page
	t.abrir(f"/calendario/locais/{ctx['local']}?aba=visita")

	faixa = p.locator(".lcl-faixa a[data-galeria]")
	checa("fotos na faixa da última visita", faixa.count(), len(FOTOS_NOVA))
	if t.celular:
		t.foto("visita-faixa", ".lcl-faixa-fotos")

	p.locator('[data-ir-aba="fotos"]').click()
	p.wait_for_timeout(250)
	checa("aba Fotos selecionada", p.locator("#lcl-aba-fotos").get_attribute("aria-selected"), "true")
	grupos = p.locator("#lcl-fotos section.lcl-grupo")
	checa(
		"grupos na ordem do checklist",
		[g.strip() for g in grupos.locator("h2").all_inner_texts()],
		["Acesso", "Banheiros", "Áreas de risco", "Geral"],
	)
	checa("fotos visíveis (todas as visitas)", p.locator("#lcl-fotos .lcl-grade li:visible").count(), 7)
	t.foto("fotos-aba", "#lcl-fotos")

	# Só a última visita: "Acesso" (só da antiga) some.
	p.locator('[data-filtro-visitas="ultima"]').click()
	p.wait_for_timeout(150)
	checa("fotos visíveis (última visita)", p.locator("#lcl-fotos .lcl-grade li:visible").count(), 4)
	checa(
		"grupo Acesso escondido",
		p.locator("#lcl-fotos section.lcl-grupo:visible h2").first.inner_text().strip(),
		"Banheiros",
	)
	p.locator('[data-filtro-visitas="todas"]').click()

	# Filtro por item.
	p.locator("#lcl-fotos [data-filtro-item]", has_text="Banheiros").click()
	p.wait_for_timeout(150)
	checa(
		"só Banheiros",
		[g.strip() for g in p.locator("#lcl-fotos section.lcl-grupo:visible h2").all_inner_texts()],
		["Banheiros"],
	)
	if t.celular:
		t.foto("fotos-filtro-banheiros", "#lcl-fotos")

	# Carrossel do grupo: abre na foto tocada.
	p.locator("#lcl-fotos section.lcl-grupo:visible a[data-galeria]").nth(1).click()
	p.wait_for_function("() => document.querySelector('dialog.gfv')?.open")
	p.wait_for_timeout(350)
	checa("carrossel abre na 2ª foto do grupo", contador(p), "2 de 3")
	verdade("legenda com a data da visita", "Visita de" in p.locator("dialog.gfv .gfv__meta").inner_text())
	t.foto("carrossel", "tela")
	if t.celular:
		p.locator("dialog.gfv .gfv__seta--prox").click(force=True)
	else:
		p.keyboard.press("ArrowRight")
	p.wait_for_timeout(500)
	checa("próxima foto", contador(p), "3 de 3")
	if not t.celular:
		p.keyboard.press("ArrowLeft")
		p.wait_for_timeout(500)
		checa("tecla esquerda volta", contador(p), "2 de 3")
	p.keyboard.press("Escape")
	p.wait_for_timeout(250)
	verdade("Esc fecha o carrossel", not carrossel_aberto(p))
	checa(
		"foco volta para a foto tocada",
		p.evaluate("() => document.activeElement?.matches('a[data-galeria]')"),
		True,
	)

	# Faixa da aba Visita técnica abre o mesmo carrossel, com as fotos da última visita.
	p.locator("#lcl-aba-visita").click()
	p.wait_for_timeout(200)
	p.locator(".lcl-faixa a[data-galeria]").first.click()
	p.wait_for_function("() => document.querySelector('dialog.gfv')?.open")
	p.wait_for_timeout(300)
	checa("carrossel da faixa", contador(p), f"1 de {len(FOTOS_NOVA)}")
	p.locator('dialog.gfv [data-gfv="fechar"]').click()
	p.wait_for_timeout(200)
	verdade("botão Fechar fecha", not carrossel_aberto(p))


def cenario_visita(t, ctx):
	print("galeria da visita concluída" + (" (celular)" if t.celular else " (desktop)"))
	p = t.page
	t.abrir(f"/calendario/locais/{ctx['local']}/visita?v={ctx['antiga']}")
	galeria = p.locator(".vst-galeria a[data-galeria]")
	checa("fotos na galeria", galeria.count(), len(FOTOS_ANTIGA))
	galeria.nth(2).click()
	p.wait_for_function("() => document.querySelector('dialog.gfv')?.open")
	p.wait_for_timeout(300)
	checa("carrossel da visita", contador(p), "3 de 3")
	checa(
		"título do carrossel",
		p.locator("dialog.gfv .gfv__titulo").inner_text().strip(),
		"Visita de 08/03/2025",
	)
	if t.celular:
		t.foto("visita-carrossel", "tela")
	p.keyboard.press("Escape")


def cenario_lista(t, ctx):
	print("lista de atividades" + (" (celular)" if t.celular else " (desktop)"))
	p = t.page
	t.abrir("/calendario/atividades")
	nomes = p.evaluate(
		"() => JSON.parse(document.querySelector('#atvs-dados').textContent).atividades.map((a) => a.name)"
	)
	verdade("atividade para adultos na lista", ctx["adultos"] in nomes)
	verdade("atividade de jovens na lista", ctx["jovens"] in nomes)
	verdade("abertura geral fora da lista", ctx["abertura"] not in nomes)
	verdade("sem atividade fora da lista", ctx["sem"] not in nomes)
	p.locator("#atvs-busca").fill("Exemplo")
	p.wait_for_timeout(300)
	linhas = p.locator("#atvs-lista a.atvs-linha")
	checa("linhas com Exemplo", linhas.count(), 2)
	selos = linhas.first.locator(".atvs-selo").all_inner_texts()
	checa("selos da atividade para adultos", [s.strip() for s in selos], ["Para adultos", "Distrital"])
	checa("atividade de jovens sem selo de público", linhas.nth(1).locator(".atvs-selo").count(), 0)
	checa("um cabeçalho de mês só", p.locator("#atvs-lista .atvs-mes").count(), 1)
	t.foto("lista", "#atvs-lista")


def cenario_formulario(t, ctx):
	print("formulário do calendário" + (" (celular)" if t.celular else " (desktop)"))
	p = t.page
	t.abrir("/calendario?nova=1")
	p.wait_for_selector("#cal-dlg[open]", state="attached")
	p.wait_for_timeout(400)
	bloco = p.locator("#cal-f-publico-bloco")
	verdade("Para quem aparece em Atividade", bloco.is_visible())
	checa("Jovens é o padrão", p.locator('[data-publico="Jovens"]').get_attribute("aria-pressed"), "true")
	opcoes = p.evaluate(
		"() => [...document.querySelectorAll('#cal-f-nivel [role=option]')].map((o) => o.textContent.trim())"
	)
	verdade(
		"Nível tem Distrital entre Local e Regional",
		opcoes.index("Distrital") == opcoes.index("Local") + 1 == opcoes.index("Regional") - 1,
	)

	p.locator('[data-tipo="sem"]').click()
	p.wait_for_timeout(150)
	verdade("Para quem some em Sem atividade", not bloco.is_visible())
	p.locator('[data-tipo="atv"]').click()
	p.wait_for_timeout(150)

	p.locator("#cal-f-nome").fill("Curso Exemplo para Escotistas")
	p.locator("#cal-f-todo input").check()
	p.locator('[data-publico="Adultos"]').click()
	checa("Adultos marcado", p.locator('[data-publico="Adultos"]').get_attribute("aria-pressed"), "true")
	p.locator("#cal-f-publico-bloco").scroll_into_view_if_needed()
	t.foto("form-para-quem", "#cal-dlg > div")

	# Só a prévia: gravar avisaria Métodos no WhatsApp.
	with p.expect_response(lambda r: "salvar_atividade" in r.url) as resp:
		p.locator('[data-acao="revisar"]').click()
	corpo = resp.value.json()["message"]
	checa("prévia leva o público", corpo["plano"]["publico"], "Adultos")
	p.wait_for_timeout(400)
	verdade("prévia mostra Para adultos", p.get_by_text("Para adultos").first.is_visible())


def _cartao(p, cartao):
	p.locator(f"#{cartao} [data-editar-cartao]").first.click()
	p.wait_for_selector(f"#{cartao}[data-editando]")
	p.wait_for_timeout(150)


def _trocar_publico(p, valor):
	"""Grava o "Para quem" pelo cartão Quem participa (não avisa os Métodos: grava direto)."""
	_cartao(p, "atv-c-quem")
	p.locator(f'#atv-f-publico [data-publico="{valor}"]').click()
	with p.expect_response(
		lambda r: "salvar_atividade" in r.url and '"previa":0' in (r.request.post_data or "")
	) as resp:
		p.locator("#atv-c-quem [data-cartao-salvar]").click()
	p.wait_for_selector("#atv-c-quem:not([data-editando])")
	return resp.value.json()["message"]


def cenario_atividade(t, ctx):
	print("página da atividade para adultos" + (" (celular)" if t.celular else " (desktop)"))
	p = t.page
	t.abrir(f"/calendario/atividades/{ctx['adultos']}")
	selos = [s.strip() for s in p.locator(".atv-selos .atv-selo").all_inner_texts()]
	verdade("selo Para adultos", "Para adultos" in selos)
	verdade("selo Nível distrital", "Nível distrital" in selos)
	verdade("Para quem: Adultos", p.locator("#atv-c-quem .atv-kv dd", has_text="Adultos").count() == 1)
	verdade(
		"sem 'Responsáveis' na atividade para adultos",
		"Responsáveis" not in p.locator("#atv-c-quem [data-leitura]").inner_text(),
	)
	if t.celular:
		t.foto("atividade-cabeca", ".atv-cabeca")

	_cartao(p, "atv-c-quem")
	checa(
		"cartão abre com Adultos",
		p.locator('#atv-f-publico [data-publico="Adultos"]').get_attribute("aria-pressed"),
		"true",
	)
	verdade("sem o switch dos responsáveis", p.locator("#atv-f-responsaveis-item").is_hidden())
	p.locator('#atv-f-publico [data-publico="Jovens"]').click()
	verdade("Jovens mostra o switch dos responsáveis", p.locator("#atv-f-responsaveis-item").is_visible())
	p.locator("#atv-c-quem [data-cartao-cancelar]").click()

	# Para quem não avisa os Métodos: grava direto e a leitura e os selos acompanham.
	salvo = _trocar_publico(p, "Jovens")
	checa(
		"plano da página",
		[(m["rotulo"], m["depois"]) for m in salvo["plano"]["mudancas"]],
		[("Para quem", "Para jovens")],
	)
	verdade("selo Para adultos some", "Para adultos" not in p.locator(".atv-selos").inner_text())
	if t.celular:
		t.foto("atividade-quem-jovens", "#atv-c-quem")
	_trocar_publico(p, "Adultos")
	verdade("selo Para adultos volta", "Para adultos" in p.locator(".atv-selos").inner_text())

	t.abrir(f"/calendario/atividades/{ctx['adultos']}?aba=participantes")
	vazio = p.locator("#atv-participantes .atv-vazio")
	p.get_by_role("heading", name="Montar a lista de participantes").wait_for(timeout=8000)
	p.wait_for_timeout(300)
	texto = vazio.inner_text()
	verdade("aviso de atividade para adultos", "Atividade para adultos" in texto)
	contagem = [b.strip() for b in vazio.locator("p b").all_inner_texts()]
	verdade("conta só adultos", contagem and all("adult" in b for b in contagem))
	if t.celular:
		t.foto("atividade-participantes", "#atv-participantes .atv-vazio")


def cenario_editar_tudo(t, ctx):
	"""Nome, datas, nível e seções avisam os Métodos: o cartão mostra o aviso e pede
	confirmação. Aqui só até o aviso (confirmar mandaria o WhatsApp)."""
	print("editar tudo na página da atividade" + (" (celular)" if t.celular else " (desktop)"))
	p = t.page
	t.abrir(f"/calendario/atividades/{ctx['jovens']}")

	_cartao(p, "atv-c-sobre")
	checa("nome preenchido", p.locator("#atv-f-nome").input_value(), "Acampamento de Verão Exemplo")
	checa("nível", p.evaluate("() => document.querySelector('#atv-f-nivel').value"), "Local")
	# Nome vazio é apontado antes da prévia.
	p.locator("#atv-f-nome").fill("")
	p.locator("#atv-c-sobre [data-cartao-salvar]").click()
	checa("nome vazio fica inválido", p.locator("#atv-f-nome").get_attribute("aria-invalid"), "true")
	p.locator("#atv-f-nome").fill("Acampamento de Verão Exemplo II")
	p.locator("#atv-f-nivel button").first.click()
	p.locator("#atv-f-nivel [role=option]", has_text="Regional").click()
	p.wait_for_timeout(150)
	with p.expect_response(lambda r: "salvar_atividade" in r.url) as resp:
		p.locator("#atv-c-sobre [data-cartao-salvar]").click()
	plano = resp.value.json()["message"]["plano"]
	verdade("prévia muda nome e nível", {"Nome", "Nível"} <= {m["rotulo"] for m in plano["mudancas"]})
	p.wait_for_selector("#atv-c-sobre [data-cartao-aviso]:not([hidden])")
	verdade(
		"aviso dos Métodos no cartão", "Métodos" in p.locator("#atv-c-sobre [data-cartao-aviso]").inner_text()
	)
	p.locator("#atv-c-sobre [data-cartao-cancelar]").click()

	_cartao(p, "atv-c-quando")
	checa(
		"começa",
		p.evaluate("() => String(document.querySelector('#atv-f-ini').value).slice(0, 10)"),
		"2027-02-13",
	)
	checa(
		"termina",
		p.evaluate("() => String(document.querySelector('#atv-f-fim').value).slice(0, 10)"),
		"2027-02-14",
	)
	checa("horário de início", p.evaluate("() => document.querySelector('#atv-f-hi').value"), "07:30")
	p.locator("#atv-f-dia-inteiro input").check()
	verdade("dia inteiro esconde os horários", not p.locator("#atv-f-horas").is_visible())
	if t.prints:
		t.foto("atividade-cartao-quando", "#atv-c-quando")
	with p.expect_response(lambda r: "salvar_atividade" in r.url) as resp:
		p.locator("#atv-c-quando [data-cartao-salvar]").click()
	plano = resp.value.json()["message"]["plano"]
	checa("prévia muda o Quando", [m["rotulo"] for m in plano["mudancas"]], ["Quando"])
	p.locator("#atv-c-quando [data-cartao-cancelar]").click()

	_cartao(p, "atv-c-quem")
	checa("todo o grupo ligado", p.locator("#atv-f-todo input").is_checked(), True)
	# Sem "Todo o grupo" e sem seção: erro; com uma seção, a visita aparece.
	p.locator("#atv-f-todo input").uncheck()
	p.locator("#atv-c-quem [data-cartao-salvar]").click()
	verdade("pede uma seção", p.locator("#atv-f-erro-secoes").is_visible())
	chip = p.locator("#atv-f-chips [data-secao-chip]").first
	secao = chip.get_attribute("data-secao-chip")
	chip.click()
	checa("seção escolhida", chip.get_attribute("aria-pressed"), "true")
	verdade("erro some", not p.locator("#atv-f-erro-secoes").is_visible())
	p.locator('#atv-f-visitas [data-visita="0"]').check()
	if t.prints:
		t.foto("atividade-editar-quem", "#atv-c-quem")
	with p.expect_response(lambda r: "salvar_atividade" in r.url) as resp:
		p.locator("#atv-c-quem [data-cartao-salvar]").click()
	plano = resp.value.json()["message"]["plano"]
	checa(
		"seção entra e o grupo sai",
		(plano["secoes_incluidas"], plano["secoes_removidas"]),
		([secao], ["Todo o grupo"]),
	)
	checa("visita incluída", plano["visitas_incluidas"], [secao])
	p.wait_for_selector("#atv-c-quem [data-cartao-aviso]:not([hidden])")
	verdade("aviso lista quem participa", p.locator("#atv-c-quem .atv-quem-muda li").count() >= 2)
	if t.prints:
		t.foto("atividade-editar-quem-aviso", "#atv-c-quem")
	p.keyboard.press("Escape")
	p.wait_for_selector("#atv-c-quem:not([data-editando])")


def rodar(ctx, prints):
	import frappe
	from playwright.sync_api import sync_playwright

	sid = sid_de("Administrator")
	with sync_playwright() as pw:
		browser = pw.chromium.launch(
			executable_path=CHROME, args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"]
		)
		for viewport in (CELULAR, DESKTOP):
			t = Tela(browser, sid, viewport, prints)
			try:
				cenario_fotos(t, ctx)
				cenario_visita(t, ctx)
				cenario_lista(t, ctx)
				cenario_formulario(t, ctx)
				cenario_atividade(t, ctx)
				cenario_editar_tudo(t, ctx)
			finally:
				t.fechar()
		browser.close()
	frappe.db.rollback()
	checa(
		"nada gravado no Calendario pelo navegador",
		frappe.db.count("Calendario", {"atividade": "Curso Exemplo para Escotistas"}),
		0,
	)
	checa(
		"público da atividade intacto",
		frappe.db.get_value("Calendario", ctx["adultos"], "publico"),
		"Adultos",
	)
	checa(
		"nome intacto (só prévia)",
		frappe.db.get_value("Calendario", ctx["jovens"], "atividade"),
		"Acampamento de Verão Exemplo",
	)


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
		ctx = semear()
		rodar(ctx, prints)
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
