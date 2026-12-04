/* ===== Projetos: entrada, casa do projeto e avaliação individual (dados de exemplo) ===== */
const PJH = { escopo: "meus", vista: "quadro", busca: "", cancel: false, perfil: "coord" };
const PJC = { c: "aprov-eu", aba: "", ajOk: {}, obj: {} };

const PJ_ETAPAS = [
	{ k: "Rascunho", tom: "mutd", pill: "soft" },
	{ k: "Em aprovação", tom: "amber", pill: "amber" },
	{ k: "Aprovado", tom: "teal", pill: "teal" },
	{ k: "Em execução", tom: "green", pill: "green" },
	{ k: "Concluído", tom: "mutd", pill: "soft" },
];
const PJ_LISTA = [
	{
		id: "horta",
		t: "Horta comunitária na sede",
		st: "Rascunho",
		co: "Beatriz Lima",
		per: "fev–jul/2027",
		sub: "2 ajustes pedidos",
		subc: "red",
		papel: "Você apadrinha",
		meu: 1,
		c: "ajustes",
	},
	{
		id: "trilha",
		t: "Trilha sinalizada no Parque do Carmo",
		st: "Rascunho",
		co: "Paulo Teixeira",
		per: "mar–mai/2027",
		sub: "Editado há 12 dias",
		c: "rascunho",
	},
	{
		id: "acamp",
		t: "Acampamento de verão do Clã",
		st: "Em aprovação",
		co: "João Pedro Moraes",
		per: "jan/2027",
		sub: "Etapa 2 de 3 · Chefe de Seção",
		papel: "Você aprova",
		vez: 1,
		meu: 1,
		c: "aprov-eu",
	},
	{
		id: "biblio",
		t: "Biblioteca de campo da Tropa",
		st: "Em aprovação",
		co: "Lívia Martins",
		per: "fev–jun/2027",
		sub: "Etapa 3 de 3 · Diretoria",
		c: "aprov-coord",
	},
	{
		id: "feira",
		t: "Feira de trocas de uniformes",
		st: "Aprovado",
		co: "Carla Mendes",
		per: "mar/2027",
		sub: "Aprovado em 28/11 · aguardando início",
		c: "aprovado",
	},
	{
		id: "pintura",
		t: "Mutirão de pintura da sede",
		st: "Em execução",
		co: "Marina Duarte",
		per: "set–nov/2026",
		sub: "Terminou em 28/11 · encerrar",
		subc: "amber",
		papel: "Você coordena",
		vez: 1,
		meu: 1,
		c: "execucao-fim",
	},
	{
		id: "radio",
		t: "Oficina de radioamador (JOTA-JOTI)",
		st: "Em execução",
		co: "Paulo Teixeira",
		per: "ago/2026–mar/2027",
		sub: "5 de 14 tarefas · 2 atrasadas",
		subc: "red",
		papel: "Você está na equipe",
		meu: 1,
		c: "execucao",
	},
	{
		id: "recic",
		t: "Ponto de reciclagem no bairro",
		st: "Em execução",
		co: "Lívia Martins",
		per: "out/2026–fev/2027",
		sub: "8 de 9 tarefas",
		c: "execucao",
	},
	{
		id: "natal",
		t: "Campanha de Natal 2025",
		st: "Concluído",
		co: "Carla Mendes",
		per: "nov/2025–jan/2026",
		sub: "Concluído em 20/01/2026",
		papel: "Você esteve na equipe",
		meu: 1,
		c: "concluido",
	},
	{
		id: "almox",
		t: "Reforma do almoxarifado",
		st: "Concluído",
		co: "Paulo Teixeira",
		per: "jun–set/2026",
		sub: "Concluído em 15/09/2026",
		c: "concluido",
	},
	{
		id: "jambo",
		t: "Viagem ao Jamboree regional",
		st: "Cancelado",
		co: "Ana Ribeiro",
		per: "jul/2026",
		sub: "Cancelado em 02/05/2026",
		c: "cancelado",
	},
];
const PJ_ATENCAO = [
	{
		dot: "amber",
		t: "Aprovar “Acampamento de verão do Clã”",
		s: "Você é o chefe de seção · enviado há 2 dias",
		c: "aprov-eu",
	},
	{
		dot: "red",
		t: "Ajustes pedidos em “Horta comunitária na sede”",
		s: "Você apadrinha · 2 comentários de Ana Ribeiro",
		c: "ajustes",
	},
	{
		dot: "amber",
		t: "Encerrar “Mutirão de pintura da sede”",
		s: "Terminou em 28/11 · avaliação ainda não começou",
		c: "execucao-fim",
	},
	{
		dot: "red",
		t: "2 tarefas suas atrasadas em “Oficina de radioamador”",
		s: "A mais antiga venceu em 25/11",
		c: "execucao",
		aba: "tarefas",
	},
];
const stTom = (st) => PJ_ETAPAS.find((e) => e.k === st) || { tom: "red", pill: "red" };

/* ---------- entrada ---------- */
function pjCard(p) {
	return `<a class="kcard" href="#projeto" data-cen="${p.c}"${
		p.aba ? ` data-aba="${p.aba}"` : ""
	}>
${
	p.papel || p.vez
		? `<div class="tops">${p.papel ? `<span class="tchip">${esc(p.papel)}</span>` : ""}${
				p.vez
					? `<span class="pj-vez" style="margin-left:auto"><span class="dot amber"></span>Sua vez</span>`
					: ""
		  }</div>`
		: ""
}
<span class="t">${esc(p.t)}</span>
<span class="pj-sub ${p.subc || ""}">${esc(p.sub)}</span>
<span class="pj-foot"><span class="who"><span class="lc xs" aria-hidden="true">${ini(
		p.co
	)}</span>${esc(p.co)}</span><span class="num nw">${esc(p.per)}</span></span>
</a>`;
}
function pjFiltrados() {
	const q = PJH.busca.trim().toLowerCase();
	return PJ_LISTA.filter(
		(p) =>
			(PJH.escopo === "todos" || p.meu) &&
			(PJH.cancel || p.st !== "Cancelado") &&
			(!q || p.t.toLowerCase().includes(q) || p.co.toLowerCase().includes(q))
	);
}
function pjHubCorpo() {
	if (PJH.perfil === "novo")
		return `<div class="card pad"><div class="pj-empty"><img src="gris-idea.webp" alt=""><b>Nenhum projeto por aqui ainda</b><span>Projetos são ideias do grupo com começo, meio e fim: um mutirão, um acampamento, uma campanha. Comece escrevendo o termo de abertura.</span><div class="ac"><a class="btn" href="#projeto-novo">${ic(
			"plus",
			"sm"
		)}Novo projeto</a></div></div></div>`;
	const l = pjFiltrados();
	if (!l.length) {
		if (PJH.busca.trim())
			return `<div class="card pad"><div class="pj-empty"><img src="gris-search.webp" alt=""><b>Nenhum projeto com “${esc(
				PJH.busca.trim()
			)}”</b><span>Confira a grafia ou procure em todos os projetos.</span><div class="ac"><button class="btn out sm" data-pj-limpa>Limpar busca</button></div></div></div>`;
		return `<div class="card pad"><div class="pj-empty"><img src="gris-sad.webp" alt=""><b>Você ainda não participa de nenhum projeto</b><span>Quando você coordenar, aprovar ou entrar na equipe de um projeto, ele aparece aqui.</span><div class="ac"><button class="btn out sm" data-pj-escopo="todos">Ver todos os projetos</button></div></div></div>`;
	}
	const cols = [...PJ_ETAPAS.map((e) => e.k), ...(PJH.cancel ? ["Cancelado"] : [])];
	const quadro = `<div class="kb pj-kb pj-vw-quadro" ${
		PJH.vista === "lista" ? "hidden" : ""
	}>${cols
		.map((k) => {
			const it = l.filter((p) => p.st === k);
			return `<section class="kcol" aria-label="${k}"><header><h3><span class="dot ${
				stTom(k).tom
			}"></span>${k}</h3><span class="cnt num">${it.length}</span></header>${
				it.length
					? it.map(pjCard).join("")
					: `<p class="kempty mut" style="font-size:14px;padding:4px 6px">Nenhum projeto.</p>`
			}</section>`;
		})
		.join("")}</div>`;
	const linha = (p) =>
		`<tr class="click" data-cen="${
			p.c
		}" tabindex="0"><td><span class="lead"><span class="lc" aria-hidden="true">${ini(
			p.co
		)}</span><span><span class="ln">${esc(p.t)}</span><span class="ls">${esc(
			p.co
		)}</span></span></span></td><td class="mutc ${
			p.subc === "red" ? "neg" : p.subc === "amber" ? "warn" : ""
		}">${esc(p.sub)}</td><td class="num nw mutc">${esc(p.per)}</td><td>${
			p.papel ? `<span class="tchip">${esc(p.papel)}</span>` : ""
		}</td><td class="r">${
			p.vez
				? `<span class="pj-vez" style="margin-right:10px"><span class="dot amber"></span>Sua vez</span>`
				: ""
		}<span class="tstat ${
			stTom(p.st).pill
		}"><span class="dot" style="--c:currentColor"></span>${p.st}</span></td></tr>`;
	const mrow = (p) =>
		`<li data-cen="${p.c}" tabindex="0"><span class="lc" aria-hidden="true">${ini(
			p.co
		)}</span><span class="n">${esc(p.t)}</span><span>${
			p.vez ? `<span class="pj-vez"><span class="dot amber"></span>Sua vez</span>` : ""
		}</span><span class="m"><span class="${
			p.subc === "red" ? "neg" : p.subc === "amber" ? "warn" : ""
		}">${esc(p.sub)}</span><span>· ${esc(p.co)}</span></span></li>`;
	const lista = `<div class="card tcard has-mlist pj-vw-lista" ${
		PJH.vista === "quadro" ? 'style="display:none"' : ""
	}><div class="tablewrap"><table class="tbl"><thead><tr><th>Projeto</th><th>Andamento</th><th>Período</th><th>Seu papel</th><th class="r">Etapa</th></tr></thead><tbody>${l
		.map(linha)
		.join("")}</tbody></table></div><div class="mlist-m">${cols
		.map((k) => {
			const it = l.filter((p) => p.st === k);
			return it.length
				? `<div class="pj-grp"><span class="dot ${
						stTom(k).tom
				  }"></span>${k}<span class="cnt">${
						it.length
				  }</span></div><ul class="mlist-m" style="display:block">${it
						.map(mrow)
						.join("")}</ul>`
				: "";
		})
		.join("")}</div></div>`;
	return quadro + lista;
}
ROUTES["projetos"] = {
	crumbs: ["Projetos"],
	html() {
		const viz = PJH.perfil === "viz";
		const at = PJH.perfil === "coord" ? PJ_ATENCAO : [];
		const nMeus = PJ_LISTA.filter((p) => p.meu && p.st !== "Cancelado").length;
		const nTodos = PJ_LISTA.filter((p) => p.st !== "Cancelado").length;
		return `<header class="ph"><div><h1>Projetos</h1><p>Acompanhe os projetos do grupo e o que está esperando por você.</p></div>${
			viz
				? ""
				: `<div class="acts"><a class="btn" href="#projeto-novo">${ic(
						"plus",
						"sm"
				  )}Novo projeto</a></div>`
		}</header>
${
	at.length
		? `<section class="card pad" aria-labelledby="pjAt"><div class="cardhead"><h2 id="pjAt">Precisa da sua atenção</h2><span class="mut num" style="font-size:14px">${
				at.length
		  } itens</span></div><div class="alist">${at
				.map(
					(a) =>
						`<a class="arow" href="#projeto" data-cen="${a.c}"${
							a.aba ? ` data-aba="${a.aba}"` : ""
						}><span class="dot ${a.dot}"></span><div><div class="t">${esc(
							a.t
						)}</div><div class="s">${esc(a.s)}</div></div>${ic(
							"chevron-right",
							"sm"
						)}</a>`
				)
				.join("")}</div></section>`
		: ""
}
${
	PJH.perfil === "novo"
		? ""
		: `<div class="pj-bar" role="search">
<div class="seg" role="group" aria-label="Quais projetos">${
				viz
					? ""
					: `<button aria-pressed="${
							PJH.escopo === "meus"
					  }" data-pj-escopo="meus">Meus <span class="cnt">${nMeus}</span></button>`
		  }<button aria-pressed="${
				PJH.escopo === "todos" || viz
		  }" data-pj-escopo="todos">Todos <span class="cnt">${nTodos}</span></button></div>
<label class="inwrap"><span class="sr">Buscar projeto</span>${ic(
				"search",
				"sm"
		  )}<input class="in" type="search" id="pjBusca" placeholder="Buscar por projeto ou coordenador" value="${esc(
				PJH.busca
		  )}"></label>
