"""Validação ponta a ponta dos ofícios (reformulação: modelos, destinatário, emissão).

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_oficios.py \
        [--prints DIR] [--pdf ARQUIVO] [--so cenario1,cenario2]

Cobre, com uma coordenadora sem papel do calendário:
  - aba Ofícios da atividade vazia → "Novo ofício" → escolha do modelo com o vínculo marcado,
    busca de modelo;
  - elaboração: quantidades da atividade como sugestão, nome de seção nunca no texto,
    destinatário com pronome (saudação "Senhora Comandante,"), "Solicitar apoio" trocando o
    assunto e segurando a emissão até dizer o quê, quantidade alterada e "usar da atividade",
    troca de modelo guardando destinatário e campos, salvar, anexar;
  - emissão: diálogo com o próximo número, ofício congelado, PDF baixado;
  - Google Docs em processo, com o cliente simulado;
  - lista: situação, filtro e busca; duplicar (rascunho sem número) e cancelar com motivo;
  - celular: Preencher/Prévia e a barra de ações acima da navegação do portal;
  - edição livre na folha (desktop e celular): "Editar o texto", digitar e formatar no papel,
    o formulário mudando cabeçalho e assinaturas sem mexer no corpo, "Restaurar sugerido"
    pedindo confirmação, troca de modelo mantendo o texto e gerando o do novo modelo (com
    "Desfazer"), emissão com o texto editado congelado; `selecao()`/`substituirSelecao()`
    do `gris.editor`;
  - assistente de IA (desktop e celular), com Axon falso: pedido sobre o texto inteiro com o
    ofício orientado (aplicar passa para Livre e oferece "Desfazer"), descartar, melhorar um
    trecho selecionado e aplicar (Ctrl+Z desfaz), trecho que mudou antes da sugestão chegar,
    "O que está faltando" com atalho para o campo, sugerir assunto; nada de telefone ou e-mail
    no que vai para o modelo; sem acesso à IA o botão não aparece;
  - papel Ofícios cria ofício sem atividade; a coordenadora não tem essa opção;
  - quem não pode: sem papel recebe 403; outra coordenadora não abre nem baixa o ofício.

O assistente nunca chama o Axon real: os workers do dev.gris estão de pé e rodariam o job com a
configuração real, então o navegador não chega ao `assistir` do servidor. O roteiro atende
esse pedido no próprio processo (o mesmo `api.assistir`, com o enqueue desligado) e roda o job
com o `_post` do Axon simulado; `status_da_sugestao` vai ao servidor de verdade. Da
configuração real só muda `axon_assistant_oficio` (apontado para um assistant de teste) e
volta ao que era no fim; o uso de LLM e as sugestões apagados são só os deste roteiro.

Nada vai para o Google, o WhatsApp ou o e-mail. Dados fictícios ("Exemplo"), apagados no fim;
o contador de números do ano volta ao que era. Os dados reais da UEL que a folha mostra são
trocados por "Exemplo" no navegador antes de cada print, e a conferência recusa o print se
sobrar algum.
"""

import base64
import json
import pathlib
import re
import sys
from unittest.mock import MagicMock, patch

CHROME = "/workspace/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome"
BASE = "http://dev.gris"
SITE = "dev.gris"
DOMINIO = "e2e-oficios.teste.gris"
MARCA = "e2eofc"
SECOES = (("Tropa Exemplo", "Escoteiro"), ("Clã Exemplo", "Pioneiro"))

