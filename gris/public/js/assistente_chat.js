/*
 * Chat do Assistente (provedor Axon). Markup em templates/includes/assistente_chat.html.
 *
 * - A resposta chega por SSE: fetch + ReadableStream (o frappe.call do portal não trata
 *   falha nem stream);
 * - o markdown do modelo vira nós de DOM com textContent; nada do modelo passa por innerHTML;
 * - estado aberto/expandido, a conversa atual e a opção do seletor ficam no sessionStorage
 *   entre páginas;
 * - o seletor escolhe o assistente das conversas novas. Uma conversa fica no assistente em
 *   que começou: trocar a opção no meio dela abre uma conversa nova.
 */
(function () {
	"use strict";

	const raiz = document.querySelector("[data-assistente]");
	if (!raiz) return;

	const API = "/api/method/gris.api.assistente.chat";
	const CHAVE = "gris.assistente";
	const MENSAGEM_FALHA = "Não consegui responder agora. Tente de novo em instantes.";

	const el = {
		// O botão fica na barra superior, fora do bloco do widget.
		gatilho: document.querySelector("[data-assistente-gatilho]"),
		painel: raiz.querySelector("[data-assistente-painel]"),
		titulo: raiz.querySelector("[data-assistente-titulo]"),
		voltar: raiz.querySelector('[data-assistente-acao="voltar"]'),
		expandir: raiz.querySelector('[data-assistente-acao="expandir"]'),
		vistaConversa: raiz.querySelector('[data-assistente-vista="conversa"]'),
		vistaHistorico: raiz.querySelector('[data-assistente-vista="historico"]'),
		inicio: raiz.querySelector("[data-assistente-inicio]"),
		mensagens: raiz.querySelector("[data-assistente-mensagens]"),
		lista: raiz.querySelector("[data-assistente-lista]"),
		historicoCarregando: raiz.querySelector("[data-assistente-historico-carregando]"),
		historicoVazio: raiz.querySelector("[data-assistente-historico-vazio]"),
		historicoErro: raiz.querySelector("[data-assistente-historico-erro]"),
		form: raiz.querySelector("[data-assistente-form]"),
		entrada: raiz.querySelector("[data-assistente-entrada]"),
		enviar: raiz.querySelector("[data-assistente-enviar]"),
		orcamento: raiz.querySelector("[data-assistente-orcamento]"),
		// Só existe com mais de uma opção configurada.
		opcao: raiz.querySelector("[data-assistente-opcao]"),
		opcaoRotulo: raiz.querySelector("[data-assistente-opcao-rotulo]"),
		opcaoItens: Array.from(raiz.querySelectorAll("[data-assistente-opcao-item]")),
	};

	const estado = {
		aberto: false,
		expandido: false,
		vista: "conversa",
		conversa: null,
		carregada: false,
		enviando: false,
		bloqueado: false,
		estadoConsultado: false,
		controller: null,
		opcao: null,
	};

	// ------------------------------------------------------------ persistência

	function ler() {
		try {
			return JSON.parse(sessionStorage.getItem(CHAVE) || "{}") || {};
		} catch (e) {
			return {};
		}
	}

	function gravar() {
		try {
			sessionStorage.setItem(
				CHAVE,
				JSON.stringify({
					aberto: estado.aberto,
					expandido: estado.expandido,
					conversa: estado.conversa,
					opcao: estado.opcao,
				})
			);
		} catch (e) {
			// Sem storage (modo privado restrito): o chat funciona, só não lembra entre páginas.
		}
	}

	// ------------------------------------------------------------ HTTP

	function csrf() {
		return (window.frappe && window.frappe.csrf_token) || "";
	}

	async function chamar(metodo, { post = false, params = {} } = {}) {
		const query = new URLSearchParams(params);
		const resposta = await fetch(post ? `${API}.${metodo}` : `${API}.${metodo}?${query}`, {
			method: post ? "POST" : "GET",
			credentials: "same-origin",
			headers: {
				Accept: "application/json",
				...(post
					? {
							"Content-Type": "application/x-www-form-urlencoded",
							"X-Frappe-CSRF-Token": csrf(),
					  }
					: {}),
			},
			body: post ? query : undefined,
		});
		const corpo = await resposta.json().catch(() => ({}));
		const dados = corpo && corpo.message;
		if (!resposta.ok || !dados) {
			throw new Error((dados && dados.error && dados.error.message) || MENSAGEM_FALHA);
		}
		return dados;
	}

	async function erroDaResposta(resposta) {
		const corpo = await resposta.json().catch(() => null);
		if (corpo && corpo.error) return corpo.error;
		// Erro do próprio Frappe (sessão expirada, CSRF): não é o envelope do chat.
		if (resposta.status === 401 || resposta.status === 403) {
			return {
				code: "sessao",
				message: "Sua sessão expirou. Recarregue a página e entre de novo.",
			};
		}
		return { code: "falha", message: MENSAGEM_FALHA };
	}

	// ------------------------------------------------------------ abrir, fechar, expandir

	// A aba começa logo abaixo da barra superior, para o botão seguir à vista e fechá-la.
	function posicionar() {
		const barra = document.querySelector(".portal-topbar");
		const fundo = barra ? Math.max(barra.getBoundingClientRect().bottom, 0) : 0;
		raiz.style.setProperty("--assistente-topo", `${Math.round(fundo)}px`);
	}

	function marcarGatilho(aberto) {
		if (!el.gatilho) return;
		el.gatilho.setAttribute("aria-expanded", String(aberto));
		el.gatilho.setAttribute(
			"aria-label",
			aberto ? "Fechar o assistente" : "Abrir o assistente"
		);
	}

	// A saída roda no CSS ([data-fechando]); o painel só some depois dela. Reabrir no meio
	// cancela a saída. O temporizador cobre quem não dispara animationend.
	let saida = null;

	function encerrarSaida() {
		if (!saida) return;
		clearTimeout(saida.temporizador);
		el.painel.removeEventListener("animationend", saida.concluir);
		saida = null;
		raiz.removeAttribute("data-fechando");
	}

	function esconderComSaida() {
		encerrarSaida();
		const concluir = (evento) => {
			if (evento && evento.target !== el.painel) return;
			encerrarSaida();
			el.painel.hidden = true;
		};
		saida = { concluir, temporizador: setTimeout(concluir, 260) };
		el.painel.addEventListener("animationend", concluir);
		raiz.toggleAttribute("data-fechando", true);
	}

	// `instantaneo`: reaberto ao trocar de página. O cartão e o conteúdo empurrado já estavam
	// no lugar, então nada anima (senão a página "pula" a cada navegação).
	function abrir({ focar = true, instantaneo = false } = {}) {
		encerrarSaida();
		estado.aberto = true;
		posicionar();
		if (instantaneo) {
			raiz.toggleAttribute("data-instantaneo", true);
			document.documentElement.classList.add("assistente-instantaneo");
			requestAnimationFrame(() =>
				requestAnimationFrame(() => {
					raiz.removeAttribute("data-instantaneo");
					document.documentElement.classList.remove("assistente-instantaneo");
				})
			);
		}
		raiz.toggleAttribute("data-aberto", true);
		el.painel.hidden = false;
		marcarGatilho(true);
		document.documentElement.classList.add("assistente-aberto");
		gravar();
		consultarEstado();
		if (estado.conversa && !estado.carregada) carregarConversa(estado.conversa);
		if (focar) requestAnimationFrame(() => el.entrada.focus());
	}

	function fechar() {
		estado.aberto = false;
		raiz.removeAttribute("data-aberto");
		esconderComSaida();
		marcarGatilho(false);
		document.documentElement.classList.remove("assistente-aberto");
		gravar();
		if (el.gatilho) el.gatilho.focus();
	}

	function alternarExpandido(valor) {
		estado.expandido = typeof valor === "boolean" ? valor : !estado.expandido;
		raiz.toggleAttribute("data-expandido", estado.expandido);
		document.documentElement.classList.toggle("assistente-expandido", estado.expandido);
		el.expandir.setAttribute("aria-pressed", String(estado.expandido));
		const rotulo = estado.expandido ? "Recolher" : "Expandir";
		el.expandir.setAttribute("aria-label", rotulo);
		el.expandir.title = rotulo;
		gravar();
	}

	async function consultarEstado() {
		if (estado.estadoConsultado) return;
		estado.estadoConsultado = true;
		try {
			const dados = await chamar("estado");
			if (dados.bloqueado) bloquear(dados.mensagem_orcamento);
		} catch (e) {
			estado.estadoConsultado = false;
		}
	}

	function bloquear(mensagem) {
		estado.bloqueado = true;
		el.orcamento.textContent = mensagem || "O orçamento de IA deste mês acabou.";
		el.orcamento.hidden = false;
		el.entrada.disabled = true;
		atualizarBotaoEnviar();
	}

	// ------------------------------------------------------------ vistas

	function mostrarVista(vista) {
		estado.vista = vista;
		const historico = vista === "historico";
		el.vistaConversa.hidden = historico;
		el.vistaHistorico.hidden = !historico;
		el.form.hidden = historico;
		el.voltar.hidden = !historico;
		el.titulo.textContent = historico ? "Conversas" : "Assistente";
		raiz.setAttribute("data-vista", vista);
		if (historico) {
			carregarHistorico();
			el.voltar.focus();
		} else {
			el.entrada.focus();
		}
	}

	// ------------------------------------------------------------ opção do assistente

	function existeOpcao(chave) {
		return el.opcaoItens.some((item) => item.dataset.assistenteOpcaoItem === chave);
	}

	function marcarOpcao(chave) {
		if (!el.opcao || !existeOpcao(chave)) return;
		estado.opcao = chave;
		el.opcaoItens.forEach((item) => {
			const escolhido = item.dataset.assistenteOpcaoItem === chave;
			item.setAttribute("aria-checked", String(escolhido));
			if (escolhido) el.opcaoRotulo.textContent = item.dataset.rotulo;
		});
		gravar();
	}

	function escolherOpcao(chave) {
		if (chave === estado.opcao) return;
		// A conversa aberta é de outro assistente: a escolha vale para uma conversa nova.
		const emConversa = Boolean(estado.conversa) || el.mensagens.children.length > 0;
		marcarOpcao(chave);
		if (emConversa) novaConversa();
	}

	function novaConversa() {
		if (estado.controller) estado.controller.abort();
		estado.conversa = null;
		estado.carregada = true;
		el.mensagens.replaceChildren();
		el.mensagens.hidden = true;
		el.inicio.hidden = false;
		gravar();
		mostrarVista("conversa");
	}

	function mostrarMensagens() {
		el.inicio.hidden = true;
		el.mensagens.hidden = false;
	}

	// ------------------------------------------------------------ mensagens

	function pertoDoFim() {
		const c = el.vistaConversa;
		return c.scrollHeight - c.scrollTop - c.clientHeight < 80;
	}

	function rolarParaFim(forcar) {
		if (forcar || pertoDoFim()) el.vistaConversa.scrollTop = el.vistaConversa.scrollHeight;
	}

	/** A pergunta de quem usa o chat: sempre texto puro, nunca passa pelo markdown. */
	function adicionarPergunta(texto) {
		const item = document.createElement("li");
		item.className = "assistente__msg assistente__msg--user";
		item.textContent = texto;
		el.mensagens.appendChild(item);
		return item;
	}

	function adicionarMensagem(papel, texto, citacoes) {
		if (papel === "user") return adicionarPergunta(texto);
		const item = document.createElement("li");
		item.className = `assistente__msg assistente__msg--${papel}`;
		renderizarResposta(item, texto || "", citacoes);
		el.mensagens.appendChild(item);
		return item;
	}

	// ------------------------------------------------------------ fontes

	// A marca [n] do texto é a n-ésima fonte do Axon. No stream as fontes só chegam no fim:
	// até lá a marca aparece sem link, e a resposta é redesenhada com elas.
	function renderizarResposta(item, texto, citacoes) {
		renderizarMarkdown(item, texto, citacoes);
		if (citacoes && citacoes.length) item.appendChild(listaDeFontes(citacoes));
	}

	function descreverFonte(fonte) {
		const partes = [fonte.secao, fonte.pagina ? `p. ${fonte.pagina}` : null].filter(Boolean);
		return partes.join(" · ");
	}

	function rotuloDaFonte(numero, fonte) {
		const detalhe = descreverFonte(fonte);
		return `Fonte ${numero}: ${fonte.documento}${detalhe ? `, ${detalhe}` : ""}`;
	}

	function marcaDeFonte(numero, fonte) {
		const marca = document.createElement(fonte && fonte.url ? "a" : "span");
		marca.className = "assistente__ref";
		marca.textContent = String(numero);
		if (!fonte) return marca;
		marca.title = rotuloDaFonte(numero, fonte);
		if (fonte.url) {
			marca.href = fonte.url;
			marca.target = "_blank";
			marca.rel = "noopener noreferrer";
			marca.setAttribute("aria-label", `${rotuloDaFonte(numero, fonte)} (abre em nova aba)`);
		}
		return marca;
	}

	function listaDeFontes(citacoes) {
		const caixa = document.createElement("details");
		caixa.className = "assistente__fontes";
		const resumo = document.createElement("summary");
		const texto = document.createElement("span");
		texto.textContent = citacoes.length === 1 ? "1 fonte" : `${citacoes.length} fontes`;
		const seta = icone("chevron-down");
		seta.classList.add("assistente__fontes-seta");
		resumo.append(icone("book-open"), texto, seta);
		caixa.appendChild(resumo);

		const lista = document.createElement("ol");
		citacoes.forEach((fonte, indice) => {
			const li = document.createElement("li");
			const alvo = document.createElement(fonte.url ? "a" : "div");
			alvo.className = "assistente__fonte";
			if (fonte.url) {
				alvo.href = fonte.url;
				alvo.target = "_blank";
				alvo.rel = "noopener noreferrer";
			}
			const numero = document.createElement("span");
			numero.className = "assistente__ref";
			numero.textContent = String(indice + 1);
			numero.setAttribute("aria-hidden", "true");
			const corpo = document.createElement("span");
			corpo.className = "assistente__fonte-corpo";
			const documento = document.createElement("span");
			documento.className = "assistente__fonte-documento";
			documento.textContent = fonte.documento;
			corpo.appendChild(documento);
			const detalhe = descreverFonte(fonte);
			if (detalhe) {
				const meta = document.createElement("span");
				meta.className = "assistente__fonte-detalhe";
				meta.textContent = detalhe;
				corpo.appendChild(meta);
			}
			alvo.append(numero, corpo);
			if (fonte.url) {
				const sair = icone("external-link");
				sair.classList.add("assistente__fonte-sair");
				alvo.appendChild(sair);
				alvo.setAttribute(
					"aria-label",
					`${rotuloDaFonte(indice + 1, fonte)} (abre em nova aba)`
				);
			}
			li.appendChild(alvo);
			lista.appendChild(li);
		});
		caixa.appendChild(lista);
		return caixa;
	}

	function indicadorPensando(texto) {
		const caixa = document.createElement("span");
		caixa.className = "assistente__pensando";
		const pontos = document.createElement("span");
		pontos.className = "assistente__pontos";
		pontos.setAttribute("aria-hidden", "true");
		pontos.append(
			document.createElement("span"),
			document.createElement("span"),
			document.createElement("span")
		);
		const rotulo = document.createElement("span");
		rotulo.textContent = texto || "Pensando…";
		caixa.append(pontos, rotulo);
		return caixa;
	}

	function mostrarErro(item, mensagem, { tentarDeNovo } = {}) {
		item.className = "assistente__msg assistente__msg--assistant assistente__msg--erro";
		item.replaceChildren();
		const texto = document.createElement("span");
		texto.textContent = mensagem;
		item.appendChild(texto);
		if (tentarDeNovo) {
			const botao = document.createElement("button");
			botao.type = "button";
			botao.className = "btn-sm-outline";
			botao.textContent = "Tentar de novo";
			botao.addEventListener("click", () => {
				item.remove();
				tentarDeNovo();
			});
			item.appendChild(botao);
		}
	}

	// ------------------------------------------------------------ envio + stream

	async function enviar(texto) {
		texto = (texto || "").trim();
		if (!texto || estado.enviando || estado.bloqueado) return;

		mostrarVista("conversa");
		mostrarMensagens();
		adicionarPergunta(texto);
		const resposta = adicionarMensagem("assistant", "");
		resposta.replaceChildren(indicadorPensando());
		rolarParaFim(true);

		definirEnviando(true);
		const controller = new AbortController();
		estado.controller = controller;
		let acumulado = "";
		let quadro = null;
		const repetir = () => {
			resposta.previousElementSibling && resposta.previousElementSibling.remove();
			resposta.remove();
			enviar(texto);
		};

		const desenhar = () => {
			quadro = null;
			const rolar = pertoDoFim();
			renderizarMarkdown(resposta, acumulado);
			if (rolar) rolarParaFim(true);
		};

		try {
			const params = new URLSearchParams({ mensagem: texto });
			if (estado.conversa) params.set("conversation_id", estado.conversa);
			if (estado.opcao) params.set("opcao", estado.opcao);
			const http = await fetch(`${API}.enviar_mensagem`, {
				method: "POST",
				credentials: "same-origin",
				headers: {
					Accept: "text/event-stream",
					"Content-Type": "application/x-www-form-urlencoded",
					"X-Frappe-CSRF-Token": csrf(),
				},
				body: params,
				signal: controller.signal,
			});

			const tipo = http.headers.get("Content-Type") || "";
			if (!http.ok || !tipo.includes("text/event-stream")) {
				const erro = await erroDaResposta(http);
				tratarErroDeEnvio(resposta, erro, repetir);
				return;
			}

			let fim = null;
			for await (const evento of lerEventos(http.body)) {
				if (evento.tipo === "inicio" && evento.conversation_id) {
					estado.conversa = evento.conversation_id;
					estado.carregada = true;
					gravar();
				} else if (evento.tipo === "progresso" && !acumulado) {
					resposta.replaceChildren(indicadorPensando(evento.texto));
				} else if (evento.tipo === "texto") {
					acumulado += evento.texto || "";
					if (!quadro) quadro = requestAnimationFrame(desenhar);
				} else if (evento.tipo === "fim") {
					fim = evento;
				}
			}

			if (quadro) cancelAnimationFrame(quadro);
			if (acumulado) {
				const rolar = pertoDoFim();
				renderizarResposta(resposta, acumulado, fim && fim.citacoes);
				if (rolar) rolarParaFim(true);
			}
			if (!fim || !fim.ok) {
				if (!acumulado)
					mostrarErro(resposta, (fim && fim.erro) || MENSAGEM_FALHA, {
						tentarDeNovo: repetir,
					});
				else {
					const aviso = document.createElement("li");
					el.mensagens.appendChild(aviso);
					mostrarErro(aviso, "A resposta foi interrompida.", { tentarDeNovo: repetir });
				}
			}
			if (fim && fim.bloqueado) bloquear(fim.mensagem_orcamento);
		} catch (falha) {
			if (falha.name === "AbortError") {
				if (!acumulado) resposta.remove();
				return;
			}
			if (acumulado) desenhar();
			mostrarErro(
				acumulado ? el.mensagens.appendChild(document.createElement("li")) : resposta,
				"A conexão caiu antes do fim da resposta.",
				{ tentarDeNovo: repetir }
			);
		} finally {
			if (estado.controller === controller) estado.controller = null;
			definirEnviando(false);
			rolarParaFim(false);
		}
	}

	function tratarErroDeEnvio(item, erro, repetir) {
		const codigo = erro && erro.code;
		if (codigo === "orcamento_esgotado") {
			item.previousElementSibling && item.previousElementSibling.remove();
			item.remove();
			if (!el.mensagens.children.length) {
				el.mensagens.hidden = true;
				el.inicio.hidden = false;
			}
			bloquear(erro.message);
			return;
		}
		if (codigo === "conversa_nao_encontrada") {
			estado.conversa = null;
			gravar();
			mostrarErro(
				item,
				"Essa conversa não está mais disponível. A próxima mensagem começa uma conversa nova."
			);
			return;
		}
		const podeRepetir = codigo === "falha" || codigo === "limite_de_uso";
		mostrarErro(
			item,
			(erro && erro.message) || MENSAGEM_FALHA,
			podeRepetir ? { tentarDeNovo: repetir } : {}
		);
	}

	async function* lerEventos(corpo) {
		const leitor = corpo.getReader();
		const decodificador = new TextDecoder();
		let buffer = "";
		while (true) {
			const { value, done } = await leitor.read();
			if (done) break;
			buffer += decodificador.decode(value, { stream: true });
			let corte;
			while ((corte = buffer.indexOf("\n\n")) >= 0) {
				const bloco = buffer.slice(0, corte);
				buffer = buffer.slice(corte + 2);
				const dados = bloco
					.split("\n")
					.filter((linha) => linha.startsWith("data:"))
					.map((linha) => linha.slice(5).trim())
					.join("\n");
				if (!dados) continue;
				try {
					yield JSON.parse(dados);
				} catch (e) {
					// Bloco incompleto ou inválido: ignora e segue.
				}
			}
		}
	}

	function definirEnviando(valor) {
		estado.enviando = valor;
		el.form.setAttribute("aria-busy", String(valor));
		atualizarBotaoEnviar();
	}

	function atualizarBotaoEnviar() {
		el.enviar.disabled = estado.enviando || estado.bloqueado || !el.entrada.value.trim();
	}

	function ajustarAltura() {
		el.entrada.style.height = "auto";
		el.entrada.style.height = `${Math.min(el.entrada.scrollHeight, 160)}px`;
	}

	// ------------------------------------------------------------ conversa salva

	async function carregarConversa(id) {
		estado.carregada = true;
		mostrarMensagens();
		el.mensagens.replaceChildren();
		const carregando = adicionarMensagem("assistant", "");
		carregando.replaceChildren(indicadorPensando("Carregando a conversa…"));
		try {
			const dados = await chamar("abrir_conversa", { params: { conversation_id: id } });
			if (!dados.ok)
				throw Object.assign(new Error(dados.error && dados.error.message), {
					codigo: dados.error && dados.error.code,
				});
			el.mensagens.replaceChildren();
			(dados.mensagens || []).forEach((m) =>
				adicionarMensagem(m.role === "user" ? "user" : "assistant", m.content, m.citacoes)
			);
			if (!el.mensagens.children.length) novaConversa();
			estado.conversa = id;
			// Conversa antiga ou de opção que saiu da configuração: o seletor fica como está.
			if (dados.opcao) marcarOpcao(dados.opcao);
			gravar();
			requestAnimationFrame(() => rolarParaFim(true));
		} catch (falha) {
			if (falha.codigo === "conversa_nao_encontrada") {
				novaConversa();
				return;
			}
			mostrarErro(carregando, falha.message || MENSAGEM_FALHA, {
				tentarDeNovo: () => carregarConversa(id),
			});
		}
	}

	// ------------------------------------------------------------ histórico

	const formatoHora = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" });
	const formatoData = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "short" });

	function formatarQuando(valor) {
		if (!valor) return "";
		const data = new Date(String(valor).replace(" ", "T"));
		if (Number.isNaN(data.getTime())) return "";
		const hoje = new Date();
		const ontem = new Date(hoje);
		ontem.setDate(hoje.getDate() - 1);
		if (data.toDateString() === hoje.toDateString())
			return `Hoje, ${formatoHora.format(data)}`;
		if (data.toDateString() === ontem.toDateString())
			return `Ontem, ${formatoHora.format(data)}`;
		return formatoData.format(data);
	}

	async function carregarHistorico() {
		el.lista.replaceChildren();
		el.historicoVazio.hidden = true;
		el.historicoErro.hidden = true;
		el.historicoCarregando.hidden = false;
		try {
			const dados = await chamar("listar_conversas");
			if (!dados.ok) throw new Error(dados.error && dados.error.message);
			const conversas = dados.conversas || [];
			el.historicoVazio.hidden = conversas.length > 0;
			conversas.forEach((c) => el.lista.appendChild(itemDoHistorico(c)));
		} catch (falha) {
			el.historicoErro.textContent =
				falha.message || "Não foi possível carregar as conversas.";
			el.historicoErro.hidden = false;
		} finally {
			el.historicoCarregando.hidden = true;
		}
	}

	function itemDoHistorico(conversa) {
		const item = document.createElement("li");
		item.className = "assistente__item";
		if (conversa.conversation_id === estado.conversa)
			item.setAttribute("aria-current", "true");

		const abrirBotao = document.createElement("button");
		abrirBotao.type = "button";
		abrirBotao.className = "assistente__item-abrir";
		const titulo = document.createElement("span");
		titulo.className = "assistente__item-titulo";
		titulo.textContent = conversa.titulo || "Conversa sem título";
		const quando = document.createElement("span");
		quando.className = "assistente__item-data";
		quando.textContent = formatarQuando(conversa.ultima_atividade);
		abrirBotao.append(titulo, quando);
		abrirBotao.addEventListener("click", () => {
			if (estado.controller) estado.controller.abort();
			mostrarVista("conversa");
			carregarConversa(conversa.conversation_id);
		});

		const excluirBotao = document.createElement("button");
		excluirBotao.type = "button";
		excluirBotao.className = "btn-icon-ghost";
		excluirBotao.setAttribute("aria-label", `Excluir a conversa ${titulo.textContent}`);
		excluirBotao.title = "Excluir";
		excluirBotao.appendChild(icone("trash-2"));

		// Exclusão em dois cliques: o primeiro arma, o segundo confirma.
		let armado = null;
		excluirBotao.addEventListener("click", async () => {
			if (!armado) {
				excluirBotao.className = "btn-sm-destructive";
				excluirBotao.replaceChildren(document.createTextNode("Excluir?"));
				armado = setTimeout(() => {
					armado = null;
					excluirBotao.className = "btn-icon-ghost";
					excluirBotao.replaceChildren(icone("trash-2"));
				}, 3000);
				return;
			}
			clearTimeout(armado);
			excluirBotao.disabled = true;
			try {
				const dados = await chamar("excluir_conversa", {
					post: true,
					params: { conversation_id: conversa.conversation_id },
				});
				if (!dados.ok) throw new Error(dados.error && dados.error.message);
				if (conversa.conversation_id === estado.conversa) {
					estado.conversa = null;
					estado.carregada = true;
					el.mensagens.replaceChildren();
					el.mensagens.hidden = true;
					el.inicio.hidden = false;
					gravar();
				}
				item.remove();
				el.historicoVazio.hidden = el.lista.children.length > 0;
			} catch (falha) {
				excluirBotao.disabled = false;
				el.historicoErro.textContent =
					falha.message || "Não foi possível excluir a conversa.";
				el.historicoErro.hidden = false;
			}
		});

		item.append(abrirBotao, excluirBotao);
		return item;
	}

	function icone(nome) {
		const svgNS = "http://www.w3.org/2000/svg";
		const svg = document.createElementNS(svgNS, "svg");
		svg.setAttribute("class", "ds-lucide ds-lucide--sm");
		svg.setAttribute("aria-hidden", "true");
		svg.setAttribute("focusable", "false");
		svg.setAttribute("viewBox", "0 0 24 24");
		const uso = document.createElementNS(svgNS, "use");
		uso.setAttribute("href", `/assets/gris/design_system/icons/lucide/sprite.svg#${nome}`);
		svg.appendChild(uso);
		return svg;
	}

	// ------------------------------------------------------------ markdown seguro

	// `citacoes` vale para todo o texto: as marcas [n] viram links para a fonte n.
	let citacoesDoTexto = null;

	function renderizarMarkdown(destino, texto, citacoes) {
		citacoesDoTexto = citacoes || null;
		try {
			montarMarkdown(destino, texto);
		} finally {
			citacoesDoTexto = null;
		}
	}

	function montarMarkdown(destino, texto) {
		const fragmento = document.createDocumentFragment();
		const linhas = String(texto).replace(/\r\n?/g, "\n").split("\n");
		let i = 0;

		while (i < linhas.length) {
			const linha = linhas[i];

			if (/^```/.test(linha)) {
				const codigo = [];
				i += 1;
				while (i < linhas.length && !/^```/.test(linhas[i])) codigo.push(linhas[i++]);
				i += 1;
				const pre = document.createElement("pre");
				const code = document.createElement("code");
				code.textContent = codigo.join("\n");
				pre.appendChild(code);
				fragmento.appendChild(pre);
				continue;
			}

			const titulo = /^(#{1,6})\s+(.*)$/.exec(linha);
			if (titulo) {
				const h = document.createElement("h3");
				inline(h, titulo[2]);
				fragmento.appendChild(h);
				i += 1;
				continue;
			}

			if (
				/^\s*\|.*\|\s*$/.test(linha) &&
				i + 1 < linhas.length &&
				/^\s*\|?[\s:-]+\|[\s|:-]*$/.test(linhas[i + 1])
			) {
				const tabela = [];
				while (i < linhas.length && /^\s*\|.*\|\s*$/.test(linhas[i]))
					tabela.push(linhas[i++]);
				fragmento.appendChild(montarTabela(tabela));
				continue;
			}

			const lista = /^\s*([-*+]|\d+[.)])\s+/.exec(linha);
			if (lista) {
				const ordenada = /\d/.test(lista[1]);
				const elemento = document.createElement(ordenada ? "ol" : "ul");
				while (i < linhas.length) {
					const m = /^\s*([-*+]|\d+[.)])\s+(.*)$/.exec(linhas[i]);
					if (!m || /\d/.test(m[1]) !== ordenada) break;
					const li = document.createElement("li");
					inline(li, m[2]);
					elemento.appendChild(li);
					i += 1;
				}
				fragmento.appendChild(elemento);
				continue;
			}

			if (!linha.trim()) {
				i += 1;
				continue;
			}

			// A linha atual sempre entra: uma linha de tabela sem separador (comum no meio do
			// stream) não é tabela nem pode travar o laço sem avançar.
			const paragrafo = [linhas[i++]];
			while (
				i < linhas.length &&
				linhas[i].trim() &&
				!/^```|^#{1,6}\s|^\s*([-*+]|\d+[.)])\s+|^\s*\|.*\|\s*$/.test(linhas[i])
			) {
				paragrafo.push(linhas[i++]);
			}
			const p = document.createElement("p");
			paragrafo.forEach((parte, indice) => {
				if (indice) p.appendChild(document.createElement("br"));
				inline(p, parte);
			});
			fragmento.appendChild(p);
		}

		destino.replaceChildren(fragmento);
	}

	function montarTabela(linhas) {
		const celulas = (linha) =>
			linha
				.trim()
				.replace(/^\|/, "")
				.replace(/\|$/, "")
				.split("|")
				.map((c) => c.trim());
		const envolve = document.createElement("div");
		envolve.style.overflowX = "auto";
		const tabela = document.createElement("table");
		tabela.className = "table";
		const thead = document.createElement("thead");
		const trCabecalho = document.createElement("tr");
		celulas(linhas[0]).forEach((c) => {
			const th = document.createElement("th");
			inline(th, c);
			trCabecalho.appendChild(th);
		});
		thead.appendChild(trCabecalho);
		const tbody = document.createElement("tbody");
		linhas.slice(2).forEach((linha) => {
			const tr = document.createElement("tr");
			celulas(linha).forEach((c) => {
				const td = document.createElement("td");
				inline(td, c);
				tr.appendChild(td);
			});
			tbody.appendChild(tr);
		});
		tabela.append(thead, tbody);
		envolve.appendChild(tabela);
		return envolve;
	}

	// **negrito**, *itálico*/_itálico_, `código`, [texto](https://…) e a marca de fonte [n].
	// Links só http(s) e mailto.
	const PADRAO_INLINE =
		/(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\([^)\s]+\))|\[(\d{1,3})\]/;

	function inline(destino, texto) {
		let resto = texto;
		while (resto) {
			const m = PADRAO_INLINE.exec(resto);
			if (!m) {
				destino.appendChild(document.createTextNode(resto));
				break;
			}
			if (m.index) destino.appendChild(document.createTextNode(resto.slice(0, m.index)));
			const trecho = m[0];
			if (m[1]) {
				const code = document.createElement("code");
				code.textContent = trecho.slice(1, -1);
				destino.appendChild(code);
			} else if (m[2]) {
				const strong = document.createElement("strong");
				inline(strong, trecho.slice(2, -2));
				destino.appendChild(strong);
			} else if (m[3]) {
				const em = document.createElement("em");
				inline(em, trecho.slice(1, -1));
				destino.appendChild(em);
			} else if (m[5]) {
				const numero = Number(m[5]);
				const fonte = citacoesDoTexto && citacoesDoTexto[numero - 1];
				// Sem fontes (ainda no stream, ou o pack não citou), a marca fica sem link.
				destino.appendChild(marcaDeFonte(numero, fonte));
			} else {
				const link = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(trecho);
				// Só http(s), mailto e caminho do próprio site ("//outro.site" fica de fora).
				if (link && /^(https?:|mailto:|\/(?!\/))/i.test(link[2])) {
					const a = document.createElement("a");
					a.href = link[2];
					a.textContent = link[1];
					if (/^https?:/i.test(link[2])) {
						a.target = "_blank";
						a.rel = "noopener noreferrer";
					}
					destino.appendChild(a);
				} else {
					destino.appendChild(document.createTextNode(link ? link[1] : trecho));
				}
			}
			resto = resto.slice(m.index + trecho.length);
		}
	}

	// ------------------------------------------------------------ eventos

	if (el.gatilho)
		el.gatilho.addEventListener("click", () => (estado.aberto ? fechar() : abrir()));

	// A altura da barra muda com o zoom e quando a página rola de volta ao topo.
	window.addEventListener("resize", () => estado.aberto && posicionar(), { passive: true });
	window.addEventListener("scroll", () => estado.aberto && posicionar(), { passive: true });

	raiz.querySelectorAll("[data-assistente-acao]").forEach((botao) => {
		botao.addEventListener("click", () => {
			const acao = botao.getAttribute("data-assistente-acao");
			if (acao === "fechar") fechar();
			else if (acao === "expandir") alternarExpandido();
			else if (acao === "nova") novaConversa();
			else if (acao === "historico")
				mostrarVista(estado.vista === "historico" ? "conversa" : "historico");
			else if (acao === "voltar") mostrarVista("conversa");
		});
	});

	el.opcaoItens.forEach((item) => {
		item.addEventListener("click", () => escolherOpcao(item.dataset.assistenteOpcaoItem));
	});

	// O Esc que fecha o menu do seletor não pode fechar o assistente junto. A captura roda
	// antes do dropdown, enquanto ele ainda está aberto.
	if (el.opcao)
		el.opcao.addEventListener(
			"keydown",
			(evento) => {
				const gatilho = el.opcao.querySelector(":scope > button");
				if (evento.key === "Escape" && gatilho.getAttribute("aria-expanded") === "true")
					evento.escDoSeletor = true;
			},
			true
		);

	raiz.querySelectorAll("[data-assistente-sugestao]").forEach((botao) => {
		botao.addEventListener("click", () =>
			enviar(botao.getAttribute("data-assistente-sugestao"))
		);
	});

	el.form.addEventListener("submit", (evento) => {
		evento.preventDefault();
		const texto = el.entrada.value;
		if (!texto.trim() || estado.enviando || estado.bloqueado) return;
		el.entrada.value = "";
		ajustarAltura();
		atualizarBotaoEnviar();
		enviar(texto);
	});

	el.entrada.addEventListener("input", () => {
		ajustarAltura();
		atualizarBotaoEnviar();
	});

	el.entrada.addEventListener("keydown", (evento) => {
		if (evento.key === "Enter" && !evento.shiftKey && !evento.isComposing) {
			evento.preventDefault();
			el.form.requestSubmit();
		}
	});

	// Esc vale com o foco na aba ou no botão da barra (logo depois de abrir, o foco ainda
	// está nele). Fora disso, o Esc é de quem estiver com o foco (busca, popovers…).
	document.addEventListener("keydown", (evento) => {
		if (evento.key !== "Escape" || !estado.aberto || evento.escDoSeletor) return;
		const foco = document.activeElement;
		if (!(el.painel.contains(foco) || foco === el.gatilho)) return;
		evento.stopPropagation();
		if (estado.vista === "historico") mostrarVista("conversa");
		else fechar();
	});

	// ------------------------------------------------------------ restauração

	const salvo = ler();
	estado.conversa = salvo.conversa || null;
	if (el.opcao)
		marcarOpcao(
			existeOpcao(salvo.opcao) ? salvo.opcao : el.opcaoItens[0].dataset.assistenteOpcaoItem
		);
	if (salvo.expandido) alternarExpandido(true);
	if (salvo.aberto) abrir({ focar: false, instantaneo: true });
})();
