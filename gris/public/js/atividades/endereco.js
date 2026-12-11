/* Campo Endereço com sugestões: locais salvos do Gris e lugares do Google (pelos proxies do
   servidor). Usado no formulário da atividade e no cadastro do local de atividade.

   window.GrisEndereco.montar({
     campo,        // <input> do endereço
     lista,        // <div popover="manual" role="listbox"> (top layer: o diálogo não corta)
     rolavel,      // elemento que rola (o <dialog>): a lista acompanha o campo
     caixa,        // a caixa visível do diálogo (o <dialog> mede 0 de altura)
     google,       // true: busca no Google
     locais,       // true: seção "Locais salvos"
     aoDigitar(texto),
     aoEscolher(lugar),  // {texto, cidade, uf, place_id, lat, lng, nome, local_atividade?}
     aviso(categoria, texto),
   }) → { fechar(), aberta() } */
(() => {
	if (window.GrisEndereco) return;

	const API = "/api/method/";
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;

	async function consultar(metodo, params) {
		try {
			const r = await fetch(`${API}${metodo}?${new URLSearchParams(params)}`, {
				headers: { "X-Requested-With": "XMLHttpRequest" },
				credentials: "same-origin",
			});
			const json = await r.json().catch(() => null);
			if (!r.ok) return { ok: false, erro: "Não foi possível buscar agora." };
			return json && json.message ? json.message : { ok: false };
		} catch (_) {
			return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
		}
	}

	const novaSessao = () =>
		window.crypto && crypto.randomUUID
			? crypto.randomUUID()
			: `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;

	function montar(op) {
		const { campo, lista } = op;
		if (!campo || !lista) return { fechar() {}, aberta: () => false };
		const aviso = op.aviso || (() => {});
		let sessao = novaSessao(),
			espera,
			pedido = 0;

		// Abre embaixo do campo; sem espaço embaixo e com mais em cima, abre em cima.
		function posicionar() {
			const r = campo.getBoundingClientRect();
			const abaixo = window.innerHeight - r.bottom - 12;
			const acima = r.top - 12;
			const emCima = abaixo < 200 && acima > abaixo;
			const altura = Math.min(288, emCima ? acima : abaixo);
			Object.assign(lista.style, {
				top: emCima ? "auto" : `${r.bottom + 4}px`,
				bottom: emCima ? `${window.innerHeight - r.top + 4}px` : "auto",
				left: `${r.left}px`,
				width: `${r.width}px`,
				maxHeight: `${Math.max(altura, 120)}px`,
			});
		}

		const aberta = () => lista.matches(":popover-open");

		function abrir(html) {
			lista.innerHTML = html;
			posicionar();
			if (!aberta()) lista.showPopover();
			campo.setAttribute("aria-expanded", "true");
		}

		function fechar() {
			if (aberta()) lista.hidePopover();
			campo.setAttribute("aria-expanded", "false");
		}

		const itemLocal = (l, i) =>
			`<button type="button" class="atv-sugestao" role="option" data-local="${i}">${icone(
				"bookmark"
			)}<span><b>${esc(l.nome)}</b><small>${esc(
				[
					l.cidade,
					l.visita && l.visita.estado !== "sem"
						? `visita ${l.visita.texto}`
						: "sem visita técnica",
				]
					.filter(Boolean)
					.join(" · ")
			)}</small></span></button>`;

		const itemGoogle = (s) =>
			`<button type="button" class="atv-sugestao" role="option" data-lugar="${esc(
				s.place_id
			)}">${icone("map-pin")}<span><b>${esc(s.titulo)}</b><small>${esc(
				s.detalhe
			)}</small></span></button>`;

		let locaisAchados = [];

		async function sugerir(texto) {
			const meu = ++pedido;
			abrir(`<p class="atv-nada">Buscando…</p>`);
			const [locais, google] = await Promise.all([
				op.locais
					? consultar("gris.api.atividades.locais.buscar_locais", { texto })
					: Promise.resolve(null),
				op.google
					? consultar("gris.api.atividades.mapas.sugerir_enderecos", { texto, sessao })
					: Promise.resolve(null),
			]);
			if (meu !== pedido) return;
			locaisAchados = (locais && locais.ok && locais.locais) || [];
			const partes = [];
			if (locaisAchados.length)
				partes.push(
					`<p class="atv-sugestoes__secao">Locais salvos</p>${locaisAchados
						.map(itemLocal)
						.join("")}`
				);
			if (google && google.ok && google.sugestoes.length) {
				if (locaisAchados.length)
					partes.push(`<p class="atv-sugestoes__secao">Endereços do Google</p>`);
				partes.push(
					google.sugestoes.map(itemGoogle).join("") +
						`<p class="atv-sugestoes__google">powered by Google</p>`
				);
			} else if (google && !google.ok && !locaisAchados.length) {
				partes.push(
					`<p class="atv-nada">${esc(
						google.erro || "Não foi possível buscar agora."
					)} O texto digitado fica como endereço.</p>`
				);
			}
			if (!partes.length)
				partes.push(
					`<p class="atv-nada">Nada encontrado. O texto digitado fica como endereço.</p>`
				);
			abrir(partes.join(""));
		}

		function escolherLocal(i) {
			const l = locaisAchados[Number(i)];
			if (!l) return;
			fechar();
			const e = l.endereco || {};
			campo.value = e.texto || "";
			op.aoEscolher &&
				op.aoEscolher({
					texto: e.texto || "",
					cidade: e.cidade || "",
					uf: e.uf || "",
					place_id: e.place_id || "",
					lat: e.lat ?? null,
					lng: e.lng ?? null,
					nome: l.nome,
					local_atividade: l.name,
				});
			campo.focus();
		}

		async function escolherLugar(placeId) {
			fechar();
			campo.disabled = true;
			const d = await consultar("gris.api.atividades.mapas.detalhar_endereco", {
				place_id: placeId,
				sessao,
			});
			campo.disabled = false;
			sessao = novaSessao(); // a sessão do Google termina no detalhe
			if (!d || !d.ok) {
				campo.focus();
				return aviso("error", (d && d.erro) || "Não foi possível buscar agora.");
			}
			const l = d.lugar;
			campo.value = l.endereco;
			op.aoEscolher &&
				op.aoEscolher({
					texto: l.endereco,
					cidade: l.cidade,
					uf: l.uf,
					place_id: l.place_id,
					lat: l.latitude,
					lng: l.longitude,
					nome: l.nome || "",
				});
			campo.focus();
		}

		campo.addEventListener("input", () => {
			clearTimeout(espera);
			const texto = campo.value.trim();
			op.aoDigitar && op.aoDigitar(texto);
			const minimo = op.google ? 3 : 2;
			if (texto.length < minimo) {
				pedido++;
				return fechar();
			}
			espera = setTimeout(() => sugerir(texto), 300);
		});
		campo.addEventListener("keydown", (ev) => {
			if (ev.key === "ArrowDown" && aberta()) {
				const primeiro = lista.querySelector(".atv-sugestao");
				if (primeiro) {
					ev.preventDefault();
					primeiro.focus();
				}
			}
		});
		lista.addEventListener("keydown", (ev) => {
			const itens = Array.from(lista.querySelectorAll(".atv-sugestao"));
			const i = itens.indexOf(document.activeElement);
			if (ev.key === "ArrowDown" && i < itens.length - 1) {
				ev.preventDefault();
				itens[i + 1].focus();
			} else if (ev.key === "ArrowUp") {
				ev.preventDefault();
				(i > 0 ? itens[i - 1] : campo).focus();
			}
		});
		lista.addEventListener("click", (ev) => {
			const local = ev.target.closest("[data-local]");
			if (local) return escolherLocal(local.dataset.local);
			const item = ev.target.closest("[data-lugar]");
			if (item) escolherLugar(item.dataset.lugar);
		});
		document.addEventListener("pointerdown", (ev) => {
			if (ev.target !== campo && !lista.contains(ev.target)) fechar();
		});
		if (op.rolavel)
			// Rolar o diálogo leva a lista junto com o campo; fora da área visível, ela fecha.
			op.rolavel.addEventListener(
				"scroll",
				() => {
					if (!aberta()) return;
					const area = (op.caixa || op.rolavel).getBoundingClientRect();
					const r = campo.getBoundingClientRect();
					if (r.bottom < area.top || r.top > area.bottom) fechar();
					else posicionar();
				},
				true
			);
		window.addEventListener("resize", fechar);
		return { fechar, aberta };
	}

	window.GrisEndereco = { montar };
})();
