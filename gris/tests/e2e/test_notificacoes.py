"""Validação ponta a ponta da central de notificações (sino, painel, página e rota de abertura).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_notificacoes.py \
        [--prints DIR] [--so cenario1,cenario2]

Cobre, em 1280 e 390 px, tema claro e escuro (spec RF-01 a RF-05, CA-S1, CA-D1 a CA-D6):
  - sino sem notificação, com 3 e com "9+"; `aria-label` com a contagem;
  - painel: carregando, vazio (mascote), erro com "Tentar de novo", com 10 itens; Esc fecha e o
    foco volta ao sino; clique fora fecha; "Marcar todas como lidas" zera o contador;
  - celular: folha de baixo para cima, botão fechar, toque no fundo fecha, alvos de 44 px;
  - item do painel leva ao link pela rota /notificacoes/abrir e marca como lida;
  - página: abas Todas/Não lidas, filtro de assunto, grupos por dia, selos do WhatsApp,
    "Ver mensagem do WhatsApp", "Carregar mais", "Marcar como lida", vazio de "Não lidas",
    destaque vindo de ?n=;
  - contador vivo: notificação nova criada com a página aberta aparece no próximo ciclo;
  - isolamento: a notificação de outra pessoa dá 404 na rota de abertura;
  - em toda tela: sem rolagem horizontal em 390 px.

Nada vai para o WhatsApp, o push ou o e-mail: as notificações e as linhas do Log de Mensagem
são gravadas direto no banco, com textos fictícios, e apagadas no fim. Os dados reais que o
portal mostra (nome do grupo na barra lateral) são trocados por "Exemplo" antes de cada print.
"""

import argparse
import pathlib
import sys
from datetime import timedelta

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-central.teste.gris"
PESSOA = f"pessoa@{DOMINIO}"
OUTRA = f"outra@{DOMINIO}"
NOME_PESSOA = "Pessoa Exemplo"

CELULAR = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}

falhas = []
anotacoes = []
trocas = {}


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def verdade(rotulo, valor):
	checa(rotulo, bool(valor), True)


# ─── Banco ────────────────────────────────────────────────────────────────────


def conectar():
	import os

	import frappe

	os.chdir("/workspace/frappe-bench/sites")
	frappe.init(site=SITE, sites_path=".")
	frappe.connect()
	frappe.set_user("Administrator")
	return frappe


def _banco():
	"""O navegador gravou em outra transação: sem rollback, a leitura vem do snapshot velho."""
	import frappe

	frappe.db.rollback()
	return frappe


def gravar():
	"""Grava o que o roteiro criou (sem o rollback de `_banco`, que jogaria isso fora)."""
	import frappe

	frappe.db.commit()


def sid_de(usuario):
	"""Sessão criada em processo: não depende da senha de ninguém."""
	import frappe
	import frappe.app
	from frappe.sessions import Session, generate_csrf_token
	from werkzeug.test import EnvironBuilder

	frappe.local.request = frappe.app.Request(EnvironBuilder(path="/", headers={"Host": SITE}).get_environ())
	sessao = Session(user=usuario, resume=False, full_name=usuario, user_type="Website User")
	frappe.local.session_obj = sessao
	generate_csrf_token()
	frappe.db.commit()
	frappe.local.request = None
	frappe.set_user("Administrator")
	return sessao.sid


def preparar_anonimizacao():
	import frappe

	trocas.clear()
	uel = (
		frappe.db.get_singles_dict("Definicao da UEL")
		if frappe.db.exists("DocType", "Definicao da UEL")
		else {}
	)
	for campo in ("nome", "nome_uel", "nome_do_grupo", "numeral"):
		valor = (uel.get(campo) or "").strip()
		if valor:
			trocas[valor] = "Grupo Escoteiro Exemplo" if campo != "numeral" else "000/PR"