<label class="chk"><input type="checkbox" id="pjCanc" ${
				PJH.cancel ? "checked" : ""
		  }>Incluir cancelados</label>
<span class="sp"></span>
<div class="seg vw" role="group" aria-label="Forma de ver"><button aria-pressed="${
				PJH.vista === "quadro"
		  }" data-pj-vista="quadro">${ic("columns-3", "sm")}Quadro</button><button aria-pressed="${
				PJH.vista === "lista"
		  }" data-pj-vista="lista">${ic("list", "sm")}Lista</button></div>
</div>`
}
<div id="pjCorpo">${pjHubCorpo()}</div>`;
	},
	mount() {
		if (PJH.perfil === "viz") PJH.escopo = "todos";
		const b = $("#pjBusca");
		b &&
			b.addEventListener("input", (e) => {
				PJH.busca = e.target.value;
				$("#pjCorpo").innerHTML = pjHubCorpo();
			});
		const c = $("#pjCanc");
		c &&
			c.addEventListener("change", (e) => {
				PJH.cancel = e.target.checked;
				$("#pjCorpo").innerHTML = pjHubCorpo();
			});
	},
};

/* ---------- casa do projeto ---------- */
const PJ_CEN = {
	rascunho: {
		st: "Rascunho",
		pill: ["Rascunho", "soft"],
		fase: 0,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2027-02-06", "2027-07-31"],
	},
	ajustes: {
		st: "Rascunho",
		pill: ["Ajustes pedidos", "red"],
		fase: 0,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2027-02-06", "2027-07-31"],
	},
	"aprov-eu": {
		st: "Em aprovação",
		pill: ["Em aprovação", "amber"],
		fase: 1,
		quem: "Rafael",
		papel: "aprovador",
		dt: ["2027-02-06", "2027-07-31"],
	},
	"aprov-coord": {
		st: "Em aprovação",
		pill: ["Em aprovação", "amber"],
		fase: 1,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2027-02-06", "2027-07-31"],
	},
	"aprov-feito": {
		st: "Em aprovação",
		pill: ["Em aprovação", "amber"],
		fase: 1,
		quem: "Rafael",
		papel: "aprovador",
		dt: ["2027-02-06", "2027-07-31"],
		etapa: 3,
	},
	"ajustes-aprov": {
		st: "Rascunho",
		pill: ["Ajustes pedidos", "red"],
		fase: 0,
		quem: "Rafael",
		papel: "aprovador",
		dt: ["2027-02-06", "2027-07-31"],
	},
	aprovado: {
		st: "Aprovado",
		pill: ["Aprovado", "teal"],
		fase: 2,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2027-02-06", "2027-07-31"],
	},
	execucao: {
		st: "Em execução",
		pill: ["Em execução", "green"],
		fase: 2,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2026-09-05", "2027-01-30"],
	},
	"execucao-fim": {
		st: "Em execução",
		pill: ["Em execução", "green"],
		fase: 2,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2026-06-06", "2026-11-28"],
	},
	viz: {
		st: "Em execução",
		pill: ["Em execução", "green"],
		fase: 2,
		quem: "Ana",
		papel: "viz",
		dt: ["2026-09-05", "2027-01-30"],
	},
	encerramento: {
		st: "Em execução",
		pill: ["Encerrando", "green"],
		fase: 3,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2026-06-06", "2026-11-28"],
	},
	concluido: {
		st: "Concluído",
		pill: ["Concluído", "soft"],
		fase: 4,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2026-06-06", "2026-11-28"],
	},
	cancelado: {
		st: "Cancelado",
		pill: ["Cancelado", "red"],
		fase: -1,
		quem: "Beatriz",
		papel: "coord",
		dt: ["2027-02-06", "2027-07-31"],
	},
};
const PJ_PESSOAS = [
	["Beatriz Lima", "Coordenação · Tropa Sênior", ["Coordena", "Avalia"]],
	["Marina Duarte", "Escotista · Alcateia", ["Padrinho", "Aprova", "Avalia"]],
	["Rafael Nunes", "Chefe da Tropa Sênior", ["Aprova"]],
	["Ana Ribeiro", "Diretora presidente", ["Aprova"]],
	["Paulo Teixeira", "Logística", ["Avalia"]],
	["Lívia Martins", "Comunicação", ["Avalia"]],
	["Theo Albuquerque", "Plantio e escala das seções", ["Avalia"]],
];
const PJ_CRONO = [
	["Limpeza e preparo do terreno", 0, 0.14],
	["Construção dos canteiros", 0.15, 0.36],
	["Plantio com as seções", 0.38, 0.52],
	["Manutenção e colheita", 0.53, 1],
];
const pjD = (s) => new Date(s + "T12:00");
const pjBr = (s) => pjD(s).toLocaleDateString("pt-BR");
const pjPer = (dt) => {
	const a = pjBr(dt[0]),
		b = pjBr(dt[1]);
	return a.slice(6) === b.slice(6) ? `${a.slice(0, 5)} → ${b}` : `${a} → ${b}`;
};
const pjDias = (a, b) => Math.round((pjD(b) - a) / 864e5);
function pjCen() {
	return PJ_CEN[PJC.c] || PJ_CEN["aprov-eu"];
}
function pjAbas(c) {
	const k = PJC.c;
	const ab = [["resumo", "Resumo"]];
	if (c.fase >= 2 && k !== "aprovado")
		ab.push(["tarefas", "Tarefas", k.startsWith("execucao") || k === "viz" ? "14" : ""]);
	if (c.fase >= 2 && k !== "aprovado") ab.push(["reunioes", "Reuniões"]);
	ab.push(["pessoas", "Pessoas", "7"]);
	if (c.fase >= 3) ab.push(["avaliacao", "Avaliação", k === "encerramento" ? "3/5" : ""]);
	ab.push(["historico", "Histórico"]);
	return ab;
}
function pjAbaPadrao() {
	const k = PJC.c;
	if (k === "encerramento") return "avaliacao";
	if (k === "execucao" || k === "viz") return "tarefas";
	return "resumo";
}

