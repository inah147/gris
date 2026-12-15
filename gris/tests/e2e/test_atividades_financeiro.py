"""Validação ponta a ponta do financeiro das atividades (fase 8 das atividades do calendário).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_atividades_financeiro.py \
        [--prints DIR]

Duas atividades fictícias da mesma seção, cobradas pelo Gris:
  - "Acampamento de Verão Exemplo", recebendo, R$ 450 arrecadados;
  - "Jornada Exemplo", encerrada, R$ 300 arrecadados.

Cobre, com um usuário Gestor Financeiro e outro só Visualizador Financeiro:
  - /financeiro/atividades (endereço da mensagem de encerramento): cartões, abas com contagem,
    a atividade em cada aba e o link para a página da atividade com a volta pelo financeiro;
  - página da atividade aberta pela lista: navegação "Pagamentos de atividades", bloco de
    fechamento e repasses na aba Pagamentos;
  - "Registrar repasse" com destino no combobox: a saída e a chegada únicas de valor igual
    entram marcadas ("Sugerida"); registrar marca as duas transações, sem criar nenhuma;
  - só a saída: o repasse fica "Aguardando chegada" e o "Finalizar" recusa;
  - "Vincular chegada" com R$ 0,50 a menos: pede a confirmação da diferença;
  - "Finalizar" com saldo: justificativa e "Conferi"; a atividade vai para Finalizadas;
  - Visualizador: vê tudo, sem botões, e o servidor recusa o registro (403);
  - repasse acima do saldo (aporte): aviso e confirmação no diálogo, e o excedente em violeta no
    fechamento e na lista;
  - "Desfazer" devolve as transações ao estado anterior;
  - contagem do Extrato Geral: o navegador não cria transação nenhuma.

Nada sai de verdade:
  - InfinitePay: nenhum link é emitido (os pagamentos são gravados direto no banco), o `handle`
    fica vazio durante o teste e `requests.post` neste processo recusa qualquer chamada;
  - WhatsApp: o teste aborta se a integração estiver ligada; `frappe.enqueue` fica trocado aqui,
    e as cobranças são salvas sem mensagens;
  - e-mail: `mute_emails` ligado durante o teste e restaurado no fim.

Dados fictícios ("Exemplo"): carteiras e instituições próprias, transações com id `E2EFIN-…`,
apagadas no fim junto com tudo o que o teste criou. A carteira de recebimento das atividades
aponta para a carteira de teste durante o teste e volta ao que era. As transações reais não são
tocadas. Carteiras, contas e seções reais que a tela mostraria saem do DOM antes de cada print,
e a conferência recusa o print se sobrar alguma.
"""

import pathlib
import sys
from datetime import timedelta
from unittest.mock import patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-financeiro.teste.gris"
MARCA = "e2efin"
PREFIXO_TX = "E2EFIN-"
SECAO = "Tropa Exemplo"
ACAMPAMENTO = "Acampamento de Verão Exemplo"
JORNADA = "Jornada Exemplo"

INST_RECEB = "Banco Exemplo Recebimento"
INST_DESTINO = "Banco Exemplo"
RECEB = "Recebimento Exemplo"
TROPA = "Caixa da Tropa Exemplo"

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
	carteiras = frappe.get_all("Carteira", filters={"name": ["not like", "%Exemplo%"]}, pluck="name")
	contas = frappe.get_all(
		"Instituicao Financeira", filters={"name": ["not like", "%Exemplo%"]}, pluck="name"
	)
	atividades = frappe.get_all(
		"Calendario", filters={"id": ["not like", f"{MARCA}-%"], "tem_cobranca": 1}, pluck="atividade"
	)
	proibidos[:] = sorted(
		{t for t in (*secoes, *carteiras, *contas, *atividades) if t and "Exemplo" not in t and len(t) > 3},
		key=len,
		reverse=True,
	)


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
	"""Transação de extrato fictícia, como a importação traria (id com a marca do teste)."""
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


