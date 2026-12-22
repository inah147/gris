"""Validação ponta a ponta das notificações no celular (push): convite, Preferências e entrega.

Roda contra o site vivo, com navegador de verdade — não entra na suíte do `bench run-tests`.
Uso:

    cd /workspace/frappe-bench && env/bin/python apps/gris/gris/tests/e2e/test_notificacoes_push.py \
        [--prints DIR] [--so cenario1,cenario2]

Cobre (spec RF-08 a RF-10, CA-08.x a CA-10.x):
  - banner no painel do sino (só quando ativar é possível), "Agora não" e o X por 30 dias;
  - convite A (computador e folha no celular, claro e escuro): foco no botão principal, Esc
    fecha e devolve o foco ao sino, alvos de 44 px no celular;
  - ativar pelo convite e pelo interruptor de Preferências: a inscrição chega ao banco com o
    rótulo do aparelho e sem nada além do necessário;
  - iPhone no Safari (B): passo a passo para pôr na Tela de Início, sem pedir permissão;
  - bloqueado (C): instruções da plataforma certa, "verificar de novo", banner some;
  - sem suporte: interruptor desligado e explicação;
  - Preferências: outros aparelhos, "Remover", desligar, aviso de privacidade;
  - "Enviar um teste" de ponta a ponta: a notificação é gravada, cifrada (RFC 8291) e assinada
    (VAPID) no servidor, decifrada com a chave do "aparelho" e entregue ao service worker de
    /sw.js, que mostra o aviso, atualiza o contador do sino e devolve o recibo (status
    "Recebida" e selo "Celular · recebida" na central);
  - outra pessoa entra no mesmo navegador: a inscrição da anterior é apagada na hora;
  - sair do Gris desinscreve este aparelho.

O que é simulado e por quê:
  - `PushManager.subscribe/getSubscription`: o Chromium do Playwright roda em perfil anônimo,
    onde o Push API recusa a inscrição. O resto é real: service worker, servidor, cifra.
  - O serviço de push (FCM): o job de entrega roda neste processo, com `requests.post` falso
    que guarda o corpo cifrado. Nada sai para o Google; os workers do dev.gris não recebem
    o job (o clique em "Enviar um teste" é interceptado e atendido aqui).
Nada vai para o WhatsApp nem para o e-mail. A configuração de notificações é restaurada no fim
(as chaves VAPID geradas, se não existiam, ficam: são do próprio site).
"""

import argparse
import json
import pathlib
import sys
import time
from datetime import timedelta
from unittest.mock import MagicMock, patch

from gris.tests.e2e import test_notificacoes as base
from gris.tests.e2e.test_notificacoes import BASE, CELULAR, DESKTOP, OUTRA, PESSOA, checa, verdade