function pjIdent(c) {
	const ini0 = pjD(c.dt[0]),
		fim = c.dt[1];
	const falta = pjDias(TODAY, fim);
	const perNota =
		c.fase === 2 && falta >= 0
			? `<small>faltam ${falta} dias</small>`
			: c.fase === 2 && falta < 0
			? `<small class="amber">terminou há ${-falta} dias</small>`
			: "";
	const exec = c.fase >= 2 && PJC.c !== "aprovado" && PJC.c !== "cancelado";
	const fases = ["Rascunho", "Aprovação", "Execução", "Encerramento", "Concluído"];
	const sub = [
		"",
		c.fase === 1 ? `Etapa ${c.etapa || 2} de 3` : c.fase > 1 ? "3 de 3" : "",
		"",
		"",
		"",
	];
	const ciclo = `<ol class="pj-ciclo ${
		c.fase < 0 ? "off" : ""
	}" aria-label="Ciclo do projeto">${fases
		.map((f, i) => {
			const st = c.fase < 0 ? "" : i < c.fase ? "done" : i === c.fase ? "now" : "";
			return `<li class="${st}" ${
				st === "now" ? 'aria-current="step"' : ""
			}><span class="mk">${st === "done" ? ic("check") : i + 1}</span><span class="tx">${f}${
				sub[i] ? `<small>${sub[i]}</small>` : ""
			}</span></li>`;
		})
		.join("")}</ol>
<div class="pj-ciclo-m">${
		c.fase < 0
			? `<b>Cancelado em 02/12/2026</b>`
			: `<span><b>${fases[c.fase]}</b> <span class="mut">· fase ${
					c.fase + 1
			  } de 5</span></span><span class="pts" aria-hidden="true">${fases
					.map((_, i) => `<i class="${i <= c.fase ? "on" : ""}"></i>`)
					.join("")}</span>`
	}</div>`;
	const fatos = [
		["calendar-days", "Período", `${pjPer(c.dt)}${perNota}`],
		["users", "Pessoas", `7 <small>4 na equipe · 3 aprovam</small>`],
		exec
			? [
					"list-checks",
					"Tarefas",
					PJC.c === "execucao" || PJC.c === "viz"
						? `5 de 14 <small class="red">2 atrasadas</small>`
						: `14 de 14 <small>concluídas</small>`,
			  ]
			: ["target", "Objetivos", `2 <small>4 etapas no cronograma</small>`],
		[
			"folder-open",
			"Pasta no Drive",
			`<a href="#" data-off="Pasta no Google Drive">Abrir pasta ${ic(
				"external-link",
				"xs"
			)}</a>`,
		],
	];
	return `<section class="card pj-id" aria-labelledby="pjTit">
<div class="pj-id-top"><span class="pj-emb" aria-hidden="true">${ic("folder-kanban")}</span>
<div class="pj-id-txt"><div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><h1 id="pjTit">Horta comunitária na sede</h1><span class="tstat ${
		c.pill[1]
	}"><span class="dot" style="--c:currentColor"></span>${c.pill[0]}</span></div>
<div class="pj-ctx"><span>Coordenação <b>Beatriz Lima</b></span><span class="pj-sep"></span><span>Padrinho <b>Marina Duarte</b></span><span class="pj-sep"></span><span>Tropa Sênior</span></div></div>
<div class="pj-acts"><button class="btn out sm" data-pj-pdf>${ic(
		"file-down",
		"sm"
	)}Gerar PDF</button><button class="iconbtn" data-pj-menu aria-label="Mais ações" aria-haspopup="menu">${ic(
		"ellipsis"
	)}</button></div></div>
<dl class="pj-fatos">${fatos
		.map(
			(f) =>
				`<div class="pj-fato"><span class="pst" aria-hidden="true">${ic(
					f[0]
				)}</span><div><dt>${f[1]}</dt><dd>${f[2]}</dd></div></div>`
		)
		.join("")}</dl>
${ciclo}
</section>`;
}

