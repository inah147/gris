"""Validação ponta a ponta do módulo de Projetos, com navegador de verdade.

Roda contra o site vivo — não entra na suíte do `bench run-tests`. Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_projetos_fluxo.py

Percorre o ciclo inteiro com quatro pessoas fictícias, cada uma na própria sessão:
  - coordenação envia o termo pela casa do projeto;
  - padrinho vê "Aprovar" na entrada, pede ajustes; coordenação resolve e reenvia;
  - padrinho e diretoria aprovam; o link antigo do WhatsApp redireciona;
  - quem só visualiza não vê ações;
  - coordenação inicia, edita a equipe, marca reunião e encerra (convites);
  - um avaliador responde pelo link do token, sem login;
  - coordenação conclui com o aviso de avaliação incompleta e ainda edita a
    avaliação geral depois de concluído.

Efeitos reais no dev.gris, todos neutralizados aqui:
  - WhatsApp: o teste aborta se a integração estiver ligada (no dev ela fica desligada);
  - Drive: `habilitar_pastas_projetos_drive` fica em 0 durante o teste;
  - E-mail: os convites de avaliação usam `sendmail(now=True)` e o dev tem conta de
    saída ativa; `mute_emails` é ligado no site durante o teste e restaurado no fim.
"""

import json
import pathlib
import sys
import urllib.request

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
API = "http://127.0.0.1"
SITE = "dev.gris"
BENCH = "/workspace/frappe-bench"

SHOTS = pathlib.Path(__file__).parent / "shots"
VIEWPORT = {"width": 1440, "height": 960}
CELULAR = {"width": 390, "height": 844}

PREFIXO = "E2E Projetos"
DOMINIO = "e2e-projetos.teste.gris"
SENHA = "E2e-Projetos-2026!"
COORD = f"coord@{DOMINIO}"
PADRINHO = f"padrinho@{DOMINIO}"
DIRETOR = f"diretor@{DOMINIO}"
MEMBRO = f"membro@{DOMINIO}"
TITULO = f"{PREFIXO} Horta comunitária"
# Obrigatório no envolvido e validado pelo Frappe. Só é seguro porque o teste aborta
# se a integração de WhatsApp estiver ligada (ver main).
TELEFONE_INVALIDO = "+55-11900000000"

falhas = []


def checa(rotulo, obtido, esperado):
	if obtido != esperado:
		falhas.append(f"{rotulo}: {obtido!r} != {esperado!r}")
	print(f"  {rotulo}: {obtido!r}")


def no_banco(doctype, nome, campo):
	"""Relê o que o navegador gravou (sem rollback, a conexão vê o snapshot antigo)."""
	import frappe

	frappe.db.rollback()
	return frappe.db.get_value(doctype, nome, campo)


def config_do_site(chave, valor):
	"""Grava no site_config.json, que o servidor relê a cada requisição; None remove a chave."""
	from frappe.installer import update_site_config

	update_site_config(chave, "None" if valor is None else valor)


# ---------------------------------------------------------------------------
# Semeadura
# ---------------------------------------------------------------------------


