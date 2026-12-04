const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) =>
	String(s ?? "").replace(
		/[&<>"']/g,
		(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
	);
const ic = (n, c = "") => `<svg class="ic ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const brl = (v) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const fmt = (v) =>
	v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const ini = (n) =>
	n
		.split(" ")
		.filter(Boolean)
		.map((p) => p[0])
		.filter((c, i, a) => i === 0 || i === a.length - 1)
		.join("")
		.toUpperCase();
let seed = 11;
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pick = (a) => a[Math.floor(rnd() * a.length)];
const HAS_POP =
	typeof HTMLElement !== "undefined" && HTMLElement.prototype.hasOwnProperty("popover");
const RAMO = {
	filhotes: "Filhotes",
	lobinho: "Lobinho",
	escoteiro: "Escoteiro",
	senior: "Sênior",
	pioneiro: "Pioneiro",
};
const RAMO_KEY = {
	Filhotes: "filhotes",
	Lobinho: "lobinho",
	Escoteiro: "escoteiro",
	Sênior: "senior",
	Pioneiro: "pioneiro",
};
const ramoBadge = (r) =>
	r && RAMO[r]
		? `<span class="badge ramo-b" style="--c:var(--${r})"><span class="dot"></span>${RAMO[r]}</span>`
		: "";
const TODAY = new Date(2026, 11, 3);

/* ---------- popovers ---------- */
function showPop(pop, anchor, opt = {}) {
	if (HAS_POP) {
		try {
			pop.showPopover();
		} catch (e) {}
	} else {
		pop.style.display = "block";
		pop.style.zIndex = 1000;
	}
	placePop(pop, anchor, opt);
}
function hidePop(pop) {
	if (HAS_POP) {
		try {
			pop.hidePopover();
		} catch (e) {}
	} else pop.style.display = "none";
}
function placePop(pop, anchor, { match = true, gap = 6 } = {}) {
	const r = anchor.getBoundingClientRect();
	if (match) pop.style.minWidth = r.width + "px";
	const w = pop.offsetWidth,
		h = pop.offsetHeight,
		W = innerWidth,
		H = innerHeight;
	let top = r.bottom + gap;
	if (top + h > H - 8 && r.top - h - gap > 8) top = r.top - h - gap;
	let left = Math.min(Math.max(8, r.left), W - w - 8);
	pop.style.top = top + "px";
	pop.style.left = left + "px";
}

/* ---------- select / combobox ---------- */
function sel({
	id,
	items,
	value = "",
	ph = "Selecione…",
	search = false,
	searchPh = "Buscar…",
	cls = "",
}) {
	const cur = items.find((i) => i.v === value);
	return `<div class="sel ${cls}" data-sel id="${id}" data-value="${esc(value)}">
<button type="button" class="sel-trigger" aria-haspopup="listbox" aria-expanded="false" ${
		id ? `aria-labelledby="${id}-l ${id}-t"` : ""
	} id="${id}-t"><span class="v ${cur ? "" : "ph"}">${cur ? esc(cur.l) : esc(ph)}</span>${ic(
		search ? "chevrons-up-down" : "chevron-down",
		"sm"
	)}</button>
<div class="pop" ${HAS_POP ? 'popover="auto"' : ""} role="listbox" data-ph="${esc(ph)}">${
		search
			? `<div class="srch">${ic("search", "sm")}<input placeholder="${esc(
					searchPh
			  )}" aria-label="${esc(searchPh)}"></div>`
			: ""
	}<div class="opts">${items
		.map(
			(i) =>
				`<div class="opt" role="option" tabindex="-1" data-v="${esc(
					i.v
				)}" aria-selected="${i.v === value}"><span>${esc(i.l)}${
					i.sub ? `<small>${esc(i.sub)}</small>` : ""
				}</span>${ic("check", "sm")}</div>`
		)
		.join("")}</div><div class="none" hidden>Nada encontrado.</div></div></div>`;
}
function selValue(el, v) {
	const o = $$(".opt", el).find((x) => x.dataset.v === v);
	el.dataset.value = v;
	$$(".opt", el).forEach((x) => x.setAttribute("aria-selected", x === o));
	const s = $(".v", el.querySelector(".sel-trigger"));
	const pop = $(".pop", el);
	s.textContent = o ? $("span", o).firstChild.textContent : pop.dataset.ph;
	s.classList.toggle("ph", !o);
}
function openSel(el) {
	const pop = $(".pop", el),
		tr = $(".sel-trigger", el);
	showPop(pop, tr);
	tr.setAttribute("aria-expanded", "true");
	const s = $(".srch input", pop);
	const cur = $(".opt[aria-selected=true]", pop) || $(".opt", pop);
	$$(".opt", pop).forEach((o) => o.classList.remove("hl"));
	cur && cur.classList.add("hl");
	if (s) {
		s.value = "";
		filterSel(el, "");
		s.focus();
	} else cur && cur.focus();
	cur && cur.scrollIntoView({ block: "nearest" });
}
function closeSel(el, focus = true) {
	const pop = $(".pop", el),
		tr = $(".sel-trigger", el);
	hidePop(pop);
	tr.setAttribute("aria-expanded", "false");
	if (focus) tr.focus();
}
function filterSel(el, q) {
	q = q.toLowerCase();
	let n = 0;
	$$(".opt", el).forEach((o) => {
		const m = o.textContent.toLowerCase().includes(q);
		o.hidden = !m;
		if (m) n++;
	});
	$(".none", el).hidden = n > 0;
	const f = $$(".opt", el).find((o) => !o.hidden);
	$$(".opt", el).forEach((o) => o.classList.toggle("hl", o === f));
}
document.addEventListener("click", (e) => {
	const tr = e.target.closest(".sel-trigger");
	if (tr) {
		const el = tr.closest("[data-sel]");
		tr.getAttribute("aria-expanded") === "true" ? closeSel(el) : openSel(el);
		return;
	}
	const o = e.target.closest(".sel .opt");
	if (o) {
		const el = o.closest("[data-sel]");
		selValue(el, o.dataset.v);
		closeSel(el);
		el.dispatchEvent(new CustomEvent("selchange", { bubbles: true, detail: o.dataset.v }));
	}
});
document.addEventListener(
	"toggle",
	(e) => {
		const p = e.target;
		if (p.classList && p.classList.contains("pop") && e.newState === "closed") {
			const el = p.closest("[data-sel],[data-dp]");
			if (el) {
				const t = $(".sel-trigger,.dp-trigger", el);
				t && t.setAttribute("aria-expanded", "false");
			}
		}
	},
	true
);
document.addEventListener("input", (e) => {
	if (e.target.closest(".sel .srch")) {
		filterSel(e.target.closest("[data-sel]"), e.target.value);
	}
});
document.addEventListener("keydown", (e) => {
	const el = e.target.closest("[data-sel]");
	if (!el) return;
	const pop = $(".pop", el),
		open = $(".sel-trigger", el).getAttribute("aria-expanded") === "true";
	if (!open) {
		if (
			["ArrowDown", "Enter", " "].includes(e.key) &&
			e.target.classList.contains("sel-trigger")
		) {
			e.preventDefault();
			openSel(el);
		}
		return;
	}
	const vis = $$(".opt", pop).filter((o) => !o.hidden);
	let i = vis.findIndex((o) => o.classList.contains("hl"));
	if (e.key === "ArrowDown" || e.key === "ArrowUp") {
		e.preventDefault();
		i = e.key === "ArrowDown" ? Math.min(i + 1, vis.length - 1) : Math.max(i - 1, 0);
		vis.forEach((o) => o.classList.remove("hl"));
		vis[i] &&
			(vis[i].classList.add("hl"),
			vis[i].scrollIntoView({ block: "nearest" }),
			!$(".srch", pop) && vis[i].focus());
	} else if (e.key === "Enter") {
		e.preventDefault();
		vis[i] && vis[i].click();
	} else if (e.key === "Escape") {
		e.preventDefault();
		e.stopPropagation();
		closeSel(el);
	} else if (e.key === "Tab") {
		closeSel(el, false);
	}
});

/* ---------- datepicker ---------- */
const MESES = [
	"janeiro",
	"fevereiro",
	"março",
	"abril",
	"maio",
	"junho",
	"julho",
	"agosto",
	"setembro",
	"outubro",
	"novembro",
	"dezembro",
];
const MES3 = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
const iso = (d) =>
	`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(
		d.getDate()
	).padStart(2, "0")}`;
const br = (s) => {
	if (!s) return "";
	const [y, m, d] = s.split("-");
	return `${d}/${m}/${y}`;
};
function dp({ id, value = "", ph = "Selecione a data" }) {
	return `<div class="dp" data-dp id="${id}" data-value="${value}"><button type="button" class="dp-trigger" aria-haspopup="dialog" aria-expanded="false" id="${id}-t"><span class="v ${
		value ? "" : "ph"
	}">${value ? br(value) : esc(ph)}</span>${ic(
		"calendar-days",
		"sm"
	)}</button><div class="pop cal" ${
		HAS_POP ? 'popover="auto"' : ""
	} role="dialog" aria-label="Escolher data" data-ph="${esc(ph)}"></div></div>`;
}
function drawCal(el) {
	const pop = $(".pop", el);
	const v = el.dataset.value;
	const m = el._m || (v ? new Date(v + "T12:00") : new Date(TODAY));
	el._m = m;
	const y = m.getFullYear(),
		mo = m.getMonth();
	const first = new Date(y, mo, 1);
	const start = new Date(y, mo, 1 - first.getDay());
	let cells = "";
	for (let i = 0; i < 42; i++) {
		const d = new Date(start);
		d.setDate(start.getDate() + i);
		const s = iso(d);
		cells += `<button type="button" class="d ${d.getMonth() !== mo ? "o" : ""} ${
			s === iso(TODAY) ? "t" : ""
		}" data-d="${s}" aria-pressed="${s === v}" aria-label="${d.getDate()} de ${
			MESES[d.getMonth()]
		}">${d.getDate()}</button>`;
	}
	pop.innerHTML = `<header><button type="button" class="iconbtn sm" data-mv="-1" aria-label="Mês anterior">${ic(
		"chevron-left",
		"sm"
	)}</button><b>${
		MESES[mo]
	} ${y}</b><button type="button" class="iconbtn sm" data-mv="1" aria-label="Próximo mês">${ic(
		"chevron-right",
		"sm"
	)}</button></header><div class="grid">${["D", "S", "T", "Q", "Q", "S", "S"]
		.map((w) => `<span class="wd">${w}</span>`)
		.join(
			""
		)}${cells}</div><footer><button type="button" class="btn ghost sm" data-today>Hoje</button><button type="button" class="btn ghost sm" data-clear>Limpar</button></footer>`;
}
function setDp(el, v) {
	el.dataset.value = v;
	const s = $(".v", el);
	s.textContent = v ? br(v) : $(".pop", el).dataset.ph;
	s.classList.toggle("ph", !v);
	el.dispatchEvent(new CustomEvent("selchange", { bubbles: true, detail: v }));
}
document.addEventListener("click", (e) => {
	const tr = e.target.closest(".dp-trigger");
	if (tr) {
		const el = tr.closest("[data-dp]");
		const pop = $(".pop", el);
		if (tr.getAttribute("aria-expanded") === "true") {
			hidePop(pop);
			tr.setAttribute("aria-expanded", "false");
			return;
		}
		el._m = null;
		drawCal(el);
		showPop(pop, tr, { match: false });
		tr.setAttribute("aria-expanded", "true");
		($(".d[aria-pressed=true]", pop) || $(".d.t", pop) || $(".d", pop)).focus();
		return;
	}
	const el = e.target.closest("[data-dp]");
	if (!el) return;
	const pop = $(".pop", el);
	const mv = e.target.closest("[data-mv]");
	if (mv) {
		el._m = new Date(el._m.getFullYear(), el._m.getMonth() + +mv.dataset.mv, 1);
		drawCal(el);
		placePop(pop, $(".dp-trigger", el), { match: false });
		return;
	}
	const d = e.target.closest("[data-d]");
	if (d) {
		setDp(el, d.dataset.d);
		hidePop(pop);
		$(".dp-trigger", el).focus();
		return;
	}
	if (e.target.closest("[data-today]")) {
		setDp(el, iso(TODAY));
		hidePop(pop);
		return;
	}
	if (e.target.closest("[data-clear]")) {
		setDp(el, "");
		hidePop(pop);
		return;
	}
});
document.addEventListener("keydown", (e) => {
	const d = e.target.closest(".cal .d");
	if (!d) return;
	const ds = $$(".cal .d", d.closest(".cal"));
	const i = ds.indexOf(d);
	const k = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
	if (k) {
		e.preventDefault();
		ds[Math.min(Math.max(i + k, 0), ds.length - 1)].focus();
	}
	if (e.key === "Escape") {
		const el = d.closest("[data-dp]");
		hidePop($(".pop", el));
		$(".dp-trigger", el).focus();
	}
});

