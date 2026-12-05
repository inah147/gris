// Preferências: atalhos da barra do celular e da página inicial. Salva sozinho.
(function () {
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg";
	const URL_SALVAR = "/api/method/gris.api.preferencias.salvar_atalhos";
	const ESPERA_MS = 300;
	const MOVIMENTO = window.matchMedia("(prefers-reduced-motion: reduce)");

	const esc = (valor) =>
		String(valor ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome, tamanho = "sm") =>
		`<svg class="ds-lucide ds-lucide--${tamanho}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}#${esc(
			nome
		)}"/></svg>`;

	const csrf = () => (window.frappe && frappe.csrf_token) || "";

	const TEXTOS = {
		barra: {
			fixados: "Na barra",
			limite: (max) => `Limite de ${max} atalhos. Desafixe um para trocar.`,
		},
		inicio: {
			fixados: "Na página inicial",
			limite: (max) => `Limite de ${max} atalhos. Desafixe um para trocar.`,
		},
	};

	// ------------------------------------------------------------ barra real

	function redesenharBarraReal(itens) {
		const barra = document.querySelector("[data-bottom-bar]");
		if (!barra) return;
		barra
			.querySelectorAll('[data-prefixo]:not([data-prefixo="/inicio"])')
			.forEach((el) => el.remove());
		itens.forEach((m) => {
			const a = document.createElement("a");
			a.className = "bb-item";
			a.href = m.url;
			a.dataset.prefixo = "/" + m.chave;
			a.setAttribute("aria-label", m.rotulo);
			a.innerHTML = `${icone(m.icone, "md")}<span>${esc(m.rotulo_curto || m.rotulo)}</span>`;
			barra.append(a);
		});
		if (window.grisBarraInferior) window.grisBarraInferior.marcarAtivo();
	}

	// --------------------------------------------------------------- cartão

	function iniciarCartao(cartao, modulos, config) {
		const destino = cartao.dataset.prefDestino;
		const max = config.max;
		const porChave = Object.fromEntries(modulos.map((m) => [m.chave, m]));
		let escolhidos = config.escolhidos.filter((c) => porChave[c]);

		const lista = cartao.querySelector("[data-pref-lista]");
		const contagem = cartao.querySelector("[data-pref-contagem]");
		const status = cartao.querySelector("[data-pref-status]");
		const previa = cartao.querySelector("[data-pref-previa]");
		const textos = TEXTOS[destino];

		// ------------------------------------------------------------ desenho

		const botoesOrdem = (m, i) => `
			<button type="button" class="btn-sm-icon-ghost" data-subir="${esc(m.chave)}"
				aria-label="Mover ${esc(m.rotulo)} para cima" ${i === 0 ? "disabled" : ""}>${icone(
			"arrow-up"
		)}</button>
			<button type="button" class="btn-sm-icon-ghost" data-descer="${esc(m.chave)}"
				aria-label="Mover ${esc(m.rotulo)} para baixo" ${
			i === escolhidos.length - 1 ? "disabled" : ""
		}>${icone("arrow-down")}</button>`;

		const linha = (m, i, fixado) => {
			const cheio = !fixado && escolhidos.length >= max;
			return `
			<li class="pref-modulo${fixado ? "" : " pref-modulo--livre"}" data-chave="${esc(m.chave)}">
				<span class="pref-modulo__icone">${icone(m.icone)}</span>
				<span class="pref-modulo__nome">${esc(m.rotulo)}</span>
				<span class="pref-modulo__acoes">
					${fixado ? botoesOrdem(m, i) : ""}
					<button type="button" class="pref-fixar" data-fixar="${esc(m.chave)}"
						aria-pressed="${fixado}" aria-label="${fixado ? "Desafixar" : "Fixar"} ${esc(m.rotulo)}"
						${cheio ? "disabled" : ""}>
						${icone(fixado ? "check" : "pin")}<span class="pref-fixar__texto">${
				fixado ? "Fixado" : "Fixar"
			}</span>
					</button>
				</span>
			</li>`;
		};

		const linhaInicio = () => `
			<li class="pref-modulo" data-chave="__inicio">
				<span class="pref-modulo__icone">${icone("house")}</span>
				<span class="pref-modulo__nome">Início</span>
				<span class="pref-modulo__acoes">
					<span class="pref-trava">${icone("lock")}Sempre aparece</span>
				</span>
			</li>`;

		function desenharPrevia() {
			if (!previa) return;
			if (destino === "barra") {
				const itens = escolhidos.map((c) => porChave[c]);
				const vagas = Math.max(0, max - itens.length);
				previa.innerHTML = `<div class="pref-previa__barra">
					<span class="pref-previa__item">${icone("house", "md")}<span>Início</span></span>
					${itens
						.map(
							(m) =>
								`<span class="pref-previa__item">${icone(
									m.icone,
									"md"
								)}<span>${esc(m.rotulo_curto || m.rotulo)}</span></span>`
						)
						.join("")}
					${'<span class="pref-previa__vaga"></span>'.repeat(vagas)}
				</div>`;
				return;
			}
			previa.innerHTML = escolhidos.length
				? `<div class="pref-previa__circulos">${escolhidos
						.map((c) => {
							const m = porChave[c];
							return `<span class="pref-previa__circulo"><span>${icone(
								m.icone
							)}</span><span>${esc(m.rotulo)}</span></span>`;
						})
						.join("")}</div>`
				: `<p class="pref-previa__nada">Nenhum atalho na página inicial.</p>`;
		}

		function desenhar() {
			const posicoes = medir();
			const resto = modulos.filter((m) => !escolhidos.includes(m.chave));
			const fixados = escolhidos.map((c, i) => linha(porChave[c], i, true)).join("");
			lista.innerHTML =
				`<p class="pref-grupo">${textos.fixados}</p>` +
				`<ul class="pref-itens">${
					destino === "barra" ? linhaInicio() : ""
				}${fixados}</ul>` +
				(destino === "inicio" && !escolhidos.length
					? `<p class="pref-limite">Nenhum atalho fixado.</p>`
					: "") +
				(resto.length
					? `<p class="pref-grupo">Outros módulos que você acessa</p>` +
					  (escolhidos.length >= max
							? `<p class="pref-limite">${textos.limite(max)}</p>`
							: "") +
					  `<ul class="pref-itens">${resto
							.map((m, i) => linha(m, i, false))
							.join("")}</ul>`
					: "");
			contagem.textContent = `${escolhidos.length} de ${max}`;
			desenharPrevia();
			animar(posicoes);
		}

		// Desloca as linhas que mudaram de lugar (FLIP): o olho acompanha o item movido.
		function medir() {
			const mapa = new Map();
			if (MOVIMENTO.matches) return mapa;
			lista.querySelectorAll("[data-chave]").forEach((el) => {
				mapa.set(el.dataset.chave, el.getBoundingClientRect().top);
			});
			return mapa;
		}

		function animar(antes) {
			if (!antes.size || typeof Element.prototype.animate !== "function") return;
			lista.querySelectorAll("[data-chave]").forEach((el) => {
				const topo = antes.get(el.dataset.chave);
				if (topo === undefined) return;
				const delta = topo - el.getBoundingClientRect().top;
				if (Math.abs(delta) < 1) return;
				el.animate([{ transform: `translateY(${delta}px)` }, { transform: "none" }], {
					duration: 180,
					easing: "cubic-bezier(0.23, 1, 0.32, 1)",
				});
			});
		}

		function focar(seletor) {
			const alvo = lista.querySelector(seletor);
			if (!alvo || alvo.disabled) return false;
			alvo.focus();
			return true;
		}

		// ------------------------------------------------------------ salvar

		let espera = 0;
		let enviando = false;
		let pendente = false;

		function mostrar(estado) {
			status.dataset.estado = estado;
			if (estado === "salvando") status.textContent = "Salvando…";
			else if (estado === "salvo") status.innerHTML = `${icone("check")}Salvo`;
			else if (estado === "erro")
				status.innerHTML = `Não foi possível salvar. <button type="button" class="pref-status__repetir" data-pref-repetir>Tentar de novo</button>`;
			else status.textContent = "";
		}

		function agendar() {
			mostrar("salvando");
			clearTimeout(espera);
			espera = setTimeout(enviar, ESPERA_MS);
		}

		async function enviar() {
			espera = 0;
			if (enviando) {
				pendente = true;
				return;
			}
			enviando = true;
			const pedido = escolhidos.slice();
			try {
				const resposta = await fetch(URL_SALVAR, {
					method: "POST",
					headers: {
						"Content-Type": "application/json",
						Accept: "application/json",
						"X-Frappe-CSRF-Token": csrf(),
					},
					body: JSON.stringify({ destino, modulos: pedido }),
				});
				if (!resposta.ok) throw new Error(String(resposta.status));
				const corpo = await resposta.json();
				const salvo = (corpo && corpo.message) || {};
				if (!pendente && !espera) {
					// O servidor pode ter descartado módulo sem acesso: vale o que ele gravou.
					if (
						Array.isArray(salvo.atalhos) &&
						salvo.atalhos.join() !== escolhidos.join()
					) {
						escolhidos = salvo.atalhos.filter((c) => porChave[c]);
						desenhar();
					}
					mostrar("salvo");
				}
				if (destino === "barra" && Array.isArray(salvo.itens))
					redesenharBarraReal(salvo.itens);
			} catch (erro) {
				if (!pendente && !espera) mostrar("erro");
			} finally {
				enviando = false;
				if (pendente) {
					pendente = false;
					enviar();
				}
			}
		}

		// Saiu da página antes do envio: manda o que falta pelo sendBeacon.
		window.addEventListener("pagehide", () => {
			if (!espera) return;
			clearTimeout(espera);
			espera = 0;
			const dados = new FormData();
			dados.append("destino", destino);
			dados.append("modulos", JSON.stringify(escolhidos));
			dados.append("csrf_token", csrf());
			navigator.sendBeacon(URL_SALVAR, dados);
		});

		// ------------------------------------------------------------ eventos

		cartao.addEventListener("click", (e) => {
			const botao = e.target.closest("button");
			if (!botao || !cartao.contains(botao)) return;
			if (botao.hasAttribute("data-pref-repetir")) {
				agendar();
				return;
			}
			const { fixar, subir, descer } = botao.dataset;
			if (fixar) {
				const i = escolhidos.indexOf(fixar);
				if (i >= 0) escolhidos.splice(i, 1);
				else if (escolhidos.length < max) escolhidos.push(fixar);
				else return;
				desenhar();
				focar(`[data-fixar="${fixar}"]`);
				agendar();
			} else if (subir || descer) {
				const chave = subir || descer;
				const i = escolhidos.indexOf(chave);
				const j = subir ? i - 1 : i + 1;
				if (i < 0 || j < 0 || j >= escolhidos.length) return;
				[escolhidos[i], escolhidos[j]] = [escolhidos[j], escolhidos[i]];
				desenhar();
				focar(`[data-${subir ? "subir" : "descer"}="${chave}"]`) ||
					focar(`[data-${subir ? "descer" : "subir"}="${chave}"]`) ||
					focar(`[data-fixar="${chave}"]`);
				agendar();
			}
		});

		desenhar();
	}

	function iniciar() {
		const dados = document.getElementById("pref-dados");
		if (!dados) return;
		const { modulos, destinos } = JSON.parse(dados.textContent);
		document.querySelectorAll("[data-pref-destino]").forEach((cartao) => {
			const config = destinos[cartao.dataset.prefDestino];
			if (config) iniciarCartao(cartao, modulos, config);
		});
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
	else iniciar();
})();