def _associado(email):
	import frappe

	pessoa = frappe.get_doc(
		{
			"doctype": "Associado",
			"nome_completo": f"{PREFIXO} {email.split('@')[0].title()}",
			"cpf": frappe.generate_hash(length=32),
			"email": email,
			"telefone": TELEFONE_INVALIDO,
			"data_de_nascimento": "1990-01-01",
			"categoria": "Dirigente",
			"status_no_grupo": "Ativo",
			"historico_no_grupo": [{"data_de_ingresso": "2020-01-01"}],
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Associado", pessoa.name, "id_escoteiros", email, update_modified=False)
	return pessoa.name


def semear():
	import frappe
	from frappe.utils.password import update_password

	pessoas = {}
	for email, papel in (
		(COORD, "Editor de projetos"),
		(PADRINHO, "Visualizador de projetos"),
		(DIRETOR, "Visualizador de projetos"),
		(MEMBRO, "Visualizador de projetos"),
	):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": f"E2E {email.split('@')[0].title()}",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", email).add_roles(papel)
		update_password(email, SENHA)
		pessoas[email] = _associado(email)

	ods = frappe.get_all("ODS Projeto", pluck="name", limit=1)
	nome = lambda e: f"{PREFIXO} {e.split('@')[0].title()}"  # noqa: E731
	projeto = frappe.get_doc(
		{
			"doctype": "Projeto",
			"nome_do_projeto": TITULO,
			"status": "Rascunho",
			"coordenador": pessoas[COORD],
			"data_de_inicio": "2026-09-05",
			"data_de_termino": "2027-01-30",
			"tipo_padrinho_ou_orientador": "Associado",
			"padrinho_associado": pessoas[PADRINHO],
			"justificativa": "Os fundos da sede estão sem uso desde a reforma.",
			"alinhamento_com_escotismo": "Aprender fazendo e vida em equipe.",
			"competencias": "Trabalho em equipe",
			"objetivos": [{"objetivo": "Construir 6 canteiros", "metrica_de_sucesso": "6 canteiros prontos"}],
			"ods": [{"ods": ods[0]}] if ods else [],
			"cronograma": [
				{"data_inicio": "2026-09-05", "data_termino": "2026-10-31", "tarefa": "Preparo do terreno"},
				{"data_inicio": "2026-11-01", "data_termino": "2027-01-30", "tarefa": "Plantio e colheita"},
			],
			"recursos": [{"recurso": "Madeira de reflorestamento"}],
			"riscos": [{"risco": "Chuva forte", "mitigacao": "Sábados extras"}],
			"envolvidos": [
				{
					"tipo_pessoa": "Associado",
					"associado": pessoas[COORD],
					"nome": nome(COORD),
					"email": COORD,
					"telefone": TELEFONE_INVALIDO,
					"coordenador": 1,
					"participa_avaliacao": 1,
				},
				{
					"tipo_pessoa": "Associado",
					"associado": pessoas[PADRINHO],
					"nome": nome(PADRINHO),
					"email": PADRINHO,
					"telefone": TELEFONE_INVALIDO,
					"padrinho_orientador": 1,
					"aprovador": 1,
					"origem_regra_aprovador": "padrinho_orientador",
					"participa_avaliacao": 1,
				},
				# Diretoria fictícia: com aprovadores já na lista, o diretor real não entra.
				{
					"tipo_pessoa": "Associado",
					"associado": pessoas[DIRETOR],
					"nome": nome(DIRETOR),
					"email": DIRETOR,
					"telefone": TELEFONE_INVALIDO,
					"aprovador": 1,
					"origem_regra_aprovador": "diretor_presidente",
					"permite_remover": 1,
				},
				{
					"tipo_pessoa": "Associado",
					"associado": pessoas[MEMBRO],
					"nome": nome(MEMBRO),
					"email": MEMBRO,
					"telefone": TELEFONE_INVALIDO,
					"funcao": "Logística",
					"participa_avaliacao": 1,
				},
			],
		}
	)
	projeto.flags.portal_draft_save = True
	projeto.insert(ignore_permissions=True)
	frappe.db.commit()
	return projeto.name


def limpar():
	import frappe

	frappe.db.rollback()
	for name in frappe.get_all("Projeto", filters={"nome_do_projeto": ["like", f"{PREFIXO}%"]}, pluck="name"):
		board = frappe.db.get_value("Projeto", name, "board_tarefas")
		for av in frappe.get_all("Avaliacao de Projeto", filters={"projeto": name}, pluck="name"):
			frappe.delete_doc("Avaliacao de Projeto", av, force=True, ignore_permissions=True)
		frappe.db.delete("Comment", {"reference_doctype": "Projeto", "reference_name": name})
		frappe.delete_doc("Projeto", name, force=True, ignore_permissions=True)
		if board:
			frappe.db.delete("Gestao de Tarefas", {"board": board})
			if frappe.db.exists("Board", board):
				frappe.delete_doc("Board", board, force=True, ignore_permissions=True)
	for nome in frappe.get_all("Associado", filters={"nome_completo": ["like", f"{PREFIXO}%"]}, pluck="name"):
		frappe.delete_doc("Associado", nome, force=True, ignore_permissions=True)
	for email in (COORD, PADRINHO, DIRETOR, MEMBRO):
		if frappe.db.exists("User", email):
			frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	frappe.db.delete("Email Queue", {"message": ["like", f"%{DOMINIO}%"]})
	frappe.db.commit()


def pegar_sid(usuario, senha):
	requisicao = urllib.request.Request(
		f"{API}/api/method/login",
		data=json.dumps({"usr": usuario, "pwd": senha}).encode(),
		headers={"Content-Type": "application/json", "Host": SITE},
	)
	with urllib.request.urlopen(requisicao) as resposta:
		cookies = resposta.headers.get_all("Set-Cookie") or []
	for cookie in cookies:
		if cookie.startswith("sid="):
			return cookie.split(";")[0][4:]
	raise RuntimeError(f"login de {usuario} não devolveu o cookie de sessão")


# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------


def esperar_toast(page, trecho):
	page.wait_for_function(
		"(t) => Array.from(document.querySelectorAll('.toast')).some((el) => el.innerText.includes(t))",
		arg=trecho,
		timeout=15000,
	)
	page.evaluate("() => document.querySelectorAll('.toast').forEach((t) => t.remove())")


def abrir(page, name, aba=None):
	page.goto(f"{BASE}/projetos/projeto?projeto={name}" + (f"&aba={aba}" if aba else ""))
	page.wait_for_selector("#pjProximo")


def titulo_do_passo(page):
	return page.locator("#pjNx").inner_text().strip()


def acao(page, abrir_dialogo, botao_acao, depois=None):
	"""Abre o diálogo, confirma e espera a página recarregar."""
	page.locator(f'[data-pj-abrir="{abrir_dialogo}"]').first.click()
	# <dialog> aberto reporta altura 0 no Playwright: espera pelo botão de dentro.
	page.wait_for_selector(f'#{abrir_dialogo} [data-pj-acao="{botao_acao}"]', state="visible")
	if depois:
		depois()
	try:
		with page.expect_navigation(timeout=15000):
			page.locator(f'#{abrir_dialogo} [data-pj-acao="{botao_acao}"]').click()
	except Exception:
		avisos = page.evaluate(
			"() => Array.from(document.querySelectorAll('.toast')).map((t) => t.innerText)"
		)
		raise RuntimeError(
			f"'{botao_acao}' não recarregou a página; avisos: {avisos}; console: {page.console[-5:]}; erros: {page.erros}"
		) from None
	page.wait_for_selector("#pjProximo")


def parte_visivel(page):
	return page.evaluate(
		"() => (Array.from(document.querySelectorAll('.tm-parte')).find((s) => !s.hidden) || {}).dataset?.parte"
	)


def esperar_salvo(page):
	"""Espera a gravação automática do termo assentar (sai do campo e aguarda "Salvo às")."""
	page.keyboard.press("Tab")
	page.wait_for_timeout(1300)
	page.wait_for_function("() => document.getElementById('tmSalvo').dataset.tipo === 'salvo'", timeout=15000)


def escolher_na_busca(page, tipo, texto):
	page.fill(f"#busca-{tipo}", texto)
	page.wait_for_selector(f"#busca-{tipo}-lista [role=option][aria-selected=true]")
	page.keyboard.press("Enter")


def termo_em_partes(coord):
	import frappe

	print("0. Termo em partes: rascunho nasce, pessoas, objetivos e revisão")
	coord.goto(f"{BASE}/projetos/cadastrar_novo_projeto")
	coord.wait_for_selector("#tmTitulo")
	checa("novo projeto começa nos dados gerais", parte_visivel(coord), "dados_gerais")
	checa(
		"outras partes travadas sem rascunho",
		coord.locator('#tmTrilhaLista a[data-ir="pessoas"]').get_attribute("aria-disabled"),
		"true",
	)
	coord.fill("#tmTitulo", f"{PREFIXO} Termo novo")
	escolher_na_busca(coord, "coordenacao", f"{PREFIXO} Coord")
	coord.wait_for_function("() => new URL(location.href).searchParams.get('projeto')", timeout=15000)
	novo = coord.evaluate("() => new URL(location.href).searchParams.get('projeto')")
	checa(
		"rascunho nasceu com o título", no_banco("Projeto", novo, "nome_do_projeto"), f"{PREFIXO} Termo novo"
	)
	checa(
		"trilha destravada",
		coord.locator('#tmTrilhaLista a[data-ir="pessoas"]').get_attribute("aria-disabled"),
		None,
	)

	coord.locator('#tmTrilhaLista a[data-ir="pessoas"]').click()
	checa("foi para pessoas", parte_visivel(coord), "pessoas")
	escolher_na_busca(coord, "padrinho", f"{PREFIXO} Padrinho")
	coord.wait_for_selector("#tmPadEscolhido:not([hidden])")
	escolher_na_busca(coord, "equipe", f"{PREFIXO} Membro")
	coord.wait_for_selector('[data-funcao="0"]')
	coord.fill('[data-funcao="0"]', "Logística")
	esperar_salvo(coord)
	coord.wait_for_selector("#tmAprovacao li .tm-n")
	frappe.db.rollback()
	doc = frappe.get_doc("Projeto", novo)
	linhas = {r.nome: r for r in doc.envolvidos}
	checa("padrinho marcado", linhas[f"{PREFIXO} Padrinho"].padrinho_orientador, 1)
	checa("membro com função", linhas[f"{PREFIXO} Membro"].funcao, "Logística")
	checa("coordenação mantida", linhas[f"{PREFIXO} Coord"].coordenador, 1)
	coord.locator("main").screenshot(path=str(SHOTS / "termo-01-pessoas.png"))

	coord.locator("#tmProximo").click()
	checa("próximo leva a sobre", parte_visivel(coord), "sobre")
	coord.fill("#tmJust", "Os fundos da sede estão sem uso.")
	esperar_salvo(coord)
	coord.locator('#tmTrilhaLista a[data-ir="objetivos"]').click()
	coord.locator('[data-lista="objetivos"] [data-col="objetivo"]').first.fill("Construir 6 canteiros")
	coord.locator('[data-lista="objetivos"] [data-col="metrica_de_sucesso"]').first.fill(
		"6 canteiros prontos"
	)
	esperar_salvo(coord)
	frappe.db.rollback()
	doc = frappe.get_doc("Projeto", novo)
	checa("justificativa gravada", doc.justificativa, "Os fundos da sede estão sem uso.")
	checa(
		"objetivo gravado",
		[(o.objetivo, o.metrica_de_sucesso) for o in doc.objetivos],
		[("Construir 6 canteiros", "6 canteiros prontos")],
	)
	checa("pessoas intactas depois de outra parte", len(doc.envolvidos), len(linhas))
	checa(
		"objetivos sem 'falta' na trilha",
		coord.locator('#tmTrilhaLista a[data-ir="objetivos"]').get_attribute("data-estado"),
		"ok",
	)

	coord.locator('#tmTrilhaLista a[data-ir="cronograma"]').click()
	coord.locator('[data-lista="cronograma"] [data-col="tarefa"]').first.fill("Preparo do terreno")
	coord.locator('[data-adicionar="cronograma"]').click()
	coord.locator('[data-lista="cronograma"] [data-col="tarefa"]').nth(1).fill("Plantio")
	coord.evaluate(
		"""() => {
			const dps = document.querySelectorAll('[data-lista="cronograma"] [data-periodo]');
			dps[0].value = {start: '2027-02-06', end: '2027-03-27'};
			dps[1].value = {start: '2027-03-20', end: '2027-08-14'};
		}"""
	)
	esperar_salvo(coord)
	frappe.db.rollback()
	etapas = [
		(e.tarefa, str(e.data_inicio), str(e.data_termino))
		for e in frappe.get_doc("Projeto", novo).cronograma
	]
	checa(
		"etapas gravadas com período",
		etapas,
		[("Preparo do terreno", "2027-02-06", "2027-03-27"), ("Plantio", "2027-03-20", "2027-08-14")],
	)
	checa("gantt desenhado", coord.locator(".tm-gantt__barra").count(), 2)
	coord.locator("main").screenshot(path=str(SHOTS / "termo-04-cronograma.png"))
	coord.evaluate("() => document.documentElement.classList.add('dark')")
	coord.locator("main").screenshot(path=str(SHOTS / "termo-05-cronograma-escuro.png"))
	coord.evaluate("() => document.documentElement.classList.remove('dark')")

	coord.locator('#tmTrilhaLista a[data-ir="revisar"]').click()
	checa("revisar mostra o que falta", coord.locator("#tmChecklist li.tm-falta").count() > 0, True)
	checa("enviar travado com termo incompleto", coord.locator("#tmEnviar").is_disabled(), True)
	coord.screenshot(path=str(SHOTS / "termo-02-revisar.png"), full_page=True)
	coord.locator('#tmTrilhaLista a[data-ir="cronograma"]').click()
	no_celular(coord, "termo-03-celular.png", "termo")
	checa("sem erro de JS (termo)", coord.erros, [])


def sem_rolagem_lateral(page):
	return page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")


def no_celular(page, arquivo, rotulo):
	page.set_viewport_size(CELULAR)
	page.wait_for_timeout(400)
	checa(f"{rotulo}: sem rolagem lateral no celular", sem_rolagem_lateral(page), True)
	page.locator("main").screenshot(path=str(SHOTS / arquivo))
	page.set_viewport_size(VIEWPORT)
	page.wait_for_timeout(200)


def sessao(browser, email):
	ctx = browser.new_context(viewport=VIEWPORT, service_workers="block")
	if email:
		ctx.add_cookies([{"name": "sid", "value": pegar_sid(email, SENHA), "domain": SITE, "path": "/"}])
	page = ctx.new_page()
	erros = []
	console = []
	page.on("pageerror", lambda e: erros.append(str(e)))
	page.on("console", lambda m: console.append(f"{m.type}: {m.text[:200]}"))
	page.erros = erros
	page.console = console
	return page


def rodar(pw, name):
	import frappe

	browser = pw.chromium.launch(
		executable_path=CHROME,
		args=["--no-sandbox", f"--host-resolver-rules=MAP {SITE} 127.0.0.1"],
	)
	coord, padrinho, diretor, membro = (sessao(browser, e) for e in (COORD, PADRINHO, DIRETOR, MEMBRO))

	termo_em_partes(coord)

	print("1. Coordenação envia pela casa do projeto")
	coord.goto(f"{BASE}/projetos/visao_geral")
	checa(
		"entrada abre em Meus",
		coord.locator('[data-pvg-escopo="meus"]').first.get_attribute("aria-pressed"),
		"true",
	)
	checa("cartão na entrada", coord.locator(".pvg-cartao", has_text=TITULO).count(), 1)
	checa(
		"botão Novo projeto para quem edita",
		coord.locator('a.btn-primary:has-text("Novo projeto")').count() > 0,
		True,
	)
	abrir(coord, name)
	checa("próximo passo", titulo_do_passo(coord), "Tudo pronto para enviar")
	acao(coord, "dlgEnviar", "enviar")
	esperar_toast(coord, "Enviado para aprovação")
	checa("status depois do envio", no_banco("Projeto", name, "status"), "Em aprovacao")

	print("2. Padrinho vê na entrada e pede ajustes")
	padrinho.goto(f"{BASE}/projetos/visao_geral")
	item = padrinho.locator(".pvg-atencao__item", has_text="Aprovar")
	checa("pendência 'Aprovar' para o padrinho", item.count(), 1)
	item.first.click()
	padrinho.wait_for_selector("#pjProximo")
	checa("vez do padrinho", "sua aprovação é esperada" in titulo_do_passo(padrinho), True)
	acao(
		padrinho,
		"dlgAjustes",
		"ajustes",
		depois=lambda: padrinho.fill("#pjAjustesTexto", "Inclua o orçamento da madeira."),
	)
	esperar_toast(padrinho, "Pedido enviado")
	checa("status depois do pedido", no_banco("Projeto", name, "status"), "Rascunho")

	print("3. Coordenação resolve e reenvia")
	abrir(coord, name)
	checa("ajuste aparece para a coordenação", titulo_do_passo(coord), "1 ajuste pedido")
	checa(
		"reenviar travado com ajuste aberto", coord.locator('[data-pj-abrir="dlgEnviar"]').is_disabled(), True
	)
	# Resolve e reenvia pelo termo: ele abre direto nos ajustes pedidos.
	coord.goto(f"{BASE}/projetos/cadastrar_novo_projeto?projeto={name}")
	coord.wait_for_selector("#tmTrilha")
	checa("termo abre nos ajustes", parte_visivel(coord), "ajustes")
	coord.locator("[data-resolver]").first.click()
	coord.wait_for_selector(".tm-ajustes .tm-resolvido")
	coord.locator('#tmTrilhaLista a[data-ir="revisar"]').click()
	checa("reenviar liberado no termo", coord.locator("#tmEnviar").is_disabled(), False)
	with coord.expect_navigation(timeout=15000):
		coord.locator("#tmEnviar").click()
	coord.wait_for_selector("#pjProximo")
	esperar_toast(coord, "Termo enviado")
	checa("status depois do reenvio", no_banco("Projeto", name, "status"), "Em aprovacao")

	print("4. Padrinho e diretoria aprovam")
	abrir(padrinho, name)
	acao(padrinho, "dlgAprovar", "aprovar")
	esperar_toast(padrinho, "Etapa aprovada")
	checa("padrinho espera a diretoria", titulo_do_passo(padrinho).startswith("Aguardando"), True)
	diretor.goto(f"{BASE}/projetos/aprovacao_projeto?projeto={name}")
	diretor.wait_for_selector("#pjProximo")
	checa("link antigo do WhatsApp redireciona", "/projetos/projeto?projeto=" in diretor.url, True)
	acao(diretor, "dlgAprovar", "aprovar")
	esperar_toast(diretor, "Projeto aprovado")
	checa("status depois da diretoria", no_banco("Projeto", name, "status"), "Aprovado")

	print("5. Quem só visualiza não vê ações")
	abrir(membro, name)
	checa("membro não inicia", membro.locator('[data-pj-abrir="dlgIniciar"]').count(), 0)
	checa("membro não cancela", membro.locator('[data-pj-abrir="dlgCancelar"]').count(), 0)
	membro.goto(f"{BASE}/projetos/visao_geral")
	checa(
		"membro sem 'Novo projeto' na entrada",
		membro.locator('a.btn-primary:has-text("Novo projeto")').count(),
		0,
	)

	print("6. Coordenação inicia, mexe na equipe e marca reunião")
	abrir(coord, name)
	acao(coord, "dlgIniciar", "iniciar")
	esperar_toast(coord, "Execução iniciada")
	checa("status em execução", no_banco("Projeto", name, "status"), "Em execucao")
	checa(
		"abre na aba Tarefas",
		coord.locator('#pjAbas [role="tab"][aria-selected="true"]').get_attribute("data-aba"),
		"tarefas",
	)
	coord.screenshot(path=str(SHOTS / "projetos-01-execucao.png"), full_page=True)

	abrir(coord, name, "pessoas")
	membro_linha = coord.locator(".pj-pes-linha", has_text=f"{PREFIXO} Membro")
	membro_linha.click()
	checa("linha escolhida fica marcada", membro_linha.get_attribute("aria-pressed"), "true")
	coord.locator("#pjPessoaPainel [data-pj-pessoa]").click()
	coord.wait_for_selector('#dlgPessoa [data-pj-acao="pessoa"]', state="visible")
	coord.fill("#pjPesFuncao", "Plantio e escala")
	with coord.expect_navigation():
		coord.locator('#dlgPessoa [data-pj-acao="pessoa"]').click()
	coord.wait_for_selector("#pjProximo")
	esperar_toast(coord, "Pessoa atualizada")
	checa(
		"cartão reabre com a função nova",
		"Plantio e escala" in coord.locator("#pjPessoaPainel").inner_text(),
		True,
	)
	coord.locator(".pj-pes-linha", has_text=f"{PREFIXO} Diretor").click()
	checa("quem aprova não tem 'Remover'", coord.locator("#pjPessoaPainel [data-pj-remover]").count(), 0)
	checa(
		"diretoria já recebe a avaliação (padrão)",
		coord.locator("#pjPessoaPainel [data-pj-avalia]").is_checked(),
		True,
	)
	with coord.expect_navigation():
		coord.locator("#pjPessoaPainel .pj-switch--linha").click()
	coord.wait_for_selector("#pjProximo")
	frappe.db.rollback()
	checa(
		"diretoria deixa de receber a avaliação",
		frappe.db.get_value(
			"Envolvido no Projeto", {"parent": name, "email": DIRETOR}, "participa_avaliacao"
		),
		0,
	)
	checa(
		"cartão reabre na mesma pessoa",
		f"{PREFIXO} Diretor" in coord.locator('.pj-pes-linha[aria-pressed="true"]').inner_text(),
		True,
	)
	coord.set_viewport_size(CELULAR)
	coord.locator(".pj-pes-linha", has_text=f"{PREFIXO} Membro").click()
	coord.wait_for_selector("#dlgPessoaCartao .pj-pes-cartao", state="visible")
	checa(
		"no celular o cartão abre em folha",
		coord.locator("#dlgPessoaCartao h2").inner_text(),
		f"{PREFIXO} Membro",
	)
	coord.locator("#dlgPessoaCartao > div").screenshot(path=str(SHOTS / "projetos-00-pessoa-celular.png"))
	coord.keyboard.press("Escape")
	coord.set_viewport_size(VIEWPORT)

	abrir(coord, name, "reunioes")
	coord.locator('[data-pj-reuniao=""]').click()
	coord.wait_for_selector('#dlgReuniao [data-pj-acao="reuniao"]', state="visible")
	coord.fill("#pjReuDescricao", "Planejamento do plantio")
	coord.evaluate("() => { document.getElementById('pjReuData').value = '2027-01-10T10:00'; }")
	# Pauta no editor de texto rico (Quill): negrito pelo atalho e lista pela barra.
	coord.locator("#pjReuPauta .ql-editor").click()
	coord.keyboard.type("Comprar ")
	coord.keyboard.press("Control+b")
	coord.keyboard.type("sementes")
	coord.keyboard.press("Control+b")
	coord.keyboard.press("Enter")
	coord.locator('#pjReuPauta button.ql-list[value="bullet"]').click()
	coord.keyboard.type("Dividir os canteiros")
	# Imagem pela barra: sobe como arquivo privado e entra no texto só como URL.
	from PIL import Image

	figura = SHOTS / "e2e-canteiro.png"
	Image.new("RGB", (2400, 1200), (30, 120, 60)).save(figura)
	# Dois Enter: o segundo, num item vazio, sai da lista.
	coord.keyboard.press("Enter")
	coord.keyboard.press("Enter")
	with coord.expect_file_chooser() as escolha:
		coord.locator("#pjReuPauta button.ql-image").click()
	escolha.value.set_files(str(figura))
	coord.wait_for_selector('#pjReuPauta .ql-editor img[src^="/private/files/editor-"]', timeout=15000)
	coord.screenshot(path=str(SHOTS / "projetos-reuniao-editor.png"))
	with coord.expect_navigation():
		coord.locator('#dlgReuniao [data-pj-acao="reuniao"]').click()
	coord.wait_for_selector("#pjProximo")
	checa("reunião na lista", coord.locator(".pj-reun", has_text="Planejamento do plantio").count(), 1)
	frappe.db.rollback()
	pauta = next(
		r.pauta for r in frappe.get_doc("Projeto", name).reunioes if r.descricao == "Planejamento do plantio"
	)
	import re

	imagem = re.search(r'<img src="(/private/files/editor-[^"]+\.webp)">', pauta)
	checa(
		"pauta gravada em HTML do editor",
		re.sub(r"<p><img [^>]+></p>$", "", pauta),
		"<p>Comprar <strong>sementes</strong></p><ul><li>Dividir os canteiros</li></ul>",
	)
	checa("imagem na pauta como URL privada", bool(imagem), True)
	url_imagem = imagem.group(1) if imagem else ""
	checa(
		"imagem anexada ao projeto",
		frappe.db.get_value("File", {"file_url": url_imagem}, "attached_to_name"),
		name,
	)
	checa("membro abre a imagem", membro.request.get(f"{BASE}{url_imagem}").status, 200)
	estranho = browser.new_context()
	checa("anônimo não abre a imagem", estranho.request.get(f"{BASE}{url_imagem}").status in (403, 404), True)
	estranho.close()

	print("7. Encerramento: convites e resposta pelo link")
	abrir(coord, name)
	acao(coord, "dlgEncerrar", "encerrar")
	esperar_toast(coord, "Convites de avaliação enviados")
	checa("passo de encerramento", titulo_do_passo(coord), "Encerramento: 3 passos")
	frappe.db.rollback()
	avaliacao = frappe.get_all("Avaliacao de Projeto", filters={"projeto": name}, pluck="name")[0]
	token = frappe.db.get_value(
		"Avaliacao Individual Projeto", {"parent": avaliacao, "email": MEMBRO}, "token"
	)

	anonimo = sessao(browser, None)
	anonimo.goto(f"{BASE}/projetos/avaliacao_individual?token={token}")
	anonimo.locator('input[name="resultado_projeto"][value="9"]').check(force=True)
	anonimo.locator('input[name="satisfacao_colaboracao"][value="10"]').check(force=True)
	anonimo.fill("#objetivos_atingidos", "Sim, os 6 canteiros ficaram prontos.")
	anonimo.fill("#muito_bom", "A participação das seções.")
	anonimo.fill("#pontos_melhoria", "Comprar a terra antes.")
	anonimo.click("#btnSubmitAvaliacao")
	anonimo.wait_for_selector("#avSucesso:not([hidden])")
	checa(
		"resposta gravada",
		no_banco("Avaliacao Individual Projeto", {"token": token}, "avaliacao_concluida"),
		1,
	)
	no_celular(anonimo, "projetos-02-avaliacao-enviada-celular.png", "avaliação individual")

	print("8. Concluir com aviso e editar a avaliação geral depois")
	abrir(coord, name, "avaliacao")
	checa("média vem do servidor", coord.locator(".pj-kpi-v").first.inner_text().startswith("9,0"), True)
	coord.locator("[data-pj-concluir]").click()
	coord.wait_for_selector('#dlgConcluir [data-pj-acao="concluir"]', state="visible")
	checa(
		"aviso de avaliação incompleta",
		"Ainda faltam" in coord.locator("#pjConcluirTexto").inner_text(),
		True,
	)
	with coord.expect_navigation():
		coord.locator('#dlgConcluir [data-pj-acao="concluir"]').click()
	coord.wait_for_selector("#pjProximo")
	checa("status concluído", no_banco("Projeto", name, "status"), "Concluido")

	abrir(coord, name, "avaliacao")
	coord.fill("#av-maior_aprendizado_gerado", "Planejar as compras com antecedência.")
	with coord.expect_navigation():
		coord.click("#pjSalvarAvaliacao")
	coord.wait_for_selector("#pjProximo")
	checa(
		"avaliação geral editável depois de concluído",
		no_banco("Avaliacao de Projeto", avaliacao, "maior_aprendizado_gerado"),
		"Planejar as compras com antecedência.",
	)

	abrir(coord, name, "historico")
	historico = coord.locator(".pj-tempo").inner_text()
	for marco in (
		"Projeto concluído",
		"Encerramento iniciado",
		"Execução iniciada",
		"Projeto aprovado",
		"pediu ajustes",
		"Reenviado",
	):
		checa(f"histórico tem '{marco}'", marco in historico, True)
	coord.screenshot(path=str(SHOTS / "projetos-03-historico.png"), full_page=True)
	no_celular(coord, "projetos-04-historico-celular.png", "casa do projeto")

	coord.goto(f"{BASE}/projetos/visao_geral")
	no_celular(coord, "projetos-05-entrada-celular.png", "entrada")

	for rotulo, page in (
		("coord", coord),
		("padrinho", padrinho),
		("diretor", diretor),
		("membro", membro),
		("anônimo", anonimo),
	):
		checa(f"sem erro de JS ({rotulo})", page.erros, [])
	browser.close()


def main():
	import frappe

	frappe.init(site=SITE, sites_path=f"{BENCH}/sites")
	frappe.connect()
	frappe.set_user("Administrator")
	SHOTS.mkdir(exist_ok=True)

	from playwright.sync_api import sync_playwright

	if frappe.db.get_single_value("Configuracoes WhatsApp", "habilitar_integracao"):
		sys.exit("A integração de WhatsApp está ligada: este teste mandaria mensagens. Abortado.")
	drive_antes = frappe.db.get_single_value("Configuracoes de Projetos", "habilitar_pastas_projetos_drive")
	mute_antes = frappe.conf.get("mute_emails")
	frappe.db.set_single_value("Configuracoes de Projetos", "habilitar_pastas_projetos_drive", 0)
	frappe.db.commit()
	config_do_site("mute_emails", 1)
	limpar()
	try:
		name = semear()
		with sync_playwright() as pw:
			rodar(pw, name)
	finally:
		limpar()
		config_do_site("mute_emails", mute_antes)
		frappe.db.set_single_value(
			"Configuracoes de Projetos", "habilitar_pastas_projetos_drive", drive_antes or 0
		)
		frappe.db.commit()
		frappe.destroy()

	if falhas:
		print("\nFALHAS:")
		for falha in falhas:
			print(f"  - {falha}")
		sys.exit(1)
	print("\nOK")


if __name__ == "__main__":
	main()
