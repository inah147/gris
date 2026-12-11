"""Validação ponta a ponta da aba Segurança (fase 4 das atividades do calendário).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_seguranca.py \
        [--prints DIR] [--pdf ARQUIVO] [--previa]

Cobre, num celular de 390 px (e no desktop para os prints):
  - coordenadora sem papel do calendário: o plano nasce semeado (15 riscos, 13 itens), a faixa
    "Emergência: SAMU 192" liga, a aba abre no Resumo e navega por partes (faixa presa no topo,
    pendência que leva à parte, "Próxima", parte no endereço), os serviços (buscados com o Google simulado) aparecem com
    "Ligar", e cada bloco grava sozinho: conferir serviço, hospital de referência e condutor,
    risco pelo diálogo, checklist com observação, quem acompanha, apoio e transporte com CNPJ
    (inválido recusado no campo, válido formatado);
  - resumo da última visita técnica do local, com as fotos abrindo o carrossel;
  - PDF exportado pelo navegador (A4, até 3 páginas);
  - visualizador: vê o plano e os telefones dos serviços, sem telefones pessoais nem edição em
    nenhuma parte;
  - no computador: o menu lateral, o link direto para uma parte e a linha do risco que abre o
    diálogo;
  - atividade "Para adultos": riscos de jovens recolhidos, sem "Pais informados" e o bloco
    "Adultos na atividade"; abertura geral: escotistas informados à mão.

O Google não é chamado (busca simulada em processo; o navegador bloqueia maps.*). Nada vai para
o WhatsApp (o aviso de Métodos é desligado na semeadura). Dados fictícios ("Exemplo"),
apagados no fim.
"""

import io
import pathlib
import random
import sys
from unittest.mock import patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-seguranca.teste.gris"
MARCA = "e2eseg"
SECOES = (("Tropa Exemplo", "Escoteiro"), ("Clã Exemplo", "Pioneiro"))
NOME_LOCAL = "Sítio Recanto Exemplo"

CELULAR = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 900}

falhas = []
criados = {"User": []}
# Nomes reais do dev.gris que não podem sair num print (o repositório é público).
proibidos = []


def carregar_proibidos():
	import frappe

	secoes = frappe.db.sql(
		"select distinct secao from tabAssociado where ifnull(secao, '') != ''", pluck=True
	)
	uel = frappe.db.get_singles_dict("Definicao da UEL").get("nome_da_uel") or ""
	ficticias = {s for s, _ in SECOES}
	proibidos[:] = [t for t in [*secoes, uel] if t and t not in ficticias]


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
	criados["User"].append(email)
	return email


def _associado(nome, categoria, nascimento, secao, ramo, funcao="", telefone="", usuario=None):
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
			"funcao": funcao,
			"telefone": telefone or "41 90000-0099",
			"validade_registro": "2027-12-31",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	if usuario:
		frappe.db.set_value("Associado", doc.name, "id_escoteiros", usuario, update_modified=False)
	return doc.name


def _atividade(id_, **campos):
	import frappe

	return (
		frappe.get_doc({"doctype": "Calendario", "id": f"{MARCA}-{id_}", **campos})
		.insert(ignore_permissions=True)
		.name
	)


def _foto_png(ceu, chao, rotulo):
	from PIL import Image, ImageDraw

	img = Image.new("RGB", (1200, 900), ceu)
	d = ImageDraw.Draw(img)
	horizonte = random.randint(420, 560)
	d.rectangle([0, horizonte, 1200, 900], fill=chao)
	x = random.randint(120, 700)
	d.rectangle([x, horizonte - 220, x + 360, horizonte + 40], fill=(236, 232, 222))
	d.text((40, 40), rotulo, fill=(255, 255, 255))
	saida = io.BytesIO()
	img.save(saida, "PNG")
	return saida.getvalue()


def _visita(local):
	import frappe

	from gris.api.atividades import visitas

	visita = visitas.iniciar_visita(local)["visita"]
	# Quem fez: nome de exemplo (senão sai "Administrator" na aba e no PDF).
	frappe.db.set_value(
		"Visita Tecnica", visita, {"data": "2026-11-21", "responsavel_nome": "Marina Exemplo"}
	)
	for item, legenda, (ceu, chao) in (
		("Áreas de risco", "Lago sem cerca", ((150, 185, 215), (80, 130, 110))),
		("Banheiros", "Banheiro reformado", ((160, 195, 230), (175, 165, 140))),
		("Geral", "Área de barracas", ((145, 190, 230), (100, 155, 85))),
	):
		frappe.form_dict = frappe._dict(visita=visita, legenda=legenda, item=item)
		frappe.local.uploaded_file = _foto_png(ceu, chao, legenda)
		frappe.local.uploaded_filename = "foto.png"
		visitas.receber_foto()
	modified = str(frappe.db.get_value("Visita Tecnica", visita, "modified"))
	modified = visitas.salvar_visita(
		visita,
		{
			"estacionamento": "Sim",
			"embarque_seguro": "Sim",
			"qtd_banheiros": 4,
			"agua_potavel": "Sim",
			"abrigo_chuva": "Sim",
			"areas_risco": "Sim",
			"areas_risco_obs": "Lago sem cerca a 200 m da área de barracas.",
			"sinal_vivo": "Fraco",
			"sinal_claro": "Sem",
			"sinal_tim": "Bom",
		},
		modified,
	)["modified"]
	r = visitas.concluir_visita(visita, str(modified))
	assert r["ok"], r
	return visita


