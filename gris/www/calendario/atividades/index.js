/* Lista de atividades abertas: uma linha por atividade, filtros na própria página.

   Os dados vêm prontos do servidor (uma consulta por fonte); aqui só se filtra e desenha. */
(() => {
	const fonte = document.getElementById("atvs-dados");
	if (!fonte) return;

	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const maiuscula = (t) => t.charAt(0).toUpperCase() + t.slice(1);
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
	const SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
	const RAMO_COR = {
		filhotes: "var(--ramo-filhotes)",
		lobinho: "var(--ramo-lobinho)",
		escoteiro: "var(--ramo-escoteiro)",
		senior: "var(--ramo-senior)",
		pioneiro: "var(--ramo-pioneiro)",
	};

	// Escapa também aspas: o texto vai parar em atributos.
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const D = (iso) => new Date(`${iso}T12:00:00`);
	const semAcento = (t) =>
		String(t || "")
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "");

	const dados = JSON.parse(fonte.textContent);
	const estado = { rapido: "todas", secao: "", mes: "", busca: "" };

	const corDaSecao = (nome) => {
		const s = dados.secoes.find((x) => x.secao === nome);
		const slug = s && s.ramo_slug;
		return Object.prototype.hasOwnProperty.call(RAMO_COR, slug)
			? RAMO_COR[slug]
			: "var(--muted-foreground)";
	};

	const TITULO_DA_COBRANCA = {
		Rascunho: "Cobrança em rascunho",
		Agendado: "Cobrança agendada",
		Recebendo: "Cobrança aberta",
		Encerrado: "Cobrança encerrada",
		Finalizado: "Cobrança finalizada",
	};
	const RAPIDOS = [
		{ chave: "todas", rotulo: "Todas", teste: () => true },
		{
			chave: "cobranca",
			rotulo: "Cobrança aberta",
			teste: (a) => a.cobranca_status === "Recebendo",
		},
		{ chave: "pendentes", rotulo: "Com pendências", teste: (a) => a.pendencias.length > 0 },
		{ chave: "minhas", rotulo: "Que eu coordeno", teste: (a) => a.coordeno },
	];

	function rapidosVisiveis() {
		return RAPIDOS.filter((r) => {
			if (r.chave === "minhas") return dados.coordena_alguma;
			if (r.chave === "todas") return true;
			return dados.atividades.some(r.teste);
		});
	}

	function passaNosCampos(a) {
		if (estado.secao && !a.todo_o_grupo && !a.secoes.some((s) => s.secao === estado.secao))
			return false;
		// Mês: a atividade começa no mês ou ainda está acontecendo nele.
		if (estado.mes && !(a.ini.slice(0, 7) <= estado.mes && a.fim.slice(0, 7) >= estado.mes))
			return false;
		if (estado.busca && !semAcento(`${a.titulo} ${a.local}`).includes(semAcento(estado.busca)))
			return false;
		return true;
	}

	function visiveis() {
		const r = RAPIDOS.find((x) => x.chave === estado.rapido) || RAPIDOS[0];
		return dados.atividades.filter((a) => r.teste(a) && passaNosCampos(a));
	}

	function desenharChips() {
		const base = dados.atividades.filter(passaNosCampos);
		$("#atvs-chips").innerHTML = rapidosVisiveis()
			.map((r) => {
				const n = base.filter(r.teste).length;
				return `<button type="button" class="atvs-chip" data-rapido="${
					r.chave
				}" aria-pressed="${estado.rapido === r.chave}">${esc(
					r.rotulo
				)}<span class="atvs-chip__n">${n}</span></button>`;
			})
			.join("");
	}

	const secoesDaLinha = (a) =>
		a.todo_o_grupo
			? `<span class="atvs-secao">${icone("users-round")}Todo o grupo</span>`
			: a.secoes
					.map(
						(s) =>
							`<span class="atvs-secao"><span class="atvs-bolinha" style="--cor:${corDaSecao(
								s.secao
							)}"></span>${esc(s.secao)}</span>`
					)
					.join("");

	function selos(a) {
		const itens = [];
		// Nível e público são dado descritivo: selo neutro, só quando foge do padrão.
		if (a.publico === "Adultos")
			itens.push(`<span class="badge atvs-selo">Para adultos</span>`);
		if (a.nivel && a.nivel !== "Local")
			itens.push(`<span class="badge atvs-selo">${esc(a.nivel)}</span>`);
		if (a.tem_cobranca)
			itens.push(
				`<span class="badge atvs-selo atvs-selo--cobranca">${icone("wallet")}${esc(
					Object.prototype.hasOwnProperty.call(TITULO_DA_COBRANCA, a.cobranca_status)
						? TITULO_DA_COBRANCA[a.cobranca_status]
						: "Cobrança pelo Gris"
				)}</span>`
			);
		const info = [];
		if (a.participantes && a.participantes.total)
			info.push(
				`${a.participantes.total} ${
					a.participantes.total === 1 ? "participante" : "participantes"
				}`
			);
		return `${itens.length ? `<span class="atvs-selos">${itens.join("")}</span>` : ""}${
			info.length ? `<span class="atvs-info">${esc(info.join(" · "))}</span>` : ""
		}${
			a.pendencias.length
				? `<span class="atvs-pendencia">${icone("circle-alert")}${esc(
						a.pendencias.join(" · ")
				  )}</span>`
				: ""
		}`;
	}

	function linha(a) {
		// Atividade em andamento aparece com a data de hoje no bloco do dia.
		const dia = a.ini < dados.hoje ? dados.hoje : a.ini;
		const d = D(dia);
		const onde = a.local || (a.endereco && a.endereco.texto) || "";
		return `<a class="atvs-linha" href="/calendario/atividades/${encodeURIComponent(a.name)}">
			<span class="atvs-dia" aria-hidden="true"><b>${d.getDate()}</b><small>${
			SEMANA[d.getDay()]
		}</small></span>
			<span class="atvs-linha__texto">
				<b class="atvs-linha__titulo">${esc(a.titulo)}${
			a.coordeno ? `<span class="atvs-voce">você coordena</span>` : ""
		}</b>
				<span class="atvs-meta"><span class="atvs-meta__item">${icone("clock")}<span>${esc(
			a.quando
		)}</span></span>${
			onde
				? `<span class="atvs-meta__item">${icone("map-pin")}<span>${esc(
						onde
				  )}</span></span>`
				: ""
		}</span>
				<span class="atvs-secoes">${secoesDaLinha(a)}</span>
			</span>
			<span class="atvs-lado">${selos(a)}</span>
			${icone("chevron-right")}
		</a>`;
	}

	function vazio() {
		const filtrando =
			estado.rapido !== "todas" || estado.secao || estado.mes || estado.busca.trim();
		if (filtrando)
			return `<section class="empty atvs-vazio">
				<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-search.png" alt="" class="empty-image empty-image--md"></div>
				<h2>Nenhuma atividade com esses filtros</h2>
				<p>Tire algum filtro ou busque por outro nome.</p>
				<div class="empty-actions"><button type="button" class="btn-outline" data-acao="limpar">Limpar filtros</button></div>
			</section>`;
		return `<section class="empty atvs-vazio">
			<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-sad.png" alt="" class="empty-image empty-image--md"></div>
			<h2>Nenhuma atividade aberta</h2>
			<p>Quando alguém marcar uma atividade no calendário, ela aparece aqui com tudo o que precisa para sair.</p>
			${
				dados.pode_criar
					? `<div class="empty-actions"><a class="btn-primary" href="/calendario?nova=1">${icone(
							"plus"
					  )} Nova atividade</a></div>`
					: ""
			}
		</section>`;
	}

	function desenhar() {
		desenharChips();
		const lista = visiveis();
		const alvo = $("#atvs-lista");
		alvo.classList.toggle("atvs-lista--vazia", !lista.length);
		if (!lista.length) {
			alvo.innerHTML = vazio();
			return;
		}
		let mesAtual = "";
		alvo.innerHTML = lista
			.map((a) => {
				const dia = a.ini < dados.hoje ? dados.hoje : a.ini;
				const mes = dia.slice(0, 7);
				let cabeca = "";
				if (mes !== mesAtual) {
					mesAtual = mes;
					const d = D(dia);
					cabeca = `<h2 class="atvs-mes">${esc(
						`${maiuscula(MESES[d.getMonth()])} de ${d.getFullYear()}`
					)}</h2>`;
				}
				return cabeca + linha(a);
			})
			.join("");
	}

	document.addEventListener("click", (ev) => {
		const el = ev.target.closest("[data-rapido],[data-acao]");
		if (!el) return;
		if (el.dataset.rapido) {
			estado.rapido = el.dataset.rapido;
			return desenhar();
		}
		if (el.dataset.acao === "limpar") {
			Object.assign(estado, { rapido: "todas", secao: "", mes: "", busca: "" });
			$("#atvs-busca").value = "";
			["#atvs-secao", "#atvs-mes"].forEach((sel) => {
				const s = $(sel);
				if (s && "value" in s) s.value = "";
			});
			desenhar();
		}
	});

	const lerSelect = (ev) => {
		const v = ev.detail && ev.detail.value !== undefined ? ev.detail.value : ev.target.value;
		return Array.isArray(v) ? v[0] || "" : v || "";
	};
	$("#atvs-secao").addEventListener("change", (ev) => {
		estado.secao = lerSelect(ev);
		desenhar();
	});
	$("#atvs-mes").addEventListener("change", (ev) => {
		estado.mes = lerSelect(ev);
		desenhar();
	});
	let espera;
	$("#atvs-busca").addEventListener("input", (ev) => {
		clearTimeout(espera);
		espera = setTimeout(() => {
			estado.busca = ev.target.value;
			desenhar();
		}, 150);
	});

	desenhar();
})();
