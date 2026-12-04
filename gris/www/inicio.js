// Página inicial: curvas de nível do destaque e o diálogo "Seus atalhos".
(function () {
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg";
	const icone = (nome, tamanho = "md") =>
		`<svg class="ds-lucide ds-lucide--${tamanho}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}#${esc(
			nome
		)}"/></svg>`;
	const esc = (valor) =>
		String(valor ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);

	// Curvas de nível: anéis deformados em volta do mascote, decorativos. Desenhados no
	// tamanho real do cartão (sem esticar o viewBox) e ligados por curvas de Bézier,
	// para o traço não quebrar em ângulos quando o cartão é estreito.
	function desenharTopo() {
		const svg = document.querySelector("[data-inicio-topo]");
		if (!svg) return;
		const PONTOS = 18;

		// Catmull-Rom fechado → Bézier cúbica: passa por todos os pontos, sem quinas.
		const curvaFechada = (p) => {
			let d = `M${p[0][0].toFixed(1)} ${p[0][1].toFixed(1)}`;
			for (let i = 0; i < p.length; i++) {
				const p0 = p[(i - 1 + p.length) % p.length];
				const p1 = p[i];
				const p2 = p[(i + 1) % p.length];
				const p3 = p[(i + 2) % p.length];
				const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
				const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
				d += `C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(
					1
				)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
			}
			return d + "Z";
		};

		function desenhar() {
			const caixa = svg.getBoundingClientRect();
			const { width: w, height: h } = caixa;
			if (!w || !h) return;
			svg.setAttribute("viewBox", `0 0 ${w.toFixed(0)} ${h.toFixed(0)}`);
			const estreito = w < 560;
			// O relevo é do mascote, não do cartão: nasce atrás dele e some antes de chegar
			// ao texto. Centro e alcance saem do tamanho real do mascote.
			const mascote = svg.parentElement.querySelector(".inicio-mascote");
			const m = mascote && mascote.getBoundingClientRect();
			const lado = m && m.width ? m.width : estreito ? 150 : 300;
			const cx = m && m.width ? m.left - caixa.left + m.width / 2 : w * 0.8;
			const cy = m && m.width ? m.top - caixa.top + m.height * 0.6 : h * 0.62;
			const alcance = lado * (estreito ? 1.15 : 1.05);
			const passo = estreito ? 14 : 19;
			const aneis = Math.ceil(alcance / passo);
			// Esmaece em elipse, no mesmo formato dos anéis: denso atrás do mascote, nada no texto.
			svg.style.maskImage = svg.style.webkitMaskImage = `radial-gradient(ellipse ${(
				alcance * 1.3
			).toFixed(0)}px ${(alcance * 0.9).toFixed(0)}px at ${cx.toFixed(0)}px ${cy.toFixed(
				0
			)}px, #000 35%, transparent 100%)`;

			let semente = 7;
			const aleatorio = () => (semente = (semente * 16807) % 2147483647) / 2147483647;
			const fase = [aleatorio() * 6, aleatorio() * 6, aleatorio() * 6];
			let caminhos = "";
			for (let i = 0; i < aneis; i++) {
				const raio = 18 + i * passo;
				const pontos = [];
				for (let a = 0; a < PONTOS; a++) {
					const t = (a / PONTOS) * Math.PI * 2;
					const k =
						1 +
						0.14 * Math.sin(3 * t + fase[0] + i * 0.22) +
						0.07 * Math.sin(2 * t + fase[1] + i * 0.15) +
						0.04 * Math.sin(4 * t + fase[2] + i * 0.3);
					pontos.push([
						cx + Math.cos(t) * raio * k * 1.3,
						cy + Math.sin(t) * raio * k * 0.9,
					]);
				}
				caminhos += `<path d="${curvaFechada(pontos)}" stroke-width="${
					i % 4 === 0 ? 1.5 : 1
				}"/>`;
			}
			svg.innerHTML = caminhos;
		}

		desenhar();
		let quadro = 0;
		new ResizeObserver(() => {
			cancelAnimationFrame(quadro);
			quadro = requestAnimationFrame(desenhar);
		}).observe(svg);
	}

	function iniciarAtalhos() {
		const dados = document.getElementById("inicio-dados");
		const dialogo = document.getElementById("inicio-atalhos-dialog");
		const abrir = document.querySelector("[data-inicio-abrir-atalhos]");
		if (!dados || !dialogo || !abrir) return;

		const {
			modulos,
			fixados: fixadosIniciais,
			max,
			contadores,
		} = JSON.parse(dados.textContent);
		const porChave = Object.fromEntries(modulos.map((m) => [m.chave, m]));
		let fixados = fixadosIniciais.filter((c) => porChave[c]);
		const lista = dialogo.querySelector("[data-inicio-modulos]");
		const contagem = dialogo.querySelector("[data-inicio-contagem]");
		const salvar = dialogo.querySelector("[data-inicio-salvar-atalhos]");

		const linha = (m, i, fixado) => `
			<div class="inicio-modulo">
				<span class="inicio-modulo__icone">${icone(m.icone, "sm")}</span>
				<span class="inicio-modulo__nome">${esc(m.rotulo)}</span>
				${
					fixado
						? `<button type="button" class="btn-sm-icon-ghost" data-subir="${esc(
								m.chave
						  )}" aria-label="Mover ${esc(m.rotulo)} para cima" ${
								i === 0 ? "disabled" : ""
						  }>${icone("arrow-up", "sm")}</button>
						   <button type="button" class="btn-sm-icon-ghost" data-descer="${esc(
								m.chave
							)}" aria-label="Mover ${esc(m.rotulo)} para baixo" ${
								i === fixados.length - 1 ? "disabled" : ""
						  }>${icone("arrow-down", "sm")}</button>`
						: ""
				}
				<button type="button" class="inicio-fixar" data-fixar="${esc(m.chave)}" aria-pressed="${fixado}" ${
			!fixado && fixados.length >= max ? "disabled" : ""
		}>
					${icone(fixado ? "check" : "pin", "sm")}${fixado ? "Fixado" : "Fixar"}
				</button>
			</div>`;

		function desenhar() {
			const resto = modulos.filter((m) => !fixados.includes(m.chave));
			lista.innerHTML =
				`<p class="inicio-modulos__grupo">Na página inicial</p>` +
				(fixados.map((c, i) => linha(porChave[c], i, true)).join("") ||
					`<p class="inicio-nada">Nenhum atalho fixado.</p>`) +
				(resto.length
					? `<p class="inicio-modulos__grupo">Outros módulos que você acessa</p>` +
					  resto.map((m, i) => linha(m, i, false)).join("")
					: "");
			contagem.textContent = `${fixados.length} de ${max} fixados`;
		}

		function desenharNav() {
			const nav = document.querySelector("[data-inicio-atalhos]");
			nav.replaceChildren();
			if (!fixados.length) {
				const vazio = document.createElement("p");
				vazio.className = "inicio-nada";
				vazio.textContent = `Nenhum atalho fixado. Use “Personalizar” para escolher até ${max}.`;
				nav.append(vazio);
			}
			fixados.forEach((c) => {
				const m = porChave[c];
				// Número sempre: o contador vem do JSON da página e vai para o innerHTML.
				const n = Number(contadores[c]) || 0;
				const a = document.createElement("a");
				a.href = m.url;
				a.className = "inicio-atalho" + (n ? " is-quente" : "");
				a.innerHTML = `<span class="inicio-atalho__icone">${icone(m.icone)}${
					n
						? `<span class="inicio-atalho__contador" aria-label="${n} pendentes">${n}</span>`
						: ""
				}</span><span class="inicio-atalho__rotulo">${esc(m.rotulo)}</span>`;
				nav.append(a);
			});
		}

		function focar(seletor) {
			const alvo = lista.querySelector(seletor);
			if (!alvo || alvo.disabled) return false;
			alvo.focus();
			return true;
		}

		lista.addEventListener("click", (e) => {
			const botao = e.target.closest("button");
			if (!botao) return;
			const { fixar, subir, descer } = botao.dataset;
			if (fixar) {
				const i = fixados.indexOf(fixar);
				if (i >= 0) fixados.splice(i, 1);
				else if (fixados.length < max) fixados.push(fixar);
				desenhar();
				focar(`[data-fixar="${fixar}"]`);
			} else if (subir || descer) {
				const chave = subir || descer;
				const i = fixados.indexOf(chave);
				const j = subir ? i - 1 : i + 1;
				if (j < 0 || j >= fixados.length) return;
				[fixados[i], fixados[j]] = [fixados[j], fixados[i]];
				desenhar();
				focar(`[data-${subir ? "subir" : "descer"}="${chave}"]`) ||
					focar(`[data-fixar="${chave}"]`);
			}
		});

		abrir.addEventListener("click", () => {
			desenhar();
			dialogo.showModal();
		});

		salvar.addEventListener("click", async () => {
			salvar.disabled = true;
			try {
				const resposta = await fetch("/api/method/gris.api.inicio_painel.salvar_atalhos", {
					method: "POST",
					headers: {
						"Content-Type": "application/json",
						Accept: "application/json",
						"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
					},
					body: JSON.stringify({ modulos: fixados }),
				});
				if (!resposta.ok) throw new Error(String(resposta.status));
				const corpo = await resposta.json();
				fixados = (corpo.message && corpo.message.atalhos) || fixados;
				desenharNav();
				dialogo.close();
			} catch (erro) {
				contagem.textContent = "Não foi possível salvar. Tente novamente.";
			} finally {
				salvar.disabled = false;
			}
		});
	}

	function iniciar() {
		desenharTopo();
		iniciarAtalhos();
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
	else iniciar();
})();
