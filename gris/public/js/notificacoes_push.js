/* Notificações no celular (Web Push): convite, permissão, inscrição, Preferências e saída.

   Regras dos navegadores que este arquivo respeita:
   - o pedido de permissão do sistema só acontece dentro do toque em "Ativar" (Safari e Firefox
     exigem; o Chrome esconde o pedido feito sem gesto), e é a primeira coisa do toque: depois de
     um `await` o Safari já não considera o gesto;
   - nunca no carregamento da página e nunca de novo depois de "Bloquear";
   - no iPhone, só com o Gris na Tela de Início (iOS 16.4+): no Safari o convite vira o passo a
     passo para instalar.

   Carregado só quando o push está liberado para a pessoa (templates/web_sidebar_base.html).
   Todo texto entra por textContent. Spec: docs/specs/central-de-notificacoes/spec.md (RF-08 a 10). */
(function () {
	"use strict";

	const METODO = "/api/method/gris.api.notificacoes.push.";
	const DISPENSADO_ATE = "gris-push-dispensado-ate";
	const RESSINCRONIZADO_EM = "gris-push-ressincronizado-em";
	const DISPENSA_MS = 30 * 24 * 3600 * 1000;
	const RESSINCRONIZA_MS = 6 * 3600 * 1000;
	const ESPERA_DO_SW_MS = 10000;
	const CELULAR = window.matchMedia("(max-width: 767px)");

	// ─── API ────────────────────────────────────────────────────────────────

	function csrf() {
		return (window.frappe && window.frappe.csrf_token) || "";
	}

	function mensagemDoServidor(dados) {
		try {
			const lista = JSON.parse(dados._server_messages || "[]");
			const primeira = lista.length ? JSON.parse(lista[0]) : null;
			const texto = primeira && (primeira.message || primeira);
			if (typeof texto === "string") {
				// Documento inerte (não carrega imagem nem roda script): só tira a marcação.
				const doc = new DOMParser().parseFromString(texto, "text/html");
				return (doc.body.textContent || "").trim();
			}
		} catch (e) {
			// sem mensagem legível
		}
		return "";
	}

	async function chamar(metodo, { params, corpo } = {}) {
		const post = corpo !== undefined;
		let url = METODO + metodo;
		if (params) {
			const busca = new URLSearchParams();
			Object.entries(params).forEach(([k, v]) => {
				if (v !== undefined && v !== null && v !== "") busca.set(k, String(v));
			});
			if (busca.toString()) url += "?" + busca.toString();
		}
		const resposta = await fetch(url, {
			method: post ? "POST" : "GET",
			credentials: "same-origin",
			headers: post
				? {
						Accept: "application/json",
						"Content-Type": "application/json",
						"X-Frappe-CSRF-Token": csrf(),
				  }
				: { Accept: "application/json" },
			body: post ? JSON.stringify(corpo || {}) : undefined,
		});
		const dados = await resposta.json().catch(() => ({}));
		if (!resposta.ok) {
			const erro = new Error(mensagemDoServidor(dados) || "Falha em " + metodo);
			erro.status = resposta.status;
			erro.doServidor = Boolean(mensagemDoServidor(dados));
			throw erro;
		}
		return dados.message;
	}

	// ─── Aparelho ───────────────────────────────────────────────────────────

	function configuracao() {
		const no = document.getElementById("notif-push-config");
		try {
			return JSON.parse((no && no.textContent) || "{}");
		} catch (e) {
			return {};
		}
	}

	function chavePublica() {
		return String(configuracao().chave || "").trim();
	}

	/** Marca (hash) de quem está logado: o intervalo da ressincronização vale por pessoa. */
	function marcaDoUsuario() {
		return String(configuracao().marca || "");
	}

	function marcarRessincronizado() {
		try {
			localStorage.setItem(RESSINCRONIZADO_EM, marcaDoUsuario() + "|" + Date.now());
		} catch (e) {
			// navegação privada sem localStorage
		}
	}

	function ressincronizadoHaPouco() {
		try {
			const [marca, quando] = (localStorage.getItem(RESSINCRONIZADO_EM) || "").split("|");
			// Outra pessoa entrou neste navegador: confere já, sem esperar as 6 h.
			if (marca !== marcaDoUsuario()) return false;
			return Date.now() - (Number(quando) || 0) < RESSINCRONIZA_MS;
		} catch (e) {
			return false;
		}
	}

	function ehIos() {
		const ua = navigator.userAgent;
		return (
			/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)
		);
	}

	function ehInstalado() {
		return (
			window.matchMedia("(display-mode: standalone)").matches ||
			window.navigator.standalone === true
		);
	}

	function plataforma() {
		if (ehIos()) return "iOS";
		if (/Android/.test(navigator.userAgent)) return "Android";
		return "Computador";
	}

	function rotuloDoAparelho() {
		const ua = navigator.userAgent;
		let sistema = "Computador";
		if (ehIos()) sistema = /iPad/.test(ua) || /Macintosh/.test(ua) ? "iPad" : "iPhone";
		else if (/Android/.test(ua)) sistema = "Android";
		else if (/Windows/.test(ua)) sistema = "Windows";
		else if (/Mac OS X/.test(ua)) sistema = "Mac";
		else if (/Linux|CrOS/.test(ua)) sistema = "Linux";

		if (ehInstalado()) {
			return sistema + " · " + (ehIos() ? "app na Tela de Início" : "app instalado");
		}
		let navegador = "navegador";
		if (/Edg\//.test(ua)) navegador = "Edge";
		else if (/SamsungBrowser/.test(ua)) navegador = "Samsung Internet";
		else if (/OPR\//.test(ua)) navegador = "Opera";
		else if (/Firefox|FxiOS/.test(ua)) navegador = "Firefox";
		else if (/Chrome|CriOS/.test(ua)) navegador = "Chrome";
		else if (/Safari/.test(ua)) navegador = "Safari";
		return sistema + " · " + navegador;
	}

	function suportaPush() {
		return (
			window.isSecureContext &&
			"serviceWorker" in navigator &&
			"PushManager" in window &&
			"Notification" in window
		);
	}

	/** "ativo" | "desligado" | "bloqueado" | "iphone-safari" | "sem-suporte" */
	async function situacao() {
		if (!suportaPush()) return ehIos() && !ehInstalado() ? "iphone-safari" : "sem-suporte";
		if (Notification.permission === "denied") return "bloqueado";
		const inscricao = await inscricaoAtual();
		return inscricao && Notification.permission === "granted" ? "ativo" : "desligado";
	}

	async function registro() {
		const existente = await navigator.serviceWorker.getRegistration("/");
		const reg =
			existente || (await navigator.serviceWorker.register("/sw.js", { scope: "/" }));
		if (reg.active) return reg;
		return Promise.race([
			navigator.serviceWorker.ready,
			new Promise((_, rejeita) =>
				setTimeout(
					() => rejeita(new Error("service worker não ficou pronto")),
					ESPERA_DO_SW_MS
				)
			),
		]);
	}

	async function inscricaoAtual() {
		if (!suportaPush()) return null;
		const reg = await navigator.serviceWorker.getRegistration("/");
		return reg ? reg.pushManager.getSubscription() : null;
	}

	function chaveEmBytes(base64url) {
		const base64 = (base64url + "=".repeat((4 - (base64url.length % 4)) % 4))
			.replace(/-/g, "+")
			.replace(/_/g, "/");
		const cru = atob(base64);
		return Uint8Array.from(cru, (c) => c.charCodeAt(0));
	}

	async function hashDoEndpoint(endpoint) {
		const dados = new TextEncoder().encode(endpoint.trim());
		const resumo = await crypto.subtle.digest("SHA-256", dados);
		return Array.from(new Uint8Array(resumo), (b) => b.toString(16).padStart(2, "0")).join("");
	}

	// ─── Ativar e desligar ──────────────────────────────────────────────────

	/** Chamada dentro do toque. Resolve "ativo", "bloqueado" ou "cancelado"; lança em erro. */
	async function ativar() {
		// Primeira coisa do gesto: o Safari descarta o gesto depois de qualquer await.
		const permissao = await Notification.requestPermission();
		if (permissao === "denied") return "bloqueado";
		if (permissao !== "granted") return "cancelado";

		const reg = await registro();
		let inscricao = await reg.pushManager.getSubscription();
		if (!inscricao) {
			inscricao = await reg.pushManager.subscribe({
				userVisibleOnly: true,
				applicationServerKey: chaveEmBytes(chavePublica()),
			});
		}
		const json = inscricao.toJSON();
		try {
			await chamar("inscrever", {
				corpo: {
					endpoint: json.endpoint,
					p256dh: (json.keys && json.keys.p256dh) || "",
					auth: (json.keys && json.keys.auth) || "",
					dispositivo: rotuloDoAparelho(),
					plataforma: plataforma(),
				},
			});
		} catch (erro) {
			// O Gris não guardou: a inscrição do navegador não pode ficar órfã.
			await inscricao.unsubscribe().catch(() => null);
			throw erro;
		}
		marcarRessincronizado();
		try {
			localStorage.removeItem(DISPENSADO_ATE);
		} catch (e) {
			// navegação privada sem localStorage
		}
		anunciar("ativo");
		return "ativo";
	}

	async function desligar() {
		const inscricao = await inscricaoAtual();
		if (inscricao) {
			await chamar("desinscrever", { corpo: { endpoint: inscricao.endpoint } }).catch(
				() => null
			);
			await inscricao.unsubscribe().catch(() => null);
		}
		anunciar("desligado");
	}

	/** Na saída do Gris: este aparelho para de receber os avisos de quem saiu. Nunca trava. */
	function antesDeSair() {
		const tarefa = (async () => {
			const inscricao = await inscricaoAtual();
			if (!inscricao) return;
			await chamar("desinscrever", { corpo: { endpoint: inscricao.endpoint } }).catch(
				() => null
			);
			await inscricao.unsubscribe().catch(() => null);
		})().catch(() => null);
		return Promise.race([tarefa, new Promise((resolve) => setTimeout(resolve, 2500))]);
	}

	/** Ao abrir o app: o aparelho continua valendo para quem está logado? */
	async function ressincronizar() {
		if (!suportaPush() || Notification.permission !== "granted") return;
		if (ressincronizadoHaPouco()) return;
		const inscricao = await inscricaoAtual();
		if (!inscricao) return;
		const json = inscricao.toJSON();
		const resposta = await chamar("ressincronizar", {
			corpo: {
				endpoint: json.endpoint,
				p256dh: (json.keys && json.keys.p256dh) || "",
				auth: (json.keys && json.keys.auth) || "",
			},
		}).catch(() => null);
		if (!resposta) return;
		if (!resposta.existe) {
			// Removido em outro aparelho, ocioso, ou ativado por outra pessoa neste navegador.
			await inscricao.unsubscribe().catch(() => null);
			anunciar("desligado");
		}
		marcarRessincronizado();
	}

	function anunciar(estado) {
		document.dispatchEvent(new CustomEvent("gris:push-estado", { detail: { estado } }));
	}

	// ─── Convite (A · B · C) ────────────────────────────────────────────────

	const convite = {
		dialogo: null,
		origem: null,

		iniciar() {
			this.dialogo = document.querySelector("[data-notif-convite]");
			if (!this.dialogo) return;
			this.dialogo.setAttribute("tabindex", "-1");
			this.dialogo.addEventListener("close", () => this.aoFechar());
			this.dialogo
				.querySelectorAll("[data-notif-convite-fechar]")
				.forEach((b) => b.addEventListener("click", () => this.fechar()));
			this.dialogo.querySelector("[data-notif-agora-nao]").addEventListener("click", () => {
				dispensar();
				this.fechar();
			});
			this.dialogo
				.querySelector("[data-notif-ativar]")
				.addEventListener("click", (evento) => this.aoAtivar(evento.currentTarget));
			this.dialogo
				.querySelector("[data-notif-verificar]")
				.addEventListener("click", () => this.verificarDeNovo());
			// Toque no fundo fecha (o <dialog> recebe o clique fora da caixa).
			this.dialogo.addEventListener("click", (evento) => {
				if (evento.target !== this.dialogo) return;
				const caixa = this.dialogo.getBoundingClientRect();
				const fora =
					evento.clientX < caixa.left ||
					evento.clientX > caixa.right ||
					evento.clientY < caixa.top ||
					evento.clientY > caixa.bottom;
				if (fora) this.fechar();
			});
		},

		etapa(nome) {
			this.dialogo.querySelectorAll("[data-notif-convite-etapa]").forEach((s) => {
				s.hidden = s.dataset.notifConviteEtapa !== nome;
			});
			const visivel = this.dialogo.querySelector(`[data-notif-convite-etapa="${nome}"] h2`);
			if (visivel) {
				if (!visivel.id) visivel.id = "notif-convite-titulo-" + nome;
				this.dialogo.setAttribute("aria-labelledby", visivel.id);
			}
			if (nome === "bloqueado") {
				const minha = plataforma();
				this.dialogo.querySelectorAll("[data-notif-como]").forEach((bloco) => {
					bloco.hidden = bloco.dataset.notifComo !== minha;
				});
			}
			this.erro("");
		},

		erro(texto) {
			const no = this.dialogo.querySelector("[data-notif-convite-erro]");
			no.textContent = texto;
			no.hidden = !texto;
		},

		abrir(nome, origem) {
			if (!this.dialogo) return;
			this.origem = origem || document.activeElement;
			const painel = document.querySelector("[data-notif-painel]");
			if (painel && painel.open) painel.close();
			this.etapa(nome);
			if (!this.dialogo.open) this.dialogo.showModal();
			document.documentElement.classList.add("notif-folha-aberta");
			const foco =
				this.dialogo.querySelector(
					`[data-notif-convite-etapa="${nome}"] .notif-convite__acoes button`
				) || this.dialogo;
			foco.focus({ preventScroll: true });
		},

		fechar() {
			if (this.dialogo && this.dialogo.open) this.dialogo.close();
			this.aoFechar();
		},

		aoFechar() {
			document.documentElement.classList.remove("notif-folha-aberta");
			if (this.origem && document.contains(this.origem) && this.origem.focus) {
				this.origem.focus({ preventScroll: true });
			}
			this.origem = null;
		},

		ocupado(botao, sim) {
			botao.disabled = sim;
			botao.setAttribute("aria-busy", sim ? "true" : "false");
			botao.querySelector("[data-notif-ativar-texto]").textContent = sim
				? "Ativando…"
				: "Ativar notificações";
		},

		async aoAtivar(botao) {
			this.ocupado(botao, true);
			this.erro("");
			try {
				const resultado = await ativar();
				if (resultado === "bloqueado") {
					this.etapa("bloqueado");
				} else if (resultado === "ativo") {
					this.fechar();
					aviso("Pronto! As notificações estão ligadas neste aparelho.", "success");
				}
			} catch (erro) {
				this.erro(
					erro.doServidor
						? erro.message
						: "Não foi possível ativar agora. Confira a conexão e tente de novo."
				);
			} finally {
				this.ocupado(botao, false);
			}
		},

		verificarDeNovo() {
			const resultado = this.dialogo.querySelector("[data-notif-verificar-resultado]");
			if (Notification.permission === "denied") {
				resultado.textContent =
					"Ainda está bloqueado. Depois de liberar nas configurações, volte aqui.";
				resultado.hidden = false;
				return;
			}
			resultado.hidden = true;
			this.etapa("convite");
		},
	};

	function aviso(titulo, categoria) {
		if (!document.getElementById("toaster")) return;
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: {
					config: { category: categoria || "info", title: titulo, duration: 5000 },
				},
			})
		);
	}

	/** O convite certo para a situação do aparelho. */
	async function oferecer(origem) {
		const estado = await situacao();
		if (estado === "iphone-safari") convite.abrir("iphone", origem);
		else if (estado === "bloqueado") convite.abrir("bloqueado", origem);
		else if (estado === "desligado") convite.abrir("convite", origem);
	}

	// ─── Banner do painel ───────────────────────────────────────────────────

	function dispensado() {
		try {
			return Number(localStorage.getItem(DISPENSADO_ATE) || 0) > Date.now();
		} catch (e) {
			return false;
		}
	}

	function dispensar() {
		try {
			localStorage.setItem(DISPENSADO_ATE, String(Date.now() + DISPENSA_MS));
		} catch (e) {
			// ignora
		}
		atualizarBanner();
	}

	async function atualizarBanner() {
		const banner = document.querySelector("[data-notif-banner]");
		if (!banner) return;
		const estado = await situacao();
		// Bloqueado ou sem suporte: o banner some (não insistir).
		banner.hidden = dispensado() || !["desligado", "iphone-safari"].includes(estado);
	}

	function iniciarBanner() {
		const banner = document.querySelector("[data-notif-banner]");
		if (!banner) return;
		banner
			.querySelector("[data-notif-banner-ativar]")
			.addEventListener("click", (evento) =>
				oferecer(document.querySelector("[data-notif-sino]"))
			);
		banner
			.querySelector("[data-notif-banner-dispensar]")
			.addEventListener("click", () => dispensar());
		atualizarBanner();
		document.addEventListener("gris:push-estado", atualizarBanner);
	}

	// ─── Preferências ───────────────────────────────────────────────────────

	const preferencias = {
		cartao: null,

		iniciar() {
			this.cartao = document.querySelector("[data-notif-pref]");
			if (!this.cartao) return;
			this.interruptor = this.cartao.querySelector("[data-notif-pref-interruptor]");
			this.teste = this.cartao.querySelector("[data-notif-pref-teste]");
			this.situacaoNo = this.cartao.querySelector("[data-notif-pref-situacao]");
			this.cartao.querySelector("[data-notif-pref-aparelho]").textContent =
				rotuloDoAparelho();
			if (plataforma() === "Computador" && window.grisNotificacoes) {
				this.cartao
					.querySelector("[data-notif-pref-icone]")
					.replaceChildren(window.grisNotificacoes.icone("monitor", "sm"));
			}
			this.estado = "desligado";

			this.interruptor.addEventListener("change", () => this.aoAlternar());
			this.teste.addEventListener("click", () => this.enviarTeste());
			document.addEventListener("gris:push-estado", () => this.atualizar());
			this.atualizar();
		},

		mensagem(texto) {
			this.situacaoNo.textContent = texto;
			this.situacaoNo.hidden = !texto;
		},

		async atualizar() {
			const estado = await situacao();
			this.estado = estado;
			this.interruptor.checked = estado === "ativo";
			this.interruptor.disabled = estado === "sem-suporte";
			this.teste.hidden = estado !== "ativo";
			const textos = {
				"sem-suporte":
					"Este navegador não recebe notificações. Os avisos continuam na central e o que é importante chega pelo WhatsApp.",
				"iphone-safari":
					"No iPhone, primeiro ponha o Gris na Tela de Início. Toque no interruptor para ver como.",
				bloqueado:
					"As notificações estão bloqueadas neste aparelho. Toque no interruptor para ver como liberar.",
			};
			this.mensagem(textos[estado] || "");
			await this.listarOutros();
		},

		async listarOutros() {
			const bloco = this.cartao.querySelector("[data-notif-pref-outros]");
			const lista = this.cartao.querySelector("[data-notif-pref-lista]");
			let dados;
			try {
				const inscricao = await inscricaoAtual();
				const hash = inscricao ? await hashDoEndpoint(inscricao.endpoint) : "";
				dados = await chamar("meus_aparelhos", { params: { endpoint_hash: hash } });
			} catch (e) {
				bloco.hidden = true;
				return;
			}
			const outros = (dados.aparelhos || []).filter((a) => !a.este);
			lista.replaceChildren(...outros.map((a) => this.itemDeAparelho(a)));
			bloco.hidden = !outros.length;
		},

		itemDeAparelho(aparelho) {
			const N = window.grisNotificacoes;
			const li = document.createElement("li");
			li.className = "notif-pref__aparelho";
			const icone = N.icone(
				aparelho.plataforma === "Computador" ? "monitor" : "smartphone",
				"sm"
			);
			icone.classList.add("notif-pref__aparelho-icone");
			li.appendChild(icone);
			const texto = N.el("div", "notif-pref__aparelho-texto");
			texto.appendChild(N.el("span", "notif-pref__nome", aparelho.dispositivo));
			const partes = [];
			if (aparelho.ativado_em) partes.push("Ativado em " + aparelho.ativado_em);
			if (aparelho.ultimo_aviso) partes.push("último aviso " + aparelho.ultimo_aviso);
			texto.appendChild(N.el("span", "notif-pref__detalhe", partes.join(" · ")));
			li.appendChild(texto);
			const remover = N.el("button", "btn-sm-outline notif-pref__remover", "Remover");
			remover.type = "button";
			remover.setAttribute("aria-label", "Remover " + aparelho.dispositivo);
			remover.addEventListener("click", async () => {
				remover.disabled = true;
				try {
					await chamar("remover_aparelho", { corpo: { name: aparelho.name } });
					li.remove();
					if (!this.cartao.querySelector("[data-notif-pref-lista] li")) {
						this.cartao.querySelector("[data-notif-pref-outros]").hidden = true;
					}
					aviso(
						"Aparelho removido. Ele não recebe mais as notificações do Gris.",
						"success"
					);
				} catch (e) {
					remover.disabled = false;
					aviso("Não foi possível remover agora. Tente de novo.", "error");
				}
			});
			li.appendChild(remover);
			return li;
		},

		async aoAlternar() {
			const ligar = this.interruptor.checked;
			// Sem await antes do pedido de permissão: o Safari perderia o gesto. Usa o estado
			// lido na última atualização do cartão.
			const estado = this.estado;
			if (ligar && estado !== "desligado") {
				// iPhone no Safari ou bloqueado: explica em vez de pedir.
				this.interruptor.checked = false;
				oferecer(this.interruptor);
				return;
			}
			this.interruptor.disabled = true;
			try {
				if (ligar) {
					const resultado = await ativar();
					if (resultado === "bloqueado") convite.abrir("bloqueado", this.interruptor);
					else if (resultado === "ativo")
						aviso("Pronto! As notificações estão ligadas neste aparelho.", "success");
				} else {
					await desligar();
					aviso("Notificações desligadas neste aparelho.", "info");
				}
			} catch (erro) {
				this.mensagem(
					erro.doServidor
						? erro.message
						: "Não foi possível mudar agora. Confira a conexão e tente de novo."
				);
			} finally {
				this.interruptor.disabled = false;
				await this.atualizar();
			}
		},

		async enviarTeste() {
			this.teste.disabled = true;
			try {
				await chamar("enviar_teste", { corpo: {} });
				aviso("Teste enviado. O aviso deve aparecer em instantes.", "success");
			} catch (erro) {
				aviso(
					erro.status === 429
						? "Calma! Espere um minuto para enviar outro teste."
						: erro.message || "Não foi possível enviar o teste.",
					"error"
				);
			} finally {
				setTimeout(() => (this.teste.disabled = false), 3000);
			}
		},
	};

	// ─── Início ─────────────────────────────────────────────────────────────

	function iniciar() {
		if (!chavePublica()) return;
		convite.iniciar();
		iniciarBanner();
		preferencias.iniciar();
		ressincronizar().catch(() => null);
		// Push chegou com a aba aberta: o contador do sino acompanha.
		document.addEventListener("gris:push", () => {
			if (window.grisNotificacoes) window.grisNotificacoes.atualizarContagem();
		});
	}

	window.grisPush = { antesDeSair, oferecer, situacao };

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", iniciar);
	} else {
		iniciar();
	}
})();