def limpar():
	import frappe

	usuarios = [PESSOA, OUTRA]
	logs = frappe.get_all("Notificacao", filters={"usuario": ["in", usuarios]}, pluck="log_whatsapp")
	frappe.db.delete("Notificacao", {"usuario": ["in", usuarios]})
	logs = [log for log in logs if log]
	if logs:
		frappe.db.delete("Log de Mensagem", {"name": ["in", logs]})
	for usuario in usuarios:
		if frappe.db.exists("User", usuario):
			frappe.db.delete("Sessions", {"user": usuario})
			frappe.delete_doc("User", usuario, ignore_permissions=True, force=True)
	frappe.db.commit()


def criar_usuarios():
	import frappe

	for email, nome in ((PESSOA, NOME_PESSOA), (OUTRA, "Outra Exemplo")):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": nome,
				"user_type": "Website User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	frappe.db.commit()


# (tipo, título, resumo, link, rótulo, horas atrás, lida, whatsapp: (status, entrega) | None)
ROTEIRO = [
	(
		"contribuicao.cobranca",
		"Contribuição de dezembro",
		"O link para pagar a contribuição mensal de dezembro já está disponível.",
		"/inicio",
		"Pagar",
		2,
		False,
		("Enviada", "Lida"),
	),
	(
		"registro.vencimento",
		"Registro vence em 7 dias",
		"O registro escoteiro de Jovem Exemplo vence em 29/12. A renovação é feita no Paxtu.",
		"/inicio",
		"Ver situação",
		5,
		False,
		("Enviada", "Entregue"),
	),
	(
		"acessos.pedido_atualizado",
		"Pedido de acesso concedido",
		"Seu acesso à pasta do Financeiro no Drive foi liberado.",
		"/inicio",
		"Meus acessos",
		7,
		False,
		None,
	),
	(
		"atividade.pagamento",
		"Pagamento do Acampamento de Verão",
		"As inscrições estão abertas até 10/01. O link leva para o pagamento no Gris.",
		"/inicio",
		"Pagar",
		26,
		True,
		("Enviada", "Entregue"),
	),
	(
		"calendario.alteracao",
		"Calendário mudou",
		"A reunião de 27/12 passou das 14h para as 15h.",
		"/inicio",
		"Ver calendário",
		28,
		True,
		("Na fila", None),
	),
	(
		"sugestoes.concluida",
		"Sua sugestão foi concluída",
		"A melhoria que você pediu na lista de tarefas já está no ar.",
		None,
		None,
		80,
		True,
		None,
	),
	(
		"festas.convite",
		"Seus convites da Festa Junina",
		"Os convites chegaram. Mostre o QR na portaria.",
		"/inicio",
		"Ver convites",
		100,
		True,
		("Falhou", None),
	),
	(
		"projetos.aprovado",
		"Projeto aprovado",
		"O projeto Horta Comunitária foi aprovado pela diretoria.",
		"/inicio",
		"Ver projeto",
		200,
		True,
		None,
	),
	(
		"recepcao.lembrete_visita",
		"Lembrete da visita",
		"Sábado, às 14h, na sede. Traga roupa confortável.",
		None,
		None,
		300,
		True,
		("Enviada", "Lida"),
	),
	(
		"associados.lembrete_atualizacao",
		"Atualize a lista de associados",
		"Faz 30 dias desde a última importação do SIGUE.",
		"/inicio",
		"Importar",
		400,
		True,
		None,
	),
]


