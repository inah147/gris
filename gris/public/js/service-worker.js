// Service worker do Gris. Servido em /sw.js (escopo "/") por gris.utils.service_worker.
//
// - Cache só de /assets/ (rede primeiro). Páginas nunca vão para o cache: são autenticadas e
//   têm dado pessoal, que ficaria no aparelho (LGPD, aparelho compartilhado).
// - Sem rede, a navegação mostra uma página offline estática.
// - Push: mostra a notificação (sempre: o iPhone cancela a inscrição de quem recebe push sem
//   mostrar nada), atualiza o contador do ícone, avisa as abas abertas e confirma o recebimento.
//
// Spec: docs/specs/central-de-notificacoes/spec.md (RF-08 a RF-10).

const VERSAO = "gris-v3";
const CACHE_ASSETS = `${VERSAO}-assets`;
const ICONE = "/assets/gris/images/icons/android/android-launchericon-192-192.png";
const SELO = "/assets/gris/images/icons/badge-96.png";
const API = "/api/method/gris.api.notificacoes.push";

const PAGINA_OFFLINE = `<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sem conexão · Gris</title>
<style>
	body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
		font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: #151a1e; background: #fff; }
	main { max-width: 22rem; text-align: center; }
	h1 { font-size: 1.375rem; margin: 0 0 8px; }
	p { margin: 0 0 20px; color: #5d6873; line-height: 1.5; }
	button { font: inherit; font-weight: 600; height: 44px; padding: 0 20px; border: 0;
		border-radius: 10px; background: #1f6aa5; color: #fff; }
	@media (prefers-color-scheme: dark) { body { background: #0f1418; color: #eef2f5; } p { color: #a7b1ba; } }
</style>
</head>
<body>
<main>
	<h1>Você está sem conexão</h1>
	<p>O Gris precisa de internet para mostrar esta página. Assim que a conexão voltar, é só tentar de novo.</p>
	<button type="button" onclick="location.reload()">Tentar de novo</button>
</main>
</body>
</html>`;

self.addEventListener("install", () => {
	self.skipWaiting();
});

self.addEventListener("activate", (event) => {
	event.waitUntil(
		(async () => {
			// Caches das versões antigas (que guardavam páginas inteiras) saem todos.
			const nomes = await caches.keys();
			await Promise.all(
				nomes.filter((n) => n !== CACHE_ASSETS).map((n) => caches.delete(n))
			);
			await self.clients.claim();
		})()
	);
});

self.addEventListener("fetch", (event) => {
	const pedido = event.request;
	if (pedido.method !== "GET") return;
	const url = new URL(pedido.url);
	if (url.origin !== self.location.origin) return;

	if (pedido.mode === "navigate") {
		event.respondWith(
			fetch(pedido).catch(
				() =>
					new Response(PAGINA_OFFLINE, {
						status: 503,
						headers: { "Content-Type": "text/html; charset=utf-8" },
					})
			)
		);
		return;
	}

	if (url.pathname.startsWith("/assets/")) {
		event.respondWith(
			fetch(pedido)
				.then((resposta) => {
					if (resposta.ok && resposta.type === "basic") {
						const copia = resposta.clone();
						caches.open(CACHE_ASSETS).then((cache) => cache.put(pedido, copia));
					}
					return resposta;
				})
				.catch(() => caches.match(pedido).then((r) => r || Response.error()))
		);
	}
});

// ─── Push ────────────────────────────────────────────────────────────────────

function lerCarga(event) {
	if (!event.data) return {};
	try {
		return event.data.json();
	} catch (e) {
		return { titulo: "Gris", resumo: event.data.text() };
	}
}

async function atualizarContador(naoLidas) {
	const nav = self.navigator;
	if (!nav || !("setAppBadge" in nav)) return;
	try {
		if (naoLidas > 0) await nav.setAppBadge(naoLidas);
		else await nav.clearAppBadge();
	} catch (e) {
		// Sem permissão de selo no ícone: o aviso já foi mostrado, segue.
	}
}

