/* ================= INÍCIO ================= */
const MOD = {
	tarefas: ["Tarefas", "list-checks", "tarefas"],
	calendario: ["Calendário", "calendar-days"],
	festas: ["Festas", "party-popper"],
	compras: ["Compras", "shopping-cart"],
	manutencao: ["Manutenção", "wrench"],
	recepcao: ["Novos associados", "user-plus", "novos-associados"],
	projetos: ["Projetos", "folder-kanban", "projeto-novo"],
	captacao: ["Captação", "hand-coins"],
	transparencia: ["Transparência", "landmark"],
	associados: ["Associados", "users", "associados"],
	financeiro: ["Financeiro", "wallet", "demonstrativo"],
	assembleias: ["Assembleias", "gavel"],
	acessos: ["Acessos", "shield-check"],
	adultos: ["Adultos", "user-round"],
	ficha: ["Minha ficha", "id-card"],
	dependentes: ["Dependentes", "hand-heart"],
	contribuicao: ["Contribuições", "wallet"],
	sugestoes: ["Sugestões", "lightbulb"],
	administracao: ["Administração", "settings-2"],
};
const goAttr = (m) =>
	MOD[m][2] ? `href="#${MOD[m][2]}"` : `href="#" data-off="${esc(MOD[m][0])}"`;
