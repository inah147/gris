// Página inicial: curvas de nível do destaque. Os atalhos são escolhidos em /preferencias.
(function () {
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

	function iniciar() {
		desenharTopo();
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
	else iniciar();
})();