/* ---------- diálogos ---------- */
function frameRect() {
	const f = $("#frame");
	const r = f.getBoundingClientRect();
	return { left: r.left + 10, top: r.top + 10, width: r.width - 20, height: r.height - 20 };
}
function openDialog({
	size = "",
	title = "",
	desc = "",
	body = "",
	foot = "",
	drawer = false,
	label = "",
}) {
	const d = document.createElement("dialog");
	d.className = "dlg" + (drawer ? " drawer" : "");
	d.setAttribute("aria-label", label || title);
	d.innerHTML = drawer
		? `<div class="panel">${body}</div>`
		: `<div class="panel ${size}"><header><div><h2>${title}</h2>${
				desc ? `<p>${desc}</p>` : ""
		  }</div><button type="button" class="iconbtn" data-x aria-label="Fechar">${ic(
				"x"
		  )}</button></header><div class="body">${body}</div>${
				foot ? `<footer>${foot}</footer>` : ""
		  }</div>`;
	document.body.appendChild(d);
	if (document.body.classList.contains("phone")) {
		const r = frameRect();
		d.classList.add("inphone");
		Object.assign(d.style, {
			left: r.left + "px",
			top: r.top + "px",
			width: r.width + "px",
			height: r.height + "px",
		});
	}
	d.addEventListener("click", (e) => {
		if (e.target === d || e.target.closest("[data-x]")) closeDialog(d);
	});
	d.addEventListener("close", () => setTimeout(() => d.remove(), 10));
	d.showModal();
	const f = $(".body input:not([type=hidden]),.body textarea,.body .sel-trigger", d);
	if (f && !drawer) setTimeout(() => f.focus({ preventScroll: true }), 30);
	return d;
}
function closeDialog(d) {
	if (d && d.open) d.close();
}