def _atividade(chave, titulo, inicio, termino, coordenadora):
	import frappe

	return (
		frappe.get_doc(
			{
				"doctype": "Calendario",
				"id": f"{MARCA}-{chave}",
				"atividade": titulo,
				"inicio": inicio,
				"termino": termino,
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


def _cobrar(atividade, coord_user, valores, inicio, limite, pagantes):
	"""Cobrança salva como a coordenação faria, sem mensagens, e pagamentos gravados no banco."""
	import frappe
	from frappe.utils import now_datetime

	from gris.api.atividades import cobranca, participantes

	frappe.set_user(coord_user)
	participantes.gerar_participantes(atividade, previa=0)
	cobranca.salvar_cobranca(
		atividade,
		{
			"categorias": [{"nome": n, "valor": v} for n, v in valores.items()],
			"inicio_pagamento": str(inicio)[:16],
			"limite_vendas": str(limite)[:16],
			"msg_abertura": 0,
			"msg_inclusao": 0,
			"msg_encerramento": 0,
		},
		previa=0,
		agendar=1,
	)
	frappe.set_user("Administrator")
	for pessoa in pagantes:
		nome = frappe.db.get_value("Participante da Atividade", {"atividade": atividade, "pessoa": pessoa})
		frappe.db.set_value(
			"Participante da Atividade", nome, {"status_pagamento": "Pago", "pago_em": now_datetime()}
		)
	cobranca.gravar_totais(atividade)


def semear():
	import frappe
	from frappe.utils import add_days, getdate, now_datetime

	frappe.set_user("Administrator")
	frappe.db.set_single_value("Configuracoes de Atividades", "carteira_recebimento", RECEB)
	_carteiras()
	gestor = _usuario(f"financeiro@{DOMINIO}", "Paula", ("Gestor Financeiro",))
	visualizador = _usuario(f"conselho@{DOMINIO}", "Renato", ("Visualizador Financeiro",))
	coord_user = _usuario(f"coordenadora@{DOMINIO}", "Marina")
	coordenadora = _associado("Marina Exemplo", "Escotista", "1986-04-02", coord_user)
	sara = _associado("Sara Exemplo", "Escotista", "1995-01-20")
	ana = _associado("Ana Exemplo", "Beneficiário", "2014-02-10")
	bruno = _associado("Bruno Exemplo", "Beneficiário", "2013-07-21")
	_associado("Carla Exemplo", "Beneficiário", "2015-01-30")

	agora = now_datetime()
	hoje = getdate()
	with patch("gris.api.calendario_notificacoes.notificar_alteracao_calendario"):
		acampamento = _atividade(
			"acampamento",
			ACAMPAMENTO,
			f"{add_days(hoje, 12)} 07:30:00",
			f"{add_days(hoje, 14)} 16:00:00",
			coordenadora,
		)
		jornada = _atividade(
			"jornada",
			JORNADA,
			f"{add_days(hoje, -6)} 08:00:00",
			f"{add_days(hoje, -6)} 17:00:00",
			coordenadora,
		)
	_cobrar(
		acampamento,
		coord_user,
		{"Beneficiário": 180, "Escotista": 90},
		agora - timedelta(days=10),
		agora + timedelta(days=8),
		(ana, bruno, sara),
	)
	_cobrar(
		jornada,
		coord_user,
		{"Beneficiário": 120, "Escotista": 60},
		agora - timedelta(days=20),
		agora + timedelta(days=1),
		(ana, bruno, sara),
	)
	# Prazo vencido: o job de encerramento faria isso; aqui direto, sem as mensagens dele.
	frappe.db.set_value(
		"Financeiro da Atividade",
		jornada,
		{"status": "Encerrado", "limite_vendas": agora - timedelta(days=3)},
	)

	dois_dias = add_days(hoje, -2)
	tx = {
		"saida_acampamento": transacao(RECEB, -450, dois_dias, "Pix enviado Tropa Exemplo"),
		"chegada_acampamento": transacao(TROPA, 450, dois_dias, "Pix recebido Exemplo"),
		"saida_jornada": transacao(RECEB, -240, add_days(hoje, -1), "Transferência enviada Exemplo"),
		"outra_saida": transacao(RECEB, -35, add_days(hoje, -4), "Tarifa de saque Exemplo"),
		"saida_aporte": transacao(RECEB, -80, hoje, "Pix enviado aporte Exemplo"),
		"chegada_aporte": transacao(TROPA, 80, hoje, "Pix recebido aporte Exemplo"),
	}
	frappe.db.commit()
	return {
		"acampamento": acampamento,
		"jornada": jornada,
		"gestor": gestor,
		"visualizador": visualizador,
		"coord_user": coord_user,
		"tx": tx,
		"hoje": hoje,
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
		for linha in frappe.get_all(
			"Participante da Atividade", filters={"atividade": atividade}, pluck="name"
		):
			_apagar_cru("Participante da Atividade", linha)
		_apagar_cru("Financeiro da Atividade", atividade)
		_apagar_cru("Calendario", atividade)
	# Só as transações do teste, pelo id com a marca; as reais não são tocadas.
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
	for nome in frappe.get_all("Associado", filters={"secao": SECAO}, pluck="name"):
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
	for email in frappe.get_all("User", filters={"name": ["like", f"%@{DOMINIO}"]}, pluck="name"):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	frappe.db.commit()


def travar_saidas():
	"""Handle da InfinitePay vazio, e-mail mudo e a carteira de recebimento guardada."""
	import frappe
	from frappe.installer import update_site_config

	if frappe.db.get_single_value("Configuracoes WhatsApp", "habilitar_integracao"):
		sys.exit("A integração de WhatsApp está ligada: este teste poderia mandar mensagens. Abortado.")
	estado_inicial["handle"] = frappe.db.get_singles_dict("Configuracao infinitepay").get("handle")
	estado_inicial["carteira"] = frappe.db.get_singles_dict("Configuracoes de Atividades").get(
		"carteira_recebimento"
	)
	estado_inicial["mute"] = frappe.conf.get("mute_emails")
	frappe.db.set_single_value("Configuracao infinitepay", "handle", "")
	frappe.db.commit()
	update_site_config("mute_emails", 1)


def destravar_saidas():
	import frappe
	from frappe.installer import update_site_config

	if "handle" in estado_inicial:
		frappe.db.set_single_value("Configuracao infinitepay", "handle", estado_inicial["handle"] or "")
	if "carteira" in estado_inicial:
		frappe.db.set_single_value(
			"Configuracoes de Atividades", "carteira_recebimento", estado_inicial["carteira"] or ""
		)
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


def _marcas(frappe, nome):
	return frappe.db.get_value(
		"Transacao Extrato Geral",
		nome,
		["repasse_entre_contas", "nome_atividade", "transacao_revisada", "repasse_atividade"],
		as_dict=True,
	)


def _total_extrato(frappe):
	return frappe.db.count("Transacao Extrato Geral")


# ---------------------------------------------------------------------------
# Navegador
# ---------------------------------------------------------------------------


class Tela:
	def __init__(self, browser, sid, viewport, prints):
		self.contexto = browser.new_context(viewport=viewport, service_workers="block", has_touch=True)
		self.contexto.add_cookies([{"name": "sid", "value": sid, "domain": SITE, "path": "/"}])
		for padrao in ("**://*.google.com/**", "**://*.googleapis.com/**", "**://*.gstatic.com/**"):
			self.contexto.route(padrao, lambda r: r.abort())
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
				trocar('.portal-user-trigger__name', 'Paula Exemplo');
				trocar('.portal-user-trigger__email', 'paula@exemplo.teste');
				document.querySelectorAll('.portal-user-trigger img').forEach((e) => (e.style.visibility = 'hidden'));
				document.querySelectorAll('[data-pg-secao]').forEach((b) => {
					if (b.dataset.pgSecao !== secao && b.dataset.pgSecao !== 'Diretoria') b.remove();
				});
				document.querySelectorAll('#pg-secoes .atv-chips__linha').forEach((l) => {
					if (!l.querySelector('[data-pg-secao]')) l.remove();
				});
				// Destinos reais do combobox: só ficam as carteiras e contas do teste.
				document.querySelectorAll('#fin-destino [role=option]').forEach((o) => {
					if (o.dataset.value && !o.textContent.includes('Exemplo')) o.remove();
				});
				document.querySelectorAll('#fin-destino [role=group]').forEach((g) => {
					if (!g.querySelector('[role=option]')) g.remove();
				});
				// Lista do financeiro: só as atividades do teste, e as contagens refeitas sobre elas.
				// (As reais do dev.gris não têm valor arrecadado: os cartões de valor não mudam.)
				document.querySelectorAll('.fatv-linha').forEach((l) => {
					if (!l.textContent.includes('Exemplo')) l.remove();
				});
				document.querySelectorAll('[data-fatv-aba]').forEach((aba) => {
					const painel = document.getElementById(aba.getAttribute('aria-controls'));
					const n = painel ? painel.querySelectorAll('.fatv-linha').length : 0;
					const c = aba.querySelector('.fatv-contagem');
					if (c) c.textContent = String(n);
					if (aba.dataset.fatvAba === 'recebendo') {
						const meta = document.querySelector('.fatv-cartao .fatv-meta');
						if (meta) meta.textContent = `${n} ${n === 1 ? 'atividade' : 'atividades'}`;
					}
				});
				const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
				while (w.nextNode()) {
					let v = w.currentNode.nodeValue;
					for (const real of proibidos) v = v.split(real).join('Exemplo');
					v = v.replace(/[\\w.-]+@e2e-financeiro\\.teste\\.gris/g, 'paula@exemplo.teste');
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


def _texto(page, seletor):
	return " ".join(page.locator(seletor).first.inner_text().split())


def _pagina_financeiro(t, atividade):
	page = t.page
	t.abrir(f"/calendario/atividades/{atividade}?aba=pagamentos&de=financeiro")
	page.wait_for_selector("#pg-fin .fin-numeros", timeout=20000)


def _escolher_destino(t, nome, foto=None):
	page = t.page
	page.locator("#fin-destino-trigger").click()
	page.wait_for_selector('#fin-destino-popover[aria-hidden="false"]', timeout=5000)
	if foto:
		t.foto(foto, "#atv-dlg .atv-dlg__caixa")
		caixa = page.locator("#atv-dlg .atv-dlg__caixa").bounding_box()
		pop = page.locator("#fin-destino-popover").bounding_box()
		verdade(
			"combobox: o popover aparece inteiro dentro da caixa do diálogo",
			pop and caixa and pop["y"] + pop["height"] <= caixa["y"] + caixa["height"] + 1,
		)
	# O destino reordena as saídas; as chegadas vêm depois, se já houver saída marcada.
	with page.expect_response(lambda r: "sugerir_saidas" in r.url, timeout=20000):
		page.locator("#fin-destino [role=option]", has_text=nome).click()
	page.wait_for_timeout(300)


def _selecionada(page, ponta):
	return page.locator(f'#atv-dlg [data-fin-{ponta}][aria-pressed="true"]').count()


# ----------------------------------------------------------------- cenários


def lista(t, ctx):
	page = t.page
	resposta = t.abrir("/financeiro/atividades")
	checa("lista abre no endereço da mensagem de encerramento", resposta.status, 200)
	recebendo = page.locator("#fatv-abas [data-fatv-aba=recebendo]")
	verdade("aba Recebendo selecionada na carga", recebendo.get_attribute("aria-selected") == "true")
	linha = page.locator(".fatv-linha", has_text=ACAMPAMENTO)
	checa("Recebendo: o acampamento na lista", linha.count(), 1)
	texto = " ".join(linha.inner_text().split())
	verdade("Recebendo: pagos 3 de 5", "3 de 5" in texto)
	verdade("Recebendo: arrecadado R$ 450", "450,00" in texto)
	verdade("cartão Recebendo agora", "R$ 450" in _texto(page, ".fatv-cartoes"))
	href = linha.locator("a.fatv-link").get_attribute("href")
	checa("link da linha", href, f"/calendario/atividades/{ctx['acampamento']}?aba=pagamentos&de=financeiro")
	if t.celular:
		checa(
			"celular: abas cabem sem rolar",
			page.evaluate(
				"() => { const n = document.querySelector('#fatv-abas [role=tablist]'); return n.scrollWidth <= n.clientWidth; }"
			),
			True,
		)
		checa(
			"celular: página sem rolagem lateral",
			page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"),
			True,
		)
	t.foto("lista")
	page.locator("#fatv-abas [data-fatv-aba=a_finalizar]").click()
	page.wait_for_timeout(300)
	verdade("?aba=a_finalizar na URL", "aba=a_finalizar" in page.url)
	jornada = page.locator(".fatv-linha", has_text=JORNADA)
	checa("A finalizar: a jornada", jornada.count(), 1)
	verdade(
		"A finalizar: saldo em destaque",
		jornada.locator(".fatv-saldo--atencao").count() == 1,
	)
	t.foto("lista-a-finalizar")


def detalhe_e_registrar(t, ctx):
	"""Desktop: a lista leva à atividade; o par sugerido entra marcado e vira repasse."""
	page = t.page
	t.abrir("/financeiro/atividades")
	page.locator(".fatv-linha", has_text=ACAMPAMENTO).locator("a.fatv-link").click()
	page.wait_for_selector("#pg-fin .fin-numeros", timeout=20000)
	verdade(
		"breadcrumb volta para Pagamentos de atividades",
		page.locator('a[href="/financeiro/atividades"]').count() >= 1,
	)
	numeros = _texto(page, "#pg-fin .fin-numeros")
	verdade(
		"fechamento: arrecadado, repassado e saldo",
		all(x in numeros for x in ("Arrecadado R$ 450", "Repassado R$ 0", "Saldo R$ 450")),
	)
	t.foto("detalhe")

	antes = _total_extrato(_banco())
	page.locator('#pg-fin [data-fin-acao="registrar"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-saida .fin-cand", timeout=15000)
	checa("saída única de valor igual entra marcada", _selecionada(page, "saida"), 1)
	verdade(
		"marcada é a de R$ 450",
		"450,00" in _texto(page, '#atv-dlg [data-fin-saida][aria-pressed="true"]'),
	)
	verdade(
		"tag Sugerida", page.locator("#atv-dlg #fin-ponta-saida .fin-tag", has_text="Sugerida").count() == 1
	)
	_escolher_destino(t, TROPA, foto="registrar-destino")
	page.wait_for_selector("#atv-dlg #fin-ponta-chegada .fin-cand", timeout=15000)
	checa("chegada única de valor igual entra marcada", _selecionada(page, "chegada"), 1)
	checa("botão", _texto(page, "#fin-confirmar"), "Registrar repasse")
	t.foto("registrar-sugestao", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(page, "registrar_repasse", lambda: page.locator("#fin-confirmar").click())
	verdade("registrar: ok", r and r.get("mensagem"))
	page.wait_for_selector("#pg-fin .fin-rep", timeout=15000)
	page.wait_for_timeout(400)
	verdade("repasse vinculado na lista", "Vinculado" in _texto(page, "#pg-fin .fin-reps"))
	t.foto("detalhe-repasse")

	frappe = _banco()
	checa("extrato: nenhuma transação nova", _total_extrato(frappe), antes)
	for ponta in ("saida_acampamento", "chegada_acampamento"):
		m = _marcas(frappe, ctx["tx"][ponta])
		checa(
			f"{ponta}: marcada como repasse da atividade",
			(m.repasse_entre_contas, m.nome_atividade, m.transacao_revisada, m.repasse_atividade),
			(1, ACAMPAMENTO, 1, ctx["acampamento"]),
		)
	checa(
		"total repassado",
		frappe.db.get_value("Financeiro da Atividade", ctx["acampamento"], "total_repassado"),
		450,
	)


def aporte_previa_celular(t, ctx):
	"""Celular: o mesmo aviso de repasse acima do saldo, sem gravar."""
	page = t.page
	_pagina_financeiro(t, ctx["acampamento"])
	page.locator('#pg-fin [data-fin-acao="registrar"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-saida .fin-cand", timeout=15000)
	_escolher_destino(t, TROPA)
	alvo = f'#atv-dlg [data-fin-saida="{ctx["tx"]["saida_aporte"]}"]'
	with page.expect_response(lambda r: "sugerir_chegadas" in r.url, timeout=20000):
		page.locator(alvo).click()
	page.wait_for_selector("#atv-dlg #fin-conf-exc", timeout=10000)
	page.locator("#atv-dlg #fin-excedente").scroll_into_view_if_needed()
	t.foto("registrar-acima-do-saldo", "#atv-dlg .atv-dlg__caixa")


def aporte(t, ctx):
	"""Saldo zerado e uma saída de R$ 80 (aporte): o diálogo avisa e pede confirmação; o
	fechamento e a lista mostram em violeta o que passou do arrecadado."""
	page = t.page
	_pagina_financeiro(t, ctx["acampamento"])
	page.locator('#pg-fin [data-fin-acao="registrar"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-saida .fin-cand", timeout=15000)
	checa("saldo zerado: nada pré-selecionado", _selecionada(page, "saida"), 0)
	_escolher_destino(t, TROPA)
	alvo = f'#atv-dlg [data-fin-saida="{ctx["tx"]["saida_aporte"]}"]'
	verdade("aporte listado como acima do saldo", "R$ 80,00 acima do saldo" in _texto(page, alvo))
	with page.expect_response(lambda r: "sugerir_chegadas" in r.url, timeout=20000):
		page.locator(alvo).click()
	page.wait_for_selector("#atv-dlg #fin-conf-exc", timeout=10000)
	checa("chegada do aporte marcada", _selecionada(page, "chegada"), 1)
	verdade(
		"aviso: R$ 80 acima do arrecadado",
		"R$ 80,00 acima do arrecadado" in _texto(page, "#atv-dlg .fin-aviso-acima"),
	)
	page.locator("#atv-dlg #fin-obs").fill("Aporte do caixa da seção para o transporte.")
	page.locator("#atv-dlg #fin-excedente").scroll_into_view_if_needed()
	t.foto("registrar-acima-do-saldo", "#atv-dlg .atv-dlg__caixa")
	page.locator("#fin-confirmar").click()
	page.wait_for_timeout(400)
	checa(
		"sem confirmar: nada gravado",
		_banco().db.get_value("Financeiro da Atividade", ctx["acampamento"], "total_repassado"),
		450,
	)
	page.locator("#atv-dlg #fin-conf-exc").check()
	_, r = _esperar(page, "registrar_repasse", lambda: page.locator("#fin-confirmar").click())
	checa("aporte registrado com excedente", r and r.get("excedente"), 80)
	page.wait_for_timeout(600)
	numeros = _texto(page, "#pg-fin .fin-numeros")
	verdade("fechamento: Repassado a mais R$ 80", "Repassado a mais R$ 80" in numeros)
	t.foto("detalhe-acima-do-arrecadado")
	t.abrir("/financeiro/atividades")
	linha = page.locator(".fatv-linha", has_text=ACAMPAMENTO)
	verdade(
		"lista: saldo R$ 80,00 a mais", "R$ 80,00 a mais" in _texto(page, ".fatv-linha .fatv-saldo--acima")
	)
	verdade(
		"cartão: 1 com repasse acima do arrecadado", "1 com repasse acima" in _texto(page, ".fatv-cartoes")
	)
	checa("lista: uma linha do acampamento", linha.count(), 1)
	t.foto("lista-acima-do-arrecadado")


def registrar_celular(t, ctx):
	"""Celular: o mesmo diálogo, só a saída, e o repasse fica aguardando a chegada."""
	page = t.page
	_pagina_financeiro(t, ctx["jornada"])
	verdade("encerrada: saldo de R$ 300 em atenção", page.locator("#pg-fin .fin-atencao").count() >= 1)
	page.locator('#pg-fin [data-fin-acao="registrar"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-saida .fin-cand", timeout=15000)
	# R$ 240 não é o saldo (R$ 300): é a mais provável, mas ninguém entra marcado.
	checa("saldo diferente: nada pré-selecionado", _selecionada(page, "saida"), 0)
	verdade(
		"R$ 240 é a mais provável",
		"Mais provável" in _texto(page, f'#atv-dlg [data-fin-saida="{ctx["tx"]["saida_jornada"]}"]'),
	)
	_escolher_destino(t, TROPA)
	with page.expect_response(lambda r: "sugerir_chegadas" in r.url, timeout=20000):
		page.locator(f'#atv-dlg [data-fin-saida="{ctx["tx"]["saida_jornada"]}"]').click()
	page.wait_for_timeout(300)
	page.wait_for_selector("#atv-dlg #fin-ponta-chegada .atv-aviso", timeout=15000)
	checa("sem chegada no extrato do destino", _selecionada(page, "chegada"), 0)
	checa("botão só a saída", _texto(page, "#fin-confirmar"), "Registrar só a saída")
	t.foto("registrar-so-saida", "#atv-dlg .atv-dlg__caixa")
	_esperar(page, "registrar_repasse", lambda: page.locator("#fin-confirmar").click())
	page.wait_for_selector("#pg-fin .fin-rep", timeout=15000)
	page.wait_for_timeout(400)
	verdade("Aguardando chegada", "Aguardando chegada" in _texto(page, "#pg-fin .fin-reps"))
	t.foto("repasse-pendente")
	checa(
		"banco: repasse aguardando",
		_banco().get_all("Repasse da Atividade", filters={"parent": ctx["jornada"]}, pluck="status"),
		["Aguardando chegada"],
	)


def finalizar_recusado(t, ctx):
	page = t.page
	_pagina_financeiro(t, ctx["jornada"])
	verdade(
		"cartão Finalizar lista a pendência",
		"Aguardando chegada" in _texto(page, "#pg-fin") or "aguardando" in _texto(page, "#pg-fin").lower(),
	)
	page.locator('#pg-fin [data-fin-acao="finalizar"]').click()
	page.wait_for_selector('#atv-dlg [data-fin-acao="confirmar-finalizar"]', timeout=10000)
	verdade(
		"Finalizar desabilitado com repasse aguardando",
		page.locator('#atv-dlg [data-fin-acao="confirmar-finalizar"]').is_disabled(),
	)
	t.foto("finalizar-recusado", "#atv-dlg .atv-dlg__caixa")
	# O servidor recusa mesmo se o botão fosse forçado.
	r = page.request.post(
		f"{BASE}/api/method/gris.api.atividades.financeiro.finalizar",
		data={"atividade": ctx["jornada"], "justificativa": "Saldo fica no caixa da seção.", "conferido": 1},
		headers={"X-Frappe-CSRF-Token": page.evaluate("() => (window.frappe && frappe.csrf_token) || ''")},
	)
	verdade("servidor recusa finalizar com aguardando", r.status >= 400)


def vincular_celular(t, ctx):
	page = t.page
	_pagina_financeiro(t, ctx["jornada"])
	page.locator('#pg-fin [data-fin-acao="vincular"]').click()
	page.wait_for_selector("#atv-dlg #fin-ponta-chegada .fin-cand", timeout=15000)
	page.locator(f'#atv-dlg [data-fin-chegada="{ctx["tx"]["chegada_jornada"]}"]').click()
	page.wait_for_selector("#atv-dlg #fin-conf-dif", timeout=5000)
	verdade("aviso da diferença de R$ 0,50", "0,50 a menos" in _texto(page, "#atv-dlg #fin-nota"))
	t.foto("vincular-diferenca", "#atv-dlg .atv-dlg__caixa")
	page.locator("#atv-dlg #fin-conf-dif").check()
	_esperar(page, "vincular_chegada", lambda: page.locator("#fin-confirmar").click())
	page.wait_for_timeout(600)
	verdade("vinculado com a diferença", "0,50 a menos" in _texto(page, "#pg-fin .fin-reps"))
	t.foto("repasse-vinculado")


def finalizar(t, ctx):
	page = t.page
	_pagina_financeiro(t, ctx["jornada"])
	page.locator('#pg-fin [data-fin-acao="finalizar"]').click()
	page.wait_for_selector("#atv-dlg #fin-justificativa", timeout=10000)
	verdade("saldo de R$ 60 na conferência", "60,00" in _texto(page, "#atv-dlg .fin-conferencia"))
	page.locator("#atv-dlg #fin-justificativa").fill("Saldo fica no caixa da seção para a próxima saída.")
	page.locator("#atv-dlg #fin-conferi").check()
	t.foto("finalizar", "#atv-dlg .atv-dlg__caixa")
	_, r = _esperar(
		page,
		"financeiro.finalizar",
		lambda: page.locator('#atv-dlg [data-fin-acao="confirmar-finalizar"]').click(),
	)
	verdade("finalizar: ok", r and r.get("mensagem"))
	page.wait_for_timeout(600)
	t.foto("finalizada")
	checa(
		"banco: status Finalizado",
		_banco().db.get_value("Financeiro da Atividade", ctx["jornada"], "status"),
		"Finalizado",
	)
	lista_finalizadas(t, ctx)


def lista_finalizadas(t, ctx):
	t.abrir("/financeiro/atividades?aba=finalizadas")
	checa("Finalizadas: a jornada", t.page.locator(".fatv-linha", has_text=JORNADA).count(), 1)
	t.foto("lista-finalizadas")


def visualizador(t, ctx):
	page = t.page
	_pagina_financeiro(t, ctx["acampamento"])
	checa("visualizador: sem Registrar", page.locator('#pg-fin [data-fin-acao="registrar"]').count(), 0)
	checa("visualizador: sem Desfazer", page.locator('#pg-fin [data-fin-acao="desfazer"]').count(), 0)
	verdade("visualizador: vê o repasse", "Vinculado" in _texto(page, "#pg-fin .fin-reps"))
	t.foto("visualizador")
	r = page.request.post(
		f"{BASE}/api/method/gris.api.atividades.financeiro.registrar_repasse",
		data={
			"atividade": ctx["acampamento"],
			"destino_tipo": "Carteira",
			"destino": TROPA,
			"transacao_saida": ctx["tx"]["outra_saida"],
		},
		headers={"X-Frappe-CSRF-Token": page.evaluate("() => (window.frappe && frappe.csrf_token) || ''")},
	)
	checa("visualizador: registrar recusado", r.status, 403)


def desfazer(t, ctx):
	page = t.page
	_pagina_financeiro(t, ctx["acampamento"])
	page.locator('#pg-fin [data-fin-acao="desfazer"]').first.click()
	page.wait_for_selector('#atv-dlg [data-fin-acao="confirmar-desfazer"]', timeout=10000)
	t.foto("desfazer", "#atv-dlg .atv-dlg__caixa")
	_esperar(
		page,
		"desfazer_repasse",
		lambda: page.locator('#atv-dlg [data-fin-acao="confirmar-desfazer"]').click(),
	)
	page.wait_for_timeout(600)
	frappe = _banco()
	for ponta in ("saida_acampamento", "chegada_acampamento"):
		m = _marcas(frappe, ctx["tx"][ponta])
		checa(
			f"desfazer: {ponta} volta ao estado anterior",
			(m.repasse_entre_contas, m.nome_atividade or "", m.transacao_revisada, m.repasse_atividade or ""),
			(0, "", 0, ""),
		)
	checa(
		"desfazer: sobra só o aporte",
		frappe.db.get_value("Financeiro da Atividade", ctx["acampamento"], "total_repassado"),
		80,
	)


def _navegador(pw):
	return pw.chromium.launch(
		executable_path=CHROME, args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"]
	)


def cenarios(ctx, prints):
	import frappe
	from playwright.sync_api import sync_playwright

	sids = {"gestor": sid_de(ctx["gestor"]), "visualizador": sid_de(ctx["visualizador"])}
	inicial = _total_extrato(_banco())
	with sync_playwright() as pw:
		browser = _navegador(pw)

		def rodar(viewport, cenario, quem="gestor"):
			t = Tela(browser, sids[quem], viewport, prints)
			try:
				cenario(t, ctx)
				return True
			except Exception as erro:
				falhas.append(f"{cenario.__name__}: {erro!r}")
				if prints:
					sufixo = "celular" if viewport is CELULAR else "desktop"
					t.page.screenshot(
						path=str(prints / f"falha-{cenario.__name__}-{sufixo}.png"), full_page=True
					)
				return False
			finally:
				t.fechar()

		rodar(DESKTOP, lista)
		rodar(CELULAR, lista)
		if rodar(DESKTOP, detalhe_e_registrar):
			rodar(DESKTOP, visualizador, "visualizador")
			rodar(CELULAR, visualizador, "visualizador")
			rodar(CELULAR, aporte_previa_celular)
			rodar(DESKTOP, aporte)
		if rodar(CELULAR, registrar_celular):
			rodar(DESKTOP, finalizar_recusado)
			# O extrato do destino chega depois, com R$ 0,50 de tarifa.
			_banco()
			ctx["tx"]["chegada_jornada"] = transacao(TROPA, 239.5, ctx["hoje"], "TED recebida Exemplo")
			frappe.db.commit()
			inicial += 1
			if rodar(CELULAR, vincular_celular):
				rodar(DESKTOP, finalizar)
				rodar(CELULAR, lista_finalizadas)
		rodar(DESKTOP, desfazer)
		browser.close()
	checa("Extrato Geral: o navegador não criou transação", _total_extrato(_banco()), inicial)


def main():
	import frappe

	prints = None
	if "--prints" in sys.argv:
		prints = pathlib.Path(sys.argv[sys.argv.index("--prints") + 1])
		prints.mkdir(parents=True, exist_ok=True)
	frappe.init(site=SITE, sites_path="/workspace/frappe-bench/sites")
	frappe.connect()

	def sem_http(*args, **kwargs):
		raise AssertionError(f"chamada HTTP inesperada: {args[:1]}")

	try:
		limpar()
		travar_saidas()
		preparar_anonimizacao()
		with patch("frappe.enqueue"), patch("requests.post", side_effect=sem_http):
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
