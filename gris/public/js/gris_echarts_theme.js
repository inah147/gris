// Tema compartilhado dos gráficos ECharts do portal Gris.
//
// Concentra o que cada página repetia: carregar o ECharts sob demanda, ler as
// cores do design system (paleta Paul Tol em --chart-*, segura para daltonismo)
// e montar a base de opções (fonte, eixos, grade, tooltip e legenda) a partir dos
// tokens do tema, inclusive no modo escuro. Ver a skill gris-echarts-charts.
//
// Uso:
//   await GrisCharts.carregar();
//   const base = GrisCharts.base();           // grid, tooltip, legend, eixos e textStyle
//   chart.setOption({ ...base, color: GrisCharts.cores(), xAxis: {...base.xAxis, data}, series });
//   GrisCharts.aoTrocarTema(() => redesenhar());
(function () {
	if (window.GrisCharts) return;

	const ECHARTS_SRC = "/assets/gris/vendor/echarts/echarts.min.js";
	let carregando = null;

	function carregar() {
		if (window.echarts) return Promise.resolve(window.echarts);
		if (carregando) return carregando;
		carregando = new Promise((resolve, reject) => {
			const existente = document.querySelector('script[data-gris-echarts="1"]');
			const script = existente || document.createElement("script");
			const ok = () =>
				window.echarts
					? resolve(window.echarts)
					: reject(new Error("ECharts não disponível"));
			script.addEventListener("load", ok, { once: true });
			script.addEventListener(
				"error",
				() => reject(new Error("Falha ao carregar ECharts")),
				{
					once: true,
				}
			);
			if (!existente) {
				script.dataset.grisEcharts = "1";
				script.src = ECHARTS_SRC;
				document.head.appendChild(script);
			}
		});
		return carregando;
	}

	// Resolve um token CSS para uma cor que o canvas/SVG do ECharts entende.
	function token(nome, reserva) {
		const sonda = document.createElement("span");
		sonda.style.color = `var(${nome}, ${reserva || "#888"})`;
		sonda.style.display = "none";
		document.body.appendChild(sonda);
		const cor = getComputedStyle(sonda).color;
		sonda.remove();
		return cor || reserva;
	}

	function cores() {
		return [1, 2, 3, 4, 5, 6, 7].map((i) => token(`--chart-${i}`));
	}

	function base() {
		const ink = token("--foreground", "#151a1e");
		const mut = token("--muted-foreground", "#5d6873");
		const linha = token("--border", "#e6e9ed");
		const fundo = token("--card", "#ffffff");
		const fonte = getComputedStyle(document.body).fontFamily || "Figtree Variable, sans-serif";
		return {
			aria: { enabled: true },
			textStyle: { fontFamily: fonte, color: mut, fontSize: 13 },
			grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
			tooltip: {
				trigger: "axis",
				backgroundColor: fundo,
				borderColor: linha,
				textStyle: { color: ink, fontSize: 13, fontFamily: fonte },
				axisPointer: { type: "shadow", shadowStyle: { color: "rgba(127,127,127,.08)" } },
			},
			legend: {
				top: 0,
				left: 0,
				icon: "circle",
				itemWidth: 9,
				itemHeight: 9,
				textStyle: { color: mut, fontSize: 13, fontFamily: fonte },
			},
			xAxis: {
				type: "category",
				axisLine: { lineStyle: { color: linha } },
				axisTick: { show: false },
				axisLabel: { color: mut },
			},
			yAxis: {
				type: "value",
				splitLine: { lineStyle: { color: linha, type: "dashed" } },
				axisLabel: { color: mut },
			},
		};
	}

	function aoTrocarTema(callback) {
		document.addEventListener("gris:theme-change", () => {
			// Espera o tema aplicar as variáveis antes de ler os tokens.
			requestAnimationFrame(() => callback());
		});
	}

	window.GrisCharts = { carregar, cores, base, token, aoTrocarTema };
})();
