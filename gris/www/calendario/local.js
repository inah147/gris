/* Detalhe do local de atividade: abas na URL, Editar em diálogo e "Fazer/Atualizar visita
   técnica" (o servidor retoma o rascunho que existir ou cria a visita nova). */
(() => {
	const fonte = document.getElementById("lcl-dados");
	if (!fonte) return;

	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));
	const dados = JSON.parse(fonte.textContent);
	const local = dados.local;

	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, description: texto, duration: 4500 } },
			})
		);
	}

	async function chamar(metodo, corpo) {
		try {
			const r = await fetch(`/api/method/${metodo}`, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify(corpo || {}),
			});
			const json = await r.json().catch(() => null);
			if (!r.ok) {
				let texto =
					r.status === 403
						? "Você não tem permissão para isso."
						: "Não foi possível falar com o servidor.";
				try {
					const msgs = JSON.parse(json._server_messages).map(
						(m) => JSON.parse(m).message
					);
					texto =
						new DOMParser().parseFromString(msgs.join(" "), "text/html").body
							.textContent || texto;
				} catch (_) {
					/* fica a mensagem genérica */
				}
				return { ok: false, mensagem: texto };
			}
			return json.message;
		} catch (_) {
			return { ok: false, mensagem: "Sem conexão. Confira a internet e tente de novo." };
		}
	}

	/* ---------------------------------------------------------------- abas */

	// Troca à mão (o tabs.js do Basecoat pode não ter iniciado) e guarda a aba na URL.
	$$('#lcl-abas [role="tab"]').forEach((tab) =>
		tab.addEventListener("click", () => {
			$$('#lcl-abas [role="tab"]').forEach((t) =>
				t.setAttribute("aria-selected", String(t === tab))
			);
			$$("#lcl-abas [role=tabpanel]").forEach((p) => {
				p.hidden = p.id !== tab.getAttribute("aria-controls");
			});
			const url = new URL(window.location.href);
			if (tab.dataset.aba === "dados") url.searchParams.delete("aba");
			else url.searchParams.set("aba", tab.dataset.aba);
			window.history.replaceState(null, "", url);
		})
	);

	// "Ver todas as N fotos" troca de aba sem recarregar.
	document.addEventListener("click", (ev) => {
		const link = ev.target.closest("[data-ir-aba]");
		if (!link) return;
		const tab = $(`#lcl-aba-${CSS.escape(link.dataset.irAba)}`);
		if (!tab) return;
		ev.preventDefault();
		tab.click();
		tab.focus();
		tab.scrollIntoView({ block: "nearest" });
	});

	/* ---------------------------------------------------------------- aba Fotos */

	// Filtros só escondem: o carrossel pega as fotos visíveis do grupo tocado.
	const painelFotos = $("#lcl-fotos");
	if (painelFotos) {
		const filtro = { item: "", soUltima: false };
		const plural = (n) => `${n} ${n === 1 ? "foto" : "fotos"}`;

		const aplicarFiltros = () => {
			let total = 0;
			let gruposVisiveis = 0;
			$$("[data-grupo]", painelFotos).forEach((grupo) => {
				let n = 0;
				$$("li[data-atual]", grupo).forEach((li) => {
					const mostra = !filtro.soUltima || li.dataset.atual === "1";
					li.hidden = !mostra;
					if (mostra) n += 1;
				});
				total += n;
				const chave = grupo.dataset.grupo;
				const conta = $(`[data-conta-item="${CSS.escape(chave)}"]`, painelFotos);
				if (conta) conta.textContent = `· ${n}`;
				const chip = conta && conta.closest("[data-filtro-item]");
				if (chip) chip.hidden = n === 0;
				$("[data-conta-grupo]", grupo).textContent = plural(n);
				grupo.hidden = n === 0 || (filtro.item !== "" && filtro.item !== chave);
				if (!grupo.hidden) gruposVisiveis += 1;
			});
			const todas = $('[data-conta-item=""]', painelFotos);
			if (todas) todas.textContent = `· ${total}`;
			const nota = $("[data-sem-fotos-na-ultima]", painelFotos);
			if (nota) nota.hidden = gruposVisiveis > 0;
		};

		painelFotos.addEventListener("click", (ev) => {
			const chip = ev.target.closest("[data-filtro-item]");
			if (chip) {
				filtro.item = chip.dataset.filtroItem;
				$$("[data-filtro-item]", painelFotos).forEach((c) =>
					c.setAttribute("aria-pressed", String(c === chip))
				);
				return aplicarFiltros();
			}
			const visitas = ev.target.closest("[data-filtro-visitas]");
			if (visitas) {
				filtro.soUltima = visitas.dataset.filtroVisitas === "ultima";
				$$("[data-filtro-visitas]", painelFotos).forEach((b) =>
					b.setAttribute("aria-pressed", String(b === visitas))
				);
				// O item escolhido pode ficar sem foto: volta para Todas.
				const chipAtual = $(
					`[data-filtro-item="${CSS.escape(filtro.item)}"]`,
					painelFotos
				);
				aplicarFiltros();
				if (chipAtual && chipAtual.hidden) $('[data-filtro-item=""]', painelFotos).click();
			}
		});
	}

	/* ---------------------------------------------------------------- ações */

	async function iniciarVisita(botao) {
		botao.disabled = true;
		const r = await chamar("gris.api.atividades.visitas.iniciar_visita", {
			local: local.name,
		});
		if (!r || !r.ok) {
			botao.disabled = false;
			return aviso("error", (r && r.mensagem) || "Não foi possível abrir a visita.");
		}
		window.location.href = r.url;
	}

	async function copiarEndereco() {
		try {
			await navigator.clipboard.writeText(
				[local.nome, local.endereco.texto].filter(Boolean).join(" · ")
			);
			aviso("success", "Endereço copiado.");
		} catch (_) {
			aviso("error", "Não foi possível copiar. Selecione o endereço e copie à mão.");
		}
	}

	document.addEventListener("click", (ev) => {
		const el = ev.target.closest("[data-acao]");
		if (!el) return;
		switch (el.dataset.acao) {
			case "editar":
				return window.GrisFormLocal.abrir({
					local,
					google: dados.busca_de_endereco,
					aviso,
				});
			case "visita":
				return iniciarVisita(el);
			case "copiar-endereco":
				return copiarEndereco();
		}
	});

	try {
		const salvo = sessionStorage.getItem("lcl-salvo");
		if (salvo) {
			sessionStorage.removeItem("lcl-salvo");
			aviso("success", salvo === "novo" ? "Local criado." : "Local salvo.");
		}
		if (sessionStorage.getItem("lcl-visita-concluida")) {
			sessionStorage.removeItem("lcl-visita-concluida");
			aviso("success", "Visita técnica concluída.");
		}
	} catch (_) {
		/* sem sessionStorage: sem aviso */
	}
})();