# Busca do Google simulada: 5 tipos, com telefone; a rota de carro vem da matriz simulada.
LUGARES = {
	"Hospital": [
		("Hospital Regional Exemplo", "(41) 3000-0101", -25.43, -49.50),
		("Hospital São Exemplo", "(41) 3000-0111", -25.47, -49.56),
		("Hospital Particular Exemplo", "(41) 3000-0121", -25.48, -49.57),
	],
	"UPA": [("UPA 24h Exemplo", "(41) 3000-0102", -25.44, -49.51)],
	"UBS": [("UBS Vila Exemplo", "(41) 3000-0103", -25.452, -49.52)],
	"Bombeiros": [("Corpo de Bombeiros Exemplo", "(41) 3000-0104", -25.441, -49.508)],
	"Delegacia": [("Delegacia de Polícia Exemplo", "(41) 3000-0105", -25.439, -49.505)],
}


def _proximos(lat, lng, tipo, raio, limite=5):
	return {
		"ok": True,
		"lugares": [
			{
				"tipo": tipo,
				"nome": nome,
				"endereco": f"Rua Exemplo, {100 + i * 10}, Campo Largo - PR",
				"telefone": tel,
				"place_id": f"ChIJ{tipo[:3]}{i}" + "x" * 20,
				"latitude": la,
				"longitude": lo,
				"linha_reta_km": 5.0 + i,
			}
			for i, (nome, tel, la, lo) in enumerate(LUGARES[tipo])
		],
	}


# CNES simulado: um hospital de cada natureza; UPA e UBS são públicas pela sigla.
NATUREZAS = {
	"Hospital Regional Exemplo": "Público",
	"Hospital São Exemplo": "Filantrópico",
	"Hospital Particular Exemplo": "Privado",
	"UPA 24h Exemplo": "Público",
	"UBS Vila Exemplo": "Público",
}


def _naturezas(lugares):
	return [{"natureza": NATUREZAS.get(lugar["nome"], ""), "cnes": ""} for lugar in lugares], False


def _rotas(origem, destinos):
	return {
		"ok": True,
		"rotas": [
			{"distancia_km": round(3.1 + i * 1.6, 1), "duracao_min": 6 + i * 2} for i in range(len(destinos))
		],
	}