/* ---------- toast e dica ---------- */
let tt;
function toast(msg, icon = "check") {
	const t = $("#toast");
	t.innerHTML = `${ic(icon, "sm")}<span>${esc(msg)}</span>`;
	if (HAS_POP) {
		try {
			t.hidePopover();
		} catch (e) {}
		try {
			t.showPopover();
		} catch (e) {}
	} else t.style.display = "flex";
	const inPhone = document.body.classList.contains("phone");
	const r = inPhone ? frameRect() : { left: 0, top: 0, width: innerWidth, height: innerHeight };
	t.style.left = r.left + r.width / 2 - t.offsetWidth / 2 + "px";
	t.style.top = r.top + r.height - t.offsetHeight - (inPhone ? 24 : 92) + "px";
	clearTimeout(tt);
	tt = setTimeout(() => {
		if (HAS_POP) {
			try {
				t.hidePopover();
			} catch (e) {}
		} else t.style.display = "none";
	}, 2600);
}
function showTip(el) {
	const t = $("#tip");
	t.textContent = el.dataset.tip;
	if (HAS_POP) {
		try {
			t.showPopover();
		} catch (e) {}
	} else t.style.display = "block";
	const r = el.getBoundingClientRect();
	let top = r.top - t.offsetHeight - 8;
	if (top < 8) top = r.bottom + 8;
	t.style.top = top + "px";
	t.style.left =
		Math.min(
			Math.max(8, r.left + r.width / 2 - t.offsetWidth / 2),
			innerWidth - t.offsetWidth - 8
		) + "px";
}
function hideTip() {
	const t = $("#tip");
	if (HAS_POP) {
		try {
			t.hidePopover();
		} catch (e) {}
	} else t.style.display = "none";
}
document.addEventListener("mouseover", (e) => {
	const el = e.target.closest("[data-tip]");
	if (el) showTip(el);
});
document.addEventListener("mouseout", (e) => {
	if (e.target.closest("[data-tip]")) hideTip();
});
document.addEventListener("focusin", (e) => {
	const el = e.target.closest("[data-tip]");
	if (el) showTip(el);
});
document.addEventListener("focusout", (e) => {
	if (e.target.closest("[data-tip]")) hideTip();
});