const P = {
	escotista: {
		name: "Marina Duarte",
		first: "Marina",
		role: "Escotista · Alcateia",
		ini: "MD",
		mods: [
			"tarefas",
			"calendario",
			"festas",
			"compras",
			"manutencao",
			"recepcao",
			"projetos",
			"ficha",
			"contribuicao",
			"sugestoes",
			"transparencia",
		],
		pins: ["tarefas", "calendario", "festas", "compras", "recepcao", "ficha"],
		hot: { tarefas: 2 },
		next: {
			lbl: "Próxima atividade",
			big: "Sábado, 14h",
			title: "Reunião da Alcateia Mowgli",
			place: "Sede",
			ramo: "lobinho",
		},
		attn: [
			{
				sev: "red",
				k: "contrib",
				t: "Contribuição de outubro em atraso",
				s: "R$ 45,00",
				go: "Contribuições",
			},
			{
				sev: "red",
				k: "tarefa",
				t: "Tarefa atrasada: comprar material da atividade",
				s: "Quadro da Alcateia · prazo era 01/12",
				r: "tarefas",
			},
			{
				sev: "amber",
				k: "reg",
				t: "Seu registro vence em 12 dias",
				s: "15/12/2026 · renove no SIGUE",
				go: "Minha ficha",
			},
			{
				sev: "amber",
				k: "outro",
				t: "Sugestão aguardando sua resposta",
				s: "Bebedouro da sede · pediram mais detalhes",
				go: "Sugestões",
			},
		],
		reg: [{ n: "Você", ramo: "lobinho", ate: "15/12/2026", st: "vence", d: 12 }],
		contrib: [
			{ m: "Outubro", v: 45, late: true },
			{ m: "Novembro", v: 45 },
		],
		agenda: [
			{
				d: 5,
				w: "sáb",
				t: "Reunião da Alcateia Mowgli",
				s: "14h às 17h · Sede",
				ramo: "lobinho",
			},
			{
				d: 8,
				w: "ter",
				t: "Inscrição de chapas encerra",
				s: "Assembleia ordinária",
				tag: "Assembleia",
			},
			{
				d: 10,
				w: "qui",
				t: "Último dia de venda de convites",
				s: "Festa de fim de ano",
				tag: "Festa",
			},
			{
				d: 12,
				w: "sáb",
				t: "Acampamento da Alcateia",
				s: "12 e 13/12 · Sítio Recanto",
				ramo: "lobinho",
			},
			{ d: 19, w: "sáb", t: "Assembleia ordinária", s: "9h · Sede", tag: "Assembleia" },
		],
		tasks: {
			semana: [
				{
					i: "list-checks",
					t: "Comprar material da atividade",
					s: "Quadro da Alcateia",
					p: ["red", "Atrasada"],
					late: true,
				},
				{
					i: "list-checks",
					t: "Validar lista do acampamento",
					s: "Quadro da Alcateia · prazo 06/12",
					p: ["amber", "Em 3 dias"],
				},
			],
			andamento: [
				{
					i: "wrench",
					t: "Bebedouro da sede",
					s: "Pedido de manutenção · previsto 10/12",
					p: ["", "Agendado"],
				},
				{
					i: "shopping-cart",
					t: "Lenços para a investidura",
					s: "Pedido de compra",
					p: ["", "Em cotação"],
				},
			],
		},
	},
	responsavel: {
		name: "Carla Mendes",
		first: "Carla",
		role: "Responsável",
		ini: "CM",
		mods: [
			"dependentes",
			"contribuicao",
			"calendario",
			"festas",
			"transparencia",
			"sugestoes",
		],
		pins: ["dependentes", "contribuicao", "calendario", "festas", "transparencia"],
		hot: { contribuicao: 1 },
		next: {
			lbl: "Próxima atividade do Pedro e da Lia",
			big: "Sábado, 14h",
			title: "Reunião da Alcateia e da Tropa",
			place: "Sede",
		},
		attn: [
			{
				sev: "red",
				k: "contrib",
				t: "Contribuição de novembro do Pedro em atraso",
				s: "R$ 45,00",
				go: "Contribuições",
			},
			{
				sev: "amber",
				k: "reg",
				t: "Registro da Lia vence em 20 dias",
				s: "23/12/2026 · renovação pelo SIGUE",
				go: "Dependentes",
			},
		],
		reg: [
			{ n: "Pedro", ramo: "lobinho", ate: "30/06/2027", st: "ok" },
			{ n: "Lia", ramo: "escoteiro", ate: "23/12/2026", st: "vence", d: 20 },
		],
		contrib: [{ m: "Novembro", who: "Pedro", v: 45, late: true }],
		agenda: [
			{
				d: 5,
				w: "sáb",
				t: "Reunião da Alcateia Mowgli",
				s: "Pedro · 14h às 17h · Sede",
				ramo: "lobinho",
			},
			{
				d: 5,
				w: "sáb",
				t: "Reunião da Tropa Guaicurus",
				s: "Lia · 14h às 17h30 · Sede",
				ramo: "escoteiro",
			},
			{
				d: 10,
				w: "qui",
				t: "Último dia de venda de convites",
				s: "Festa de fim de ano",
				tag: "Festa",
			},
			{
				d: 12,
				w: "sáb",
				t: "Acampamento da Alcateia",
				s: "Pedro · 12 e 13/12 · Sítio Recanto",
				ramo: "lobinho",
			},
		],
		tasks: null,
	},
	diretoria: {
		name: "Roberto Lima",
		first: "Roberto",
		role: "Diretor administrativo-financeiro",
		ini: "RL",
		mods: [
			"associados",
			"financeiro",
			"assembleias",
			"tarefas",
			"compras",
			"acessos",
			"recepcao",
			"adultos",
			"manutencao",
			"projetos",
			"captacao",
			"calendario",
			"festas",
			"transparencia",
			"administracao",
			"ficha",
			"contribuicao",
			"sugestoes",
		],
		pins: ["associados", "financeiro", "recepcao", "tarefas", "projetos", "compras"],
		hot: { tarefas: 1, compras: 4 },
		next: {
			lbl: "Próximo compromisso",
			big: "19 de dez., 9h",
			title: "Assembleia ordinária",
			place: "Sede",
		},
		attn: [
			{
				sev: "red",
				k: "tarefa",
				t: "Tarefa atrasada: prestação de contas de novembro",
				s: "Quadro da Diretoria · prazo era 30/11",
				r: "tarefas",
			},
			{
				sev: "red",
				k: "grupo",
				t: "18 contribuições em atraso no grupo",
				s: "R$ 810,00 no total",
				go: "Contribuições",
			},
			{
				sev: "amber",
				k: "grupo",
				t: "12 registros vencem nos próximos 30 dias",
				s: "Veja quem precisa renovar",
				r: "associados",
			},
			{
				sev: "amber",
				k: "grupo",
				t: "4 pedidos de compra aguardando aprovação",
				s: "O mais antigo é de 24/11",
				go: "Compras",
			},
			{
				sev: "amber",
				k: "grupo",
				t: "Assembleia em 16 dias",
				s: "Edital publicado · 2 chapas inscritas",
				go: "Assembleias",
			},
		],
		reg: [{ n: "Você", ramo: null, ate: "31/03/2027", st: "ok" }],
		grpReg: "12 associados vencem nos próximos 30 dias",
		contrib: [],
		agenda: [
			{
				d: 8,
				w: "ter",
				t: "Inscrição de chapas encerra",
				s: "Assembleia ordinária",
				tag: "Assembleia",
			},
			{
				d: 10,
				w: "qui",
				t: "Último dia de venda de convites",
				s: "Festa de fim de ano",
				tag: "Festa",
			},
			{ d: 12, w: "sáb", t: "Reunião da diretoria", s: "10h · Sede", tag: "Diretoria" },
			{ d: 19, w: "sáb", t: "Assembleia ordinária", s: "9h · Sede", tag: "Assembleia" },
		],
		tasks: {
			semana: [
				{
					i: "list-checks",
					t: "Prestação de contas de novembro",
					s: "Quadro da Diretoria",
					p: ["red", "Atrasada"],
					late: true,
				},
				{
					i: "list-checks",
					t: "Conferir notas da festa",
					s: "Quadro da Diretoria · prazo 05/12",
					p: ["amber", "Em 2 dias"],
				},
			],
			andamento: [
				{
					i: "wrench",
					t: "Reforma do telhado da sede",
					s: "Pedido de manutenção",
					p: ["", "Em orçamento"],
				},
			],
		},
	},
	jovem: {
		name: "Rafael Souza",
		first: "Rafa",
		role: "Tropa Sênior Aimoré",
		ini: "RS",
		mods: ["ficha", "contribuicao", "calendario", "festas", "sugestoes", "transparencia"],
		pins: ["ficha", "calendario", "festas", "sugestoes"],
		hot: {},
		next: {
			lbl: "Próxima atividade",
			big: "Sábado, 14h",
			title: "Reunião da Tropa Sênior",
			place: "Sede",
			ramo: "senior",
		},
		attn: [
			{
				sev: "amber",
				k: "reg",
				t: "Seu registro vence em 5 dias",
				s: "08/12/2026 · peça ajuda ao seu chefe de seção",
				go: "Minha ficha",
			},
		],
		reg: [{ n: "Você", ramo: "senior", ate: "08/12/2026", st: "vence", d: 5 }],
		contrib: [],
		agenda: [
			{
				d: 5,
				w: "sáb",
				t: "Reunião da Tropa Sênior Aimoré",
				s: "14h às 17h30 · Sede",
				ramo: "senior",
			},
			{
				d: 10,
				w: "qui",
				t: "Último dia de venda de convites",
				s: "Festa de fim de ano",
				tag: "Festa",
			},
			{
				d: 12,
				w: "sáb",
				t: "Trilha da Pedra Grande",
				s: "Saída às 7h · Sede",
				ramo: "senior",
			},
		],
		tasks: {
			semana: [],
			andamento: [
				{
					i: "lightbulb",
					t: "Wi-Fi na sala da tropa",
					s: "Sua sugestão",
					p: ["", "Em análise"],
				},
			],
		},
	},
};
const HOME = { s: "pend", pins: {} };
for (const k in P) HOME.pins[k] = [...P[k].pins];
function homeView() {
	const v = JSON.parse(JSON.stringify(P[PROFILE.id])),
		s = HOME.s;
	if (s === "ok") {
		v.attn = [];
		v.contrib = [];
		v.hot = {};
		v.reg = v.reg.map((r) => ({
			...r,
			st: "ok",
			ate: r.st === "vence" ? "15/12/2027" : r.ate,
		}));
		if (v.tasks)
			v.tasks.semana = v.tasks.semana
				.filter((t) => !t.late)
				.map((t) => ({ ...t, p: ["", "No prazo"] }));
		delete v.grpReg;
	}
	if (s === "venc") {
		const r = v.reg[0];
		r.st = "venc";
		r.ate = "28/11/2026";
		const quem =
			r.n === "Você" ? "Seu registro" : "O registro d" + (r.n === "Lia" ? "a " : "o ") + r.n;
		v.attn = v.attn.filter((a) => !(a.k === "reg" && a.t.startsWith(quem.split(" ")[0])));
		v.attn.unshift({
			sev: "red",
			k: "reg",
			t: quem + " venceu há 5 dias",
			s: "Venceu em 28/11/2026 · renove no SIGUE",
			go: r.n === "Você" ? "Minha ficha" : "Dependentes",
		});
	}
	v.attn.sort((a, b) => (a.sev === "red" ? 0 : 1) - (b.sev === "red" ? 0 : 1));
	return v;
}
function greet() {
	const h = new Date().getHours();
	return h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite";
}
ROUTES.inicio = {
	crumbs: ["Início"],
	html() {
		const v = homeView(),
			pins = HOME.pins[PROFILE.id];
		const pillReg = (r) =>
			r.st === "ok"
				? `<span class="badge green">Válido</span>`
				: r.st === "vence"
				? `<span class="badge amber">Vence em ${r.d} dias</span>`
				: `<span class="badge red">Vencido</span>`;
		const tot = v.contrib.reduce((a, c) => a + c.v, 0);
		const tk = v.tasks,
			hasTk = tk && (tk.semana.length || tk.andamento.length);
		const trow = (t) =>
			`<div class="trow"><span class="ib">${ic(t.i, "sm")}</span><div><div class="t">${esc(
				t.t
			)}</div><div class="s">${esc(t.s)}</div></div><span class="badge ${t.p[0]}">${esc(
				t.p[1]
			)}</span></div>`;
		const m = HOME.s === "venc" ? "sad" : v.attn.length ? "idea" : "excited";
		return `<section class="card hero" aria-labelledby="hi"><div class="txt"><h1 id="hi">Oi, ${esc(
			v.first
		)}!</h1><p class="when">${greet()} · quinta-feira, 3 de dezembro</p><p class="lbl2">${esc(
			v.next.lbl
		)}</p><p class="big num">${esc(v.next.big)}</p>
<div class="chips"><span class="chip">${
			v.next.ramo
				? `<span class="dot" style="--c:var(--${v.next.ramo})"></span>`
				: ic("calendar-days", "sm")
		}${esc(v.next.title)}</span><span class="chip">${ic("map-pin", "sm")}${esc(
			v.next.place
		)}</span><a class="chip" href="#" data-off="Calendário">Ver agenda ${ic(
			"chevron-right",
			"sm"
		)}</a></div></div>
<div class="art" aria-hidden="true"><svg class="topo" id="topo" preserveAspectRatio="xMidYMid slice"></svg><img id="mascot" alt="" src="gris-${m}.webp"></div></section>
<nav class="shortcuts" aria-label="Atalhos">${pins
			.map((k) => {
				const n = v.hot[k];
				return `<a ${goAttr(k)} class="sc${n ? " hot" : ""}"><span class="circ">${ic(
					MOD[k][1],
					"lg"
				)}${
					n ? `<span class="cnt" aria-label="${n} pendentes">${n}</span>` : ""
				}</span>${esc(MOD[k][0])}</a>`;
			})
			.join("")}<button class="sc all" id="openSheet"><span class="circ">${ic(
			"layout-grid",
			"lg"
		)}</span>Todos</button></nav>
<section class="card pad" aria-labelledby="attnH"><div class="cardhead"><h2 id="attnH">Precisa da sua atenção</h2><span class="mut" style="font-size:14px">${
			v.attn.length ? (v.attn.length === 1 ? "1 item" : v.attn.length + " itens") : ""
		}</span></div>
${
	v.attn.length
		? `<div class="alist">${v.attn
				.map(
					(a) =>
						`<a class="arow" ${
							a.r ? `href="#${a.r}"` : `href="#" data-off="${esc(a.go)}"`
						}><span class="dot ${
							a.sev
						}" aria-hidden="true"></span><div><div class="t">${esc(
							a.t
						)}</div><div class="s">${esc(a.s)}</div></div>${ic(
							"chevron-right",
							"sm"
						)}</a>`
				)
				.join("")}</div>`
		: `<div class="empty"><img src="gris-excited.webp" alt=""><div><b>Tudo em dia por aqui.</b><span>Nada precisa de você agora. Sempre alerta!</span></div></div>`
}</section>
<div class="cols"><section class="card pad" aria-labelledby="agH"><div class="cardhead"><h2 id="agH">Agenda</h2><a class="linkbtn" href="#" data-off="Calendário">Ver calendário ${ic(
			"chevron-right",
			"sm"
		)}</a></div>
${v.agenda
	.map(
		(e) =>
			`<div class="ev"><div class="date"><b class="num">${e.d}</b><span>${
				e.w
			}</span></div><div><div class="t">${esc(e.t)}</div><div class="s">${esc(
				e.s
			)}</div></div>${
				e.ramo ? ramoBadge(e.ramo) : `<span class="badge">${esc(e.tag)}</span>`
			}</div>`
	)
	.join("")}</section>
<div class="stack"><section class="card pad" aria-labelledby="regH"><div class="cardhead"><h2 id="regH">Registro escoteiro</h2></div>
${v.reg
	.map(
		(r) =>
			`<div class="prow"><div><div class="t">${esc(r.n)} ${
				r.ramo && v.reg.length > 1 ? ramoBadge(r.ramo) : ""
			}</div><div class="s">${
				r.st === "venc" ? "Venceu em" : "Válido até"
			} <span class="num">${r.ate}</span></div></div>${pillReg(r)}</div>`
	)
	.join("")}
${
	v.grpReg
		? `<div class="prow"><div><div class="t">No grupo</div><div class="s">${esc(
				v.grpReg
		  )}</div></div><a class="linkbtn" href="#associados">Ver lista ${ic(
				"chevron-right",
				"sm"
		  )}</a></div>`
		: ""
}
${
	v.reg.some((r) => r.st !== "ok")
		? `<p class="mut" style="font-size:14px;margin-top:10px">A renovação é feita no SIGUE, o sistema da UEB.</p>`
		: ""
}</section>
<section class="card pad" aria-labelledby="ctH"><div class="cardhead"><h2 id="ctH">Contribuições</h2><a class="linkbtn" href="#" data-off="Contribuições">Histórico ${ic(
			"chevron-right",
			"sm"
		)}</a></div>
${
	tot
		? `<p class="money num">${brl(
				tot
		  )}<small>em aberto</small></p><div class="months">${v.contrib
				.map(
					(c) =>
						`<span class="badge ${c.late ? "red" : ""}">${c.m}${
							c.who ? " · " + esc(c.who) : ""
						}${c.late ? " · atrasada" : ""}</span>`
				)
				.join(
					""
				)}</div><button class="btn" data-off="Pagamento da contribuição">Pagar ${brl(
				tot
		  )}</button>`
		: `<div class="okline"><span class="circ">${ic(
				"check"
		  )}</span><div><b>Tudo pago</b><span>Nenhuma contribuição em aberto.</span></div></div>`
}</section></div></div>
${
	hasTk
		? `<section class="card pad" aria-labelledby="tkH"><div class="cardhead"><h2 id="tkH">Tarefas e pedidos</h2><a class="linkbtn" href="#tarefas">Minhas tarefas ${ic(
				"chevron-right",
				"sm"
		  )}</a></div>${
				tk.semana.length
					? `<p class="grp">Esta semana</p>${tk.semana.map(trow).join("")}`
					: ""
		  }${
				tk.andamento.length
					? `<p class="grp">Em andamento</p>${tk.andamento.map(trow).join("")}`
					: ""
		  }</section>`
		: ""
}`;
	},
	mount() {
		const s = $("#topo");
		if (!s) return;
		s.setAttribute("viewBox", "0 0 400 300");
		let sd = 7;
		const r = () => (sd = (sd * 16807) % 2147483647) / 2147483647;
		const ph = [r() * 6, r() * 6, r() * 6];
		let o = "";
		for (let i = 0; i < 11; i++) {
			const rr = 26 + i * 21;
			let d = "";
			for (let a = 0; a <= 64; a++) {
				const t = (a / 64) * Math.PI * 2;
				const k =
					1 +
					0.16 * Math.sin(3 * t + ph[0] + i * 0.25) +
					0.09 * Math.sin(5 * t + ph[1]) +
					0.05 * Math.sin(2 * t + ph[2] + i * 0.4);
				d +=
					(a ? "L" : "M") +
					(280 + Math.cos(t) * rr * k * 1.25).toFixed(1) +
					" " +
					(190 + Math.sin(t) * rr * k * 0.85).toFixed(1);
			}
			o += `<path d="${d}Z" fill="none" stroke="currentColor" stroke-width="${
				i % 4 === 0 ? 1.6 : 1
			}"/>`;
		}
		s.innerHTML = o;
		const img = $("#mascot");
		img.classList.remove("hop");
		void img.offsetWidth;
		img.classList.add("hop");
		$("#openSheet").onclick = openPins;
	},
};
function openPins() {
	const d = openDialog({
		title: "Seus atalhos",
		desc: "Fixe até 6 módulos na página inicial e ordene como preferir.",
		body: '<div id="mlist"></div>',
		foot: '<span class="sp mut" id="pinCount" style="font-size:14px"></span><button class="btn" data-x>Pronto</button>',
	});
	const draw = () => {
		const v = P[PROFILE.id],
			pins = HOME.pins[PROFILE.id];
		const rest = v.mods.filter((m) => !pins.includes(m));
		const row = (m, i, on) =>
			`<div class="mrow"><span class="circ">${ic(MOD[m][1])}</span><span class="n">${esc(
				MOD[m][0]
			)}</span>${
				on
					? `<button class="iconbtn sm" data-up="${m}" aria-label="Mover ${esc(
							MOD[m][0]
					  )} para cima" ${i === 0 ? "disabled" : ""}>${ic(
							"arrow-up",
							"sm"
					  )}</button><button class="iconbtn sm" data-down="${m}" aria-label="Mover ${esc(
							MOD[m][0]
					  )} para baixo" ${i === pins.length - 1 ? "disabled" : ""}>${ic(
							"arrow-down",
							"sm"
					  )}</button>`
					: ""
			}<button class="pinbtn" data-pin="${m}" aria-pressed="${on}" ${
				!on && pins.length >= 6 ? "disabled" : ""
			}>${ic(on ? "check" : "pin", "xs")}${on ? "Fixado" : "Fixar"}</button></div>`;
		$("#mlist", d).innerHTML = `<p class="sep">Na página inicial</p>${pins
			.map((m, i) => row(m, i, true))
			.join("")}${
			rest.length
				? `<p class="sep">Outros módulos que você acessa</p>${rest
						.map((m, i) => row(m, i, false))
						.join("")}`
				: ""
		}`;
		$("#pinCount", d).textContent = `${pins.length} de 6 fixados`;
	};
	draw();
	d.addEventListener("click", (e) => {
		const t = e.target.closest("button");
		if (!t) return;
		const pins = HOME.pins[PROFILE.id];
		if (t.dataset.pin) {
			const m = t.dataset.pin,
				i = pins.indexOf(m);
			if (i >= 0) pins.splice(i, 1);
			else if (pins.length < 6) pins.push(m);
			draw();
			const b = $(`[data-pin="${m}"]`, d);
			b && b.focus();
		}
		if (t.dataset.up || t.dataset.down) {
			const m = t.dataset.up || t.dataset.down,
				i = pins.indexOf(m),
				j = t.dataset.up ? i - 1 : i + 1;
			if (j < 0 || j >= pins.length) return;
			[pins[i], pins[j]] = [pins[j], pins[i]];
			draw();
			const b = $(`[data-${t.dataset.up ? "up" : "down"}="${m}"]`, d);
			(b && !b.disabled ? b : $(`[data-pin="${m}"]`, d)).focus();
		}
	});
	d.addEventListener("close", () => {
		if (curRoute === "inicio") {
			$("#page").innerHTML = ROUTES.inicio.html();
			ROUTES.inicio.mount();
		}
	});
}