ANDROID = (
	"Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
	"Chrome/131.0.0.0 Mobile Safari/537.36"
)
IPHONE = (
	"Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
	"(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
ARGS = [
	"--no-sandbox",
	"--host-resolver-rules=MAP dev.gris 127.0.0.1",
	# Service worker e Push API exigem contexto seguro; o dev.gris é http na porta 80.
	"--unsafely-treat-insecure-origin-as-secure=http://dev.gris",
]
INSCRICAO = "Inscricao Push"

# O navegador anônimo do Playwright recusa a inscrição real: este dublê faz o papel do
# PushManager com as chaves de um AparelhoFalso, e guarda a inscrição no localStorage para
# sobreviver às recargas (como a real sobrevive).
STUB_PUSH = """
(() => {
	const CHAVE = "e2e-inscricao";
	const dados = %s;
	const fazer = (info) => ({
		endpoint: info.endpoint,
		expirationTime: null,
		options: { userVisibleOnly: true },
		toJSON: () => ({ endpoint: info.endpoint, expirationTime: null, keys: { p256dh: info.p256dh, auth: info.auth } }),
		getKey: () => null,
		unsubscribe: () => { localStorage.removeItem(CHAVE); return Promise.resolve(true); },
	});
	PushManager.prototype.getSubscription = function () {
		const salvo = localStorage.getItem(CHAVE);
		return Promise.resolve(salvo ? fazer(JSON.parse(salvo)) : null);
	};
	PushManager.prototype.subscribe = function () {
		localStorage.setItem(CHAVE, JSON.stringify(dados));
		return Promise.resolve(fazer(dados));
	};
})();
"""
SEM_PUSH = "delete window.PushManager;"
IPHONE_SAFARI = "delete window.PushManager; delete window.Notification;"
BLOQUEADO = """
Object.defineProperty(Notification, "permission", { get: () => "denied", configurable: true });
Notification.requestPermission = () => Promise.resolve("denied");
"""

configuracao_original = {}


# ─── Banco ────────────────────────────────────────────────────────────────────


def ligar_push():
	import frappe

	doc = frappe.get_single("Configuracoes de Notificacoes")
	configuracao_original.update(
		habilitar_central=doc.habilitar_central,
		habilitar_push=doc.habilitar_push,
		vapid_subject=doc.vapid_subject,
		papeis=[linha.role for linha in doc.push_somente_papeis],
	)
	doc.habilitar_central = 1
	doc.habilitar_push = 1
	doc.vapid_subject = doc.vapid_subject or "mailto:administrativo@exemplo.org"
	doc.set("push_somente_papeis", [])
	doc.save(ignore_permissions=True)
	frappe.db.commit()


def restaurar_push():
	import frappe

	if not configuracao_original:
		return
	doc = frappe.get_single("Configuracoes de Notificacoes")
	doc.habilitar_central = configuracao_original["habilitar_central"]
	doc.habilitar_push = configuracao_original["habilitar_push"]
	doc.vapid_subject = configuracao_original["vapid_subject"]
	doc.set("push_somente_papeis", [{"role": papel} for papel in configuracao_original["papeis"]])
	doc.save(ignore_permissions=True)
	frappe.db.commit()


def limpar_inscricoes():
	from gris.utils import push

	for usuario in (PESSOA, OUTRA):
		push.apagar_inscricoes_de(usuario)
	base.gravar()


def inscricao_do(aparelho):
	from gris.utils import push

	frappe = base._banco()
	return frappe.db.get_value(
		INSCRICAO,
		{"endpoint_hash": push.hash_do_endpoint(aparelho.endpoint)},
		["name", "usuario", "dispositivo", "plataforma", "ativa", "pushes_sem_recibo", "ultimo_contato_em"],
		as_dict=True,
	)


def semear_outro_aparelho(usuario, aparelho, dispositivo, plataforma, dias):
	import frappe
	from frappe.utils import now_datetime

	from gris.utils import push

	quando = now_datetime() - timedelta(days=dias)
	doc = frappe.get_doc(
		{
			"doctype": INSCRICAO,
			"usuario": usuario,
			"endpoint": aparelho.endpoint,
			"endpoint_hash": push.hash_do_endpoint(aparelho.endpoint),
			"p256dh": aparelho.p256dh,
			"auth": aparelho.auth_b64,
			"dispositivo": dispositivo,
			"plataforma": plataforma,
			"ativa": 1,
			"criada_em": quando,
			"ultimo_contato_em": now_datetime(),
			"ultimo_sucesso_em": quando + timedelta(hours=3),
		}
	)
	doc.insert(ignore_permissions=True)
	base.gravar()
	return doc.name


def esperar_no_banco(rotulo, ler, condicao, segundos=8):
	"""O navegador grava em outra transação; relê até a condição valer."""
	fim = time.time() + segundos
	valor = ler()
	while not condicao(valor) and time.time() < fim:
		time.sleep(0.3)
		valor = ler()
	verdade(rotulo, condicao(valor))
	return valor


# ─── Navegador ────────────────────────────────────────────────────────────────


def novo_aparelho(sufixo):
	from gris.tests.test_notificacoes_push import AparelhoFalso

	aparelho = AparelhoFalso(f"e2e-{sufixo}-{int(time.time() * 1000)}")
	return aparelho


def dados_do_aparelho(aparelho):
	return json.dumps({"endpoint": aparelho.endpoint, "p256dh": aparelho.p256dh, "auth": aparelho.auth_b64})


class Roteiro(base.Roteiro):
	def contexto(
		self,
		usuario,
		viewport,
		escuro=False,
		*,
		ua=None,
		aparelho=None,
		simulacao=None,
		permissao=True,
	):
		opcoes = {"viewport": viewport, "locale": "pt-BR"}
		if ua:
			opcoes["user_agent"] = ua
		if viewport is CELULAR:
			opcoes.update(is_mobile=True, has_touch=True, device_scale_factor=2)
		ctx = self.browser.new_context(**opcoes)
		if permissao:
			ctx.grant_permissions(["notifications"], origin=BASE)
		ctx.add_cookies([{"name": "sid", "value": base.sid_de(usuario), "domain": base.SITE, "path": "/"}])
		ctx.add_init_script(
			f"try {{ localStorage.setItem('gris-theme', '{'dark' if escuro else 'light'}'); }} catch (e) {{}}"
		)
		if aparelho is not None:
			ctx.add_init_script(STUB_PUSH % dados_do_aparelho(aparelho))
		if simulacao:
			ctx.add_init_script(simulacao)
		return ctx

	def trocar_usuario(self, ctx, usuario):
		ctx.clear_cookies()
		ctx.add_cookies([{"name": "sid", "value": base.sid_de(usuario), "domain": base.SITE, "path": "/"}])

	def esperar_banner(self, page, visivel=True):
		seletor = "[data-notif-banner]:not([hidden])" if visivel else "[data-notif-banner][hidden]"
		page.wait_for_selector(seletor, state="attached", timeout=8000)

	def esperar_convite(self, page, etapa):
		page.wait_for_selector("[data-notif-convite][open]", state="attached")
		page.wait_for_selector(f"[data-notif-convite-etapa='{etapa}']:not([hidden])")
		page.wait_for_timeout(300)

	def esperar_preferencias(self, page):
		page.wait_for_selector("[data-notif-pref-aparelho]")
		# O cartão termina de montar quando o interruptor sai do estado inicial (desabilitado)
		# ou quando a situação é "sem suporte".
		page.wait_for_function(
			"""() => {
				const i = document.querySelector('[data-notif-pref-interruptor]');
				const s = document.querySelector('[data-notif-pref-situacao]');
				return i && (!i.disabled || (s && !s.hidden));
			}"""
		)
		page.wait_for_timeout(300)

	def toast(self, page, trecho):
		page.wait_for_function(
			"(t) => Array.from(document.querySelectorAll('#toaster .toast')).some((e) => e.textContent.includes(t))",
			arg=trecho,
			timeout=8000,
		)

	def rolar_ate_o_cartao(self, page):
		"""Cartão logo abaixo da barra fixa do topo (scroll_into_view o esconde atrás dela)."""
		page.evaluate(
			"""() => {
				const topo = document.querySelector('[data-notif-pref]').getBoundingClientRect().top;
				window.scrollBy(0, topo - 96);
			}"""
		)
		page.wait_for_timeout(300)

	def sem_avisos(self, page):
		page.evaluate("document.querySelectorAll('#toaster .toast').forEach((t) => t.remove())")

	def foco_em(self, page, seletor):
		return page.evaluate("(s) => !!document.activeElement && document.activeElement.matches(s)", seletor)

	def situacao(self, page):
		return page.evaluate("window.grisPush.situacao()")

	def registro_do_sw(self, ctx, page):
		cdp = ctx.new_cdp_session(page)
		registros = []
		cdp.on("ServiceWorker.workerRegistrationUpdated", lambda e: registros.extend(e["registrations"]))
		cdp.send("ServiceWorker.enable")
		fim = time.time() + 5
		while time.time() < fim:
			raiz = [r for r in registros if r["scopeURL"] == f"{BASE}/" and not r.get("isDeleted")]
			if raiz:
				return cdp, raiz[-1]["registrationId"]
			page.wait_for_timeout(200)
		raise AssertionError("service worker de /sw.js não registrado")

	# ─── Cenários ───────────────────────────────────────────────────────────

	def banner_e_convite(self):
		for viewport, escuro, nome, ua in (
			(DESKTOP, False, "desktop", None),
			(DESKTOP, True, "desktop-escuro", None),
			(CELULAR, False, "celular", ANDROID),
			(CELULAR, True, "celular-escuro", ANDROID),
		):
			print(f"  -- {nome}")
			ctx = self.contexto(PESSOA, viewport, escuro, ua=ua, aparelho=novo_aparelho("convite"))
			page = ctx.new_page()
			page.goto(f"{BASE}/inicio")
			self.abrir_painel(page)
			self.esperar_banner(page)
			verdade(
				"banner: fala do WhatsApp",
				"menos mensagens no WhatsApp" in page.inner_text("[data-notif-banner]"),
			)
			if not escuro:
				self.foto(page, f"14-banner-{nome}")
			page.click("[data-notif-banner-ativar]")
			self.esperar_convite(page, "convite")
			checa(
				"convite: painel fechou",
				page.evaluate("document.querySelector('[data-notif-painel]').open"),
				False,
			)
			verdade("convite: foco em Ativar", self.foco_em(page, "[data-notif-ativar]"))
			verdade(
				"convite: diz que reduz o WhatsApp",
				"menos mensagens no WhatsApp" in page.inner_text("[data-notif-convite-etapa='convite']"),
			)
			if viewport is CELULAR:
				checa(
					"convite celular: alvos ≥ 44 px",
					base.alvos_pequenos(page, "[data-notif-convite-etapa='convite'] button"),
					[],
				)
				base.sem_rolagem_lateral(page, "convite celular")
				encosta = page.evaluate(
					"""() => { const r = document.querySelector('[data-notif-convite]').firstElementChild.getBoundingClientRect();
						const d = document.querySelector('[data-notif-convite] .notif-convite__acoes').getBoundingClientRect();
						return Math.round(window.innerHeight - d.bottom); }"""
				)
				verdade(
					"convite celular: folha encostada embaixo (ações a até 48 px da borda)",
					0 <= encosta <= 48,
				)
			else:
				desvio = page.evaluate(
					"""() => { const r = document.querySelector('[data-notif-convite]').getBoundingClientRect();
						return Math.round(Math.max(Math.abs((r.left + r.right) / 2 - innerWidth / 2), Math.abs((r.top + r.bottom) / 2 - innerHeight / 2))); }"""
				)
				verdade("convite computador: centralizado (desvio ≤ 2 px)", desvio <= 2)
			self.foto(page, f"15-convite-{nome}")
			page.keyboard.press("Escape")
			page.wait_for_selector("[data-notif-convite]:not([open])", state="attached")
			verdade("convite: Esc devolve o foco ao sino", self.foco_em(page, "[data-notif-sino]"))
			ctx.close()

	def agora_nao(self):
		ctx = self.contexto(PESSOA, DESKTOP, aparelho=novo_aparelho("agora"))
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		self.abrir_painel(page)
		self.esperar_banner(page)
		page.click("[data-notif-banner-ativar]")
		self.esperar_convite(page, "convite")
		page.click("[data-notif-agora-nao]")
		page.wait_for_selector("[data-notif-convite]:not([open])", state="attached")
		self.abrir_painel(page)
		self.esperar_banner(page, visivel=False)
		ate = page.evaluate("Number(localStorage.getItem('gris-push-dispensado-ate'))")
		dias = (ate / 1000 - time.time()) / 86400
		verdade("agora não: dispensa por ~30 dias", 29.9 < dias <= 30.01)
		page.reload()
		self.abrir_painel(page)
		self.esperar_banner(page, visivel=False)
		checa("agora não: recarregar não traz o banner de volta", True, True)
		ctx.close()

		# O X do banner também dispensa.
		ctx = self.contexto(PESSOA, DESKTOP, aparelho=novo_aparelho("x"))
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		self.abrir_painel(page)
		self.esperar_banner(page)
		page.click("[data-notif-banner-dispensar]")
		self.esperar_banner(page, visivel=False)
		checa(
			"X do banner: dispensa", page.evaluate("!!localStorage.getItem('gris-push-dispensado-ate')"), True
		)
		ctx.close()

	def ativar_testar_desligar(self):
		"""Fluxo principal num só aparelho: ativar → Preferências → teste → desligar → outra pessoa."""
		from gris.api.notificacoes import push as api
		from gris.utils import notificacoes as central
		from gris.utils import push

		aparelho = novo_aparelho("principal")
		ctx = self.contexto(PESSOA, DESKTOP, aparelho=aparelho)
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		checa("antes de ativar: situação", self.situacao(page), "desligado")

		# Ativar pelo convite.
		self.abrir_painel(page)
		self.esperar_banner(page)
		page.click("[data-notif-banner-ativar]")
		self.esperar_convite(page, "convite")
		page.click("[data-notif-ativar]")
		self.toast(page, "As notificações estão ligadas")
		page.wait_for_selector("[data-notif-convite]:not([open])", state="attached")
		checa("ativado: situação", self.situacao(page), "ativo")
		linha = esperar_no_banco("ativado: inscrição gravada", lambda: inscricao_do(aparelho), bool)
		if linha:
			checa("inscrição: dono", linha.usuario, PESSOA)
			checa("inscrição: plataforma", linha.plataforma, "Computador")
			checa("inscrição: rótulo do aparelho", linha.dispositivo, "Linux · Chrome")
		self.abrir_painel(page)
		self.esperar_banner(page, visivel=False)
		checa("ativado: banner some", True, True)
		page.keyboard.press("Escape")

		# Preferências, com outros dois aparelhos da mesma pessoa.
		iphone = novo_aparelho("iphone")
		semear_outro_aparelho(PESSOA, iphone, "iPhone · app na Tela de Início", "iOS", 12)
		windows = novo_aparelho("windows")
		semear_outro_aparelho(PESSOA, windows, "Windows · Edge", "Computador", 40)
		page.goto(f"{BASE}/preferencias")
		self.esperar_preferencias(page)
		page.wait_for_selector("[data-notif-pref-outros]:not([hidden])")
		checa("preferências: interruptor ligado", page.is_checked("[data-notif-pref-interruptor]"), True)
		checa("preferências: botão de teste", page.is_visible("[data-notif-pref-teste]"), True)
		checa("preferências: este aparelho", page.inner_text("[data-notif-pref-aparelho]"), "Linux · Chrome")
		checa(
			"preferências: outros aparelhos (sem este)",
			page.locator("[data-notif-pref-lista] .notif-pref__nome").all_inner_texts(),
			["iPhone · app na Tela de Início", "Windows · Edge"],
		)
		verdade(
			"preferências: data de ativação e último aviso",
			"Ativado em" in page.inner_text("[data-notif-pref-lista]")
			and "último aviso" in page.inner_text("[data-notif-pref-lista]"),
		)
		self.foto(page, "18-preferencias-desktop")
		# O init script do contexto regrava o tema a cada navegação: troca direto no <html>.
		page.evaluate(
			"document.documentElement.classList.add('dark'); document.documentElement.dataset.theme = 'dark'"
		)
		self.foto(page, "18-preferencias-desktop-escuro")
		page.evaluate(
			"document.documentElement.classList.remove('dark'); document.documentElement.dataset.theme = 'light'"
		)

		# Remover um aparelho.
		page.click("button[aria-label='Remover Windows · Edge']")
		self.toast(page, "Aparelho removido")
		esperar_no_banco("remover: inscrição apagada", lambda: inscricao_do(windows), lambda v: v is None)
		checa(
			"remover: lista atualizada",
			page.locator("[data-notif-pref-lista] .notif-pref__nome").all_inner_texts(),
			["iPhone · app na Tela de Início"],
		)

		# Aviso de privacidade.
		page.click(".notif-pref__privacidade summary")
		page.wait_for_timeout(200)
		texto = page.inner_text(".notif-pref__privacidade")
		for trecho in ("60 dias", "Google", "Apple", "tela bloqueada"):
			verdade(f"privacidade: cita {trecho!r}", trecho.lower() in texto.lower())
		self.sem_avisos(page)
		self.foto(page, "19-preferencias-privacidade")

		# "Enviar um teste" de ponta a ponta.
		self.enviar_teste(ctx, page, aparelho, api, central, push)

		# Desligar pelo interruptor.
		page.goto(f"{BASE}/preferencias")
		self.esperar_preferencias(page)
		page.click("[data-notif-pref-interruptor]")
		self.toast(page, "Notificações desligadas")
		esperar_no_banco("desligar: inscrição apagada", lambda: inscricao_do(aparelho), lambda v: v is None)
		page.wait_for_function("() => !document.querySelector('[data-notif-pref-interruptor]').checked")
		checa("desligar: teste escondido", page.is_visible("[data-notif-pref-teste]"), False)
		checa("desligar: situação", self.situacao(page), "desligado")

		# Religar pelo interruptor (o gesto vai direto ao pedido de permissão).
		page.click("[data-notif-pref-interruptor]")
		self.toast(page, "As notificações estão ligadas")
		esperar_no_banco("religar: inscrição de volta", lambda: inscricao_do(aparelho), bool)

		# Outra pessoa entra neste navegador: a inscrição de quem saiu não pode ficar.
		self.trocar_usuario(ctx, OUTRA)
		page.goto(f"{BASE}/inicio")
		esperar_no_banco(
			"outra pessoa: inscrição da anterior apagada na hora",
			lambda: inscricao_do(aparelho),
			lambda v: v is None,
		)
		page.wait_for_function("() => !localStorage.getItem('e2e-inscricao')")
		checa("outra pessoa: situação", self.situacao(page), "desligado")
		ctx.close()

	def enviar_teste(self, ctx, page, aparelho, api, central, push):
		import frappe

		capturadas = []
		page.route(
			"**/api/method/gris.api.notificacoes.push.enviar_teste", lambda rota: capturadas.append(rota)
		)
		page.click("[data-notif-pref-teste]")
		fim = time.time() + 5
		while not capturadas and time.time() < fim:
			page.wait_for_timeout(100)
		verdade("teste: clique chega ao servidor", capturadas)
		if not capturadas:
			return

		base._banco()
		frappe.set_user(PESSOA)
		with patch("frappe.enqueue") as fila:
			resultado = api.enviar_teste()
		frappe.set_user("Administrator")
		base.gravar()
		nome = resultado["notificacao"]
		checa(
			"teste: job de entrega na fila",
			fila.call_args.args[0] if fila.called else None,
			"gris.utils.push.entregar",
		)

		corpos = {}

		def servico_de_push(url, data=None, headers=None, timeout=None):
			corpos[url] = (data, headers)
			return MagicMock(status_code=201, text="")

		with (
			patch("gris.utils.push.requests.post", servico_de_push),
			patch("gris.utils.whatsapp.enviar_texto", side_effect=AssertionError("WhatsApp no E2E")),
		):
			argumentos = fila.call_args.kwargs
			push.entregar(argumentos["notificacao"], argumentos.get("whatsapp_reserva"))
		base.gravar()
		capturadas[0].fulfill(json={"message": resultado})
		self.toast(page, "Teste enviado")

		corpo, cabecalhos = corpos.get(aparelho.endpoint, (None, {}))
		verdade("teste: este aparelho recebeu", corpo)
		checa("teste: aparelhos ativos receberam", len(corpos), 2)
		checa("teste: cifra", cabecalhos.get("Content-Encoding"), "aes128gcm")
		checa("teste: urgência", cabecalhos.get("Urgency"), "normal")
		verdade("teste: VAPID", (cabecalhos.get("Authorization") or "").startswith("vapid t="))
		carga = json.loads(aparelho.decifrar(corpo))
		checa("carga: título", carga["titulo"], "Teste de notificação")
		checa("carga: link só pela rota de abertura", carga["url"], f"/notificacoes/abrir/{nome}")
		checa("carga: não lidas", carga["nao_lidas"], 1)
		status = frappe.db.get_value(central.DOCTYPE, nome, "push_status")
		checa("teste: status depois do envio", status, "Enviada")

		# O que o serviço de push entregaria ao navegador, depois de decifrado.
		cdp, registro = self.registro_do_sw(ctx, page)
		cdp.send(
			"ServiceWorker.deliverPushMessage",
			{"origin": BASE, "registrationId": registro, "data": json.dumps(carga)},
		)
		aviso = None
		fim = time.time() + 8
		while aviso is None and time.time() < fim:
			aviso = page.evaluate(
				"""() => navigator.serviceWorker.ready.then((r) => r.getNotifications()).then((l) => {
					const n = l.find((x) => x.title === 'Teste de notificação');
					return n ? { corpo: n.body, url: n.data.url, tag: n.tag, selo: n.badge } : null;
				})"""
			)
			if aviso is None:
				page.wait_for_timeout(200)
		verdade("aviso: mostrado pelo service worker", aviso)
		aviso = aviso or {"corpo": None, "url": None, "selo": ""}
		checa("aviso: texto", aviso["corpo"], carga["resumo"])
		checa("aviso: abre pela rota de abertura", aviso["url"], f"/notificacoes/abrir/{nome}")
		verdade("aviso: selo monocromático", aviso["selo"].endswith("/badge-96.png"))
		page.wait_for_function(
			"() => document.querySelector('[data-notif-contador]').textContent.trim() === '1'", timeout=8000
		)
		checa("aviso: contador do sino acompanha sem recarregar", True, True)
		esperar_no_banco(
			"recibo: status Recebida",
			lambda: base._banco().db.get_value(central.DOCTYPE, nome, "push_status"),
			lambda v: v == "Recebida",
		)
		esperar_no_banco(
			"recibo: aparelho volta a ser confiável",
			lambda: inscricao_do(aparelho),
			lambda v: v and v.pushes_sem_recibo == 0,
		)

		page.goto(f"{BASE}/notificacoes")
		page.wait_for_selector("[data-notif-pg-lista][aria-busy='false'] [data-notif-name]", timeout=8000)
		verdade(
			"central: selo Celular · recebida",
			"Celular · recebida" in page.inner_text("[data-notif-pg-lista]"),
		)
		self.foto(page, "20-central-celular-recebida")

	def sair(self):
		aparelho = novo_aparelho("sair")
		ctx = self.contexto(PESSOA, DESKTOP, aparelho=aparelho)
		page = ctx.new_page()
		page.goto(f"{BASE}/preferencias")
		self.esperar_preferencias(page)
		page.click("[data-notif-pref-interruptor]")
		self.toast(page, "As notificações estão ligadas")
		esperar_no_banco("sair: inscrição antes", lambda: inscricao_do(aparelho), bool)
		with page.expect_navigation(timeout=10000):
			page.locator('[data-action="logout"]').first.dispatch_event("click")
		esperar_no_banco("sair: inscrição apagada", lambda: inscricao_do(aparelho), lambda v: v is None)
		checa("sair: navegador sem inscrição", page.evaluate("localStorage.getItem('e2e-inscricao')"), None)
		ctx.close()

	def celular(self):
		aparelho = novo_aparelho("celular")
		outro = novo_aparelho("celular-outro")
		semear_outro_aparelho(PESSOA, outro, "Windows · Chrome", "Computador", 3)
		for escuro in (False, True):
			ctx = self.contexto(PESSOA, CELULAR, escuro, ua=ANDROID, aparelho=aparelho)
			page = ctx.new_page()
			page.goto(f"{BASE}/preferencias")
			self.esperar_preferencias(page)
			if not page.is_checked("[data-notif-pref-interruptor]"):
				page.click("[data-notif-pref-interruptor]")
				self.toast(page, "As notificações estão ligadas")
				page.wait_for_selector("[data-notif-pref-teste]:not([hidden])")
				page.wait_for_selector("[data-notif-pref-outros]:not([hidden])")
				page.wait_for_timeout(5500)  # o toast some antes do print
			checa("celular: rótulo", page.inner_text("[data-notif-pref-aparelho]"), "Android · Chrome")
			checa(
				"celular: alvos ≥ 44 px",
				base.alvos_pequenos(page, "[data-notif-pref] button:not([hidden])"),
				[],
			)
			base.sem_rolagem_lateral(page, "preferências celular")
			self.rolar_ate_o_cartao(page)
			self.foto(page, f"18-preferencias-celular{'-escuro' if escuro else ''}")
			ctx.close()

	def iphone(self):
		ctx = self.contexto(PESSOA, CELULAR, ua=IPHONE, simulacao=IPHONE_SAFARI, permissao=False)
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		checa("iPhone no Safari: situação", self.situacao(page), "iphone-safari")
		self.abrir_painel(page)
		self.esperar_banner(page)
		page.click("[data-notif-banner-ativar]")
		self.esperar_convite(page, "iphone")
		verdade("iPhone: fala da Tela de Início", "Tela de Início" in page.inner_text("[data-notif-convite]"))
		checa(
			"iPhone: alvos ≥ 44 px",
			base.alvos_pequenos(page, "[data-notif-convite-etapa='iphone'] button"),
			[],
		)
		base.sem_rolagem_lateral(page, "convite iPhone")
		self.foto(page, "16-convite-iphone")
		page.click("[data-notif-convite-etapa='iphone'] [data-notif-convite-fechar]")
		page.wait_for_selector("[data-notif-convite]:not([open])", state="attached")

		page.goto(f"{BASE}/preferencias")
		self.esperar_preferencias(page)
		verdade(
			"iPhone: Preferências explica", "Tela de Início" in page.inner_text("[data-notif-pref-situacao]")
		)
		checa("iPhone: aparelho", page.inner_text("[data-notif-pref-aparelho]"), "iPhone · Safari")
		page.click("[data-notif-pref-interruptor]")
		self.esperar_convite(page, "iphone")
		checa("iPhone: interruptor não fica ligado", page.is_checked("[data-notif-pref-interruptor]"), False)
		ctx.close()

	def bloqueado(self):
		for viewport, ua, plataforma, nome in (
			(CELULAR, ANDROID, "Android", "celular"),
			(DESKTOP, None, "Computador", "desktop"),
		):
			ctx = self.contexto(
				PESSOA, viewport, ua=ua, aparelho=novo_aparelho("bloq"), simulacao=BLOQUEADO, permissao=False
			)
			page = ctx.new_page()
			page.goto(f"{BASE}/inicio")
			checa(f"bloqueado {nome}: situação", self.situacao(page), "bloqueado")
			self.abrir_painel(page)
			self.esperar_banner(page, visivel=False)
			checa(f"bloqueado {nome}: banner não insiste", True, True)
			page.keyboard.press("Escape")
			page.goto(f"{BASE}/preferencias")
			self.esperar_preferencias(page)
			verdade(
				f"bloqueado {nome}: Preferências explica",
				"bloqueadas" in page.inner_text("[data-notif-pref-situacao]"),
			)
			page.click("[data-notif-pref-interruptor]")
			self.esperar_convite(page, "bloqueado")
			visiveis = page.evaluate(
				"() => Array.from(document.querySelectorAll('[data-notif-como]')).filter((e) => !e.hidden).map((e) => e.dataset.notifComo)"
			)
			checa(f"bloqueado {nome}: instrução da plataforma", visiveis, [plataforma])
			if viewport is CELULAR:
				checa(
					"bloqueado celular: alvos ≥ 44 px",
					base.alvos_pequenos(page, "[data-notif-convite-etapa='bloqueado'] button"),
					[],
				)
				base.sem_rolagem_lateral(page, "bloqueado celular")
			self.foto(page, f"17-convite-bloqueado-{nome}")
			page.click("[data-notif-verificar]")
			page.wait_for_selector("[data-notif-verificar-resultado]:not([hidden])")
			verdade(
				f"bloqueado {nome}: verificar de novo",
				"Ainda está bloqueado" in page.inner_text("[data-notif-verificar-resultado]"),
			)
			ctx.close()

	def sem_suporte(self):
		ctx = self.contexto(PESSOA, CELULAR, ua=ANDROID, simulacao=SEM_PUSH)
		page = ctx.new_page()
		page.goto(f"{BASE}/inicio")
		checa("sem suporte: situação", self.situacao(page), "sem-suporte")
		self.abrir_painel(page)
		self.esperar_banner(page, visivel=False)
		checa("sem suporte: banner some", True, True)
		page.keyboard.press("Escape")
		page.goto(f"{BASE}/preferencias")
		self.esperar_preferencias(page)
		checa(
			"sem suporte: interruptor desabilitado", page.is_disabled("[data-notif-pref-interruptor]"), True
		)
		verdade(
			"sem suporte: explica", "não recebe notificações" in page.inner_text("[data-notif-pref-situacao]")
		)
		base.sem_rolagem_lateral(page, "sem suporte")
		self.rolar_ate_o_cartao(page)
		self.foto(page, "21-preferencias-sem-suporte")
		ctx.close()

	def rodar(self):
		for nome in (
			"banner_e_convite",
			"agora_nao",
			"ativar_testar_desligar",
			"sair",
			"celular",
			"iphone",
			"bloqueado",
			"sem_suporte",
		):
			if self.quer(nome):
				print(f"\n== {nome}")
				try:
					getattr(self, nome)()
				except Exception as erro:  # segue para os outros cenários e falha no fim
					base.falhas.append(f"{nome}: {type(erro).__name__}: {erro}")
					print(f"  ERRO: {erro}")
				finally:
					limpar_inscricoes()
					base.zerar(PESSOA)
					base.zerar(OUTRA)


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

	base.conectar()
	limpar_inscricoes()
	base.limpar()
	base.criar_usuarios()
	base.preparar_anonimizacao()
	ligar_push()
	try:
		with sync_playwright() as p:
			browser = p.chromium.launch(executable_path=base.CHROME, args=ARGS)
			Roteiro(browser, args.prints, so).rodar()
			browser.close()
	finally:
		base._banco()
		limpar_inscricoes()
		base.limpar()
		restaurar_push()

	print()
	if base.anotacoes:
		print(f"{len(base.anotacoes)} prints em {args.prints}")
	if base.falhas:
		print(f"{len(base.falhas)} FALHA(S):")
		for f in base.falhas:
			print("  -", f)
		sys.exit(1)
	print("Tudo certo.")


if __name__ == "__main__":
	main()