function pjNext(c) {
	const k = PJC.c;
	const box = (cls, icn, h, tx, bd = "", ac = "") =>
		`<section class="card pj-next" aria-labelledby="pjNx"><span class="pst ${cls}" aria-hidden="true">${ic(
			icn
		)}</span><h2 id="pjNx">${h}</h2><p class="tx">${tx}</p>${
			bd ? `<div class="bd">${bd}</div>` : ""
		}${ac ? `<div class="ac">${ac}</div>` : ""}</section>`;
	if (k === "rascunho") {
		const it = [
			[1, "Dados gerais"],
			[1, "Pessoas e aprovadores"],
			[1, "Objetivos"],
			[1, "Impacto e ODS"],
			[0, "Cronograma", "nenhuma etapa"],
			[1, "Recursos"],
			[0, "Riscos", "nenhum risco"],
			[1, "Sobre o projeto"],
		];
		return box(
			"",
			"file-text",
			"Oi, Beatriz! Falta pouco para enviar",
			"Complete as partes que faltam no termo de abertura. Quando tudo estiver preenchido, o projeto segue para o padrinho, a chefia da seção e a Diretoria.",
			`<ul class="pj-check">${it
				.map(
					(x) =>
						`<li class="${x[0] ? "ok" : "no"}"><span class="mk">${
							x[0] ? ic("check") : ""
						}</span>${
							x[0]
								? x[1]
								: `<b>${x[1]}</b><span class="mut" style="font-size:14px">· ${x[2]}</span>`
						}</li>`
				)
				.join("")}</ul>`,
			`<a class="btn" href="#projeto-novo">${ic(
				"pencil",
				"sm"
			)}Continuar editando</a><button class="btn out" disabled>${ic(
				"send",
				"sm"
			)}Enviar para aprovação</button><span class="hint">Faltam 2 partes</span>`
		);
	}
	if (k === "ajustes") {
		const aj = [
			[
				"Ana Ribeiro",
				"Diretoria",
				"O orçamento da madeira não aparece nos recursos. Inclua a estimativa ou diga quem vai doar.",
			],
			[
				"Ana Ribeiro",
				"Diretoria",
				"Combine com a chefia das seções o sábado do plantio antes de fechar o cronograma.",
			],
		];
		const pend = aj.filter((_, i) => !PJC.ajOk[i]).length;
		return box(
			pend ? "hot" : "",
			"message-square-text",
			pend
				? `A Diretoria pediu ${pend === 1 ? "1 ajuste" : pend + " ajustes"}`
				: "Ajustes resolvidos. Pode reenviar",
			pend
				? "Ajuste o termo de abertura e marque cada pedido como resolvido. O projeto volta para aprovação desde a primeira etapa."
				: "Todos os pedidos foram marcados como resolvidos. Ao reenviar, o padrinho recebe o aviso de novo.",
			`<ul class="pj-ajustes">${aj
				.map(
					(a, i) =>
						`<li class="${
							PJC.ajOk[i] ? "ok" : ""
						}"><span class="lc" aria-hidden="true">${ini(
							a[0]
						)}</span><div><span class="who">${a[0]} · ${a[1]} · 01/12</span><p>${esc(
							a[2]
						)}</p></div>${
							PJC.ajOk[i]
								? `<button class="btn ghost sm" data-pj-aj="${i}">${ic(
										"rotate-ccw",
										"sm"
								  )}Desfazer</button>`
								: `<button class="btn out sm" data-pj-aj="${i}">${ic(
										"check",
										"sm"
								  )}Marcar como resolvido</button>`
						}</li>`
				)
				.join("")}</ul>`,
			`<a class="btn ${pend ? "" : "out"}" href="#projeto-novo">${ic(
				"pencil",
				"sm"
			)}Editar termo de abertura</a><button class="btn ${
				pend ? "out" : ""
			}" data-pj-reenviar ${pend ? "disabled" : ""}>${ic(
				"send",
				"sm"
			)}Reenviar para aprovação</button>${
				pend ? `<span class="hint">Resolva os ${pend} pedidos para reenviar</span>` : ""
			}`
		);
	}
	if (k === "aprov-eu")
		return box(
			"hot",
			"badge-check",
			"Rafael, sua aprovação é esperada",
			"Você aprova como chefe da Tropa Sênior. Leia o termo de abertura logo abaixo e decida: aprovar leva o projeto para a Diretoria; pedir ajustes devolve para a coordenadora.",
			`<ul class="pj-check"><li class="ok"><span class="mk">${ic(
				"check"
			)}</span>Padrinho · Marina Duarte aprovou em 30/11</li><li class="no"><span class="mk"></span><b>Chefe de Seção</b><span class="mut" style="font-size:14px">· você</span></li></ul>`,
			`<button class="btn" data-pj-aprovar>${ic(
				"check",
				"sm"
			)}Aprovar etapa</button><button class="btn out" data-pj-ajustes>${ic(
				"message-square",
				"sm"
			)}Pedir ajustes</button>`
		);
	if (k === "aprov-feito")
		return box(
			"quiet",
			"circle-check",
			"Você aprovou. Agora é com a Diretoria",
			"Ana Ribeiro recebeu o aviso pelo WhatsApp. Você não precisa fazer mais nada; se ela pedir ajustes, o projeto volta para a coordenadora."
		);
	if (k === "ajustes-aprov")
		return box(
			"quiet",
			"message-square",
			"Você pediu ajustes",
			"Beatriz recebeu seu comentário e o projeto voltou para ela. Quando reenviar, você recebe o aviso para olhar de novo."
		);
	if (k === "aprov-coord")
		return box(
			"quiet",
			"hourglass",
			"Aguardando a chefia da seção",
			"O padrinho já aprovou. Rafael Nunes recebe um lembrete todo dia às 9h até decidir. Depois dele, falta só a Diretoria.",
			`<ul class="pj-check"><li class="ok"><span class="mk">${ic(
				"check"
			)}</span>Padrinho · Marina Duarte</li><li class="no"><span class="mk"></span><b>Chefe de Seção</b><span class="mut" style="font-size:14px">· Rafael Nunes</span></li><li><span class="mk"></span><span class="mut">Diretoria · Ana Ribeiro</span></li></ul>`
		);
	if (k === "aprovado")
		return box(
			"",
			"badge-check",
			"Projeto aprovado! Quando a equipe estiver pronta, comece",
			"Ao iniciar a execução, liberamos o quadro de tarefas e a agenda de reuniões para as 7 pessoas do projeto.",
			"",
			`<button class="btn" data-pj-iniciar>${ic(
				"play",
				"sm"
			)}Iniciar execução</button><span class="hint">Início previsto em 06/02/2027</span>`
		);
	if (k === "execucao" || k === "viz")
		return box(
			"quiet",
			"list-checks",
			"Projeto em andamento",
			k === "viz"
				? "Você acompanha este projeto pela Diretoria. Tarefas e reuniões são da equipe; aqui você só consulta."
				: "5 de 14 tarefas concluídas e 2 atrasadas. Próxima reunião em 07/12, às 10h, na sede.",
			"",
			k === "viz"
				? ""
				: `<button class="btn out" data-pj-aba="tarefas">${ic(
						"list-checks",
						"sm"
				  )}Ver tarefas atrasadas</button><button class="btn ghost" data-pj-encerrar>${ic(
						"flag",
						"sm"
				  )}Encerrar projeto</button>`
		);
	if (k === "execucao-fim")
		return box(
			"hot",
			"flag",
			"O prazo terminou. Hora de encerrar",
			"O projeto terminou em 28/11 e todas as 14 tarefas estão concluídas. Para encerrar, a equipe avalia como foi e você registra o resultado.",
			"",
			`<button class="btn" data-pj-encerrar>${ic(
				"flag",
				"sm"
			)}Encerrar projeto</button><span class="hint">Leva uns 10 minutos para você; o resto é da equipe</span>`
		);
	if (k === "encerramento")
		return box(
			"",
			"flag",
			"Encerramento: 3 passos",
			"Faça na ordem que preferir. Dá para concluir antes de todos responderem, mas o registro fica incompleto.",
			`<ol class="pj-steps3"><li class="ok"><span class="h"><span class="n">${ic(
				"check"
			)}</span>Avaliações individuais</span><span class="s"><b>3 de 5</b> responderam. Convites enviados em 29/11.</span><button class="linkbtn" data-pj-aba="avaliacao">Reenviar para quem falta ${ic(
				"chevron-right",
				"sm"
			)}</button></li><li><span class="h"><span class="n">2</span>Avaliação geral</span><span class="s">Objetivos atingidos e aprendizados do projeto.</span><button class="linkbtn" data-pj-aba="avaliacao">Preencher ${ic(
				"chevron-right",
				"sm"
			)}</button></li><li><span class="h"><span class="n">3</span>Concluir</span><span class="s">Fecha tarefas e reuniões; a avaliação continua editável.</span><button class="btn sm" data-pj-concluir style="align-self:flex-start;margin-top:auto">${ic(
				"circle-check",
				"sm"
			)}Concluir projeto</button></li></ol>`
		);
	if (k === "concluido")
		return box(
			"quiet",
			"circle-check",
			"Projeto concluído em 02/12/2026",
			"Obrigado pelo trabalho! A avaliação geral continua aberta para você completar quando quiser.",
			"",
			`<button class="btn out" data-pj-aba="avaliacao">${ic(
				"clipboard-check",
				"sm"
			)}Ver avaliação</button><button class="btn ghost" data-pj-pdf>${ic(
				"file-down",
				"sm"
			)}Baixar relatório</button>`
		);
	if (k === "cancelado")
		return box(
			"quiet",
			"octagon-x",
			"Projeto cancelado em 02/12/2026",
			"Ana Ribeiro cancelou o projeto. Ele fica guardado só para consulta."
		);
	return "";
}

function pjGantt(c) {
	const a = pjD(c.dt[0]),
		b = pjD(c.dt[1]);
	const s = new Date(a.getFullYear(), a.getMonth(), 1);
	const n = (b.getFullYear() - s.getFullYear()) * 12 + b.getMonth() - s.getMonth() + 1;
	const span = new Date(s.getFullYear(), s.getMonth() + n, 1) - s;
	const off = (a - s) / span,
		len = (b - a) / span;
	const hoje = (TODAY - s) / span;
	const mostrarHoje = c.fase >= 2 && hoje > 0 && hoje < 1;
	return `<div class="pj-gantt" style="--m:${n}"><span class="sp0"></span><div class="mh">${Array.from(
		{ length: n },
		(_, i) => {
			const d = new Date(s.getFullYear(), s.getMonth() + i, 1);
			return `<span>${MES3[d.getMonth()]}${
				d.getMonth() === 0 || i === 0 ? "/" + String(d.getFullYear()).slice(2) : ""
			}</span>`;
		}
	).join("")}</div>${PJ_CRONO.map((r, i) => {
		const l = off + r[1] * len,
			w = (r[2] - r[1]) * len;
		const feito = c.fase >= 3 || (mostrarHoje && l + w < hoje);
		return `<span class="lb">${r[0]}</span><div class="ln"><span class="bar ${
			feito ? "done" : ""
		}" style="left:${(l * 100).toFixed(2)}%;width:${(w * 100).toFixed(2)}%"></span>${
			mostrarHoje && i === 0
				? `<span class="hoje" style="left:${(hoje * 100).toFixed(
						2
				  )}%"><span>hoje</span></span>`
				: mostrarHoje
				? `<span class="hoje" style="left:${(hoje * 100).toFixed(2)}%"></span>`
				: ""
		}</div>`;
	}).join("")}</div>`;
}
const pjCab = (icn, h, extra = "") =>
	`<div class="pj-ch"><span class="pst" aria-hidden="true">${ic(
		icn
	)}</span><h2>${h}</h2>${extra}</div>`;