/* ================= ASSOCIADOS: dados ================= */
const SECOES = {
	filhotes: ["Matilha Filhotes"],
	lobinho: ["Alcateia Mowgli", "Alcateia Seeonee"],
	escoteiro: ["Tropa Guaicurus", "Tropa Tupã"],
	senior: ["Tropa Sênior Aimoré"],
	pioneiro: ["Clã Itaúna"],
};
const NOMES = [
	"Ana Clara",
	"Bruno",
	"Beatriz",
	"Caio",
	"Davi",
	"Eduarda",
	"Enzo",
	"Gabriela",
	"Heitor",
	"Isabela",
	"João Pedro",
	"Laura",
	"Lucas",
	"Manuela",
	"Miguel",
	"Nicole",
	"Otávio",
	"Pietra",
	"Rafael",
	"Sofia",
	"Théo",
	"Valentina",
	"Vitor",
	"Yasmin",
	"Helena",
	"Arthur",
	"Lívia",
	"Samuel",
	"Alice",
	"Gustavo",
];
const SOBRE = [
	"Almeida",
	"Barbosa",
	"Cardoso",
	"Costa",
	"Ferreira",
	"Gomes",
	"Lima",
	"Martins",
	"Moraes",
	"Nascimento",
	"Oliveira",
	"Pereira",
	"Ribeiro",
	"Rocha",
	"Santos",
	"Silva",
	"Souza",
	"Teixeira",
	"Vieira",
	"Monteiro",
];
const ADULTO_FUN = ["Escotista de seção", "Assistente de seção", "Coordenador de seção"];
seed = 42;
const ASSOC = [];
for (let i = 0; i < 36; i++) {
	const adulto = i % 5 === 0,
		dir = i % 11 === 3;
	const ramo = dir
		? null
		: pick(["filhotes", "lobinho", "lobinho", "escoteiro", "escoteiro", "senior", "pioneiro"]);
	const nome = `${pick(NOMES)} ${pick(SOBRE)} ${pick(SOBRE)}`;
	const off = Math.round(rnd() * 420 - 60);
	const val = new Date(TODAY);
	val.setDate(val.getDate() + off);
	const desconhecido = i % 17 === 8;
	ASSOC.push({
		nome,
		reg: String(1100000 + Math.floor(rnd() * 899999)),
		cat: dir ? "Dirigente" : adulto ? "Escotista" : "Beneficiário",
		ramo,
		secao: ramo ? pick(SECOES[ramo]) : "—",
		funcao: dir
			? pick(["Diretor presidente", "Diretor financeiro", "Diretor administrativo"])
			: adulto
			? pick(ADULTO_FUN)
			: "—",
		val: desconhecido ? null : iso(val),
		dias: desconhecido ? null : off,
		st: desconhecido ? "Desconhecido" : off < 0 ? "Vencido" : "Válido",
	});
}
ASSOC.sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));

