// Termo de abertura em partes — /projetos/cadastrar_novo_projeto[?projeto=<name>&parte=<parte>]
//
// Uma parte por vez, com a trilha ao lado. Cada parte grava sozinha
// (`termo.salvar_parte_do_termo`) logo depois que a pessoa para de digitar; o rascunho
// nasce quando título e coordenação existem. "Revisar e enviar" mostra o que falta,
// quem aprova, a revisão por IA e envia.
(function () {
	const API = "gris.api.gestao_de_projetos.termo.";
	const RAIZ = "gris.gestao_de_projetos.doctype.projeto.projeto.";
	const AVISO_APOS_RECARGA = "gris:projeto-aviso";
	const GERANDO_IA = "Gerando avaliação...";
	const ESPERA_DIGITANDO = 900;

	const raiz = document.getElementById("tmTermo");
	if (!raiz) return;
	const dados = JSON.parse(document.getElementById("tmDados").textContent || "{}");

	const estado = {
		projeto: dados.projeto || "",
		parte: dados.parte || "dados_gerais",
		ordem: dados.ordem || [],
		coord: dados.coordenacao && dados.coordenacao.docname ? dados.coordenacao : null,
		padrinho: null,
		equipe: [],
		extras: [],
		checklist: dados.checklist || [],
		aprovacao: dados.aprovacao || [],
		ajustesAbertos: dados.ajustes_abertos || 0,
	};
	const pessoasIniciais = dados.pessoas || {};
	if (pessoasIniciais.padrinho) estado.padrinho = pessoaDoServidor(pessoasIniciais.padrinho);
	estado.equipe = (pessoasIniciais.equipe || []).map(pessoaDoServidor);
	estado.extras = extrasDaAprovacao(estado.aprovacao);

	const $ = (sel, el) => (el || raiz).querySelector(sel);
	const $$ = (sel, el) => Array.from((el || raiz).querySelectorAll(sel));

	// ─── utilitários ────────────────────────────────────────────

	function toast(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 4500 } },
			})
		);
	}

	/** Escapa para texto e para atributo (aspas incluídas). */
	function esc(valor) {
		return String(valor == null ? "" : valor)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function textoSimples(html) {
		const doc = new DOMParser().parseFromString(String(html == null ? "" : html), "text/html");
		return (doc.body.textContent || "").trim();
	}

	function iniciais(nome) {
		const partes = String(nome || "")
			.split(/\s+/)
			.filter((p) => p.length > 2 || /^[A-ZÀ-Ý]/.test(p));
		if (!partes.length) return "?";
		return (
			partes[0][0] + (partes.length > 1 ? partes[partes.length - 1][0] : "")
		).toUpperCase();
	}

	function icone(nome) {
		return `<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="/assets/gris/design_system/icons/lucide/sprite.svg#${nome}"></use></svg>`;
	}

	// `frappe.call` no portal não chama `error`: com fetch, a mensagem do `frappe.throw`
	// chega até a tela.
	async function chamar(metodo, argumentos) {
		const resposta = await fetch(`/api/method/${metodo}`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Accept: "application/json",
				"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
			},
			credentials: "same-origin",
			body: JSON.stringify(argumentos || {}),
		});
		const corpo = await resposta.json().catch(() => ({}));
		if (!resposta.ok) {
			let mensagem = "Não foi possível concluir. Tente de novo.";
			try {
				const lista = JSON.parse(corpo._server_messages || "[]");
				const ultima = lista.length ? JSON.parse(lista[lista.length - 1]) : null;
				if (ultima && ultima.message) mensagem = textoSimples(ultima.message);
			} catch (e) {
				if (corpo.exception)
					mensagem = textoSimples(String(corpo.exception).split(":").slice(1).join(":"));
			}
			throw new Error(mensagem);
		}
		return corpo.message;
	}

	function pessoaDoServidor(p) {
		return {
			tipo_pessoa: p.tipo_pessoa || "Outro",
			docname: p.associado || p.responsavel || p.docname || "",
			nome: p.nome || "",
			email: p.email || "",
			telefone: p.telefone || "",
			funcao: p.funcao || "",
			participa_avaliacao: p.participa_avaliacao === 0 ? 0 : 1,
		};
	}

	function extrasDaAprovacao(etapas) {
		const extras = [];
		(etapas || []).forEach((etapa) =>
			(etapa.aprovadores || []).forEach((a) => {
				if (a.manual && a.docname)
					extras.push({ tipo_pessoa: a.tipo_pessoa, docname: a.docname, nome: a.nome });
			})
		);
		return extras;
	}

	const chaveDe = (p) => `${p.tipo_pessoa}:${p.docname || (p.nome || "").toLowerCase()}`;

	// Aviso guardado por outra página (ex.: "Editar termo" vindo da casa do projeto).
	const avisoGuardado = sessionStorage.getItem(AVISO_APOS_RECARGA);
	if (avisoGuardado) {
		sessionStorage.removeItem(AVISO_APOS_RECARGA);
		setTimeout(() => toast("success", avisoGuardado), 150);
	}

	// ─── estado de gravação ─────────────────────────────────────

	const salvo = document.getElementById("tmSalvo");
	const pendentes = new Set();
	let relogio = null;
	let fila = Promise.resolve();
	let emVoo = 0;
	let falhou = false;

	function mostrarSalvo(tipo, texto) {
		salvo.dataset.tipo = tipo;
		const icones = {
			salvando: "loader-circle",
			salvo: "cloud-check",
			erro: "cloud-alert",
			aviso: "info",
		};
		salvo.innerHTML = `${icone(icones[tipo] || "info")}<span>${esc(texto)}</span>`;
		if (tipo === "erro") {
			const botao = document.createElement("button");
			botao.type = "button";
			botao.className = "tm-link";
			botao.textContent = "Tentar de novo";
			botao.addEventListener("click", () => descarregar());
			salvo.appendChild(botao);
		}
	}

	function agendar(parte, atraso) {
		pendentes.add(parte);
		clearTimeout(relogio);
		relogio = setTimeout(descarregar, atraso == null ? ESPERA_DIGITANDO : atraso);
	}

	/** Grava já o que estiver pendente; devolve a promessa da fila. */
	function descarregar() {
		clearTimeout(relogio);
		relogio = null;
		// O rascunho nasce em "dados_gerais": ela vai na frente.
		const partes = Array.from(pendentes).sort((a, b) =>
			a === "dados_gerais" ? -1 : b === "dados_gerais" ? 1 : 0
		);
		pendentes.clear();
		partes.forEach((parte) => {
			fila = fila.then(() => gravar(parte));
		});
		return fila;
	}

	async function gravar(parte) {
		const corpo = coletar(parte);
		if (!corpo) return;
		emVoo += 1;
		mostrarSalvo("salvando", "Salvando…");
		try {
			const r = await chamar(API + "salvar_parte_do_termo", {
				parte,
				dados: JSON.stringify(corpo),
				projeto_name: estado.projeto || null,
			});
			falhou = false;
			aplicarResposta(r, parte);
			const hora = new Date().toLocaleTimeString("pt-BR", {
				hour: "2-digit",
				minute: "2-digit",
			});
			if (!pendentes.size) mostrarSalvo("salvo", `Salvo às ${hora}`);
		} catch (erro) {
			falhou = true;
			pendentes.add(parte);
			mostrarSalvo("erro", `Não salvou: ${erro.message}`);
		} finally {
			emVoo -= 1;
		}
	}

	window.addEventListener("beforeunload", (e) => {
		if (pendentes.size || emVoo || falhou) {
			descarregar();
			e.preventDefault();
			e.returnValue = "";
		}
	});

	// ─── coleta de cada parte ───────────────────────────────────

	function secao(parte) {
		return raiz.querySelector(`.tm-parte[data-parte="${parte}"]`);
	}

	function camposSimples(parte, campos) {
		const saida = {};
		$$("[data-campo]", secao(parte)).forEach((el) => {
			if (!campos || campos.includes(el.dataset.campo)) saida[el.dataset.campo] = el.value;
		});
		return saida;
	}

	function periodoDe(el) {
		if (!el) return { start: "", end: "" };
		return {
			start: (el.querySelector("[data-datepicker-value-start]") || {}).value || "",
			end: (el.querySelector("[data-datepicker-value-end]") || {}).value || "",
		};
	}

	function linhasDa(lista) {
		return $$(":scope > [data-linha]", lista)
			.map((li) => {
				const linha = {};
				$$("[data-col]", li).forEach((el) => (linha[el.dataset.col] = el.value.trim()));
				const periodo = li.querySelector("[data-periodo]");
				if (periodo) {
					const p = periodoDe(periodo);
					linha.data_inicio = p.start;
					linha.data_termino = p.end;
				}
				return linha;
			})
			.filter((linha) => Object.values(linha).some(Boolean));
	}

	function coletar(parte) {
		if (parte === "dados_gerais") {
			const titulo = $("#tmTitulo").value.trim();
			if (!titulo || !estado.coord) {
				mostrarSalvo(
					"aviso",
					estado.projeto
						? "O título e a coordenação não podem ficar vazios."
						: "Escreva o título e escolha a coordenação para guardar o rascunho."
				);
				return null;
			}
			const periodo = periodoDe(document.getElementById("tmPeriodo"));
			return {
				nome_do_projeto: titulo,
				coordenador: estado.coord.docname,
				data_de_inicio: periodo.start,
				data_de_termino: periodo.end,
			};
		}
		if (!estado.projeto) return null;
		if (parte === "pessoas") {
			return {
				padrinho: estado.padrinho
					? {
							tipo_pessoa: estado.padrinho.tipo_pessoa,
							docname: estado.padrinho.docname,
					  }
					: null,
				equipe: estado.equipe,
				aprovadores_extras: estado.extras.map((e) => ({
					tipo_pessoa: e.tipo_pessoa,
					docname: e.docname,
				})),
			};
		}
		if (parte === "sobre") return camposSimples("sobre");
		if (parte === "impacto") {
			return {
				...camposSimples("impacto"),
				ods: $$("[data-ods]:checked").map((el) => el.value),
			};
		}
		if (parte === "revisao") {
			return { observacoes_e_comentarios: document.getElementById("tmObs").value };
		}
		const lista = raiz.querySelector(`[data-lista="${parte}"]`);
		return lista ? { linhas: linhasDa(lista) } : null;
	}

	// ─── resposta do servidor ───────────────────────────────────

	function aplicarResposta(r, parte) {
		if (!r) return;
		if (!estado.projeto && r.name) nasceuRascunho(r.name);
		estado.checklist = r.checklist || estado.checklist;
		estado.aprovacao = r.aprovacao || estado.aprovacao;
		if (parte === "pessoas" || parte === "dados_gerais") {
			estado.extras = extrasDaAprovacao(estado.aprovacao);
			const p = r.pessoas || {};
			estado.padrinho = p.padrinho ? pessoaDoServidor(p.padrinho) : null;
			if (p.coordenacao) {
				estado.coord = {
					docname: p.coordenacao.associado || estado.coord.docname,
					nome: p.coordenacao.nome || estado.coord.nome,
				};
			}
			// Não redesenhar a equipe enquanto alguém digita a função de uma pessoa.
			const digitando =
				document.activeElement && document.activeElement.closest("#tmEquipe");
			if (!digitando && Array.isArray(p.equipe))
				estado.equipe = p.equipe.map(pessoaDoServidor);
			renderPessoas(!digitando);
		}
		renderAprovacao();
		renderChecklist();
	}

	function nasceuRascunho(name) {
		estado.projeto = name;
		const url = new URL(window.location.href);
		url.searchParams.set("projeto", name);
		url.searchParams.set("parte", estado.parte);
		history.replaceState(null, "", url);
		$$("#tmTrilhaLista a[data-ir]").forEach((a) => {
			a.removeAttribute("aria-disabled");
			a.href = `?projeto=${encodeURIComponent(name)}&parte=${a.dataset.ir}`;
		});
		const ver = document.getElementById("tmVerProjeto");
		ver.href = `/projetos/projeto?projeto=${encodeURIComponent(name)}`;
		ver.hidden = false;
		$(".tm-topo .tm-mut").textContent =
			"O rascunho está guardado. Siga pelas partes na ordem que preferir.";
		atualizarNav();
		toast("success", "Rascunho criado. As outras partes estão abertas.");
	}

	// ─── trilha e navegação ─────────────────────────────────────

	const trilhaBotao = document.getElementById("tmTrilhaBotao");
	const trilhaLista = document.getElementById("tmTrilhaLista");

	function rotuloDa(parte) {
		const a = raiz.querySelector(`#tmTrilhaLista a[data-ir="${parte}"] .tm-trilha__txt`);
		return a ? a.textContent.trim() : "";
	}

	function irPara(parte, opcoes) {
		if (!estado.ordem.includes(parte)) return;
		if (!estado.projeto && parte !== "dados_gerais") {
			mostrarSalvo("aviso", "Escreva o título e escolha a coordenação primeiro.");
			return;
		}
		if (pendentes.size) descarregar();
		estado.parte = parte;
		$$(".tm-parte").forEach((s) => (s.hidden = s.dataset.parte !== parte));
		$$("#tmTrilhaLista a[data-ir]").forEach((a) => {
			if (a.dataset.ir === parte) a.setAttribute("aria-current", "step");
			else a.removeAttribute("aria-current");
		});
		const url = new URL(window.location.href);
		if (estado.projeto) url.searchParams.set("parte", parte);
		history.replaceState(null, "", url);
		trilhaBotao.setAttribute("aria-expanded", "false");
		trilhaLista.classList.remove("tm-aberta");
		atualizarNav();
		if (parte === "cronograma") renderGantt();
		if (parte === "revisar") {
			renderChecklist();
			renderAprovacao();
		}
		if (opcoes && opcoes.rolar) {
			const topo = raiz.getBoundingClientRect().top + window.scrollY - 16;
			if (window.scrollY > topo) window.scrollTo({ top: topo, behavior: "smooth" });
		}
	}

	function atualizarNav() {
		const i = estado.ordem.indexOf(estado.parte);
		const anterior = estado.ordem[i - 1];
		const proxima = estado.ordem[i + 1];
		const voltar = document.getElementById("tmVoltar");
		const proximo = document.getElementById("tmProximo");
		const enviar = document.getElementById("tmEnviar");
		voltar.hidden = !anterior;
		if (anterior) voltar.querySelector("span").textContent = rotuloDa(anterior);
		proximo.hidden = !proxima;
		if (proxima) {
			proximo.querySelector("span").textContent =
				proxima === "revisar" ? "Revisar e enviar" : rotuloDa(proxima);
			proximo.disabled = !estado.projeto;
			proximo.className = proxima === "revisar" ? "btn-outline" : "btn-primary";
		}
		enviar.hidden = estado.parte !== "revisar";

		const falta = estado.checklist.filter((c) => !c.ok).length;
		const pronto = estado.projeto && !falta && !estado.ajustesAbertos;
		enviar.disabled = !pronto;
		let dica = "";
		if (!estado.projeto) dica = "Título e coordenação abrem as outras partes.";
		else if (estado.parte === "revisar")
			dica = pronto
				? "Tudo pronto para enviar."
				: [
						falta ? `${falta === 1 ? "Falta 1 parte" : `Faltam ${falta} partes`}` : "",
						estado.ajustesAbertos
							? `${
									estado.ajustesAbertos === 1
										? "1 ajuste aberto"
										: `${estado.ajustesAbertos} ajustes abertos`
							  }`
							: "",
				  ]
						.filter(Boolean)
						.join(" · ");
		else {
			const n = estado.ordem.filter((p) => p !== "ajustes" && p !== "revisar");
			const pos = n.indexOf(estado.parte);
			if (pos >= 0) dica = `Parte ${pos + 1} de ${n.length}`;
		}
		document.getElementById("tmNavDica").textContent = dica;

		// Rótulo do botão da trilha no celular.
		const partes = estado.ordem.filter((p) => p !== "ajustes" && p !== "revisar");
		const pos = partes.indexOf(estado.parte);
		document.getElementById("tmTrilhaRotulo").textContent =
			pos >= 0
				? `Parte ${pos + 1} de ${partes.length} · ${rotuloDa(estado.parte)}`
				: rotuloDa(estado.parte);
	}

	raiz.addEventListener("click", (e) => {
		const ir = e.target.closest("[data-ir]");
		if (ir) {
			e.preventDefault();
			if (ir.getAttribute("aria-disabled") === "true") {
				mostrarSalvo("aviso", "Escreva o título e escolha a coordenação primeiro.");
				return;
			}
			irPara(ir.dataset.ir, { rolar: true });
		}
	});

	trilhaBotao.addEventListener("click", () => {
		const aberta = trilhaBotao.getAttribute("aria-expanded") === "true";
		trilhaBotao.setAttribute("aria-expanded", aberta ? "false" : "true");
		trilhaLista.classList.toggle("tm-aberta", !aberta);
	});

	document.getElementById("tmVoltar").addEventListener("click", () => {
		const i = estado.ordem.indexOf(estado.parte);
		if (i > 0) irPara(estado.ordem[i - 1], { rolar: true });
	});
	document.getElementById("tmProximo").addEventListener("click", () => {
		const i = estado.ordem.indexOf(estado.parte);
		if (i < estado.ordem.length - 1) irPara(estado.ordem[i + 1], { rolar: true });
	});

	// ─── checklist (trilha + revisar) ───────────────────────────

	function renderChecklist() {
		const porSecao = {};
		estado.checklist.forEach((c) => (porSecao[c.secao] = c));
		$$("#tmTrilhaLista a[data-ir]").forEach((a) => {
			const item = porSecao[a.dataset.ir];
			if (!item) return;
			a.dataset.estado = item.ok ? "ok" : "falta";
			const falta = a.querySelector("[data-falta]");
			if (falta) falta.textContent = item.ok ? "" : "falta";
		});
		$$("#tmTrilhaBotao [data-pt]").forEach((pt) => {
			const item = porSecao[pt.dataset.pt];
			pt.className = item && item.ok ? "tm-pt-ok" : "";
		});

		const lista = document.getElementById("tmChecklist");
		if (lista) {
			const linhas = estado.checklist.map((c) => {
				const detalhe = c.ok
					? ""
					: `<small>${esc((c.faltando || []).join(" · "))}</small>`;
				return `<li class="${c.ok ? "tm-ok" : "tm-falta"}">
					<span class="tm-mk" aria-hidden="true">${c.ok ? icone("check") : ""}</span>
					<span class="tm-ck-tx"><b>${esc(c.rotulo)}</b>${detalhe}</span>
					${c.ok ? "" : `<button type="button" class="tm-link" data-ir="${esc(c.secao)}">Completar</button>`}
				</li>`;
			});
			if (estado.ajustesAbertos) {
				linhas.unshift(`<li class="tm-falta">
					<span class="tm-mk" aria-hidden="true"></span>
					<span class="tm-ck-tx"><b>Ajustes pedidos</b><small>${
						estado.ajustesAbertos === 1
							? "1 pedido ainda aberto"
							: `${estado.ajustesAbertos} pedidos ainda abertos`
					}</small></span>
					<button type="button" class="tm-link" data-ir="ajustes">Ver</button>
				</li>`);
			}
			lista.innerHTML = linhas.join("");
		}
		atualizarNav();
	}

	// ─── aprovação ──────────────────────────────────────────────

	function htmlAprovacao(editavel) {
		if (!estado.aprovacao.length) {
			return `<li class="tm-aprov-vazio">${
				estado.projeto
					? "Escolha o padrinho ou orientador para montar a aprovação."
					: "A aprovação aparece quando o rascunho existir."
			}</li>`;
		}
		return estado.aprovacao
			.map(
				(etapa, i) => `<li>
				<span class="tm-n" aria-hidden="true">${i + 1}</span>
				<div class="tm-aprov-etapa">
					<b>${esc(etapa.rotulo)}</b>
					<ul>${(etapa.aprovadores || [])
						.map(
							(a) => `<li>
							<span>${esc(a.nome)}${a.regra && !a.manual ? ` <small>${esc(a.regra)}</small>` : ""}</span>
							${
								editavel && a.manual
									? `<button type="button" class="btn-sm-icon-ghost tm-x" data-remover-extra="${esc(
											`${a.tipo_pessoa}:${a.docname}`
									  )}" aria-label="Tirar ${esc(a.nome)} da aprovação">${icone(
											"x"
									  )}</button>`
									: ""
							}
						</li>`
						)
						.join("")}</ul>
				</div>
			</li>`
			)
			.join("");
	}

	function renderAprovacao() {
		const editavel = document.getElementById("tmAprovacao");
		if (editavel) editavel.innerHTML = htmlAprovacao(true);
		const leitura = document.getElementById("tmAprovRevisar");
		if (leitura) leitura.innerHTML = htmlAprovacao(false);
	}

	raiz.addEventListener("click", (e) => {
		const botao = e.target.closest("[data-remover-extra]");
		if (!botao) return;
		const chave = botao.dataset.removerExtra;
		estado.extras = estado.extras.filter((x) => `${x.tipo_pessoa}:${x.docname}` !== chave);
		agendar("pessoas", 0);
	});

	// ─── pessoas ────────────────────────────────────────────────

	function renderPessoas(redesenharEquipe) {
		// Coordenação (parte 1 e resumo na parte 2)
		const escolhida = document.getElementById("tmCoordEscolhida");
		const buscaCoord = document.getElementById("tmCoordBusca");
		if (estado.coord) {
			escolhida.querySelector("[data-nome]").textContent = estado.coord.nome;
			escolhida.querySelector(".tm-ini").textContent = iniciais(estado.coord.nome);
		}
		const resumo = document.getElementById("tmCoordResumo");
		resumo.innerHTML = estado.coord
			? `<span class="tm-ini" aria-hidden="true">${esc(iniciais(estado.coord.nome))}</span>
				<span class="tm-pessoa__tx"><b>${esc(
					estado.coord.nome
				)}</b><small>Escolhida nos dados gerais</small></span>
				<button type="button" class="btn-sm-ghost" data-ir="dados_gerais">Trocar</button>`
			: `<span class="tm-mut">Escolha a coordenação nos dados gerais.</span>`;

		// Padrinho
		const pad = document.getElementById("tmPadEscolhido");
		const padBusca = document.getElementById("tmPadBusca");
		if (estado.padrinho) {
			pad.querySelector("[data-nome]").textContent = estado.padrinho.nome;
			pad.querySelector("[data-ini]").textContent = iniciais(estado.padrinho.nome);
			pad.hidden = false;
			padBusca.hidden = true;
		} else {
			pad.hidden = true;
			padBusca.hidden = false;
		}
		if (redesenharEquipe !== false) renderEquipe();
		void buscaCoord;
	}

	function renderEquipe() {
		const lista = document.getElementById("tmEquipe");
		document.getElementById("tmEquipeConta").textContent = estado.equipe.length
			? `(${estado.equipe.length})`
			: "";
		if (!estado.equipe.length) {
			lista.innerHTML = `<li class="tm-equipe-vazia">Ninguém na equipe ainda. Busque pelo nome abaixo.</li>`;
			return;
		}
		lista.innerHTML = estado.equipe
			.map((p, i) => {
				const contato =
					p.tipo_pessoa === "Outro"
						? [p.email, p.telefone].filter(Boolean).join(" · ") ||
						  "Sem cadastro no Gris"
						: p.tipo_pessoa === "Responsavel"
						? "Responsável"
						: "Associado";
				return `<li class="tm-membro" data-i="${i}">
					<span class="tm-ini" aria-hidden="true">${esc(iniciais(p.nome))}</span>
					<div class="tm-membro__tx">
						<b>${esc(p.nome)}</b>
						<small>${esc(contato)}</small>
					</div>
					<div class="tm-membro__campos">
						<label class="tm-sr" for="tmFuncao${i}">Função de ${esc(p.nome)}</label>
						<input class="input" type="text" id="tmFuncao${i}" data-funcao="${i}" placeholder="Função no projeto…" autocomplete="off" value="${esc(
					p.funcao
				)}">
						<label class="tm-avalia" title="Recebe o convite de avaliação no fim do projeto">
							<input type="checkbox" role="switch" class="input" data-avalia="${i}" ${
					p.participa_avaliacao ? "checked" : ""
				}>
							<span>Avalia</span>
						</label>
					</div>
					<button type="button" class="btn-sm-icon-ghost tm-x" data-remover-membro="${i}" aria-label="Tirar ${esc(
					p.nome
				)} da equipe">${icone("x")}</button>
				</li>`;
			})
			.join("");
	}

	const equipeEl = document.getElementById("tmEquipe");
	equipeEl.addEventListener("input", (e) => {
		const el = e.target.closest("[data-funcao]");
		if (!el) return;
		estado.equipe[Number(el.dataset.funcao)].funcao = el.value;
		agendar("pessoas");
	});
	equipeEl.addEventListener("change", (e) => {
		const el = e.target.closest("[data-avalia]");
		if (!el) return;
		estado.equipe[Number(el.dataset.avalia)].participa_avaliacao = el.checked ? 1 : 0;
		agendar("pessoas", 0);
	});
	equipeEl.addEventListener("click", (e) => {
		const el = e.target.closest("[data-remover-membro]");
		if (!el) return;
		estado.equipe.splice(Number(el.dataset.removerMembro), 1);
		renderEquipe();
		agendar("pessoas", 0);
	});

	raiz.addEventListener("click", (e) => {
		const trocar = e.target.closest("[data-trocar]");
		if (!trocar) return;
		const qual = trocar.dataset.trocar;
		if (qual === "coordenacao") {
			document.getElementById("tmCoordEscolhida").hidden = true;
			document.getElementById("tmCoordBusca").hidden = false;
			document.getElementById("busca-coordenacao").focus();
		} else if (qual === "padrinho") {
			document.getElementById("tmPadEscolhido").hidden = true;
			document.getElementById("tmPadBusca").hidden = false;
			document.getElementById("busca-padrinho").focus();
		}
	});

	document.getElementById("tmMaisAprovador").addEventListener("click", (e) => {
		document.getElementById("tmExtraBusca").hidden = false;
		e.currentTarget.hidden = true;
		document.getElementById("busca-aprovador").focus();
	});

	function escolher(tipo, pessoa) {
		if (tipo === "coordenacao") {
			estado.coord = { docname: pessoa.docname, nome: pessoa.nome };
			document.getElementById("tmCoordEscolhida").hidden = false;
			document.getElementById("tmCoordBusca").hidden = true;
			renderPessoas(false);
			agendar("dados_gerais", 0);
		} else if (tipo === "padrinho") {
			estado.padrinho = { ...pessoa };
			renderPessoas(false);
			agendar("pessoas", 0);
		} else if (tipo === "aprovador") {
			if (!estado.extras.some((x) => chaveDe(x) === chaveDe(pessoa)))
				estado.extras.push({
					tipo_pessoa: pessoa.tipo_pessoa,
					docname: pessoa.docname,
					nome: pessoa.nome,
				});
			document.getElementById("tmExtraBusca").hidden = true;
			document.getElementById("tmMaisAprovador").hidden = false;
			agendar("pessoas", 0);
		} else if (tipo === "equipe") {
			if (estado.equipe.some((x) => chaveDe(x) === chaveDe(pessoa))) {
				toast("info", `${pessoa.nome} já está na equipe.`);
				return;
			}
			estado.equipe.push({
				tipo_pessoa: pessoa.tipo_pessoa,
				docname: pessoa.docname || "",
				nome: pessoa.nome,
				email: pessoa.email || "",
				telefone: pessoa.telefone || "",
				funcao: "",
				participa_avaliacao: 1,
			});
			renderEquipe();
			agendar("pessoas", 0);
			const ultimo = equipeEl.querySelector(`[data-funcao="${estado.equipe.length - 1}"]`);
			if (ultimo) ultimo.focus();
		}
	}

	// Pessoa sem cadastro no Gris
	const semCadastro = document.getElementById("tmSemCadastro");
	function abrirSemCadastro(nome) {
		semCadastro.hidden = false;
		document.getElementById("tmOutroNome").value = nome || "";
		document.getElementById("tmOutroEmail").value = "";
		document.getElementById("tmOutroTel").value = "";
		(nome
			? document.getElementById("tmOutroEmail")
			: document.getElementById("tmOutroNome")
		).focus();
	}
	semCadastro.addEventListener("click", (e) => {
		if (e.target.closest("[data-cancelar-outro]")) {
			semCadastro.hidden = true;
			return;
		}
		if (!e.target.closest("[data-adicionar-outro]")) return;
		const nome = document.getElementById("tmOutroNome").value.trim();
		const email = document.getElementById("tmOutroEmail").value.trim();
		const telefone = document.getElementById("tmOutroTel").value.trim();
		if (!nome) {
			document.getElementById("tmOutroNome").focus();
			toast("error", "Escreva o nome da pessoa.");
			return;
		}
		if (!email && !telefone) {
			document.getElementById("tmOutroEmail").focus();
			toast("error", "Informe e-mail ou telefone para o contato.");
			return;
		}
		semCadastro.hidden = true;
		escolher("equipe", { tipo_pessoa: "Outro", docname: "", nome, email, telefone });
	});

	// ─── busca única de pessoas (combobox) ──────────────────────

	$$("[data-busca]").forEach(montarBusca);

	function montarBusca(caixa) {
		const tipo = caixa.dataset.busca;
		const campo = caixa.querySelector("input");
		const lista = caixa.querySelector("[role=listbox]");
		const incluirResponsaveis = caixa.dataset.responsaveis === "1";
		const permiteSemCadastro = caixa.dataset.semCadastro === "1";
		let opcoes = [];
		let ativa = -1;
		let relogioBusca = null;
		let pedido = 0;

		function fechar() {
			lista.hidden = true;
			campo.setAttribute("aria-expanded", "false");
			campo.removeAttribute("aria-activedescendant");
			ativa = -1;
		}

		function marcar(i) {
			ativa = i;
			$$("[role=option]", lista).forEach((op, j) =>
				op.setAttribute("aria-selected", j === i ? "true" : "false")
			);
			const op = lista.querySelector(`[data-i="${i}"]`);
			if (op) {
				campo.setAttribute("aria-activedescendant", op.id);
				op.scrollIntoView({ block: "nearest" });
			}
		}

		function desenhar(resultado, texto) {
			opcoes = [];
			let html = "";
			const grupo = (titulo, itens) => {
				if (!itens.length) return;
				html += `<div class="tm-busca__grupo" role="presentation">${titulo}</div>`;
				itens.forEach((p) => {
					const i = opcoes.push(p) - 1;
					html += `<div class="tm-busca__op" role="option" id="busca-${tipo}-op${i}" data-i="${i}" aria-selected="false">
						<span class="tm-ini tm-ini--p" aria-hidden="true">${esc(iniciais(p.nome))}</span>
						<span><b>${esc(p.nome)}</b>${p.detalhe ? `<small>${esc(p.detalhe)}</small>` : ""}</span>
					</div>`;
				});
			};
			grupo("Associados", resultado.associados || []);
			grupo("Responsáveis", resultado.responsaveis || []);
			if (!opcoes.length)
				html += `<div class="tm-busca__nada" role="presentation">Ninguém com esse nome no Gris.</div>`;
			if (permiteSemCadastro) {
				const i = opcoes.push({ semCadastro: true, nome: texto }) - 1;
				html += `<div class="tm-busca__op tm-busca__op--outro" role="option" id="busca-${tipo}-op${i}" data-i="${i}" aria-selected="false">
					${icone("user-plus")}<span>Adicionar <b>${esc(texto)}</b> sem cadastro</span>
				</div>`;
			}
			lista.innerHTML = html;
			lista.hidden = false;
			campo.setAttribute("aria-expanded", "true");
			marcar(opcoes.length && !opcoes[0].semCadastro ? 0 : -1);
		}

		async function buscar() {
			const texto = campo.value.trim();
			if (texto.length < 2) {
				fechar();
				return;
			}
			const meu = ++pedido;
			try {
				const r = await chamar(API + "buscar_pessoas", {
					texto,
					incluir_responsaveis: incluirResponsaveis ? 1 : 0,
				});
				if (meu === pedido && campo.value.trim() === texto) desenhar(r || {}, texto);
			} catch (erro) {
				toast("error", erro.message);
			}
		}

		function confirmar(i) {
			const p = opcoes[i];
			if (!p) return;
			campo.value = "";
			fechar();
			if (p.semCadastro) abrirSemCadastro(p.nome);
			else escolher(tipo, p);
		}

		campo.addEventListener("input", () => {
			clearTimeout(relogioBusca);
			relogioBusca = setTimeout(buscar, 220);
		});
		campo.addEventListener("keydown", (e) => {
			if (e.key === "ArrowDown" && opcoes.length) {
				e.preventDefault();
				if (lista.hidden) lista.hidden = false;
				marcar((ativa + 1) % opcoes.length);
			} else if (e.key === "ArrowUp" && opcoes.length) {
				e.preventDefault();
				marcar(ativa <= 0 ? opcoes.length - 1 : ativa - 1);
			} else if (e.key === "Enter") {
				e.preventDefault();
				if (!lista.hidden && ativa >= 0) confirmar(ativa);
			} else if (e.key === "Escape" && !lista.hidden) {
				e.preventDefault();
				fechar();
			}
		});
		campo.addEventListener("blur", () => setTimeout(fechar, 120));
		// mousedown para não perder o foco antes do clique.
		lista.addEventListener("mousedown", (e) => {
			const op = e.target.closest("[role=option]");
			if (!op) return;
			e.preventDefault();
			confirmar(Number(op.dataset.i));
		});
	}

	// ─── listas (objetivos, etapas, recursos, riscos) ───────────

	const TEMPLATES = {
		objetivos: "tplObjetivos",
		cronograma: "tplCronograma",
		recursos: "tplRecursos",
		riscos: "tplRiscos",
	};
	let serial = 0;

	function adicionarLinha(parte, foco) {
		const lista = raiz.querySelector(`[data-lista="${parte}"]`);
		const tpl = document.getElementById(TEMPLATES[parte]);
		if (!lista || !tpl) return;
		serial += 1;
		const html = tpl.innerHTML.replace(/__ID__/g, `etapaNova${Date.now()}${serial}`);
		const caixa = document.createElement("template");
		caixa.innerHTML = html.trim();
		const li = caixa.content.firstElementChild;
		lista.appendChild(li);
		document.dispatchEvent(new CustomEvent("gris:design-system:init"));
		atualizarVaziosDasListas();
		if (foco !== false) {
			const primeiro = li.querySelector("input, textarea");
			if (primeiro) primeiro.focus();
		}
	}

	function atualizarVaziosDasListas() {
		$$("[data-lista]").forEach((lista) => {
			lista.classList.toggle("tm-lista--vazia", !lista.querySelector("[data-linha]"));
		});
	}

	raiz.addEventListener("click", (e) => {
		const adicionar = e.target.closest("[data-adicionar]");
		if (adicionar) {
			adicionarLinha(adicionar.dataset.adicionar);
			return;
		}
		const remover = e.target.closest("[data-remover-linha]");
		if (remover) {
			const li = remover.closest("[data-linha]");
			const parte = li.closest("[data-lista]").dataset.lista;
			li.remove();
			atualizarVaziosDasListas();
			if (parte === "cronograma") renderGantt();
			agendar(parte, 0);
		}
	});

	// Lista vazia começa com uma linha pronta para escrever.
	Object.keys(TEMPLATES).forEach((parte) => {
		const lista = raiz.querySelector(`[data-lista="${parte}"]`);
		if (lista && !lista.querySelector("[data-linha]")) adicionarLinha(parte, false);
	});

	// ─── gravação ao digitar ────────────────────────────────────

	function parteDoEvento(alvo) {
		if (
			alvo.closest("[data-busca]") ||
			alvo.closest("#tmSemCadastro") ||
			alvo.closest("#tmEquipe")
		)
			return null;
		if (alvo.dataset && alvo.dataset.parteCampo) return alvo.dataset.parteCampo;
		const s = alvo.closest(".tm-parte");
		if (!s) return null;
		const parte = s.dataset.parte;
		return ["ajustes", "pessoas", "revisar"].includes(parte) ? null : parte;
	}

	raiz.addEventListener("input", (e) => {
		const parte = parteDoEvento(e.target);
		if (!parte) return;
		agendar(parte);
	});
	raiz.addEventListener("change", (e) => {
		const parte = parteDoEvento(e.target);
		if (!parte) return;
		// O datepicker avisa por "change" nos campos escondidos: grava logo.
		agendar(
			parte,
			e.target.type === "hidden" || e.target.type === "checkbox" ? 300 : undefined
		);
	});
	raiz.addEventListener("datepicker:change", (e) => {
		if (e.target.closest('[data-parte="cronograma"]')) renderGantt();
	});
	// Sair do campo grava sem esperar.
	raiz.addEventListener("focusout", (e) => {
		if (parteDoEvento(e.target) && pendentes.size) descarregar();
	});

	// ─── cronograma: gantt ao vivo ──────────────────────────────

	const MESES = [
		"jan",
		"fev",
		"mar",
		"abr",
		"mai",
		"jun",
		"jul",
		"ago",
		"set",
		"out",
		"nov",
		"dez",
	];

	function data(iso) {
		if (!iso) return null;
		const [a, m, d] = iso.split("-").map(Number);
		return new Date(a, m - 1, d);
	}
	const fmt = (d) =>
		`${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`;

	function renderGantt() {
		const alvo = document.getElementById("tmGantt");
		if (!alvo) return;
		const linhas = linhasDa(raiz.querySelector('[data-lista="cronograma"]'))
			.map((l) => ({
				tarefa: l.tarefa || "Etapa sem nome",
				ini: data(l.data_inicio),
				fim: data(l.data_termino),
			}))
			.filter((l) => l.ini && l.fim)
			.sort((a, b) => a.ini - b.ini);
		if (!linhas.length) {
			alvo.innerHTML = `<p class="tm-dica">As etapas com período aparecem aqui numa linha do tempo.</p>`;
			return;
		}
		const periodo = periodoDe(document.getElementById("tmPeriodo"));
		const pIni = data(periodo.start);
		const pFim = data(periodo.end);
		let inicio = new Date(Math.min(...linhas.map((l) => l.ini), pIni || Infinity));
		let fim = new Date(Math.max(...linhas.map((l) => l.fim), pFim || -Infinity));
		inicio = new Date(inicio.getFullYear(), inicio.getMonth(), 1);
		fim = new Date(fim.getFullYear(), fim.getMonth() + 1, 0);
		const total = fim - inicio + 86400000;
		const meses = [];
		for (
			let d = new Date(inicio);
			d <= fim;
			d = new Date(d.getFullYear(), d.getMonth() + 1, 1)
		)
			meses.push(MESES[d.getMonth()]);
		const pos = (d) => ((d - inicio) / total) * 100;
		const fora = linhas.filter((l) => (pIni && l.ini < pIni) || (pFim && l.fim > pFim));
		alvo.innerHTML = `
			<div class="tm-gantt__grade" style="--m:${
				meses.length
			}" role="table" aria-label="Linha do tempo das etapas">
				<div class="tm-gantt__cab" role="row"><span role="columnheader" class="tm-sr">Etapa</span><div class="tm-gantt__meses" role="columnheader">${meses
					.map((m) => `<span>${m}</span>`)
					.join("")}</div></div>
				${linhas
					.map(
						(l) => `<div class="tm-gantt__linha" role="row">
					<span class="tm-gantt__rot" role="cell">${esc(l.tarefa)}<small>${fmt(l.ini)} – ${fmt(
							l.fim
						)}</small></span>
					<div class="tm-gantt__trilho" role="cell"><span class="tm-gantt__barra ${
						fora.includes(l) ? "tm-fora" : ""
					}" style="left:${pos(l.ini)}%;width:${Math.max(
							pos(new Date(l.fim.getTime() + 86400000)) - pos(l.ini),
							1
						)}%"></span></div>
				</div>`
					)
					.join("")}
			</div>
			${
				fora.length
					? `<p class="tm-aviso">${icone("triangle-alert")}${
							fora.length === 1 ? "1 etapa sai" : `${fora.length} etapas saem`
					  } do período do projeto (${pIni ? fmt(pIni) : "…"} – ${
							pFim ? fmt(pFim) : "…"
					  }).</p>`
					: ""
			}`;
	}

	// ─── ajustes pedidos ────────────────────────────────────────

	raiz.addEventListener("click", async (e) => {
		const botao = e.target.closest("[data-resolver]");
		if (!botao) return;
		botao.disabled = true;
		try {
			await chamar(RAIZ + "resolver_comentario_revisao", {
				projeto_name: estado.projeto,
				comentario_name: botao.dataset.resolver,
			});
			const li = botao.closest("li");
			li.classList.add("tm-ok");
			botao.outerHTML = `<span class="tm-resolvido">${icone("check")}Resolvido</span>`;
			estado.ajustesAbertos = Math.max(0, estado.ajustesAbertos - 1);
			const marca = raiz.querySelector('#tmTrilhaLista a[data-ir="ajustes"] .tm-marca');
			if (marca) marca.textContent = estado.ajustesAbertos || "";
			const link = raiz.querySelector('#tmTrilhaLista a[data-ir="ajustes"]');
			if (link && !estado.ajustesAbertos) link.dataset.estado = "ok";
			renderChecklist();
			toast(
				"success",
				estado.ajustesAbertos
					? "Ajuste marcado como resolvido."
					: "Todos os ajustes resolvidos."
			);
		} catch (erro) {
			botao.disabled = false;
			toast("error", erro.message);
		}
	});

	// ─── revisão por IA ─────────────────────────────────────────

	const ia = document.getElementById("tmIA");
	const pedirIA = document.getElementById("tmPedirIA");

	function iaGerando() {
		ia.innerHTML = `<p class="tm-dica tm-ia-lendo">${icone(
			"loader-circle"
		)}Lendo o termo… leva cerca de um minuto.</p>`;
		pedirIA.hidden = true;
	}

	async function acompanharIA(tentativas) {
		if (tentativas <= 0) {
			ia.innerHTML = `<p class="tm-dica">A revisão está demorando. Volte aqui em alguns minutos.</p>`;
			pedirIA.hidden = false;
			return;
		}
		try {
			const r = await chamar(RAIZ + "consultar_avaliacao_tap", {
				projeto_name: estado.projeto,
			});
			if (r && r.pending) {
				setTimeout(() => acompanharIA(tentativas - 1), 5000);
				return;
			}
			const texto = (r && r.avaliacao_tap) || "";
			ia.innerHTML = texto
				? `<div class="tm-ia-tx">${esc(texto)}</div>`
				: `<p class="tm-dica">A revisão não voltou. Tente pedir de novo.</p>`;
			pedirIA.hidden = false;
			pedirIA.lastChild.textContent = "Pedir de novo";
		} catch (erro) {
			ia.innerHTML = `<p class="tm-dica">${esc(erro.message)}</p>`;
			pedirIA.hidden = false;
		}
	}

	pedirIA.addEventListener("click", async () => {
		if (!estado.projeto) return;
		await descarregar();
		pedirIA.disabled = true;
		try {
			await chamar(RAIZ + "solicitar_avaliacao_tap_llm", { projeto_name: estado.projeto });
			iaGerando();
			setTimeout(() => acompanharIA(36), 5000);
		} catch (erro) {
			toast("error", erro.message);
		} finally {
			pedirIA.disabled = false;
		}
	});
	if (dados.tap_gerando && estado.projeto) {
		iaGerando();
		setTimeout(() => acompanharIA(36), 3000);
	}

	// ─── enviar ─────────────────────────────────────────────────

	const enviar = document.getElementById("tmEnviar");
	enviar.addEventListener("click", async () => {
		if (!estado.projeto) return;
		enviar.disabled = true;
		const rotulo = enviar.innerHTML;
		enviar.innerHTML = `${icone("loader-circle")}Enviando…`;
		enviar.classList.add("tm-enviando");
		try {
			await descarregar();
			if (falhou)
				throw new Error("Há alterações que não salvaram. Tente de novo antes de enviar.");
			await chamar(RAIZ + "enviar_projeto_para_aprovacao", { projeto_name: estado.projeto });
			sessionStorage.setItem(
				AVISO_APOS_RECARGA,
				"Termo enviado. O primeiro aprovador foi avisado."
			);
			window.location.href = `/projetos/projeto?projeto=${encodeURIComponent(
				estado.projeto
			)}`;
		} catch (erro) {
			toast("error", erro.message);
			enviar.innerHTML = rotulo;
			enviar.classList.remove("tm-enviando");
			enviar.disabled = false;
		}
	});

	// ─── início ─────────────────────────────────────────────────

	renderPessoas();
	renderAprovacao();
	atualizarVaziosDasListas();
	irPara(estado.parte);
	renderChecklist();
	if (!estado.projeto) {
		mostrarSalvo("aviso", "Escreva o título e escolha a coordenação para guardar o rascunho.");
		$("#tmTitulo").focus();
	}
})();