function pjResumo(c) {
	const rasc = PJC.c === "rascunho";
	const v = (t, warn) => `<span class="pj-vazio ${warn ? "warn" : ""}">${t}</span>`;
	const apv = (() => {
		const et = c.fase === 1 ? c.etapa || 2 : c.fase > 1 ? 4 : 0;
		const st = (i) =>
			c.fase < 0 && i > 1 ? "" : i < et ? "ok" : i === et && c.fase === 1 ? "now" : "";
		const linhas = [
			["Padrinho", "Marina Duarte", "30/11"],
			["Chefe de Seção", "Rafael Nunes", "02/12"],
			["Diretoria", "Ana Ribeiro", "03/12"],
		];
		return `<section class="card pad">${pjCab("badge-check", "Aprovação")}${
			c.fase === 0
				? `<p class="mut" style="font-size:14px;margin-bottom:12px">Depois de enviado, o projeto passa por três etapas:</p>`
				: ""
		}<ol class="pj-apv">${linhas
			.map((x, i) => {
				const s = c.fase === 0 ? "" : st(i + 1);
				return `<li class="${s}"><span class="mk">${
					s === "ok" ? ic("check") : i + 1
				}</span><span class="t">${x[0]}</span><span class="ppl">${
					s === "ok"
						? `<span>${ic("circle-check", "sm")}${x[1]} · ${x[2]}</span>`
						: `<span class="w">${s === "now" ? ic("clock", "sm") : ""}${x[1]}${
								s === "now" ? " · aguardando" : ""
						  }</span>`
				}</span></li>`;
			})
			.join("")}</ol></section>`;
	})();
	return `<div class="pj-res"><div class="pj-col">
<section class="card pad">${pjCab(
		"file-text",
		"Sobre o projeto"
	)}<dl class="pj-dl"><div><dt>Por que este projeto</dt><dd>Os fundos da sede estão sem uso desde a reforma. Uma horta com canteiros elevados dá às seções um espaço para aprender fazendo, cuidar de algo juntas ao longo de meses e levar para casa o que plantaram.</dd></div><div><dt>Como se alinha com o escotismo</dt><dd>Aprender fazendo, vida em equipe na escala de cuidados e contato com a natureza dentro da própria sede. Os jovens da Tropa Sênior lideram a construção e ensinam as seções menores.</dd></div></dl></section>
<section class="card pad">${pjCab(
		"target",
		"Objetivos"
	)}<ol class="pj-obj"><li><b>Construir 6 canteiros elevados na área dos fundos da sede</b><span>Como medir: 6 canteiros prontos e plantados até abril</span></li><li><b>Envolver as seções na manutenção semanal</b><span>Como medir: escala com as 4 seções cumprida por 8 semanas</span></li></ol></section>
<section class="card pad">${pjCab(
		"sparkles",
		"Impacto"
	)}<dl class="pj-dl"><div><dt>Competências e blocos de aprendizagem</dt><dd>Autonomia, trabalho em equipe e cuidado com o ambiente.</dd></div><div><dt>Especialidades</dt><dd class="pj-tags"><span class="tchip">Jardinagem</span><span class="tchip">Ecologia</span><span class="tchip">Culinária</span></dd></div><div><dt>Objetivos de Desenvolvimento Sustentável</dt><dd class="pj-tags"><span class="tchip">2 · Fome zero</span><span class="tchip">3 · Saúde e bem-estar</span><span class="tchip">11 · Cidades sustentáveis</span><span class="tchip">15 · Vida terrestre</span></dd></div></dl></section>
<section class="card pad">${pjCab("calendar-days", "Cronograma")}${
		rasc ? v("Nenhuma etapa no cronograma ainda.", 1) : pjGantt(c)
	}</section>
<section class="card pad">${pjCab(
		"shield-check",
		"Recursos e riscos"
	)}<dl class="pj-dl"><div><dt>Recursos</dt><dd><ul class="pj-ul"><li>Madeira de reflorestamento para 6 canteiros</li><li>Terra adubada (2 m³)</li><li>Mudas e sementes</li><li>Ferramentas de jardinagem</li></ul></dd></div><div><dt>Riscos</dt><dd>${
		rasc
			? v("Nenhum risco listado ainda.", 1)
			: `<ul class="pj-risk"><li><b>Chuva forte atrasar a obra</b><span>${ic(
					"arrow-right",
					"xs"
			  )}Reservar dois sábados extras em março</span></li><li><b>Baixa adesão das seções</b><span>${ic(
					"arrow-right",
					"xs"
			  )}Escala definida com os chefes de seção antes do início</span></li></ul>`
	}</dd></div></dl>
<details class="pj-ia"><summary>${ic("sparkles", "sm")}Revisão por IA do termo de abertura${ic(
		"chevron-right",
		"sm chev"
	)}</summary><p>O termo está claro e os objetivos têm métrica. Sugestões: detalhar quem cuida da horta nas férias de julho e incluir o custo estimado da madeira nos recursos.</p></details></section>
</div><div class="pj-col">${apv}
<section class="card pad">${pjCab(
		"users",
		"Pessoas",
		`<button class="linkbtn" data-pj-aba="pessoas">Ver todas ${ic(
			"chevron-right",
			"sm"
		)}</button>`
	)}<ul class="pj-mini">${PJ_PESSOAS.slice(0, 5)
		.map(
			(p) =>
				`<li><span class="lc" aria-hidden="true">${ini(p[0])}</span>${
					p[0]
				}<span class="f">${p[2][0]}</span></li>`
		)
		.join("")}</ul></section></div></div>`;
}

function pjPessoas(c) {
	const edita = c.fase === 2 && PJC.c !== "viz" && PJC.c !== "aprovado";
	return `<section class="card pad">${pjCab(
		"users",
		"Pessoas do projeto",
		edita
			? `<button class="btn out sm" data-pj-addp>${ic(
					"user-plus",
					"sm"
			  )}Adicionar pessoa</button>`
			: ""
	)}<p class="mut" style="font-size:14px;margin:-6px 0 10px">${
		edita
			? "Quem aprova não pode ser removido. Marque quem recebe o convite de avaliação no encerramento."
			: c.fase < 2
			? "Para mudar a equipe agora, edite o termo de abertura."
			: "Só a coordenação muda a equipe durante a execução."
	}</p><ul class="pj-ppl">${PJ_PESSOAS.map(
		(p, i) =>
			`<li><span class="lc" aria-hidden="true">${ini(p[0])}</span><span><span class="n">${
				p[0]
			}</span><br><span class="f">${p[1]}</span></span><span class="roles">${p[2]
				.map((r) => `<span class="tchip">${r}</span>`)
				.join(
					""
				)}</span><span class="ra"><button class="iconbtn sm" data-tip="Copiar e-mail" aria-label="Copiar e-mail de ${
				p[0]
			}" data-pj-copia>${ic(
				"copy",
				"sm"
			)}</button><button class="iconbtn sm" data-tip="Conversar no WhatsApp" aria-label="WhatsApp de ${
				p[0]
			}" data-off="WhatsApp">${ic("message-circle", "sm")}</button>${
				edita
					? `<button class="iconbtn sm mutb" data-pj-pmenu="${i}" aria-label="Mais ações para ${
							p[0]
					  }" aria-haspopup="menu">${ic("ellipsis", "sm")}</button>`
					: ""
			}</span></li>`
	).join("")}</ul></section>`;
}

function pjTarefas(c) {
	const viz = PJC.c === "viz";
	const done = c.fase >= 3 || PJC.c === "execucao-fim";
	const card = (t, who, d, late) =>
		`<div class="kcard"><span class="t">${t}</span><span class="meta"><span class="who" style="gap:6px;font-weight:400"><span class="lc xs" aria-hidden="true">${ini(
			who
		)}</span>${who}</span><span class="num ${late ? "late" : ""}">${ic(
			"calendar-days",
			"xs"
		)}${d}</span></span></div>`;
	const cols = done
		? [
				["A fazer", "mutd", []],
				["Em andamento", "amber", []],
				["Validar", "amber", []],
				[
					"Concluído",
					"green",
					[
						card("Plantio com as seções", "Theo Albuquerque", "24/04"),
						card("Construção dos canteiros", "Paulo Teixeira", "31/03"),
					],
				],
		  ]
		: [
				[
					"A fazer",
					"mutd",
					[
						card("Comprar mudas de hortaliças", "Lívia Martins", "10/12"),
						card("Montar escala das seções", "Theo Albuquerque", "14/12"),
					],
				],
				[
					"Em andamento",
					"amber",
					[
						card("Encomendar terra adubada", "Paulo Teixeira", "28/11", 1),
						card("Fixar canteiros 5 e 6", "Beatriz Lima", "01/12", 1),
					],
				],
				["Validar", "amber", [card("Orçamento da madeira", "Paulo Teixeira", "05/12")]],
				["Concluído", "green", [card("Limpeza do terreno", "Beatriz Lima", "20/09")]],
		  ];
	return `<div class="ph" style="align-items:center"><p class="mut" style="margin:0">${
		viz
			? "Quadro da equipe, só para consulta."
			: "O mesmo quadro de Tarefas do portal, só com as tarefas deste projeto."
	}</p><div class="acts">${
		viz || done ? "" : `<button class="btn sm">${ic("plus", "sm")}Nova tarefa</button>`
	}</div></div>
<div class="kb">${cols
		.map(
			(k) =>
				`<section class="kcol"><header><h3><span class="dot ${k[1]}"></span>${
					k[0]
				}</h3><span class="cnt num">${k[2].length}</span></header>${
					k[2].join("") ||
					`<p class="mut" style="font-size:14px;padding:4px 6px">Nada aqui.</p>`
				}</section>`
		)
		.join("")}</div>`;
}

