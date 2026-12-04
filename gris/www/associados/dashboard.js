// Portal page client script for /associados
// Usa Apache ECharts como biblioteca única de gráficos.

(async function () {
	// Obtém as cores do design system (Paul Tol Bright, colorblind safe)
	function getChartColors() {
		const style = getComputedStyle(document.documentElement);
		// Suporta até 7 cores
		return [
			style.getPropertyValue("--chart-1").trim(),
			style.getPropertyValue("--chart-2").trim(),
			style.getPropertyValue("--chart-3").trim(),
			style.getPropertyValue("--chart-4").trim(),
			style.getPropertyValue("--chart-5").trim(),
			style.getPropertyValue("--chart-6").trim(),
			style.getPropertyValue("--chart-7").trim(),
		];
	}

	const chartIds = [
		"chart-ramos-categorias",
		"chart-vencimentos-registro",
		"chart-ativos-mensal",
		"chart-novos-mensal",
		"chart-evasao-mensal",
	];

	const ensureEcharts = () =>
		new Promise((resolve, reject) => {
			if (window.echarts) {
				resolve();
				return;
			}

			const existing = document.querySelector('script[data-gris-echarts="1"]');
			if (existing) {
				existing.addEventListener(
					"load",
					() =>
						window.echarts ? resolve() : reject(new Error("ECharts não disponível")),
					{
						once: true,
					}
				);
				existing.addEventListener(
					"error",
					() => reject(new Error("Falha ao carregar ECharts")),
					{ once: true }
				);
				return;
			}

			const script = document.createElement("script");
			script.dataset.grisEcharts = "1";
			script.src = "/assets/gris/vendor/echarts/echarts.min.js";
			script.onload = () => {
				if (window.echarts) {
					resolve();
				} else {
					reject(new Error("ECharts não disponível"));
				}
			};
			script.onerror = () => reject(new Error("Falha ao carregar ECharts"));
			document.head.appendChild(script);
		});

	function getFormFilters(form) {
		const fd = new FormData(form);
		const filters = {};
		["categoria", "ramo", "secao", "funcao"].forEach((k) => {
			const v = (fd.get(k) || "").trim();
			if (v) filters[k] = v;
		});
		return filters;
	}

	function setText(id, value) {
		const el = document.getElementById(id);
		if (el) el.textContent = value;
	}

	function formatPct(v) {
		return `${v != null ? v : 0}%`;
	}

	function formatNumber(v) {
		return Number(v || 0).toLocaleString("pt-BR");
	}

	function isMobile() {
		return window.innerWidth < 640;
	}

	function axisLabelConfig() {
		return {
			interval: 0,
			rotate: 0,
			hideOverlap: true,
			fontSize: isMobile() ? 10 : 12,
			formatter: (label, indice) => {
				if (!isMobile()) return label;
				// "jan 2026" → "jan" (o subtítulo já diz o período); o ano só marca a virada.
				const mes = /^([a-zç]{3})\.? (\d{4})$/i.exec(label);
				if (mes) return indice > 0 && mes[1] === "jan" ? `jan/${mes[2].slice(2)}` : mes[1];
				const map = {
					"Não se aplica": "N/A",
					Escoteiro: "Esc.",
					Pioneiro: "Pion.",
					Sênior: "Sên.",
				};
				return map[label] || label;
			},
		};
	}

	function baseOption({ legendTop = 0, gridTop = 56, yAxisName = "" } = {}) {
		// Fonte, cores de eixo, grade, tooltip e legenda vêm do tema (window.GrisCharts).
		const tema = window.GrisCharts ? window.GrisCharts.base() : {};
		return {
			aria: { enabled: true },
			color: getChartColors(),
			animationDuration: 450,
			animationDurationUpdate: 300,
			textStyle: tema.textStyle,
			tooltip: {
				...(tema.tooltip || {}),
				trigger: "axis",
				confine: true,
				className: "echarts-tooltip-modern",
				axisPointer: { type: "shadow" },
			},
			legend: {
				...(tema.legend || {}),
				// Legenda simples que quebra linha (a paginada "◀ 1/2 ▶" cortava no celular).
				type: "plain",
				top: legendTop,
			},
			grid: {
				left: 12,
				right: 12,
				top: gridTop,
				// containLabel já reserva o espaço dos rótulos; margem extra só deixava um vazio.
				bottom: 8,
				containLabel: true,
			},
			xAxis: {
				...(tema.xAxis || {}),
				type: "category",
				axisTick: { show: false },
				axisLabel: {
					...((tema.xAxis && tema.xAxis.axisLabel) || {}),
					...axisLabelConfig(),
				},
			},
			yAxis: {
				...(tema.yAxis || {}),
				type: "value",
				// O título do cartão já diz a unidade; o nome do eixo grudava na legenda.
				name: "",
				minInterval: 1,
			},
		};
	}

	function getChart(id) {
		const target = document.getElementById(id);
		if (!target || !window.echarts) return null;
		const existing = window.echarts.getInstanceByDom(target);
		if (existing) return existing;
		target.innerHTML = "";
		return window.echarts.init(target);
	}

	function disposeChart(id) {
		const target = document.getElementById(id);
		if (!target || !window.echarts) return;
		const instance = window.echarts.getInstanceByDom(target);
		if (instance) instance.dispose();
	}

	function resizeRenderedCharts() {
		if (!window.echarts) return;
		chartIds.forEach((id) => {
			const target = document.getElementById(id);
			if (!target) return;
			const instance = window.echarts.getInstanceByDom(target);
			if (instance) instance.resize();
		});
	}

	function setChartMessage(id, text) {
		disposeChart(id);
		const target = document.getElementById(id);
		if (target)
			target.innerHTML = `<div class="text-sm text-muted-foreground chart-message">${text}</div>`;
	}

	function updateCards(cards = {}) {
		if (!cards.ativos) return;

		setText("card-ativos-total", cards.ativos.total);
		setText("card-ativos-benef", cards.ativos.beneficiarios);
		setText("card-ativos-adultos", cards.ativos.adultos);
		setText("card-ativos-outros", cards.ativos.outros);

		if (cards.registro_valido) {
			setText("card-reg-valido-total", cards.registro_valido.total);
			setText("card-reg-valido-pct", formatPct(cards.registro_valido.pct));
		}
		if (cards.registro_vencido) {
			setText("card-reg-vencido-total", cards.registro_vencido.total);
			setText("card-reg-vencido-pct", formatPct(cards.registro_vencido.pct));
		}
		if (cards.registro_isento) {
			setText("card-reg-isento-total", cards.registro_isento.total);
			setText("card-reg-isento-pct", formatPct(cards.registro_isento.pct));
		}
		if (cards.registro_provisorio) {
			setText("card-reg-provisorio-total", cards.registro_provisorio.total);
			setText("card-reg-provisorio-pct", formatPct(cards.registro_provisorio.pct));
		}
	}

	function setLoadingState() {
		setText("card-ativos-total", "--");
		setText("card-ativos-benef", "--");
		setText("card-ativos-adultos", "--");
		setText("card-ativos-outros", "--");
		setText("card-reg-valido-total", "--");
		setText("card-reg-valido-pct", "--%");
		setText("card-reg-vencido-total", "--");
		setText("card-reg-vencido-pct", "--%");
		setText("card-reg-isento-total", "--");
		setText("card-reg-isento-pct", "--%");
		setText("card-reg-provisorio-total", "--");
		setText("card-reg-provisorio-pct", "--%");

		chartIds.forEach((id) => setChartMessage(id, "Carregando..."));
	}

	function renderRamoCategoriaChart(chartData) {
		if (!chartData || !Array.isArray(chartData.labels) || !chartData.labels.length) {
			setChartMessage("chart-ramos-categorias", "Sem dados para os filtros selecionados.");
			return;
		}

		const chart = getChart("chart-ramos-categorias");
		if (!chart) return;
		const datasets = Array.isArray(chartData.datasets) ? chartData.datasets : [];

		chart.setOption(
			{
				...baseOption({ yAxisName: "Associados" }),
				xAxis: {
					...baseOption().xAxis,
					data: chartData.labels,
				},
				tooltip: {
					...baseOption().tooltip,
					formatter: (params) => {
						const rows = params
							.map(
								(item) =>
									`${item.marker}${item.seriesName}: <strong>${formatNumber(
										item.value
									)}</strong> associados`
							)
							.join("<br/>");
						return `<strong>${params[0]?.axisValue || ""}</strong><br/>${rows}`;
					},
				},
				series: datasets.map((ds) => ({
					name: ds.name,
					type: "bar",
					stack: "ativos",
					barMaxWidth: 34,
					emphasis: { focus: "series" },
					data: Array.isArray(ds.values) ? ds.values : [],
				})),
			},
			true
		);
	}

	function renderVencimentosRegistroChart(chartData) {
		if (!chartData || !Array.isArray(chartData.labels) || !chartData.labels.length) {
			setChartMessage("chart-vencimentos-registro", "Sem dados para os próximos 6 meses.");
			return;
		}

		const chart = getChart("chart-vencimentos-registro");
		if (!chart) return;
		const datasets = Array.isArray(chartData.datasets) ? chartData.datasets : [];

		chart.setOption(
			{
				...baseOption({ yAxisName: "Associados", gridTop: datasets.length > 1 ? 56 : 28 }),
				xAxis: {
					...baseOption().xAxis,
					data: chartData.labels,
				},
				tooltip: {
					...baseOption().tooltip,
					formatter: (params) => {
						const rows = params
							.map(
								(item) =>
									`${item.marker}${item.seriesName}: <strong>${formatNumber(
										item.value
									)}</strong> associados`
							)
							.join("<br/>");
						return `<strong>${params[0]?.axisValue || ""}</strong><br/>${rows}`;
					},
				},
				legend: { ...baseOption().legend, show: datasets.length > 1 },
				series: datasets.map((ds, indice) => {
					const valores = Array.isArray(ds.values) ? ds.values : [];
					const ultima = indice === datasets.length - 1;
					const ambar = window.GrisCharts
						? window.GrisCharts.token("--warning")
						: "#f59e0b";
					return {
						name: ds.name,
						type: "bar",
						stack: "vencimentos",
						barMaxWidth: 34,
						emphasis: { focus: "series" },
						// Com uma série só, o mês corrente (o primeiro) vai em âmbar: é o que vence já.
						data:
							datasets.length === 1
								? valores.map((v, i) =>
										i === 0 ? { value: v, itemStyle: { color: ambar } } : v
								  )
								: valores,
						label: ultima
							? {
									show: true,
									position: "top",
									fontWeight: 600,
									formatter: (p) => (p.value ? p.value : ""),
							  }
							: undefined,
					};
				}),
			},
			true
		);
	}

	function renderAtivosMensalChart(chartData) {
		if (!chartData || !Array.isArray(chartData.labels) || !chartData.labels.length) {
			setChartMessage("chart-ativos-mensal", "Sem dados para os últimos 12 meses.");
			return;
		}

		const chart = getChart("chart-ativos-mensal");
		if (!chart) return;
		const firstDs = (chartData.datasets || [])[0] || {};

		chart.setOption(
			{
				...baseOption({ yAxisName: "Ativos", gridTop: 16 }),
				legend: { show: false },
				xAxis: {
					...baseOption().xAxis,
					data: chartData.labels,
				},
				tooltip: {
					...baseOption().tooltip,
					axisPointer: { type: "line" },
					formatter: (params) => {
						const item = params[0];
						if (!item) return "";
						return `<strong>${item.axisValue}</strong><br/>${item.marker}${
							firstDs.name || "Ativos"
						}: <strong>${formatNumber(item.value)}</strong>`;
					},
				},
				series: [
					{
						name: firstDs.name || "Ativos",
						type: "line",
						symbol: "circle",
						symbolSize: 7,
						smooth: 0.25,
						lineStyle: { width: 3, type: "solid" },
						data: Array.isArray(firstDs.values) ? firstDs.values : [],
					},
				],
			},
			true
		);
	}

	function renderNovosMensalChart(chartData) {
		if (!chartData || !Array.isArray(chartData.labels) || !chartData.labels.length) {
			setChartMessage("chart-novos-mensal", "Sem dados para os últimos 12 meses.");
			return;
		}

		const chart = getChart("chart-novos-mensal");
		if (!chart) return;
		const firstDs = (chartData.datasets || [])[0] || {};

		chart.setOption(
			{
				...baseOption({ yAxisName: "Novos", gridTop: 16 }),
				legend: { show: false },
				xAxis: {
					...baseOption().xAxis,
					data: chartData.labels,
				},
				tooltip: {
					...baseOption().tooltip,
					formatter: (params) => {
						const item = params[0];
						if (!item) return "";
						return `<strong>${item.axisValue}</strong><br/>${item.marker}${
							firstDs.name || "Novos"
						}: <strong>${formatNumber(item.value)}</strong>`;
					},
				},
				series: [
					{
						name: firstDs.name || "Novos",
						type: "bar",
						barMaxWidth: 34,
						emphasis: { focus: "series" },
						data: Array.isArray(firstDs.values) ? firstDs.values : [],
					},
				],
			},
			true
		);
	}

	function renderEvasaoMensalChart(chartData) {
		if (!chartData || !Array.isArray(chartData.labels) || !chartData.labels.length) {
			setChartMessage("chart-evasao-mensal", "Sem dados para os últimos 12 meses.");
			return;
		}

		const chart = getChart("chart-evasao-mensal");
		if (!chart) return;
		const datasets = Array.isArray(chartData.datasets) ? chartData.datasets : [];
		const dsEvasao = datasets.find((d) => /Evasão$/i.test(d.name || "")) || datasets[0] || {};
		const dsTaxa =
			datasets.find((d) => /Taxa Evasão/i.test(d.name || "")) || datasets[1] || {};

		chart.setOption(
			{
				...baseOption({ yAxisName: "Evasões" }),
				xAxis: {
					...baseOption().xAxis,
					data: chartData.labels,
				},
				yAxis: [
					{
						type: "value",
						name: "Evasões",
						minInterval: 1,
					},
					{
						type: "value",
						name: "Taxa (%)",
						min: 0,
						max: 100,
						axisLabel: {
							formatter: (v) => `${v}%`,
						},
					},
				],
				tooltip: {
					...baseOption().tooltip,
					formatter: (params) => {
						const rows = params
							.map((item) => {
								const suffix =
									item.seriesName === (dsTaxa.name || "Taxa Evasão (%)")
										? "%"
										: "";
								return `${item.marker}${item.seriesName}: <strong>${formatNumber(
									item.value
								)}${suffix}</strong>`;
							})
							.join("<br/>");
						return `<strong>${params[0]?.axisValue || ""}</strong><br/>${rows}`;
					},
				},
				series: [
					{
						name: dsEvasao.name || "Evasão",
						type: "bar",
						yAxisIndex: 0,
						barMaxWidth: 34,
						emphasis: { focus: "series" },
						data: Array.isArray(dsEvasao.values) ? dsEvasao.values : [],
					},
					{
						name: dsTaxa.name || "Taxa Evasão (%)",
						type: "line",
						yAxisIndex: 1,
						symbol: "triangle",
						symbolSize: 8,
						smooth: 0.25,
						lineStyle: {
							width: 3,
							type: "dashed",
						},
						data: Array.isArray(dsTaxa.values) ? dsTaxa.values : [],
					},
				],
			},
			true
		);
	}

	async function refreshDashboard(filters) {
		try {
			await ensureEcharts();
			setLoadingState();
			const r = await frappe.call({
				method: "gris.www.associados.dashboard.get_associados_dashboard",
				args: filters,
			});
			const data = r.message || {};

			updateCards(data.cards);
			renderRamoCategoriaChart(data.chart);
			renderVencimentosRegistroChart(data.chart_vencimentos);
			renderAtivosMensalChart(data.chart_ativos_mensal);
			renderNovosMensalChart(data.chart_novos_mensal);
			renderEvasaoMensalChart(data.chart_evasao_mensal);
		} catch (e) {
			console.warn("Erro ao atualizar dashboard", e);
			chartIds.forEach((id) => setChartMessage(id, "Erro ao carregar gráfico."));
		}
	}

	function bindChartResizeHandlers() {
		let resizeFrame = null;

		const scheduleResize = () => {
			if (resizeFrame !== null) {
				window.cancelAnimationFrame(resizeFrame);
			}

			resizeFrame = window.requestAnimationFrame(() => {
				resizeFrame = null;
				resizeRenderedCharts();
			});
		};

		window.addEventListener("resize", scheduleResize);

		document.addEventListener("basecoat:sidebar-state", () => {
			scheduleResize();
			window.setTimeout(scheduleResize, 320);
		});

		if (typeof window.ResizeObserver !== "function") {
			return;
		}

		const resizeObserver = new window.ResizeObserver(() => {
			scheduleResize();
		});

		chartIds.forEach((id) => {
			const target = document.getElementById(id);
			if (target) resizeObserver.observe(target);
		});
	}

	frappe.ready(async () => {
		const form = document.getElementById("assoc-dashboard-filters");
		if (form) {
			form.addEventListener("submit", async (e) => {
				e.preventDefault();
				await refreshDashboard(getFormFilters(form));
			});
			form.addEventListener("reset", () => {
				setTimeout(() => {
					form.querySelectorAll(".select").forEach((el) => {
						el.value = "";
					});
					refreshDashboard({});
				}, 0);
			});
		}

		bindChartResizeHandlers();
		let ultimosFiltros = {};
		if (form) {
			form.addEventListener("submit", () => {
				ultimosFiltros = getFormFilters(form);
			});
		}
		// Modo escuro: redesenha com as cores do tema novo.
		if (window.GrisCharts) {
			window.GrisCharts.aoTrocarTema(() => {
				chartIds.forEach((id) => disposeChart(id));
				refreshDashboard(ultimosFiltros);
			});
		}
		const toggle = document.querySelector(".assoc-filtros-toggle");
		if (toggle && form) {
			toggle.addEventListener("click", () => {
				const aberto = form.classList.toggle("is-aberto");
				toggle.setAttribute("aria-expanded", String(aberto));
			});
		}
		await refreshDashboard({});
	});
})();