def semear():
	import frappe

	from gris.api.atividades import locais, participantes, seguranca

	frappe.set_user("Administrator")
	coord_user = _usuario(f"coordenadora@{DOMINIO}")
	visu_user = _usuario(f"visualizador@{DOMINIO}", ("Visualizador Calendario",))
	coordenadora = _associado(
		"Marina Exemplo",
		"Escotista",
		"1986-04-02",
		"Tropa Exemplo",
		"Escoteiro",
		"Chefe de tropa",
		"41 90000-0001",
		coord_user,
	)
	_associado(
		"Rafael Exemplo", "Escotista", "1991-08-15", "Clã Exemplo", "Pioneiro", "Assistente", "41 90000-0002"
	)
	_associado(
		"Sara Exemplo", "Escotista", "1995-01-20", "Tropa Exemplo", "Escoteiro", "Assistente", "41 90000-0003"
	)
	for nome, nascimento in (
		("Ana Exemplo", "2014-02-10"),
		("Bruno Exemplo", "2013-07-21"),
		("Carla Exemplo", "2015-01-30"),
	):
		_associado(nome, "Beneficiário", nascimento, "Tropa Exemplo", "Escoteiro")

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
	_visita(local)

	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		acampamento = _atividade(
			"acampamento",
			atividade="Acampamento de Outono",
			inicio="2027-03-13 07:30:00",
			termino="2027-03-15 16:00:00",
			local=NOME_LOCAL,
			nivel="Local",
			endereco="Estrada do Exemplo, km 12, Campo Largo - PR",
			cidade="Campo Largo",
			uf="PR",
			tem_participantes=1,
			local_atividade=local,
			secoes=[{"secao": s} for s, _ in SECOES],
			coordenadores=[{"associado": coordenadora}],
		)
		adultos = _atividade(
			"adultos",
			atividade="Encontro de Escotistas Exemplo",
			inicio="2027-04-03 08:00:00",
			termino="2027-04-03 17:00:00",
			local="Parque Exemplo",
			publico="Adultos",
			nivel="Distrital",
			tem_participantes=1,
			secoes=[{"secao": s} for s, _ in SECOES],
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
	# Coordenadas direto no banco: pelo save, o job chamaria o Google.
	frappe.db.set_value(
		"Calendario",
		acampamento,
		{"latitude": -25.4583, "longitude": -49.5276, "distancia_sede_km": 38.2, "duracao_sede_min": 52},
		update_modified=False,
	)
	participantes.gerar_participantes(acampamento, previa=0)
	with (
		patch("gris.utils.google_maps.disponivel", return_value=True),
		patch("gris.utils.google_maps.proximos", side_effect=_proximos),
		patch("gris.utils.google_maps.rotas_para_varios", side_effect=_rotas),
		patch("gris.utils.cnes.classificar", side_effect=_naturezas),
	):
		r = seguranca.buscar_servicos(acampamento)
	assert r["ok"], r
	frappe.db.commit()
	return {
		"acampamento": acampamento,
		"adultos": adultos,
		"abertura": abertura,
		"local": local,
		"coord_user": coord_user,
		"visu_user": visu_user,
	}


def limpar():
	import frappe

	frappe.db.rollback()
	frappe.set_user("Administrator")
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		for nome in frappe.get_all("Calendario", filters={"id": ["like", f"{MARCA}-%"]}, pluck="name"):
			frappe.delete_doc("Calendario", nome, force=True, ignore_permissions=True)
	for nome in frappe.get_all("Associado", filters={"secao": ["in", [s for s, _ in SECOES]]}, pluck="name"):
		frappe.db.delete("Participante da Atividade", {"pessoa": nome})
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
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
	# Como no login de verdade: com token CSRF na sessão, POST sem o cabeçalho volta 400.
	frappe.local.session_obj = sessao
	from frappe.sessions import generate_csrf_token

	generate_csrf_token()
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

	def esperar_plano(self):
		self.page.wait_for_selector("#atv-seguranca .seg-emergencia", timeout=15000)
		self.page.wait_for_timeout(250)

	def secao(self, secao):
		"""Abre uma parte do plano pelo menu (lateral no computador, faixa no celular)."""
		self.page.locator(f"#seg-nav .seg-nav__item[data-secao={secao}]").click()
		self.page.wait_for_selector(f"#seg-nav .seg-nav__item[data-secao={secao}][aria-current]")
		self.page.wait_for_timeout(150)

	def foto(self, nome, alvo="main", pagina_toda=False):
		if not self.prints:
			return
		self.page.mouse.move(0, 0)  # sem tooltip de hover no print
		self.page.evaluate(
			"""(recorte) => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = 'none'));
				// No recorte de um bloco, o que fica preso no topo cobriria o bloco; na tela inteira, fica.
				if (recorte) {
					document.querySelectorAll('.seg-emergencia, .portal-topbar, .seg-nav').forEach((e) => (e.style.position = 'static'));
				}
				const trocar = (sel, texto) => document.querySelectorAll(sel).forEach((e) => (e.textContent = texto));
				trocar('.portal-brand__uel', 'Grupo Escoteiro Exemplo');
				trocar('.portal-user-trigger__name', 'Pessoa Exemplo');
				trocar('.portal-user-trigger__email', 'pessoa@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
				const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
				while (w.nextNode()) {
					const v = w.currentNode.nodeValue
						.replace(/Administrator/g, 'Marina Exemplo')
						.replace(/[\\w.-]+@e2e-seguranca\\.teste\\.gris/g, 'pessoa@exemplo.teste');
					if (v !== w.currentNode.nodeValue) w.currentNode.nodeValue = v;
				}
			}""",
			alvo != "tela",
		)
		sufixo = "celular" if self.celular else "desktop"
		caminho = self.prints / f"{nome}-{sufixo}.png"
		visivel = self.page.locator("body" if alvo == "tela" else alvo).first.inner_text()
		for termo in proibidos:
			if termo in visivel:
				falhas.append(f"print {caminho.name} mostraria {termo!r}")
		if alvo == "tela":
			self.page.wait_for_timeout(350)
			self.page.screenshot(path=str(caminho))
		else:
			self.page.locator(alvo).first.screenshot(path=str(caminho))
		self.page.evaluate(
			"""() => {
				document.querySelectorAll('#toaster, .bottom-bar-wrapper').forEach((e) => (e.style.display = ''));
				document.querySelectorAll('.portal-topbar, .seg-emergencia, .seg-nav').forEach((e) => (e.style.position = ''));
			}"""
		)
		print(f"  print: {caminho.name}")

	def fechar(self):
		self.contexto.close()


M = "gris.api.atividades.seguranca."


def _banco():
	"""O navegador gravou em outra transação: sem rollback, a leitura vem do snapshot velho."""
	import frappe

	frappe.db.rollback()
	return frappe


def _plano(atividade):
	return _banco().get_doc("Plano de Seguranca", atividade)


def _resposta(page, metodo, acao):
	with page.expect_response(lambda r: metodo in r.url, timeout=15000) as info:
		acao()
	return info.value


def _escolher(page, select_id, texto):
	"""Select do Basecoat: abre o gatilho e clica a opção pelo texto."""
	page.locator(f"#{select_id}-trigger").click()
	page.locator(f"#{select_id} [role=option]", has_text=texto).first.click()


ACAO_DO_SOL = (
	"Atividades ao ar livre só até as 10h e depois das 16h. Cada patrulha leva 2 L de água por "
	"jovem e protetor solar; a chefia de cada seção confere a reaplicação a cada 2 horas."
)


def riscos_no_computador(t, ctx):
	"""Clique em qualquer ponto da linha abre o risco; medidores coloridos por nível."""
	print("\n[riscos — 1280 px]")
	page = t.page
	# A parte vem do endereço: o link direto abre em Riscos.
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=seguranca&secao=riscos")
	t.esperar_plano()
	checa("parte do endereço", _parte_atual(page), "riscos")
	checa("menu lateral", page.locator("#seg-nav").evaluate("e => getComputedStyle(e).position"), "sticky")
	verdade(
		"menu à esquerda do conteúdo",
		page.locator("#seg-nav").bounding_box()["x"] < page.locator("#seg-conteudo").bounding_box()["x"],
	)
	checa("só a parte aberta", page.locator("#seg-conteudo .seg-bloco").count(), 1)
	linha_sol = page.locator("#seg-riscos tbody tr", has_text="Sol forte")
	checa(
		"medidor de média é amarelo (2)",
		linha_sol.locator(".seg-nivel").first.get_attribute("class"),
		"seg-nivel seg-nivel--2",
	)
	cor = linha_sol.locator(".seg-nivel--2 > span").first.evaluate("e => getComputedStyle(e).backgroundColor")
	checa("cor do tracinho de média", cor, "rgb(245, 158, 11)")
	# Clique na célula da ação, longe do nome.
	page.locator("#seg-riscos tbody tr", has_text="Chuva").locator("td").nth(3).click()
	page.wait_for_selector("#seg-r-acao", state="visible")
	checa("diálogo do risco certo", page.input_value("#seg-r-risco"), "Chuva / clima instável")
	_escolher(page, "seg-r-probabilidade", "Alta")
	_escolher(page, "seg-r-impacto", "Média")
	page.fill(
		"#seg-r-acao",
		"Previsão conferida na véspera e na manhã de cada dia. Com alerta de tempestade, as atividades "
		"vão para o galpão do sítio; lona extra e cordas ficam no carro de apoio.",
	)
	_resposta(page, "salvar_risco", lambda: page.click("[data-seg=salvar-risco]"))
	_esperar_dialogo_fechar(page)
	chuva = next(r for r in _plano(ctx["acampamento"]).riscos if r.chave == "chuva")
	checa("risco salvo pela linha", (chuva.probabilidade, chuva.impacto), ("Alta", "Média"))
	t.foto("riscos", "#seg-riscos")


def _parte_atual(page):
	atual = page.locator("#seg-nav .seg-nav__item[aria-current]")
	return atual.get_attribute("data-secao") if atual.count() == 1 else None


# Em que parte do plano fica cada bloco (espelha SECOES do seguranca.js).
PARTE_DO_BLOCO = {
	"servicos": "servicos",
	"hospital": "servicos",
	"riscos": "riscos",
	"checklist": "checklist",
	"escotistas": "pessoas",
	"apoio": "pessoas",
	"transporte": "transporte",
	"visita": "visita",
}


def _esperar_dialogo_fechar(page):
	page.wait_for_function("() => !document.querySelector('#atv-dlg').open", timeout=10000)


def coordenadora(t, ctx):
	print("\n[coordenadora — 390 px]")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=seguranca")
	t.esperar_plano()
	checa("SAMU liga", page.locator("a.seg-samu").get_attribute("href"), "tel:192")

	# A aba abre no Resumo: o que falta, e cada item leva à parte certa.
	checa("abre no Resumo", _parte_atual(page), "resumo")
	checa(
		"faixa de partes presa",
		page.locator("#seg-nav").evaluate("e => getComputedStyle(e).position"),
		"sticky",
	)
	checa("partes na faixa", page.locator("#seg-nav .seg-nav__item").count(), 7)
	itens = page.locator("#seg-resumo [data-seg=ir]")
	verdade("nota de pendências", itens.count() >= 3)
	verdade(
		"Resumo traz o PDF",
		page.locator("#seg-resumo a.seg-pdf").is_visible(),
	)
	page.evaluate(
		"() => window.scrollTo({ top: document.querySelector('.seg-emergencia').getBoundingClientRect().top + scrollY - 80, behavior: 'instant' })"
	)
	t.foto("plano", "tela")
	ultimo = itens.last
	bloco = ultimo.get_attribute("data-bloco")
	ultimo.click()
	page.wait_for_selector(f"#seg-{bloco}")
	checa("pendência leva à parte", _parte_atual(page), PARTE_DO_BLOCO.get(bloco))
	verdade("parte no endereço", f"secao={PARTE_DO_BLOCO.get(bloco)}" in page.url)

	t.secao("servicos")
	verdade("Resumo some ao trocar", page.locator("#seg-resumo").count() == 0)
	verdade("endereço acompanha", "secao=servicos" in page.url)
	servicos = page.locator("#seg-servicos .seg-lista > li")
	checa("serviços encontrados", servicos.count(), 7)
	selos = page.locator("#seg-servicos .seg-lista .seg-natureza")
	checa("selos de natureza", selos.count(), 5)
	checa(
		"naturezas dos hospitais",
		sorted(page.locator("#seg-servicos .seg-lista .seg-natureza", has_text="o").all_inner_texts()),
		["Filantrópico", "Privado", "Público", "Público", "Público"],
	)
	verdade("nota do CNES visível", page.locator("#seg-servicos .seg-nota-natureza").is_visible())
	t.foto("servicos", "#seg-servicos")
	verdade(
		"bombeiros sem selo",
		page.locator("#seg-servicos .seg-lista li", has_text="Bombeiros").locator(".seg-natureza").count()
		== 0,
	)
	checa(
		"primeiro serviço tem Ligar",
		servicos.first.locator("a.seg-ligar").get_attribute("href"),
		"tel:+554130000101",
	)

	# Natureza no diálogo: só aparece para hospital, UPA e UBS.
	page.locator("#seg-servicos [data-seg=incluir-servico]").first.click()
	page.wait_for_selector("#seg-s-nome", state="visible")
	verdade("natureza aparece para hospital", page.locator("#seg-s-natureza-campo").is_visible())
	_escolher(page, "seg-s-tipo", "Bombeiros")
	page.wait_for_function("() => document.getElementById('seg-s-natureza-campo').hidden")
	verdade("natureza some para bombeiros", not page.locator("#seg-s-natureza-campo").is_visible())
	_escolher(page, "seg-s-tipo", "UBS")
	page.wait_for_function("() => !document.getElementById('seg-s-natureza-campo').hidden")
	page.locator("#seg-s-nome").fill("UBS Incluída Exemplo")
	_escolher(page, "seg-s-natureza", "Público")
	t.foto("servico-natureza", "#atv-dlg > div")
	_resposta(page, "salvar_servico", lambda: page.locator("[data-seg=salvar-servico]").click())
	_esperar_dialogo_fechar(page)
	incluida = next(
		(s for s in _plano(ctx["acampamento"]).servicos if s.nome == "UBS Incluída Exemplo"), None
	)
	checa("natureza escolhida à mão", incluida.natureza if incluida else None, "Público")

	# Conferir o hospital mais próximo.
	_resposta(page, "conferir_servico", lambda: servicos.first.locator("[data-seg=conferir]").click())
	conferidos = [s for s in _plano(ctx["acampamento"]).servicos if s.conferido]
	checa("serviço conferido no banco", len(conferidos), 1)
	checa("quem conferiu", conferidos[0].conferido_por if conferidos else None, ctx["coord_user"])

	# Hospital de referência: o segundo, escolhido no select.
	page.locator("#seg-hospital-ref").scroll_into_view_if_needed()
	_resposta(page, "salvar_campos", lambda: _escolher(page, "seg-hospital-ref", "Hospital São Exemplo"))
	plano = _plano(ctx["acampamento"])
	escolhido = next((s.nome for s in plano.servicos if s.name == plano.hospital_referencia), None)
	checa("hospital de referência", escolhido, "Hospital São Exemplo")

	# Veículo, condutor e telefone gravam sozinhos.
	page.fill("#seg-veiculo_apoio", "Spin prata, placa ABC-1D23")
	page.fill("#seg-condutor_apoio", "Rafael Exemplo")
	page.fill("#seg-telefone_condutor", "(41) 90000-0002")
	# Cada saída de campo grava: três requisições em fila, sem perder nenhum valor.
	page.locator("#seg-veiculo_apoio").focus()
	page.wait_for_load_state("networkidle")
	page.wait_for_function(
		"() => (document.querySelector('[data-salvo=hospital]') || {}).textContent.startsWith('Salvo às')",
		timeout=10000,
	)
	plano = _plano(ctx["acampamento"])
	checa("veículo de apoio", plano.veiculo_apoio, "Spin prata, placa ABC-1D23")
	checa("condutor", plano.condutor_apoio, "Rafael Exemplo")
	checa("telefone do condutor", plano.telefone_condutor, "(41) 90000-0002")
	# O change dos campos sobe pelo bloco: não pode zerar o hospital escolhido.
	escolhido = next((s.nome for s in plano.servicos if s.name == plano.hospital_referencia), None)
	checa("hospital continua escolhido", escolhido, "Hospital São Exemplo")
	t.foto("hospital", "#seg-hospital")

	# Risco pelo diálogo: probabilidade, impacto e responsável.
	t.secao("riscos")
	checa("riscos que valem", page.locator("#seg-riscos .seg-lista > li").count(), 15)
	# Rolando a parte, a faixa fica presa logo abaixo da barra do portal.
	page.evaluate("() => window.scrollBy({ top: 900, behavior: 'instant' })")
	page.wait_for_timeout(200)
	barra = page.locator(".portal-topbar").bounding_box()
	faixa = page.locator("#seg-nav").bounding_box()
	verdade(
		f"faixa presa abaixo da barra ({faixa['y']:.0f} vs {barra['y'] + barra['height']:.0f})",
		abs(faixa["y"] - (barra["y"] + barra["height"])) <= 2,
	)
	page.locator("#seg-riscos .seg-lista [data-seg=editar-risco]", has_text="Sol forte").click()
	page.wait_for_selector("#seg-r-risco")
	_escolher(page, "seg-r-probabilidade", "Média")
	_escolher(page, "seg-r-impacto", "Baixa")
	page.fill("#seg-r-responsavel", "Sara Exemplo")
	checa("ação começa em branco", page.input_value("#seg-r-acao"), "")
	verdade(
		"placeholder pede o detalhe",
		"reduzir este risco" in (page.get_attribute("#seg-r-acao", "placeholder") or ""),
	)
	page.fill("#seg-r-acao", ACAO_DO_SOL)
	t.foto("risco-dialogo", "#atv-dlg > div")
	_resposta(page, "salvar_risco", lambda: page.click("[data-seg=salvar-risco]"))
	_esperar_dialogo_fechar(page)
	sol = next(r for r in _plano(ctx["acampamento"]).riscos if r.chave == "sol")
	checa(
		"risco avaliado",
		(sol.probabilidade, sol.impacto, sol.responsavel, sol.acao),
		("Média", "Baixa", "Sara Exemplo", ACAO_DO_SOL),
	)
	item_sol = page.locator("#seg-riscos .seg-lista > li", has_text="Sol forte")
	checa(
		"medidor da probabilidade",
		item_sol.locator(".seg-nivel").first.get_attribute("aria-label"),
		"Probabilidade média",
	)
	checa(
		"medidor do impacto",
		item_sol.locator(".seg-nivel").nth(1).get_attribute("aria-label"),
		"Impacto baixo",
	)
	verdade(
		"risco sem ação avisa",
		"Ação a descrever" in page.locator("#seg-riscos .seg-lista > li", has_text="Chuva").inner_text(),
	)

	# Um risco que não existe aqui sai da lista (e do PDF).
	page.locator("#seg-riscos .seg-lista [data-seg=editar-risco]", has_text="Atividades em altura").click()
	page.wait_for_selector("#seg-r-aplica")
	page.locator("#seg-r-aplica").uncheck(force=True)
	_resposta(page, "salvar_risco", lambda: page.click("[data-seg=salvar-risco]"))
	_esperar_dialogo_fechar(page)
	checa("riscos que valem depois", page.locator("#seg-riscos .seg-lista > li").count(), 14)
	checa(
		"link dos recolhidos",
		page.locator("#seg-riscos [data-seg=ver-fora]").inner_text().strip(),
		"1 risco não se aplica a esta atividade",
	)

	# Checklist: Sim e uma observação.
	t.secao("checklist")
	checa("itens do checklist", page.locator("#seg-checklist .seg-checklist > li").count(), 13)
	primeiro = page.locator("#seg-checklist .seg-checklist > li").first
	_resposta(page, "responder_item", lambda: primeiro.locator("[data-valor=Sim]").click())
	primeiro = page.locator("#seg-checklist .seg-checklist > li").first
	checa("Sim marcado", primeiro.locator("[data-valor=Sim]").get_attribute("aria-pressed"), "true")
	primeiro.locator("[data-seg=anotar]").click()
	nota = page.locator("#seg-checklist [data-nota]")
	nota.fill("Visita feita em novembro, sem pendências.")
	_resposta(page, "responder_item", lambda: nota.press("Enter"))
	item = _plano(ctx["acampamento"]).checklist[0]
	checa(
		"item respondido",
		(item.resposta, item.observacao),
		("Sim", "Visita feita em novembro, sem pendências."),
	)
	checa(
		"selo do checklist",
		page.locator("#seg-checklist .atv-status").inner_text().strip(),
		"1 de 13 respondidos",
	)
	t.foto("checklist", "#seg-checklist")

	# "Próxima" no fim da parte segue a ordem do menu.
	proxima = page.locator("#seg-conteudo .seg-proxima [data-seg=secao]")
	checa("botão Próxima", proxima.inner_text().strip(), "Próxima: Pessoas")
	proxima.click()
	page.wait_for_selector("#seg-escotistas")
	checa("Próxima abre Pessoas", _parte_atual(page), "pessoas")
	verdade(
		"foco no começo da parte",
		page.evaluate("() => document.activeElement && document.activeElement.id") == "seg-conteudo",
	)

	# Quem acompanha: Sara sai do plano (e continua na lista de participantes).
	checa("escotistas da lista", page.locator("#seg-escotistas .seg-pessoas > li").count(), 3)
	page.click("[data-seg=ajustar-escotistas]")
	caixa = page.locator("#atv-dlg .seg-ajustar__item", has_text="Sara Exemplo").locator("input")
	_resposta(page, "marcar_acompanha", lambda: caixa.uncheck())
	_resposta(page, "abrir_plano", lambda: page.click("#atv-dlg [data-acao=fechar]"))
	page.wait_for_function(
		"() => document.querySelectorAll('#seg-escotistas .seg-pessoas > li').length === 2", timeout=10000
	)
	checa("escotistas depois do ajuste", page.locator("#seg-escotistas .seg-pessoas > li").count(), 2)
	checa(
		"telefone do escotista liga",
		page.locator("#seg-escotistas a.seg-ligar").first.get_attribute("href"),
		"tel:+5541900000001",
	)

	# Apoio adicional.
	page.click("[data-seg=incluir-contato][data-tabela=apoio]")
	page.fill("#seg-c-nome", "Sr. Exemplo")
	page.fill("#seg-c-telefone", "(41) 90000-0010")
	page.fill("#seg-c-funcao", "Caseiro do sítio")
	_resposta(page, "salvar_contato", lambda: page.click("[data-seg=salvar-contato]"))
	_esperar_dialogo_fechar(page)
	checa("apoio na tela", page.locator("#seg-apoio .seg-pessoas > li").count(), 1)
	checa("apoio no banco", [c.nome for c in _plano(ctx["acampamento"]).apoio], ["Sr. Exemplo"])

	# Transporte contratado: CNPJ inválido fica no campo, válido sai pontuado.
	t.secao("transporte")
	_resposta(page, "salvar_campos", lambda: page.locator("#seg-contratado").check(force=True))
	page.wait_for_selector("#seg-empresa_nome")
	page.fill("#seg-empresa_nome", "Viação Exemplo")
	page.fill("#seg-empresa_cnpj", "11.111.111/1111-11")
	page.locator("#seg-empresa_nome").focus()
	erro = page.locator('[data-erro-de="seg-empresa_cnpj"]')
	# As gravações vão em fila (nome, depois CNPJ): esperar o aviso, não a rede.
	try:
		erro.wait_for(state="visible", timeout=10000)
	except Exception:
		pass
	verdade("CNPJ inválido avisado", erro.is_visible() and "CNPJ" in erro.inner_text())
	checa("CNPJ inválido não gravou", _plano(ctx["acampamento"]).empresa_cnpj or "", "")
	t.foto("transporte-cnpj-invalido", "#seg-transporte")
	page.fill("#seg-empresa_cnpj", "11222333000181")
	page.fill("#seg-contato_nome", "Joana Exemplo")
	page.fill("#seg-contato_telefone", "(41) 3000-0200")
	_resposta(page, "salvar_campos", lambda: page.locator("#seg-empresa_nome").focus())
	page.wait_for_function(
		"() => document.querySelector('#seg-empresa_cnpj').value === '11.222.333/0001-81'", timeout=10000
	)
	verdade("erro some com CNPJ válido", not erro.is_visible())
	plano = _plano(ctx["acampamento"])
	checa(
		"transporte no banco",
		(plano.transporte_contratado, plano.empresa_nome, plano.empresa_cnpj),
		(1, "Viação Exemplo", "11.222.333/0001-81"),
	)

	# Visita técnica: fotos carregam e abrem o carrossel.
	t.secao("visita")
	checa("última parte sem Próxima", page.locator("#seg-conteudo .seg-proxima").count(), 0)
	fotos = page.locator("#seg-visita .seg-fotos img")
	checa("fotos da visita", fotos.count(), 3)
	fotos.first.scroll_into_view_if_needed()
	page.wait_for_function(
		"() => [...document.querySelectorAll('#seg-visita .seg-fotos img')].every((i) => i.complete && i.naturalWidth > 0)",
		timeout=10000,
	)
	t.foto("visita", "#seg-visita")
	page.locator("#seg-visita .seg-fotos a").first.click()
	page.wait_for_selector("dialog.gfv[open]", timeout=5000)
	verdade("carrossel abriu", page.locator("dialog.gfv[open]").count() == 1)
	page.keyboard.press("Escape")
	page.wait_for_selector("dialog.gfv[open]", state="detached", timeout=5000)

	# Sem rolagem lateral no celular.
	verdade(
		"sem estouro horizontal",
		page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
	)
	t.secao("resumo")
	t.foto("plano-preenchido", "main")

	# PDF pelo mesmo link do botão.
	href = page.locator("#seg-resumo a.seg-pdf").get_attribute("href")
	r = page.request.get(f"{BASE}{href}")
	checa("PDF: status", r.status, 200)
	checa("PDF: tipo", (r.headers.get("content-type") or "").split(";")[0], "application/pdf")
	corpo = r.body()
	verdade("PDF: assinatura", corpo[:4] == b"%PDF")
	import fitz

	with fitz.open(stream=corpo, filetype="pdf") as doc:
		verdade(f"PDF: até 3 páginas ({doc.page_count})", 1 <= doc.page_count <= 3)
		texto = "".join(pg.get_text() for pg in doc)
	for trecho in ("SAMU", "Hospital São Exemplo", "Viação Exemplo", "11.222.333/0001-81", "Sr. Exemplo"):
		verdade(f"PDF traz {trecho!r}", trecho in texto)
	verdade("PDF sem o risco recolhido", "Atividades em altura" not in texto)
	verdade("PDF sem quem não acompanha", "Sara Exemplo" not in texto.split("Riscos")[0])


def falha_na_busca(t, ctx):
	"""A busca que falha avisa no bloco, sem texto de exceção, e oferece tentar de novo."""
	print("\n[busca no Google que falha — 390 px]")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=seguranca&secao=servicos")
	t.esperar_plano()
	botao = page.locator("#seg-servicos [data-seg=buscar]")
	if not botao.count():
		print("  (Google Maps desligado no site: sem botão de buscar, cenário pulado)")
		return
	antes = page.locator("#seg-servicos .seg-lista > li").count()
	estado = {"resposta": "500"}

	def responder(rota):
		page.wait_for_timeout(600)  # dá tempo de ver o "Buscando…"
		if estado["resposta"] == "500":
			rota.fulfill(
				status=500,
				content_type="application/json",
				body='{"exc_type": "AttributeError", "exception": "AttributeError: \'list\' object has no attribute \'get\'"}',
			)
		else:
			rota.fulfill(
				status=200,
				content_type="application/json",
				body='{"message": {"ok": false, "erro": "A chave do Google Maps não tem acesso a este serviço. Avise quem administra o Gris."}}',
			)

	page.route("**/gris.api.atividades.seguranca.buscar_servicos", responder)
	botao.first.click()
	ocupado = page.locator("#seg-servicos .seg-girando")
	verdade("botão mostra que está buscando", ocupado.count() == 1 and "Buscando" in ocupado.inner_text())
	falha = page.locator("#seg-busca-falha")
	falha.wait_for(timeout=10000)
	texto = falha.inner_text()
	verdade("falha avisada no bloco", "Não foi possível buscar os serviços" in texto)
	verdade("sem texto de exceção", "AttributeError" not in texto and "has no attribute" not in texto)
	checa(
		"foco no aviso",
		page.evaluate("() => document.activeElement && document.activeElement.id"),
		"seg-busca-falha",
	)
	checa("lista anterior continua", page.locator("#seg-servicos .seg-lista > li").count(), antes)
	t.foto("busca-falhou", "#seg-servicos")

	estado["resposta"] = "recusada"
	falha.locator("[data-seg=buscar]").click()
	page.wait_for_function(
		"() => (document.querySelector('#seg-busca-falha') || {}).textContent?.includes('não tem acesso')",
		timeout=10000,
	)
	verdade(
		"motivo do servidor aparece",
		"Avise quem administra o Gris" in page.locator("#seg-busca-falha").inner_text(),
	)
	page.unroute("**/gris.api.atividades.seguranca.buscar_servicos")


def falha_ao_abrir(t, ctx):
	"""A aba que não abre explica e deixa tentar de novo (a segunda tentativa abre)."""
	print("\n[aba que não abre — 390 px]")
	page = t.page
	vezes = {"n": 0}

	def responder(rota):
		vezes["n"] += 1
		if vezes["n"] == 1:
			rota.fulfill(status=500, content_type="application/json", body='{"exc_type": "OperationalError"}')
		else:
			rota.continue_()

	page.route("**/gris.api.atividades.seguranca.abrir_plano", responder)
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=seguranca")
	carga = page.locator("#atv-seguranca .seg-falha-carga")
	carga.wait_for(timeout=10000)
	verdade("título da falha", "Não foi possível abrir o plano de segurança" in carga.inner_text())
	t.foto("aba-falhou", "#atv-seguranca")
	carga.locator("[data-seg=recarregar]").click()
	t.esperar_plano()
	verdade("segunda tentativa abre", page.locator("#seg-nav .seg-nav__item").count() == 7)
	page.unroute("**/gris.api.atividades.seguranca.abrir_plano")


def visualizador(t, ctx):
	print("\n[visualizador — 390 px]")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=seguranca")
	t.esperar_plano()
	verdade("sem contagem de partes prontas", "partes prontas" not in page.locator("#seg-nav").inner_text())
	checa(
		"menu sem pendências",
		page.locator("#seg-nav .seg-nav__item[data-estado=pendente]").count(),
		0,
	)
	verdade("Resumo com o PDF", page.locator("#seg-resumo a.seg-pdf").is_visible())
	checa("botão do PDF", page.locator("#seg-resumo a.seg-pdf").inner_text().strip(), "Baixar PDF")
	t.foto("visualizador", "main")
	# Nenhuma parte oferece edição a quem só consulta.
	for secao in ("resumo", "servicos", "riscos", "checklist", "pessoas", "transporte", "visita"):
		t.secao(secao)
		for seletor in (
			"[data-seg=conferir]",
			"[data-seg=editar-risco]",
			"[data-seg=responder]",
			"[data-seg=ajustar-escotistas]",
			"[data-seg=incluir-contato]",
			"#seg-contratado",
			"[data-campo]",
			"[data-seg=ir]",
		):
			checa(f"{secao}: sem {seletor}", page.locator(f"#atv-seguranca {seletor}").count(), 0)
	t.secao("servicos")
	verdade("serviços com Ligar", page.locator("#seg-servicos a.seg-ligar").count() >= 6)
	t.secao("pessoas")
	checa("escotistas sem telefone", page.locator("#seg-escotistas a[href^='tel:']").count(), 0)
	checa("apoio sem telefone", page.locator("#seg-apoio a[href^='tel:']").count(), 0)
	verdade(
		"aviso de telefones pessoais",
		"Telefones pessoais ficam com a coordenação" in page.locator("#seg-escotistas").inner_text(),
	)


def adultos(t, ctx):
	print("\n[atividade para adultos]")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['adultos']}?aba=seguranca")
	t.esperar_plano()
	t.secao("pessoas")
	checa(
		"título do bloco de pessoas",
		page.locator("#seg-titulo-escotistas").inner_text().strip(),
		"Adultos na atividade",
	)
	t.foto("adultos-pessoas", "#seg-escotistas")
	t.secao("riscos")
	checa("riscos que valem", page.locator("#seg-riscos .seg-lista > li").count(), 11)
	checa(
		"riscos de jovens recolhidos",
		page.locator("#seg-riscos [data-seg=ver-fora]").inner_text().strip(),
		"4 riscos não se aplicam a esta atividade",
	)
	page.click("#seg-riscos [data-seg=ver-fora]")
	fora = page.locator("#seg-riscos-fora").inner_text()
	verdade("perda de jovens recolhida", "perda de jovens" in fora)
	t.foto("adultos-riscos", "#seg-riscos")
	t.secao("checklist")
	checa("itens do checklist", page.locator("#seg-checklist .seg-checklist > li").count(), 12)
	verdade("sem Pais informados", "Pais informados" not in page.locator("#seg-checklist").inner_text())


