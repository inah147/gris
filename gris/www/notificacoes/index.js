/* /notificacoes — lista completa da central. Depende de window.grisNotificacoes
   (public/js/notificacoes_sino.js, defer), por isso só começa no DOMContentLoaded. */
document.addEventListener("DOMContentLoaded", () => {
	"use strict";

	const raiz = document.querySelector("[data-notif-pg]");
	const N = window.grisNotificacoes;
	const fonte = document.getElementById("notif-pg-dados");
	if (!raiz || !N || !fonte) return;

	const dados = JSON.parse(fonte.textContent || "{}");
	const lista = raiz.querySelector("[data-notif-pg-lista]");
	const botaoMais = raiz.querySelector("[data-notif-pg-mais]");
	const botaoMarcar = raiz.querySelector("[data-notif-pg-marcar]");
	const seletor = raiz.querySelector("[data-notif-pg-categoria]");
	const numeroNaoLidas = raiz.querySelector("[data-notif-pg-numero]");
	const abas = Array.from(raiz.querySelectorAll("[data-notif-pg-aba]"));

	const filtro = { aba: "todas", categoria: "" };
	let proximo = null;
	let pedido = 0; // descarta respostas de filtros que já foram trocados

	const ESTADO_DO_SELO = {
		"na fila": "espera",
		"não enviada": "falha",
		enviada: "neutro",
		entregue: "info",
		lida: "ok",
		recebida: "ok",
		"não entregue": "falha",
	};

	// ─── Itens ──────────────────────────────────────────────────────────────

	function selo(canal) {
		const s = N.el(
			"span",
			"notif-selo notif-selo--" + (ESTADO_DO_SELO[canal.estado] || "neutro")
		);
		s.appendChild(N.icone(canal.canal === "whatsapp" ? "message-circle" : "smartphone", "sm"));
		s.appendChild(document.createTextNode(canal.rotulo));
		return s;
	}

	function marcarNoDom(cartao) {
		cartao.classList.remove("notif-cartao--nova");
		cartao.querySelectorAll(".notif-sr, [data-notif-pg-lida]").forEach((no) => no.remove());
		const acao = cartao.querySelector(".notif-cartao__acao");
		if (acao) acao.className = "btn-sm-outline notif-cartao__acao";
	}

	async function marcarLida(item, cartao) {
		try {
			const resposta = await N.api.marcarLida(item.name);
			item.lida = true;
			marcarNoDom(cartao);
			N.aplicarContador(resposta.nao_lidas);
			if (filtro.aba === "nao_lidas") {
				// Na aba "Não lidas" o item sai da lista; o grupo some se ficar vazio.
				const grupo = cartao.closest(".notif-pg__grupo");
				cartao.remove();
				if (grupo && !grupo.querySelector(".notif-cartao")) grupo.remove();
				if (!lista.querySelector(".notif-cartao")) mostrarVazio();
			}
		} catch (erro) {
			if (window.frappe && frappe.show_alert) {
				frappe.show_alert({
					message: "Não foi possível marcar como lida.",
					indicator: "red",
				});
			}
		}
	}

	async function alternarWhatsapp(item, botao, caixa, cartao) {
		const abrir = caixa.hidden;
		botao.setAttribute("aria-expanded", String(abrir));
		botao.textContent = abrir ? "Esconder mensagem do WhatsApp" : "Ver mensagem do WhatsApp";
		if (!abrir) {
			caixa.hidden = true;
			return;
		}
		caixa.hidden = false;
		if (!caixa.dataset.carregada) {
			caixa.textContent = "Carregando…";
			try {
				const resposta = await N.api.mensagemWhatsapp(item.name);
				caixa.textContent = (resposta.conteudo || "").trim() || "Mensagem sem texto.";
				caixa.dataset.carregada = "1";
			} catch (erro) {
				caixa.textContent = "Não foi possível carregar a mensagem.";
			}
		}
		if (!item.lida) marcarLida(item, cartao);
	}

	function cartao(item) {
		const art = N.el("article", "notif-cartao" + (item.lida ? "" : " notif-cartao--nova"));
		art.id = "notif-" + item.name;
		art.dataset.notifName = item.name;
		art.appendChild(N.iconeDaCategoria(item, "md"));

		const corpo = N.el("div", "notif-cartao__corpo");
		const cabeca = N.el("div", "notif-cartao__cabeca");
		const ponto = N.el("span", "notif-ponto");
		ponto.setAttribute("aria-hidden", "true");
		cabeca.appendChild(ponto);
		cabeca.appendChild(N.el("h3", "notif-cartao__titulo", item.titulo));
		if (!item.lida) cabeca.appendChild(N.el("span", "notif-sr", "Não lida"));
		corpo.appendChild(cabeca);
		if (item.resumo) corpo.appendChild(N.el("p", "notif-cartao__resumo", item.resumo));

		const meta = N.el("div", "notif-cartao__meta");
		const quando = N.el("time", "notif-cartao__quando", item.quando);
		quando.dateTime = (item.criada_em || "").replace(" ", "T");
		meta.appendChild(quando);
		(item.canais || []).forEach((canal) => meta.appendChild(selo(canal)));
		corpo.appendChild(meta);

		if (item.tem_mensagem_whatsapp) {
			const botao = N.el("button", "notif-cartao__ver-whats", "Ver mensagem do WhatsApp");
			botao.type = "button";
			const caixa = N.el("div", "notif-cartao__whats");
			caixa.id = "notif-whats-" + item.name;
			caixa.hidden = true;
			botao.setAttribute("aria-expanded", "false");
			botao.setAttribute("aria-controls", caixa.id);
			botao.addEventListener("click", () => alternarWhatsapp(item, botao, caixa, art));
			meta.appendChild(botao);
			corpo.appendChild(caixa);
		}
		art.appendChild(corpo);

		if (item.rotulo_acao) {
			const acao = N.el(
				"a",
				(item.lida ? "btn-sm-outline" : "btn-sm") + " notif-cartao__acao",
				item.rotulo_acao
			);
			acao.href = item.url;
			art.appendChild(acao);
		} else if (!item.lida) {
			const lida = N.el("button", "btn-sm-ghost notif-cartao__acao", "Marcar como lida");
			lida.type = "button";
			lida.dataset.notifPgLida = "1";
			lida.addEventListener("click", () => marcarLida(item, art));
			art.appendChild(lida);
		}
		return art;
	}

	// ─── Lista ──────────────────────────────────────────────────────────────

	function grupoPara(rotulo) {
		const grupos = lista.querySelectorAll(".notif-pg__grupo");
		const ultimo = grupos[grupos.length - 1];
		if (ultimo && ultimo.dataset.grupo === rotulo)
			return ultimo.querySelector(".notif-pg__itens");
		const secao = N.el("section", "notif-pg__grupo");
		secao.dataset.grupo = rotulo;
		const id = "notif-grupo-" + grupos.length;
		const titulo = N.el("h2", "notif-pg__grupo-titulo", rotulo);
		titulo.id = id;
		secao.setAttribute("aria-labelledby", id);
		const itens = N.el("div", "notif-pg__itens");
		secao.append(titulo, itens);
		lista.appendChild(secao);
		return itens;
	}

	function acrescentar(itens) {
		itens.forEach((item) => grupoPara(item.grupo).appendChild(cartao(item)));
	}

	function vazio(titulo, texto, imagem, alt) {
		const secao = N.el("section", "empty notif-pg__vazio");
		const midia = N.el("div", "empty-media");
		const img = N.el("img", "empty-image empty-image--md");
		img.src = imagem;
		img.alt = alt;
		img.decoding = "async";
		midia.appendChild(img);
		secao.appendChild(midia);
		secao.appendChild(N.el("h2", "", titulo));
		secao.appendChild(N.el("p", "", texto));
		return secao;
	}

	function mostrarVazio() {
		let caixa;
		if (filtro.aba === "nao_lidas" && !filtro.categoria) {
			caixa = vazio(
				"Você está em dia",
				"Nenhuma notificação esperando por você.",
				"/assets/gris/images/gris-character/gris-excited.png",
				"Personagem Gris animado"
			);
		} else if (filtro.aba === "nao_lidas" || filtro.categoria) {
			caixa = vazio(
				"Nada com esse filtro",
				"Troque o assunto ou veja todas as notificações.",
				"/assets/gris/images/gris-character/gris-search.png",
				"Personagem Gris procurando"
			);
		} else {
			caixa = vazio(
				"Nenhuma notificação por aqui",
				"Quando o Gris mandar algo para você, aparece aqui.",
				N.MASCOTE_VAZIO,
				"Personagem Gris triste"
			);
		}
		lista.replaceChildren(caixa);
		botaoMais.hidden = true;
	}

	function mostrarErro(aoTentar) {
		lista.replaceChildren(
			N.aviso({
				titulo: "Não foi possível carregar as notificações.",
				texto: "Confira sua conexão e tente de novo.",
				acao: { rotulo: "Tentar de novo", aoClicar: aoTentar },
			})
		);
		botaoMais.hidden = true;
	}

	function aplicarPagina(resposta, primeira) {
		if (primeira) lista.replaceChildren();
		if (primeira && !resposta.itens.length) {
			mostrarVazio();
		} else {
			acrescentar(resposta.itens);
		}
		proximo = resposta.proximo;
		botaoMais.hidden = !resposta.tem_mais;
		N.aplicarContador(resposta.nao_lidas);
		atualizarNumero(resposta.nao_lidas);
		if (resposta.categorias && seletor.options.length === 1)
			preencherCategorias(resposta.categorias);
	}

	function parametros() {
		return {
			limite: dados.por_pagina,
			so_nao_lidas: filtro.aba === "nao_lidas" ? 1 : 0,
			categoria: filtro.categoria,
		};
	}

	async function recarregar() {
		const meu = ++pedido;
		lista.setAttribute("aria-busy", "true");
		const esqueleto = N.el("div", "notif-pg__esqueleto");
		esqueleto.appendChild(N.esqueleto(4, "div"));
		lista.replaceChildren(esqueleto);
		botaoMais.hidden = true;
		try {
			const resposta = await N.api.listar(parametros());
			if (meu !== pedido) return;
			aplicarPagina(resposta, true);
		} catch (erro) {
			if (meu === pedido) mostrarErro(recarregar);
		} finally {
			if (meu === pedido) lista.setAttribute("aria-busy", "false");
		}
	}

	async function carregarMais() {
		if (!proximo) return;
		const meu = pedido;
		botaoMais.disabled = true;
		botaoMais.textContent = "Carregando…";
		try {
			const resposta = await N.api.listar({ ...parametros(), antes_de: proximo });
			if (meu !== pedido) return;
			aplicarPagina(resposta, false);
		} catch (erro) {
			if (window.frappe && frappe.show_alert) {
				frappe.show_alert({
					message: "Não foi possível carregar mais.",
					indicator: "red",
				});
			}
		} finally {
			botaoMais.disabled = false;
			botaoMais.textContent = "Carregar mais";
		}
	}

	function preencherCategorias(categorias) {
		categorias.forEach((nome) => {
			const opcao = document.createElement("option");
			opcao.value = nome;
			opcao.textContent = nome;
			seletor.appendChild(opcao);
		});
		seletor.closest(".notif-pg__assunto").hidden = categorias.length < 2;
	}

	function atualizarNumero(n) {
		numeroNaoLidas.textContent = n ? String(n) : "";
		botaoMarcar.hidden = !n;
	}

	// ─── Eventos ────────────────────────────────────────────────────────────

	abas.forEach((aba) =>
		aba.addEventListener("click", () => {
			if (filtro.aba === aba.dataset.notifPgAba) return;
			filtro.aba = aba.dataset.notifPgAba;
			abas.forEach((outra) => outra.setAttribute("aria-pressed", String(outra === aba)));
			recarregar();
		})
	);

	seletor.addEventListener("change", () => {
		filtro.categoria = seletor.value;
		recarregar();
	});

	botaoMais.addEventListener("click", carregarMais);

	botaoMarcar.addEventListener("click", async () => {
		botaoMarcar.disabled = true;
		try {
			await N.api.marcarTodas();
			N.aplicarContador(0);
			atualizarNumero(0);
			if (filtro.aba === "nao_lidas") {
				mostrarVazio();
			} else {
				lista.querySelectorAll(".notif-cartao--nova").forEach(marcarNoDom);
			}
		} catch (erro) {
			if (window.frappe && frappe.show_alert) {
				frappe.show_alert({
					message: "Não foi possível marcar como lidas.",
					indicator: "red",
				});
			}
		} finally {
			botaoMarcar.disabled = false;
		}
	});

	// O sino mudou a contagem (nova notificação, ou marcou no painel): mantém o número da aba.
	document.addEventListener("gris:notificacoes", (evento) =>
		atualizarNumero(evento.detail.naoLidas)
	);

	// ─── Início ─────────────────────────────────────────────────────────────

	aplicarPagina(dados.inicial || { itens: [], nao_lidas: 0, tem_mais: false }, true);

	if (dados.destaque) {
		const alvo = document.getElementById("notif-" + dados.destaque);
		if (alvo) {
			alvo.classList.add("notif-cartao--destaque");
			alvo.scrollIntoView({ block: "center" });
		}
	}
});
