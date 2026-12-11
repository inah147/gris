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
