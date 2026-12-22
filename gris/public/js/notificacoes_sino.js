/* Central de notificações: sino da topbar + painel (computador: <dialog> não modal ancorado no
   sino; celular: folha com showModal). Também expõe window.grisNotificacoes, usado pela página
   /notificacoes. Todo texto entra por textContent: nada de innerHTML com dado.
   Spec: docs/specs/central-de-notificacoes/spec.md (RF-01 a RF-05). */
(function () {
	"use strict";

	const METODO = "/api/method/gris.api.notificacoes.central.";
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg";
	const MASCOTE_VAZIO = "/assets/gris/images/gris-character/gris-sad.png";
	const INTERVALO_MS = 60000;
	const CELULAR = window.matchMedia("(max-width: 767px)");

	// ─── API ────────────────────────────────────────────────────────────────

	function csrf() {
		return (window.frappe && window.frappe.csrf_token) || "";
	}

	async function chamar(metodo, { params, corpo } = {}) {
		const post = corpo !== undefined;
		let url = METODO + metodo;
		if (params) {
			const busca = new URLSearchParams();
			Object.entries(params).forEach(([k, v]) => {
				if (v !== undefined && v !== null && v !== "") busca.set(k, String(v));
			});
			const texto = busca.toString();
			if (texto) url += "?" + texto;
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
		if (!resposta.ok) {
			const erro = new Error("Falha em " + metodo + ": " + resposta.status);
			erro.status = resposta.status;
			throw erro;
		}
		const dados = await resposta.json();
		return dados.message;
	}

	const api = {
		listar: (params) => chamar("listar", { params }),
		contar: () => chamar("contar_nao_lidas"),
		marcarLida: (name) => chamar("marcar_lida", { corpo: { name } }),
		marcarTodas: () => chamar("marcar_todas_lidas", { corpo: {} }),
		mensagemWhatsapp: (name) => chamar("mensagem_whatsapp", { params: { name } }),
	};

	// ─── Montagem de DOM ────────────────────────────────────────────────────

	function el(tag, classe, texto) {
		const no = document.createElement(tag);
		if (classe) no.className = classe;
		if (texto !== undefined && texto !== null) no.textContent = texto;
		return no;
	}

	function icone(nome, tamanho) {
		const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
		svg.setAttribute("class", "ds-lucide ds-lucide--" + (tamanho || "sm"));
		svg.setAttribute("viewBox", "0 0 24 24");
		svg.setAttribute("aria-hidden", "true");
		svg.setAttribute("focusable", "false");
		const uso = document.createElementNS("http://www.w3.org/2000/svg", "use");
		uso.setAttribute("href", SPRITE + "#" + nome);
		svg.appendChild(uso);
		return svg;
	}

	// Ícones de categoria (ICONE_DA_CATEGORIA em gris/utils/notificacoes_tipos.py). O nome vem
	// nos dados da página; no href do <use> só entra o valor deste mapa, nunca o texto recebido.
	const ICONES_DE_CATEGORIA = {
		wallet: "wallet",
		"id-card": "id-card",
		"key-round": "key-round",
		tent: "tent",
		calendar: "calendar",
		lightbulb: "lightbulb",
		"party-popper": "party-popper",
		"folder-kanban": "folder-kanban",
		"hand-heart": "hand-heart",
		users: "users",
		bell: "bell",
	};

	function iconeDaCategoria(item, tamanho) {
		const circulo = el(
			"span",
			"notif-icone notif-cat notif-cat--" + (item.classe || "sistema")
		);
		circulo.setAttribute("aria-hidden", "true");
		const nome = Object.prototype.hasOwnProperty.call(ICONES_DE_CATEGORIA, item.icone)
			? ICONES_DE_CATEGORIA[item.icone]
			: "bell";
		circulo.appendChild(icone(nome, tamanho || "sm"));
		return circulo;
	}

	function textoNaoLidas(n) {
		if (!n) return "";
		return n === 1 ? "1 não lida" : n + " não lidas";
	}

	function itemDoPainel(item) {
		const li = el("li");
		const link = el("a", "notif-item" + (item.lida ? "" : " notif-item--nova"));
		link.href = item.url;
		link.dataset.notifName = item.name;
		link.appendChild(iconeDaCategoria(item));

		const corpo = el("span", "notif-item__corpo");
		corpo.appendChild(el("span", "notif-item__titulo", item.titulo));
		if (item.resumo) corpo.appendChild(el("span", "notif-item__resumo", item.resumo));
		const meta = el("span", "notif-item__meta");
		meta.appendChild(el("span", "", item.quando));
		const ponto = el("span", "", "·");
		ponto.setAttribute("aria-hidden", "true");
		meta.appendChild(ponto);
		meta.appendChild(el("span", "", item.canais_texto));
		if (item.rotulo_acao) meta.appendChild(el("span", "notif-item__acao", item.rotulo_acao));
		corpo.appendChild(meta);
		link.appendChild(corpo);

		const marca = el("span", "notif-ponto");
		marca.setAttribute("aria-hidden", "true");
		link.appendChild(marca);
		if (!item.lida) link.appendChild(el("span", "notif-sr", "Não lida"));
		li.appendChild(link);
		return li;
	}

	function esqueleto(qtd, tag) {
		const frag = document.createDocumentFragment();
		for (let i = 0; i < qtd; i++) {
			const li = el(tag || "li", "notif-esqueleto");
			li.setAttribute("aria-hidden", "true");
			li.appendChild(el("span", "notif-esqueleto__bola"));
			const linhas = el("span", "notif-esqueleto__linhas");
			const a = el("span", "notif-esqueleto__linha");
			a.style.width = "62%";
			const b = el("span", "notif-esqueleto__linha");
			b.style.width = "90%";
			linhas.append(a, b);
			li.appendChild(linhas);
			frag.appendChild(li);
		}
		return frag;
	}

	function aviso({ titulo, texto, imagem, acao }) {
		const caixa = el("div", "notif-aviso");
		if (imagem) {
			const img = el("img");
			img.src = imagem;
			img.alt = "";
			img.loading = "lazy";
			caixa.appendChild(img);
		}
		caixa.appendChild(el("p", "notif-aviso__titulo", titulo));
		if (texto) caixa.appendChild(el("p", "notif-aviso__texto", texto));
		if (acao) {
			const botao = el("button", "btn-sm-outline", acao.rotulo);
			botao.type = "button";
			botao.addEventListener("click", acao.aoClicar);
			caixa.appendChild(botao);
		}
		return caixa;
	}

	// ─── Contador (sino) ────────────────────────────────────────────────────

	const estado = { naoLidas: null };

	function aplicarContador(n) {
		n = Math.max(0, Number(n) || 0);
		const anterior = estado.naoLidas;
		estado.naoLidas = n;
		document.querySelectorAll("[data-notif-sino]").forEach((sino) => {
			sino.setAttribute(
				"aria-label",
				n ? "Notificações, " + textoNaoLidas(n) : "Notificações"
			);
			const contador = sino.querySelector("[data-notif-contador]");
			if (!contador) return;
			contador.textContent = n > 9 ? "9+" : String(n);
			contador.hidden = n === 0;
			if (anterior !== null && n > anterior) {
				contador.removeAttribute("data-novo");
				void contador.offsetWidth; // reinicia a animação
				contador.setAttribute("data-novo", "");
			}
		});
		document.querySelectorAll("[data-notif-contagem]").forEach((no) => {
			no.textContent = textoNaoLidas(n);
		});
		document.querySelectorAll("[data-notif-marcar-todas]").forEach((botao) => {
			botao.hidden = n === 0;
		});
		if (anterior !== n) {
			document.dispatchEvent(
				new CustomEvent("gris:notificacoes", { detail: { naoLidas: n, anterior } })
			);
		}
	}

	async function atualizarContagem() {
		try {
			const dados = await api.contar();
			aplicarContador(dados.nao_lidas);
		} catch (erro) {
			// Contador é acessório: falha silenciosa, tenta de novo no próximo ciclo.
		}
	}

	// ─── Painel ─────────────────────────────────────────────────────────────

	let painel = null;
	let sino = null;
	let lista = null;
	let carregando = false;

	function aberto() {
		return Boolean(painel && painel.open);
	}

	function posicionar() {
		if (!painel || !sino || CELULAR.matches) return;
		const caixa = sino.getBoundingClientRect();
		painel.style.setProperty("--notif-painel-top", Math.round(caixa.bottom + 8) + "px");
		const direita = Math.max(8, Math.round(window.innerWidth - caixa.right));
		painel.style.setProperty("--notif-painel-right", direita + "px");
	}

	async function carregarLista() {
		if (!lista || carregando) return;
		carregando = true;
		lista.setAttribute("aria-busy", "true");
		if (!lista.children.length || lista.querySelector(".notif-aviso")) {
			lista.replaceChildren(esqueleto(4));
		}
		try {
			const dados = await api.listar({ limite: 10 });
			aplicarContador(dados.nao_lidas);
			if (!dados.itens.length) {
				const li = el("li");
				li.appendChild(
					aviso({
						titulo: "Nenhuma notificação por aqui",
						texto: "Quando o Gris mandar algo para você, aparece aqui.",
						imagem: MASCOTE_VAZIO,
					})
				);
				lista.replaceChildren(li);
			} else {
				lista.replaceChildren(...dados.itens.map(itemDoPainel));
			}
		} catch (erro) {
			const li = el("li");
			li.appendChild(
				aviso({
					titulo: "Não foi possível carregar as notificações.",
					texto: "Confira sua conexão e tente de novo.",
					acao: { rotulo: "Tentar de novo", aoClicar: () => carregarLista() },
				})
			);
			lista.replaceChildren(li);
		} finally {
			carregando = false;
			lista.setAttribute("aria-busy", "false");
		}
	}

	function aoClicarFora(evento) {
		if (!aberto() || CELULAR.matches) return;
		if (painel.contains(evento.target) || sino.contains(evento.target)) return;
		fechar(false);
	}

	function aoTeclar(evento) {
		if (evento.key === "Escape" && aberto() && !CELULAR.matches) {
			evento.preventDefault();
			fechar(true);
		}
	}

	function abrir() {
		if (!painel || aberto()) return;
		if (CELULAR.matches) {
			painel.showModal();
			document.documentElement.classList.add("notif-folha-aberta");
		} else {
			posicionar();
			painel.show();
		}
		sino.setAttribute("aria-expanded", "true");
		painel.focus({ preventScroll: true });
		carregarLista();
	}

	function fechar(devolverFoco) {
		if (!painel || !aberto()) return;
		painel.close();
		// O evento "close" chega depois (tarefa na fila): o estado do sino muda já.
		aoFechar();
		if (devolverFoco !== false) sino.focus({ preventScroll: true });
	}

	function aoFechar() {
		sino.setAttribute("aria-expanded", "false");
		document.documentElement.classList.remove("notif-folha-aberta");
	}

	async function marcarTodas(botao) {
		botao.disabled = true;
		try {
			await api.marcarTodas();
			aplicarContador(0);
			if (lista) {
				lista.querySelectorAll(".notif-item--nova").forEach((item) => {
					item.classList.remove("notif-item--nova");
					item.querySelectorAll(".notif-sr").forEach((no) => no.remove());
				});
			}
		} catch (erro) {
			if (window.frappe && frappe.show_alert) {
				frappe.show_alert({
					message: "Não foi possível marcar como lidas.",
					indicator: "red",
				});
			}
		} finally {
			botao.disabled = false;
		}
	}

	function iniciarPainel() {
		sino = document.querySelector("[data-notif-sino]");
		painel = document.querySelector("[data-notif-painel]");
		if (!sino || !painel) return;
		lista = painel.querySelector("[data-notif-lista]");
		painel.setAttribute("tabindex", "-1");

		sino.addEventListener("click", () => (aberto() ? fechar(true) : abrir()));
		painel.addEventListener("close", aoFechar);
		painel.addEventListener("cancel", () =>
			document.documentElement.classList.remove("notif-folha-aberta")
		);
		painel.querySelector("[data-notif-fechar]").addEventListener("click", () => fechar(true));
		painel
			.querySelectorAll("[data-notif-marcar-todas]")
			.forEach((botao) => botao.addEventListener("click", () => marcarTodas(botao)));
		// Folha do celular: toque no fundo escurecido fecha.
		painel.addEventListener("click", (evento) => {
			if (evento.target !== painel || !CELULAR.matches) return;
			const caixa = painel.getBoundingClientRect();
			const dentro =
				evento.clientX >= caixa.left &&
				evento.clientX <= caixa.right &&
				evento.clientY >= caixa.top &&
				evento.clientY <= caixa.bottom;
			if (!dentro) fechar(true);
		});
		document.addEventListener("pointerdown", aoClicarFora);
		document.addEventListener("keydown", aoTeclar);
		window.addEventListener("resize", () => {
			if (!aberto()) return;
			// Trocou de computador para celular (ou o contrário) com o painel aberto: fecha.
			const modal = painel.matches(":modal");
			if (modal !== CELULAR.matches) fechar(false);
			else posicionar();
		});
	}

	// ─── Ciclo de vida ──────────────────────────────────────────────────────

	function iniciar() {
		const contador = document.querySelector("[data-notif-contador]");
		if (contador) {
			const texto = contador.hidden ? "0" : contador.textContent.trim();
			estado.naoLidas = texto === "9+" ? 10 : Number(texto) || 0;
		}
		document.querySelectorAll("[data-notif-contagem]").forEach((no) => {
			no.textContent = textoNaoLidas(estado.naoLidas || 0);
		});
		document.querySelectorAll("[data-notif-marcar-todas]").forEach((botao) => {
			botao.hidden = !estado.naoLidas;
		});
		iniciarPainel();

		// Socket.io não chega no portal em todo ambiente: consulta periódica com a aba visível.
		window.setInterval(() => {
			if (document.visibilityState === "visible") atualizarContagem();
		}, INTERVALO_MS);
		document.addEventListener("visibilitychange", () => {
			if (document.visibilityState === "visible") atualizarContagem();
		});
		// Voltar para a página pelo histórico (bfcache) traz o contador antigo.
		window.addEventListener("pageshow", (evento) => {
			if (evento.persisted) atualizarContagem();
		});
	}

	window.grisNotificacoes = {
		api,
		el,
		icone,
		iconeDaCategoria,
		aviso,
		esqueleto,
		textoNaoLidas,
		aplicarContador,
		atualizarContagem,
		MASCOTE_VAZIO,
	};

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", iniciar);
	} else {
		iniciar();
	}
})();