async function avisarAbas(mensagem) {
	const abas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
	abas.forEach((aba) => aba.postMessage(mensagem));
}

function chamar(metodo, parametros) {
	// Sem cookie: a rota vale pelo token do push, e sem sessão o Frappe não pede CSRF.
	const busca = new URLSearchParams(parametros).toString();
	return fetch(`${API}.${metodo}?${busca}`, { credentials: "omit", cache: "no-store" }).catch(
		() => null
	);
}

self.addEventListener("push", (event) => {
	const carga = lerCarga(event);
	const naoLidas = Number(carga.nao_lidas) || 0;
	const opcoes = {
		body: carga.resumo || "",
		icon: ICONE,
		badge: SELO,
		// Mesma notificação (avisos agrupados) substitui a anterior em vez de empilhar.
		tag: carga.id || carga.tag || "gris",
		renotify: Boolean(carga.id),
		data: { url: carga.url || "/notificacoes", recibo: carga.recibo || "" },
		lang: "pt-BR",
	};
	// Botões só onde o sistema mostra (Android e computador); o iPhone abre ao tocar.
	const maxBotoes = (self.Notification && self.Notification.maxActions) || 0;
	if (maxBotoes >= 2 && carga.recibo) {
		opcoes.actions = [
			{ action: "abrir", title: carga.acao || "Abrir" },
			{ action: "lida", title: "Marcar como lida" },
		];
	}
	const tarefas = [
		self.registration.showNotification(carga.titulo || "Gris", opcoes),
		atualizarContador(naoLidas),
		avisarAbas({ tipo: "gris:push", nao_lidas: naoLidas, id: carga.id || "" }),
	];
	if (carga.recibo) tarefas.push(chamar("recibo", { t: carga.recibo, i: carga.aparelho || "" }));
	event.waitUntil(Promise.all(tarefas));
});

self.addEventListener("notificationclick", (event) => {
	const aviso = event.notification;
	const dados = aviso.data || {};
	aviso.close();

	if (event.action === "lida") {
		event.waitUntil(
			chamar("lida_pelo_aviso", { t: dados.recibo || "" }).then(() =>
				avisarAbas({ tipo: "gris:push", recontar: true })
			)
		);
		return;
	}

	const destino = new URL(dados.url || "/notificacoes", self.location.origin).href;
	event.waitUntil(
		(async () => {
			const abas = await self.clients.matchAll({
				type: "window",
				includeUncontrolled: true,
			});
			const aba = abas.find((c) => new URL(c.url).origin === self.location.origin);
			if (aba) {
				await aba.focus();
				if ("navigate" in aba) return aba.navigate(destino);
				return aba.postMessage({ tipo: "gris:abrir", url: destino });
			}
			return self.clients.openWindow(destino);
		})()
	);
});

// O navegador trocou a inscrição (expirou ou foi renovada): avisa o Gris com a prova da antiga.
self.addEventListener("pushsubscriptionchange", (event) => {
	const antiga = event.oldSubscription;
	if (!antiga || !antiga.options || !antiga.options.applicationServerKey) return;
	event.waitUntil(
		(async () => {
			const nova =
				event.newSubscription ||
				(await self.registration.pushManager.subscribe({
					userVisibleOnly: true,
					applicationServerKey: antiga.options.applicationServerKey,
				}));
			const a = antiga.toJSON();
			const n = nova.toJSON();
			await fetch(`${API}.renovar`, {
				method: "POST",
				credentials: "omit",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					anterior: a.endpoint,
					auth_anterior: (a.keys && a.keys.auth) || "",
					endpoint: n.endpoint,
					p256dh: (n.keys && n.keys.p256dh) || "",
					auth: (n.keys && n.keys.auth) || "",
				}),
			}).catch(() => null);
		})()
	);
});

self.addEventListener("message", (event) => {
	if (event.data && event.data.type === "SKIP_WAITING") {
		self.skipWaiting();
	}
});