/* ---------- navegação ---------- */
const NAV = [
	{ l: "Início", i: "house", r: "inicio" },
	{
		l: "Associados",
		i: "users",
		kids: [
			{ l: "Visão geral", r: "associados-dashboard" },
			{ l: "Lista", r: "associados" },
			{ l: "Importar do SIGUE" },
		],
	},
	{
		l: "Novos associados",
		i: "user-plus",
		kids: [
			{ l: "Visão geral", r: "novos-associados" },
			{ l: "Fila de espera" },
			{ l: "Agenda de visitas" },
		],
	},
	{ l: "Tarefas", i: "list-checks", r: "tarefas" },
	{
		l: "Projetos",
		i: "folder-kanban",
		kids: [
			{ l: "Projetos", r: "projetos" },
			{ l: "Novo projeto", r: "projeto-novo" },
		],
	},
	{
		l: "Financeiro",
		i: "wallet",
		kids: [
			{ l: "Painel" },
			{ l: "Extrato" },
			{ l: "Contribuições" },
			{ l: "Demonstrativo", r: "demonstrativo" },
		],
	},
	{ l: "Calendário", i: "calendar-days" },
	{ l: "Festas", i: "party-popper" },
	{ l: "Compras", i: "shopping-cart" },
	{ l: "Manutenção", i: "wrench" },
	{ l: "Transparência", i: "landmark" },
	{ l: "Administração", i: "settings-2" },
];
const open = {};
function navHTML(cur) {
	return NAV.map((n, k) => {
		if (!n.kids)
			return `<a class="nav" href="${n.r ? "#" + n.r : "#"}" ${
				n.r ? "" : `data-off="${esc(n.l)}"`
			} ${n.r === cur ? 'aria-current="page"' : ""}>${ic(n.i)}${n.l}</a>`;
		const has = n.kids.some((c) => c.r === cur);
		if (has) open[k] = true;
		const o = !!open[k];
		return `<button class="nav ${
			has ? "parent-on" : ""
		}" data-grp="${k}" aria-expanded="${o}">${ic(n.i)}${n.l}${ic(
			"chevron-right",
			"sm chev"
		)}</button><div class="subnav ${o ? "open" : ""}"><div>${n.kids
			.map(
				(c) =>
					`<a class="nav" href="${c.r ? "#" + c.r : "#"}" ${
						c.r ? "" : `data-off="${esc(n.l + " › " + c.l)}"`
					} ${c.r === cur ? 'aria-current="page"' : ""} ${o ? "" : 'tabindex="-1"'}>${
						c.l
					}</a>`
			)
			.join("")}</div></div>`;
	}).join("");
}
document.addEventListener("click", (e) => {
	const g = e.target.closest("[data-grp]");
	if (g) {
		const k = g.dataset.grp;
		open[k] = !open[k];
		g.setAttribute("aria-expanded", open[k]);
		const s = g.nextElementSibling;
		s.classList.toggle("open", open[k]);
		$$("a", s).forEach((a) =>
			open[k] ? a.removeAttribute("tabindex") : a.setAttribute("tabindex", "-1")
		);
		return;
	}
	const off = e.target.closest("[data-off]");
	if (off) {
		e.preventDefault();
		toast(`“${off.dataset.off}” não faz parte deste mockup.`, "info");
		return;
	}
	const a = e.target.closest('a[href^="#"]');
	if (a && a.getAttribute("href") === "#") {
		e.preventDefault();
	}
	if (a && a.closest("dialog.drawer")) {
		closeDialog(a.closest("dialog"));
	}
});