def criar_notificacao(
	usuario, tipo, titulo, resumo="", link=None, rotulo=None, horas=0, lida=False, whats=None
):
	import frappe
	from frappe.utils import now_datetime

	from gris.utils import notificacoes_tipos as tipos

	definicao = tipos.tipo(tipo)
	momento = now_datetime() - timedelta(hours=horas)
	log = None
	if whats:
		status, entrega = whats
		log = (
			frappe.get_doc(
				{
					"doctype": "Log de Mensagem",
					"status": status,
					"entrega": entrega,
					"enviada_em": momento,
					"assunto": "E2E central",
					"destinatario_numero": "5511900000000",
					"destino": "5511900000000",
					"tipo_envio": "Texto",
					"conteudo": f"*{titulo}*\n\nOlá, {NOME_PESSOA}!\n{resumo}\n\nQualquer dúvida, fale com o administrativo do grupo.",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	doc = frappe.get_doc(
		{
			"doctype": "Notificacao",
			"usuario": usuario,
			"tipo": tipo,
			"categoria": definicao.categoria,
			"criticidade": definicao.criticidade,
			"titulo": titulo,
			"resumo": resumo,
			"link": link,
			"rotulo_acao": rotulo if link else "",
			"log_whatsapp": log,
			"lida_em": momento + timedelta(minutes=5) if lida else None,
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Notificacao", doc.name, "creation", momento, update_modified=False)
	if log:
		frappe.db.set_value("Log de Mensagem", log, "notificacao", doc.name, update_modified=False)
	return doc.name


def semear(usuario, quantidade_extra=0, roteiro=ROTEIRO):
	import frappe

	nomes = [
		criar_notificacao(usuario, t, ti, r, li, ro, h, la, w) for (t, ti, r, li, ro, h, la, w) in roteiro
	]
	for i in range(quantidade_extra):
		nomes.append(
			criar_notificacao(
				usuario,
				"sistema.teste",
				f"Aviso antigo {i + 1}",
				"Notificação mais antiga, para testar o Carregar mais.",
				horas=500 + i * 24,
				lida=True,
			)
		)
	frappe.db.commit()
	return nomes


def zerar(usuario):
	import frappe

	logs = frappe.get_all("Notificacao", filters={"usuario": usuario}, pluck="log_whatsapp")
	frappe.db.delete("Notificacao", {"usuario": usuario})
	logs = [log for log in logs if log]
	if logs:
		frappe.db.delete("Log de Mensagem", {"name": ["in", logs]})
	frappe.db.commit()


# ─── Navegador ────────────────────────────────────────────────────────────────


def anonimizar(page):
	page.evaluate(
		"""(trocas) => {
			document.querySelectorAll('.portal-brand__uel').forEach((e) => { e.textContent = 'Grupo Escoteiro Exemplo'; });
			document.querySelectorAll('.portal-brand__logo').forEach((e) => { e.src = '/assets/gris/images/icons/logo_gris.png'; });
			const andar = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
			const nos = [];
			while (andar.nextNode()) nos.push(andar.currentNode);
			for (const no of nos) {
				let t = no.nodeValue;
				for (const [real, falso] of Object.entries(trocas)) t = t.split(real).join(falso);
				if (t !== no.nodeValue) no.nodeValue = t;
			}
		}""",
		trocas,
	)


def sem_rolagem_lateral(page, rotulo):
	largura = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
	checa(f"{rotulo}: sem rolagem lateral", largura <= 0, True)


def alvos_pequenos(page, seletor):
	return page.evaluate(
		"""(sel) => Array.from(document.querySelectorAll(sel))
			.filter((e) => e.offsetParent !== null || e.getClientRects().length)
			.map((e) => { const r = e.getBoundingClientRect(); return [e.textContent.trim().slice(0, 30) || e.getAttribute('aria-label'), Math.round(r.width), Math.round(r.height)]; })
			.filter(([, w, h]) => w > 0 && (h < 44 || w < 44))""",
		seletor,
	)


class Roteiro:
	def __init__(self, browser, prints, so):
		self.browser = browser
		self.prints = prints
		self.so = so

	def contexto(self, usuario, viewport, escuro=False):
		ctx = self.browser.new_context(viewport=viewport, service_workers="block", locale="pt-BR")
		ctx.add_cookies([{"name": "sid", "value": sid_de(usuario), "domain": SITE, "path": "/"}])
		ctx.add_init_script(
			f"try {{ localStorage.setItem('gris-theme', '{'dark' if escuro else 'light'}'); }} catch (e) {{}}"
		)
		return ctx

	def foto(self, page, nome, **kw):
		if not self.prints:
			return
		anonimizar(page)
		page.wait_for_timeout(350)
		caminho = self.prints / f"{nome}.png"
		page.screenshot(path=str(caminho), **kw)
		anotacoes.append(caminho.name)

	def quer(self, nome):
		return not self.so or nome in self.so

	def abrir_painel(self, page):
		page.click("[data-notif-sino]")
		page.wait_for_selector("[data-notif-lista][aria-busy='false']")

	# ─── Cenários ───────────────────────────────────────────────────────────

	def sino_vazio(self):
		zerar(PESSOA)
		for escuro in (False, True):
			sufixo = "-escuro" if escuro else ""
			ctx = self.contexto(PESSOA, DESKTOP, escuro)
			page = ctx.new_page()
			page.goto(f"{BASE}/inicio")
			sino = page.locator("[data-notif-sino]")
			checa("sino sem contagem: aria-label", sino.get_attribute("aria-label"), "Notificações")
			checa(
				"sino sem contagem: contador escondido",
				page.locator("[data-notif-contador]").is_hidden(),
				True,
			)
			self.abrir_painel(page)
			verdade("vazio: mascote", page.locator("[data-notif-lista] .notif-aviso img").count())
			checa(
				"vazio: título",
				page.locator(".notif-aviso__titulo").inner_text(),
				"Nenhuma notificação por aqui",
			)
			checa("vazio: sem marcar todas", page.locator("[data-notif-marcar-todas]").is_hidden(), True)
			self.foto(page, f"01-painel-vazio{sufixo}")
			ctx.close()

	def painel_desktop(self):
		for escuro in (False, True):
			zerar(PESSOA)
			semear(PESSOA)
			sufixo = "-escuro" if escuro else ""
			ctx = self.contexto(PESSOA, DESKTOP, escuro)
			page = ctx.new_page()
			page.goto(f"{BASE}/inicio")
			sino = page.locator("[data-notif-sino]")
			checa("sino: aria-label", sino.get_attribute("aria-label"), "Notificações, 3 não lidas")
			checa("sino: contador", page.locator("[data-notif-contador]").inner_text(), "3")
			if not escuro:
				self.foto(page, "02-sino-3", clip={"x": 880, "y": 0, "width": 400, "height": 70})
			self.abrir_painel(page)
			checa("painel: itens", page.locator(".notif-item").count(), 10)
			checa("painel: não lidas", page.locator(".notif-item--nova").count(), 3)
			checa("painel: contagem", page.locator("[data-notif-contagem]").inner_text(), "3 não lidas")
			checa("painel: aria-expanded", sino.get_attribute("aria-expanded"), "true")
			primeiro = page.locator(".notif-item").first
			checa(
				"item: título",
				primeiro.locator(".notif-item__titulo").inner_text(),
				"Contribuição de dezembro",
			)
			checa("item: canais", primeiro.locator(".notif-item__meta span").nth(2).inner_text(), "WhatsApp")
			checa("item: ação", primeiro.locator(".notif-item__acao").inner_text(), "Pagar")
			checa("item: leitor de tela", primeiro.locator(".notif-sr").inner_text(), "Não lida")
			# O painel fica dentro da janela e abaixo do sino.
			page.wait_for_timeout(250)  # o painel abre com scale(0.98): mede depois da animação
			caixa = page.evaluate(
				"(() => { const p = document.querySelector('[data-notif-painel]').getBoundingClientRect();"
				" const s = document.querySelector('[data-notif-sino]').getBoundingClientRect();"
				" return [Math.round(p.width), p.top >= s.bottom, p.right <= innerWidth, p.bottom <= innerHeight]; })()"
			)
			checa("painel: 408 px, abaixo do sino e dentro da tela", caixa, [408, True, True, True])
			self.foto(page, f"03-painel-desktop{sufixo}")
			if not escuro:
				page.keyboard.press("Escape")
				checa("Esc fecha", page.locator("[data-notif-painel]").is_visible(), False)
				checa(
					"foco volta ao sino",
					page.evaluate("document.activeElement.matches('[data-notif-sino]')"),
					True,
				)
				checa("aria-expanded volta", sino.get_attribute("aria-expanded"), "false")
				self.abrir_painel(page)
				page.mouse.click(400, 500)
				checa("clique fora fecha", page.locator("[data-notif-painel]").is_visible(), False)
				# Tab a partir do painel percorre os itens.
				self.abrir_painel(page)
				page.keyboard.press("Tab")
				checa(
					"Tab: primeiro controle",
					page.evaluate("document.activeElement.textContent.trim()"),
					"Marcar todas como lidas",
				)
				page.keyboard.press("Tab")
				verdade(
					"Tab: depois o primeiro item",
					page.evaluate("document.activeElement.matches('.notif-item')"),
				)
				page.click("[data-notif-marcar-todas]")
				page.wait_for_function("document.querySelector('[data-notif-contador]').hidden")
				checa("marcar todas: sem não lidas no painel", page.locator(".notif-item--nova").count(), 0)
				checa(
					"marcar todas: banco",
					_banco().db.count("Notificacao", {"usuario": PESSOA, "lida_em": ["is", "not set"]}),
					0,
				)
				checa("marcar todas: aria-label", sino.get_attribute("aria-label"), "Notificações")
			sem_rolagem_lateral(page, "painel desktop")
			ctx.close()

	def nove_mais(self):
		zerar(PESSOA)
		roteiro = [(r[0], r[1], r[2], r[3], r[4], r[5], False, r[7]) for r in ROTEIRO]
		semear(PESSOA, roteiro=roteiro + roteiro[:2])
		ctx = self.contexto(PESSOA, DESKTOP)
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		checa("9+: contador", page.locator("[data-notif-contador]").inner_text(), "9+")
		checa(
			"9+: aria-label com o número real",
			page.locator("[data-notif-sino]").get_attribute("aria-label"),
			"Notificações, 12 não lidas",
		)
		self.foto(page, "04-sino-9-mais", clip={"x": 880, "y": 0, "width": 400, "height": 70})
		ctx.close()

	def carregando_e_erro(self):
		zerar(PESSOA)
		semear(PESSOA)
		ctx = self.contexto(PESSOA, DESKTOP)
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		segurar = {"ativo": True}

		def lento(rota):
			if segurar["ativo"]:
				page.wait_for_timeout(1500)
			rota.continue_()

		page.route("**/api/method/gris.api.notificacoes.central.listar*", lento)
		page.click("[data-notif-sino]")
		page.wait_for_selector(".notif-esqueleto")
		checa("carregando: esqueleto", page.locator(".notif-esqueleto").count(), 4)
		checa("carregando: aria-busy", page.locator("[data-notif-lista]").get_attribute("aria-busy"), "true")
		self.foto(page, "05-painel-carregando")
		page.wait_for_selector("[data-notif-lista][aria-busy='false']")
		page.keyboard.press("Escape")
		page.unroute("**/api/method/gris.api.notificacoes.central.listar*")

		page.route(
			"**/api/method/gris.api.notificacoes.central.listar*",
			lambda rota: rota.fulfill(
				status=500, body='{"exc_type": "Exception"}', content_type="application/json"
			),
		)
		self.abrir_painel(page)
		checa(
			"erro: mensagem",
			page.locator(".notif-aviso__titulo").inner_text(),
			"Não foi possível carregar as notificações.",
		)
		self.foto(page, "06-painel-erro")
		page.unroute("**/api/method/gris.api.notificacoes.central.listar*")
		page.click("text=Tentar de novo")
		page.wait_for_selector(".notif-item")
		checa("erro: tentar de novo carrega", page.locator(".notif-item").count(), 10)
		ctx.close()

	def abrir_item(self):
		zerar(PESSOA)
		nomes = semear(PESSOA)
		ctx = self.contexto(PESSOA, DESKTOP)
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		self.abrir_painel(page)
		with page.expect_navigation():
			page.locator(".notif-item").first.click()
		checa("abrir: destino", page.url, f"{BASE}/inicio")
		verdade("abrir: marcada como lida", _banco().db.get_value("Notificacao", nomes[0], "lida_em"))
		checa("abrir: contador caiu", page.locator("[data-notif-contador]").inner_text(), "2")
		# Sem link: volta para a central com o item em destaque.
		sem_link = nomes[5]
		page.goto(f"{BASE}/notificacoes/abrir/{sem_link}")
		checa("abrir sem link: central", page.url, f"{BASE}/notificacoes?n={sem_link}")
		verdade("abrir sem link: destaque", page.locator(f"#notif-{sem_link}.notif-cartao--destaque").count())
		# De outra pessoa: 404, e continua não lida.
		da_outra = criar_notificacao(OUTRA, "sistema.teste", "Da outra pessoa", link="/inicio", rotulo="Ver")
		gravar()
		verdade("isolamento: a da outra existe", _banco().db.exists("Notificacao", da_outra))
		resposta = page.goto(f"{BASE}/notificacoes/abrir/{da_outra}")
		checa("isolamento: 404", resposta.status, 404)
		checa("isolamento: segue não lida", _banco().db.get_value("Notificacao", da_outra, "lida_em"), None)
		ctx.close()

	def pagina(self):
		zerar(PESSOA)
		semear(PESSOA, quantidade_extra=15)
		for viewport, nome in ((DESKTOP, "desktop"), (CELULAR, "celular")):
			for escuro in (False, True):
				sufixo = "-escuro" if escuro else ""
				ctx = self.contexto(PESSOA, viewport, escuro)
				page = ctx.new_page()
				page.goto(f"{BASE}/notificacoes")
				checa(f"página {nome}: 20 na primeira página", page.locator(".notif-cartao").count(), 20)
				grupos = page.locator(".notif-pg__grupo-titulo").all_inner_texts()
				checa(
					f"página {nome}: grupos",
					[g.upper() for g in grupos],
					["HOJE", "ONTEM", "ESTA SEMANA", "ANTERIORES"],
				)
				checa(
					f"página {nome}: número da aba", page.locator("[data-notif-pg-numero]").inner_text(), "3"
				)
				selos = page.locator(".notif-selo").all_inner_texts()
				for esperado in (
					"WhatsApp · lida",
					"WhatsApp · entregue",
					"WhatsApp · na fila",
					"WhatsApp · não enviada",
				):
					verdade(f"página {nome}: selo {esperado}", esperado in selos)
				sem_rolagem_lateral(page, f"página {nome}")
				self.foto(page, f"07-pagina-{nome}{sufixo}", full_page=True)
				if escuro:
					ctx.close()
					continue
				# Ver a mensagem do WhatsApp marca como lida e mostra o texto.
				cartao = page.locator(".notif-cartao").first
				cartao.locator(".notif-cartao__ver-whats").click()
				page.wait_for_function(
					"document.querySelector('.notif-cartao__whats') && document.querySelector('.notif-cartao__whats').dataset.carregada"
				)
				verdade(
					f"whats {nome}: texto",
					"Olá, Pessoa Exemplo!" in cartao.locator(".notif-cartao__whats").inner_text(),
				)
				checa(
					f"whats {nome}: aria-expanded",
					cartao.locator(".notif-cartao__ver-whats").get_attribute("aria-expanded"),
					"true",
				)
				page.wait_for_function(
					"!document.querySelector('.notif-cartao').classList.contains('notif-cartao--nova')"
				)
				checa(f"whats {nome}: contador", page.locator("[data-notif-pg-numero]").inner_text(), "2")
				self.foto(page, f"08-pagina-whatsapp-{nome}")
				if nome == "celular":
					pequenos = alvos_pequenos(
						page,
						".notif-pg__aba, .notif-cartao__acao, .notif-cartao__ver-whats, [data-notif-pg-mais], [data-notif-sino]",
					)
					checa("celular: alvos de pelo menos 44 px", pequenos, [])
				# Carregar mais.
				page.click("[data-notif-pg-mais]")
				page.wait_for_function("document.querySelectorAll('.notif-cartao').length === 25")
				checa(
					f"carregar mais {nome}: some no fim",
					page.locator("[data-notif-pg-mais]").is_hidden(),
					True,
				)
				checa(
					f"carregar mais {nome}: sem grupo repetido",
					len(page.locator(".notif-pg__grupo-titulo").all_inner_texts()),
					4,
				)
				# Aba Não lidas.
				page.click("[data-notif-pg-aba='nao_lidas']")
				page.wait_for_selector("[data-notif-pg-lista][aria-busy='false']")
				checa(f"não lidas {nome}: itens", page.locator(".notif-cartao").count(), 2)
				self.foto(page, f"09-pagina-nao-lidas-{nome}")
				# "Marcar como lida" no item sem ação some da aba.
				# Filtro de assunto.
				page.click("[data-notif-pg-aba='todas']")
				page.wait_for_selector("[data-notif-pg-lista][aria-busy='false']")
				page.select_option("[data-notif-pg-categoria]", "Financeiro")
				page.wait_for_selector("[data-notif-pg-lista][aria-busy='false']")
				checa(
					f"assunto {nome}",
					page.locator(".notif-cartao__titulo").all_inner_texts(),
					["Contribuição de dezembro"],
				)
				page.select_option("[data-notif-pg-categoria]", "")
				page.wait_for_selector("[data-notif-pg-lista][aria-busy='false']")
				# Marcar todas e vazio de "Não lidas".
				page.click("[data-notif-pg-marcar]")
				page.wait_for_function("document.querySelector('[data-notif-pg-marcar]').hidden")
				page.click("[data-notif-pg-aba='nao_lidas']")
				page.wait_for_selector("[data-notif-pg-lista][aria-busy='false']")
				checa(f"em dia {nome}", page.locator(".notif-pg__vazio h2").inner_text(), "Você está em dia")
				checa(f"em dia {nome}: sino", page.locator("[data-notif-contador]").is_hidden(), True)
				self.foto(page, f"10-pagina-em-dia-{nome}")
				ctx.close()
				zerar(PESSOA)
				semear(PESSOA, quantidade_extra=15)

	def marcar_como_lida_sem_acao(self):
		zerar(PESSOA)
		nome = criar_notificacao(PESSOA, "sistema.teste", "Aviso sem ação", "Só para você saber.")
		gravar()
		ctx = self.contexto(PESSOA, DESKTOP)
		page = ctx.new_page()
		page.goto(f"{BASE}/notificacoes")
		page.click("[data-notif-pg-aba='nao_lidas']")
		page.wait_for_selector("[data-notif-pg-lista][aria-busy='false']")
		page.click("[data-notif-pg-lida]")
		page.wait_for_selector(".notif-pg__vazio")
		verdade("marcar como lida: banco", _banco().db.get_value("Notificacao", nome, "lida_em"))
		ctx.close()

	def painel_celular(self):
		zerar(PESSOA)
		semear(PESSOA)
		for escuro in (False, True):
			sufixo = "-escuro" if escuro else ""
			ctx = self.contexto(PESSOA, CELULAR, escuro)
			page = ctx.new_page()
			page.goto(f"{BASE}/inicio")
			sem_rolagem_lateral(page, "topbar celular")
			self.foto(page, f"11-inicio-celular{sufixo}")
			self.abrir_painel(page)
			modal = page.evaluate("document.querySelector('[data-notif-painel]').matches(':modal')")
			checa("celular: folha modal", modal, True)
			caixa = page.evaluate(
				"(() => { const r = document.querySelector('.notif-painel__topo').getBoundingClientRect();"
				" return [Math.round(r.left), Math.round(r.width)]; })()"
			)
			checa("celular: folha na largura toda", caixa, [0, 390])
			pequenos = alvos_pequenos(
				page, "[data-notif-fechar], [data-notif-marcar-todas], .notif-painel__ver-todas"
			)
			checa("celular: alvos da folha ≥ 44 px", pequenos, [])
			self.foto(page, f"12-folha-celular{sufixo}")
			if not escuro:
				page.click("[data-notif-fechar]")
				checa("celular: fechar", page.locator("[data-notif-painel]").is_visible(), False)
				self.abrir_painel(page)
				page.mouse.click(200, 20)  # fundo escurecido acima da folha
				checa(
					"celular: toque no fundo fecha", page.locator("[data-notif-painel]").is_visible(), False
				)
			ctx.close()

	def contador_vivo(self):
		zerar(PESSOA)
		ctx = self.contexto(PESSOA, DESKTOP)
		page = ctx.new_page()
		page.clock.install()
		page.goto(f"{BASE}/inicio")
		checa("vivo: começa sem contador", page.locator("[data-notif-contador]").is_hidden(), True)
		criar_notificacao(
			PESSOA, "calendario.alteracao", "Calendário mudou", "Reunião às 15h.", "/inicio", "Ver"
		)
		gravar()
		page.clock.run_for(61000)
		# O relógio falso também congela o rAF das esperas do Playwright: volta ao tempo real.
		page.clock.resume()
		page.wait_for_function("!document.querySelector('[data-notif-contador]').hidden")
		checa(
			"vivo: contador aparece no ciclo de 60 s", page.locator("[data-notif-contador]").inner_text(), "1"
		)
		criar_notificacao(PESSOA, "sugestoes.concluida", "Sugestão concluída", "Já está no ar.")
		gravar()
		# Voltar para a aba (visibilitychange) atualiza na hora, sem esperar o ciclo.
		page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
		page.wait_for_function("document.querySelector('[data-notif-contador]').textContent === '2'")
		checa(
			"vivo: aria-label atualizado",
			page.locator("[data-notif-sino]").get_attribute("aria-label"),
			"Notificações, 2 não lidas",
		)
		ctx.close()

	def pagina_vazia_larga(self):
		# Em monitor largo, o vazio fica no centro da área de conteúdo, não no centro da coluna
		# de leitura de 54rem encostada à esquerda.
		zerar(PESSOA)
		ctx = self.contexto(PESSOA, {"width": 1920, "height": 1000})
		page = ctx.new_page()
		page.goto(f"{BASE}/notificacoes")
		page.wait_for_selector(".notif-pg__vazio")
		medidas = page.evaluate(
			"""() => {
				const area = document.querySelector("[data-notif-pg]").getBoundingClientRect();
				const titulo = document.querySelector(".notif-pg__vazio h2").getBoundingClientRect();
				const barra = document.querySelector(".notif-pg__barra").getBoundingClientRect();
				return {
					desvio: Math.round(Math.abs((titulo.left + titulo.right) / 2 - (area.left + area.right) / 2)),
					area: Math.round(area.width),
					barra: Math.round(barra.width),
				};
			}"""
		)
		verdade("vazio largo: área maior que a coluna de leitura", medidas["area"] > 900)
		verdade("vazio largo: centralizado na área (desvio ≤ 2 px)", medidas["desvio"] <= 2)
		verdade("vazio largo: barra continua na coluna de leitura", medidas["barra"] <= 864)
		self.foto(page, "13-pagina-vazia-larga")
		ctx.close()

	def rodar(self):
		for nome in (
			"sino_vazio",
			"pagina_vazia_larga",
			"painel_desktop",
			"nove_mais",
			"carregando_e_erro",
			"abrir_item",
			"pagina",
			"marcar_como_lida_sem_acao",
			"painel_celular",
			"contador_vivo",
		):
			if self.quer(nome):
				print(f"\n== {nome}")
				try:
					getattr(self, nome)()
				except Exception as erro:  # segue para os outros cenários e falha no fim
					falhas.append(f"{nome}: {type(erro).__name__}: {erro}")
					print(f"  ERRO: {erro}")


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("--prints", type=pathlib.Path)
	parser.add_argument("--so", default="")
	args = parser.parse_args()
	if args.prints:
		# conectar() muda o diretório para sites/: caminho relativo vira absoluto antes.
		args.prints = args.prints.resolve()
		args.prints.mkdir(parents=True, exist_ok=True)
	so = {s.strip() for s in args.so.split(",") if s.strip()}

	from playwright.sync_api import sync_playwright

	conectar()
	limpar()
	criar_usuarios()
	preparar_anonimizacao()
	try:
		with sync_playwright() as p:
			browser = p.chromium.launch(
				executable_path=CHROME,
				args=["--no-sandbox", "--host-resolver-rules=MAP dev.gris 127.0.0.1"],
			)
			Roteiro(browser, args.prints, so).rodar()
			browser.close()
	finally:
		_banco()
		limpar()

	print()
	if anotacoes:
		print(f"{len(anotacoes)} prints em {args.prints}")
	if falhas:
		print(f"{len(falhas)} FALHA(S):")
		for f in falhas:
			print("  -", f)
		sys.exit(1)
	print("Tudo certo.")


if __name__ == "__main__":
	main()