function pjReunioes(c) {
	const viz = PJC.c === "viz";
	const r = (d, m, t, s) =>
		`<li><span class="pj-dt"><b>${d}</b><small>${m}</small></span><span><span class="t">${t}</span><br><span class="s">${s}</span></span>${ic(
			"chevron-right",
			"sm"
		)}</li>`;
	const fim = c.fase >= 3 || PJC.c === "execucao-fim";
	return `<section class="card pad">${pjCab(
		"calendar-clock",
		"Reuniões",
		viz || fim
			? ""
			: `<button class="btn out sm" data-pj-reun>${ic("plus", "sm")}Marcar reunião</button>`
	)}${
		fim
			? ""
			: `<p class="pj-reun-h">Próximas</p><ul class="pj-reun">${r(
					"07",
					"dez",
					"Planejamento do plantio",
					"Sáb., 10h · sede · pauta com 3 itens"
			  )}${r("18", "jan", "Revisão do meio do projeto", "Sáb., 9h30 · online")}</ul>`
	}<p class="pj-reun-h">Anteriores</p><ul class="pj-reun">${r(
		"16",
		"nov",
		"Construção: divisão de tarefas",
		"Sáb., 10h · sede · ata registrada"
	)}${r(
		"05",
		"set",
		"Abertura com a equipe",
		"Sáb., 10h · sede · ata registrada"
	)}</ul></section>`;
}

function pjAvaliacao(c) {
	const conc = PJC.c === "concluido";
	const av = [
		["Beatriz Lima", 1],
		["Marina Duarte", 1],
		["Paulo Teixeira", 1],
		["Lívia Martins", conc],
		["Theo Albuquerque", conc],
	];
	const sel = (i, v, cls, l) =>
		`<button aria-pressed="${
			PJC.obj[i] === v
		}" class="${cls}" data-pj-obj="${i}:${v}">${l}</button>`;
	return `<div class="pj-col">
<section class="card pad">${pjCab(
		"users",
		"Avaliações individuais",
		`<span class="mut num" style="font-size:14px">${conc ? "5" : "3"} de 5 responderam</span>`
	)}
<div class="pj-kpis"><div><span class="l">Resultado do projeto</span><div class="v">8,7<small>/10</small></div></div><div><span class="l">Satisfação com a equipe</span><div class="v">9,0<small>/10</small></div></div><div><span class="l">Respostas</span><div class="v">${
		conc ? "5" : "3"
	}<small>de 5</small></div></div></div>
<ul class="pj-av">${av
		.map(
			(a) =>
				`<li><span class="lc" aria-hidden="true">${ini(a[0])}</span><span>${a[0]}</span>${
					a[1]
						? `<span class="tstat green"><span class="dot" style="--c:currentColor"></span>Respondeu</span>`
						: `<span class="tstat amber"><span class="dot" style="--c:currentColor"></span>Aguardando</span>`
				}<span class="ac">${
					a[1]
						? `<button class="btn ghost sm" data-off="Ver resposta">Ver resposta</button>`
						: `<button class="btn out sm" data-pj-reenv>${ic(
								"send",
								"sm"
						  )}Reenviar</button>`
				}</span></li>`
		)
		.join("")}</ul>
<details class="pj-ia"><summary>${ic("sparkles", "sm")}Resumo das respostas por IA${ic(
		"chevron-right",
		"sm chev"
	)}</summary><p>A equipe destaca a participação das seções no plantio e pede mais divulgação para os responsáveis. Dois avaliadores citam atraso na compra da terra.</p></details></section>
<section class="card pad">${pjCab(
		"clipboard-check",
		"Avaliação geral",
		`<span class="mut" style="font-size:14px">Preenchida pela coordenação</span>`
	)}
<p class="lbl" style="margin-bottom:10px">Os objetivos foram atingidos?</p>
<ul class="pj-objat">${[
		"Construir 6 canteiros elevados na área dos fundos da sede",
		"Envolver as seções na manutenção semanal",
	]
		.map(
			(o, i) =>
				`<li><span>${o}</span><div class="seg" role="group" aria-label="${o}">${sel(
					i,
					"sim",
					"sim",
					"Sim"
				)}${sel(i, "parc", "parc", "Em parte")}${sel(i, "nao", "nao", "Não")}</div></li>`
		)
		.join("")}</ul>
<div class="pj-g2" style="margin-top:20px"><div class="field"><label class="lbl" for="aw1">O que funcionou bem?</label><textarea class="ta" id="aw1" placeholder="Ex.: as seções revezaram sem falhar nenhum sábado"></textarea></div><div class="field"><label class="lbl" for="aw2">O que não funcionou?</label><textarea class="ta" id="aw2"></textarea></div><div class="field"><label class="lbl" for="aw3">O que aprendemos</label><textarea class="ta" id="aw3"></textarea></div><div class="field"><label class="lbl" for="aw4">Recomendações para o próximo projeto</label><textarea class="ta" id="aw4"></textarea></div></div>
<div class="ac" style="display:flex;gap:8px;margin-top:18px;flex-wrap:wrap"><button class="btn" data-pj-salvaav>Salvar avaliação geral</button><button class="btn ghost" data-off="Gerar avaliação completa por IA">${ic(
		"sparkles",
		"sm"
	)}Gerar resumo completo</button></div></section></div>`;
}

function pjHistorico(c) {
	const k = PJC.c;
	const ev = [];
	const add = (cls, icn, t, s, d, q) => ev.push({ cls, icn, t, s, d, q });
	if (k === "cancelado")
		add("bad", "octagon-x", "Projeto cancelado", "por Ana Ribeiro", "02/12/2026");
	if (k === "concluido")
		add(
			"ok",
			"circle-check",
			"Projeto concluído",
			"por Beatriz Lima · avaliação geral pendente",
			"02/12/2026"
		);
	if (k === "encerramento" || k === "concluido")
		add(
			"",
			"flag",
			"Encerramento iniciado",
			"convites de avaliação enviados para 5 pessoas",
			"29/11/2026"
		);
	if (c.fase >= 2 && k !== "aprovado")
		add("", "play", "Execução iniciada", "por Beatriz Lima", "05/09/2026");
	if (c.fase >= 2)
		add(
			"ok",
			"badge-check",
			"Aprovado pela Diretoria",
			"Ana Ribeiro · última etapa",
			"03/12/2026"
		);
	if (c.fase >= 2 || (c.fase === 1 && (c.etapa || 2) > 2))
		add("ok", "check", "Chefe de Seção aprovou", "Rafael Nunes", "02/12/2026");
	if (c.fase >= 1 || k === "ajustes-aprov")
		add("ok", "check", "Padrinho aprovou", "Marina Duarte", "30/11/2026");
	if (k === "ajustes-aprov")
		ev.unshift({
			cls: "warn",
			icn: "message-square",
			t: "Ajustes pedidos",
			s: "por Rafael Nunes · Chefe de Seção",
			d: "03/12/2026",
			q: "Combine com as outras seções o sábado do plantio.",
		});
	if (c.fase >= 1 || k === "ajustes-aprov")
		add("", "send", "Reenviado para aprovação", "por Beatriz Lima", "29/11/2026");
	add(
		"warn",
		"message-square",
		"Ajustes pedidos",
		"por Ana Ribeiro · Diretoria",
		"20/11/2026",
		"O orçamento da madeira não aparece nos recursos. Inclua a estimativa ou diga quem vai doar."
	);
	add("", "send", "Enviado para aprovação", "por Beatriz Lima", "14/11/2026");
	add("", "file-text", "Termo de abertura criado", "por Beatriz Lima", "02/11/2026");
	return `<section class="card pad">${pjCab("history", "Histórico")}<ol class="pj-tempo">${ev
		.map(
			(e) =>
				`<li><span class="mk ${e.cls}">${ic(e.icn)}</span><span class="t">${
					e.t
				}</span><span class="d">${e.d}</span><span class="s">${e.s}</span>${
					e.q ? `<span class="q">“${esc(e.q)}”</span>` : ""
				}</li>`
		)
		.join("")}</ol></section>`;
}

function pjAbaHTML(c) {
	const a = PJC.aba;
	return a === "pessoas"
		? pjPessoas(c)
		: a === "tarefas"
		? pjTarefas(c)
		: a === "reunioes"
		? pjReunioes(c)
		: a === "avaliacao"
		? pjAvaliacao(c)
		: a === "historico"
		? pjHistorico(c)
		: pjResumo(c);
}
ROUTES["projeto"] = {
	crumbs: ["Projetos", "Horta comunitária na sede"],
	html() {
		const c = pjCen();
		const abas = pjAbas(c);
		if (!abas.some((x) => x[0] === PJC.aba)) PJC.aba = pjAbaPadrao();
		return `${pjIdent(c)}${pjNext(c)}
<div class="pj-tabs" role="tablist" aria-label="Seções do projeto">${abas
			.map(
				(x) =>
					`<button role="tab" id="tab-${x[0]}" aria-selected="${
						PJC.aba === x[0]
					}" aria-controls="pjPainel" data-pj-aba="${x[0]}" ${
						PJC.aba === x[0] ? "" : 'tabindex="-1"'
					}>${x[1]}${x[2] ? ` <span class="cnt">${x[2]}</span>` : ""}</button>`
			)
			.join("")}</div>
<div id="pjPainel" role="tabpanel" aria-labelledby="tab-${PJC.aba}">${pjAbaHTML(c)}</div>`;
	},
};
function pjRepinta(foco) {
	const pg = $("#page");
	pg.innerHTML = ROUTES[curRoute].html();
	ROUTES[curRoute].mount && ROUTES[curRoute].mount();
	if (foco) {
		const f = $(foco, pg);
		f && f.focus({ preventScroll: true });
	}
}
function pjVai(cen, msg, icn) {
	PJC.c = cen;
	PJC.aba = "";
	const s = $("#dPj");
	if (s) s.value = cen;
	pjRepinta();
	(document.body.classList.contains("phone")
		? $("#scroller")
		: document.scrollingElement
	).scrollTo({ top: 0, behavior: "smooth" });
	msg && toast(msg, icn || "check");
}

