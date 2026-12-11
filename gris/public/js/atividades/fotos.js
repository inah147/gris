/* Carrossel das fotos de visita técnica, em tela cheia.

   Qualquer link com `data-galeria="<grupo>"` abre o carrossel com os links visíveis do mesmo
   grupo, na ordem da página. Sem JS, o link abre a foto (o proxy confere a permissão).
   Dados de cada foto nos atributos do link: data-legenda, data-item, data-data, data-quem;
   o título do carrossel vem de data-titulo.

   O trilho é uma faixa com scroll-snap: arrastar no celular é o rolar nativo, e as setas
   (tela e teclado) só rolam a faixa. Esc fecha (é um <dialog> modal). Todo texto vindo da
   página entra por textContent, nunca por innerHTML. */
(() => {
	if (window.GrisFotos) return;

	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const svg = (nome, tam = "md") =>
		`<svg class="ds-lucide ds-lucide--${tam}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const semMovimento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

	let dlg = null;
	let fotos = [];
	let atual = 0;
	let quadro = 0;

	function montar() {
		dlg = document.createElement("dialog");
		dlg.className = "gfv";
		dlg.setAttribute("aria-labelledby", "gfv-titulo");
		dlg.innerHTML = `
			<div class="gfv__topo">
				<div class="gfv__cabeca">
					<h2 id="gfv-titulo" class="gfv__titulo"></h2>
					<p class="gfv__conta" aria-live="polite"></p>
				</div>
				<div class="gfv__acoes">
					<a class="gfv__botao" data-gfv="abrir" target="_blank" rel="noopener" aria-label="Abrir a foto em outra aba">${svg(
						"external-link"
					)}</a>
					<button type="button" class="gfv__botao" data-gfv="fechar" aria-label="Fechar">${svg("x")}</button>
				</div>
			</div>
			<div class="gfv__palco">
				<ul class="gfv__trilho" tabindex="-1"></ul>
				<button type="button" class="gfv__seta gfv__seta--ant" data-gfv="anterior" aria-label="Foto anterior">${svg(
					"chevron-left"
				)}</button>
				<button type="button" class="gfv__seta gfv__seta--prox" data-gfv="proxima" aria-label="Próxima foto">${svg(
					"chevron-right"
				)}</button>
			</div>
			<div class="gfv__legenda">
				<p class="gfv__texto"></p>
				<p class="gfv__meta"></p>
			</div>
			<div class="gfv__pontos" aria-hidden="true"></div>
			<div class="gfv__miniaturas" role="group" aria-label="Escolher foto"></div>`;
		document.body.appendChild(dlg);

		dlg.addEventListener("click", (ev) => {
			const alvo = ev.target.closest("[data-gfv]");
			if (!alvo) return;
			const acao = alvo.dataset.gfv;
			if (acao === "fechar") dlg.close();
			else if (acao === "anterior") ir(atual - 1);
			else if (acao === "proxima") ir(atual + 1);
			else if (acao === "miniatura") ir(Number(alvo.dataset.indice));
		});
		// Teclado só dentro do carrossel (nada global).
		dlg.addEventListener("keydown", (ev) => {
			if (ev.key === "ArrowLeft") {
				ev.preventDefault();
				ir(atual - 1);
			} else if (ev.key === "ArrowRight") {
				ev.preventDefault();
				ir(atual + 1);
			}
		});
		const trilho = dlg.querySelector(".gfv__trilho");
		trilho.addEventListener("scroll", () => {
			cancelAnimationFrame(quadro);
			quadro = requestAnimationFrame(() => {
				const i = Math.round(trilho.scrollLeft / Math.max(1, trilho.clientWidth));
				if (i !== atual && i >= 0 && i < fotos.length) mostrar(i, false);
			});
		});
		dlg.addEventListener("close", () => {
			document.documentElement.classList.remove("gfv-aberto");
			if (dlg._origem) dlg._origem.focus();
		});
	}

	function preencher(titulo) {
		dlg.querySelector(".gfv__titulo").textContent = titulo || "Fotos";
		const trilho = dlg.querySelector(".gfv__trilho");
		const minis = dlg.querySelector(".gfv__miniaturas");
		const pontos = dlg.querySelector(".gfv__pontos");
		trilho.replaceChildren();
		minis.replaceChildren();
		pontos.replaceChildren();
		fotos.forEach((f, i) => {
			const li = document.createElement("li");
			li.className = "gfv__slide";
			const img = document.createElement("img");
			img.src = f.url;
			img.alt = f.legenda || f.item || "Foto da visita";
			img.decoding = "async";
			img.loading = Math.abs(i - atual) <= 1 ? "eager" : "lazy";
			li.appendChild(img);
			trilho.appendChild(li);

			const b = document.createElement("button");
			b.type = "button";
			b.className = "gfv__mini";
			b.dataset.gfv = "miniatura";
			b.dataset.indice = String(i);
			b.setAttribute("aria-label", `Foto ${i + 1}: ${f.legenda || f.item || "sem legenda"}`);
			const mini = document.createElement("img");
			mini.src = f.url;
			mini.alt = "";
			mini.loading = "lazy";
			b.appendChild(mini);
			minis.appendChild(b);

			pontos.appendChild(document.createElement("span"));
		});
		const varias = fotos.length > 1;
		dlg.querySelectorAll(".gfv__seta, .gfv__miniaturas, .gfv__pontos").forEach((el) => {
			el.hidden = !varias;
		});
	}

	function mostrar(i, rolar = true) {
		atual = Math.max(0, Math.min(fotos.length - 1, i));
		const f = fotos[atual];
		dlg.querySelector(".gfv__conta").textContent = `${atual + 1} de ${fotos.length}`;
		dlg.querySelector(".gfv__texto").textContent = f.legenda || f.item || "Sem legenda";
		dlg.querySelector(".gfv__meta").textContent = [
			f.data ? `Visita de ${f.data}` : "",
			f.quem,
			f.legenda && f.item ? `item ${f.item}` : "",
		]
			.filter(Boolean)
			.join(" · ");
		dlg.querySelector('[data-gfv="abrir"]').href = f.url;
		dlg.querySelector(".gfv__seta--ant").disabled = atual === 0;
		dlg.querySelector(".gfv__seta--prox").disabled = atual === fotos.length - 1;
		dlg.querySelectorAll(".gfv__mini").forEach((b, n) => {
			b.setAttribute("aria-current", n === atual ? "true" : "false");
		});
		dlg.querySelectorAll(".gfv__pontos span").forEach((p, n) => {
			p.classList.toggle("on", n === atual);
		});
		// A vizinha já começa a carregar.
		dlg.querySelectorAll(".gfv__slide img").forEach((img, n) => {
			if (Math.abs(n - atual) <= 1) img.loading = "eager";
		});
		const mini = dlg.querySelectorAll(".gfv__mini")[atual];
		if (mini) mini.scrollIntoView({ block: "nearest", inline: "center" });
		if (rolar) {
			const trilho = dlg.querySelector(".gfv__trilho");
			trilho.scrollTo({
				left: atual * trilho.clientWidth,
				behavior: semMovimento() ? "auto" : "smooth",
			});
		}
	}

	function ir(i) {
		if (i < 0 || i >= fotos.length) return;
		mostrar(i);
	}

	function abrir(lista, indice = 0, titulo = "", origem = null) {
		if (!lista.length) return;
		if (!dlg) montar();
		fotos = lista;
		atual = Math.max(0, Math.min(lista.length - 1, indice));
		preencher(titulo);
		dlg._origem = origem;
		document.documentElement.classList.add("gfv-aberto");
		dlg.showModal();
		// Depois de aberto o trilho tem largura: vai direto, sem animar, para a foto tocada.
		const trilho = dlg.querySelector(".gfv__trilho");
		trilho.scrollTo({ left: atual * trilho.clientWidth, behavior: "auto" });
		mostrar(atual, false);
		dlg.querySelector('[data-gfv="fechar"]').focus();
	}

	// Só o proxy de fotos do Gris: a URL é remontada a partir do nome da linha.
	const FOTO = "/api/method/gris.api.atividades.visitas.foto?nome=";
	function urlDaFoto(href) {
		const m = /[?&]nome=([\w-]+)/.exec(href || "");
		return m ? FOTO + encodeURIComponent(m[1]) : "";
	}

	const visivel = (el) => el.offsetParent !== null || el.getClientRects().length > 0;

	document.addEventListener("click", (ev) => {
		const link = ev.target.closest("a[data-galeria]");
		if (!link || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button !== 0) return;
		ev.preventDefault();
		const grupo = link.dataset.galeria;
		const links = Array.from(document.querySelectorAll("a[data-galeria]")).filter(
			(a) => a.dataset.galeria === grupo && visivel(a)
		);
		const lista = links.map((a) => ({
			url: urlDaFoto(a.getAttribute("href")),
			legenda: a.dataset.legenda || "",
			item: a.dataset.item || "",
			data: a.dataset.data || "",
			quem: a.dataset.quem || "",
		}));
		abrir(lista, Math.max(0, links.indexOf(link)), link.dataset.titulo || "", link);
	});

	window.GrisFotos = { abrir };
})();