const ROUTES = {};
let curRoute = "";
function go() {
	const r = (location.hash || "#inicio").slice(1);
	const R = ROUTES[r] || ROUTES.inicio;
	const key = ROUTES[r] ? r : "inicio";
	const pg = $("#page");
	const first = !curRoute;
	curRoute = key;
	const paint = () => {
		for (const k in open) delete open[k];
		pg.innerHTML = R.html();
		$("#sidenav").innerHTML = navHTML(key);
		$("#crumbs").innerHTML = R.crumbs
			.map((c, i) =>
				i === R.crumbs.length - 1
					? `<b>${c}</b>`
					: `<span>${c}</span>${ic("chevron-right", "xs")}`
			)
			.join("");
		document.title = `${R.crumbs[R.crumbs.length - 1]} · Gris`;
		R.mount && R.mount();
		$("#demoPage").value = key;
		const bb = {
			inicio: "inicio",
			associados: "associados",
			"associados-dashboard": "associados",
			demonstrativo: "financeiro",
		}[key];
		$$(".bbar a").forEach((a) =>
			a.dataset.bb === bb
				? a.setAttribute("aria-current", "page")
				: a.removeAttribute("aria-current")
		);
		$$(".demo [data-only]").forEach(
			(x) => (x.hidden = !x.dataset.only.split(" ").includes(key))
		);
		$("#app").classList.toggle("clean", !!R.clean);
		const sc = document.body.classList.contains("phone")
			? $("#scroller")
			: document.scrollingElement;
		sc.scrollTop = 0;
		pg.classList.remove("out");
	};
	if (first || matchMedia("(prefers-reduced-motion: reduce)").matches) paint();
	else {
		pg.classList.add("out");
		setTimeout(paint, 140);
	}
}
addEventListener("hashchange", go);

/* ---------- perfis (início) ---------- */
const PROFILE = { id: "diretoria" };
function meUpdate() {
	const v = P[PROFILE.id];
	$("#av1").textContent = v.ini;
	$("#av2").textContent = v.ini;
	$("#meName").textContent = v.name;
	$("#meRole").textContent = v.role;
}