def abertura(t, ctx):
	print("\n[abertura geral — escotistas à mão]")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['abertura']}?aba=seguranca&secao=pessoas")
	t.esperar_plano()
	page.click("[data-seg=incluir-contato][data-tabela=escotistas]")
	page.click("[data-seg=salvar-contato]")
	verdade("nome obrigatório", page.locator('[data-erro-de="seg-c-nome"]').is_visible())
	page.fill("#seg-c-nome", "Paulo Exemplo")
	page.fill("#seg-c-telefone", "(41) 90000-0020")
	page.fill("#seg-c-funcao", "Chefe do dia")
	_resposta(page, "salvar_contato", lambda: page.click("[data-seg=salvar-contato]"))
	_esperar_dialogo_fechar(page)
	checa("escotista informado", page.locator("#seg-escotistas .seg-pessoas > li").count(), 1)
	checa("no banco", [c.nome for c in _plano(ctx["abertura"]).escotistas], ["Paulo Exemplo"])
	t.foto("abertura-escotistas", "#seg-escotistas")


def _navegador(pw):
	return pw.chromium.launch(
		executable_path=CHROME, args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"]
	)


def cenarios(ctx, prints):
	from playwright.sync_api import sync_playwright

	sids = {
		"coord": sid_de(ctx["coord_user"]),
		"visu": sid_de(ctx["visu_user"]),
		"admin": sid_de("Administrator"),
	}
	with sync_playwright() as pw:
		browser = _navegador(pw)
		roteiro = (
			("coord", CELULAR, coordenadora),
			("coord", DESKTOP, riscos_no_computador),
			("coord", CELULAR, falha_na_busca),
			("coord", CELULAR, falha_ao_abrir),
			("visu", CELULAR, visualizador),
			("admin", CELULAR, adultos),
			("admin", CELULAR, abertura),
		)
		for quem, viewport, cenario in roteiro:
			t = Tela(browser, sids[quem], viewport, prints)
			try:
				cenario(t, ctx)
			except Exception as erro:
				falhas.append(f"{cenario.__name__}: {erro!r}")
				if prints:
					t.page.screenshot(path=str(prints / f"falha-{cenario.__name__}.png"), full_page=True)
			finally:
				t.fechar()
		if prints:
			# Desktop: só para as evidências, com o plano já preenchido.
			for quem, rota in (("coord", ctx["acampamento"]), ("visu", ctx["acampamento"])):
				t = Tela(browser, sids[quem], DESKTOP, prints)
				t.abrir(f"/calendario/atividades/{rota}?aba=seguranca")
				t.esperar_plano()
				t.page.evaluate(
					"""() => new Promise((ok) => {
						const imgs = [...document.querySelectorAll('#seg-visita img')];
						imgs.forEach((i) => (i.loading = 'eager'));
						Promise.all(imgs.map((i) => (i.complete ? 1 : new Promise((f) => (i.onload = i.onerror = f))))).then(ok);
					})"""
				)
				t.foto("plano" if quem == "coord" else "visualizador", "main")
				t.fechar()
		browser.close()