const COLS = [
	{ k: "reg", l: "Nº registro" },
	{ k: "cat", l: "Categoria" },
	{ k: "ramo", l: "Ramo" },
	{ k: "secao", l: "Seção" },
	{ k: "funcao", l: "Função" },
	{ k: "val", l: "Validade do registro" },
	{ k: "dias", l: "Dias restantes" },
];
const AL = {
	hidden: new Set(["reg", "funcao"]),
	sort: { k: "nome", d: 1 },
	page: 0,
	f: { nome: "", cat: "", ramo: "", secao: "", funcao: "", st: "", sg: "Ativo" },
};
const optsOf = (arr, all = "Todos") => [{ v: "", l: all }, ...arr.map((x) => ({ v: x, l: x }))];
function alRows() {
	const f = AL.f;
	let r = ASSOC.filter(
		(a) =>
			(!f.nome || a.nome.toLowerCase().includes(f.nome.toLowerCase())) &&
			(!f.cat || a.cat === f.cat) &&
			(!f.ramo || RAMO[a.ramo] === f.ramo) &&
			(!f.secao || a.secao === f.secao) &&
			(!f.funcao || a.funcao === f.funcao) &&
			(!f.st || a.st === f.st)
	);
	const { k, d } = AL.sort;
	r.sort((a, b) => {
		let x = a[k],
			y = b[k];
		if (k === "ramo") {
			x = RAMO[x] || "";
			y = RAMO[y] || "";
		}
		if (k === "st") {
			x = a.st;
			y = b.st;
		}
		if (x == null) return 1;
		if (y == null) return -1;
		return (typeof x === "number" ? x - y : String(x).localeCompare(String(y), "pt-BR")) * d;
	});
	return r;
}
function diasCell(a) {
	if (a.dias == null) return '<span class="mut">—</span>';
	if (a.dias < 0)
		return `<span class="badge red">Venceu há ${-a.dias} ${
			-a.dias === 1 ? "dia" : "dias"
		}</span>`;
	if (a.dias <= 30)
		return `<span class="badge amber">${a.dias} ${a.dias === 1 ? "dia" : "dias"}</span>`;
	return `<span class="daysleft num">${a.dias} dias</span>`;
}
function stDot(st) {
	const m = {
		Válido: ["green", "Registro válido"],
		Vencido: ["red", "Registro vencido"],
		Desconhecido: ["amber", "Situação do registro desconhecida"],
	}[st];
	return `<span class="dot ${m[0]}" role="img" aria-label="${m[1]}" data-tip="${m[1]}" tabindex="0"></span>`;
}
function stPill(st) {
	const m = {
		Válido: ["green", "Válido"],
		Vencido: ["red", "Vencido"],
		Desconhecido: ["amber", "Desconhecido"],
	}[st];
	return `<span class="tstat ${m[0]}"><span class="dot ${m[0]}"></span>${m[1]}</span>`;
}
function diasTxt(a) {
	if (a.dias == null) return '<span class="mut">—</span>';
	if (a.dias < 0)
		return `<span class="neg">há ${-a.dias} ${-a.dias === 1 ? "dia" : "dias"}</span>`;
	return `<span class="${a.dias <= 30 ? "warn" : ""}">${a.dias} ${
		a.dias === 1 ? "dia" : "dias"
	}</span>`;
}
function alTable() {
	const rows = alRows(),
		per = 10,
		pages = Math.max(1, Math.ceil(rows.length / per));
	AL.page = Math.min(AL.page, pages - 1);
	const sl = rows.slice(AL.page * per, AL.page * per + per);
	const H = (k) => AL.hidden.has(k);
	const th = (k, l, c = "") => {
		const s = AL.sort.k === k;
		return `<th class="${c}" ${
			s ? `aria-sort="${AL.sort.d > 0 ? "ascending" : "descending"}"` : ""
		} data-c="${k}" ${H(k) ? "hidden" : ""}><button data-sort="${k}">${l}<span class="si">${ic(
			s ? (AL.sort.d > 0 ? "arrow-up" : "arrow-down") : "arrow-up-down",
			"xs"
		)}</span></button></th>`;
	};
	const td = (k, v, c = "") =>
		`<td data-c="${k}" class="${c}" ${H(k) ? "hidden" : ""}>${v}</td>`;
	return `<div class="tablewrap"><table class="tbl"><thead><tr>${th("nome", "Nome")}${COLS.map(
		(c) => th(c.k, c.l, c.k === "val" ? "nw" : "")
	).join("")}${th("st", "Status", "r")}</tr></thead><tbody>
${
	sl.length
		? sl
				.map(
					(a) => `<tr class="click" data-off="Ficha de ${esc(
						a.nome
					)}" tabindex="0"><td><span class="lead"><span class="lc" aria-hidden="true">${ini(
						a.nome
					)}</span><span><span class="ln">${esc(a.nome)}</span><span class="ls">Nº ${
						a.reg
					}${a.funcao !== "—" ? " · " + esc(a.funcao) : ""}</span></span></span></td>