/* ---------- avaliação individual (pública) ---------- */
const PJA = { r: null, s: null, ok: false };
ROUTES["avaliacao-individual"] = {
	crumbs: ["Avaliação do projeto"],
	clean: true,
	html() {
		const esc10 = (k) =>
			`<div class="av-scale" role="radiogroup" aria-label="Nota de 0 a 10">${Array.from(
				{ length: 11 },
				(_, i) =>
					`<button type="button" role="radio" aria-checked="${
						PJA[k] === i
					}" aria-pressed="${PJA[k] === i}" data-av="${k}:${i}">${i}</button>`
			).join(
				""
			)}</div><div class="av-ends"><span>0 · nada bem</span><span>10 · muito bem</span></div>`;
		const top = `<div class="av-top"><img src="logo.webp" alt=""><b>Gris</b><span>· GE Serra Azul</span></div>`;
		if (PJA.ok)
			return `<div class="av-pg">${top}<section class="card"><div class="av-ok"><img src="gris-excited.webp" alt=""><h2>Valeu, Lívia!</h2><p>Sua avaliação foi registrada. A coordenação do projeto vê as respostas de todo mundo juntas.</p></div></section></div>`;
		return `<div class="av-pg">${top}
<section class="card pad"><div class="av-hero"><div><h1>Como foi o projeto “Horta comunitária na sede”?</h1><p>Oi, Lívia! Você esteve na equipe e sua opinião ajuda o grupo a fazer melhor da próxima vez. Leva uns 3 minutos.</p></div><img src="gris-idea.webp" alt=""></div></section>
<section class="card pad av-q"><span class="lbl">Que nota você dá para o resultado do projeto?</span>${esc10(
			"r"
		)}</section>
<section class="card pad av-q"><span class="lbl">E para a colaboração da equipe?</span>${esc10(
			"s"
		)}</section>
