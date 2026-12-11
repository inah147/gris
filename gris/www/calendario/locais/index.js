/* Lista de locais de atividade: filtros e busca na própria página; "Novo local" em diálogo.

   Os dados vêm prontos do servidor (contagens agregadas); aqui só se filtra e desenha. */
(() => {
	const fonte = document.getElementById("lcls-dados");
	if (!fonte) return;

	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const semAcento = (t) =>
		String(t || "")
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "");

	const dados = JSON.parse(fonte.textContent);
	const estado = { rapido: "todos", busca: "" };

	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, description: texto, duration: 4500 } },
			})
		);
	}

	const precisaDeVisita = (l) => l.visita.estado !== "ok";
	const RAPIDOS = [
		{ chave: "todos", rotulo: "Todos", teste: () => true, conta: true },
		{ chave: "Particular", rotulo: "Particular", teste: (l) => l.tipo === "Particular" },
		{ chave: "Público", rotulo: "Público", teste: (l) => l.tipo === "Público" },
		{ chave: "visita", rotulo: "Precisa de visita", teste: precisaDeVisita, conta: true },
	];

	function desenharChips() {
		const alvo = $("#lcls-chips");
		const visiveis = RAPIDOS.filter((r) => r.chave === "todos" || dados.locais.some(r.teste));
		alvo.innerHTML =
			visiveis.length > 1
				? visiveis
						.map(
							(r) =>
								`<button type="button" class="lcls-chip" data-rapido="${esc(
									r.chave
								)}" aria-pressed="${String(estado.rapido === r.chave)}">${esc(
									r.rotulo
								)}${
									r.conta
										? ` <span class="lcls-chip__n">· ${
												dados.locais.filter(r.teste).length
										  }</span>`
										: ""
								}</button>`
						)
						.join("")
				: "";
	}

	function filtrados() {
		const rapido = RAPIDOS.find((r) => r.chave === estado.rapido) || RAPIDOS[0];
		const termo = semAcento(estado.busca.trim());
		return dados.locais.filter(
			(l) =>
				rapido.teste(l) &&
				(!termo || semAcento(`${l.nome} ${l.cidade} ${l.endereco}`).includes(termo))
		);
	}

	const selo = (v) =>
		`<span class="lcl-selo lcl-selo--${esc(v.estado)}">${icone(
			v.estado === "ok"
				? "clipboard-check"
				: v.estado === "sem"
				? "clipboard-x"
				: "clipboard-clock"
		)}${esc(v.texto)}</span>`;

	function linha(l) {
		const n = Number(l.atividades);
		const atividades = n === 1 ? "1 atividade" : `${n} atividades`;
		return `<a class="lcls-linha" href="${esc(l.url)}">
			<span class="lcls-local">
				<span class="lcl-tile" aria-hidden="true">${icone(l.tipo === "Público" ? "trees" : "tent")}</span>
				<span class="lcls-local__texto"><b>${esc(l.nome)}</b><small>${esc(
			l.cidade || l.endereco || "Sem endereço"
		)}</small></span>
			</span>
			<span class="lcls-tipo">${esc(l.tipo || "—")}</span>
			<span class="lcls-visita">${selo(l.visita)}${
			l.visita_em_andamento
				? `<span class="lcls-andamento">${icone("pencil")}Visita em andamento</span>`
				: ""
		}</span>
			<span class="lcls-num" aria-label="${esc(atividades)}"><b>${n}</b><small> ${
			n === 1 ? "atividade" : "atividades"
		}</small></span>
			<span class="lcls-ir" aria-hidden="true">${icone("chevron-right")}</span>
		</a>`;
	}

	function vazio() {
		if (dados.locais.length)
			return `<section class="empty lcls-vazio">
				<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-search.png" alt="" class="empty-image empty-image--md"></div>
				<h2>Nenhum local encontrado</h2>
				<p>Nada com esse filtro ou busca.</p>
				<div class="empty-actions"><button type="button" class="btn-outline" data-acao="limpar">Limpar filtros</button></div>
			</section>`;
		return `<section class="empty lcls-vazio">
			<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-sad.png" alt="" class="empty-image empty-image--md"></div>
			<h2>Nenhum local salvo ainda</h2>
			<p>Salve os lugares bons para acampar ou fazer atividade, com contatos e visitas técnicas, para quem for depois não depender da memória de ninguém.</p>
			${
				dados.pode_editar
					? `<div class="empty-actions"><button type="button" class="btn-primary" data-acao="novo">${icone(
							"plus"
					  )} Novo local</button></div>`
					: ""
			}
		</section>`;
	}

	function desenhar() {
		const lista = filtrados();
		const alvo = $("#lcls-lista");
		alvo.classList.toggle("lcls-lista--vazia", !lista.length);
		alvo.innerHTML = lista.length
			? `<div class="lcls-cab" aria-hidden="true"><span>Local</span><span>Tipo</span><span>Última visita técnica</span><span>Atividades</span><span></span></div>${lista
					.map(linha)
					.join("")}`
			: vazio();
	}

	document.addEventListener("click", (ev) => {
		const chip = ev.target.closest("[data-rapido]");
		if (chip) {
			estado.rapido = chip.dataset.rapido;
			desenharChips();
			return desenhar();
		}
		const acao = ev.target.closest("[data-acao]");
		if (!acao) return;
		if (acao.dataset.acao === "novo")
			return window.GrisFormLocal.abrir({ google: dados.busca_de_endereco, aviso });
		if (acao.dataset.acao === "limpar") {
			estado.rapido = "todos";
			estado.busca = "";
			$("#lcls-busca").value = "";
			desenharChips();
			desenhar();
		}
	});
	$("#lcls-busca").addEventListener("input", (ev) => {
		estado.busca = ev.target.value;
		desenhar();
	});

	desenharChips();
	desenhar();
	if (new URLSearchParams(window.location.search).get("novo") === "1" && dados.pode_editar)
		window.GrisFormLocal.abrir({ google: dados.busca_de_endereco, aviso });
})();