${td("reg", a.reg, "mutc num")}${td("cat", a.cat, "mutc")}${td(
						"ramo",
						a.ramo
							? `<span class="tchip"><span class="dot" style="--c:var(--${
									a.ramo
							  })"></span>${RAMO[a.ramo]}</span>`
							: '<span class="mut">Não se aplica</span>'
					)}${td("secao", esc(a.secao), "mutc")}${td(
						"funcao",
						a.funcao === "—" ? '<span class="mut">—</span>' : esc(a.funcao),
						"mutc"
					)}${td("val", a.val ? br(a.val) : '<span class="mut">—</span>', "num")}${td(
						"dias",
						diasTxt(a),
						"mutc num"
					)}<td class="r">${stPill(a.st)}</td></tr>`
				)
				.join("")
		: `<tr><td colspan="10"><div class="empty" style="justify-content:center;padding:28px 0"><img src="gris-search.webp" alt=""><div><b>Nenhum associado encontrado</b><span>Ajuste os filtros e tente novamente.</span></div></div></td></tr>`
}</tbody></table></div>
<ul class="mlist-m">${sl
		.map(
			(a) =>
				`<li data-off="Ficha de ${esc(
					a.nome
				)}" tabindex="0"><span class="lc" aria-hidden="true">${ini(
					a.nome
				)}</span><span class="n">${esc(a.nome)}</span>${stPill(a.st)}<span class="m">${
					a.ramo
						? `<span class="tchip"><span class="dot" style="--c:var(--${
								a.ramo
						  })"></span>${RAMO[a.ramo]}</span>`
						: ""
				}<span>${esc(a.secao)}</span><span>${diasTxt(a)}</span></span></li>`
		)
		.join("")}</ul>
<div class="tblfoot"><span>${rows.length} ${
		rows.length === 1 ? "associado" : "associados"
	} · mostrando ${sl.length ? AL.page * per + 1 : 0}–${
		AL.page * per + sl.length
	}</span><div class="pager"><button class="iconbtn sm" data-pg="${AL.page - 1}" ${
		AL.page === 0 ? "disabled" : ""
	} aria-label="Página anterior">${ic("chevron-left", "sm")}</button>${Array.from(
		{ length: pages },
		(_, i) => `<button data-pg="${i}" aria-current="${i === AL.page}">${i + 1}</button>`
	).join("")}<button class="iconbtn sm" data-pg="${AL.page + 1}" ${
		AL.page >= pages - 1 ? "disabled" : ""
	} aria-label="Próxima página">${ic("chevron-right", "sm")}</button></div></div>`;
}
ROUTES.associados = {
	crumbs: ["Associados", "Lista"],
	html() {
		const uniq = (k) =>
			[...new Set(ASSOC.map((a) => a[k]).filter((x) => x && x !== "—"))].sort((a, b) =>
				a.localeCompare(b, "pt-BR")
			);
		return `<header class="ph"><div><h1>Lista de associados</h1><p>Consulte e gerencie todos os associados cadastrados.</p><div class="meta"><span class="badge outl" tabindex="0" data-tip="Por Ana Ribeiro, importado do SIGUE">${ic(
			"clock",
			"xs"
		)}Última atualização em 02/12/2026 às 18:40</span></div></div><div class="acts"><button class="btn out sm" id="btnUsers">${ic(
			"user-check",
			"sm"
		)}Criar usuários pendentes</button></div></header>
<section class="toolbar" aria-label="Filtros"><form class="filters collapsible" id="alf"><button type="button" class="btn out sm ftog" aria-expanded="false">${ic(
			"sliders-horizontal",
			"sm"
		)}Filtros</button>
<div class="field wide keep"><label class="lbl" for="fNome">Nome</label><div class="inwrap">${ic(
			"search",
			"sm"
		)}<input class="in" id="fNome" placeholder="Buscar por nome…" autocomplete="off"></div></div>
<div class="field"><span class="lbl" id="fCat-l">Categoria</span>${sel({
			id: "fCat",
			items: optsOf(
				["Beneficiário", "Escotista", "Dirigente", "Contribuinte", "Pais/Responsáveis"],
				"Todas"
			),
		})}</div>
<div class="field"><span class="lbl" id="fRamo-l">Ramo</span>${sel({
			id: "fRamo",
			items: optsOf(Object.values(RAMO)),
		})}</div>
<div class="field"><span class="lbl" id="fSec-l">Seção</span>${sel({
			id: "fSec",
			items: optsOf(uniq("secao"), "Todas"),
			search: true,
			searchPh: "Buscar seção…",
		})}</div>
<div class="field"><span class="lbl" id="fFun-l">Função</span>${sel({
			id: "fFun",
			items: optsOf(uniq("funcao"), "Todas"),
			search: true,
			searchPh: "Buscar função…",
		})}</div>
<div class="field"><span class="lbl" id="fSt-l">Status do registro</span>${sel({
			id: "fSt",
			items: optsOf(["Válido", "Vencido", "Desconhecido"]),
		})}</div>
<div class="field"><span class="lbl" id="fSg-l">Status no grupo</span>${sel({
			id: "fSg",
			items: optsOf(["Ativo", "Inativo"]),
			value: "Ativo",
		})}</div>
<div class="acts"><button type="button" class="iconbtn" id="btnCols" aria-label="Escolher colunas" data-tip="Escolher colunas">${ic(
			"columns-3",
			"sm"
		)}</button><div class="pop colpop" ${
			HAS_POP ? 'popover="auto"' : ""
		} id="colPop">${COLS.map(
			(c) =>
				`<label class="chk"><input type="checkbox" data-col="${c.k}" ${
					AL.hidden.has(c.k) ? "" : "checked"
				}>${c.l}</label>`
		).join("")}</div>
<button type="reset" class="btn ghost sm">Limpar</button><button type="submit" class="btn sm">Aplicar</button></div></form></section>
<section class="card tcard has-mlist" id="alTable" aria-label="Associados">${alTable()}</section>`;
	},
	mount() {
		const re = () => {
			$("#alTable").innerHTML = alTable();
		};
		const f = $("#alf");
		const read = () => {
			AL.f = {
				nome: $("#fNome").value,
				cat: $("#fCat").dataset.value,
				ramo: $("#fRamo").dataset.value,
				secao: $("#fSec").dataset.value,
				funcao: $("#fFun").dataset.value,
				st: $("#fSt").dataset.value,
				sg: $("#fSg").dataset.value,
			};
			AL.page = 0;
			re();
		};
		f.addEventListener("submit", (e) => {
			e.preventDefault();
			read();
			toast("Filtros aplicados");
		});
		f.addEventListener("reset", () => {
			setTimeout(() => {
				["fCat", "fRamo", "fSec", "fFun", "fSt"].forEach((id) =>
					selValue($("#" + id), "")
				);
				selValue($("#fSg"), "Ativo");
				read();
			}, 0);
		});
		$("#fNome").addEventListener("input", read);
		$("#btnCols").onclick = () => showPop($("#colPop"), $("#btnCols"), { match: false });
		$("#colPop").addEventListener("change", (e) => {
			const k = e.target.dataset.col;
			e.target.checked ? AL.hidden.delete(k) : AL.hidden.add(k);
			re();
		});
		$("#alTable").addEventListener("click", (e) => {
			const s = e.target.closest("[data-sort]");
			if (s) {
				const k = s.dataset.sort;
				AL.sort = AL.sort.k === k ? { k, d: -AL.sort.d } : { k, d: 1 };
				re();
				$(`[data-sort="${k}"]`).focus();
				return;
			}
			const p = e.target.closest("[data-pg]");
			if (p && !p.disabled) {
				AL.page = +p.dataset.pg;
				re();
			}
		});
		$("#alTable").addEventListener("keydown", (e) => {
			if (e.key === "Enter" && e.target.matches("tr[data-off]")) e.target.click();
		});
		$("#btnUsers").onclick = () => {
			const d = openDialog({
				title: "Criar usuários pendentes",
				desc: "Cria o login de cada associado com registro válido e id@escoteiros que ainda não tem usuário no Gris.",
				body: `<div class="person" style="margin:4px 0 0"><span class="av">${ic(
					"user-plus"
				)}</span><div><b>11 associados sem usuário</b><span class="s">9 com id@escoteiros válido · 2 sem id cadastrado</span></div></div>`,
				foot: '<button class="btn ghost" data-x>Cancelar</button><button class="btn" id="okUsers">Criar 9 usuários</button>',
			});
			$("#okUsers", d).onclick = () => {
				const b = $("#okUsers", d);
				b.disabled = true;
				b.innerHTML = "Criando…";
				setTimeout(() => {
					closeDialog(d);
					openDialog({
						title: "Usuários criados",
						body: `<div class="okline" style="margin-bottom:14px"><span class="circ">${ic(
							"check"
						)}</span><div><b>9 usuários criados</b><span>Cada um entra com o próprio id@escoteiros.</span></div></div><p class="lbl" style="margin-bottom:6px">Ficaram de fora</p><div class="prow"><div><div class="t">Helena Rocha Lima</div><div class="s">Sem id@escoteiros no cadastro</div></div><span class="badge amber">Pendente</span></div><div class="prow"><div><div class="t">Otávio Costa Gomes</div><div class="s">Sem id@escoteiros no cadastro</div></div><span class="badge amber">Pendente</span></div>`,
						foot: '<button class="btn" data-x>Fechar</button>',
					});
				}, 900);
			};
		};
	},
};