def pdf_de_exemplo(ctx, destino):
	"""PDF das evidências: o plano preenchido pelo navegador, com nome e logo de exemplo."""
	import base64

	import fitz
	import frappe

	from gris.api.atividades import seguranca

	_banco()
	frappe.set_user("Administrator")
	logo = pathlib.Path(
		frappe.get_app_path("gris", "public", "images", "icons", "logo_gris.png")
	).read_bytes()
	original = seguranca.contexto_do_pdf

	def ficticio(atividade):
		c = original(atividade)
		c["uel"] = "Grupo Escoteiro Exemplo — 000/PR"
		c["logo"] = "data:image/png;base64," + base64.b64encode(logo).decode()
		return c

	with patch.object(seguranca, "contexto_do_pdf", ficticio):
		conteudo = seguranca.gerar_pdf(ctx["acampamento"])
	destino.write_bytes(conteudo)
	with fitz.open(stream=conteudo, filetype="pdf") as doc:
		verdade(f"PDF de exemplo: até 3 páginas ({doc.page_count})", doc.page_count <= 3)
		for n, pagina in enumerate(doc):
			pagina.get_pixmap(dpi=110).save(str(destino.with_name(f"{destino.stem}-p{n + 1}.png")))
	print(f"  PDF: {destino}")


def previa(ctx, pasta):
	"""Só prints da aba, para conferir o desenho (sem cenários)."""
	from playwright.sync_api import sync_playwright

	sids = {"coord": sid_de(ctx["coord_user"]), "visu": sid_de(ctx["visu_user"])}
	with sync_playwright() as pw:
		browser = _navegador(pw)
		for quem, viewport in (("coord", CELULAR), ("coord", DESKTOP), ("visu", DESKTOP)):
			t = Tela(browser, sids[quem], viewport, pasta)
			t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=seguranca")
			t.esperar_plano()
			t.foto(f"previa-{quem}", "main")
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
		carregar_proibidos()
		ctx = semear()
		if "--previa" in sys.argv:
			previa(ctx, prints)
		else:
			cenarios(ctx, prints)
			if pdf:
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
