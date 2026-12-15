// Editor de texto rico do portal (Quill 2), exposto como `window.gris.editor`.
//
//   gris.editor.create(host, {
//     formato: "html" | "markdown",   // o que entra em initialValue (padrão: html)
//     initialValue: "",
//     height: "320px" | "100%" | "auto",
//     placeholder: "Escreva…",
//     toolbarItems: [["heading", "bold", "italic", "strike"], ["ul", "ol", "task"], ["link"]],
//   }).then((editor) => { editor.getHTML(); editor.getMarkdown(); editor.on("change", fn); });
//
// Trecho selecionado (para quem age sobre parte do texto, como o assistente dos ofícios):
//   editor.selecao()                 → { indice, tamanho, texto, markdown } ou null;
//   editor.substituirSelecao("…md")  → troca o trecho (pode ser desfeito) e devolve o novo intervalo.
//
// O Quill guarda o documento como Delta; a página lê e grava HTML (`getHTML`/`setHTML`)
// ou Markdown (`getMarkdown`/`setMarkdown`, para os campos que já gravavam Markdown).
// Vendor local em /assets/gris/vendor/quill (npm run design-system:sync:quill-editor).
(function (global) {
	"use strict";

	const VENDOR = "/assets/gris/vendor/quill";
	const JS_SRC = `${VENDOR}/quill-editor.min.js`;
	const CSS_SNOW = `${VENDOR}/quill.snow.min.css`;
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg";
	const script = document.currentScript;
	const VERSAO = (script && new URL(script.src, location.href).searchParams.get("v")) || "";
	const CSS_GRIS = `/assets/gris/design_system/css/editor.css${VERSAO ? `?v=${VERSAO}` : ""}`;

	// Nomes herdados do editor anterior → controles do Quill.
	const CONTROLES = {
		heading: [{ header: 2 }, { header: 3 }],
		bold: ["bold"],
		italic: ["italic"],
		strike: ["strike"],
		underline: ["underline"],
		hr: ["divider"],
		quote: ["blockquote"],
		ul: [{ list: "bullet" }],
		ol: [{ list: "ordered" }],
		task: [{ list: "check" }],
		link: ["link"],
		code: ["code"],
		codeblock: ["code-block"],
		// Só com `imagens: true` (sobe como arquivo, ver gris/api/editor_imagens.py).
		image: ["image"],
		// Tabela não existe no Quill sem módulo extra; fica de fora da barra.
		table: [],
		// Histórico do próprio Quill (não são formatos: têm handler na barra).
		undo: ["undo"],
		redo: ["redo"],
	};
	// Formatos que o Quill aceita (o resto some ao colar). "indent" mantém listas aninhadas.
	const FORMATOS = [
		"bold",
		"italic",
		"strike",
		"underline",
		"code",
		"link",
		"header",
		"list",
		"indent",
		"blockquote",
		"code-block",
		"divider",
	];
	const BARRA_PADRAO = [
		["heading", "bold", "italic", "strike"],
		["ul", "ol", "task"],
		["quote", "link"],
	];
	const ROTULOS = {
		bold: "Negrito",
		italic: "Itálico",
		strike: "Tachado",
		underline: "Sublinhado",
		divider: "Linha divisória",
		blockquote: "Citação",
		link: "Link",
		code: "Código",
		"code-block": "Bloco de código",
		image: "Imagem",
		undo: "Desfazer",
		redo: "Refazer",
		"header:2": "Título",
		"header:3": "Subtítulo",
		"list:bullet": "Lista",
		"list:ordered": "Lista numerada",
		"list:check": "Lista de tarefas",
	};

	let carregando = null;

	function garantirCss(href, marca) {
		if (document.querySelector(`link[data-gris-editor="${marca}"]`)) return;
		const link = document.createElement("link");
		link.rel = "stylesheet";
		link.href = href;
		link.dataset.grisEditor = marca;
		document.head.appendChild(link);
	}

	function carregarScript(src) {
		return new Promise((resolve, reject) => {
			const tag = document.createElement("script");
			tag.src = src;
			tag.async = false;
			tag.onload = resolve;
			tag.onerror = () => reject(new Error(`Falha ao carregar ${src}`));
			document.head.appendChild(tag);
		});
	}

	function icone(nome) {
		return `<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}#${nome}"></use></svg>`;
	}

	/** Registra uma vez o que o Gris acrescenta ao Quill: linha divisória e ícones Lucide. */
	function prepararQuill(Quill) {
		if (Quill.__gris) return;
		Quill.__gris = true;

		const BlockEmbed = Quill.import("blots/block/embed");
		class Divisoria extends BlockEmbed {}
		Divisoria.blotName = "divider";
		Divisoria.tagName = "HR";
		Quill.register(Divisoria);

		const icones = Quill.import("ui/icons");
		Object.assign(icones, {
			bold: icone("bold"),
			italic: icone("italic"),
			strike: icone("strikethrough"),
			underline: icone("underline"),
			divider: icone("minus"),
			blockquote: icone("text-quote"),
			link: icone("link"),
			code: icone("code"),
			"code-block": icone("square-code"),
			image: icone("image"),
			clean: icone("remove-formatting"),
			undo: icone("undo-2"),
			redo: icone("redo-2"),
		});
		icones.header = { ...(icones.header || {}), 2: icone("heading-2"), 3: icone("heading-3") };
		icones.list = {
			...(icones.list || {}),
			bullet: icone("list"),
			ordered: icone("list-ordered"),
			check: icone("list-todo"),
		};
	}

	function ensure() {
		if (global.grisEditorLibs) {
			prepararQuill(global.grisEditorLibs.Quill);
			return Promise.resolve(global.grisEditorLibs);
		}
		if (carregando) return carregando;
		garantirCss(CSS_SNOW, "snow");
		garantirCss(CSS_GRIS, "gris");
		carregando = carregarScript(JS_SRC)
			.then(() => {
				if (!global.grisEditorLibs)
					throw new Error("Editor indisponível após o carregamento");
				prepararQuill(global.grisEditorLibs.Quill);
				return global.grisEditorLibs;
			})
			.catch((erro) => {
				carregando = null;
				throw erro;
			});
		return carregando;
	}

	// ─── HTML de entrada: o que o Quill entende ─────────────────

	/** Marca cada item de lista de tarefas com `data-list`, venha de onde vier: do próprio
	 * Quill (`<ul data-list>`), do editor anterior (`li.task-list-item`) ou do Markdown
	 * (`<li><input type="checkbox">`). */
	function normalizarEntrada(doc, comImagens) {
		// Nada de código nem mídia: o editor só guarda texto formatado.
		doc.querySelectorAll(
			"script, style, template, iframe, object, embed, video, audio"
		).forEach((no) => no.remove());
		// Imagem só quando o campo aceita e só a que já está no Gris (enviada pelo editor).
		doc.querySelectorAll("img").forEach((img) => {
			if (!comImagens || !imagemDoGris(img.getAttribute("src"))) img.remove();
		});
		// Tachado do Markdown chega como <del>; o Quill reconhece <s>.
		doc.querySelectorAll("del, strike").forEach((no) => {
			const s = doc.createElement("s");
			s.append(...no.childNodes);
			no.replaceWith(s);
		});
		doc.querySelectorAll("ul[data-list], ol[data-list]").forEach((lista) => {
			const tipo = lista.getAttribute("data-list");
			if (tipo !== "checked" && tipo !== "unchecked") return;
			lista.querySelectorAll(":scope > li").forEach((li) => {
				if (!li.hasAttribute("data-list")) li.setAttribute("data-list", tipo);
			});
		});
		doc.querySelectorAll("li.task-list-item, li[data-task]").forEach((li) => {
			const feito =
				li.classList.contains("checked") ||
				li.getAttribute("data-task-checked") === "true";
			li.setAttribute("data-list", feito ? "checked" : "unchecked");
		});
		doc.querySelectorAll(
			"li > input[type=checkbox], li > p:first-child > input[type=checkbox]"
		).forEach((caixa) => {
			const li = caixa.closest("li");
			li.setAttribute(
				"data-list",
				caixa.checked || caixa.hasAttribute("checked") ? "checked" : "unchecked"
			);
			caixa.remove();
		});
		// Item de lista com <p> dentro (lista "solta" do Markdown) vira linha simples.
		doc.querySelectorAll("li > p").forEach((p) => {
			p.replaceWith(...p.childNodes);
		});
	}

	function imagemDoGris(src) {
		return /^\/(private\/)?files\/[^\s"'<>]+$/.test(String(src || ""));
	}

	// ─── imagens: reduzir no navegador e subir como arquivo ─────

	const URL_DE_ENVIO = "/api/method/gris.api.editor_imagens.enviar_imagem";
	const MAIOR_LADO = 1600;
	const TIPOS_DE_IMAGEM = ["image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"];

	function avisar(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 5000 } },
			})
		);
	}

	/** Foto de celular tem 4000 px e 5 MB: reduz antes de subir. O servidor regrava de
	 * qualquer jeito (tamanho, formato e sem metadados); aqui é só para o envio ser rápido. */
	async function reduzir(arquivo) {
		try {
			const bitmap = await createImageBitmap(arquivo);
			const escala = Math.min(1, MAIOR_LADO / Math.max(bitmap.width, bitmap.height));
			if (escala === 1 && arquivo.size < 1.5 * 1024 * 1024) return arquivo;
			const tela = document.createElement("canvas");
			tela.width = Math.round(bitmap.width * escala);
			tela.height = Math.round(bitmap.height * escala);
			tela.getContext("2d").drawImage(bitmap, 0, 0, tela.width, tela.height);
			const blob = await new Promise((ok) => tela.toBlob(ok, "image/webp", 0.85));
			return blob || arquivo;
		} catch (_erro) {
			return arquivo;
		}
	}

	async function subirImagem(arquivo) {
		const corpo = new FormData();
		corpo.append("file", await reduzir(arquivo), "imagem.webp");
		const resposta = await fetch(URL_DE_ENVIO, {
			method: "POST",
			headers: {
				Accept: "application/json",
				"X-Frappe-CSRF-Token": (global.frappe && global.frappe.csrf_token) || "",
			},
			credentials: "same-origin",
			body: corpo,
		});
		const dados = await resposta.json().catch(() => ({}));
		if (!resposta.ok || !dados.message || !dados.message.file_url) {
			let mensagem =
				resposta.status === 429
					? "Muitas imagens enviadas na última hora. Tente mais tarde."
					: "Não foi possível enviar a imagem.";
			try {
				const lista = JSON.parse(dados._server_messages || "[]");
				const ultima = lista.length ? JSON.parse(lista[lista.length - 1]) : null;
				// Texto puro da mensagem do servidor (pode vir com HTML do frappe.throw).
				if (ultima && ultima.message)
					mensagem =
						new DOMParser().parseFromString(String(ultima.message), "text/html").body
							.textContent || mensagem;
			} catch (_e) {
				/* fica a mensagem padrão */
			}
			throw new Error(mensagem);
		}
		return dados.message.file_url;
	}

	// ─── HTML de saída ──────────────────────────────────────────

	/** O getSemanticHTML do Quill 2.0.3 troca todo espaço por &nbsp; — o texto deixaria
	 * de quebrar linha nas telas de leitura. Volta o espaço comum, mantendo só o que
	 * precisa ser fixo (espaços seguidos). */
	function espacosNormais(html) {
		return html.replace(/(?:&nbsp;)+/g, (trecho) => {
			const n = trecho.length / 6;
			return n === 1 ? " " : ` ${"&nbsp;".repeat(n - 1)}`;
		});
	}

	/** Lista de tarefas: o Quill abre uma <ul> nova a cada troca entre feito e a fazer
	 * (a marca fica no <li data-list>). Na saída, as listas de tarefas vizinhas viram uma. */
	function juntarListasDeTarefas(html) {
		if (!html.includes("data-list=")) return html;
		const doc = new DOMParser().parseFromString(html, "text/html");
		const deTarefas = (el) =>
			el &&
			el.nodeName === "UL" &&
			el.children.length > 0 &&
			Array.from(el.children).every((li) =>
				/^(checked|unchecked)$/.test(li.getAttribute("data-list") || "")
			);
		doc.querySelectorAll("ul").forEach((lista) => {
			if (lista.isConnected && deTarefas(lista) && deTarefas(lista.previousElementSibling)) {
				lista.previousElementSibling.append(...lista.childNodes);
				lista.remove();
			}
		});
		return doc.body.innerHTML;
	}

	function vazio(quill) {
		return quill
			.getContents()
			.ops.every((op) => typeof op.insert === "string" && !op.insert.trim());
	}

	// ─── Markdown ───────────────────────────────────────────────

	/** Escapa só o que viraria formatação. Colchetes ficam como estão: o padrão do turndown
	 * estragaria marcadores como "[A CONFIRMAR: …]"; e "snake_case" ou "3 * 4" não mudam. */
	function escaparMarkdown(texto) {
		return texto
			.replace(/\\/g, "\\\\")
			.replace(/(?<![\p{L}\p{N}])_|_(?![\p{L}\p{N}])/gu, "\\_")
			.replace(/\*(?=\S)|(?<=\S)\*/g, "\\*")
			.replace(/`/g, "\\`")
			.replace(/~~/g, "\\~~")
			.replace(/^(#{1,6} )/gm, "\\$1")
			.replace(/^([-+] )/gm, "\\$1")
			.replace(/^(\d+)\. /gm, "$1\\. ")
			.replace(/^>/gm, "\\>");
	}

	function criarTurndown(libs) {
		const td = new libs.TurndownService({
			headingStyle: "atx",
			bulletListMarker: "-",
			codeBlockStyle: "fenced",
			emDelimiter: "*",
			strongDelimiter: "**",
			hr: "---",
		});
		td.escape = escaparMarkdown;
		td.addRule("tachado", {
			filter: ["del", "s", "strike"],
			replacement: (conteudo) => `~~${conteudo}~~`,
		});
		// Item de lista com um espaço depois do marcador ("- item", "1. item") e tarefas
		// como "- [x] item". O padrão do turndown alinha em 4 colunas ("-   item").
		td.addRule("itemDeLista", {
			filter: "li",
			replacement: (conteudo, no) => {
				const lista = no.parentNode;
				let marca = "- ";
				if (lista.nodeName === "OL") {
					const inicio = Number(lista.getAttribute("start") || 1);
					marca = `${inicio + Array.prototype.indexOf.call(lista.children, no)}. `;
				}
				const tarefa = no.getAttribute("data-list");
				if (tarefa === "checked" || tarefa === "unchecked")
					marca += `[${tarefa === "checked" ? "x" : " "}] `;
				const recuo = " ".repeat(lista.nodeName === "OL" ? marca.length : 2);
				const texto = conteudo
					.replace(/^\n+/, "")
					.replace(/\n+$/, "\n")
					.replace(/\n/gm, `\n${recuo}`);
				const fim = no.nextSibling && !/\n$/.test(texto) ? "\n" : "";
				return marca + texto + fim;
			},
		});
		// Bloco de código do Quill sai como <pre> sem <code>.
		td.addRule("blocoDeCodigo", {
			filter: (no) => no.nodeName === "PRE" && !no.querySelector("code"),
			replacement: (_conteudo, no) =>
				`\n\n\`\`\`\n${no.textContent.replace(/\n$/, "")}\n\`\`\`\n\n`,
		});
		return td;
	}

	function markdownParaHtml(libs, markdown) {
		const html = libs.marked.parse(String(markdown || ""), { gfm: true, breaks: false });
		return libs.DOMPurify.sanitize(html);
	}

	// ─── criação ────────────────────────────────────────────────

	function montarBarra(itens) {
		return (itens || BARRA_PADRAO)
			.map((grupo) => grupo.flatMap((nome) => CONTROLES[nome] || []))
			.filter((grupo) => grupo.length);
	}

	function rotularBarra(barra) {
		barra.querySelectorAll("button").forEach((botao) => {
			const formato = Array.from(botao.classList)
				.find((c) => c.startsWith("ql-"))
				?.slice(3);
			if (!formato) return;
			const valor = botao.getAttribute("value");
			const rotulo = ROTULOS[valor ? `${formato}:${valor}` : formato];
			if (!rotulo) return;
			botao.setAttribute("aria-label", rotulo);
			botao.title = rotulo;
		});
		barra.setAttribute("role", "toolbar");
		barra.setAttribute("aria-label", "Formatação");
	}

	/** Delta do HTML colado/convertido sem a quebra final solta: um parágrafo só entra no
	 * meio de uma linha sem partir a linha em duas. */
	function semQuebraFinal(Delta, delta) {
		const ops = delta.ops.slice();
		const ultima = ops[ops.length - 1];
		if (ultima && typeof ultima.insert === "string" && !ultima.attributes) {
			const resto = ultima.insert.replace(/\n$/, "");
			if (resto !== ultima.insert) {
				if (resto) ops[ops.length - 1] = { insert: resto };
				else ops.pop();
			}
		}
		return new Delta(ops);
	}

	/**
	 * Opções extras para quem precisa (ex.: a ata da assembleia):
	 *   antesDeCarregar(doc): mexe no HTML (já num Document) antes de ir para o Quill;
	 *   antesDoMarkdown(doc): mexe no HTML de saída antes da conversão para Markdown
	 *     (blots próprios voltam a ser texto aqui);
	 *   formatosExtras: nomes de blots próprios aceitos além dos da barra;
	 *   formatos: troca a lista de formatos aceitos (ex.: só negrito, itálico e listas —
	 *     o que vier colado com outro formato entra como texto simples);
	 *   linhaUnica: uma linha só, sem barra (Enter não quebra); leia com `getTexto()`.
	 */
	function create(host, opcoes) {
		if (!host)
			return Promise.reject(new Error("gris.editor.create: elemento alvo obrigatório"));
		const op = opcoes || {};
		return ensure().then((libs) => {
			const { Quill } = libs;
			host.innerHTML = "";
			host.classList.add("gris-editor");
			const altura = op.height || "auto";
			host.classList.toggle("gris-editor--auto", altura === "auto");
			if (altura !== "auto") host.style.setProperty("--gris-editor-altura", altura);
			const area = document.createElement("div");
			area.className = "gris-editor__area";
			host.appendChild(area);

			const comImagens = op.imagens === true;
			const linhaUnica = op.linhaUnica === true;
			host.classList.toggle("gris-editor--linha", linhaUnica);
			const barraItens = (op.toolbarItems || BARRA_PADRAO).map((grupo) =>
				grupo.filter((nome) => nome !== "image" || comImagens)
			);
			if (comImagens && !barraItens.some((g) => g.includes("image")))
				barraItens.push(["image"]);
			let enviando = 0;
			const status = document.createElement("p");
			status.className = "gris-editor__status";
			status.setAttribute("aria-live", "polite");

			async function inserirImagens(indice, arquivos) {
				const imagens = Array.from(arquivos || []).filter((a) =>
					TIPOS_DE_IMAGEM.includes(a.type)
				);
				if (!imagens.length) {
					if (arquivos && arquivos.length)
						avisar("error", "Envie uma imagem PNG, JPEG, WebP ou GIF.");
					return;
				}
				enviando += 1;
				host.classList.add("gris-editor--enviando");
				status.textContent =
					imagens.length > 1
						? `Enviando ${imagens.length} imagens…`
						: "Enviando imagem…";
				let posicao = indice;
				try {
					for (const arquivo of imagens) {
						const url = await subirImagem(arquivo);
						quill.insertEmbed(posicao, "image", url, Quill.sources.USER);
						posicao += 1;
					}
					quill.setSelection(posicao, Quill.sources.SILENT);
				} catch (erro) {
					avisar("error", erro.message);
				} finally {
					enviando -= 1;
					if (!enviando) {
						host.classList.remove("gris-editor--enviando");
						status.textContent = "";
					}
				}
			}

			const quill = new Quill(area, {
				theme: "snow",
				// A caixa do link fica dentro da área (que rola), sem ser cortada.
				bounds: area,
				placeholder: op.placeholder || "",
				// Só o que a barra oferece: colar de outro lugar não traz cor, fonte nem imagem.
				formats: (op.formatos || FORMATOS).concat(
					comImagens ? ["image"] : [],
					op.formatosExtras || []
				),
				modules: {
					// Linha única: Enter (com ou sem Shift) não abre parágrafo.
					keyboard: linhaUnica
						? {
								bindings: {
									linhaUnica: {
										key: "Enter",
										shiftKey: null,
										handler: () => false,
									},
								},
						  }
						: {},
					// Colar ou arrastar arquivo: sobe para o servidor (nunca base64 no texto).
					uploader: {
						mimetypes: TIPOS_DE_IMAGEM,
						handler(intervalo, arquivos) {
							if (comImagens) inserirImagens(intervalo.index, arquivos);
						},
					},
					clipboard: {
						// HTML colado de outro site: imagem de fora (ou em base64) fica de fora.
						matchers: [
							[
								"img",
								(no, delta) =>
									comImagens && imagemDoGris(no.getAttribute("src"))
										? delta
										: new (Quill.import("delta"))(),
							],
						],
					},
					toolbar: linhaUnica
						? false
						: {
								container: montarBarra(barraItens),
								handlers: {
									undo() {
										this.quill.history.undo();
									},
									redo() {
										this.quill.history.redo();
									},
									image() {
										const escolher = document.createElement("input");
										escolher.type = "file";
										escolher.accept = TIPOS_DE_IMAGEM.join(",");
										escolher.multiple = true;
										escolher.addEventListener("change", () => {
											const r = quill.getSelection(true);
											inserirImagens(
												r ? r.index : quill.getLength(),
												escolher.files
											);
										});
										escolher.click();
									},
									divider() {
										const r = this.quill.getSelection(true);
										this.quill.insertEmbed(
											r.index,
											"divider",
											true,
											Quill.sources.USER
										);
										this.quill.setSelection(r.index + 1, Quill.sources.SILENT);
									},
								},
						  },
				},
			});
			// Quem lê a tela ouve o rótulo do campo na área editável, não no contêiner.
			quill.root.setAttribute("role", "textbox");
			quill.root.setAttribute("aria-multiline", "true");
			const rotulo = host.getAttribute("aria-labelledby");
			if (rotulo) quill.root.setAttribute("aria-labelledby", rotulo);
			if (op.ariaLabel) quill.root.setAttribute("aria-label", op.ariaLabel);
			const barra = host.querySelector(".ql-toolbar");
			if (barra) rotularBarra(barra);
			if (comImagens) host.appendChild(status);
			const tooltip = quill.theme && quill.theme.tooltip;
			if (tooltip && tooltip.textbox) tooltip.textbox.setAttribute("data-link", "https://…");

			let td = null;
			const turndown = () => (td = td || criarTurndown(libs));

			// O clique num botão fora do editor tira o foco e a seleção: guarda a última.
			let ultimaSelecao = null;
			quill.on("selection-change", (intervalo) => {
				if (intervalo) ultimaSelecao = intervalo;
			});

			function seguro(html) {
				// O export do Quill 2.0.3 tem aviso de XSS (GHSA-v3m3-f69x-jf25, sem versão
				// corrigida): o HTML só sai do editor depois de passar pelo DOMPurify.
				return juntarListasDeTarefas(espacosNormais(libs.DOMPurify.sanitize(html)));
			}

			function htmlParaMarkdown(html) {
				const doc = new DOMParser().parseFromString(html, "text/html");
				if (typeof op.antesDoMarkdown === "function") op.antesDoMarkdown(doc);
				return turndown()
					.turndown(doc.body)
					.replace(/[\u00a0]/g, " ")
					.replace(/\ufeff/g, "")
					.trim();
			}

			function intervaloValido(intervalo) {
				if (!intervalo) return null;
				const total = quill.getLength();
				const indice = Math.max(0, Math.min(intervalo.index, total - 1));
				const tamanho = Math.max(0, Math.min(intervalo.length || 0, total - 1 - indice));
				return { index: indice, length: tamanho };
			}

			function carregarHtml(html) {
				const doc = new DOMParser().parseFromString(String(html || ""), "text/html");
				normalizarEntrada(doc, comImagens);
				if (typeof op.antesDeCarregar === "function") op.antesDeCarregar(doc);
				const delta = quill.clipboard.convert({ html: doc.body.innerHTML, text: "" });
				quill.setContents(delta, Quill.sources.SILENT);
				quill.history.clear();
			}

			const editor = {
				quill,
				getHTML() {
					if (vazio(quill)) return "";
					return seguro(quill.getSemanticHTML());
				},
				setHTML(html) {
					carregarHtml(html);
				},
				getMarkdown() {
					if (vazio(quill)) return "";
					return htmlParaMarkdown(editor.getHTML());
				},
				setMarkdown(markdown) {
					carregarHtml(markdownParaHtml(libs, markdown));
				},
				/** Texto puro numa linha (para `linhaUnica`). */
				getTexto() {
					return quill.getText().replace(/\s+/g, " ").trim();
				},
				setTexto(texto) {
					quill.setText(String(texto || ""), Quill.sources.SILENT);
					quill.history.clear();
				},
				/** O trecho selecionado agora ou, sem foco, o último que esteve selecionado.
				 * Sem trecho (só o cursor), `null`. */
				selecao() {
					const intervalo = intervaloValido(quill.getSelection() || ultimaSelecao);
					if (!intervalo || !intervalo.length) return null;
					const { index, length } = intervalo;
					return {
						indice: index,
						tamanho: length,
						texto: quill.getText(index, length),
						markdown: htmlParaMarkdown(seguro(quill.getSemanticHTML(index, length))),
					};
				},
				/** Troca o trecho (`intervalo` = {indice, tamanho}; sem ele, a seleção) pelo
				 * markdown dado. Entra como edição da pessoa: o Desfazer volta o anterior. */
				substituirSelecao(markdown, intervalo) {
					const alvo = intervaloValido(
						intervalo
							? { index: intervalo.indice, length: intervalo.tamanho }
							: quill.getSelection() || ultimaSelecao
					);
					if (!alvo) return null;
					const Delta = Quill.import("delta");
					const html = markdownParaHtml(libs, markdown);
					const novo = semQuebraFinal(
						Delta,
						quill.clipboard.convert({ html, text: "" })
					);
					quill.updateContents(
						new Delta().retain(alvo.index).delete(alvo.length).concat(novo),
						Quill.sources.USER
					);
					const tamanho = novo.length();
					ultimaSelecao = { index: alvo.index, length: tamanho };
					quill.setSelection(alvo.index + tamanho, 0, Quill.sources.SILENT);
					return { indice: alvo.index, tamanho };
				},
				/** "change" a cada mudança que não veio de setHTML/setMarkdown. Devolve a função
				 * que desliga o ouvinte. */
				on(evento, fn) {
					if (evento !== "change") return () => {};
					const ouvinte = (_delta, _antes, origem) => fn(origem);
					quill.on("text-change", ouvinte);
					return () => quill.off("text-change", ouvinte);
				},
				enable(ligado) {
					quill.enable(ligado !== false);
					host.classList.toggle("gris-editor--leitura", ligado === false);
				},
				focus() {
					quill.focus();
				},
			};

			if (op.formato === "markdown") editor.setMarkdown(op.initialValue || "");
			else if (op.initialValue) editor.setHTML(op.initialValue);
			return editor;
		});
	}

	global.gris = global.gris || {};
	global.gris.editor = { ensure, create };
})(window);