/* ================= ASSOCIADOS: DASHBOARD ================= */
const TOL = ["#4477AA", "#228833", "#CCBB44", "#AA3377", "#66CCEE", "#EE6677"];
const charts = [];
function cvar(n) {
	return getComputedStyle(document.body).getPropertyValue(n).trim() || "#888";
}
function themeColors() {
	const p = document.createElement("span");
	document.body.appendChild(p);
	const get = (v) => {
		p.style.color = `var(${v})`;
		return getComputedStyle(p).color;
	};
	const o = {
		ink: get("--ink"),
		mut: get("--mut"),
		line: get("--line"),
		card: get("--card"),
		pri: get("--pri"),
		red: get("--red"),
		amber: get("--amber"),
	};
	p.remove();
	return o;
}
function mkChart(el, opt) {
	if (!window.echarts) {
		el.innerHTML = '<p class="mut" style="padding:20px">Gráfico indisponível sem conexão.</p>';
		return;
	}
	const c = echarts.init(el, null, { renderer: "svg" });
	c.setOption(opt);
	charts.push(c);
	new ResizeObserver(() => c.resize()).observe(el);
}
function baseOpt(t) {
	return {
		aria: { enabled: true },
		textStyle: { fontFamily: "Figtree, system-ui, sans-serif", color: t.mut, fontSize: 13 },
		grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
		tooltip: {
			trigger: "axis",
			backgroundColor: t.card,
			borderColor: t.line,
			textStyle: { color: t.ink, fontSize: 13 },
			axisPointer: { type: "shadow", shadowStyle: { color: "rgba(127,127,127,.08)" } },
		},
		legend: {
			top: 0,
			left: 0,
			icon: "circle",
			itemWidth: 9,
			itemHeight: 9,
			textStyle: { color: t.mut, fontSize: 13 },
		},
		xAxis: {
			type: "category",
			axisLine: { lineStyle: { color: t.line } },
			axisTick: { show: false },
			axisLabel: { color: t.mut },
		},
		yAxis: {
			type: "value",
			splitLine: { lineStyle: { color: t.line, type: "dashed" } },
			axisLabel: { color: t.mut },
		},
	};
}
const M12 = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
ROUTES["associados-dashboard"] = {
	crumbs: ["Associados", "Visão geral"],
	html() {
		const k = (l, v, pct, c) =>
			`<div class="kpi"><span class="l">${l}</span><span class="v num">${v}</span><span class="sub" style="--c:${c}"><b>${pct}</b> dos ativos</span></div>`;
		return `<header class="ph"><div><h1>Dashboard de associados</h1><p>Visão geral dos associados ativos e suas estatísticas.</p></div></header>
<section class="toolbar" aria-label="Filtros"><form class="filters collapsible" id="dbf"><button type="button" class="btn out sm ftog" aria-expanded="false">${ic(
			"sliders-horizontal",
			"sm"
		)}Filtros</button>
<div class="field"><span class="lbl" id="dCat-l">Categoria</span>${sel({
			id: "dCat",
			items: optsOf(["Beneficiário", "Escotista", "Dirigente", "Contribuinte"], "Todas"),
		})}</div>
<div class="field"><span class="lbl" id="dRamo-l">Ramo</span>${sel({
			id: "dRamo",
			items: optsOf(Object.values(RAMO)),
		})}</div>
<div class="field"><span class="lbl" id="dSec-l">Seção</span>${sel({
			id: "dSec",
			items: optsOf(Object.values(SECOES).flat(), "Todas"),
		})}</div>
<div class="field"><span class="lbl" id="dFun-l">Função</span>${sel({
			id: "dFun",
			items: optsOf([...ADULTO_FUN, "Diretor presidente", "Diretor financeiro"], "Todas"),
		})}</div>
<div class="acts"><button type="reset" class="btn ghost sm">Limpar</button><button type="submit" class="btn sm">Aplicar</button></div></form></section>
<section class="card kstrip" aria-label="Indicadores"><div class="kpi"><span class="l">Ativos</span><span class="v num">142</span><div class="bd"><div><span>Beneficiários</span><b class="num">104</b></div><div><span>Adultos</span><b class="num">34</b></div><div><span>Outros</span><b class="num">4</b></div></div></div>
${k("Registro válido", 118, "83%", "var(--green-ink)")}${k(
			"Vencidos",
			14,
			"10%",
			"var(--red-ink)"
		)}${k("Isentos", 6, "4%", "var(--tint-ink)")}${k(
			"Provisórios",
			4,
			"3%",
			"var(--amber-ink)"
		)}</section>
<div class="charts">
<section class="card pad"><div class="cardhead"><h3>Ativos por ramo e categoria</h3></div><div class="chart" id="ch1"></div></section>
<section class="card pad"><div class="cardhead"><div><h3>Vencimento de registro</h3><p>Próximos 6 meses</p></div></div><div class="chart" id="ch2"></div></section>
<section class="card pad"><div class="cardhead"><div><h3>Ativos</h3><p>Últimos 12 meses</p></div></div><div class="chart" id="ch3"></div></section>
<section class="card pad"><div class="cardhead"><div><h3>Novos associados</h3><p>Últimos 12 meses</p></div></div><div class="chart" id="ch4"></div></section>
<section class="card pad full"><div class="cardhead"><div><h3>Evasão</h3><p>Últimos 12 meses · associados que saíram do grupo</p></div></div><div class="chart" id="ch5" style="height:260px"></div></section></div>`;
	},
	mount() {
		charts.splice(0).forEach((c) => c.dispose());
		const t = themeColors();
		const fb = $("#dbf");
		if (!fb.dataset.b) {
			fb.dataset.b = 1;
			fb.addEventListener("submit", (e) => {
				e.preventDefault();
				toast("Filtros aplicados");
			});
		}
		const b = baseOpt(t);
		const ramos = ["Filhotes", "Lobinho", "Escoteiro", "Sênior", "Pioneiro", "Não se aplica"];
		mkChart($("#ch1"), {
			...b,
			color: TOL,
			xAxis: { ...b.xAxis, data: ramos },
			series: [
				["Beneficiário", [8, 34, 32, 18, 12, 0]],
				["Escotista", [2, 8, 8, 5, 2, 0]],
				["Dirigente", [0, 0, 0, 0, 0, 9]],
				["Outros", [0, 0, 0, 0, 0, 4]],
			]
				.map(([n, d]) => ({
					name: n,
					type: "bar",
					stack: "t",
					data: d,
					barWidth: "46%",
					itemStyle: { borderRadius: 0 },
				}))
				.map((s, i, a) =>
					i === a.length - 1 ? { ...s, itemStyle: { borderRadius: [6, 6, 0, 0] } } : s
				),
		});
		mkChart($("#ch2"), {
			...b,
			legend: { show: false },
			xAxis: { ...b.xAxis, data: ["Dez", "Jan", "Fev", "Mar", "Abr", "Mai"] },
			series: [
				{
					name: "Registros que vencem",
					type: "bar",
					barWidth: "46%",
					data: [{ value: 12, itemStyle: { color: t.amber } }, 9, 15, 22, 6, 4],
					itemStyle: { color: TOL[0], borderRadius: [6, 6, 0, 0] },
					label: { show: true, position: "top", color: t.ink, fontWeight: 600 },
				},
			],
		});
		mkChart($("#ch3"), {
			...b,
			legend: { show: false },
			xAxis: { ...b.xAxis, data: M12, boundaryGap: false },
			yAxis: { ...b.yAxis, min: 120 },
			series: [
				{
					name: "Ativos",
					type: "line",
					smooth: 0.25,
					symbol: "circle",
					symbolSize: 7,
					data: [128, 131, 135, 138, 137, 140, 139, 141, 143, 144, 141, 142],
					lineStyle: { width: 2.5, color: TOL[0] },
					itemStyle: { color: TOL[0] },
				},
			],
		});
		mkChart($("#ch4"), {
			...b,
			legend: { show: false },
			xAxis: { ...b.xAxis, data: M12 },
			series: [
				{
					name: "Novos associados",
					type: "bar",
					barWidth: "50%",
					data: [3, 5, 6, 4, 2, 5, 1, 4, 5, 3, 2, 2],
					itemStyle: { color: TOL[1], borderRadius: [6, 6, 0, 0] },
				},
			],
		});
		mkChart($("#ch5"), {
			...b,
			xAxis: { ...b.xAxis, data: M12 },
			yAxis: [
				{ ...b.yAxis, name: "" },
				{
					type: "value",
					axisLabel: { color: t.mut, formatter: "{value}%" },
					splitLine: { show: false },
				},
			],
			series: [
				{
					name: "Saídas",
					type: "bar",
					barWidth: "40%",
					data: [1, 2, 1, 0, 3, 1, 2, 1, 2, 1, 4, 1],
					itemStyle: { color: TOL[5], borderRadius: [6, 6, 0, 0] },
				},
				{
					name: "Taxa de evasão",
					type: "line",
					yAxisIndex: 1,
					smooth: false,
					symbol: "diamond",
					symbolSize: 8,
					lineStyle: { type: "dashed", width: 2, color: TOL[3] },
					itemStyle: { color: TOL[3] },
					data: [0.8, 1.5, 0.7, 0, 2.2, 0.7, 1.4, 0.7, 1.4, 0.7, 2.8, 0.7],
				},
			],
		});
	},
};
