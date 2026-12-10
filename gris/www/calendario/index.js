/* Calendário único: consulta, edição com confirmação e envio do PDF.

   Toda alteração passa por duas chamadas ao servidor com os mesmos dados: a prévia
   (`previa=1`) devolve o plano que a tela mostra para confirmar; só o "Confirmar" chama
   com `previa=0`. Nada é gravado antes disso. */
(() => {
	const fonte = document.getElementById("cal-dados");
	if (!fonte) return;

	const API = "/api/method/";
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const SPRITE_MARCAS = "/assets/gris/design_system/icons/simple-icons/sprite.svg#";
	const MESES = [
		"janeiro",
		"fevereiro",
		"março",
		"abril",
		"maio",
		"junho",
		"julho",
		"agosto",
		"setembro",
		"outubro",
		"novembro",
		"dezembro",
	];
	const MESES_CURTOS = [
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
	const SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
	const TIPOS = {
		atv: { rotulo: "Atividade", icone: "calendar-days", cor: "var(--primary)" },
		sem: { rotulo: "Sem atividade", icone: "circle-off", cor: "var(--muted-foreground)" },
		abr: { rotulo: "Abertura geral", icone: "door-open", cor: "var(--teal-ink)" },
	};
	const COR_FERIADO = "var(--warning-ink)";
	const RAMO_COR = {
		filhotes: "var(--ramo-filhotes)",
		lobinho: "var(--ramo-lobinho)",
		escoteiro: "var(--ramo-escoteiro)",
		senior: "var(--ramo-senior)",
		pioneiro: "var(--ramo-pioneiro)",
	};

	/* ---------------------------------------------------------------- utilidades */

	// Escapa também aspas: o texto vai parar em atributos (escapeHtml por textContent não basta).
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome, tamanho = "sm") =>
		`<svg class="ds-lucide ds-lucide--${tamanho}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const iconeWhatsApp = `<svg class="ds-lucide ds-lucide--sm" style="fill:currentColor;stroke:none" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE_MARCAS}whatsapp"></use></svg>`;
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));

	const D = (iso) => new Date(`${iso}T12:00:00`);
	const iso = (d) =>
		`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(
			d.getDate()
		).padStart(2, "0")}`;
	const somaDias = (s, n) => {
		const d = D(s);
		d.setDate(d.getDate() + n);
		return iso(d);
	};
	const inicioDaSemana = (s) => somaDias(s, -((D(s).getDay() + 6) % 7));
	const diaCurto = (s) => {
		const d = D(s);
		return `${SEMANA[d.getDay()]}., ${d.getDate()} ${MESES_CURTOS[d.getMonth()]}`;
	};
	const capital = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);
	// O tipo vem dos dados (JSON da página ou resposta do servidor) e vira nome de classe:
	// só passa um dos três conhecidos.
	// Devolve sempre um literal deste arquivo, nunca o valor recebido.
	const tipoSeguro = (t) => (t === "sem" ? "sem" : t === "abr" ? "abr" : "atv");
	const corDoRamo = (slug) =>
		Object.prototype.hasOwnProperty.call(RAMO_COR, slug)
			? RAMO_COR[slug]
			: "var(--muted-foreground)";
	const corDaSecao = (nome) => {
		const s = estado.dados.secoes.find((x) => x.secao === nome);
		return corDoRamo(s && s.ramo_slug);
	};

	function csrf() {
		return (window.frappe && window.frappe.csrf_token) || "";
	}

	function mensagemDoErro(corpo, status) {
		try {
			if (corpo && corpo._server_messages) {
				const msgs = JSON.parse(corpo._server_messages).map((m) => JSON.parse(m).message);
				// Só o texto: o DOMParser não executa nada e não deixa sobrar marcação.
				const texto = (
					new DOMParser().parseFromString(msgs.join(" "), "text/html").body
						.textContent || ""
				).trim();
				if (texto) return texto;
			}
			if (corpo && corpo.exception) {
				const t = String(corpo.exception).split(":").slice(1).join(":").trim();
				if (t) return t;
			}
		} catch (_) {
			/* resposta sem JSON: fica a mensagem genérica */
		}
		if (status === 403) return "Você não tem permissão para isso.";
		return "Não foi possível falar com o servidor. Tente de novo.";
	}

	// `frappe.call` do portal nunca chama `error`; com fetch dá para tratar cada falha.
	async function chamar(metodo, corpo) {
		let resposta;
		try {
			resposta = await fetch(API + metodo, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					"X-Frappe-CSRF-Token": csrf(),
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify(corpo || {}),
			});
		} catch (_) {
			return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
		}
		let json = null;
		try {
			json = await resposta.json();
		} catch (_) {
			/* resposta sem JSON: fica a mensagem genérica */
		}
		if (!resposta.ok)
			return {
				ok: false,
				erro: mensagemDoErro(json, resposta.status),
				tipo: json && json.exc_type,
				status: resposta.status,
			};
		return { ok: true, dados: json ? json.message : null };
	}

	// GET para os proxies do Maps (whitelist só aceita GET): mesma forma de resposta do `chamar`.
	async function consultar(metodo, params) {
		let resposta;
		try {
			resposta = await fetch(`${API}${metodo}?${new URLSearchParams(params)}`, {
				headers: { "X-Requested-With": "XMLHttpRequest" },
				credentials: "same-origin",
			});
		} catch (_) {
			return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
		}
		let json = null;
		try {
			json = await resposta.json();
		} catch (_) {
			/* resposta sem JSON: fica a mensagem genérica */
		}
		if (!resposta.ok) return { ok: false, erro: mensagemDoErro(json, resposta.status) };
		return { ok: true, dados: json ? json.message : null };
	}

	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, description: texto, duration: 4500 } },
			})
		);
	}

	/* ---------------------------------------------------------------- estado */

	const estado = {
		dados: JSON.parse(fonte.textContent),
		modo: null,
		ancora: null,
		filtro: [],
		colunas: false,
		atual: null,
		rascunho: null,
		pdf: null,
	};
	estado.ancora = estado.dados.hoje.slice(0, 8) + "01";
	const estreito = () => window.matchMedia("(max-width: 767px)").matches;
	estado.modo = estreito() ? "list" : "month";
	const podeEditar = () => !!estado.dados.pode_editar;

	const cal = document.getElementById("cal-componente");
	const dlg = document.getElementById("cal-dlg");
	const passoDinamico = $('[data-passo="dinamico"]', dlg);
	const passoForm = $('[data-passo="form"]', dlg);

	function periodo() {
		if (estado.modo === "week") {
			const ini = inicioDaSemana(estado.ancora);
			return { ini, fim: somaDias(ini, 6) };
		}
		const a = D(estado.ancora);
		return {
			ini: iso(new Date(a.getFullYear(), a.getMonth(), 1, 12)),
			fim: iso(new Date(a.getFullYear(), a.getMonth() + 1, 0, 12)),
		};
	}

	function rotuloDoPeriodo() {
		const { ini, fim } = periodo();
		if (estado.modo === "week") {
			const a = D(ini),
				b = D(fim);
			return a.getMonth() === b.getMonth()
				? `${a.getDate()} a ${b.getDate()} de ${MESES[b.getMonth()]}`
				: `${a.getDate()} ${MESES_CURTOS[a.getMonth()]} a ${b.getDate()} ${
						MESES_CURTOS[b.getMonth()]
				  }`;
		}
		const a = D(ini);
		return capital(`${MESES[a.getMonth()]} de ${a.getFullYear()}`);
	}

	// A busca não filtra o mês: ela abre uma lista com atividades de qualquer data.
	function visiveis() {
		const filtro = new Set(estado.filtro);
		return estado.dados.atividades.filter(
			(a) => !filtro.size || a.todo_o_grupo || a.secoes.some((s) => filtro.has(s.secao))
		);
	}

	const emColunas = () => estado.modo === "list" && estado.colunas && !estreito();

	function resumoSecoes(a, max = 2) {
		if (a.todo_o_grupo) return "Todo o grupo";
		const n = a.secoes.map((s) => s.secao);
		return n.length <= max
			? n.join(", ")
			: `${n.slice(0, max).join(", ")} e mais ${n.length - max}`;
	}

	/* ---------------------------------------------------------------- página */

	function paraOComponente(a, secao) {
		const t = TIPOS[a.tipo];
		return {
			id: secao ? `${a.name}::${secao}` : a.name,
			category: secao || undefined,
			title: a.titulo,
			start: a.hi ? `${a.ini}T${a.hi}:00` : a.ini,
			end: a.hf ? `${a.fim}T${a.hf}:00` : a.fim,
			all_day: !a.hi,
			color: t.cor,
			icon: a.tipo === "atv" ? null : t.icone,
			data: { tipo: a.tipo },
		};
	}

	function feriadosComoEventos() {
		return estado.dados.feriados.map((f) => ({
			id: `feriado-${f.data}`,
			title: f.nome,
			start: f.data,
			end: f.data,
			all_day: true,
			color: COR_FERIADO,
			icon: "flag",
			data: { tipo: "feriado" },
		}));
	}

	function desenhar() {
		const evs = visiveis();
		$("#cal-periodo").textContent = rotuloDoPeriodo();
		document.querySelector(".cal-pagina").dataset.modo = estado.modo;
		$$("[data-modo]").forEach((b) =>
			b.setAttribute("aria-pressed", String(b.dataset.modo === estado.modo))
		);

		const { ini, fim } = periodo();
		const noPeriodo = evs.filter((a) => a.ini <= fim && a.fim >= ini);
		const feriadosNoPeriodo = estado.dados.feriados.filter(
			(f) => f.data >= ini && f.data <= fim
		);
		const vazio = $("#cal-vazio");
		const semNada = !noPeriodo.length && (estado.modo === "list" || !feriadosNoPeriodo.length);
		vazio.hidden = !semNada;
		cal.hidden = semNada;
		$(".cal-legenda").hidden = semNada || estado.modo === "list";
		if (semNada) vazio.innerHTML = estadoVazio();

		$("#cal-colunas").hidden = !(estado.modo === "list" && !estreito());
		if (typeof cal.setMode === "function") {
			if (emColunas()) {
				// Uma coluna por seção: a atividade aparece em cada seção que participa.
				const doPeriodo = evs.filter((a) => a.ini <= fim && a.fim >= ini);
				const usadas = new Set(doPeriodo.flatMap((a) => a.secoes.map((s) => s.secao)));
				const ordem = estado.dados.secoes
					.map((s) => s.secao)
					.filter(
						(n) =>
							usadas.has(n) && (!estado.filtro.length || estado.filtro.includes(n))
					);
				const colunas = (
					doPeriodo.some((a) => a.todo_o_grupo) ? ["Todo o grupo"] : []
				).concat(ordem);
				cal.setCategories(
					colunas.map((n) => ({ name: n, label: n, color: "var(--muted-foreground)" }))
				);
				cal.events = doPeriodo.flatMap((a) =>
					a.todo_o_grupo
						? [paraOComponente(a, "Todo o grupo")]
						: a.secoes
								.filter((s) => colunas.includes(s.secao))
								.map((s) => paraOComponente(a, s.secao))
				);
				cal.setListVariant("category");
			} else {
				cal.setCategories([]);
				cal.setListVariant("default");
				cal.events = evs.map((a) => paraOComponente(a)).concat(feriadosComoEventos());
			}
			cal.setMode(estado.modo);
			if (estado.modo === "list") cal.setListRange(ini, fim);
			cal.goToDate(estado.modo === "week" ? ini : estado.ancora);
		}
		desenharLateral();
	}

	function estadoVazio() {
		if (estado.filtro.length) {
			return `<section class="empty cal-vazio">
				<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-search.png" alt="" class="empty-image empty-image--md"></div>
				<h2>Nada para essas seções neste período</h2>
				<p>Escolha outras seções ou veja o calendário de todo o grupo.</p>
				<div class="empty-actions"><button type="button" class="btn-outline" data-acao="limpar">Mostrar todas as seções</button></div>
			</section>`;
		}
		const quando =
			estado.modo === "week" ? "nesta semana" : `em ${MESES[D(periodo().ini).getMonth()]}`;
		return `<section class="empty cal-vazio">
			<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-sad.png" alt="" class="empty-image empty-image--md"></div>
			<h2>Nenhuma atividade ${esc(quando)}</h2>
			<p>${
				podeEditar()
					? "Cadastre uma atividade. Ela vai direto para o calendário de todo o grupo."
					: "Quando a diretoria cadastrar atividades, elas aparecem aqui."
			}</p>
			${
				podeEditar()
					? `<div class="empty-actions"><button type="button" class="btn-primary" data-acao="nova">${icone(
							"plus"
					  )} Nova atividade</button></div>`
					: ""
			}
		</section>`;
	}

	function linhaLateral(dataIso, titulo, sub, atributos = "") {
		const d = D(dataIso);
		const tag = atributos ? "button" : "div";
		return `<${tag} class="cal-linha" ${atributos} ${tag === "button" ? 'type="button"' : ""}>
			<span class="cal-dia"><b>${d.getDate()}</b><small>${SEMANA[d.getDay()]}</small></span>
			<span class="cal-linha__texto"><b>${esc(titulo)}</b><small>${esc(sub)}</small></span>
		</${tag}>`;
	}

	function desenharLateral() {
		const hoje = estado.dados.hoje;
		const proximas = visiveis()
			.filter((a) => a.fim >= hoje)
			.sort((a, b) => a.ini.localeCompare(b.ini))
			.slice(0, 4);
		$("#cal-proximas").innerHTML = proximas.length
			? proximas
					.map((a) =>
						linhaLateral(
							a.ini < hoje ? hoje : a.ini,
							a.titulo,
							resumoSecoes(a, 1),
							`data-atividade="${esc(a.name)}"`
						)
					)
					.join("")
			: `<p class="cal-nada">Nada marcado por enquanto.</p>`;

		const { ini, fim } = periodo();
		const a = D(ini);
		$("#cal-feriados-titulo").textContent =
			estado.modo === "week" ? "Feriados da semana" : `Feriados de ${MESES[a.getMonth()]}`;
		const fs = estado.dados.feriados.filter((f) => f.data >= ini && f.data <= fim);
		$("#cal-feriados").innerHTML = fs.length
			? fs.map((f) => linhaLateral(f.data, f.nome, f.tipo)).join("")
			: `<p class="cal-nada">Nenhum feriado neste período.</p>`;
	}

	async function irPara(novaAncora) {
		const anoNovo = Number(novaAncora.slice(0, 4));
		estado.ancora = novaAncora;
		if (anoNovo !== estado.dados.ano) await carregarAno(anoNovo);
		desenhar();
	}

	async function carregarAno(ano) {
		const r = await chamar("gris.api.calendario.atividades.listar_atividades", { ano });
		if (!r.ok) {
			aviso("error", r.erro);
			return false;
		}
		estado.dados = r.dados;
		return true;
	}

	function navegar(direcao) {
		if (estado.modo === "week")
			return irPara(somaDias(inicioDaSemana(estado.ancora), direcao * 7));
		const a = D(estado.ancora);
		return irPara(iso(new Date(a.getFullYear(), a.getMonth() + direcao, 1, 12)));
	}

	/* ---------------------------------------------------------------- diálogo */

	function abrirPasso(qual, direcao = "entra") {
		const alvo = qual === "form" ? passoForm : passoDinamico;
		[passoForm, passoDinamico].forEach((p) => {
			if (p !== alvo) p.hidden = true;
		});
		alvo.hidden = false;
		alvo.classList.remove("cal-entra", "cal-volta");
		void alvo.offsetWidth;
		alvo.classList.add(direcao === "volta" ? "cal-volta" : "cal-entra");
		if (!dlg.open) dlg.showModal();
		const foco = $("[data-foco]", alvo);
		if (foco) setTimeout(() => foco.focus(), 30);
	}

	function cabecalho(titulo, sub = "", antes = "") {
		return `<header>${antes}<h2 id="cal-dlg-titulo">${titulo}</h2>${
			sub ? `<p>${sub}</p>` : ""
		}</header>`;
	}

	const secaoLinha = (s, comVisita) => {
		const visita = comVisita && s.visita;
		return `<li class="cal-secao${visita ? " cal-secao--visita" : ""}"${
			visita ? ' title="Recebe visita de novos associados"' : ""
		}><span class="cal-bolinha" style="--cor:${corDaSecao(
			s.secao
		)}"></span><span class="cal-secao__nome">${esc(s.secao)}</span>${
			visita
				? `<span class="cal-secao__visita">${icone(
						"door-open"
				  )}<span class="sr-only">recebe visita de novos associados</span></span>`
				: ""
		}</li>`;
	};

	function abrirDetalhe(nome) {
		const a = estado.dados.atividades.find((x) => x.name === nome);
		if (!a) return;
		estado.atual = a;
		const tipo = tipoSeguro(a.tipo);
		const t = TIPOS[tipo];
		const visitas = a.todo_o_grupo ? !!a.todo_visita : a.secoes.some((s) => s.visita);
		const quantas = Number(a.secoes.length) || 0;
		const end = a.endereco || {};
		const lugar = [
			end.texto,
			end.texto ? "" : [end.cidade, end.uf].filter(Boolean).join(" – "),
		]
			.filter(Boolean)
			.join("");
		const rota = a.rota
			? `<small class="cal-rota">${esc(String(a.rota.km).replace(".", ","))} km · ${esc(
					duracao(a.rota.min)
			  )} de carro a partir da sede</small>`
			: "";
		const fatos = [
			`<li>${icone("calendar-days")}<span>${esc(a.quando)}</span></li>`,
			a.local || lugar
				? `<li>${icone("map-pin")}<span>${a.local ? `<b>${esc(a.local)}</b>` : ""}${
						lugar ? `<small>${esc(lugar)}</small>` : ""
				  }${rota}</span></li>`
				: "",
			a.ponto_de_encontro
				? `<li>${icone("bus")}<span>${esc(a.ponto_de_encontro)}</span></li>`
				: "",
			a.nivel
				? `<li>${icone("flag")}<span>Nível ${esc(a.nivel.toLowerCase())}</span></li>`
				: "",
			a.coordenadores && a.coordenadores.length
				? `<li>${icone("user-round-check")}<span>Coordenação: ${esc(
						a.coordenadores.map((c) => c.nome || "—").join(", ")
				  )}</span></li>`
				: "",
		].join("");
		const links =
			a.links && a.links.google_maps
				? `<div class="cal-mapas">
					<a class="btn-sm-outline" href="${esc(
						a.links.google_maps
					)}" target="_blank" rel="noopener noreferrer">${icone("map")} Google Maps</a>
					<a class="btn-sm-outline" href="${esc(
						a.links.waze
					)}" target="_blank" rel="noopener noreferrer">${icone("navigation")} Waze</a>
				</div>`
				: "";
		const descricao = a.descricao ? `<p class="cal-descricao">${esc(a.descricao)}</p>` : "";
		passoDinamico.innerHTML = `
			${cabecalho(
				esc(a.titulo),
				"",
				`<span class="badge cal-selo cal-selo--${tipo}">${icone(t.icone)}${
					t.rotulo
				}</span>`
			)}
			<section>
				<ul class="cal-fatos">${fatos}</ul>
				${links}${descricao}
				<div class="cal-bloco">
					<h3><span>${a.todo_o_grupo ? "Quem participa" : `Seções participantes · ${quantas}`}</span>${
			visitas
				? `<span class="cal-bloco__nota">${icone("door-open")}recebe visitas</span>`
				: ""
		}</h3>
					${
						a.todo_o_grupo
							? `<p class="cal-todo">${icone("users-round")}Todo o grupo</p>`
							: `<ul class="cal-secoes">${a.secoes
									.map((s) => secaoLinha(s, true))
									.join("")}</ul>`
					}
				</div>
			</section>
			<footer>
				${
					podeEditar()
						? `<button type="button" class="btn-destructive cal-esquerda" data-acao="excluir">${icone(
								"trash-2"
						  )} Excluir</button>
					   <button type="button" class="btn-outline" data-acao="fechar">Fechar</button>
					   <button type="button" class="btn-primary" data-acao="editar" data-foco>${icone(
							"pencil"
						)} Editar</button>`
						: `<button type="button" class="btn-outline" data-acao="fechar" data-foco>Fechar</button>`
				}
			</footer>`;
		abrirPasso("dinamico");
	}

	/* ---- formulário ---- */

	const enderecoVazio = (texto = "") => ({
		texto,
		cidade: "",
		uf: "",
		place_id: "",
		lat: null,
		lng: null,
	});

	function duracao(min) {
		const m = Number(min) || 0;
		if (m < 60) return `${m} min`;
		const h = Math.floor(m / 60),
			resto = m % 60;
		return resto ? `${h}h${String(resto).padStart(2, "0")}` : `${h}h`;
	}

	function novoRascunho(base, dia) {
		if (base)
			return JSON.parse(
				JSON.stringify({
					...base,
					dia_inteiro: !base.hi,
					hi: base.hi || "09:00",
					hf: base.hf || "12:00",
				})
			);
		const d = dia || somaDias(estado.dados.hoje, 1);
		return {
			name: null,
			tipo: "atv",
			titulo: "",
			ini: d,
			fim: d,
			dia_inteiro: false,
			hi: "09:00",
			hf: "12:00",
			local: "",
			nivel: "",
			endereco: enderecoVazio(),
			ponto_de_encontro: "",
			descricao: "",
			coordenadores: [],
			tem_participantes: 1,
			tem_cobranca: 0,
			todo_o_grupo: 0,
			todo_visita: 0,
			secoes: [],
			versao: null,
		};
	}

	function abrirForm(base, dia, direcao) {
		if (base !== undefined) estado.rascunho = novoRascunho(base, dia);
		const r = estado.rascunho;
		$("#cal-form-titulo").textContent = r.name ? "Editar atividade" : "Nova atividade";
		$("#cal-form-sub").textContent = r.name
			? r.titulo
			: "Vai para o calendário de todos depois que você confirmar.";
		$("#cal-f-nome").value = r.tipo === "abr" ? "" : r.titulo;
		$("#cal-f-nome").removeAttribute("aria-invalid");
		const ini = $("#cal-f-ini"),
			fim = $("#cal-f-fim");
		if ("value" in ini) ini.value = r.ini;
		fim.dataset.min = r.ini;
		if ("value" in fim) fim.value = r.fim < r.ini ? r.ini : r.fim;
		$("#cal-f-dia-inteiro input").checked = !!r.dia_inteiro;
		$("#cal-f-hi").value = r.hi;
		$("#cal-f-hf").value = r.hf;
		limitarHorario();
		$("#cal-f-todo input").checked = !!r.todo_o_grupo;
		$("#cal-f-local").value = r.local || "";
		const nivel = $("#cal-f-nivel");
		if (nivel && "value" in nivel) nivel.value = r.nivel || "";
		r.endereco = r.endereco || enderecoVazio();
		$("#cal-f-endereco").value = r.endereco.texto || "";
		mostrarEnderecoEscolhido();
		$("#cal-f-ponto").value = r.ponto_de_encontro || "";
		$("#cal-f-descricao").value = r.descricao || "";
		const coord = $("#cal-f-coord");
		if (coord && "value" in coord)
			coord.value = (r.coordenadores || []).map((c) => c.associado || c);
		$("#cal-f-participantes input").checked = r.tem_participantes !== 0;
		$("#cal-f-cobranca input").checked = !!r.tem_cobranca;
		sessaoMaps = novaSessao();
		$("#cal-f-erro-secoes").hidden = true;
		$('[data-acao="cancelar-form"]', passoForm).textContent = r.name ? "Voltar" : "Cancelar";
		atualizarForm();
		abrirPasso("form", direcao);
		setTimeout(
			() => (r.tipo === "abr" ? $('[data-tipo="abr"]') : $("#cal-f-nome")).focus(),
			30
		);
	}

	function desenharChips() {
		const r = estado.rascunho;
		const escolhidas = new Set(r.secoes.map((s) => s.secao));
		const grupos = [];
		for (const s of estado.dados.secoes) {
			const rotulo = s.ramo || (s.secao === "Diretoria" ? "Adultos" : "Outras");
			let g = grupos.find((x) => x.rotulo === rotulo);
			if (!g) grupos.push((g = { rotulo, itens: [] }));
			g.itens.push(s);
		}
		$("#cal-f-chips").innerHTML = grupos
			.map(
				(g) => `
			<div class="cal-chips__linha"><span>${esc(g.rotulo)}</span><div>
				${g.itens
					.map(
						(s) =>
							`<button type="button" class="cal-chip" data-secao="${esc(
								s.secao
							)}" aria-pressed="${escolhidas.has(
								s.secao
							)}"><span class="cal-bolinha" style="--cor:${corDoRamo(
								s.ramo_slug
							)}"></span>${esc(s.secao)}${icone("check")}</button>`
					)
					.join("")}
			</div></div>`
			)
			.join("");
	}

	function atualizarForm() {
		const r = estado.rascunho;
		$$("[data-tipo]", passoForm).forEach((b) =>
			b.setAttribute("aria-pressed", String(b.dataset.tipo === r.tipo))
		);
		const abertura = r.tipo === "abr";
		$("#cal-campo-nome").hidden = abertura;
		$("#cal-f-nome").placeholder =
			r.tipo === "sem" ? "Ex.: Recesso de fim de ano" : "Ex.: Acampamento de grupo";
		$("#cal-f-horas").hidden = !!r.dia_inteiro;
		$("#cal-f-abr-nota").hidden = !abertura;
		$("#cal-f-secoes-bloco").hidden = abertura;
		$("#cal-f-onde").hidden = r.tipo === "sem";
		$("#cal-f-usa").hidden = r.tipo !== "atv";
		const comLista = $("#cal-f-participantes input").checked;
		const cobranca = $("#cal-f-cobranca input");
		cobranca.disabled = !comLista;
		if (!comLista) cobranca.checked = false;
		$("#cal-f-cobranca").classList.toggle("cal-usa--off", !comLista);
		desenharChips();
		$("#cal-f-chips").classList.toggle("cal-chips--off", !!r.todo_o_grupo);
		const comVisitas = r.tipo === "atv" && (r.todo_o_grupo || r.secoes.length);
		$("#cal-f-visitas-bloco").hidden = !comVisitas;
		$("#cal-f-visitas").innerHTML = !comVisitas
			? ""
			: r.todo_o_grupo
			? `<label class="label cal-visita"><input type="checkbox" class="input" data-visita="todo" ${
					r.todo_visita ? "checked" : ""
			  }>Todo o grupo recebe novas famílias</label>`
			: r.secoes
					.map(
						(s, i) =>
							`<label class="label cal-visita"><input type="checkbox" class="input" data-visita="${i}" ${
								s.visita ? "checked" : ""
							}>${esc(s.secao)}</label>`
					)
					.join("");
	}

	// Término nunca antes do início: os dias anteriores ficam bloqueados no datepicker do
	// término e, no mesmo dia, o horário final não pode ficar antes do inicial.
	function limitarData() {
		const ini = $("#cal-f-ini"),
			fim = $("#cal-f-fim");
		const diaIni = String(ini.value || "").slice(0, 10);
		if (!diaIni) return;
		fim.dataset.min = diaIni;
		const diaFim = String(fim.value || "").slice(0, 10);
		// Reatribuir o valor redesenha a grade do datepicker com o novo mínimo.
		fim.value = !diaFim || diaFim < diaIni ? diaIni : diaFim;
		limitarHorario();
	}

	function limitarHorario() {
		const hi = $("#cal-f-hi"),
			hf = $("#cal-f-hf");
		const mesmoDia =
			String($("#cal-f-ini").value || "").slice(0, 10) ===
			String($("#cal-f-fim").value || "").slice(0, 10);
		const inicio = hi.value || "";
		if (mesmoDia && inicio) {
			hf.dataset.min = inicio;
			if (hf.value && hf.value < inicio) hf.value = inicio;
		} else delete hf.dataset.min;
	}

	function lerForm() {
		const r = estado.rascunho;
		if (r.tipo !== "abr") r.titulo = $("#cal-f-nome").value.trim();
		const ini = $("#cal-f-ini").value,
			fim = $("#cal-f-fim").value;
		if (ini) r.ini = String(ini).slice(0, 10);
		if (fim) r.fim = String(fim).slice(0, 10);
		r.dia_inteiro = $("#cal-f-dia-inteiro input").checked;
		r.hi = $("#cal-f-hi").value || r.hi;
		r.hf = $("#cal-f-hf").value || r.hf;
		r.todo_o_grupo = $("#cal-f-todo input").checked ? 1 : 0;
		r.local = $("#cal-f-local").value.trim();
		const nivel = $("#cal-f-nivel");
		r.nivel = (nivel && nivel.value) || "";
		const texto = $("#cal-f-endereco").value.trim();
		// Mexeu no texto depois de escolher um lugar: o lugar não vale mais, fica o texto.
		if (!r.endereco || texto !== r.endereco.texto) r.endereco = enderecoVazio(texto);
		r.ponto_de_encontro = $("#cal-f-ponto").value.trim();
		r.descricao = $("#cal-f-descricao").value.trim();
		const coord = $("#cal-f-coord");
		const escolhidos = coord && Array.isArray(coord.value) ? coord.value : [];
		r.coordenadores = escolhidos.map((associado) => ({ associado }));
		r.tem_participantes = $("#cal-f-participantes input").checked ? 1 : 0;
		r.tem_cobranca = r.tem_participantes && $("#cal-f-cobranca input").checked ? 1 : 0;
	}

	function paraOServidor(r) {
		return {
			name: r.name,
			tipo: r.tipo,
			titulo: r.titulo,
			ini: r.ini,
			fim: r.fim < r.ini ? r.ini : r.fim,
			dia_inteiro: r.dia_inteiro ? 1 : 0,
			hi: r.hi,
			hf: r.hf,
			local: r.local,
			nivel: r.nivel,
			endereco: r.endereco,
			ponto_de_encontro: r.ponto_de_encontro,
			descricao: r.descricao,
			coordenadores: (r.coordenadores || []).map((c) => c.associado || c),
			tem_participantes: r.tem_participantes,
			tem_cobranca: r.tem_cobranca,
			todo_o_grupo: r.todo_o_grupo,
			todo_visita: r.todo_o_grupo && r.todo_visita ? 1 : 0,
			secoes: r.secoes.map((s) => ({ secao: s.secao, visita: s.visita ? 1 : 0 })),
		};
	}

	async function revisar(botao) {
		lerForm();
		const r = estado.rascunho;
		if (r.tipo !== "abr" && !r.titulo) {
			const n = $("#cal-f-nome");
			n.setAttribute("aria-invalid", "true");
			n.focus();
			return aviso("error", "Dê um nome para a atividade.");
		}
		if (r.tipo !== "abr" && !r.todo_o_grupo && !r.secoes.length) {
			$("#cal-f-erro-secoes").hidden = false;
			return;
		}
		if (r.fim < r.ini) return aviso("error", "O término não pode ser antes do início.");
		botao.disabled = true;
		const resp = await chamar("gris.api.calendario.atividades.salvar_atividade", {
			dados: paraOServidor(r),
			previa: 1,
			versao: r.versao,
		});
		botao.disabled = false;
		if (!resp.ok) return mostrarFalha(resp);
		abrirConfirmar(resp.dados.plano, resp.dados.sem_mudanca);
	}

	function mostrarFalha(resp) {
		if (resp.tipo === "TimestampMismatchError") return abrirConflito(resp.erro);
		aviso("error", resp.erro);
	}

	/* ---- confirmação ---- */

	const etapas2 = `<div class="cal-etapas" aria-hidden="true"><i class="on"></i><i class="on"></i><span>Confirmar</span></div>`;
	const resumo = (p) =>
		`<div class="cal-resumo"><span class="cal-marca cal-tipo-${tipoSeguro(
			p.resumo.tipo
		)}">${icone(TIPOS[tipoSeguro(p.resumo.tipo)].icone)}</span><div><b>${esc(
			p.resumo.titulo
		)}</b><small>${esc(p.resumo.quando)}</small></div></div>`;
	const etiqueta = (nome, tipo) =>
		`<span class="cal-etiqueta cal-etiqueta--${tipo}">${
			nome === "Todo o grupo"
				? ""
				: `<span class="cal-bolinha" style="--cor:${corDaSecao(nome)}"></span>`
		}${tipo === "mais" ? "+" : "−"} ${esc(nome)}</span>`;
	const caixaAviso = (classe, nomeIcone, html) =>
		`<div class="cal-aviso cal-aviso--${classe}">${icone(nomeIcone)}<div>${html}</div></div>`;

	function abrirConfirmar(plano, semMudanca) {
		const criando = plano.acao === "criar";
		const iconeAviso = { feriado: "flag", sem_atividade: "circle-off", passado: "clock" };
		const mudancas = plano.mudancas.length
			? `<div class="cal-bloco"><h3><span>O que muda</span></h3><dl class="cal-diff">${plano.mudancas
					.map(
						(m) =>
							`<div><dt>${esc(m.rotulo)}</dt><dd><s>${esc(
								m.antes
							)}</s><span aria-label="passa para"> → </span><strong>${esc(
								m.depois
							)}</strong></dd></div>`
					)
					.join("")}</dl></div>`
			: "";
		const secoes =
			plano.secoes_incluidas.length || plano.secoes_removidas.length
				? `<div class="cal-bloco"><h3><span>${
						criando
							? `Seções participantes · ${
									Number(plano.secoes_incluidas.length) || 0
							  }`
							: "Seções"
				  }</span></h3><div class="cal-etiquetas">${plano.secoes_incluidas
						.map((n) => etiqueta(n, "mais"))
						.join("")}${plano.secoes_removidas
						.map((n) => etiqueta(n, "menos"))
						.join("")}</div></div>`
				: criando && plano.todo_o_grupo
				? `<p class="cal-todo">${icone("users-round")}Todo o grupo</p>`
				: "";
		const visitas = plano.visitas_incluidas
			.map((n) => `${n} ${criando ? "recebe" : "passa a receber"} visitas`)
			.concat(plano.visitas_removidas.map((n) => `${n} deixa de receber visitas`));
		const blocoVisitas = visitas.length
			? `<div class="cal-bloco"><h3><span>Visita de novos associados</span></h3><ul class="cal-fatos cal-fatos--visita">${visitas
					.map((t) => `<li>${icone("door-open")}<span>${esc(t)}</span></li>`)
					.join("")}</ul></div>`
			: "";
		const fatosNovos = criando
			? [
					plano.local || plano.endereco
						? `<li>${icone("map-pin")}<span>${esc(
								[plano.local, plano.endereco].filter(Boolean).join(" · ")
						  )}${
								plano.nivel ? ` · nível ${esc(plano.nivel.toLowerCase())}` : ""
						  }</span></li>`
						: "",
					plano.coordenadores
						? `<li>${icone("user-round-check")}<span>Coordenação: ${esc(
								plano.coordenadores
						  )}</span></li>`
						: "",
					plano.resumo.tipo === "atv"
						? `<li>${icone("list-checks")}<span>${
								plano.tem_participantes
									? `Lista de participantes${
											plano.tem_cobranca ? " e cobrança pelo Gris" : ""
									  }`
									: "Sem lista de participantes"
						  }</span></li>`
						: "",
			  ].join("")
			: "";
		const onde = fatosNovos ? `<ul class="cal-fatos">${fatosNovos}</ul>` : "";

		passoDinamico.innerHTML = `
			${cabecalho(
				criando ? "Confirmar nova atividade" : "Confirmar alteração",
				"Nada muda no calendário até você confirmar.",
				etapas2
			)}
			<section>
				${resumo(plano)}
				${semMudanca ? caixaAviso("info", "info", "Você não mudou nada. Volte e edite, ou feche.") : ""}
				${mudancas}${onde}${secoes}${blocoVisitas}
				${plano.avisos
					.map((a) =>
						caixaAviso(
							"atencao",
							Object.prototype.hasOwnProperty.call(iconeAviso, a.tipo)
								? iconeAviso[a.tipo]
								: "triangle-alert",
							esc(a.texto)
						)
					)
					.join("")}
				${
					semMudanca || plano.avisa_metodos === false
						? ""
						: caixaAviso(
								"info",
								"message-circle",
								`A equipe de Métodos recebe um aviso no WhatsApp com ${
									criando ? "a nova atividade" : "o que mudou"
								}.`
						  )
				}
			</section>
			<footer>
				<button type="button" class="btn-outline cal-esquerda" data-acao="voltar-form">${icone(
					"chevron-left"
				)} Voltar e editar</button>
				<button type="button" class="btn-primary" data-acao="confirmar" ${
					semMudanca ? "disabled" : "data-foco"
				}>${icone("check")} ${criando ? "Criar atividade" : "Confirmar alteração"}</button>
			</footer>`;
		abrirPasso("dinamico");
	}

	function abrirConflito(texto) {
		passoDinamico.innerHTML = `
			${cabecalho("Esta atividade mudou", "")}
			<section>${caixaAviso(
				"perigo",
				"triangle-alert",
				`<b>${esc(
					texto
				)}</b> Ninguém sobrescreve o trabalho do outro: recarregue e refaça a sua alteração.`
			)}</section>
			<footer>
				<button type="button" class="btn-outline" data-acao="fechar">Fechar</button>
				<button type="button" class="btn-primary" data-acao="recarregar" data-foco>${icone(
					"refresh-cw"
				)} Recarregar o calendário</button>
			</footer>`;
		abrirPasso("dinamico");
	}

	async function confirmar(botao) {
		const r = estado.rascunho;
		botao.disabled = true;
		const resp = await chamar("gris.api.calendario.atividades.salvar_atividade", {
			dados: paraOServidor(r),
			previa: 0,
			versao: r.versao,
		});
		if (!resp.ok) {
			botao.disabled = false;
			return mostrarFalha(resp);
		}
		const salva = resp.dados.atividade;
		await carregarAno(Number(estado.ancora.slice(0, 4)));
		dlg.close();
		desenhar();
		aviso(
			"success",
			`${r.name ? "Alteração salva" : "Atividade criada"}: ${salva.titulo}.${
				resp.dados.plano.avisa_metodos === false ? "" : " Métodos vai receber o aviso."
			}`
		);
	}

	/* ---- exclusão ---- */

	async function abrirExcluir() {
		const a = estado.atual;
		const resp = await chamar("gris.api.calendario.atividades.excluir_atividade", {
			name: a.name,
			previa: 1,
			versao: a.versao,
		});
		if (!resp.ok) return mostrarFalha(resp);
		const p = resp.dados.plano;
		const n = Number(p.secoes.length) || 0;
		passoDinamico.innerHTML = `
			${cabecalho("Excluir atividade?", "")}
			<section>
				${resumo(p)}
				<p>Ela sai do calendário ${
					p.todo_o_grupo ? "de todo o grupo" : `de ${n} ${n === 1 ? "seção" : "seções"}`
				}. Não dá para desfazer.</p>
				${
					p.todo_o_grupo
						? ""
						: `<ul class="cal-secoes">${p.secoes
								.map((s) => secaoLinha({ secao: s }, false))
								.join("")}</ul>`
				}
				${caixaAviso("info", "message-circle", "A equipe de Métodos recebe um aviso no WhatsApp.")}
			</section>
			<footer>
				<button type="button" class="btn-outline" data-acao="voltar-detalhe" data-foco>Cancelar</button>
				<button type="button" class="btn-destructive" data-acao="confirmar-exclusao">${icone(
					"trash-2"
				)} Excluir atividade</button>
			</footer>`;
		abrirPasso("dinamico");
	}

	async function confirmarExclusao(botao) {
		const a = estado.atual;
		botao.disabled = true;
		const resp = await chamar("gris.api.calendario.atividades.excluir_atividade", {
			name: a.name,
			previa: 0,
			versao: a.versao,
		});
		if (!resp.ok) {
			botao.disabled = false;
			return mostrarFalha(resp);
		}
		await carregarAno(Number(estado.ancora.slice(0, 4)));
		dlg.close();
		desenhar();
		aviso("success", `"${a.titulo}" saiu do calendário.`);
	}

	/* ---- enviar no WhatsApp ---- */

	function resumoDoEnvio() {
		const { ini, fim } = periodo();
		const n = visiveis().filter((a) => a.ini <= fim && a.fim >= ini).length;
		const partes = [
			rotuloDoPeriodo(),
			estado.filtro.length
				? estado.filtro.length === 1
					? estado.filtro[0]
					: `${estado.filtro.length} seções`
				: "Todas as seções",
		];
		return {
			ini,
			fim,
			n,
			texto: `${partes.join(" · ")} · ${n} ${n === 1 ? "atividade" : "atividades"}`,
		};
	}

	async function abrirEnvio() {
		const r = resumoDoEnvio();
		const G = window.GrisArquivo;
		estado.pdf = null;
		const nome = `calendario-${rotuloDoPeriodo()
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "")
			.replace(/ de /g, "-")
			.replace(/[^a-z0-9]+/g, "-")
			.replace(/^-|-$/g, "")}.pdf`;
		const pintar = (pronto, falhou) => {
			const podeAnexar = !!(pronto && G && G.podeCompartilhar(estado.pdf));
			passoDinamico.innerHTML = `
				${cabecalho(
					"Exportar calendário",
					"O PDF leva o período e as seções que estão na tela. Envie pelo WhatsApp ou baixe."
				)}
				<section>
					<div class="cal-arquivo"><span class="cal-arquivo__doc" aria-hidden="true">PDF</span><div>
						<b>${esc(nome)}</b><small>${esc(r.texto)}</small>
						<p class="cal-arquivo__estado ${pronto ? "ok" : ""}" role="status" aria-live="polite">${
				falhou
					? esc(falhou)
					: pronto
					? `${icone("circle-check")}Pronto para enviar`
					: `${icone("loader-circle", "sm cal-gira")}Gerando o PDF…`
			}</p>
					</div></div>
					${
						pronto && !podeAnexar
							? caixaAviso(
									"info",
									"info",
									"Este navegador não anexa arquivos direto no WhatsApp. Ao tocar em <b>Enviar no WhatsApp</b>, o PDF é baixado e o WhatsApp abre com a mensagem pronta: é só anexar o arquivo na conversa."
							  )
							: ""
					}
					<div class="cal-envio">
						<button type="button" class="btn-lg-primary" data-acao="enviar-whatsapp" ${
							pronto ? "data-foco" : "disabled"
						}>${iconeWhatsApp} Enviar no WhatsApp</button>
						<div class="cal-duas">
							${
								podeAnexar
									? `<button type="button" class="btn-outline" data-acao="compartilhar">${icone(
											"share-2"
									  )} Compartilhar…</button>`
									: ""
							}
							<button type="button" class="btn-outline" data-acao="baixar" ${pronto ? "" : "disabled"}>${icone(
				"download"
			)} Baixar PDF</button>
						</div>
					</div>
				</section>
				<footer>${
					falhou
						? `<button type="button" class="btn-outline" data-acao="enviar">Tentar de novo</button>`
						: ""
				}<button type="button" class="btn-outline" data-acao="fechar">Fechar</button></footer>`;
		};
		pintar(false);
		abrirPasso("dinamico");

		// O PDF é gerado antes do toque em "Enviar": o iOS recusa `navigator.share` quando há
		// um fetch demorado entre o toque e a chamada.
		const pedido = {
			inicio: r.ini,
			fim: r.fim,
			secoes: estado.filtro,
		};
		const arquivo = G
			? await G.buscarPdf("gris.api.calendario.exportar.exportar_pdf", pedido, nome)
			: null;
		if (!dlg.open) return;
		if (!arquivo || arquivo.erro)
			return pintar(false, (arquivo && arquivo.erro) || "Não foi possível gerar o PDF.");
		estado.pdf = arquivo.file;
		estado.pdfTexto = `Calendário de atividades · ${rotuloDoPeriodo()}`;
		pintar(true);
		const b = $('[data-acao="enviar-whatsapp"]', passoDinamico);
		if (b) b.focus();
	}

	async function enviarWhatsApp() {
		const G = window.GrisArquivo;
		if (!estado.pdf || !G) return;
		if (G.podeCompartilhar(estado.pdf)) {
			const r = await G.compartilhar(estado.pdf, estado.pdfTexto);
			if (r === "erro")
				aviso("error", "Não foi possível abrir o compartilhamento. Use Baixar PDF.");
			return;
		}
		G.baixar(estado.pdf);
		G.abrirWhatsApp(`${estado.pdfTexto}. O PDF segue em anexo.`);
		aviso("info", "PDF baixado. Anexe o arquivo na conversa do WhatsApp.");
	}

	/* ---------------------------------------------------------------- eventos */

	document.addEventListener("click", async (ev) => {
		fecharResultadosSeFora(ev.target);
		const el = ev.target.closest(
			"[data-acao],[data-modo],[data-atividade],[data-tipo],[data-secao],[data-resultado]"
		);
		if (!el) return;
		if (el.dataset.resultado) return abrirResultado(el.dataset.resultado, el.dataset.ini);
		if (el.dataset.modo) {
			estado.modo = el.dataset.modo;
			return desenhar();
		}
		if (el.dataset.atividade) return abrirDetalhe(el.dataset.atividade);
		if (el.dataset.tipo && estado.rascunho && dlg.contains(el)) {
			lerForm();
			estado.rascunho.tipo = el.dataset.tipo;
			if (el.dataset.tipo === "abr") estado.rascunho.todo_o_grupo = 1;
			return atualizarForm();
		}
		if (el.dataset.secao && dlg.contains(el)) {
			lerForm();
			const r = estado.rascunho,
				nome = el.dataset.secao;
			const i = r.secoes.findIndex((s) => s.secao === nome);
			if (i >= 0) r.secoes.splice(i, 1);
			else r.secoes.push({ secao: nome, visita: 0 });
			const ordem = estado.dados.secoes.map((s) => s.secao);
			r.secoes.sort((a, b) => ordem.indexOf(a.secao) - ordem.indexOf(b.secao));
			$("#cal-f-erro-secoes").hidden = true;
			atualizarForm();
			const mesmo = $(`[data-secao="${CSS.escape(nome)}"]`, passoForm);
			if (mesmo) mesmo.focus();
			return;
		}
		switch (el.dataset.acao) {
			case "anterior":
				return navegar(-1);
			case "proximo":
				return navegar(1);
			case "hoje":
				return irPara(
					estado.modo === "week"
						? estado.dados.hoje
						: estado.dados.hoje.slice(0, 8) + "01"
				);
			case "nova":
				estado.atual = null;
				return abrirForm(null);
			case "editar":
				return abrirForm(estado.atual);
			case "excluir":
				return abrirExcluir();
			case "fechar":
				return dlg.close();
			case "cancelar-form":
				return estado.rascunho && estado.rascunho.name
					? abrirDetalhe(estado.rascunho.name)
					: dlg.close();
			case "voltar-detalhe":
				return abrirDetalhe(estado.atual.name);
			case "revisar":
				return revisar(el);
			case "voltar-form":
				return abrirForm(undefined, undefined, "volta");
			case "confirmar":
				return confirmar(el);
			case "confirmar-exclusao":
				return confirmarExclusao(el);
			case "recarregar":
				dlg.close();
				await carregarAno(Number(estado.ancora.slice(0, 4)));
				return desenhar();
			case "limpar":
				estado.filtro = [];
				$("#cal-filtro-secoes").value = [];
				return desenhar();
			case "enviar":
				return abrirEnvio();
			case "enviar-whatsapp":
				return enviarWhatsApp();
			case "compartilhar":
				return window.GrisArquivo.compartilhar(estado.pdf, estado.pdfTexto);
			case "baixar":
				window.GrisArquivo.baixar(estado.pdf);
				return aviso("success", "PDF salvo nos downloads.");
		}
	});

	document.addEventListener("change", (ev) => {
		const t = ev.target;
		if (t.closest("#cal-colunas")) {
			estado.colunas = t.checked;
			return desenhar();
		}
		if (!estado.rascunho || !passoForm.contains(t)) return;
		if (t.closest("#cal-f-ini")) return limitarData();
		if (t.closest("#cal-f-fim") || t.closest("#cal-f-hi") || t.closest("#cal-f-hf"))
			return limitarHorario();
		if (t.dataset.visita === "todo") {
			estado.rascunho.todo_visita = t.checked ? 1 : 0;
			return;
		}
		if (t.closest("#cal-f-participantes")) return atualizarForm();
		if (t.closest("#cal-f-dia-inteiro") || t.closest("#cal-f-todo")) {
			lerForm();
			atualizarForm();
		}
		if (t.dataset.visita !== undefined)
			estado.rascunho.secoes[Number(t.dataset.visita)].visita = t.checked ? 1 : 0;
	});

	$("#cal-filtro-secoes").addEventListener("change", (ev) => {
		const v = ev.detail && ev.detail.value;
		estado.filtro = Array.isArray(v) ? v : [];
		desenhar();
	});

	/* ---- busca: lista de atividades de qualquer mês ---- */

	const caixaBusca = $("#cal-busca");
	const listaResultados = $("#cal-busca-resultados");
	let espera,
		pedidoAtual = 0;

	function fecharResultados() {
		listaResultados.hidden = true;
		caixaBusca.setAttribute("aria-expanded", "false");
	}

	function fecharResultadosSeFora(alvo) {
		if (!listaResultados.hidden && !alvo.closest(".cal-busca-area")) fecharResultados();
	}

	function linhaResultado(a) {
		const d = D(a.ini);
		const outroAno = d.getFullYear() !== D(estado.dados.hoje).getFullYear();
		return `<button type="button" class="cal-resultado" role="option" data-resultado="${esc(
			a.name
		)}" data-ini="${esc(a.ini)}">
			<span class="cal-dia"><b>${d.getDate()}</b><small>${MESES_CURTOS[d.getMonth()]}${
			outroAno ? ` ${d.getFullYear()}` : ""
		}</small></span>
			<span class="cal-linha__texto"><b>${esc(a.titulo)}</b><small>${esc(a.quando)} · ${esc(
			resumoSecoes(a, 2)
		)}</small></span>
		</button>`;
	}

	async function buscar(termo) {
		const meu = ++pedidoAtual;
		listaResultados.hidden = false;
		caixaBusca.setAttribute("aria-expanded", "true");
		listaResultados.innerHTML = `<p class="cal-nada">Buscando…</p>`;
		const r = await chamar("gris.api.calendario.atividades.buscar_atividades", { termo });
		if (meu !== pedidoAtual) return;
		if (!r.ok) {
			listaResultados.innerHTML = `<p class="cal-nada">${esc(r.erro)}</p>`;
			return;
		}
		listaResultados.innerHTML = r.dados.length
			? r.dados.map(linhaResultado).join("")
			: `<p class="cal-nada">Nenhuma atividade com esse nome.</p>`;
	}

	async function abrirResultado(nome, ini) {
		fecharResultados();
		await irPara(estado.modo === "week" ? ini : `${ini.slice(0, 8)}01`);
		abrirDetalhe(nome);
	}

	caixaBusca.addEventListener("input", () => {
		clearTimeout(espera);
		const termo = caixaBusca.value.trim();
		if (termo.length < 2) {
			pedidoAtual++;
			return fecharResultados();
		}
		espera = setTimeout(() => buscar(termo), 200);
	});
	caixaBusca.addEventListener("focus", () => {
		if (caixaBusca.value.trim().length >= 2 && listaResultados.innerHTML) {
			listaResultados.hidden = false;
			caixaBusca.setAttribute("aria-expanded", "true");
		}
	});
	caixaBusca.addEventListener("keydown", (ev) => {
		if (ev.key === "Escape") fecharResultados();
		if (ev.key === "ArrowDown" && !listaResultados.hidden) {
			const primeiro = $(".cal-resultado", listaResultados);
			if (primeiro) {
				ev.preventDefault();
				primeiro.focus();
			}
		}
	});
	listaResultados.addEventListener("keydown", (ev) => {
		const itens = $$(".cal-resultado", listaResultados);
		const i = itens.indexOf(document.activeElement);
		if (ev.key === "ArrowDown" && i < itens.length - 1) {
			ev.preventDefault();
			itens[i + 1].focus();
		} else if (ev.key === "ArrowUp") {
			ev.preventDefault();
			(i > 0 ? itens[i - 1] : caixaBusca).focus();
		} else if (ev.key === "Escape") {
			fecharResultados();
			caixaBusca.focus();
		}
	});

	// Esc com o calendário de um datepicker aberto fecha só o datepicker, não o diálogo
	// (fechar o diálogo jogaria fora o formulário preenchido).
	dlg.addEventListener("cancel", (ev) => {
		if (listaEnderecos && listaEnderecos.matches(":popover-open")) {
			ev.preventDefault();
			fecharSugestoes();
			return;
		}
		const aberto = $$(".datepicker, .timepicker", dlg).find((d) => {
			const pop = $("[data-datepicker-popover], [data-timepicker-popover]", d);
			return pop && (pop.matches(":popover-open") || (!pop.hidden && pop.offsetParent));
		});
		if (aberto) {
			ev.preventDefault();
			if (typeof aberto.close === "function") aberto.close();
		}
	});

	/* ---- endereço: sugestões do Google pelo proxy do servidor ---- */

	const campoEndereco = $("#cal-f-endereco");
	const listaEnderecos = $("#cal-f-endereco-lista");
	const novaSessao = () =>
		window.crypto && crypto.randomUUID
			? crypto.randomUUID()
			: `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
	let sessaoMaps = novaSessao(),
		esperaEndereco,
		pedidoEndereco = 0;

	function mostrarEnderecoEscolhido() {
		const alvo = $("#cal-f-endereco-escolhido");
		const e = estado.rascunho && estado.rascunho.endereco;
		const noMapa = e && e.place_id && e.lat !== null;
		alvo.hidden = !noMapa;
		alvo.innerHTML = noMapa
			? `${icone("map-pin-check")}<span>No mapa${
					e.cidade ? ` · ${esc([e.cidade, e.uf].filter(Boolean).join(" – "))}` : ""
			  }. A distância da sede é calculada ao salvar.</span>`
			: "";
	}

	// Abre embaixo do campo; sem espaço embaixo e com mais em cima, abre em cima.
	function posicionarSugestoes() {
		const r = campoEndereco.getBoundingClientRect();
		const abaixo = window.innerHeight - r.bottom - 12;
		const acima = r.top - 12;
		const emCima = abaixo < 200 && acima > abaixo;
		const altura = Math.min(288, emCima ? acima : abaixo);
		Object.assign(listaEnderecos.style, {
			top: emCima ? "auto" : `${r.bottom + 4}px`,
			bottom: emCima ? `${window.innerHeight - r.top + 4}px` : "auto",
			left: `${r.left}px`,
			width: `${r.width}px`,
			maxHeight: `${Math.max(altura, 120)}px`,
		});
	}

	function abrirSugestoes(html) {
		listaEnderecos.innerHTML = html;
		posicionarSugestoes();
		if (!listaEnderecos.matches(":popover-open")) listaEnderecos.showPopover();
		campoEndereco.setAttribute("aria-expanded", "true");
	}

	function fecharSugestoes() {
		if (listaEnderecos && listaEnderecos.matches(":popover-open"))
			listaEnderecos.hidePopover();
		if (campoEndereco) campoEndereco.setAttribute("aria-expanded", "false");
	}

	async function sugerirEnderecos(texto) {
		const meu = ++pedidoEndereco;
		abrirSugestoes(`<p class="cal-nada">Buscando…</p>`);
		const r = await consultar("gris.api.atividades.mapas.sugerir_enderecos", {
			texto,
			sessao: sessaoMaps,
		});
		if (meu !== pedidoEndereco) return;
		const dados = r.ok ? r.dados : null;
		if (!dados || !dados.ok) {
			const erro = (dados && dados.erro) || r.erro || "Não foi possível buscar agora.";
			return abrirSugestoes(
				`<p class="cal-nada">${esc(erro)} O texto digitado fica como endereço.</p>`
			);
		}
		if (!dados.sugestoes.length)
			return abrirSugestoes(
				`<p class="cal-nada">Nada encontrado. O texto digitado fica como endereço.</p>`
			);
		abrirSugestoes(
			dados.sugestoes
				.map(
					(s) =>
						`<button type="button" class="cal-sugestao" role="option" data-lugar="${esc(
							s.place_id
						)}">${icone("map-pin")}<span><b>${esc(s.titulo)}</b><small>${esc(
							s.detalhe
						)}</small></span></button>`
				)
				.join("") + `<p class="cal-sugestoes__google">powered by Google</p>`
		);
	}

	async function escolherLugar(placeId) {
		fecharSugestoes();
		campoEndereco.disabled = true;
		const r = await consultar("gris.api.atividades.mapas.detalhar_endereco", {
			place_id: placeId,
			sessao: sessaoMaps,
		});
		campoEndereco.disabled = false;
		sessaoMaps = novaSessao(); // a sessão do Google termina no detalhe
		const dados = r.ok ? r.dados : null;
		if (!dados || !dados.ok) {
			campoEndereco.focus();
			return aviso("error", (dados && dados.erro) || r.erro);
		}
		const l = dados.lugar;
		estado.rascunho.endereco = {
			texto: l.endereco,
			cidade: l.cidade,
			uf: l.uf,
			place_id: l.place_id,
			lat: l.latitude,
			lng: l.longitude,
		};
		campoEndereco.value = l.endereco;
		const local = $("#cal-f-local");
		if (!local.value.trim() && l.nome) local.value = l.nome.slice(0, 140);
		mostrarEnderecoEscolhido();
		campoEndereco.focus();
	}

	if (listaEnderecos) {
		campoEndereco.addEventListener("input", () => {
			clearTimeout(esperaEndereco);
			if (estado.rascunho) {
				estado.rascunho.endereco = enderecoVazio(campoEndereco.value.trim());
				mostrarEnderecoEscolhido();
			}
			const texto = campoEndereco.value.trim();
			if (texto.length < 3) {
				pedidoEndereco++;
				return fecharSugestoes();
			}
			esperaEndereco = setTimeout(() => sugerirEnderecos(texto), 300);
		});
		campoEndereco.addEventListener("keydown", (ev) => {
			if (ev.key === "ArrowDown" && listaEnderecos.matches(":popover-open")) {
				const primeiro = $(".cal-sugestao", listaEnderecos);
				if (primeiro) {
					ev.preventDefault();
					primeiro.focus();
				}
			}
		});
		listaEnderecos.addEventListener("keydown", (ev) => {
			const itens = $$(".cal-sugestao", listaEnderecos);
			const i = itens.indexOf(document.activeElement);
			if (ev.key === "ArrowDown" && i < itens.length - 1) {
				ev.preventDefault();
				itens[i + 1].focus();
			} else if (ev.key === "ArrowUp") {
				ev.preventDefault();
				(i > 0 ? itens[i - 1] : campoEndereco).focus();
			}
		});
		listaEnderecos.addEventListener("click", (ev) => {
			const item = ev.target.closest("[data-lugar]");
			if (item) escolherLugar(item.dataset.lugar);
		});
		document.addEventListener("pointerdown", (ev) => {
			if (!ev.target.closest("#cal-f-endereco-lista, #cal-f-endereco")) fecharSugestoes();
		});
		// Rolar o diálogo leva a lista junto com o campo; fora da área visível, ela fecha.
		dlg.addEventListener(
			"scroll",
			() => {
				if (!listaEnderecos.matches(":popover-open")) return;
				// O <dialog> mede 0 de altura: a área visível é a da caixa.
				const caixa = $(".cal-dlg__caixa", dlg).getBoundingClientRect();
				const campo = campoEndereco.getBoundingClientRect();
				if (campo.bottom < caixa.top || campo.top > caixa.bottom) fecharSugestoes();
				else posicionarSugestoes();
			},
			true
		);
		window.addEventListener("resize", fecharSugestoes);
		dlg.addEventListener("close", fecharSugestoes);
	}

	cal.addEventListener("gris:calendar:event-click", (ev) => {
		const id = String((ev.detail && ev.detail.id) || "");
		if (id && !id.startsWith("feriado-")) abrirDetalhe(id.split("::")[0]);
	});
	cal.addEventListener("gris:calendar:day-click", (ev) => {
		if (!podeEditar() || !ev.detail || !ev.detail.date) return;
		estado.atual = null;
		abrirForm(null, ev.detail.date);
	});

	if (cal.dataset.calendarInitialized === "true") desenhar();
	else {
		cal.addEventListener("basecoat:initialized", desenhar, { once: true });
		desenhar();
	}
})();
