/*
 * Apoio comum às páginas de /administracao/assembleias e /assembleias: transporte,
 * escape, toast, datas e o calendário do datepicker dentro de <dialog>.
 *
 * Carregado por templates/includes/assembleias_comum.html, sem `defer`, para estar
 * pronto quando o script co-localizado de cada página (injetado inline no fim do
 * body) rodar. Expõe `window.grisAssembleias`.
 */
(function () {
	"use strict";

	const API = "gris.api.assembleias.";
	// O Frappe recusa o token CSRF quando a sessão muda depois que a página abriu (login
	// em outra aba, no Desk ou em outra porta do mesmo host) e responde só "Requisição
	// Inválida", que não diz o que fazer.
	const MENSAGEM_DE_SESSAO =
		"Sua sessão mudou depois que esta página foi aberta (por exemplo, um login em outra aba). Recarregue a página para continuar.";
	const DISTANCIA_DO_CAMPO = 6;
	const MARGEM_DA_TELA = 8;

	function escapeHtml(valor) {
		// Por substituição, e não pelo truque textContent -> innerHTML: aquele não escapa
		// aspas, e o texto também vai para atributos (title, aria-label, href).
		return String(valor == null ? "" : valor)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function icone(nome, tamanho) {
		return `<svg class="ds-lucide ds-lucide--${
			tamanho || "sm"
		}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="/assets/gris/design_system/icons/lucide/sprite.svg#${nome}" /></svg>`;
	}

	/** Texto puro da mensagem do servidor. Pelo DOM, e não por regex: tirar `<...>`
	 * numa passada só pode reconstituir marcação. `DOMParser` não executa script. */
	function textoSimples(html) {
		const doc = new DOMParser().parseFromString(String(html == null ? "" : html), "text/html");
		return (doc.body.textContent || "").trim();
	}

	function toast(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 4500 } },
			})
		);
	}

	/**
	 * Chama `gris.api.assembleias.<metodo>`.
	 *
	 * `fetch`, e não `frappe.call`: no portal, `frappe.call` nunca chama o `error` e
	 * engole a mensagem do `frappe.throw`, que é o que explica a recusa.
	 */
	async function chamar(metodo, args) {
		const resposta = await fetch(`/api/method/${API}${metodo}`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Accept: "application/json",
				"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
			},
			credentials: "same-origin",
			body: JSON.stringify(args || {}),
		});
		const json = await resposta.json().catch(() => ({}));
		if (!resposta.ok) {
			if (json.exc_type === "CSRFTokenError") throw new Error(MENSAGEM_DE_SESSAO);
			let mensagem = "Não foi possível concluir a ação.";
			try {
				const lista = JSON.parse(json._server_messages || "[]");
				if (lista.length) mensagem = JSON.parse(lista[lista.length - 1]).message;
			} catch (e) {
				/* fica a mensagem genérica */
			}
			throw new Error(textoSimples(mensagem));
		}
		return json.message;
	}

	/**
	 * Baixa um PDF de `gris.api.assembleias.<metodo>`. Por POST e `fetch`, e não por
	 * `window.open`: um erro do servidor vira toast em vez de uma aba com traceback.
	 */
	async function baixarPdf(metodo, args, nomeDoArquivo) {
		const resposta = await fetch(`/api/method/${API}${metodo}`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
			},
			credentials: "same-origin",
			body: JSON.stringify(args || {}),
		});
		const tipo = resposta.headers.get("Content-Type") || "";
		if (!resposta.ok || !tipo.includes("pdf")) {
			const json = await resposta.json().catch(() => ({}));
			if (json.exc_type === "CSRFTokenError") throw new Error(MENSAGEM_DE_SESSAO);
			let mensagem = "Não foi possível gerar o PDF.";
			try {
				const lista = JSON.parse(json._server_messages || "[]");
				if (lista.length) mensagem = JSON.parse(lista[lista.length - 1]).message;
			} catch (e) {
				/* fica a mensagem genérica */
			}
			throw new Error(textoSimples(mensagem));
		}
		const url = URL.createObjectURL(await resposta.blob());
		const link = document.createElement("a");
		link.href = url;
		link.download = nomeDoArquivo;
		document.body.appendChild(link);
		link.click();
		link.remove();
		setTimeout(() => URL.revokeObjectURL(url), 10000);
	}

	/**
	 * Diálogo com barra de progresso enquanto `acao()` roda (geração no Google Docs e PDF).
	 *
	 * O Drive não informa o andamento: a barra avança por estimativa, em etapas, sem passar
	 * de 92% até a resposta chegar, e completa quando ela chega. Devolve o que `acao` devolver.
	 */
	const ETAPAS_DO_DOCUMENTO = [
		[0, "Copiando o papel timbrado para a pasta da assembleia…"],
		[30, "Escrevendo o documento no Google Docs…"],
		[62, "Exportando o PDF…"],
		[85, "Quase pronto…"],
	];

	async function comProgresso(titulo, acao) {
		let dialog = document.getElementById("asm-progresso");
		if (!dialog) {
			document.body.insertAdjacentHTML(
				"beforeend",
				`<dialog id="asm-progresso" class="dialog asm-progresso" aria-labelledby="asm-progresso-titulo" aria-describedby="asm-progresso-etapa">
					<div>
						<header><h2 id="asm-progresso-titulo"></h2><p id="asm-progresso-etapa"></p></header>
						<section>
							<div class="asm-progresso__barra" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-labelledby="asm-progresso-titulo"><span></span></div>
							<p class="asm-progresso__nota">O documento editável fica na pasta da assembleia no Drive.</p>
						</section>
					</div>
				</dialog>`
			);
			dialog = document.getElementById("asm-progresso");
			// Não fecha com Esc no meio da geração.
			dialog.addEventListener("cancel", (evento) => evento.preventDefault());
		}
		const barra = dialog.querySelector(".asm-progresso__barra");
		const preenchido = barra.querySelector("span");
		const etapa = dialog.querySelector("#asm-progresso-etapa");
		let progresso = 0;
		const mostrar = () => {
			const valor = Math.round(progresso);
			preenchido.style.width = `${valor}%`;
			barra.setAttribute("aria-valuenow", String(valor));
			etapa.textContent = ETAPAS_DO_DOCUMENTO.filter(([limite]) => valor >= limite).pop()[1];
		};
		dialog.querySelector("#asm-progresso-titulo").textContent = titulo;
		mostrar();
		dialog.showModal();
		const timer = setInterval(() => {
			progresso += (92 - progresso) * 0.05;
			mostrar();
		}, 250);
		try {
			const resultado = await acao();
			progresso = 100;
			mostrar();
			etapa.textContent = "Pronto.";
			await new Promise((pronto) => setTimeout(pronto, 400));
			return resultado;
		} finally {
			clearInterval(timer);
			dialog.close();
		}
	}

	function lerJson(texto, padrao) {
		try {
			return JSON.parse(texto || "");
		} catch (e) {
			return padrao;
		}
	}

	function dataBR(valor) {
		const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(valor || ""));
		return match ? `${match[3]}/${match[2]}/${match[1]}` : "";
	}

	const DIAS_DA_SEMANA = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];

	function diaDaSemana(valor) {
		const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(valor || ""));
		if (!match) return "";
		return DIAS_DA_SEMANA[new Date(+match[1], +match[2] - 1, +match[3]).getDay()];
	}

	/** O select do design system expõe `value` na raiz; o hidden guarda o valor atual. */
	function valorDoSelect(id) {
		const elemento = document.getElementById(id);
		if (!elemento) return "";
		const hidden = elemento.querySelector('input[type="hidden"]');
		return hidden ? hidden.value : "";
	}

	function definirComponente(id, valor) {
		const elemento = document.getElementById(id);
		if (elemento) elemento.value = valor == null ? "" : String(valor);
	}

	/** O switch do design system põe o id no rótulo, não no checkbox. */
	function switchDe(id) {
		const rotulo = document.getElementById(id);
		return rotulo ? rotulo.querySelector('input[type="checkbox"]') : null;
	}

	function posicionarCalendario(raizData, calendario) {
		const campo = raizData.querySelector(".datepicker-trigger").getBoundingClientRect();
		const altura = calendario.offsetHeight;
		const largura = calendario.offsetWidth;
		let topo = campo.bottom + DISTANCIA_DO_CAMPO;
		if (topo + altura > window.innerHeight - MARGEM_DA_TELA) {
			const acima = campo.top - DISTANCIA_DO_CAMPO - altura;
			topo =
				acima >= MARGEM_DA_TELA
					? acima
					: Math.max(MARGEM_DA_TELA, window.innerHeight - MARGEM_DA_TELA - altura);
		}
		const esquerda = Math.max(
			MARGEM_DA_TELA,
			Math.min(campo.left, window.innerWidth - MARGEM_DA_TELA - largura)
		);
		calendario.style.top = `${Math.round(topo)}px`;
		calendario.style.left = `${Math.round(esquerda)}px`;
	}

	/**
	 * Põe o calendário dos datepickers de um <dialog> na top layer (Popover API), acima do
	 * próprio dialog: dentro dele o calendário é recortado ou estica a caixa.
	 */
	function calendariosPorCimaDoDialog(dialog) {
		if (!dialog) return;
		dialog.querySelectorAll("[data-datepicker]").forEach((raizData) => {
			const calendario = raizData.querySelector(".datepicker-popover");
			if (!calendario || typeof calendario.showPopover !== "function") return;
			calendario.setAttribute("popover", "manual");
			const aberto = () => calendario.matches(":popover-open");
			new MutationObserver(() => {
				if (calendario.hidden) {
					if (aberto()) calendario.hidePopover();
				} else if (!aberto()) {
					calendario.showPopover();
					posicionarCalendario(raizData, calendario);
				}
			}).observe(calendario, { attributes: true, attributeFilter: ["hidden"] });
			const reposicionar = () => aberto() && posicionarCalendario(raizData, calendario);
			new ResizeObserver(reposicionar).observe(calendario);
			dialog.addEventListener("scroll", reposicionar, true);
			window.addEventListener("resize", reposicionar);
		});
		dialog.addEventListener("close", () => {
			dialog.querySelectorAll("[data-datepicker]").forEach((raizData) => {
				if (typeof raizData.close === "function") raizData.close();
			});
		});
	}

	/** Valor ISO (AAAA-MM-DD) de um datepicker, pelo hidden do componente. */
	function valorDaData(id) {
		const raiz = document.getElementById(id);
		const hidden = raiz && raiz.querySelector('input[type="hidden"]');
		return hidden ? hidden.value : "";
	}

	// ───────────────────────── Componentes gerados no JS ─────────────────────────

	let sequencia = 0;
	function novoId(prefixo) {
		sequencia += 1;
		return `${prefixo}-${Date.now().toString(36)}-${sequencia}`;
	}

	/**
	 * O mesmo markup da macro `select` do design system, para listas montadas no JS. O
	 * observer do Basecoat inicializa o componente quando ele entra no DOM. A opção
	 * escolhida já sai marcada no HTML, então não é preciso escrever `.value` depois.
	 */
	function selectHtml(id, itens, selecionado, atributos) {
		const atual = itens.find((item) => item.value === (selecionado || "")) || itens[0] || {};
		const opcoes = itens
			.map(
				(item, i) =>
					`<div id="${id}-items-${i + 1}" role="option" data-value="${escapeHtml(
						item.value
					)}"${item.value === atual.value ? ' aria-selected="true"' : ""}>${escapeHtml(
						item.label
					)}</div>`
			)
			.join("");
		return `<div id="${id}" class="select ${(atributos && atributos.class) || ""}">
			<button type="button" class="btn-outline w-full" id="${id}-trigger" aria-haspopup="listbox" aria-expanded="false" aria-controls="${id}-listbox"${
			atributos && atributos.label ? ` aria-label="${escapeHtml(atributos.label)}"` : ""
		}>
				<span class="truncate">${escapeHtml(atual.label || "")}</span>
				<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="lucide lucide-chevron-down text-muted-foreground opacity-50 shrink-0"><path d="m6 9 6 6 6-6"/></svg>
			</button>
			<div id="${id}-popover" data-popover aria-hidden="true">
				<div role="listbox" id="${id}-listbox" aria-orientation="vertical" aria-labelledby="${id}-trigger">${opcoes}</div>
			</div>
			<input type="hidden" name="${id}-value" value="${escapeHtml(atual.value || "")}">
		</div>`;
	}

	function switchHtml(rotulo, marcado, atributos) {
		return `<label class="switch ${
			(atributos && atributos.class) || ""
		}"><input type="checkbox" role="switch" class="input"${marcado ? " checked" : ""}${
			atributos && atributos.data ? ` ${atributos.data}` : ""
		}> <span>${escapeHtml(rotulo)}</span></label>`;
	}

	/**
	 * Editor de pauta: incluir, excluir, reordenar, título, votação, finalidade e
	 * orientação. Usado nas configurações (pautas padrão) e na aba Edital.
	 *
	 * `opcoes.finalidades`: [{label, value}] com a opção vazia primeiro.
	 * `opcoes.somenteLeitura`: mostra a pauta sem controles (edital publicado).
	 * `opcoes.orientacaoPadrao(finalidade)`: texto sugerido para um item novo.
	 * `opcoes.semOrientacao`: esconde a orientação (na assembleia ela é editada na Sessão).
	 * `opcoes.aoMudar()`: chamado a cada mudança (texto, votação, finalidade, ordem, inclusão
	 * e exclusão), para o salvamento automático.
	 * Devolve `{ itens(), adicionar(), sincronizarNomes(pauta) }`; `itens()` lê o DOM.
	 */
	function criarEditorDePauta(container, itensIniciais, opcoes) {
		const config = opcoes || {};
		const finalidades = config.finalidades || [{ label: "Sem finalidade", value: "" }];
		const lista = document.createElement("ol");
		lista.className = "asm-pauta";
		container.innerHTML = "";
		container.appendChild(lista);

		function linhaHtml(item) {
			const id = novoId("pauta-finalidade");
			if (config.somenteLeitura) {
				return `<li class="asm-pauta__item asm-pauta__item--leitura" data-item>
					<div class="asm-pauta__linha">
						<span class="asm-pauta__numero" data-numero></span>
						<p class="m-0">${escapeHtml(item.titulo)}${
					item.tem_votacao ? ' <span class="badge-outline">Votação</span>' : ""
				}</p>
					</div>
				</li>`;
			}
			return `<li class="asm-pauta__item" data-item data-name="${escapeHtml(
				item.name || ""
			)}">
				<div class="asm-pauta__linha">
					<span class="asm-pauta__numero" data-numero></span>
					<textarea class="textarea" rows="1" data-campo="titulo" aria-label="Título do item">${escapeHtml(
						item.titulo
					)}</textarea>
					<div class="asm-pauta__acoes">
						<button type="button" class="btn-sm-ghost" data-acao="subir" aria-label="Subir item">${icone(
							"arrow-up"
						)}</button>
						<button type="button" class="btn-sm-ghost" data-acao="descer" aria-label="Descer item">${icone(
							"arrow-down"
						)}</button>
						<button type="button" class="btn-sm-ghost" data-acao="remover" aria-label="Excluir item">${icone(
							"trash-2"
						)}</button>
					</div>
				</div>
				<div class="asm-pauta__opcoes">
					${switchHtml("Tem votação", !!item.tem_votacao, { data: 'data-campo="tem_votacao"' })}
					<div class="asm-pauta__finalidade">
						<span class="asm-pauta__rotulo" title="Liga o item aos formulários de candidatura, ao checklist e às orientações de condução.">Finalidade</span>
						${selectHtml(id, finalidades, item.finalidade || "", { label: "Finalidade" })}
					</div>
				</div>
				${
					config.semOrientacao
						? ""
						: `<details class="asm-pauta__orientacao">
					<summary>Orientação de condução</summary>
					<textarea class="textarea asm-textarea-alta" data-campo="orientacao_conducao" aria-label="Orientação de condução">${escapeHtml(
						item.orientacao_conducao || ""
					)}</textarea>
				</details>`
				}
			</li>`;
		}

		function renumerar() {
			lista.querySelectorAll("[data-numero]").forEach((el, i) => {
				el.textContent = `${i + 1}.`;
			});
		}

		function adicionar(item) {
			lista.insertAdjacentHTML("beforeend", linhaHtml(item));
			renumerar();
		}

		(itensIniciais || []).forEach(adicionar);

		const avisar = () => {
			if (config.aoMudar) config.aoMudar();
		};

		if (!config.somenteLeitura) {
			lista.addEventListener("click", (evento) => {
				const botao = evento.target.closest("[data-acao]");
				if (!botao) return;
				const item = botao.closest("[data-item]");
				if (botao.dataset.acao === "remover") item.remove();
				if (botao.dataset.acao === "subir" && item.previousElementSibling) {
					lista.insertBefore(item, item.previousElementSibling);
				}
				if (botao.dataset.acao === "descer" && item.nextElementSibling) {
					lista.insertBefore(item.nextElementSibling, item);
				}
				renumerar();
				avisar();
			});
			lista.addEventListener("input", avisar);
			// Escolher a finalidade num item sem orientação sugere a orientação dela.
			lista.addEventListener("change", (evento) => {
				const select = evento.target.closest(".select");
				if (!select || !config.orientacaoPadrao) return;
				const item = select.closest("[data-item]");
				const orientacao = item.querySelector('[data-campo="orientacao_conducao"]');
				if (orientacao && !orientacao.value.trim()) {
					const valor = select.querySelector('input[type="hidden"]').value;
					orientacao.value = config.orientacaoPadrao(valor) || "";
				}
			});
			// Votação (switch) e finalidade (select) avisam pelo `change`.
			lista.addEventListener("change", avisar);
		}

		function itens() {
			return Array.from(lista.querySelectorAll("[data-item]")).map((li) => {
				const item = {
					name: li.dataset.name || "",
					titulo: (li.querySelector('[data-campo="titulo"]')?.value || "").trim(),
					tem_votacao: li.querySelector('[data-campo="tem_votacao"]')?.checked ? 1 : 0,
					finalidade: li.querySelector('.select input[type="hidden"]')?.value || "",
				};
				// Sem o campo na tela, a orientação não vai: o servidor mantém a gravada.
				const orientacao = li.querySelector('[data-campo="orientacao_conducao"]');
				if (orientacao) item.orientacao_conducao = orientacao.value.trim();
				return item;
			});
		}

		/**
		 * Dá às linhas novas o `name` que o servidor criou, para a próxima gravação
		 * reconhecê-las. Linhas que já têm nome ficam como estão; as novas recebem, na
		 * ordem, os nomes da resposta que a tela ainda não conhece. O servidor ignora
		 * itens sem título, então eles também ficam de fora aqui.
		 */
		function sincronizarNomes(pauta) {
			const linhas = Array.from(lista.querySelectorAll("[data-item]")).filter((li) =>
				(li.querySelector('[data-campo="titulo"]')?.value || "").trim()
			);
			const conhecidos = new Set(linhas.map((li) => li.dataset.name).filter(Boolean));
			const novos = (pauta || []).map((item) => item.name).filter((n) => !conhecidos.has(n));
			linhas.forEach((li) => {
				if (!li.dataset.name && novos.length) li.dataset.name = novos.shift();
			});
		}

		return {
			itens,
			sincronizarNomes,
			adicionar: (item) => {
				adicionar(
					item || { titulo: "", tem_votacao: 0, finalidade: "", orientacao_conducao: "" }
				);
				avisar();
			},
		};
	}

	/**
	 * Pauta compacta da assembleia: uma linha por item, que abre para edição no lugar.
	 * A linha mostra o número, o título e os selos (votação e o que o item aciona); a
	 * edição tem título, tipo do item (com a explicação do que ele aciona), votação e
	 * excluir. Reordena arrastando pela alça ou pelas setas (teclado e celular).
	 *
	 * Mesma interface do `criarEditorDePauta`: `{ itens(), adicionar(), sincronizarNomes() }`.
	 * `opcoes.finalidades`: [{label, value, descricao, abre_formulario}], vazia primeiro.
	 * `opcoes.comOrientacao`: mostra a orientação de condução na edição (configurações), com
	 * `opcoes.orientacaoPadrao(finalidade)` sugerindo o texto quando ele está vazio.
	 */
	function criarPautaCompacta(container, itensIniciais, opcoes) {
		const config = opcoes || {};
		const finalidades = config.finalidades || [{ label: "Sem finalidade", value: "" }];
		const porValor = Object.fromEntries(finalidades.map((f) => [f.value, f]));
		const lista = document.createElement("ol");
		lista.className = "asm-pauta asm-pauta--compacta";
		container.innerHTML = "";
		container.appendChild(lista);

		const avisar = () => {
			if (config.aoMudar) config.aoMudar();
		};

		function selosHtml(votacao, finalidade) {
			const tipo = porValor[finalidade || ""];
			const selos = [];
			if (votacao) selos.push('<span class="badge-outline">Votação</span>');
			if (finalidade && tipo) {
				selos.push(
					`<span class="${
						tipo.abre_formulario
							? "badge-secondary asm-selo-formulario"
							: "badge-outline"
					}" title="${escapeHtml(tipo.descricao || "")}">${escapeHtml(
						tipo.label
					)}</span>`
				);
			}
			return selos.join("");
		}

		function linhaHtml(item) {
			if (config.somenteLeitura) {
				return `<li class="asm-pauta__linha-compacta" data-item>
					<div class="asm-pauta__resumo">
						<span class="asm-pauta__numero" data-numero></span>
						<span class="asm-pauta__titulo-texto">${escapeHtml(item.titulo)}</span>
						<span class="asm-pauta__selos">${selosHtml(item.tem_votacao, item.finalidade)}</span>
					</div>
				</li>`;
			}
			const id = novoId("pauta-tipo");
			const tipo = porValor[item.finalidade || ""] || finalidades[0];
			return `<li class="asm-pauta__linha-compacta" data-item data-name="${escapeHtml(
				item.name || ""
			)}">
				<div class="asm-pauta__resumo">
					<span class="asm-pauta__alca" data-alca title="Arraste para reordenar" aria-hidden="true">${icone(
						"grip-vertical"
					)}</span>
					<span class="asm-pauta__numero" data-numero></span>
					<button type="button" class="asm-pauta__abrir" data-acao="abrir" aria-expanded="false">
						<span class="asm-pauta__titulo-texto" data-titulo-resumo>${
							escapeHtml(item.titulo) ||
							'<em class="text-muted-foreground">Item sem título</em>'
						}</span>
					</button>
					<span class="asm-pauta__selos" data-selos>${selosHtml(item.tem_votacao, item.finalidade)}</span>
					<span class="asm-pauta__setas">
						<button type="button" class="btn-sm-ghost" data-acao="subir" aria-label="Subir item">${icone(
							"arrow-up"
						)}</button>
						<button type="button" class="btn-sm-ghost" data-acao="descer" aria-label="Descer item">${icone(
							"arrow-down"
						)}</button>
					</span>
				</div>
				<div class="asm-pauta__detalhe" data-detalhe hidden>
					<label class="asm-pauta__campo">
						<span>Título</span>
						<textarea class="textarea" rows="2" data-campo="titulo">${escapeHtml(item.titulo)}</textarea>
					</label>
					<div class="asm-pauta__campos">
						<div class="asm-pauta__campo">
							<span id="${id}-rotulo">Tipo do item</span>
							${selectHtml(id, finalidades, item.finalidade || "", { class: "w-full", label: "Tipo do item" })}
							<p class="asm-pauta__explica" data-explica>${escapeHtml(tipo.descricao || "")}</p>
						</div>
						<div class="asm-pauta__campo asm-pauta__campo--votacao">
							<span>Votação</span>
							${switchHtml("Tem votação", !!item.tem_votacao, { data: 'data-campo="tem_votacao"' })}
						</div>
					</div>
					${
						config.comOrientacao
							? `<label class="asm-pauta__campo">
						<span>Orientação de condução</span>
						<textarea class="textarea" rows="5" data-campo="orientacao_conducao">${escapeHtml(
							item.orientacao_conducao || ""
						)}</textarea>
						<span class="asm-pauta__explica">O roteiro que a mesa vê neste item no modo sessão. Aceita **negrito** e listas com "- ".</span>
					</label>`
							: ""
					}
					<div class="asm-pauta__rodape">
						<button type="button" class="btn-sm-ghost asm-pauta__excluir" data-acao="remover">${icone(
							"trash-2"
						)}<span>Excluir item</span></button>
						<button type="button" class="btn-sm-outline" data-acao="abrir">Concluir edição</button>
					</div>
				</div>
			</li>`;
		}

		function renumerar() {
			lista.querySelectorAll("[data-numero]").forEach((el, i) => {
				el.textContent = `${i + 1}.`;
			});
		}

		function atualizarResumo(li) {
			const titulo = li.querySelector('[data-campo="titulo"]').value.trim();
			li.querySelector("[data-titulo-resumo]").innerHTML = titulo
				? escapeHtml(titulo)
				: '<em class="text-muted-foreground">Item sem título</em>';
			const finalidade = li.querySelector('.select input[type="hidden"]')?.value || "";
			const votacao = li.querySelector('[data-campo="tem_votacao"]')?.checked;
			li.querySelector("[data-selos]").innerHTML = selosHtml(votacao, finalidade);
			li.querySelector("[data-explica]").textContent =
				(porValor[finalidade] || finalidades[0]).descricao || "";
			// Tipo escolhido num item sem orientação: sugere a orientação daquele tipo.
			const orientacao = li.querySelector('[data-campo="orientacao_conducao"]');
			if (orientacao && !orientacao.value.trim() && config.orientacaoPadrao) {
				orientacao.value = config.orientacaoPadrao(finalidade) || "";
			}
		}

		function abrir(li, aberto) {
			const detalhe = li.querySelector("[data-detalhe]");
			detalhe.hidden = !aberto;
			li.classList.toggle("is-aberto", aberto);
			li.querySelector(".asm-pauta__abrir").setAttribute("aria-expanded", String(aberto));
			if (aberto) li.querySelector('[data-campo="titulo"]').focus();
		}

		function adicionar(item, aberto) {
			lista.insertAdjacentHTML("beforeend", linhaHtml(item));
			renumerar();
			if (aberto && !config.somenteLeitura) abrir(lista.lastElementChild, true);
		}

		(itensIniciais || []).forEach((item) => adicionar(item, false));

		if (!config.somenteLeitura) {
			lista.addEventListener("click", (evento) => {
				const botao = evento.target.closest("[data-acao]");
				if (!botao) return;
				const li = botao.closest("[data-item]");
				const acao = botao.dataset.acao;
				if (acao === "abrir") {
					abrir(li, li.querySelector("[data-detalhe]").hidden);
					return;
				}
				if (acao === "remover") li.remove();
				if (acao === "subir" && li.previousElementSibling) {
					lista.insertBefore(li, li.previousElementSibling);
				}
				if (acao === "descer" && li.nextElementSibling) {
					lista.insertBefore(li.nextElementSibling, li);
				}
				renumerar();
				avisar();
				if (acao !== "remover") botao.focus();
			});
			lista.addEventListener("input", (evento) => {
				const li = evento.target.closest("[data-item]");
				if (li) atualizarResumo(li);
				avisar();
			});
			lista.addEventListener("change", (evento) => {
				const li = evento.target.closest("[data-item]");
				if (li) atualizarResumo(li);
				avisar();
			});

			// Arrastar pela alça. O item só fica arrastável enquanto a alça está presa, para
			// não atrapalhar a seleção de texto nos campos.
			let arrastando = null;
			lista.addEventListener("pointerdown", (evento) => {
				const alca = evento.target.closest("[data-alca]");
				if (alca) alca.closest("[data-item]").draggable = true;
			});
			lista.addEventListener("pointerup", () => {
				if (arrastando) return;
				lista.querySelectorAll("[data-item][draggable=true]").forEach((li) => {
					li.draggable = false;
				});
			});
			lista.addEventListener("dragstart", (evento) => {
				arrastando = evento.target.closest("[data-item]");
				if (!arrastando) return;
				arrastando.classList.add("is-arrastando");
				evento.dataTransfer.effectAllowed = "move";
				evento.dataTransfer.setData("text/plain", "");
			});
			lista.addEventListener("dragover", (evento) => {
				if (!arrastando) return;
				evento.preventDefault();
				const alvo = evento.target.closest("[data-item]");
				if (!alvo || alvo === arrastando) return;
				const caixa = alvo.getBoundingClientRect();
				const depois = evento.clientY > caixa.top + caixa.height / 2;
				lista.insertBefore(arrastando, depois ? alvo.nextElementSibling : alvo);
			});
			lista.addEventListener("dragend", () => {
				if (!arrastando) return;
				arrastando.classList.remove("is-arrastando");
				arrastando.draggable = false;
				arrastando = null;
				renumerar();
				avisar();
			});
		}

		function itens() {
			return Array.from(lista.querySelectorAll("[data-item]")).map((li) => {
				const item = {
					name: li.dataset.name || "",
					titulo: (li.querySelector('[data-campo="titulo"]')?.value || "").trim(),
					tem_votacao: li.querySelector('[data-campo="tem_votacao"]')?.checked ? 1 : 0,
					finalidade: li.querySelector('.select input[type="hidden"]')?.value || "",
				};
				const orientacao = li.querySelector('[data-campo="orientacao_conducao"]');
				if (orientacao) item.orientacao_conducao = orientacao.value.trim();
				return item;
			});
		}

		function sincronizarNomes(pauta) {
			const linhas = Array.from(lista.querySelectorAll("[data-item]")).filter((li) =>
				(li.querySelector('[data-campo="titulo"]')?.value || "").trim()
			);
			const conhecidos = new Set(linhas.map((li) => li.dataset.name).filter(Boolean));
			const novos = (pauta || []).map((item) => item.name).filter((n) => !conhecidos.has(n));
			linhas.forEach((li) => {
				if (!li.dataset.name && novos.length) li.dataset.name = novos.shift();
			});
		}

		return {
			itens,
			sincronizarNomes,
			adicionar: (item) => {
				adicionar(item || { titulo: "", tem_votacao: 0, finalidade: "" }, true);
				avisar();
			},
		};
	}

	// ───────────────────────── Texto com variáveis ─────────────────────────

	/**
	 * Troca um <textarea> por um editor em que as variáveis `{nome}` aparecem como badges.
	 *
	 * O textarea continua sendo o dono do valor: o editor escreve nele, com as chaves, a cada
	 * mudança e dispara `input`, então salvamento e prévia não mudam. Variáveis entram
	 * arrastadas da paleta (`.asm-var--paleta[data-var]`), clicadas nela (no cursor) ou
	 * digitadas entre chaves. Só nomes conhecidos viram badge; o resto fica como texto e o
	 * servidor recusa ao salvar, dizendo qual variável não existe.
	 *
	 * `opcoes.variaveis`: [{nome, rotulo, valor}]. `opcoes.somenteLeitura`: sem edição.
	 */
	function criarEditorDeVariaveis(textarea, opcoes) {
		const config = opcoes || {};
		const porNome = Object.fromEntries((config.variaveis || []).map((v) => [v.nome, v]));
		const padrao = /\{(\w+)\}/g;

		const editor = document.createElement("div");
		editor.className = "asm-texto-variaveis";
		editor.contentEditable = config.somenteLeitura ? "false" : "true";
		editor.setAttribute("role", "textbox");
		editor.setAttribute("aria-multiline", "true");
		const rotulo = textarea.closest(".field, [data-field]")?.querySelector("label");
		editor.setAttribute("aria-label", rotulo ? rotulo.textContent.trim() : "Texto");
		if (config.somenteLeitura) editor.setAttribute("aria-readonly", "true");
		textarea.hidden = true;
		textarea.insertAdjacentElement("afterend", editor);

		function badge(nome) {
			const v = porNome[nome];
			const el = document.createElement("span");
			el.className = "asm-var";
			el.contentEditable = "false";
			el.dataset.var = nome;
			el.draggable = !config.somenteLeitura;
			el.textContent = v.rotulo;
			// Sem assembleia (nas configurações), mostra só o nome da variável.
			el.title =
				v.valor === undefined
					? `{${nome}}`
					: `{${nome}}: ${v.valor || "sem valor nesta assembleia"}`;
			return el;
		}

		function desenhar(texto) {
			editor.textContent = "";
			String(texto || "")
				.split("\n")
				.forEach((linha, i) => {
					if (i) editor.appendChild(document.createElement("br"));
					let ultimo = 0;
					for (const achado of linha.matchAll(padrao)) {
						if (!porNome[achado[1]]) continue;
						if (achado.index > ultimo) {
							editor.appendChild(
								document.createTextNode(linha.slice(ultimo, achado.index))
							);
						}
						editor.appendChild(badge(achado[1]));
						ultimo = achado.index + achado[0].length;
					}
					if (ultimo < linha.length)
						editor.appendChild(document.createTextNode(linha.slice(ultimo)));
				});
			// Uma quebra no fim só aparece com um <br> sobrando depois dela.
			if (String(texto || "").endsWith("\n"))
				editor.appendChild(document.createElement("br"));
		}

		function serializar(no) {
			let texto = "";
			no.childNodes.forEach((filho, i) => {
				if (filho.nodeType === Node.TEXT_NODE) {
					texto += filho.textContent;
				} else if (filho.nodeName === "BR") {
					texto += "\n";
				} else if (filho.dataset && filho.dataset.var) {
					texto += `{${filho.dataset.var}}`;
				} else {
					// <div>/<p> que o navegador cria ao colar ou quebrar linha.
					if (i > 0 && /^(DIV|P)$/.test(filho.nodeName)) texto += "\n";
					texto += serializar(filho);
				}
			});
			return texto.replace(/\u00a0/g, " ");
		}

		function sincronizar() {
			const valor = serializar(editor).replace(/\n$/, "");
			if (valor === textarea.value) return;
			textarea.value = valor;
			textarea.dispatchEvent(new Event("input", { bubbles: true }));
		}

		/** `{nome}` digitado vira badge no lugar, com o cursor logo depois dele. */
		function converterDigitadas() {
			const selecao = window.getSelection();
			const caminho = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
			const nos = [];
			while (caminho.nextNode()) nos.push(caminho.currentNode);
			nos.forEach((no) => {
				let atual = no;
				let achado;
				padrao.lastIndex = 0;
				while ((achado = padrao.exec(atual.textContent))) {
					if (!porNome[achado[1]]) continue;
					const cursorAqui = selecao.anchorNode === atual ? selecao.anchorOffset : -1;
					const meio = atual.splitText(achado.index);
					const depois = meio.splitText(achado[0].length);
					const novo = badge(achado[1]);
					meio.replaceWith(novo);
					if (cursorAqui >= achado.index + achado[0].length) {
						const intervalo = document.createRange();
						intervalo.setStart(depois, cursorAqui - achado.index - achado[0].length);
						intervalo.collapse(true);
						selecao.removeAllRanges();
						selecao.addRange(intervalo);
					}
					atual = depois;
					padrao.lastIndex = 0;
				}
			});
		}

		// Onde inserir pelo clique na paleta: o último cursor dentro do editor.
		let ultimoCursor = null;
		document.addEventListener("selectionchange", () => {
			const selecao = window.getSelection();
			if (selecao.rangeCount && editor.contains(selecao.anchorNode)) {
				ultimoCursor = selecao.getRangeAt(0).cloneRange();
			}
		});

		function inserirNo(intervalo, nome) {
			const novo = badge(nome);
			intervalo.deleteContents();
			intervalo.insertNode(novo);
			// Um espaço depois, se não houver, para o cursor ter onde ficar.
			const proximo = novo.nextSibling;
			if (
				!proximo ||
				(proximo.nodeType === Node.TEXT_NODE && !/^\s/.test(proximo.textContent))
			) {
				novo.after(document.createTextNode(" "));
			}
			const depois = document.createRange();
			depois.setStart(novo.nextSibling, Math.min(1, novo.nextSibling.textContent.length));
			depois.collapse(true);
			const selecao = window.getSelection();
			selecao.removeAllRanges();
			selecao.addRange(depois);
			ultimoCursor = depois.cloneRange();
			sincronizar();
		}

		function inserir(nome) {
			if (config.somenteLeitura || !porNome[nome]) return;
			editor.focus();
			let intervalo = ultimoCursor;
			if (!intervalo || !editor.contains(intervalo.startContainer)) {
				intervalo = document.createRange();
				intervalo.selectNodeContents(editor);
				intervalo.collapse(false);
			}
			inserirNo(intervalo, nome);
		}

		function intervaloNoPonto(x, y) {
			if (document.caretRangeFromPoint) return document.caretRangeFromPoint(x, y);
			const posicao =
				document.caretPositionFromPoint && document.caretPositionFromPoint(x, y);
			if (!posicao) return null;
			const intervalo = document.createRange();
			intervalo.setStart(posicao.offsetNode, posicao.offset);
			intervalo.collapse(true);
			return intervalo;
		}

		desenhar(textarea.value);
		if (config.somenteLeitura) return { inserir() {}, editor };

		editor.addEventListener("input", () => {
			converterDigitadas();
			sincronizar();
		});
		editor.addEventListener("keydown", (evento) => {
			if (evento.key === "Enter") {
				evento.preventDefault();
				document.execCommand("insertLineBreak");
			}
		});
		editor.addEventListener("paste", (evento) => {
			evento.preventDefault();
			const texto = (evento.clipboardData || window.clipboardData).getData("text/plain");
			document.execCommand("insertText", false, texto);
		});

		// Arrastar: da paleta (copia) ou de dentro do próprio texto (move).
		let arrastado = null;
		editor.addEventListener("dragstart", (evento) => {
			const el = evento.target.closest && evento.target.closest(".asm-var");
			if (!el) return;
			arrastado = el;
			evento.dataTransfer.setData("application/x-gris-variavel", el.dataset.var);
			evento.dataTransfer.setData("text/plain", `{${el.dataset.var}}`);
			evento.dataTransfer.effectAllowed = "move";
		});
		editor.addEventListener("dragend", () => {
			arrastado = null;
		});
		editor.addEventListener("dragover", (evento) => {
			if (evento.dataTransfer.types.includes("application/x-gris-variavel")) {
				evento.preventDefault();
				evento.dataTransfer.dropEffect = arrastado ? "move" : "copy";
			}
		});
		editor.addEventListener("drop", (evento) => {
			const nome = evento.dataTransfer.getData("application/x-gris-variavel");
			if (!nome) return;
			evento.preventDefault();
			const intervalo = intervaloNoPonto(evento.clientX, evento.clientY);
			if (!intervalo || !editor.contains(intervalo.startContainer)) return;
			if (arrastado) arrastado.remove();
			arrastado = null;
			editor.focus();
			inserirNo(intervalo, nome);
		});

		/** Troca o texto inteiro (ex.: tirar a assinatura antiga) e avisa como uma edição. */
		function definir(texto) {
			textarea.value = texto;
			desenhar(texto);
			textarea.dispatchEvent(new Event("input", { bubbles: true }));
		}

		return { inserir, editor, definir };
	}

	/** Liga a paleta (`.asm-var--paleta`) aos editores: arrastar e clicar para inserir. */
	function ligarPaletaDeVariaveis(paleta, editores) {
		let ultimoEditor = editores[0];
		editores.forEach((ed) =>
			ed.editor.addEventListener("focus", () => {
				ultimoEditor = ed;
			})
		);
		paleta.addEventListener("dragstart", (evento) => {
			const el = evento.target.closest("[data-var]");
			if (!el) return;
			evento.dataTransfer.setData("application/x-gris-variavel", el.dataset.var);
			evento.dataTransfer.setData("text/plain", `{${el.dataset.var}}`);
			evento.dataTransfer.effectAllowed = "copy";
		});
		paleta.addEventListener("click", (evento) => {
			const el = evento.target.closest("[data-var]");
			if (el && ultimoEditor) ultimoEditor.inserir(el.dataset.var);
		});
	}

	// ───────────────────────── Salvamento automático ─────────────────────────

	function mesclar(destino, origem) {
		Object.keys(origem).forEach((chave) => {
			const valor = origem[chave];
			if (valor && typeof valor === "object" && !Array.isArray(valor)) {
				destino[chave] = mesclar(destino[chave] || {}, valor);
			} else {
				destino[chave] = valor;
			}
		});
		return destino;
	}

	/**
	 * Fila de salvamento automático de uma assembleia (CA-08.2, CA-08.3).
	 *
	 * `agendar(campos, indicador)` junta as mudanças e grava ~800 ms depois da última.
	 * Uma gravação de cada vez: o `modified` devolvido vira o da próxima, e se outra
	 * janela gravou no meio o servidor responde `conflito` e nada é sobrescrito.
	 * `opcoes.metodo` é o endpoint (`pagina.salvar_campos` ou `ata.salvar_campos`);
	 * `opcoes.aoSalvar(resposta)` recebe o retorno.
	 */
	const SECAO_EM_CONFLITO = {
		edital: "O edital foi alterado",
		ata_texto: "O texto da ata foi alterado",
	};

	function criarSalvamentoAutomatico(estado, opcoes) {
		let pendente = {};
		const indicadores = new Set();
		let timer = null;
		let gravando = false;
		let emAndamento = Promise.resolve();
		let conflito = false;

		function indicar(texto, classe) {
			indicadores.forEach((el) => {
				el.textContent = texto;
				el.dataset.estado = classe;
			});
		}

		function gravar() {
			timer = null;
			if (gravando || conflito || !Object.keys(pendente).length) return emAndamento;
			emAndamento = gravarPendente();
			return emAndamento;
		}

		async function gravarPendente() {
			const campos = pendente;
			pendente = {};
			gravando = true;
			let falhou = false;
			indicar("Salvando…", "salvando");
			try {
				const argumentos = {
					name: estado.name,
					campos: JSON.stringify(campos),
					modified: estado.modified,
				};
				// Com assinaturas, o conflito é só da seção gravada (edital ou texto da ata).
				if (estado.assinaturas)
					argumentos.assinaturas = JSON.stringify(estado.assinaturas);
				const resposta = await chamar(opcoes.metodo, argumentos);
				if (resposta && resposta.conflito) {
					conflito = true;
					const oque = SECAO_EM_CONFLITO[resposta.secao] || "A assembleia foi alterada";
					indicar("Alterada em outra janela — recarregue a página", "erro");
					toast("error", `${oque} em outra janela. Recarregue a página para continuar.`);
					return;
				}
				estado.modified = resposta.modified;
				if (resposta.assinaturas) estado.assinaturas = resposta.assinaturas;
				indicar(`Salvo às ${resposta.salvo_em}`, "salvo");
				if (opcoes.aoSalvar) opcoes.aoSalvar(resposta);
			} catch (erro) {
				// Devolve à fila para tentar de novo na próxima mudança ou no clique no
				// indicador. Sem nova tentativa sozinha: um texto inválido falharia sempre.
				falhou = true;
				pendente = mesclar(campos, pendente);
				indicar("Não foi possível salvar — tentar de novo", "erro");
				toast("error", erro.message);
			} finally {
				gravando = false;
				if (Object.keys(pendente).length && !conflito && !falhou) {
					timer = setTimeout(gravar, 800);
				}
			}
		}

		function agendar(campos, indicador) {
			if (conflito) return;
			mesclar(pendente, campos);
			if (indicador) indicadores.add(indicador);
			indicar("Alterações não salvas", "pendente");
			clearTimeout(timer);
			timer = setTimeout(gravar, 800);
		}

		// Sair com alteração pendente pede confirmação.
		window.addEventListener("beforeunload", (evento) => {
			if (Object.keys(pendente).length || gravando) {
				evento.preventDefault();
				evento.returnValue = "";
			}
		});

		// "tentar de novo": clicar no indicador de erro grava já.
		document.addEventListener("click", (evento) => {
			const el = evento.target.closest("[data-salvamento]");
			if (el && el.dataset.estado === "erro" && !conflito) {
				clearTimeout(timer);
				gravar();
			}
		});

		/** Grava o que estiver pendente e espera terminar, inclusive uma gravação já em
		 * andamento. Antes de publicar, gerar PDF ou pedir a ata à IA. */
		async function gravarAgora() {
			clearTimeout(timer);
			await emAndamento;
			if (Object.keys(pendente).length) await gravar();
			if (conflito) {
				throw new Error(
					"A assembleia foi alterada em outra janela. Recarregue a página para continuar."
				);
			}
			if (Object.keys(pendente).length) {
				throw new Error(
					"Há alterações que não foram salvas. Corrija o que falta e tente de novo."
				);
			}
		}

		return { agendar, gravarAgora, temPendencia: () => !!Object.keys(pendente).length };
	}

	// Botões "Cancelar" dos dialogs: `data-dialog-cancel="<id do dialog>"`.
	document.addEventListener("click", function (evento) {
		const cancelar = evento.target.closest("[data-dialog-cancel]");
		if (cancelar) document.getElementById(cancelar.dataset.dialogCancel)?.close();
	});

	window.grisAssembleias = {
		escapeHtml,
		icone,
		textoSimples,
		toast,
		chamar,
		baixarPdf,
		comProgresso,
		lerJson,
		dataBR,
		diaDaSemana,
		valorDoSelect,
		definirComponente,
		switchDe,
		calendariosPorCimaDoDialog,
		valorDaData,
		selectHtml,
		switchHtml,
		criarEditorDePauta,
		criarPautaCompacta,
		criarEditorDeVariaveis,
		ligarPaletaDeVariaveis,
		criarSalvamentoAutomatico,
	};
})();