<section class="card pad av-q"><label class="lbl" for="av3">Os objetivos foram atingidos?</label><span class="sub">Objetivos: construir 6 canteiros elevados; envolver as seções na manutenção semanal.</span><textarea class="ta" id="av3" placeholder="Conte com suas palavras"></textarea></section>
<section class="card pad av-q"><label class="lbl" for="av4">O que foi muito bom?</label><textarea class="ta" id="av4"></textarea></section>
<section class="card pad av-q"><label class="lbl" for="av5">O que pode melhorar?</label><textarea class="ta" id="av5"></textarea></section>
<div class="av-foot"><span class="hint">Suas respostas vão só para a coordenação do projeto.</span><button class="btn" data-av-envia>${ic(
			"send",
			"sm"
		)}Enviar avaliação</button></div></div>`;
	},
};

/* ---------- interações ---------- */
document.addEventListener("click", (e) => {
	const cen = e.target.closest("[data-cen]");
	if (cen && !e.target.closest("[data-pj-escopo]")) {
		e.preventDefault();
		PJC.c = cen.dataset.cen;
		PJC.aba = cen.dataset.aba || "";
		PJC.ajOk = {};
		const s = $("#dPj");
		if (s) s.value = PJC.c;
		if (location.hash === "#projeto") go();
		else location.hash = "projeto";
		return;
	}
	const esc0 = e.target.closest("[data-pj-escopo]");
	if (esc0) {
		PJH.escopo = esc0.dataset.pjEscopo;
		pjRepinta();
		return;
	}
	const vw = e.target.closest("[data-pj-vista]");
	if (vw) {
		PJH.vista = vw.dataset.pjVista;
		$$("[data-pj-vista]").forEach((b) => b.setAttribute("aria-pressed", b === vw));
		$(".pj-vw-quadro").hidden = PJH.vista !== "quadro";
		$(".pj-vw-lista").style.display = PJH.vista === "lista" ? "" : "none";
		return;
	}
	if (e.target.closest("[data-pj-limpa]")) {
		PJH.busca = "";
		pjRepinta("#pjBusca");
		return;
	}
	const ab = e.target.closest("[data-pj-aba]");
	if (ab) {
		PJC.aba = ab.dataset.pjAba;
		const inTabs = ab.closest(".pj-tabs");
		pjRepinta(`#tab-${PJC.aba}`);
		if (!inTabs) $(".pj-tabs").scrollIntoView({ behavior: "smooth", block: "start" });
		return;
	}
	const aj = e.target.closest("[data-pj-aj]");
	if (aj) {
		const i = aj.dataset.pjAj;
		PJC.ajOk[i] = !PJC.ajOk[i];
		pjRepinta(`[data-pj-aj="${i}"]`);
		if (PJC.ajOk[i]) toast("Pedido marcado como resolvido.");
		return;
	}
	if (e.target.closest("[data-pj-reenviar]")) {
		PJC.ajOk = {};
		pjVai("aprov-coord", "Reenviado. Marina Duarte, a madrinha, recebeu o aviso.", "send");
		return;
	}
	if (e.target.closest("[data-pj-aprovar]")) {
		const d = openDialog({
			title: "Aprovar a etapa Chefe de Seção?",
			desc: "O projeto segue para a última etapa: a Diretoria.",
			body: `<p class="mut" style="font-size:15px">Ana Ribeiro recebe o aviso pelo WhatsApp. Sua aprovação fica registrada no histórico do projeto.</p>`,
			foot: `<button class="btn out" data-x>Voltar</button><span class="sp"></span><button class="btn" data-ok>${ic(
				"check",
				"sm"
			)}Aprovar etapa</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			pjVai("aprov-feito", "Etapa aprovada. A Diretoria foi avisada.");
		};
		return;
	}
	if (e.target.closest("[data-pj-ajustes]")) {
		const d = openDialog({
			title: "Pedir ajustes",
			desc: "O projeto volta para a coordenadora, Beatriz Lima.",
			body: `<div class="field"><label class="lbl" for="ajTx">O que precisa mudar? <span class="req">*</span></label><textarea class="ta" id="ajTx" rows="5" placeholder="Ex.: combine com as outras seções o sábado do plantio"></textarea><span class="mut" style="font-size:13px">Seja específico: cada pedido vira um item que a coordenação marca como resolvido.</span></div>`,
			foot: `<button class="btn out" data-x>Voltar</button><span class="sp"></span><button class="btn" data-ok>${ic(
				"send",
				"sm"
			)}Enviar pedido</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			const t = $("#ajTx", d);
			if (!t.value.trim()) {
				t.focus();
				t.style.borderColor = "var(--red)";
				toast("Escreva o que precisa mudar.", "circle-alert");
				return;
			}
			closeDialog(d);
			pjVai("ajustes-aprov", "Pedido enviado para Beatriz Lima.", "send");
		};
		return;
	}
	if (e.target.closest("[data-pj-iniciar]")) {
		const d = openDialog({
			title: "Iniciar a execução?",
			body: `<p style="font-size:15px">O quadro de tarefas e a agenda de reuniões ficam disponíveis para as 7 pessoas do projeto. O termo de abertura não pode mais ser editado.</p>`,
			foot: `<button class="btn out" data-x>Agora não</button><span class="sp"></span><button class="btn" data-ok>${ic(
				"play",
				"sm"
			)}Iniciar execução</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			PJC.c = "execucao";
			PJC.aba = "tarefas";
			const s = $("#dPj");
			if (s) s.value = "execucao";
			pjRepinta();
			toast("Execução iniciada. Bom trabalho!", "play");
		};
		return;
	}
	if (e.target.closest("[data-pj-encerrar]")) {
		const d = openDialog({
			title: "Encerrar o projeto",
			desc: "Primeiro a equipe avalia; depois você conclui.",
			body: `<p style="font-size:15px;margin-bottom:12px">Vamos enviar o convite de avaliação, por e-mail e WhatsApp, para as 5 pessoas marcadas como “Avalia”:</p><ul class="pj-mini">${PJ_PESSOAS.filter(
				(p) => p[2].includes("Avalia")
			)
				.map(
					(p) =>
						`<li><span class="lc" aria-hidden="true">${ini(p[0])}</span>${p[0]}</li>`
				)
				.join("")}</ul>`,
			foot: `<button class="btn out" data-x>Voltar</button><span class="sp"></span><button class="btn" data-ok>${ic(
				"send",
				"sm"
			)}Enviar convites</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			pjVai("encerramento", "Convites enviados para 5 pessoas.", "send");
		};
		return;
	}
	if (e.target.closest("[data-pj-concluir]")) {
		const d = openDialog({
			title: "Concluir sem terminar a avaliação?",
			body: `<p style="font-size:15px">Ainda faltam <b>2 avaliações individuais</b> e a <b>avaliação geral</b>. Você pode concluir agora e completar a avaliação geral depois, mas quem não respondeu não recebe mais lembretes.</p>`,
			foot: `<button class="btn out" data-pj-aba="avaliacao" data-x>Completar a avaliação</button><span class="sp"></span><button class="btn" data-ok>Concluir mesmo assim</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			pjVai("concluido", "Projeto concluído.", "circle-check");
		};
		return;
	}
	if (e.target.closest("[data-pj-menu]")) {
		const b = e.target.closest("[data-pj-menu]");
		const c = pjCen();
		const podeCancelar =
			["Em aprovação", "Aprovado", "Em execução"].includes(c.st) && c.papel === "coord";
		pjMenu(
			b,
			`<button data-off="Copiar link do projeto">${ic("link", "sm")}Copiar link</button>${
				c.fase === 0
					? `<a href="#projeto-novo" style="display:contents"><button>${ic(
							"pencil",
							"sm"
					  )}Editar termo de abertura</button></a>`
					: ""
			}${
				podeCancelar
					? `<hr><button class="perigo" data-pj-cancelar>${ic(
							"octagon-x",
							"sm"
					  )}Cancelar projeto</button>`
					: ""
			}`
		);
		return;
	}
	if (e.target.closest("[data-pj-cancelar]")) {
		pjMenuFecha();
		const d = openDialog({
			title: "Cancelar o projeto?",
			body: `<p style="font-size:15px">O projeto sai do quadro e fica guardado só para consulta. Tarefas e reuniões param, e não dá para desfazer pelo portal.</p>`,
			foot: `<button class="btn out" data-x>Manter projeto</button><span class="sp"></span><button class="btn danger" data-ok>${ic(
				"octagon-x",
				"sm"
			)}Cancelar projeto</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			pjVai("cancelado", "Projeto cancelado.", "octagon-x");
		};
		return;
	}
	const pm = e.target.closest("[data-pj-pmenu]");
	if (pm) {
		const p = PJ_PESSOAS[+pm.dataset.pjPmenu];
		const fixo = p[2].includes("Aprova") || p[2].includes("Coordena");
		pjMenu(
			pm,
			`<button data-pj-editp="${pm.dataset.pjPmenu}">${ic(
				"pencil",
				"sm"
			)}Editar função</button><label class="sw" style="padding:8px 10px;width:100%;justify-content:space-between">Participa da avaliação<input type="checkbox" ${
				p[2].includes("Avalia") ? "checked" : ""
			}></label><hr>${
				fixo
					? `<button disabled style="opacity:.55;cursor:not-allowed" title="Quem aprova ou coordena não sai da equipe">${ic(
							"trash-2",
							"sm"
					  )}Remover do projeto</button>`
					: `<button class="perigo" data-pj-rmp>${ic(
							"trash-2",
							"sm"
					  )}Remover do projeto</button>`
			}`
		);
		return;
	}
	if (e.target.closest("[data-pj-rmp]")) {
		pjMenuFecha();
		toast("Pessoa removida do projeto.", "trash-2");
		return;
	}
	const ep = e.target.closest("[data-pj-editp]");
	if (ep || e.target.closest("[data-pj-addp]")) {
		pjMenuFecha();
		const p = ep ? PJ_PESSOAS[+ep.dataset.pjEditp] : null;
		const d = openDialog({
			title: p ? `Editar ${p[0]}` : "Adicionar pessoa",
			body: `<div class="fgrid">${
				p
					? ""
					: `<div class="field c12"><span class="lbl">Pessoa <span class="req">*</span></span>${sel(
							{
								id: "pjPes",
								ph: "Buscar associado ou responsável",
								items: ADULTOS,
								search: true,
							}
					  )}</div>`
			}<div class="field c12"><label class="lbl" for="pjFn">Função no projeto</label><input class="in" id="pjFn" value="${
				p ? esc(p[1]) : ""
			}" placeholder="Ex.: Logística"></div><label class="sw c12"><input type="checkbox" checked>Participa da avaliação no encerramento</label></div>`,
			foot: `<button class="btn out" data-x>Cancelar</button><span class="sp"></span><button class="btn" data-ok>${
				p ? "Salvar" : "Adicionar"
			}</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			toast(p ? "Função atualizada." : "Pessoa adicionada ao projeto.");
		};
		return;
	}
	if (e.target.closest("[data-pj-reun]")) {
		const d = openDialog({
			title: "Marcar reunião",
			body: `<div class="fgrid"><div class="field c12"><label class="lbl" for="rT">Assunto <span class="req">*</span></label><input class="in" id="rT" placeholder="Ex.: Planejamento do plantio"></div><div class="field c6"><span class="lbl">Data <span class="req">*</span></span>${dp(
				{ id: "rD" }
			)}</div><div class="field c6"><label class="lbl" for="rH">Horário</label><input class="in" id="rH" placeholder="10:00"></div><div class="field c12"><label class="lbl" for="rP">Pauta</label><textarea class="ta" id="rP"></textarea></div></div>`,
			foot: `<button class="btn out" data-x>Cancelar</button><span class="sp"></span><button class="btn" data-ok>Marcar reunião</button>`,
		});
		$("[data-ok]", d).onclick = () => {
			closeDialog(d);
			toast("Reunião marcada. A equipe vê na agenda do projeto.", "calendar-days");
		};
		return;
	}
	const ob = e.target.closest("[data-pj-obj]");
	if (ob) {
		const [i, v] = ob.dataset.pjObj.split(":");
		PJC.obj[i] = v;
		$$(`[data-pj-obj^="${i}:"]`).forEach((b) => b.setAttribute("aria-pressed", b === ob));
		return;
	}
	if (e.target.closest("[data-pj-salvaav]")) return toast("Avaliação geral salva.");
	if (e.target.closest("[data-pj-reenv]"))
		return toast("Convite reenviado por e-mail e WhatsApp.", "send");
	if (e.target.closest("[data-pj-copia]")) return toast("E-mail copiado.", "copy");
	if (e.target.closest("[data-pj-pdf]")) return toast("Gerando o PDF do projeto…", "file-down");
	const av = e.target.closest("[data-av]");
	if (av) {
		const [k, v] = av.dataset.av.split(":");
		PJA[k] = +v;
		$$(`[data-av^="${k}:"]`).forEach((b) => {
			b.setAttribute("aria-pressed", b === av);
			b.setAttribute("aria-checked", b === av);
		});
		return;
	}
	if (e.target.closest("[data-av-envia]")) {
		if (PJA.r === null || PJA.s === null) {
			toast("Dê uma nota para o resultado e para a equipe.", "circle-alert");
			return;
		}
		PJA.ok = true;
		pjRepinta();
		(document.body.classList.contains("phone")
			? $("#scroller")
			: document.scrollingElement
		).scrollTo({ top: 0 });
		return;
	}
	if (!e.target.closest(".pj-menu")) pjMenuFecha();
});
document.addEventListener("keydown", (e) => {
	const t = e.target.closest(".pj-tabs [role=tab]");
	if (t && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
		const ts = $$(".pj-tabs [role=tab]");
		const n = ts[(ts.indexOf(t) + (e.key === "ArrowRight" ? 1 : -1) + ts.length) % ts.length];
		n.click();
	}
	const li = e.target.closest("[data-cen]");
	if (li && e.key === "Enter" && li.tagName !== "A") li.click();
	if (e.key === "Escape") pjMenuFecha();
});
let pjMenuEl = null;
function pjMenu(anchor, html) {
	pjMenuFecha();
	const m = document.createElement("div");
	m.className = "pj-menu";
	m.setAttribute("role", "menu");
	m.setAttribute("popover", "manual");
	m.innerHTML = html;
	document.body.appendChild(m);
	try {
		m.showPopover();
	} catch (er) {}
	const r = anchor.getBoundingClientRect();
	m.style.top = r.bottom + 6 + "px";
	m.style.left = Math.max(8, r.right - m.offsetWidth) + "px";
	pjMenuEl = m;
	const f = $("button:not([disabled])", m);
	f && f.focus();
}
function pjMenuFecha() {
	if (pjMenuEl) {
		pjMenuEl.remove();
		pjMenuEl = null;
	}
}

/* ---------- controles da demonstração ---------- */
{
	const s = $("#dPj");
	s &&
		(s.onchange = (e) => {
			PJC.c = e.target.value;
			PJC.aba = "";
			PJC.ajOk = {};
			if (curRoute === "projeto") pjRepinta();
		});
	const p = $("#dPjPerfil");
	p &&
		(p.onchange = (e) => {
			PJH.perfil = e.target.value;
			PJH.escopo = e.target.value === "viz" ? "todos" : "meus";
			if (curRoute === "projetos") pjRepinta();
		});
	const r = (location.hash || "").slice(1);
	if (["projetos", "projeto", "avaliacao-individual"].includes(r)) go();
}
