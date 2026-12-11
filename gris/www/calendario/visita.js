/* Visita técnica no celular: 5 passos, gravação automática e fotos.

   - Cada resposta vai para `pendentes` e é gravada 800 ms depois (`salvar_visita`), uma
     gravação por vez, com o `modified` da última: se outro aparelho gravou no meio, o
     servidor devolve `conflito` e nada é sobrescrito.
   - Sem sinal (comum no local), o que falta gravar fica no localStorage deste aparelho e é
     enviado quando a conexão volta, inclusive depois de recarregar a página.
   - O passo atual fica na URL (`passo=`): recarregar volta para o mesmo lugar.
   - Fotos sobem pelo file-upload do design system (`receber_foto`); legenda e item são
     gravados por foto. */
(() => {
	const fonte = document.getElementById("vst-dados");
	const raiz = document.getElementById("vst");
	if (!fonte || !raiz) return;

	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const API = "/api/method/gris.api.atividades.visitas.";
	const PASSOS = 5;
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const $ = (sel, r = document) => r.querySelector(sel);
	const $$ = (sel, r = document) => Array.from(r.querySelectorAll(sel));

	const dados = JSON.parse(fonte.textContent);
	const visita = dados.visita;
	const CHAVE_LOCAL = `gris:visita:${visita.name}`;

	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, description: texto, duration: 4500 } },
			})
		);
	}

	async function chamar(metodo, corpo) {
		let r;
		try {
			r = await fetch(API + metodo, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify(corpo || {}),
			});
		} catch (_) {
			return { ok: false, rede: true, mensagem: "Sem conexão." };
		}
		const json = await r.json().catch(() => null);
		if (!r.ok) {
			let texto =
				r.status === 403
					? "Você não tem permissão para isso."
					: "Não foi possível gravar.";
			try {
				const msgs = JSON.parse(json._server_messages).map((m) => JSON.parse(m).message);
				texto =
					new DOMParser().parseFromString(msgs.join(" "), "text/html").body
						.textContent || texto;
			} catch (_) {
				/* fica a mensagem genérica */
			}
			// 5xx e gateway: trata como rede (tenta de novo); 4xx é recusa de verdade.
			return { ok: false, rede: r.status >= 500, mensagem: texto };
		}
		return (json && json.message) || { ok: false, mensagem: "Resposta vazia do servidor." };
	}

	/* ---------------------------------------------------------------- estado */

	const valores = { ...visita.respostas };
	let pendentes = {};
	let versao = visita.modified;
	let espera = null;
	let gravando = null; // promessa da gravação em curso
	let tentarDeNovo = null;
	let travada = false; // conflito ou concluída: não grava mais nada

	function guardarNoAparelho() {
		try {
			if (Object.keys(pendentes).length)
				localStorage.setItem(CHAVE_LOCAL, JSON.stringify({ pendentes, versao }));
			else localStorage.removeItem(CHAVE_LOCAL);
		} catch (_) {
			/* sem localStorage (modo privado): só não guarda offline */
		}
	}

	const salvo = $("#vst-salvo");
	function status(tipo, texto) {
		const icones = {
			ok: "cloud-check",
			salvando: "loader-circle",
			offline: "cloud-off",
			erro: "triangle-alert",
		};
		salvo.className = `vst-salvo vst-salvo--${tipo}`;
		salvo.innerHTML = `${icone(icones[tipo] || "cloud-check")}<span>${esc(texto)}</span>`;
	}

	function marcar(campo, valor) {
		if (travada) return;
		valores[campo] = valor;
		pendentes[campo] = valor;
		guardarNoAparelho();
		status("salvando", "Salvando…");
		clearTimeout(espera);
		espera = setTimeout(gravar, 800);
	}

	function gravar() {
		clearTimeout(espera);
		clearTimeout(tentarDeNovo);
		if (gravando || travada) return gravando;
		if (!Object.keys(pendentes).length) return Promise.resolve(true);
		const enviando = { ...pendentes };
		gravando = (async () => {
			const r = await chamar("salvar_visita", {
				name: visita.name,
				campos: enviando,
				modified: versao,
			});
			gravando = null;
			if (r.ok) {
				versao = r.modified;
				// Só sai de `pendentes` o que não mudou enquanto a gravação ia.
				Object.keys(enviando).forEach((c) => {
					if (pendentes[c] === enviando[c]) delete pendentes[c];
				});
				guardarNoAparelho();
				if (Object.keys(pendentes).length) return gravar();
				status("ok", `Salvo às ${r.salvo_em}`);
				return true;
			}
			if (r.conflito || r.codigo === "concluida") {
				travar(r.mensagem, !!r.conflito);
				return false;
			}
			if (r.rede) {
				status("offline", "Sem conexão: guardado neste aparelho");
				tentarDeNovo = setTimeout(gravar, 8000);
				return false;
			}
			status("erro", "Não salvo");
			aviso("error", r.mensagem);
			return false;
		})();
		return gravando;
	}

	function travar(mensagem, conflito) {
		travada = true;
		clearTimeout(espera);
		clearTimeout(tentarDeNovo);
		status("erro", conflito ? "Alterada em outro aparelho" : "Visita concluída");
		$$("input, textarea, button", raiz).forEach((el) => {
			if (!el.closest(".vst-topo") && !el.closest(".vst-travada")) el.disabled = true;
		});
		const caixa = document.createElement("div");
		caixa.className = "vst-travada";
		caixa.setAttribute("role", "alert");
		caixa.innerHTML = `${icone("triangle-alert")}<div><b>${esc(mensagem)}</b>${
			conflito
				? " O que você mudou desde a última gravação ficou só neste aparelho e será descartado ao recarregar."
				: ""
		}</div><button type="button" class="btn-primary" data-acao="recarregar">${icone(
			"refresh-cw"
		)} Recarregar</button>`;
		raiz.insertBefore(caixa, $(".vst-passos", raiz));
		caixa.scrollIntoView({ block: "center" });
	}

	window.addEventListener("online", () => {
		if (Object.keys(pendentes).length) gravar();
	});
	// Fechar a aba com gravação pendente: tenta mandar já (o localStorage cobre se não der).
	document.addEventListener("visibilitychange", () => {
		if (document.visibilityState === "hidden" && Object.keys(pendentes).length) gravar();
	});

	/* ---------------------------------------------------------------- respostas */

	function aplicarNaTela(campo, valor) {
		const grupo = $(`[data-campo-sn="${CSS.escape(campo)}"]`, raiz);
		if (grupo) {
			$$("[data-resposta]", grupo).forEach((b) =>
				b.setAttribute("aria-pressed", String(b.dataset.resposta === valor))
			);
			return;
		}
		const campoEl = $(`[data-campo="${CSS.escape(campo)}"]`, raiz);
		if (!campoEl) return;
		campoEl.value = valor ?? "";
		const obs = campoEl.closest("[data-obs]");
		if (obs && valor) {
			obs.hidden = false;
			const abrir = $(`[data-obs-abrir="${CSS.escape(campo)}"]`, raiz);
			if (abrir) abrir.hidden = true;
		}
	}

	raiz.addEventListener("click", (ev) => {
		const resposta = ev.target.closest("[data-resposta]");
		if (resposta) {
			const grupo = resposta.closest("[data-campo-sn]");
			const campo = grupo.dataset.campoSn;
			// Tocar de novo na resposta marcada desmarca (volta a "sem resposta").
			const valor =
				valores[campo] === resposta.dataset.resposta ? "" : resposta.dataset.resposta;
			aplicarNaTela(campo, valor);
			return marcar(campo, valor);
		}
		const abrirObs = ev.target.closest("[data-obs-abrir]");
		if (abrirObs) {
			const caixa = $(`[data-obs="${CSS.escape(abrirObs.dataset.obsAbrir)}"]`, raiz);
			abrirObs.hidden = true;
			caixa.hidden = false;
			$("textarea", caixa).focus();
			return;
		}
		const num = ev.target.closest("[data-num]");
		if (num) {
			const campo = $(`[data-campo="${CSS.escape(num.dataset.alvo)}"]`, raiz);
			const novo = Math.min(
				999,
				Math.max(0, (parseInt(campo.value, 10) || 0) + Number(num.dataset.num))
			);
			campo.value = novo;
			return marcar(num.dataset.alvo, novo);
		}
	});

	raiz.addEventListener("input", (ev) => {
		const campo = ev.target.closest("[data-campo]");
		if (!campo) return;
		let valor = campo.value;
		if (campo.type === "number") valor = Math.min(999, Math.max(0, parseInt(valor, 10) || 0));
		marcar(campo.dataset.campo, valor);
	});

	/* ---------------------------------------------------------------- passos */

	let passo = dados.passo;

	function mostrarPasso(n, foco = true) {
		passo = Math.min(Math.max(n, 1), PASSOS);
		$$(".vst-passo", raiz).forEach((s) => {
			s.hidden = Number(s.dataset.passo) !== passo;
		});
		$$(".vst-progresso span", raiz).forEach((s, i) => s.classList.toggle("on", i < passo));
		$("#vst-passo-n").textContent = `passo ${passo} de ${PASSOS}`;
		$('[data-acao="voltar"]', raiz).disabled = passo === 1 || travada;
		$('[data-acao="proximo"]', raiz).hidden = passo === PASSOS;
		$('[data-acao="concluir"]', raiz).hidden = passo !== PASSOS;
		if (passo === PASSOS) desenharRevisao();
		const url = new URL(window.location.href);
		url.searchParams.set("passo", passo);
		window.history.replaceState(null, "", url);
		window.scrollTo({ top: 0 });
		if (foco) $(`#vst-t${passo}`).focus({ preventScroll: true });
	}

	/* ---------------------------------------------------------------- revisão */

	// Mesmas regras de visita_checklist.py (situação de cada pergunta), só para mostrar.
	const perguntas = dados.etapas.flatMap((e, i) =>
		e.perguntas.map((p) => ({ ...p, etapa: i + 1 }))
	);
	function situacao(p) {
		if (p.tipo === "sim_nao") {
			const v = valores[p.campo];
			return !v ? "vazio" : v === p.bom ? "ok" : "atencao";
		}
		if (p.tipo === "sinal") {
			const r = dados.operadoras.map((o) => valores[o.campo]).filter(Boolean);
			return !r.length ? "vazio" : r.includes("Bom") ? "ok" : "atencao";
		}
		if (p.tipo === "texto") return String(valores[p.campo] || "").trim() ? "ok" : "vazio";
		return "ok";
	}

	function desenharRevisao() {
		const atencao = perguntas.filter((p) => situacao(p) === "atencao");
		const faltam = perguntas.filter((p) => p.tipo !== "numero" && situacao(p) === "vazio");
		const fotos = $$("#vst-fotos > li").length;
		const item = (p) =>
			`<li><button type="button" class="vst-ir" data-ir-passo="${Number(p.etapa)}">${esc(
				p.curto
			)}${
				p.obs_campo && valores[p.obs_campo]
					? `<small>${esc(valores[p.obs_campo])}</small>`
					: ""
			}</button></li>`;
		$("#vst-revisao").innerHTML = `
			${
				atencao.length
					? `<div class="vst-nota vst-nota--atencao">${icone("triangle-alert")}<div><b>${
							atencao.length === 1
								? "1 ponto de atenção"
								: `${atencao.length} pontos de atenção`
					  }</b><ul>${atencao.map(item).join("")}</ul></div></div>`
					: `<div class="vst-nota vst-nota--ok">${icone(
							"circle-check-big"
					  )}<div><b>Nenhum ponto de atenção.</b></div></div>`
			}
			${
				faltam.length
					? `<div class="vst-nota">${icone("circle-dashed")}<div><b>${
							faltam.length === 1
								? "1 pergunta sem resposta"
								: `${faltam.length} perguntas sem resposta`
					  }</b>. Dá para concluir assim; toque para responder.<ul>${faltam
							.map(item)
							.join("")}</ul></div></div>`
					: ""
			}
			<div class="vst-nota">${icone("image")}<div>${
			fotos === 0 ? "Nenhuma foto." : fotos === 1 ? "1 foto." : `${fotos} fotos.`
		}${
			fotos
				? ""
				: ` <button type="button" class="vst-ir vst-ir--inline" data-ir-passo="4">Adicionar fotos</button>`
		}</div></div>`;
	}

	/* ---------------------------------------------------------------- fotos */

	const listaFotos = $("#vst-fotos");
	const ITENS = [
		{ value: "", label: "Sem item" },
		...dados.itens_de_foto.map((i) => ({ value: i, label: i })),
	];

	// Select do design system (o mesmo HTML da macro): o basecoat.js o inicializa sozinho.
	function selectBasecoat(id, selecionado, rotulo) {
		const atual = ITENS.find((i) => i.value === (selecionado || "")) || ITENS[0];
		return `<div id="${id}" class="select vst-foto__item">
			<button type="button" class="btn-outline" id="${id}-trigger" aria-haspopup="listbox" aria-expanded="false" aria-controls="${id}-listbox" aria-label="${esc(
			rotulo
		)}">
				<span class="truncate">${esc(atual.label)}</span>${icone("chevron-down")}
			</button>
			<div id="${id}-popover" data-popover aria-hidden="true">
				<div role="listbox" id="${id}-listbox" aria-orientation="vertical" aria-labelledby="${id}-trigger">${ITENS.map(
			(i, n) =>
				`<div id="${id}-items-${n + 1}" role="option" data-value="${esc(i.value)}"${
					i === atual ? ' aria-selected="true"' : ""
				}>${esc(i.label)}</div>`
		).join("")}</div>
			</div>
			<input type="hidden" name="${id}-value" value="${esc(atual.value)}">
		</div>`;
	}

	function cartaoFoto(f) {
		// O name vem do servidor (hash), mas entra em atributos: só letras, números e hífen.
		const id = `vst-foto-${String(f.name).replace(/[^\w-]/g, "")}`;
		return `<li class="vst-foto" data-foto="${esc(f.name)}">
			<a class="vst-foto__img" href="${esc(f.url)}" target="_blank" rel="noopener"><img src="${esc(
			f.url
		)}" alt="${esc(f.legenda || "Foto da visita")}" loading="lazy"></a>
			<div class="vst-foto__campos">
				<label class="vst-oculto" for="${id}-legenda">Legenda da foto</label>
				<input type="text" class="input" id="${id}-legenda" maxlength="140" placeholder="Legenda (ex.: açude sem cerca)" value="${esc(
			f.legenda
		)}" data-legenda>
				${selectBasecoat(`${id}-item`, f.item, "Item do checklist")}
			</div>
			<button type="button" class="btn-icon-ghost vst-foto__remover" data-remover-foto aria-label="Remover foto">${icone(
				"trash-2"
			)}</button>
		</li>`;
	}

	function desenharFotos(fotos) {
		listaFotos.innerHTML = fotos.map(cartaoFoto).join("");
	}

	const esperaFoto = {};
	function gravarFoto(li) {
		const nome = li.dataset.foto;
		clearTimeout(esperaFoto[nome]);
		esperaFoto[nome] = setTimeout(async () => {
			const legenda = $("[data-legenda]", li).value.trim();
			const item = $(".vst-foto__item input[type=hidden]", li).value;
			const r = await chamar("atualizar_foto", { foto: nome, legenda, item });
			if (!r.ok) aviso("error", r.mensagem || "Não foi possível salvar a legenda.");
		}, 700);
	}

	listaFotos.addEventListener("input", (ev) => {
		const li = ev.target.closest("[data-foto]");
		if (li && ev.target.matches("[data-legenda]")) gravarFoto(li);
	});
	listaFotos.addEventListener("change", (ev) => {
		const li = ev.target.closest("[data-foto]");
		if (li && ev.target.closest(".vst-foto__item")) gravarFoto(li);
	});
	listaFotos.addEventListener("click", async (ev) => {
		const botao = ev.target.closest("[data-remover-foto]");
		if (!botao) return;
		const li = botao.closest("[data-foto]");
		// Dois toques: o primeiro pede confirmação no próprio botão.
		if (!botao.classList.contains("vst-foto__remover--confirmar")) {
			botao.classList.add("vst-foto__remover--confirmar");
			botao.innerHTML = `${icone("trash-2")}<span>Remover?</span>`;
			setTimeout(() => {
				if (!botao.isConnected) return;
				botao.classList.remove("vst-foto__remover--confirmar");
				botao.innerHTML = icone("trash-2");
			}, 3500);
			return;
		}
		botao.disabled = true;
		const r = await chamar("remover_foto", { foto: li.dataset.foto });
		if (!r.ok) {
			botao.disabled = false;
			return aviso("error", r.mensagem || "Não foi possível remover.");
		}
		li.remove();
		aviso("success", "Foto removida.");
	});

	const upload = $("#vst-upload");
	if (upload)
		upload.addEventListener("gris:file-upload:success", (ev) => {
			const novas = (ev.detail.files || []).map((r) => r && r.foto).filter(Boolean);
			listaFotos.insertAdjacentHTML("beforeend", novas.map(cartaoFoto).join(""));
			aviso(
				"success",
				novas.length === 1 ? "Foto adicionada." : `${novas.length} fotos adicionadas.`
			);
			const ultima = listaFotos.lastElementChild;
			if (ultima) $("[data-legenda]", ultima).focus();
		});

	/* ---------------------------------------------------------------- concluir */

	async function concluir(botao) {
		botao.disabled = true;
		status("salvando", "Salvando…");
		if (Object.keys(pendentes).length) {
			const ok = await gravar();
			if (!ok || Object.keys(pendentes).length) {
				botao.disabled = false;
				return aviso(
					"error",
					"Ainda há respostas sem gravar. Confira a conexão e tente de novo."
				);
			}
		} else if (gravando) await gravando;
		const r = await chamar("concluir_visita", { name: visita.name, modified: versao });
		if (!r.ok) {
			botao.disabled = false;
			if (r.conflito || r.codigo === "concluida") return travar(r.mensagem, !!r.conflito);
			status("erro", "Não concluída");
			return aviso("error", r.mensagem || "Não foi possível concluir.");
		}
		try {
			localStorage.removeItem(CHAVE_LOCAL);
			sessionStorage.setItem("lcl-visita-concluida", "1");
		} catch (_) {
			/* sem storage: só não mostra o aviso */
		}
		window.location.href = r.url;
	}

	document.addEventListener("click", (ev) => {
		const ir = ev.target.closest("[data-ir-passo]");
		if (ir) return mostrarPasso(Number(ir.dataset.irPasso));
		const el = ev.target.closest("[data-acao]");
		if (!el) return;
		switch (el.dataset.acao) {
			case "voltar":
				return mostrarPasso(passo - 1);
			case "proximo":
				return mostrarPasso(passo + 1);
			case "concluir":
				return concluir(el);
			case "recarregar":
				try {
					localStorage.removeItem(CHAVE_LOCAL);
				} catch (_) {
					/* nada */
				}
				return window.location.reload();
		}
	});

	/* ---------------------------------------------------------------- início */

	desenharFotos(visita.fotos);
	// O que ficou neste aparelho sem gravar (sem sinal ou aba fechada no meio) volta e é enviado.
	try {
		const guardado = JSON.parse(localStorage.getItem(CHAVE_LOCAL) || "null");
		if (guardado && guardado.pendentes && Object.keys(guardado.pendentes).length) {
			pendentes = guardado.pendentes;
			versao = guardado.versao || versao;
			Object.entries(pendentes).forEach(([c, v]) => {
				valores[c] = v;
				aplicarNaTela(c, v);
			});
			status("salvando", "Enviando o que ficou no aparelho…");
			gravar();
		}
	} catch (_) {
		/* localStorage indisponível ou corrompido: segue com o que veio do servidor */
	}
	mostrarPasso(passo, false);
})();
