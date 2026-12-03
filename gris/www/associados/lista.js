// JS específico da página Lista de Associados (auto-carregado pelo Frappe quando está ao lado do .html)

frappe.ready(() => {
	const tableEl = document.getElementById("associadosTable");
	const listEl = tableEl?.querySelector("tbody");
	const form = document.getElementById("assoc-filters");
	const resetBtn = document.getElementById("btn-reset");
	const createUsersBtn = document.getElementById("btn-create-users");
	const confirmDlg = document.getElementById("modalCreateUsersConfirm");
	const resultDlg = document.getElementById("modalCreateUsersResult");
	const confirmCreateUsersBtn = document.getElementById("btn-confirm-create-users");
	const resultBody = document.getElementById("create-users-result-body");

	if (!listEl || !form) return;

	// ── Column definitions ──────────────────────────────────────────────────────
	// A ordem precisa bater com os `headers` da macro table em lista.html.
	// Nº registro e função já aparecem na linha secundária do nome: começam ocultos.
	const COLUMNS = [
		{ key: "nome_completo", label: "Nome", field: "nome_completo", always: true },
		{ key: "registro", label: "Nº Registro", field: "registro", hidden: true },
		{ key: "categoria", label: "Categoria", field: "categoria" },
		{ key: "ramo", label: "Ramo", field: "ramo" },
		{ key: "secao", label: "Seção", field: "secao" },
		{ key: "funcao", label: "Função", field: "funcao", hidden: true },
		{ key: "validade_registro", label: "Validade do Registro", field: "validade_registro" },
		{ key: "dias_restantes", label: "Dias Restantes", field: null },
		{ key: "status", label: "Status", field: "status", always: true },
	];

	const STORAGE_KEY = "gris_assoc_lista_col_vis_v2";
	const mobileListEl = document.getElementById("assocListaMobile");
	const RAMO_KEY = {
		Filhotes: "filhotes",
		Lobinho: "lobinho",
		Escoteiro: "escoteiro",
		Sênior: "senior",
		Pioneiro: "pioneiro",
	};

	// ── Column visibility ───────────────────────────────────────────────────────
	function loadColVisibility() {
		const defaults = Object.fromEntries(COLUMNS.map((c) => [c.key, !c.hidden]));
		try {
			const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
			if (saved && typeof saved === "object") {
				// ensure always-on columns are never stored as hidden
				COLUMNS.filter((c) => c.always).forEach((c) => {
					saved[c.key] = true;
				});
				return { ...defaults, ...saved };
			}
		} catch (_) {
			/* ignore */
		}
		return defaults;
	}

	function saveColVisibility(vis) {
		try {
			localStorage.setItem(STORAGE_KEY, JSON.stringify(vis));
		} catch (_) {
			/* ignore */
		}
	}

	let colVisible = loadColVisibility();

	function getColspan() {
		return COLUMNS.filter((c) => colVisible[c.key]).length;
	}

	function applyThVisibility() {
		const ths = tableEl.querySelectorAll("thead th");
		COLUMNS.forEach((col, idx) => {
			if (ths[idx]) ths[idx].style.display = colVisible[col.key] ? "" : "none";
		});
	}

	// ── Helpers ─────────────────────────────────────────────────────────────────
	function formatDate(dateStr) {
		if (!dateStr) return null;
		const d = new Date(dateStr + "T00:00:00");
		if (isNaN(d)) return null;
		return d.toLocaleDateString("pt-BR");
	}

	function daysUntil(dateStr) {
		if (!dateStr) return null;
		const today = new Date();
		today.setHours(0, 0, 0, 0);
		const exp = new Date(dateStr + "T00:00:00");
		if (isNaN(exp)) return null;
		return Math.round((exp - today) / 86400000);
	}

	function renderDiasRestantes(dateStr) {
		const days = daysUntil(dateStr);
		if (days === null) return '<span class="text-muted-foreground">—</span>';
		const plural = (n) => `${n} ${n === 1 ? "dia" : "dias"}`;
		if (days > 30) return `<span class="dias-ok">${plural(days)}</span>`;
		if (days > 0) return `<span class="dias-warn">${plural(days)}</span>`;
		if (days === 0) return '<span class="dias-danger">Vence hoje</span>';
		return `<span class="dias-danger">há ${plural(Math.abs(days))}</span>`;
	}

	function iniciais(nome) {
		const partes = String(nome || "")
			.trim()
			.split(/\s+/)
			.filter(Boolean);
		if (!partes.length) return "?";
		const primeira = partes[0][0];
		const ultima = partes.length > 1 ? partes[partes.length - 1][0] : "";
		return (primeira + ultima).toUpperCase();
	}

	function ramoChip(ramo) {
		if (!ramo) return '<span class="text-muted-foreground">—</span>';
		const chave = RAMO_KEY[ramo];
		const ponto = chave
			? `<span class="assoc-ramo-ponto" style="--c: var(--ramo-${chave})"></span>`
			: "";
		return `<span class="assoc-chip">${ponto}${frappe.utils.escape_html(ramo)}</span>`;
	}

	// ── Render helpers ──────────────────────────────────────────────────────────
	function renderLoading() {
		listEl.innerHTML = `
      <tr>
        <td colspan="${getColspan()}">
          <div class="assoc-loading">
            <span class="spinner" role="status" aria-label="Carregando"></span>
            <span>Carregando associados…</span>
          </div>
        </td>
      </tr>`;
	}

	function renderEmpty(title, description) {
		if (mobileListEl) mobileListEl.innerHTML = "";
		listEl.innerHTML = `
      <tr>
        <td colspan="${getColspan()}">
          <section class="empty">
            <div class="empty-media">
              <img src="/assets/gris/images/gris-character/gris-search.png" alt="" class="empty-image empty-image--md" loading="lazy" decoding="async" />
            </div>
            <h2>${frappe.utils.escape_html(title)}</h2>
            <p>${frappe.utils.escape_html(description)}</p>
          </section>
        </td>
      </tr>`;
	}

	function statusPill(status) {
		const variante = status === "Válido" ? "ok" : status === "Vencido" ? "danger" : "warn";
		const rotulo = status === "Válido" || status === "Vencido" ? status : "Desconhecido";
		return `<span class="assoc-status assoc-status--${variante}"><span class="assoc-status__ponto" aria-hidden="true"></span>${rotulo}</span>`;
	}

	function badge(text, variant) {
		if (!text) return '<span class="text-muted-foreground">—</span>';
		const cls = variant === "outline" ? "badge-outline" : `badge-${variant}`;
		return `<span class="${cls}">${frappe.utils.escape_html(text)}</span>`;
	}

	let lastRows = [];

	function render(rows) {
		lastRows = rows;
		if (!rows.length) {
			renderEmpty("Nenhum associado encontrado", "Tente ajustar os filtros acima.");
			return;
		}

		const v = colVisible;

		const linhas = rows.map((row) => {
			const nomeCru = row.nome_completo || row.name || "—";
			const nome = frappe.utils.escape_html(nomeCru);
			const registro = frappe.utils.escape_html(row.registro || "");
			const funcao = frappe.utils.escape_html(row.funcao || "");
			const status = row.status || "Desconhecido";
			const ramo = row.ramo && row.ramo !== "Não se aplica" ? row.ramo : "";
			const link = `/associados/detalhe?name=${encodeURIComponent(row.name)}`;
			const sub = [registro ? `Nº ${registro}` : "", funcao].filter(Boolean).join(" · ");
			const muted = (texto) =>
				texto
					? `<span class="text-muted-foreground">${frappe.utils.escape_html(
							texto
					  )}</span>`
					: '<span class="text-muted-foreground">—</span>';
			return { row, nome, iniciais: iniciais(nomeCru), sub, status, ramo, link, muted };
		});

		listEl.innerHTML = linhas
			.map(({ row, nome, iniciais: ini, sub, status, ramo, link, muted }) => {
				return `
        <tr class="assoc-table-row" data-href="${link}" tabindex="0">
          ${
				v.nome_completo
					? `<td><span class="assoc-lead"><span class="assoc-iniciais" aria-hidden="true">${ini}</span><span class="assoc-lead__texto"><span class="assoc-name">${nome}</span>${
							sub ? `<span class="assoc-sub">${sub}</span>` : ""
					  }</span></span></td>`
					: ""
			}
          ${v.registro ? `<td>${muted(row.registro)}</td>` : ""}
          ${v.categoria ? `<td>${muted(row.categoria)}</td>` : ""}
          ${v.ramo ? `<td>${ramoChip(ramo)}</td>` : ""}
          ${v.secao ? `<td>${muted(row.secao)}</td>` : ""}
          ${v.funcao ? `<td>${muted(row.funcao)}</td>` : ""}
          ${
				v.validade_registro
					? `<td class="tabular-nums">${formatDate(row.validade_registro) || "—"}</td>`
					: ""
			}
          ${
				v.dias_restantes
					? `<td class="tabular-nums">${renderDiasRestantes(row.validade_registro)}</td>`
					: ""
			}
          ${v.status ? `<td class="assoc-status-cell">${statusPill(status)}</td>` : ""}
        </tr>`;
			})
			.join("");

		if (mobileListEl) {
			mobileListEl.innerHTML = linhas
				.map(
					({ row, nome, iniciais: ini, status, ramo, link }) => `
        <li>
          <a class="assoc-m" href="${link}">
            <span class="assoc-iniciais" aria-hidden="true">${ini}</span>
            <span class="assoc-m__nome">${nome}</span>
            ${statusPill(status)}
            <span class="assoc-m__meta">${ramo ? ramoChip(ramo) : ""}${
						row.secao ? `<span>${frappe.utils.escape_html(row.secao)}</span>` : ""
					}${
						row.validade_registro
							? `<span>${renderDiasRestantes(row.validade_registro)}</span>`
							: ""
					}</span>
          </a>
        </li>`
				)
				.join("");
		}
	}

	function getFormFilters() {
		const fd = new FormData(form);
		const get = (k) => (fd.get(k) || "").trim();
		return {
			nome: get("nome"),
			categoria: get("categoria"),
			ramo: get("ramo"),
			secao: get("secao"),
			funcao: get("funcao"),
			status: get("status"),
			status_no_grupo: get("status_no_grupo"),
		};
	}

	async function fetchList() {
		renderLoading();
		const f = getFormFilters();
		const filters = [];
		if (f.status_no_grupo)
			filters.push(["Associado", "status_no_grupo", "=", f.status_no_grupo]);
		if (f.nome) filters.push(["Associado", "nome_completo", "like", `%${f.nome}%`]);
		if (f.categoria) filters.push(["Associado", "categoria", "=", f.categoria]);
		if (f.funcao) filters.push(["Associado", "funcao", "=", f.funcao]);
		if (f.secao) filters.push(["Associado", "secao", "=", f.secao]);
		if (f.ramo) filters.push(["Associado", "ramo", "=", f.ramo]);
		if (f.status) filters.push(["Associado", "status", "=", f.status]);

		try {
			const r = await frappe.call({
				method: "frappe.client.get_list",
				args: {
					doctype: "Associado",
					fields: [
						"name",
						"nome_completo",
						"registro",
						"status",
						"ramo",
						"categoria",
						"funcao",
						"secao",
						"validade_registro",
					],
					filters,
					limit_page_length: 500,
					order_by: "nome_completo asc",
				},
			});
			render(r.message || []);
		} catch (e) {
			console.warn("Erro ao carregar lista de associados", e);
			renderEmpty("Erro ao carregar a lista", "Tente recarregar a página.");
		}
	}

	function resetSelectsToDefault() {
		form.querySelectorAll(".select").forEach((el) => {
			el.value = el.id === "f-status-grupo" ? "Ativo" : "";
		});
	}

	// Listener delegado para navegação ao detalhe (clique e Enter na linha)
	listEl.addEventListener("click", (e) => {
		const tr = e.target.closest("tr[data-href]");
		if (tr) window.location.href = tr.dataset.href;
	});
	listEl.addEventListener("keydown", (e) => {
		if (e.key !== "Enter") return;
		const tr = e.target.closest("tr[data-href]");
		if (tr) window.location.href = tr.dataset.href;
	});

	// No celular os filtros ficam recolhidos atrás do botão "Filtros".
	const filtrosToggle = document.querySelector(".assoc-filtros-toggle");
	if (filtrosToggle) {
		filtrosToggle.addEventListener("click", () => {
			const aberto = form.classList.toggle("is-aberto");
			filtrosToggle.setAttribute("aria-expanded", String(aberto));
		});
	}

	form.addEventListener("submit", (e) => {
		e.preventDefault();
		fetchList();
	});

	form.addEventListener("reset", () => {
		setTimeout(() => {
			resetSelectsToDefault();
			fetchList();
		}, 0);
	});

	if (createUsersBtn && confirmDlg && resultDlg) {
		createUsersBtn.addEventListener("click", () => confirmDlg.showModal());

		confirmDlg.querySelectorAll("[data-dialog-close]").forEach((btn) => {
			btn.addEventListener("click", () => confirmDlg.close());
		});
		resultDlg.querySelectorAll("[data-dialog-close]").forEach((btn) => {
			btn.addEventListener("click", () => resultDlg.close());
		});

		if (confirmCreateUsersBtn) {
			confirmCreateUsersBtn.addEventListener("click", async () => {
				const originalConfirmText = confirmCreateUsersBtn.textContent;
				const originalButtonText = createUsersBtn.textContent;

				confirmCreateUsersBtn.disabled = true;
				confirmCreateUsersBtn.textContent = "Processando…";
				createUsersBtn.disabled = true;
				createUsersBtn.textContent = "Processando…";

				try {
					const response = await frappe.call({
						method: "gris.api.users.user_manager.create_missing_associate_users",
					});
					confirmDlg.close();
					renderResult(response.message || {});
					fetchList();
				} catch (error) {
					console.warn("Erro ao criar usuários pendentes", error);
					confirmDlg.close();
					renderResult({}, true);
				} finally {
					confirmCreateUsersBtn.disabled = false;
					confirmCreateUsersBtn.textContent = originalConfirmText;
					createUsersBtn.disabled = false;
					createUsersBtn.textContent = originalButtonText;
				}
			});
		}
	}

	function renderResult(result, failed = false) {
		if (!resultBody || !resultDlg) return;
		const titleEl = resultDlg.querySelector("h2");
		if (titleEl)
			titleEl.textContent = failed
				? "Erro ao criar usuários"
				: "Criação de usuários concluída";

		if (failed) {
			resultBody.innerHTML =
				'<p class="text-muted-foreground">Não foi possível concluir a criação dos usuários pendentes.</p>';
			resultDlg.showModal();
			return;
		}

		const item = (label, value) => `
      <div class="result-row">
        <span class="result-row__label">${label}</span>
        <span class="result-row__value">${value || 0}</span>
      </div>`;

		resultBody.innerHTML = `
      <div class="result-list">
        ${item("Associados analisados", result.total_associates)}
        ${item("Criados", result.created)}
        ${item("Ignorados (usuário já existe)", result.skipped_existing_user)}
        ${item("Ignorados (status inválido)", result.skipped_invalid_status)}
        ${item("Ignorados (domínio inválido)", result.skipped_invalid_domain)}
        ${item("Ignorados (dados incompletos)", result.skipped_missing_data)}
        ${item("Erros", result.errors)}
      </div>`;
		resultDlg.showModal();
	}

	// ── Column toggle wiring ────────────────────────────────────────────────────
	function initColToggles() {
		const checkboxes = document.querySelectorAll("[data-col-toggle]");
		checkboxes.forEach((cb) => {
			const key = cb.dataset.colToggle;
			cb.checked = colVisible[key] !== false;
			cb.addEventListener("change", () => {
				colVisible[key] = cb.checked;
				saveColVisibility(colVisible);
				applyThVisibility();
				render(lastRows);
			});
		});
	}

	applyThVisibility();
	initColToggles();
	fetchList();
});