PRESIDENTE = "Diretora Presidente Exemplo"
ASSISTANT_E2E = "e2e-oficio-assistente"
PAPEL_IA = "Usuário Assistente IA"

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
UEL_EXEMPLO["dados"] = " · ".join(
	(f"CNPJ {UEL_EXEMPLO['cnpj']}", UEL_EXEMPLO["endereco"], UEL_EXEMPLO["cidade_uf"])
)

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

	from gris.api.oficios.documento import dados_da_uel

	uel = dados_da_uel()
	pares = {uel[k]: UEL_EXEMPLO[k] for k in ("nome", "numeral", "cnpj", "endereco", "cidade_uf", "cidade")}
	# A apresentação institucional é texto livre da configuração: traz o nome completo e o
	# CNPJ do grupo como foram digitados, que podem não bater com a Definição da UEL.
	config = frappe.db.get_singles_dict("Configuracoes de Oficios")
	textos = " ".join(str(config.get(k) or "") for k in ("apresentacao_completa", "apresentacao_resumida"))
	for cnpj in re.findall(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", textos):
		pares[cnpj] = UEL_EXEMPLO["cnpj"]
	for nome in re.findall(r"Grupo Escoteiro [A-ZÀ-Ú][^,.;]*", textos):
		pares[nome.strip()] = UEL_EXEMPLO["nome"]
	# Lei de utilidade pública e ano de fundação também identificam o grupo.
	for lei in re.findall(r"Lei [^,.;]*?n[º°o]\s*[\d.]+(?:, de \d{1,2}º? de \w+ de \d{4})?", textos):
		pares[lei] = "Lei Municipal nº 0000, de 1º de janeiro de 2000"
	for desde in re.findall(r"desde \d{4}", textos):
		pares[desde] = "desde 1950"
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
	"""Lotação de presidente começando hoje (a mais recente vence): é quem assina por padrão.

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
	papel_ia = frappe.db.get_single_value("Configuracoes LLM", "axon_papel_usuarios") or PAPEL_IA
	# Com o papel de IA, o hook do User enfileiraria a conta no Axon real (os workers do
	# dev.gris rodam): a sincronização fica desligada só aqui.
	with patch("gris.api.llm.contas.agendar_sincronizacao"):
		coord_user = _usuario(f"coordenadora@{DOMINIO}", "Marina", (papel_ia,))
	# O assistente só aparece com o assistant "oficio" configurado: um de teste, nunca chamado
	# de verdade (ver `AtenderAssistir`).
	frappe.get_doc({"doctype": "Assistant Axon", "assistant": ASSISTANT_E2E, "ativo": 1}).insert(
		ignore_permissions=True
	)
	frappe.db.set_single_value("Configuracoes LLM", "axon_assistant_oficio", ASSISTANT_E2E)
	outra_user = _usuario(f"outra@{DOMINIO}")
	sem_papel = _usuario(f"sem-papel@{DOMINIO}")
	dos_oficios = _usuario(f"oficios@{DOMINIO}", "Rafaela", ("Oficios",))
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
		"dos_oficios": dos_oficios,
	}


def guardar_estado_inicial():
	import frappe
	from frappe.utils import getdate

	chave = f"OFICIO-{getdate().year}"
	linha = frappe.db.sql("select `current` from `tabSeries` where name = %s", (chave,))
	estado_inicial["serie"] = (chave, linha[0][0] if linha else None)
	estado_inicial["assistant_oficio"] = frappe.db.get_single_value(
		"Configuracoes LLM", "axon_assistant_oficio"
	)
	estado_inicial["usos"] = frappe.db.count("Uso de LLM", {"usuario": ["not like", f"%@{DOMINIO}"]})


def limpar():
	import frappe

	frappe.db.rollback()
	frappe.set_user("Administrator")
	atividades = frappe.get_all("Calendario", filters={"id": ["like", f"{MARCA}-%"]}, pluck="name")
	# Pela atividade e por quem elaborou: o ofício sem atividade também é deste roteiro.
	oficios = set(frappe.get_all("Oficio", filters={"atividade": ["in", atividades or [""]]}, pluck="name"))
	oficios |= set(
		frappe.get_all("Oficio", filters={"elaborado_por": ["like", f"%@{DOMINIO}"]}, pluck="name")
	)
	for oficio in oficios:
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
	# Só o que este roteiro criou: o dev.gris usa o Axon real, com uso real de outras pessoas.
	frappe.db.delete("Sugestao de Oficio", {"usuario": ["like", f"%@{DOMINIO}"]})
	frappe.db.delete("Uso de LLM", {"usuario": ["like", f"%@{DOMINIO}"]})
	if "assistant_oficio" in estado_inicial:
		frappe.db.set_single_value(
			"Configuracoes LLM", "axon_assistant_oficio", estado_inicial["assistant_oficio"] or ""
		)
	elif frappe.db.get_single_value("Configuracoes LLM", "axon_assistant_oficio") == ASSISTANT_E2E:
		frappe.db.set_single_value("Configuracoes LLM", "axon_assistant_oficio", "")
	if frappe.db.exists("Assistant Axon", ASSISTANT_E2E):
		frappe.delete_doc("Assistant Axon", ASSISTANT_E2E, force=True, ignore_permissions=True)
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
		# Sair com rascunho não salvo pergunta; o roteiro sempre aceita.
		self.page.on("dialog", lambda d: d.accept())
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
			"() => document.querySelectorAll('input, textarea, [contenteditable]')"
			".forEach((e) => (e.spellcheck = false))"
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
			# Barra do topo e folha são sticky: no print de um elemento mais alto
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


def _montou(page, acao):
	"""Faz a ação e espera a folha voltar do servidor."""
	with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
		acao()
	page.wait_for_timeout(250)


def _escolher(page, select_id, texto):
	"""Select do Basecoat: abre o gatilho e clica a opção pelo texto."""
	page.locator(f"#{select_id} > button").click()
	page.locator(f"#{select_id} [role=option]", has_text=texto).first.click()


def _campo(page, chave):
	return page.locator(f'[data-campo="{chave}"] input, [data-campo="{chave}"] textarea').first


def _abrir_bloco(page, bloco):
	detalhes = page.locator(f"#ofp-bloco-{bloco}")
	if detalhes.get_attribute("open") is None:
		detalhes.locator("> summary").click()


# ---------------------------------------------------------------------------
# Cenários
# ---------------------------------------------------------------------------


def elaborar_e_emitir(t, ctx):
	print("\n[coordenadora] da aba da atividade até a emissão")
	page = t.page
	t.abrir(f"/calendario/atividades/{ctx['acampamento']}?aba=oficios")
	verdade(
		"aba vazia com Novo ofício", page.locator("#atv-oficios .empty a", has_text="Novo ofício").count()
	)
	page.locator("#atv-oficios .empty a", has_text="Novo ofício").click()
	page.wait_for_selector(".ofp-modelo", timeout=20000)
	verdade("vínculo com a atividade marcado", "Acampamento de Outono" in page.inner_text(".ofp-vinculo"))
	verdade("coordenadora não tira o vínculo", page.locator(".ofp-vinculo a", has_text="tirar").count() == 0)
	t.foto("01-escolher-modelo")
	page.fill("#ofp-busca-modelo", "bombeiros")
	checa("busca de modelo: um resultado", page.locator(".ofp-modelo:visible").count(), 1)
	page.locator(".ofp-modelo", has_text="Comunicação ao Corpo de Bombeiros").click()
	page.wait_for_selector("#ofp-form [data-campo=qtd_jovens]", timeout=20000)

	checa("crianças e jovens pela lista", _campo(page, "qtd_jovens").input_value(), "3")
	checa("adultos pela lista", _campo(page, "qtd_adultos").input_value(), "3")
	folha = page.inner_text("#ofp-folha")
	for secao, _ramo in SECOES:
		verdade(f"seção {secao} fora do texto", secao not in folha)
	verdade("público por faixa etária", "anos" in folha)

	_montou(page, lambda: page.fill("#ofp-d-nome", "Paula Exemplo"))
	_escolher(page, "ofp-tratamento", "Senhora")
	page.wait_for_timeout(600)
	page.fill("#ofp-d-cargo", "Comandante")
	_montou(page, lambda: page.fill("#ofp-d-entidade", "Grupamento de Bombeiros Exemplo"))
	checa("saudação pelo pronome", page.input_value("#ofp-saudacao"), "Senhora Comandante,")

	_montou(page, lambda: page.locator("[data-campo=solicitar_apoio] .switch").click())
	verdade("apoio troca o assunto", page.input_value("#ofp-assunto").endswith("e solicitação de apoio"))
	verdade("apoio sem texto vira pendência", page.locator("#ofp-pendencias:not([hidden])").count())
	_montou(page, lambda: _campo(page, "apoio").fill("uma vistoria prévia da área de camping"))
	verdade("pendência resolvida", page.locator("#ofp-pendencias[hidden]").count())

	_montou(page, lambda: _campo(page, "qtd_jovens").fill("5"))
	verdade(
		"quantidade alterada marcada", page.locator("[data-campo=qtd_jovens].ofp-campo--alterado").count()
	)
	_montou(page, lambda: page.locator("[data-restaurar-campo=qtd_jovens]").click())
	checa("voltar à quantidade da atividade", _campo(page, "qtd_jovens").input_value(), "3")

	_montou(page, lambda: _escolher(page, "ofp-modelo", "Solicitação de doação"))
	checa(
		"troca de modelo guarda a entidade",
		page.input_value("#ofp-d-entidade"),
		"Grupamento de Bombeiros Exemplo",
	)
	_montou(page, lambda: _escolher(page, "ofp-modelo", "Comunicação ao Corpo de Bombeiros"))
	checa(
		"volta ao modelo com o apoio guardado",
		_campo(page, "apoio").input_value(),
		"uma vistoria prévia da área de camping",
	)
	t.foto("02-elaborar")

	with page.expect_navigation(timeout=20000):
		page.locator("#ofp-acoes [data-acao=salvar]").click()
	page.wait_for_selector("#ofp-form", timeout=20000)
	ctx["oficio"] = page.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
	frappe = _banco()
	doc = frappe.get_doc("Oficio", ctx["oficio"])
	checa("rascunho salvo sem número", (doc.status, doc.numero or ""), ("Rascunho", ""))
	checa("assinatura padrão: presidente", [s.nome for s in doc.signatarios], ["Diretora Presidente Exemplo"])

	_abrir_bloco(page, "anexos")
	with page.expect_response(lambda r: "oficios.api.anexar" in r.url, timeout=20000):
		page.set_input_files(
			"#ofp-arquivo",
			files=[{"name": "mapa-do-local.txt", "mimeType": "text/plain", "buffer": b"mapa exemplo"}],
		)
	page.wait_for_timeout(1200)
	verdade("anexo listado na folha", "mapa-do-local.txt" in page.inner_text("#ofp-folha"))

	_banco()
	from gris.api.oficios import numeracao

	esperado = numeracao.proximo_numero()
	page.locator("#ofp-acoes [data-acao=emitir]").click()
	page.wait_for_selector("#ofp-dlg-emitir[open] #ofp-confirmar-emitir", timeout=15000)
	checa("diálogo mostra o próximo número", page.inner_text("#ofp-emitir-numero"), esperado)
	verdade("emitir liberado", page.locator("#ofp-confirmar-emitir").is_enabled())
	page.wait_for_timeout(300)
	t.foto("03-emitir", "tela")
	with page.expect_navigation(timeout=90000):
		page.locator("#ofp-confirmar-emitir").click()
	page.wait_for_selector(".ofp-ficha", timeout=20000)
	checa("título com o número", page.inner_text("#ofp-titulo"), f"Ofício nº {esperado}")
	doc = _banco().get_doc("Oficio", ctx["oficio"])
	checa("emitido com o número", (doc.status, doc.numero), ("Emitido", esperado))
	verdade("PDF guardado", doc.pdf)
	ctx["numero"] = esperado
	t.foto("04-emitido")
	href = page.locator("a[download]", has_text="Baixar PDF").get_attribute("href")
	pdf = page.request.get(f"{BASE}{href}")
	checa("PDF HTTP", pdf.status, 200)
	verdade("PDF baixado", pdf.body()[:4] == b"%PDF")


def google_simulado(ctx):
	"""O ofício emitido no Google Docs, em processo e com o Drive simulado."""
	print("\n[Google Docs] cópia editável, com o cliente simulado")
	from gris.api.google_workspace import oficio_drive
	from gris.api.oficios import api

	frappe = _banco()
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
			r = api.exportar_google_docs(ctx["oficio"])
		frappe.db.commit()
	finally:
		frappe.set_user("Administrator")
	checa("Google Docs (Drive simulado)", r.get("ok"), True)


def lista_duplicar_e_cancelar(t, ctx):
	print("\n[coordenadora] lista, duplicar e cancelar")
	page = t.page
	t.abrir(f"/administracao/oficios?atividade={ctx['acampamento']}")
	linha = page.locator("tr[data-busca]", has_text=ctx["numero"])
	checa("lista: ofício emitido", linha.count(), 1)
	verdade("lista: situação Emitido", "Emitido" in linha.inner_text())
	page.fill("#ofs-busca", "bombeiros")
	checa("lista: busca pelo destinatário", page.locator("tr[data-busca]:visible").count(), 1)
	t.foto("05-lista")

	t.abrir(f"/administracao/oficios/{ctx['oficio']}")
	with page.expect_navigation(timeout=20000):
		page.locator("[data-acao=duplicar]").click()
	page.wait_for_selector("#ofp-form", timeout=20000)
	ctx["duplicado"] = page.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
	doc = _banco().get_doc("Oficio", ctx["duplicado"])
	checa("duplicado: rascunho sem número", (doc.status, doc.numero or ""), ("Rascunho", ""))
	checa("duplicado: mesmo destinatário", doc.destinatario_entidade, "Grupamento de Bombeiros Exemplo")

	t.abrir(f"/administracao/oficios/{ctx['oficio']}")
	page.locator("[data-acao=cancelar]").click()
	page.wait_for_selector("#ofp-dlg-cancelar[open] #ofp-motivo", timeout=10000)
	page.fill("#ofp-motivo", "atividade adiada")
	with page.expect_navigation(timeout=20000):
		page.locator("#ofp-confirmar-cancelar").click()
	doc = _banco().get_doc("Oficio", ctx["oficio"])
	checa("cancelado guarda o número", (doc.status, doc.numero), ("Cancelado", ctx["numero"]))
	checa("motivo guardado", doc.motivo_cancelamento, "atividade adiada")


def no_celular(t, ctx):
	print("\n[coordenadora] celular")
	page = t.page
	t.abrir(f"/administracao/oficios/{ctx['duplicado']}")
	page.wait_for_selector("#ofp-form", timeout=20000)
	checa(
		"celular: sem rolagem lateral",
		page.evaluate("document.documentElement.scrollWidth"),
		CELULAR["width"],
	)
	barra = page.locator(".ofp-barra").bounding_box()
	nav = page.locator(".bottom-bar").bounding_box() if page.locator(".bottom-bar").count() else None
	if nav:
		verdade("barra de ações acima da navegação", barra["y"] + barra["height"] <= nav["y"])
	t.foto("06-celular-preencher", "tela")
	page.locator("[data-ver=previa]").click()
	page.wait_for_timeout(300)
	verdade("prévia visível", page.locator("#ofp-folha").is_visible())
	verdade("formulário escondido", not page.locator("#ofp-form").is_visible())
	t.foto("07-celular-previa", "tela")


FRASE_LIVRE = "Pedimos atenção especial ao horário da fogueira"


def _corpo_da_folha(page):
	return page.inner_text("#ofp-moldura .ofp-editor-corpo .ql-editor")


def _digitar_no_fim(page, texto, italico=""):
	"""Escreve no fim do corpo, na folha, como a pessoa: clique, Ctrl+End e teclado."""
	page.locator("#ofp-moldura .ofp-editor-corpo .ql-editor").click()
	page.keyboard.press("Control+End")
	with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
		page.keyboard.press("Enter")
		page.keyboard.type(texto)
		if italico:
			page.keyboard.press("Control+i")
			page.keyboard.type(italico)
			page.keyboard.press("Control+i")
		page.keyboard.type(".")
	page.wait_for_timeout(300)


def edicao_livre(t, ctx):
	"""Editar na folha, mudar o formulário, restaurar, trocar o modelo e emitir."""
	celular = t.celular
	print(f"\n[coordenadora] edição livre na folha ({'celular' if celular else 'desktop'})")
	page = t.page
	t.abrir(f"/administracao/oficios/novo?modelo=corpo_de_bombeiros&atividade={ctx['acampamento']}")
	page.wait_for_selector("#ofp-form [data-campo=qtd_jovens]", timeout=20000)
	_montou(page, lambda: page.fill("#ofp-d-nome", "Paula Exemplo"))
	_montou(page, lambda: page.fill("#ofp-d-entidade", "Grupamento de Bombeiros Exemplo"))
	_montou(page, lambda: _campo(page, "condicoes_local").fill("área de camping gramada e açude"))
	verdade("orientado: sem faixa", page.locator("#ofp-faixa-livre[hidden]").count())
	if celular:
		page.locator("[data-ver=previa]").click()
	verdade("orientado: Editar o texto", page.locator("[data-texto=editar]").is_visible())

	_montou(page, lambda: page.locator("[data-texto=editar]").click())
	page.wait_for_selector("#ofp-moldura .ofp-editor-corpo .ql-editor", timeout=20000)
	verdade("livre: barra do editor acima da folha", page.locator("#ofp-barra-editor .ql-bold").is_visible())
	verdade("livre: texto sugerido no editor", "área de camping gramada" in _corpo_da_folha(page).lower())
	checa(
		"livre: encerramento na folha",
		page.inner_text("#ofp-moldura .ofp-editor-encerramento .ql-editor").strip(),
		"Atenciosamente,",
	)
	_digitar_no_fim(page, f"{FRASE_LIVRE} ", "no sábado")
	verdade(
		"livre: itálico na folha", page.locator("#ofp-moldura .ql-editor em", has_text="no sábado").count()
	)
	if celular:
		checa(
			"celular: sem rolagem lateral no modo livre",
			page.evaluate("document.documentElement.scrollWidth"),
			CELULAR["width"],
		)
		t.foto("11-celular-livre", "tela")
		page.locator("[data-ver=preencher]").click()
	verdade("livre: faixa no formulário", page.locator("#ofp-faixa-livre:not([hidden])").count())

	# O formulário muda o destinatário e as assinaturas; o corpo fica.
	_montou(page, lambda: page.fill("#ofp-d-nome", "Renata Exemplo"))
	_montou(page, lambda: _campo(page, "condicoes_local").fill("trilha longa com travessia de rio"))
	if celular:
		page.locator("[data-ver=previa]").click()
	folha = page.inner_text("#ofp-folha")
	verdade("livre: destinatário novo na folha", "Renata Exemplo" in folha)
	verdade("livre: corpo não segue o formulário", "travessia de rio" not in folha)
	verdade("livre: edição preservada", FRASE_LIVRE in _corpo_da_folha(page))
	if not celular:
		t.foto("08-livre")

	# Restaurar pede confirmação; "Manter meu texto" não mexe em nada.
	page.locator("[data-texto=restaurar]").click()
	page.wait_for_selector("#ofp-dlg-texto[open] #ofp-confirmar-texto", timeout=15000)
	checa("restaurar: título", page.inner_text("#ofp-dlg-texto-titulo"), "Restaurar o texto sugerido?")
	if not celular:
		t.foto("09-restaurar", "tela")
	page.locator("#ofp-dlg-texto [data-fechar]", has_text="Manter meu texto").click()
	verdade("restaurar cancelado: texto fica", FRASE_LIVRE in _corpo_da_folha(page))

	# Troca de modelo com o texto editado: mantém.
	if celular:
		page.locator("[data-ver=preencher]").click()
	_escolher(page, "ofp-modelo", "Comunicação à segurança pública")
	page.wait_for_selector("#ofp-dlg-modelo[open] #ofp-confirmar-modelo", timeout=15000)
	verdade("troca: título com o modelo", "segurança pública" in page.inner_text("#ofp-dlg-modelo-titulo"))
	t.foto("10-trocar-modelo" if not celular else "12-celular-trocar-modelo", "tela")
	_montou(page, lambda: page.locator("#ofp-confirmar-modelo").click())
	if celular:
		page.locator("[data-ver=previa]").click()
	verdade("troca mantendo: texto fica", FRASE_LIVRE in _corpo_da_folha(page))
	verdade("troca mantendo: modelo novo", "segurança pública" in page.inner_text("#ofp-subtitulo").lower())

	# Troca gerando o texto do novo modelo, e desfazer.
	if celular:
		page.locator("[data-ver=preencher]").click()
	_escolher(page, "ofp-modelo", "Comunicação ao Corpo de Bombeiros")
	page.wait_for_selector("#ofp-dlg-modelo[open] #ofp-confirmar-modelo", timeout=15000)
	page.locator('#ofp-dlg-modelo input[value="gerar"]').check()
	_montou(page, lambda: page.locator("#ofp-confirmar-modelo").click())
	page.wait_for_timeout(300)
	verdade("troca gerando: orientado de novo", page.locator("#ofp-faixa-livre[hidden]").count())
	verdade(
		"troca gerando: corpo do modelo segue o formulário",
		"travessia de rio" in page.inner_text("#ofp-folha"),
	)
	verdade("troca gerando: Desfazer", page.locator("#ofp-desfazer:not([hidden])").count())
	if celular:
		page.locator("[data-ver=previa]").click()
	_montou(page, lambda: page.locator("[data-texto=desfazer]").click())
	page.wait_for_selector("#ofp-moldura .ofp-editor-corpo .ql-editor", timeout=20000)
	verdade("desfazer: texto editado de volta", FRASE_LIVRE in _corpo_da_folha(page))
	verdade("desfazer: modelo continua o novo", "Corpo de Bombeiros" in page.inner_text("#ofp-subtitulo"))

	# Salvar e emitir: o texto editado é o que fica congelado.
	acoes = ".ofp-barra" if celular else "#ofp-acoes"
	with page.expect_navigation(timeout=20000):
		page.locator(f"{acoes} [data-acao=salvar]").click()
	if celular:
		page.wait_for_selector("[data-ver=previa]", timeout=20000).click()
	page.wait_for_selector("#ofp-moldura .ofp-editor-corpo .ql-editor", timeout=20000)
	nome = page.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
	doc = _banco().get_doc("Oficio", nome)
	checa("salvo no modo Livre", doc.modo, "Livre")
	verdade("corpo salvo com a edição e o itálico", f"{FRASE_LIVRE} _no sábado_." in doc.corpo)
	verdade("recarregado: edição na folha", FRASE_LIVRE in _corpo_da_folha(page))
	page.locator(f"{acoes} [data-acao=emitir]").click()
	page.wait_for_selector("#ofp-dlg-emitir[open] #ofp-confirmar-emitir", timeout=15000)
	verdade("emitir liberado no livre", page.locator("#ofp-confirmar-emitir").is_enabled())
	with page.expect_navigation(timeout=90000):
		page.locator("#ofp-confirmar-emitir").click()
	page.wait_for_selector(".ofp-ficha", timeout=20000)
	doc = _banco().get_doc("Oficio", nome)
	checa("livre: emitido", doc.status, "Emitido")
	verdade("livre: congelado com a edição", FRASE_LIVRE in json.loads(doc.documento_emitido)["corpo"])
	verdade(
		"livre: folha emitida com itálico",
		page.locator(".ofp-previa--emitido em", has_text="no sábado").count(),
	)
	if not celular:
		t.foto("13-livre-emitido")


def selecao_do_editor(t, ctx):
	"""`gris.editor.selecao()` e `substituirSelecao()` num editor solto da própria página."""
	print("\n[gris.editor] seleção e substituição")
	page = t.page
	t.abrir(f"/administracao/oficios/novo?modelo=corpo_de_bombeiros&atividade={ctx['acampamento']}")
	page.wait_for_selector("#ofp-form", timeout=20000)
	r = page.evaluate(
		"""async () => {
			const host = document.createElement("div");
			document.body.appendChild(host);
			const ed = await gris.editor.create(host, {
				formato: "markdown",
				initialValue: "Primeira frase do texto.\\n\\nSegunda frase aqui.",
			});
			const semNada = ed.selecao();
			ed.quill.setSelection(9, 5);
			const sel = ed.selecao();
			ed.quill.blur();
			const depoisDoBlur = ed.selecao();
			const novo = ed.substituirSelecao("frase **forte**");
			const md = ed.getMarkdown();
			ed.quill.history.undo();
			const desfeito = ed.getMarkdown();
			host.remove();
			return { semNada, sel, depoisDoBlur, novo, md, desfeito };
		}"""
	)
	checa("seleção vazia", r["semNada"], None)
	checa("seleção: texto", r["sel"]["texto"], "frase")
	checa("seleção: markdown", r["sel"]["markdown"], "frase")
	checa("seleção guardada depois do blur", (r["depoisDoBlur"] or {}).get("indice"), 9)
	checa("substituir: intervalo novo", r["novo"], {"indice": 9, "tamanho": 11})
	checa(
		"substituir: no meio da linha", r["md"], "Primeira frase **forte** do texto.\n\nSegunda frase aqui."
	)
	checa("substituir: desfaz", r["desfeito"], "Primeira frase do texto.\n\nSegunda frase aqui.")


# ---------------------------------------------------------------------------
# Assistente de IA (Axon falso)
# ---------------------------------------------------------------------------

FRASE_DO_TRECHO = "contaremos com dois extintores"

RESPOSTAS_DO_AXON = {
	"formal": (
		"Comunicamos a Vossa Senhoria a realização do Acampamento de Outono, de 13 a 15 de março "
		"de 2027, no Sítio Recanto Exemplo.\n\nA chegada do grupo está prevista para "
		"[completar: horário de chegada], e o local dispõe de área de camping gramada e açude."
	),
	"simplificar": "Faremos um acampamento de 13 a 15 de março de 2027.",
	"resumir": "Acampamento de Outono, de 13 a 15 de março de 2027, no Sítio Recanto Exemplo.",
	"melhorar": "a estrutura de segurança contará com dois extintores de incêndio",
	"corrigir": "contaremos com dois extintores, revisados",
	"faltando": (
		"- **Horário de chegada e de saída** — Os bombeiros costumam pedir; o calendário não traz. "
		"(campo: quando)\n"
		"- Contato no local durante a atividade — Nenhum telefone aparece no texto.\n"
		"- Como a fogueira será controlada — O texto cita a fogueira sem dizer como. "
		"(campo: condicoes_local)"
	),
	"assunto": "Assunto: Comunicação de acampamento e pedido de orientação técnica.",
}


class AxonFalso:
	"""Responde no lugar do Axon e guarda o que o Gris mandou."""

	def __init__(self):
		self.pedidos = []

	def __call__(self, cfg, caminho, *, chave, payload, extras=None, stream=False, timeout=None):
		from gris.api.oficios import assistente
		from gris.tests.llm_apoio import resposta_axon

		self.pedidos.append({"caminho": caminho, "payload": payload})
		mensagens = "\n".join(m["content"] for m in payload["messages"])
		acao = next(
			(chave for chave, a in assistente.ACOES.items() if f"PEDIDO:\n{a.instrucao}" in mensagens),
			"melhorar",
		)
		return resposta_axon(RESPOSTAS_DO_AXON.get(acao, "Texto do assistente."))


class AtenderAssistir:
	"""O navegador pede `assistir`; quem atende é este processo, com o enqueue desligado.

	O handler da rota roda num greenlet do Playwright, sem o `frappe.local` do roteiro: ele só
	guarda o pedido, e `proximo` o atende no fluxo principal (a requisição espera até lá).
	"""

	def __init__(self, page, usuario):
		self.usuario = usuario
		self.pendentes = []
		self.nomes = []
		self.page = page
		page.route("**/api/method/gris.api.oficios.api.assistir", lambda route: self.pendentes.append(route))

	def proximo(self):
		from gris.api.oficios import api as api_oficios

		for _ in range(150):
			if self.pendentes:
				break
			self.page.wait_for_timeout(100)
		else:
			raise AssertionError("o navegador não pediu a sugestão")
		route = self.pendentes.pop(0)
		corpo = route.request.post_data_json or {}
		frappe = _banco()
		try:
			frappe.set_user(self.usuario)
			with patch("frappe.enqueue"):
				r = api_oficios.assistir(
					corpo.get("acao"), corpo.get("dados") or {}, corpo.get("trecho") or ""
				)
			frappe.db.commit()
		except Exception as erro:
			frappe.db.rollback()
			mensagem = json.dumps([json.dumps({"message": str(erro)})])
			route.fulfill(
				status=417, content_type="application/json", body=json.dumps({"_server_messages": mensagem})
			)
			raise
		finally:
			frappe.set_user("Administrator")
		route.fulfill(status=200, content_type="application/json", body=json.dumps({"message": r}))
		self.nomes.append(r["nome"])
		return r["nome"]


def _gerar(axon, nome):
	"""O job da sugestão, como o worker rodaria, com o Axon falso."""
	from gris.api.oficios import assistente

	frappe = _banco()
	with patch("gris.api.llm.providers.axon._post", side_effect=axon):
		assistente.gerar_sugestao(nome)
	frappe.db.commit()


def _pedir_e_gerar(page, fila, axon, acao, foto_espera=None):
	page.locator(f'#ofp-ia [data-ia-acao="{acao}"]').click()
	nome = fila.proximo()
	page.wait_for_selector("#ofp-ia-espera:not([hidden])", timeout=10000)
	if foto_espera:
		foto_espera()
	_gerar(axon, nome)
	page.wait_for_selector(
		"#ofp-ia-sugestao:not([hidden]), #ofp-ia-lista:not([hidden]), #ofp-ia-aviso:not([hidden])",
		timeout=20000,
	)
	page.wait_for_timeout(200)
	return nome


def _selecionar_no_editor(page, frase):
	"""Seleciona a frase no corpo da folha pelo Quill, como um arrastar do mouse."""
	return page.evaluate(
		"""(frase) => {
			const q = grisEditorLibs.Quill.find(document.querySelector('#ofp-moldura .ofp-editor-corpo .ql-container'));
			const i = q.getText().indexOf(frase);
			if (i < 0) return -1;
			q.focus();
			q.setSelection(i, frase.length, 'user');
			return i;
		}""",
		frase,
	)


def _abrir_painel(page):
	if page.locator("#ofp-ia[hidden]").count():
		page.locator("[data-ia=abrir]").click()
	page.wait_for_selector("#ofp-ia:not([hidden])", timeout=10000)


def assistente_ia(t, ctx):
	celular = t.celular
	print(f"\n[coordenadora] assistente de IA ({'celular' if celular else 'desktop'})")
	page = t.page
	fila, axon = AtenderAssistir(page, ctx["coord_user"]), AxonFalso()
	t.abrir(f"/administracao/oficios/novo?modelo=corpo_de_bombeiros&atividade={ctx['acampamento']}")
	page.wait_for_selector("#ofp-form [data-campo=qtd_jovens]", timeout=20000)
	_montou(page, lambda: page.fill("#ofp-d-nome", "Paula Exemplo"))
	page.locator("summary", has_text="E-mail e endereço").click()
	_montou(page, lambda: page.fill("#ofp-d-email", "paula@bombeiros.exemplo.teste"))
	_montou(page, lambda: page.fill("#ofp-d-entidade", "Grupamento de Bombeiros Exemplo"))
	_montou(page, lambda: _campo(page, "condicoes_local").fill("área de camping gramada e açude"))
	if celular:
		page.locator("[data-ver=previa]").click()
	verdade("botão Assistente na barra da folha", page.locator("[data-ia=abrir]").is_visible())

	# Texto inteiro com o ofício orientado: a sugestão entra e o ofício passa para Livre.
	page.locator("[data-ia=abrir]").click()
	page.wait_for_selector("#ofp-ia:not([hidden])", timeout=10000)
	verdade("painel no lugar do formulário", not page.locator("#ofp-form").is_visible())
	checa("painel: sobre o texto inteiro", page.inner_text("#ofp-ia-alvo"), "Sobre o texto inteiro")
	if celular:
		checa(
			"celular: painel sem rolagem lateral",
			page.evaluate("document.documentElement.scrollWidth"),
			CELULAR["width"],
		)
	acao = "resumir" if celular else "formal"
	_pedir_e_gerar(
		page, fila, axon, acao, foto_espera=None if celular else (lambda: t.foto("14-ia-esperando", "tela"))
	)
	sugestao = page.inner_text("#ofp-ia-sugestao")
	verdade("sugestão no painel", "13 a 15 de março" in sugestao)
	if not celular:
		verdade(
			"aviso do [completar]", "só é emitido depois de completar" in page.inner_text("#ofp-ia-aviso")
		)
		t.foto("15-ia-texto-inteiro", "tela")
	else:
		checa(
			"celular: sugestão sem rolagem lateral",
			page.evaluate("document.documentElement.scrollWidth"),
			CELULAR["width"],
		)
		t.foto("18-ia", "tela")
	with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
		page.locator("[data-ia=aplicar]").click()
	page.wait_for_selector("#ofp-moldura .ofp-editor-corpo .ql-editor", timeout=20000)
	page.wait_for_timeout(500)
	if celular:
		checa(
			"celular: aplicar mostra a prévia",
			page.locator(".ofp-pagina").get_attribute("data-vista"),
			"previa",
		)
	corpo = _corpo_da_folha(page)
	verdade("aplicado no texto inteiro", RESPOSTAS_DO_AXON[acao][:40] in corpo.replace("\n", " "))
	verdade("aplicar passou para Livre", page.locator("#ofp-faixa-livre:not([hidden])").count())
	verdade("aplicar oferece Desfazer", page.locator("#ofp-desfazer:not([hidden])").count())
	if celular:
		return

	# Descartar: nada muda.
	_abrir_painel(page)
	_pedir_e_gerar(page, fila, axon, "simplificar")
	page.locator("[data-ia=descartar]").click()
	verdade("descartar esconde a sugestão", page.locator("#ofp-ia-resultado[hidden]").count())
	verdade("descartar não mexe no texto", _corpo_da_folha(page) == corpo)

	# Trecho selecionado: escreve a frase, seleciona e pede pelo botão sobre o trecho.
	page.locator("[data-ia=fechar]").click()
	_digitar_no_fim(page, f"Como estrutura de segurança, {FRASE_DO_TRECHO} e kit de primeiros socorros")
	verdade("frase no editor", _selecionar_no_editor(page, FRASE_DO_TRECHO) >= 0)
	page.wait_for_selector(".ofp-ia-trecho:not([hidden])", timeout=5000)
	page.locator(".ofp-ia-trecho").click()
	page.wait_for_selector("#ofp-ia:not([hidden])", timeout=10000)
	checa("painel: sobre o trecho", page.inner_text("#ofp-ia-alvo"), "Sobre o trecho selecionado")
	checa("painel: trecho atual", page.inner_text("#ofp-ia-atual"), FRASE_DO_TRECHO)
	_pedir_e_gerar(page, fila, axon, "melhorar")
	t.foto("16-ia-trecho", "tela")
	page.locator("[data-ia=aplicar]").click()
	page.wait_for_timeout(400)
	corpo = _corpo_da_folha(page)
	verdade("trecho substituído", RESPOSTAS_DO_AXON["melhorar"] in corpo)
	verdade("resto do texto intacto", "kit de primeiros socorros" in corpo and "13 a 15 de março" in corpo)
	page.keyboard.press("Control+z")
	page.wait_for_timeout(300)
	verdade("Ctrl+Z desfaz o trecho", FRASE_DO_TRECHO in _corpo_da_folha(page))
	page.keyboard.press("Control+Shift+z")
	page.wait_for_timeout(300)
	verdade("refazer volta a sugestão", RESPOSTAS_DO_AXON["melhorar"] in _corpo_da_folha(page))

	# O que está faltando: lista com atalho para o campo.
	page.locator("[data-ia=inteiro]").click()
	_pedir_e_gerar(page, fila, axon, "faltando")
	checa("faltando: três pontos", page.locator("#ofp-ia-lista li").count(), 3)
	verdade(
		"faltando: atalho para o campo",
		page.locator('#ofp-ia-lista [data-ia-campo="condicoes_local"]').count(),
	)
	verdade("faltando: nota", page.locator("#ofp-ia-nota-lista:not([hidden])").count())
	t.foto("17-ia-faltando", "tela")
	page.locator('#ofp-ia-lista [data-ia-campo="condicoes_local"]').click()
	page.wait_for_timeout(300)
	verdade("ir para o campo fecha o painel", page.locator("#ofp-ia[hidden]").count())
	verdade(
		"ir para o campo foca o campo",
		page.evaluate("document.activeElement.closest('[data-campo]')?.dataset.campo") == "condicoes_local",
	)

	# Sugerir assunto: vai para o campo assunto, personalizado.
	_abrir_painel(page)
	_pedir_e_gerar(page, fila, axon, "assunto")
	checa(
		"assunto sugerido",
		page.inner_text("#ofp-ia-sugestao"),
		"Comunicação de acampamento e pedido de orientação técnica",
	)
	with page.expect_response(lambda r: "oficios.api.montar" in r.url, timeout=15000):
		page.locator("[data-ia=aplicar]").click()
	page.wait_for_timeout(300)
	checa(
		"assunto aplicado",
		page.input_value("#ofp-assunto"),
		"Comunicação de acampamento e pedido de orientação técnica",
	)
	verdade("assunto na folha", "orientação técnica" in page.inner_text("#ofp-folha"))

	# O trecho muda antes da sugestão chegar: não substitui por cima.
	page.locator("[data-ia=fechar]").click()
	_digitar_no_fim(page, f"Reforçamos que {FRASE_DO_TRECHO} na cozinha")
	_selecionar_no_editor(page, FRASE_DO_TRECHO)
	page.wait_for_selector(".ofp-ia-trecho:not([hidden])", timeout=5000)
	page.locator(".ofp-ia-trecho").click()
	page.wait_for_selector("#ofp-ia:not([hidden])", timeout=10000)
	page.locator('#ofp-ia [data-ia-acao="corrigir"]').click()
	nome = fila.proximo()
	page.evaluate(
		"""(frase) => {
			const q = grisEditorLibs.Quill.find(document.querySelector('#ofp-moldura .ofp-editor-corpo .ql-container'));
			const i = q.getText().indexOf(frase);
			q.insertText(i + 3, 'XX', 'user');
		}""",
		FRASE_DO_TRECHO,
	)
	_gerar(axon, nome)
	page.wait_for_selector("#ofp-ia-sugestao:not([hidden])", timeout=20000)
	page.locator("[data-ia=aplicar]").click()
	page.wait_for_timeout(300)
	verdade("trecho mudado: aviso", "O trecho mudou" in page.inner_text("#ofp-ia-aviso"))
	verdade("trecho mudado: não substituiu", RESPOSTAS_DO_AXON["corrigir"] not in _corpo_da_folha(page))
	page.locator("[data-ia=descartar]").click()

	# O que foi para o modelo: nunca telefone nem e-mail.
	enviado = json.dumps([p["payload"] for p in axon.pedidos], ensure_ascii=False)
	checa("Axon falso: assistant de teste", {p["payload"]["model"] for p in axon.pedidos}, {ASSISTANT_E2E})
	verdade("sem o telefone da coordenadora", "90000-0001" not in enviado)
	verdade("sem o e-mail do destinatário", "paula@bombeiros" not in enviado)
	verdade("contexto com a atividade", "Acampamento de Outono" in enviado)
	frappe = _banco()
	checa(
		"sugestões gravadas",
		frappe.db.count("Sugestao de Oficio", {"usuario": ctx["coord_user"], "situacao": "Pronta"}),
		len(fila.nomes),
	)


def sem_ia(browser, sids, ctx):
	print("\n[outra coordenadora, sem acesso à IA] assistente")
	t = Tela(browser, sids["outra"], DESKTOP, None)
	try:
		t.abrir(f"/administracao/oficios/novo?modelo=corpo_de_bombeiros&atividade={ctx['alheia']}")
		t.page.wait_for_selector("#ofp-form", timeout=20000)
		checa("sem IA: sem botão", t.page.locator("[data-ia=abrir]").count(), 0)
		checa("sem IA: sem painel", t.page.locator("#ofp-ia").count(), 0)
		r = t.page.request.post(
			f"{BASE}/api/method/gris.api.oficios.api.assistir",
			data=json.dumps(
				{"acao": "melhorar", "dados": {"modelo": "corpo_de_bombeiros", "atividade": ctx["alheia"]}}
			),
			headers={
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": t.page.evaluate("window.frappe && frappe.csrf_token") or "",
			},
		)
		checa("sem IA: assistir recusado", r.status, 403)
	finally:
		t.fechar()


def sem_atividade(browser, sids, ctx):
	print("\n[papel Ofícios e coordenadora] ofício sem atividade")
	t = Tela(browser, sids["oficios"], DESKTOP, None)
	try:
		page = t.page
		t.abrir("/administracao/oficios/novo?modelo=doacao")
		page.wait_for_selector("#ofp-form", timeout=20000)
		verdade(
			"papel Ofícios: opção sem atividade",
			page.locator("#ofp-atividade [role=option][data-value='']").count(),
		)
		_montou(page, lambda: page.fill("#ofp-d-entidade", "Supermercado Exemplo"))
		_montou(page, lambda: _campo(page, "materiais").fill("lonas e cordas"))
		with page.expect_navigation(timeout=20000):
			page.locator("#ofp-acoes [data-acao=salvar]").click()
		nome = page.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
		doc = _banco().get_doc("Oficio", nome)
		checa("papel Ofícios: salvo sem atividade", doc.atividade or "", "")
	finally:
		t.fechar()
	t = Tela(browser, sids["coord"], DESKTOP, None)
	try:
		t.abrir("/administracao/oficios/novo?modelo=doacao")
		t.page.wait_for_selector("#ofp-form", timeout=20000)
		checa(
			"coordenadora: sem a opção sem atividade",
			t.page.locator("#ofp-atividade [role=option][data-value='']").count(),
			0,
		)
	finally:
		t.fechar()


def sem_acesso(browser, sids, ctx):
	print("\n[sem papel e outra coordenadora] acesso")
	t = Tela(browser, sids["sem"], DESKTOP, None)
	try:
		checa("sem papel: lista", t.abrir("/administracao/oficios").status, 403)
		checa("sem papel: ofício", t.abrir(f"/administracao/oficios/{ctx['oficio']}").status, 403)
	finally:
		t.fechar()
	t = Tela(browser, sids["outra"], DESKTOP, None)
	try:
		checa(
			"outra coordenadora: ofício alheio",
			t.abrir(f"/administracao/oficios/{ctx['oficio']}").status,
			403,
		)
		checa("outra coordenadora: lista abre", t.abrir("/administracao/oficios").status, 200)
		checa("outra coordenadora: nada na lista", t.page.locator("tr[data-busca]").count(), 0)
		r = t.page.request.get(f"{BASE}/api/method/gris.api.oficios.api.baixar_pdf?oficio={ctx['oficio']}")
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
		"oficios": sid_de(ctx["dos_oficios"]),
	}
	with sync_playwright() as pw:
		browser = _navegador(pw)
		roteiro = (
			(DESKTOP, elaborar_e_emitir),
			(None, google_simulado),
			(DESKTOP, lista_duplicar_e_cancelar),
			(CELULAR, no_celular),
			(DESKTOP, edicao_livre),
			(DESKTOP, selecao_do_editor),
			(CELULAR, edicao_livre),
			(DESKTOP, assistente_ia),
			(CELULAR, assistente_ia),
		)
		so = set(sys.argv[sys.argv.index("--so") + 1].split(",")) if "--so" in sys.argv else None
		for viewport, cenario in roteiro:
			if so and cenario.__name__ not in so:
				continue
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
			if "numero" not in ctx and not so:
				break  # sem ofício emitido, o resto não tem o que conferir
		for cenario in (sem_atividade, sem_acesso, sem_ia):
			if so and cenario.__name__ not in so:
				continue
			if cenario is sem_acesso and "oficio" not in ctx:
				continue
			try:
				cenario(browser, sids, ctx)
			except Exception as erro:
				falhas.append(f"{cenario.__name__}: {erro!r}")
		browser.close()


def pdf_de_exemplo(ctx, destino):
	"""PDF das evidências: o ofício emitido pelo navegador, com a UEL e o logo de exemplo."""
	import fitz

	from gris.api.oficios import documento

	frappe = _banco()
	congelado = json.loads(frappe.db.get_value("Oficio", ctx["oficio"], "documento_emitido"))
	cidade_real = congelado["uel"].get("cidade") or ""
	congelado["uel"] = UEL_EXEMPLO
	if cidade_real:
		congelado["local_data"] = congelado["local_data"].replace(cidade_real, UEL_EXEMPLO["cidade"])
	for chave in ("corpo", "enderecamento", "assunto", "saudacao", "encerramento"):
		for real, exemplo in trocas.items():
			congelado[chave] = congelado[chave].replace(real, exemplo)
	logo = pathlib.Path(
		frappe.get_app_path("gris", "public", "images", "icons", "logo_gris.png")
	).read_bytes()
	with patch.object(
		documento, "_logo_data_uri", return_value="data:image/png;base64," + base64.b64encode(logo).decode()
	):
		conteudo = documento.gerar_pdf(congelado)
	destino.write_bytes(conteudo)
	with fitz.open(stream=conteudo, filetype="pdf") as pdf:
		texto = " ".join(p.get_text() for p in pdf)
		for n, pagina in enumerate(pdf):
			pagina.get_pixmap(dpi=110).save(str(destino.with_name(f"{destino.stem}-p{n + 1}.png")))
	verdade("PDF de exemplo com o número", ctx["numero"] in texto)
	for termo in proibidos:
		if termo in texto:
			falhas.append(f"PDF de exemplo mostraria {termo!r}")
	print(f"  PDF: {destino}")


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
		cenarios(ctx, prints)
		if pdf and "numero" in ctx:
			pdf_de_exemplo(ctx, pdf)
	finally:
		limpar()
		if "usos" in estado_inicial:
			checa(
				"uso de LLM real intacto",
				frappe.db.count("Uso de LLM", {"usuario": ["not like", f"%@{DOMINIO}"]}),
				estado_inicial["usos"],
			)
		frappe.destroy()
	if falhas:
		print("\nFALHAS:")
		for f in falhas:
			print(" -", f)
		sys.exit(1)
	print("\nTudo certo.")


if __name__ == "__main__":
	main()
