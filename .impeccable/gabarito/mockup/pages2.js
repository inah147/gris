/* ================= TAREFAS ================= */
const TST = ["Não iniciado", "Em andamento", "Atrasado", "Validar", "Concluído", "Cancelado"];
const TDOT = {
	"Não iniciado": "var(--mut)",
	"Em andamento": "var(--pri)",
	Atrasado: "var(--red)",
	Validar: "var(--amber)",
	Concluído: "var(--green)",
	Cancelado: "var(--mut)",
};
let TID = 20;
const TASKS = [
	{
		id: 1,
		t: "Cotar seguro do acampamento de fim de ano",
		b: "Diretoria",
		st: "Não iniciado",
		p: "2026-12-15",
		c: 0,
	},
	{
		id: 2,
		t: "Atualizar dados do grupo no CNPJ",
		b: "Diretoria",
		st: "Não iniciado",
		p: "2026-12-20",
		c: 1,
	},
	{
		id: 3,
		t: "Levantar lista de contribuições em atraso",
		b: "Financeiro",
		st: "Não iniciado",
		p: "2026-12-10",
		c: 0,
	},
	{
		id: 4,
		t: "Conferir notas da festa",
		b: "Festa de fim de ano",
		proj: 1,
		st: "Em andamento",
		p: "2026-12-05",
		c: 3,
	},
	{
		id: 5,
		t: "Organizar a pauta da assembleia ordinária",
		b: "Diretoria",
		st: "Em andamento",
		p: "2026-12-12",
		c: 5,
	},
	{
		id: 6,
		t: "Prestação de contas de novembro",
		b: "Financeiro",
		st: "Atrasado",
		p: "2026-11-30",
		c: 2,
	},
	{ id: 7, t: "Aprovar orçamento do telhado", b: "Sede", st: "Validar", p: "2026-12-04", c: 4 },
	{ id: 8, t: "Renovar alvará da sede", b: "Sede", st: "Concluído", p: "2026-11-25", c: 1 },
	{
		id: 9,
		t: "Publicar edital da assembleia",
		b: "Diretoria",
		st: "Concluído",
		p: "2026-11-28",
		c: 0,
	},
	{ id: 10, t: "Comprar barracas novas", b: "Sede", st: "Cancelado", p: "2026-11-15", c: 2 },
];
const TB = { hide: false };
const dleft = (s) => Math.round((new Date(s + "T12:00") - TODAY) / 864e5);
function tcard(t) {
	const d = dleft(t.p),
		late = d < 0 && !["Concluído", "Cancelado"].includes(t.st);
	return `<button class="kcard" draggable="true" data-tid="${
		t.id
	}"><span class="tops"><span class="badge ${t.proj ? "violet" : ""}">${
		t.proj ? ic("folder-kanban", "xs") : ""
	}${esc(t.b)}</span></span><span class="t">${esc(t.t)}</span>
<span class="meta"><span class="${late ? "late" : ""}">${ic("calendar-days", "xs")}${br(t.p).slice(
		0,
		5
	)}${
		late
			? ` · ${-d} ${-d === 1 ? "dia" : "dias"} de atraso`
			: d >= 0 && d <= 3 && !["Concluído", "Cancelado"].includes(t.st)
			? ` · ${d === 0 ? "hoje" : d === 1 ? "amanhã" : "em " + d + " dias"}`
			: ""
	}</span><span>${t.c ? `${ic("message-square", "xs")}${t.c}` : ""}</span></span></button>`;
}
function board() {
	return `<div class="kb" id="kb">${TST.filter(
		(s) => !(TB.hide && ["Concluído", "Cancelado"].includes(s))
	)
		.map((s) => {
			const ts = TASKS.filter((t) => t.st === s);
			return `<section class="kcol" data-st="${s}" aria-label="${s}"><header><h3><span class="dot" style="--c:${
				TDOT[s]
			}"></span>${s}</h3><span class="cnt">${ts.length}</span></header>${
				ts.map(tcard).join("") || '<p class="kempty">Arraste uma tarefa para cá.</p>'
			}</section>`;
		})
		.join("")}</div>`;
}
function dnd(root, attr, onDrop) {
	let drag = null;
	root.addEventListener("dragstart", (e) => {
		const c = e.target.closest(`[${attr}]`);
		if (!c) return;
		drag = c;
		c.classList.add("drag");
		e.dataTransfer.effectAllowed = "move";
		e.dataTransfer.setData("text/plain", c.getAttribute(attr));
	});
	root.addEventListener("dragend", () => {
		drag && drag.classList.remove("drag");
		$$(".kcol.over", root).forEach((c) => c.classList.remove("over"));
		drag = null;
	});
	root.addEventListener("dragover", (e) => {
		const col = e.target.closest(".kcol");
		if (!col || !drag) return;
		e.preventDefault();
		$$(".kcol.over", root).forEach((c) => c !== col && c.classList.remove("over"));
		col.classList.add("over");
	});
	root.addEventListener("drop", (e) => {
		const col = e.target.closest(".kcol");
		if (!col || !drag) return;
		e.preventDefault();
		onDrop(drag.getAttribute(attr), col.dataset.st);
	});
}
ROUTES.tarefas = {
	crumbs: ["Tarefas"],
	html() {
		return `<header class="ph"><div><h1>Minhas tarefas</h1><p>Acompanhe e gerencie as tarefas atribuídas a você em todos os quadros.</p></div><div class="acts"><label class="sw"><input type="checkbox" id="hideDone" ${
			TB.hide ? "checked" : ""
		}>Ocultar concluídas</label><button class="btn sm" id="newTask">${ic(
			"plus",
			"sm"
		)}Nova tarefa</button></div></header>
<div id="kbw">${board()}</div>`;
	},
	mount() {
		const re = () => {
			$("#kbw").innerHTML = board();
		};
		$("#hideDone").onchange = (e) => {
			TB.hide = e.target.checked;
			re();
		};
		dnd($("#kbw"), "data-tid", (id, st) => {
			const t = TASKS.find((x) => x.id == id);
			if (t.st !== st) {
				t.st = st;
				re();
				toast(`Status alterado para “${st}”.`);
			}
		});
		$("#kbw").addEventListener("click", (e) => {
			const c = e.target.closest("[data-tid]");
			if (c)
				taskDialog(
					TASKS.find((x) => x.id == c.dataset.tid),
					re
				);
		});
		$("#newTask").onclick = () => taskDialog(null, re);
	},
};
const CMTS = {
	4: [
		["Ana Ribeiro", "há 2 dias", "Subi as notas do bar na pasta da festa."],
		["Roberto Lima", "ontem", "Faltam as do som e da decoração."],
		["Marina Duarte", "há 3 h", "A do som está comigo, envio amanhã."],
	],
	5: [["Carla Mendes", "há 4 dias", "Incluir a prestação de contas do 2º semestre."]],
	7: [["Paulo Teixeira", "ontem", "Segundo orçamento chegou: R$ 8.400,00 com calhas."]],
};
function taskDialog(t, re) {
	const novo = !t;
	t = t || { id: ++TID, t: "", b: "Tarefa pessoal", st: "Não iniciado", p: "", c: 0 };
	const cm = CMTS[t.id] || [];
	const d = openDialog({
		size: "lg",
		title: novo ? "Nova tarefa" : "Detalhes da tarefa",
		desc: "",
		body: `
<p class="mut" style="font-size:14px;display:flex;gap:8px;align-items:center;margin-top:-6px;margin-bottom:6px"><span class="badge ${
			t.proj ? "violet" : ""
		}">${esc(t.b)}</span>${
			novo ? "Preencha os detalhes da tarefa." : "Criada por Roberto Lima em 18/11/2026"
		}</p>
<div class="tgrid"><div><label class="sr" for="tTitle">Título</label><textarea class="ttitle" id="tTitle" rows="2" placeholder="Ex.: Organizar reunião com a equipe">${esc(
			t.t
		)}</textarea>
<div class="tmeta"><div class="field"><label class="lbl" for="tResp">Responsável</label><input class="in" id="tResp" value="Roberto Lima" readonly></div>
<div class="field"><span class="lbl" id="tSt-l">Status</span>${sel({
			id: "tSt",
			items: TST.map((s) => ({ v: s, l: s })),
			value: t.st,
		})}</div>
<div class="field"><span class="lbl" id="tP-l">Prazo</span>${dp({
			id: "tP",
			value: t.p,
		})}</div></div>
<div class="field"><label class="lbl" for="tObs">Descrição e observações</label><div><div class="mdbar" role="toolbar" aria-label="Formatação"><button type="button" aria-label="Negrito"><b>B</b></button><button type="button" aria-label="Itálico"><i>I</i></button><button type="button" aria-label="Lista">${ic(
			"list",
			"sm"
		)}</button><button type="button" aria-label="Link">${ic(
			"link",
			"sm"
		)}</button></div><textarea class="ta" id="tObs" placeholder="Adicione detalhes sobre a tarefa.">${
			novo
				? ""
				: "Juntar notas fiscais e comprovantes, conferir com o extrato e lançar no Gris antes da reunião da diretoria."
		}</textarea></div></div></div>
<aside class="comments"><div><h3>Comentários</h3><p class="mut" style="font-size:13px">${
			novo
				? "Salve a tarefa para comentar."
				: cm.length + " " + (cm.length === 1 ? "comentário" : "comentários")
		}</p></div>
<div class="cmlist" id="cml">${
			cm
				.map(
					(c) =>
						`<div class="cm"><span class="av sm">${ini(c[0])}</span><div><b>${
							c[0]
						}</b><time>${c[1]}</time><p>${esc(c[2])}</p></div></div>`
				)
				.join("") || '<p class="mut" style="font-size:14px">Nenhum comentário ainda.</p>'
		}</div>
<div class="field" style="margin-top:auto"><label class="lbl" for="tCm">Novo comentário</label><textarea class="ta" id="tCm" rows="3" style="min-height:76px" placeholder="Escreva seu comentário" ${
			novo ? "disabled" : ""
		}></textarea></div><button class="btn out sm" id="tCmB" style="align-self:flex-start" ${
			novo ? "disabled" : ""
		}>Comentar</button></aside></div>`,
		foot: `${
			novo
				? ""
				: `<button class="btn ghost sp" id="tDel">${ic("trash-2", "sm")}Excluir</button>`
		}<button class="btn ghost" data-x>Cancelar</button><button class="btn" id="tSave">Salvar tarefa</button>`,
	});
	const ta = $("#tTitle", d);
	if (novo) setTimeout(() => ta.focus(), 40);
	$("#tCmB", d).onclick = () => {
		const v = $("#tCm", d).value.trim();
		if (!v) return;
		const l = $("#cml", d);
		if (!cm.length) l.innerHTML = "";
		l.insertAdjacentHTML(
			"beforeend",
			`<div class="cm"><span class="av sm">RL</span><div><b>Roberto Lima</b><time>agora</time><p>${esc(
				v
			)}</p></div></div>`
		);
		$("#tCm", d).value = "";
		l.scrollTop = l.scrollHeight;
		t.c++;
		(CMTS[t.id] = CMTS[t.id] || cm).push(["Roberto Lima", "agora", v]);
	};
	$("#tSave", d).onclick = () => {
		const v = ta.value.trim();
		if (!v) {
			ta.focus();
			toast("Dê um título para a tarefa.", "info");
			return;
		}
		t.t = v;
		t.st = $("#tSt", d).dataset.value;
		t.p = $("#tP", d).dataset.value || iso(TODAY);
		if (novo) TASKS.push(t);
		closeDialog(d);
		re();
		toast(novo ? "Tarefa criada." : "Tarefa salva.");
	};
	const del = $("#tDel", d);
	if (del)
		del.onclick = () => {
			const i = TASKS.indexOf(t);
			TASKS.splice(i, 1);
			closeDialog(d);
			re();
			toast("Tarefa excluída.", "trash-2");
		};
}

/* ================= PROJETO ================= */
const ODS = [
	"Erradicação da pobreza",
	"Fome zero e agricultura sustentável",
	"Saúde e bem-estar",
	"Educação de qualidade",
	"Igualdade de gênero",
	"Água potável e saneamento",
	"Energia limpa e acessível",
	"Trabalho decente e crescimento econômico",
	"Indústria, inovação e infraestrutura",
	"Redução das desigualdades",
	"Cidades e comunidades sustentáveis",
	"Consumo e produção responsáveis",
	"Ação contra a mudança global do clima",
	"Vida na água",
	"Vida terrestre",
	"Paz, justiça e instituições eficazes",
	"Parcerias e meios de implementação",
];
const ODSC = [
	"#E5243B",
	"#DDA63A",
	"#4C9F38",
	"#C5192D",
	"#FF3A21",
	"#26BDE2",
	"#FCC30B",
	"#A21942",
	"#FD6925",
	"#DD1367",
	"#FD9D24",
	"#BF8B2E",
	"#3F7E44",
	"#0A97D9",
	"#56C02B",
	"#00689D",
	"#19486A",
];
const ADULTOS = [
	{ v: "marina", l: "Marina Duarte", sub: "Escotista · Alcateia Mowgli" },
	{ v: "roberto", l: "Roberto Lima", sub: "Diretor administrativo-financeiro" },
	{ v: "ana", l: "Ana Ribeiro", sub: "Diretora presidente" },
	{ v: "paulo", l: "Paulo Teixeira", sub: "Escotista · Tropa Guaicurus" },
	{ v: "carla", l: "Carla Mendes", sub: "Responsável" },
	{ v: "joao", l: "João Pedro Moraes", sub: "Escotista · Clã Itaúna" },
];
const PJ = {
	aprov: [["Ana Ribeiro", "ana.ribeiro@exemplo.org", "(11) 98877-1020", "Associado"]],
	equipe: [
		["Paulo Teixeira", "paulo.t@exemplo.org", "(11) 97654-3321", "Logística"],
		["Lívia Martins", "livia.m@exemplo.org", "(11) 99812-4410", "Comunicação"],
	],
	obj: [
		[
			"Construir 6 canteiros elevados na área dos fundos da sede",
			"6 canteiros prontos e plantados até abril",
		],
		[
			"Envolver as seções na manutenção semanal",
			"Escala com as 4 seções cumprida por 8 semanas",
		],
	],
	esp: ["Jardinagem", "Ecologia", "Culinária"],
	ods: [2, 3, 11, 14],
	crono: [
		["2027-02-06", "2027-02-28", "Limpeza e preparo do terreno"],
		["2027-03-01", "2027-03-31", "Construção dos canteiros"],
		["2027-04-03", "2027-04-24", "Plantio com as seções"],
		["2027-04-25", "2027-07-31", "Manutenção e colheita"],
	],
	rec: [
		"Madeira de reflorestamento para 6 canteiros",
		"Terra adubada (2 m³)",
		"Mudas e sementes",
		"Ferramentas de jardinagem",
	],
	risco: [
		["Chuva forte atrasar a obra", "Reservar dois sábados extras em março"],
		["Baixa adesão das seções", "Escala definida com os chefes de seção antes do início"],
	],
};
const rmBtn = (k, i) =>
	`<button type="button" class="iconbtn sm" data-rm="${k}:${i}" aria-label="Remover">${ic(
		"trash-2",
		"sm"
	)}</button>`;
function pjTables(k) {
	const r = PJ[k];
	if (k === "aprov")
		return `<table class="edtable tbl"><thead><tr><th>Nome</th><th>E-mail</th><th>Telefone</th><th class="r">Origem</th><th class="sr">Ações</th></tr></thead><tbody>${r
			.map(
				(x, i) =>
					`<tr><td><span class="lead"><span class="lc" aria-hidden="true">${ini(
						x[0]
					)}</span><span class="ln">${esc(
						x[0]
					)}</span></span></td><td data-l="E-mail" class="mutc">${esc(
						x[1]
					)}</td><td class="num nw mutc" data-l="Telefone">${esc(
						x[2]
					)}</td><td data-l="Origem" class="r"><span class="tchip">${ic("users", "xs")}${
						x[3]
					}</span></td><td class="n">${rmBtn(k, i)}</td></tr>`
			)
			.join("")}</tbody></table>`;
	if (k === "equipe")
		return `<table class="edtable tbl"><thead><tr><th>Nome</th><th>E-mail</th><th>Telefone</th><th>Função</th><th class="sr">Ações</th></tr></thead><tbody>${r
			.map(
				(x, i) =>
					`<tr><td><span class="lead"><span class="lc" aria-hidden="true">${ini(
						x[0]
					)}</span><span class="ln">${esc(
						x[0]
					)}</span></span></td><td data-l="E-mail" class="mutc">${esc(
						x[1]
					)}</td><td class="num nw mutc" data-l="Telefone">${esc(
						x[2]
					)}</td><td data-l="Função">${esc(x[3])}</td><td class="n">${rmBtn(
						k,
						i
					)}</td></tr>`
			)
			.join("")}</tbody></table>`;
	const cols = {
		obj: ["Objetivo", "Métrica de sucesso"],
		crono: ["Data inicial", "Data final", "Tarefa"],
		rec: ["Recurso"],
		risco: ["Risco", "Mitigação"],
	}[k];
	return `<table class="edtable"><thead><tr>${cols
		.map((c) => `<th>${c}</th>`)
		.join("")}<th class="sr">Ações</th></tr></thead><tbody>${r
		.map(
			(x, i) =>
				`<tr>${(Array.isArray(x) ? x : [x])
					.map((v, j) =>
						k === "crono" && j < 2
							? `<td style="width:170px" data-l="${cols[j]}">${dp({
									id: `cr${i}${j}`,
									value: v,
							  })}</td>`
							: `<td data-l="${cols[j]}"><input class="in" value="${esc(
									v
							  )}" data-ed="${k}:${i}:${j}" aria-label="${cols[j]}"></td>`
					)
					.join("")}<td class="n" style="width:48px">${rmBtn(k, i)}</td></tr>`
		)
		.join(
			""
		)}</tbody></table><button type="button" class="btn ghost sm" data-add="${k}" style="margin-top:8px">${ic(
		"plus",
		"sm"
	)}Adicionar ${
		{ obj: "objetivo", crono: "etapa", rec: "recurso", risco: "risco" }[k]
	}</button>`;
}
function gantt() {
	const r = PJ.crono.filter((x) => x[0] && x[1]);
	if (!r.length) return "";
	const ds = r.flatMap((x) => [new Date(x[0] + "T12:00"), new Date(x[1] + "T12:00")]);
	const a = new Date(Math.min(...ds)),
		b = new Date(Math.max(...ds));
	const s = new Date(a.getFullYear(), a.getMonth(), 1);
	const n = (b.getFullYear() - s.getFullYear()) * 12 + b.getMonth() - s.getMonth() + 1;
	const span = new Date(s.getFullYear(), s.getMonth() + n, 1) - s;
	const col = (x) => (new Date(x + "T12:00") - s) / span;
	return `<div class="gantt"><h3>Visualização do cronograma</h3><div class="gg" style="--m:${n}"><span></span>${Array.from(
		{ length: n },
		(_, i) => {
			const d = new Date(s.getFullYear(), s.getMonth() + i, 1);
			return `<span class="mh">${MES3[d.getMonth()]}/${String(d.getFullYear()).slice(
				2
			)}</span>`;
		}
	).join("")}
${r
	.map((x, i) => {
		const l = col(x[0]),
			w = Math.max(col(x[1]) - l, 0.02);
		return `<span class="tk" title="${esc(x[2])}">${esc(
			x[2] || "Sem nome"
		)}</span><span style="grid-column:2/-1;position:relative;height:34px"><i class="bar" style="position:absolute;top:0;left:${(
			l * 100
		).toFixed(2)}%;width:${(w * 100).toFixed(2)}%;background:var(--pri)"></i></span>`;
	})
	.join("")}</div></div>`;
}
const SECS = [
	["dados", "Dados gerais", 1],
	["aprov", "Aprovadores", 1],
	["det", "Detalhamento", 1],
	["equipe", "Equipe de interesse", 1],
	["obj", "Objetivos", 1],
	["imp", "Impacto", 0],
	["crono", "Cronograma", 1],
	["rec", "Recursos", 1],
	["risco", "Riscos", 1],
	["obs", "Observações", 0],
	["ia", "Revisão por IA", 0],
];
const sh = (id, t, req, sub, help) =>
	`<div class="cardhead" style="margin-bottom:${sub ? 2 : 14}px"><h2>${t}${
		req ? '<span class="req" aria-hidden="true">*</span>' : ""
	}${
		help
			? `<button type="button" class="qhelp" data-tip="${esc(
					help
			  )}" aria-label="Ajuda sobre ${t.toLowerCase()}">${ic(
					"circle-question-mark",
					"sm"
			  )}</button>`
			: ""
	}</h2></div>${sub ? `<p class="sub">${sub}</p>` : ""}`;
ROUTES["projeto-novo"] = {
	crumbs: ["Projetos", "Cadastrar novo"],
	html() {
		const tipo = sel({
			id: "apTipo",
			items: [
				{ v: "a", l: "Associado" },
				{ v: "r", l: "Responsável" },
				{ v: "o", l: "Outro" },
			],
			value: "a",
		});
		return `<header class="ph"><div><h1>Cadastrar novo projeto</h1><p>Preencha os dados gerais, equipe, objetivos, cronograma e riscos do projeto.</p></div><div class="acts"><span class="badge outl">${ic(
			"file-text",
			"xs"
		)}Rascunho</span></div></header>
<div class="formwrap"><div class="fsecs">
<section class="card pad fsec" id="s-dados">${sh("dados", "Dados gerais")}<div class="fgrid">
<div class="field c12"><label class="lbl" for="pTit">Título do projeto <span class="req">*</span></label><input class="in" id="pTit" value="Horta comunitária na sede" placeholder="Digite o título do projeto"></div>
<div class="field c6"><span class="lbl" id="pCoord-l">Coordenador <span class="req">*</span></span>${sel(
			{
				id: "pCoord",
				items: ADULTOS,
				value: "marina",
				search: true,
				searchPh: "Buscar coordenador…",
			}
		)}</div>
<div class="field c3"><span class="lbl" id="pIni-l">Data de início</span>${dp({
			id: "pIni",
			value: "2027-02-06",
		})}</div>
<div class="field c3"><span class="lbl" id="pFim-l">Data de término</span>${dp({
			id: "pFim",
			value: "2027-07-31",
		})}</div>
<div class="field c6"><span class="lbl" id="pPT-l">Tipo do padrinho ou orientador <span class="req">*</span></span>${sel(
			{
				id: "pPT",
				items: [
					{ v: "a", l: "Associado" },
					{ v: "r", l: "Responsável" },
					{ v: "o", l: "Outro" },
				],
				value: "a",
			}
		)}</div>
<div class="field c6"><span class="lbl" id="pPad-l">Padrinho associado <span class="req">*</span></span>${sel(
			{
				id: "pPad",
				items: ADULTOS,
				value: "paulo",
				search: true,
				searchPh: "Buscar associado…",
			}
		)}</div></div></section>
<section class="card pad fsec" id="s-aprov">${sh(
			"aprov",
			"Aprovadores",
			1,
			"Quem precisa aprovar o projeto antes de ele começar."
		)}
<div class="addrow"><div class="field"><span class="lbl" id="apTipo-l">Tipo</span>${tipo}</div><div class="field"><span class="lbl" id="apP-l">Associado</span>${sel(
			{ id: "apP", items: ADULTOS, search: true, searchPh: "Buscar associado…" }
		)}</div><button type="button" class="btn out" data-addp="aprov">${ic(
			"plus",
			"sm"
		)}Adicionar aprovador</button></div><div class="tablewrap" id="t-aprov">${pjTables(
			"aprov"
		)}</div></section>
<section class="card pad fsec" id="s-det">${sh("det", "Detalhamento")}<div class="fgrid">
<div class="field c12"><label class="lbl" for="pDesc">Descrição e justificativa <span class="req">*</span><button type="button" class="qhelp" data-tip="Conte o que é o projeto, para quem ele é e por que ele importa agora." aria-label="Ajuda sobre descrição e justificativa">${ic(
			"circle-question-mark",
			"sm"
		)}</button></label><textarea class="ta" id="pDesc" rows="4">A área dos fundos da sede está sem uso desde a reforma. A horta transforma o espaço num lugar de aprendizado contínuo para as seções e abastece a cozinha dos acampamentos com parte dos temperos e verduras.</textarea></div>
<div class="field c12"><label class="lbl" for="pEsc">Como o projeto se alinha com o escotismo? <span class="req">*</span><button type="button" class="qhelp" data-tip="Relacione com o método escoteiro: aprender fazendo, vida em equipe, contato com a natureza." aria-label="Ajuda sobre alinhamento com o escotismo">${ic(
			"circle-question-mark",
			"sm"
		)}</button></label><textarea class="ta" id="pEsc" rows="3">Aprender fazendo, cuidado com a natureza e trabalho em equipe entre as seções, com cada patrulha responsável por um canteiro.</textarea></div></div></section>
<section class="card pad fsec" id="s-equipe">${sh(
			"equipe",
			"Equipe de interesse",
			1,
			"",
			"Pessoas que vão ajudar a tocar o projeto, com o papel de cada uma."
		)}
<div class="addrow r4"><div class="field"><span class="lbl" id="eqT-l">Tipo</span>${sel({
			id: "eqT",
			items: [
				{ v: "a", l: "Associado" },
				{ v: "r", l: "Responsável" },
			],
			value: "a",
		})}</div><div class="field"><span class="lbl" id="eqP-l">Associado</span>${sel({
			id: "eqP",
			items: ADULTOS,
			search: true,
			searchPh: "Buscar associado…",
		})}</div><div class="field"><label class="lbl" for="eqF">Função</label><input class="in" id="eqF" placeholder="Ex.: Logística"></div><button type="button" class="btn out" data-addp="equipe">${ic(
			"plus",
			"sm"
		)}Adicionar</button></div><div class="tablewrap" id="t-equipe">${pjTables(
			"equipe"
		)}</div></section>
<section class="card pad fsec" id="s-obj">${sh(
			"obj",
			"Objetivos",
			1,
			"",
			"Cada objetivo precisa de uma métrica que diga se ele foi cumprido."
		)}<div class="tablewrap" id="t-obj">${pjTables("obj")}</div></section>
<section class="card pad fsec" id="s-imp">${sh("imp", "Impacto")}<div class="fgrid">
<div class="field c12"><label class="lbl" for="pComp">Competências e blocos de aprendizagem<button type="button" class="qhelp" data-tip="Quais competências do programa educativo o projeto desenvolve." aria-label="Ajuda sobre competências">${ic(
			"circle-question-mark",
			"sm"
		)}</button></label><textarea class="ta" id="pComp" rows="2" placeholder="Descreva as competências e blocos"></textarea></div>
<div class="field c12"><label class="lbl" for="pEsp">Especialidades</label><div style="display:flex;gap:8px"><input class="in" id="pEsp" placeholder="Digite a especialidade e tecle Enter"><button type="button" class="btn out" id="addEsp">Adicionar</button></div><div class="tags" id="espTags"></div></div>
<div class="field c12"><span class="lbl">Objetivos de Desenvolvimento Sustentável (ODS)</span><div class="ods" id="ods">${ODS.map(
			(o, i) =>
				`<label><input type="checkbox" value="${i + 1}" ${
					PJ.ods.includes(i + 1) ? "checked" : ""
				}><b style="background:${ODSC[i]}">${i + 1}</b>${o}</label>`
		).join("")}</div></div></div></section>
<section class="card pad fsec" id="s-crono">${sh(
			"crono",
			"Cronograma",
			1,
			"",
			"Etapas com início e fim. O gráfico abaixo se atualiza com as datas."
		)}<div class="tablewrap" id="t-crono">${pjTables(
			"crono"
		)}</div><div id="gantt">${gantt()}</div></section>
<section class="card pad fsec" id="s-rec">${sh(
			"rec",
			"Recursos",
			1,
			"",
			"Materiais, serviços e dinheiro de que o projeto precisa."
		)}<div class="tablewrap" id="t-rec">${pjTables("rec")}</div></section>
<section class="card pad fsec" id="s-risco">${sh(
			"risco",
			"Riscos",
			1,
			"",
			"O que pode dar errado e o que a equipe fará se acontecer."
		)}<div class="tablewrap" id="t-risco">${pjTables("risco")}</div></section>
<section class="card pad fsec" id="s-obs">${sh(
			"obs",
			"Observações e comentários"
		)}<textarea class="ta" id="pObs" rows="3" aria-label="Observações e comentários" placeholder="Algo mais que os aprovadores precisam saber?"></textarea></section>
<section class="card pad fsec" id="s-ia">${sh(
			"ia",
			"Revisão do TAP por IA"
		)}<div class="ai"><img src="gris-assistente.webp" alt=""><div style="flex:1"><p>O assistente do Gris lê o termo de abertura e aponta o que pode travar a aprovação. As sugestões não mudam nada sozinhas.</p></div><button type="button" class="btn out" id="aiBtn">${ic(
			"sparkles",
			"sm"
		)}Revisar com IA</button></div><div id="aiRes"></div></section>
<div class="stickybar"><span id="saved">Rascunho salvo às 21:40</span><div><button type="button" class="btn out" id="pSave">Salvar rascunho</button><button type="button" class="btn" id="pSub">${ic(
			"send",
			"sm"
		)}Submeter</button></div></div>
</div><nav class="toc" aria-label="Seções do formulário"><p>Nesta página</p>${SECS.map(
			(s) =>
				`<a href="#" data-sec="s-${s[0]}" class="done"><span class="dot"></span>${s[1]}</a>`
		).join("")}</nav></div>`;
	},
	mount() {
		const root = $("#page");
		const tags = () => {
			$("#espTags").innerHTML = PJ.esp
				.map(
					(t, i) =>
						`<span class="tagx">${esc(
							t
						)}<button type="button" data-rmesp="${i}" aria-label="Remover ${esc(
							t
						)}">${ic("x", "xs")}</button></span>`
				)
				.join("");
		};
		tags();
		const addEsp = () => {
			const v = $("#pEsp").value.trim();
			if (v && !PJ.esp.includes(v)) {
				PJ.esp.push(v);
				tags();
			}
			$("#pEsp").value = "";
		};
		$("#addEsp").onclick = addEsp;
		$("#pEsp").onkeydown = (e) => {
			if (e.key === "Enter") {
				e.preventDefault();
				addEsp();
			}
		};
		const redraw = (k) => {
			$("#t-" + k).innerHTML = pjTables(k);
			if (k === "crono") $("#gantt").innerHTML = gantt();
		};
		root.addEventListener("click", (e) => {
			const rm = e.target.closest("[data-rm]");
			if (rm) {
				const [k, i] = rm.dataset.rm.split(":");
				PJ[k].splice(+i, 1);
				redraw(k);
				return;
			}
			const ad = e.target.closest("[data-add]");
			if (ad) {
				const k = ad.dataset.add;
				PJ[k].push(k === "rec" ? "" : k === "crono" ? ["", "", ""] : ["", ""]);
				redraw(k);
				const ins = $$(`#t-${k} input`);
				ins.length && ins[ins.length - 1].focus();
				return;
			}
			const ap = e.target.closest("[data-addp]");
			if (ap) {
				const k = ap.dataset.addp;
				const s = $(k === "aprov" ? "#apP" : "#eqP");
				const a = ADULTOS.find((x) => x.v === s.dataset.value);
				if (!a) {
					s.querySelector(".sel-trigger").click();
					return;
				}
				const mail = a.l.split(" ")[0].toLowerCase() + "@exemplo.org";
				PJ[k].push(
					k === "aprov"
						? [
								a.l,
								mail,
								"(11) 9" +
									Math.floor(1000 + rnd() * 8999) +
									"-" +
									Math.floor(1000 + rnd() * 8999),
								"Associado",
						  ]
						: [
								a.l,
								mail,
								"(11) 9" +
									Math.floor(1000 + rnd() * 8999) +
									"-" +
									Math.floor(1000 + rnd() * 8999),
								$("#eqF").value || "Apoio",
						  ]
				);
				selValue(s, "");
				redraw(k);
				toast(`${a.l} adicionado.`);
				return;
			}
			const re = e.target.closest("[data-rmesp]");
			if (re) {
				PJ.esp.splice(+re.dataset.rmesp, 1);
				tags();
				return;
			}
			const sc = e.target.closest("[data-sec]");
			if (sc) {
				e.preventDefault();
				$("#" + sc.dataset.sec).scrollIntoView({ behavior: "smooth", block: "start" });
				return;
			}
		});
		root.addEventListener("input", (e) => {
			const ed = e.target.dataset.ed;
			if (ed) {
				const [k, i, j] = ed.split(":");
				if (k === "rec") PJ.rec[+i] = e.target.value;
				else PJ[k][+i][+j] = e.target.value;
				if (k === "crono") $("#gantt").innerHTML = gantt();
			}
		});
		root.addEventListener("selchange", (e) => {
			const m = e.target.id && e.target.id.match(/^cr(\d)(\d)$/);
			if (m) {
				PJ.crono[+m[1]][+m[2]] = e.detail;
				$("#gantt").innerHTML = gantt();
			}
		});
		$("#pSave").onclick = () => {
			const h = new Date();
			$("#saved").textContent = `Rascunho salvo às ${String(h.getHours()).padStart(
				2,
				"0"
			)}:${String(h.getMinutes()).padStart(2, "0")}`;
			toast("Rascunho salvo.");
		};
		$("#aiBtn").onclick = () => {
			const b = $("#aiBtn");
			b.disabled = true;
			b.innerHTML = `${ic("sparkles", "sm")}Revisando…`;
			setTimeout(() => {
				b.disabled = false;
				b.innerHTML = `${ic("rotate-ccw", "sm")}Revisar de novo`;
				$("#aiRes").innerHTML = `<div class="aires"><div class="it">${ic(
					"circle-alert",
					"sm"
				)}<div><b>Recursos sem valor estimado</b>Os aprovadores costumam pedir o custo total. Some uma estimativa para cada item.</div></div><div class="it">${ic(
					"lightbulb",
					"sm"
				)}<div><b>Objetivo 2 pode ser mais preciso</b>Diga quantas pessoas por seção participam da manutenção semanal.</div></div><div class="it">${ic(
					"circle-check",
					"sm"
				)}<div><b>Cronograma coerente com as datas do projeto</b>Todas as etapas cabem entre 06/02 e 31/07/2027.</div></div></div>`;
			}, 1300);
		};
		$("#pSub").onclick = () => {
			const d = openDialog({
				title: "Confirmar submissão",
				desc: "Depois de submetido, o projeto vai para os aprovadores e só volta a ser editado se eles pedirem ajustes.",
				body: `<div class="prow"><div><div class="t">Seções obrigatórias</div><div class="s">8 de 8 preenchidas</div></div><span class="badge green">Completo</span></div><div class="prow"><div><div class="t">Aprovadores</div><div class="s">${
					PJ.aprov.map((a) => a[0]).join(", ") || "Nenhum"
				}</div></div><span class="badge ${PJ.aprov.length ? "green" : "red"}">${
					PJ.aprov.length || "Falta"
				}</span></div><div class="prow"><div><div class="t">Revisão por IA</div><div class="s">Opcional, recomendada antes de enviar</div></div><span class="badge outl">${
					$("#aiRes").innerHTML ? "Feita" : "Não feita"
				}</span></div>`,
				foot: '<button class="btn ghost" data-x>Voltar</button><button class="btn" id="okSub">Confirmar submissão</button>',
			});
			$("#okSub", d).onclick = () => {
				closeDialog(d);
				toast("Projeto enviado para aprovação.", "send");
			};
		};
	},
};

/* ================= DEMONSTRATIVO ================= */
const ENT = ["Contribuição Mensal", "Doação", "Festas", "Rendimentos", "Outros"],
	SAI = ["Contas Ordinárias", "Manutenção", "Festas", "Outros"];
function demo(year) {
	seed = year * 7;
	const last = year === 2026 ? 12 : 12;
	const m = Array.from({ length: last }, (_, i) => i);
	const e = {},
		s = {};
	e["Contribuição Mensal"] = m.map(
		(i) => 5600 + Math.round(rnd() * 900) + (i === 0 ? -1200 : 0)
	);
	e["Doação"] = m.map(() => (rnd() < 0.35 ? Math.round(200 + rnd() * 1800) : 0));
	e["Festas"] = m.map((i) => (i === 5 ? 18250 + Math.round(rnd() * 2000) : i === 11 ? 9300 : 0));
	e["Rendimentos"] = m.map(() => 38 + Math.round(rnd() * 30) + rnd());
	e["Outros"] = m.map(() => (rnd() < 0.25 ? Math.round(80 + rnd() * 400) : 0));
	s["Contas Ordinárias"] = m.map(() => 2150 + Math.round(rnd() * 420));
	s["Manutenção"] = m.map((i) =>
		i === 2 ? 4380 : i === 8 ? 2950 : rnd() < 0.4 ? Math.round(150 + rnd() * 700) : 0
	);
	s["Festas"] = m.map((i) => (i === 5 ? 7640 + Math.round(rnd() * 900) : i === 11 ? 3820 : 0));
	s["Outros"] = m.map(() => (rnd() < 0.3 ? Math.round(60 + rnd() * 500) : 0));
	let saldo = year === 2026 ? 48320.55 : year === 2025 ? 31210.4 : 22980.15;
	const ini = [],
		fin = [],
		te = [],
		ts = [],
		ro = [];
	m.forEach((i) => {
		ini.push(saldo);
		const a = ENT.reduce((x, c) => x + e[c][i], 0),
			b = SAI.reduce((x, c) => x + s[c][i], 0);
		te.push(a);
		ts.push(b);
		ro.push(e["Contribuição Mensal"][i] + e["Rendimentos"][i] - s["Contas Ordinárias"][i]);
		saldo += a - b;
		fin.push(saldo);
	});
	return { m, e, s, ini, fin, te, ts, ro };
}
const DM = { y: 2026, mo: 11 };
function dmob(d) {
	const k = DM.mo;
	const f = (v) => (Math.abs(v) < 0.005 ? "–" : fmt(v));
	const sg = (v) =>
		`<span class="${v >= 0 ? "pos" : "neg"}">${v >= 0 ? "" : "−"}${fmt(Math.abs(v))}</span>`;
	return `<div class="dmob"><div class="mchips" role="group" aria-label="Mês">${d.m
		.map(
			(i) =>
				`<button type="button" data-mo="${i}" aria-pressed="${i === k}">${
					MES3[i]
				}</button>`
		)
		.join("")}</div><div class="dl">
<div class="r b"><span>Saldo inicial</span><span>${fmt(d.ini[k])}</span></div>
<div class="h"><span class="dot green"></span>Entradas</div>${ENT.map(
		(c) => `<div class="r ind"><span>${c}</span><span>${f(d.e[c][k])}</span></div>`
	).join("")}<div class="r b"><span>Total de entradas</span><span class="pos">${fmt(
		d.te[k]
	)}</span></div>
<div class="h"><span class="dot red"></span>Saídas</div>${SAI.map(
		(c) => `<div class="r ind"><span>${c}</span><span>${f(d.s[c][k])}</span></div>`
	).join("")}<div class="r b"><span>Total de saídas</span><span class="neg">${fmt(
		d.ts[k]
	)}</span></div>
<div class="r b"><span>Resultado do mês</span>${sg(
		d.te[k] - d.ts[k]
	)}</div><div class="r b"><span>Resultado ordinário</span>${sg(d.ro[k])}</div>
<div class="r hl"><span>Saldo final</span><span>${fmt(d.fin[k])}</span></div></div></div>`;
}
function dtable() {
	const d = demo(DM.y);
	const cell = (v, c = "") =>
		`<td class="${c} ${Math.abs(v) < 0.005 ? "zero" : ""}">${
			Math.abs(v) < 0.005 ? "–" : fmt(v)
		}</td>`;
	const res = (v) =>
		`<td class="${v >= 0 ? "pos" : "neg"}">${v >= 0 ? "" : "−"}${fmt(Math.abs(v))}</td>`;
	return `<div class="dtwrap"><table class="dt"><thead><tr><th scope="col">Categoria</th>${d.m
		.map((i) => `<th scope="col">${MES3[i]}</th>`)
		.join("")}<th scope="col">Total</th></tr></thead><tbody>
<tr class="tot"><td>Saldo inicial</td>${d.ini.map((v) => cell(v)).join("")}<td></td></tr>
<tr class="sec in"><td colspan="${d.m.length + 2}"><span class="arw">${ic(
		"arrow-up",
		"xs"
	)}</span>Entradas (créditos)</td></tr>
${ENT.map(
	(c) =>
		`<tr class="data"><td class="ind">${c}</td>${d.e[c].map((v) => cell(v)).join("")}${cell(
			d.e[c].reduce((a, b) => a + b, 0)
		)}</tr>`
).join("")}
<tr class="tot"><td>Total de entradas</td>${d.te.map((v) => cell(v, "pos")).join("")}${cell(
		d.te.reduce((a, b) => a + b, 0),
		"pos"
	)}</tr>
<tr class="sec outr"><td colspan="${d.m.length + 2}"><span class="arw">${ic(
		"arrow-down",
		"xs"
	)}</span>Saídas (débitos)</td></tr>
${SAI.map(
	(c) =>
		`<tr class="data"><td class="ind">${c}</td>${d.s[c].map((v) => cell(v)).join("")}${cell(
			d.s[c].reduce((a, b) => a + b, 0)
		)}</tr>`
).join("")}
<tr class="tot"><td>Total de saídas</td>${d.ts.map((v) => cell(v, "neg")).join("")}${cell(
		d.ts.reduce((a, b) => a + b, 0),
		"neg"
	)}</tr>
<tr class="tot"><td>Resultado do mês</td>${d.te.map((v, i) => res(v - d.ts[i])).join("")}${res(
		d.te.reduce((a, b) => a + b, 0) - d.ts.reduce((a, b) => a + b, 0)
	)}</tr>
<tr class="tot"><td><span style="display:inline-flex;gap:6px;align-items:center">Resultado ordinário<button type="button" class="qhelp" data-tip="Contribuições e rendimentos menos as contas ordinárias: mostra se o grupo se sustenta sem festas e doações." aria-label="O que é resultado ordinário">${ic(
		"circle-question-mark",
		"xs"
	)}</button></span></td>${d.ro.map(res).join("")}${res(d.ro.reduce((a, b) => a + b, 0))}</tr>
<tr class="hl"><td>Saldo final</td>${d.fin
		.map((v) => cell(v))
		.join("")}<td></td></tr></tbody></table></div>${dmob(d)}`;
}
ROUTES.demonstrativo = {
	crumbs: ["Financeiro", "Demonstrativo"],
	html() {
		return `<header class="ph"><div><h1>Demonstrativo financeiro</h1><p>Relatórios financeiros consolidados por período.</p></div><div class="acts"><button class="btn out sm" id="xls">${ic(
			"file-spreadsheet",
			"sm"
		)}Exportar Excel</button></div></header>
<section class="toolbar" aria-label="Filtro"><div class="filters"><div class="field"><span class="lbl" id="ano-l">Ano</span>${sel(
			{
				id: "ano",
				items: [2026, 2025, 2024].map((y) => ({ v: String(y), l: String(y) })),
				value: String(DM.y),
			}
		)}</div></div></section>
<section class="card pad"><div class="cardhead"><div><h2 id="dtH">Demonstrativo ${
			DM.y
		}</h2><p>Movimentação financeira mensal consolidada, em reais. Transferências entre contas e carteiras não entram.</p></div></div><div id="dtw">${dtable()}</div></section>`;
	},
	mount() {
		$("#dtw").addEventListener("click", (e) => {
			const b = e.target.closest("[data-mo]");
			if (b) {
				DM.mo = +b.dataset.mo;
				$("#dtw").innerHTML = dtable();
				const n = $(`[data-mo="${DM.mo}"]`);
				n && n.focus();
			}
		});
		$("#ano").addEventListener("selchange", (e) => {
			DM.y = +e.detail;
			$("#dtw").innerHTML = dtable();
			$("#dtH").textContent = "Demonstrativo " + DM.y;
		});
		$("#xls").onclick = () => toast(`Planilha de ${DM.y} gerada.`, "file-spreadsheet");
	},
};

/* ================= NOVOS ASSOCIADOS ================= */
const RCOLS = [
	"Novo Contato",
	"Conversa Inicial",
	"Visita Agendada",
	"Aguardando dados",
	"Fazer Registro",
	"Acomp. Provisório",
	"Acomp. Definitivo",
	"Acomp. Final",
];
const RECEP = ["Marina Duarte", "Paulo Teixeira", "Ana Ribeiro", "João Pedro Moraes"];
let RID = 0;
const RC = [
	["Lucas Ferreira Santos", "Paula Ferreira", "lobinho", 7, 0, {}],
	["Maria Eduarda Lopes", "Ricardo Lopes", "escoteiro", 11, 0, { obs: 1 }],
	["Joaquim Andrade", "Sílvia Andrade", "senior", 15, 0, { vagas: 1 }],
	["Antônio Nunes", "Bruna Nunes", "filhotes", 5, 1, {}],
	["Clara Bastos", "Henrique Bastos", "lobinho", 8, 1, { obs: 2 }],
	["Gael Moreira", "Tatiane Moreira", "lobinho", 7, 2, { conf: 1 }],
	["Elisa Prado", "Fábio Prado", "escoteiro", 12, 2, { reag: 1, obs: 1 }],
	["Benício Araújo", "Juliana Araújo", "pioneiro", 18, 2, {}],
	["Isadora Freitas", "Camila Freitas", "escoteiro", 11, 3, {}],
	["Pedro Henrique Dias", "Marcos Dias", "senior", 14, 3, { obs: 3 }],
	["Lorena Campos", "Patrícia Campos", "lobinho", 9, 4, { semnum: 1 }],
	["Rafaela Pinto", "Gustavo Pinto", "escoteiro", 13, 4, {}],
	["Mateus Correia", "Aline Correia", "lobinho", 8, 5, { regdef: 1 }],
	["Cecília Rezende", "Douglas Rezende", "filhotes", 6, 5, {}],
	["Nicolas Batista", "Viviane Batista", "escoteiro", 12, 6, { acolhida: 1, obs: 1 }],
	["Sophia Carvalho", "Leandro Carvalho", "senior", 15, 7, { final: 1 }],
].map((r, i) => ({
	id: ++RID,
	n: r[0],
	resp: r[1],
	ramo: r[2],
	idade: r[3],
	col: r[4],
	f: r[5],
	rec: r[4] === 0 && i === 0 ? "" : RECEP[i % 4],
}));
const STEPS = [
	"Primeiro contato",
	"Conversa inicial",
	"Visita agendada",
	"Visita realizada",
	"Dados da família recebidos",
	"Ficha de registro preenchida",
	"Registro provisório efetivado",
	"Acolhida na seção",
	"Registro definitivo efetivado",
];
const COLSTEP = [1, 2, 3, 5, 6, 7, 8, 9];
const RF = { q: "", ramo: "" };
function rcard(c) {
	const f = c.f;
	const fr = f.regdef
		? "f-violet"
		: f.semnum
		? "f-magenta"
		: f.final
		? "f-green"
		: f.acolhida
		? "f-teal"
		: "";
	const b = [
		ramoBadge(c.ramo),
		`<span class="badge outl">${c.idade} anos</span>`,
		f.conf
			? `<span class="badge pri">${ic("circle-check", "xs")}Visita confirmada</span>`
			: "",
		f.reag
			? `<span class="badge amber">${ic("calendar-clock", "xs")}Reagendar visita</span>`
			: "",
		f.vagas
			? `<span class="badge red" data-tip="Sênior está com 0 vagas disponíveis, mesma conta da fila de espera.">${ic(
					"triangle-alert",
					"xs"
			  )}Seção sem vagas</span>`
			: "",
		f.regdef
			? `<span class="badge violet" data-tip="Registro provisório efetivado há 92 dias. Está na hora do definitivo.">${ic(
					"id-card",
					"xs"
			  )}Hora do registro definitivo!</span>`
			: "",
		f.semnum
			? `<span class="badge magenta">${ic("hash", "xs")}Sem número de registro</span>`
			: "",
		f.acolhida ? `<span class="badge teal">${ic("tent", "xs")}Só falta a acolhida</span>` : "",
		f.final
			? `<span class="badge green">${ic("badge-check", "xs")}Recepção finalizada</span>`
			: "",
	].join("");
	return `<button class="kcard ${fr}" draggable="true" data-rid="${
		c.id
	}"><span class="tops">${b}${
		f.obs
			? `<span class="obs" aria-label="${f.obs} observações">${ic("message-square", "xs")}${
					f.obs
			  }</span>`
			: ""
	}</span><span><span class="t" style="display:block">${esc(
		c.n
	)}</span><span class="mut" style="font-size:13px">${esc(
		c.resp
	)}</span></span><hr><span class="meta"><span>${
		c.rec
			? `<span class="av xs">${ini(c.rec)}</span>${esc(c.rec)}`
			: `<span class="av xs" style="background:var(--soft2);color:var(--mut)">?</span>Sem responsável`
	}</span></span></button>`;
}
function rboard() {
	return `<div class="kb" id="rkb">${RCOLS.map((s, i) => {
		const cs = RC.filter(
			(c) =>
				c.col === i &&
				(!RF.q || c.n.toLowerCase().includes(RF.q.toLowerCase())) &&
				(!RF.ramo || RAMO[c.ramo] === RF.ramo)
		);
		return `<section class="kcol" data-st="${i}" aria-label="${s}"><header><h3>${s}</h3><span class="cnt">${
			cs.length
		}</span></header>${
			cs.map(rcard).join("") ||
			`<p class="kempty">${
				RF.ramo || RF.q ? "Ninguém com este filtro." : "Nenhuma família nesta etapa."
			}</p>`
		}</section>`;
	}).join("")}</div>`;
}
ROUTES["novos-associados"] = {
	crumbs: ["Novos associados", "Visão geral"],
	html() {
		return `<header class="ph"><div><h1>Novos associados</h1><p>Acompanhe cada família do primeiro contato até a acolhida na seção.</p></div><div class="acts"><button class="btn out sm" data-off="Fila de espera">${ic(
			"list-ordered",
			"sm"
		)}Fila de espera</button><button class="btn out sm" data-off="Agenda de visitas">${ic(
			"calendar-days",
			"sm"
		)}Agenda de visitas</button></div></header>
<div class="kbar"><div class="l" style="flex:1"><div class="inwrap" style="width:min(320px,100%)">${ic(
			"search",
			"sm"
		)}<input class="in" id="rq" placeholder="Filtrar por nome" aria-label="Filtrar por nome"></div><div style="width:200px">${sel(
			{ id: "rr", items: optsOf(Object.values(RAMO)), ph: "Filtrar por ramo" }
		)}</div></div><span class="mut" style="font-size:14px">${
			RC.length
		} famílias no funil</span></div><div id="rkw">${rboard()}</div>`;
	},
	mount() {
		const re = () => {
			$("#rkw").innerHTML = rboard();
		};
		$("#rq").oninput = (e) => {
			RF.q = e.target.value;
			re();
		};
		$("#rr").addEventListener("selchange", (e) => {
			RF.ramo = e.detail;
			re();
		});
		dnd($("#rkw"), "data-rid", (id, st) => {
			const c = RC.find((x) => x.id == id);
			if (c.col !== +st) {
				c.col = +st;
				re();
				toast(`${c.n.split(" ")[0]} foi para “${RCOLS[+st]}”.`);
			}
		});
		$("#rkw").addEventListener("click", (e) => {
			const k = e.target.closest("[data-rid]");
			if (k)
				recDialog(
					RC.find((x) => x.id == k.dataset.rid),
					re
				);
		});
	},
};
const OBS = {
	2: [["Marina Duarte", "28/11", "Mãe prefere contato depois das 18h."]],
	5: [
		["Paulo Teixeira", "25/11", "Já foi lobinho em outro grupo."],
		["Ana Ribeiro", "30/11", "Tem irmão na Tropa Guaicurus."],
	],
	7: [["Paulo Teixeira", "01/12", "Pediram para remarcar por causa de viagem."]],
};
function recDialog(c, re) {
	const done = COLSTEP[c.col];
	const dt = ["02/11", "05/11", "12/11", "16/11", "20/11", "24/11", "27/11", "30/11", "02/12"];
	const steps = STEPS.map(
		(s, i) =>
			`<div class="step ${
				i < done ? "done" : i === done ? "now" : ""
			}"><button type="button" class="mk" data-step="${i}" aria-pressed="${
				i < done
			}" aria-label="${i < done ? "Desmarcar" : "Marcar"} ${s}">${
				i < done ? ic("check", "xs") : ""
			}</button><div><div class="t">${s}</div><div class="s">${
				i < done ? `Concluída em ${dt[i]}/2026` : i === done ? "Próxima etapa" : "Pendente"
			}</div></div></div>`
	).join("");
	const ob = OBS[c.id] || [];
	const d = openDialog({
		size: "md",
		title: RCOLS[c.col],
		desc: `Etapa ${c.col + 1} de ${RCOLS.length} do funil`,
		body: `
<div class="person"><span class="av">${ini(c.n)}</span><div><b>${esc(c.n)}</b><span class="s">${
			c.idade
		} anos · responsável: ${esc(c.resp)}</span><div style="margin-top:6px">${ramoBadge(
			c.ramo
		)}</div></div><div class="acts"><button class="iconbtn" data-off="WhatsApp de ${esc(
			c.resp
		)}" data-tip="Falar no WhatsApp" aria-label="Falar no WhatsApp">${ic(
			"message-circle"
		)}</button><button class="iconbtn" data-off="Ficha de ${esc(
			c.n
		)}" data-tip="Abrir ficha" aria-label="Abrir ficha">${ic("id-card")}</button></div></div>
<div class="fgrid" style="margin-bottom:18px"><div class="field ${
			c.col === 2 ? "c6" : "c12"
		}"><span class="lbl" id="rRec-l">Responsável pela recepção</span>${sel({
			id: "rRec",
			items: RECEP.map((r) => ({ v: r, l: r })),
			value: c.rec,
			search: true,
			searchPh: "Buscar responsável…",
		})}</div>${
			c.col === 2
				? `<div class="field c6"><span class="lbl" id="rVis-l">Data da visita</span>${dp({
						id: "rVis",
						value: "2026-12-05",
				  })}</div>`
				: ""
		}</div>
<p class="lbl" style="margin-bottom:10px">Etapas</p><div class="steps" id="steps">${steps}</div>
<p class="lbl" style="margin:8px 0 8px">Observações</p><div style="display:flex;flex-direction:column;gap:8px" id="obsl">${
			ob
				.map(
					(o) =>
						`<div class="obsitem"><small>${o[0]} · ${o[1]}</small>${esc(o[2])}</div>`
				)
				.join("") || '<p class="mut" style="font-size:14px">Nenhuma observação.</p>'
		}</div>
<div style="display:flex;gap:8px;margin-top:10px"><input class="in" id="obsIn" placeholder="Escreva uma observação…" aria-label="Nova observação"><button type="button" class="btn out" id="obsB">Adicionar</button></div>`,
		foot: `<button class="btn danger sp" id="rDes">${ic(
			"door-open",
			"sm"
		)}Desistência</button><button class="btn out" id="rFila">Fila de espera</button>${
			c.col < RCOLS.length - 1
				? `<button class="btn" id="rNext">Avançar para ${RCOLS[c.col + 1]}${ic(
						"arrow-right",
						"sm"
				  )}</button>`
				: `<button class="btn" id="rFin">${ic(
						"badge-check",
						"sm"
				  )}Finalizar recepção</button>`
		}`,
	});
	$("#steps", d).addEventListener("click", (e) => {
		const b = e.target.closest("[data-step]");
		if (!b) return;
		const st = b.closest(".step");
		const on = !st.classList.contains("done");
		st.classList.toggle("done", on);
		st.classList.remove("now");
		b.setAttribute("aria-pressed", on);
		b.innerHTML = on ? ic("check", "xs") : "";
		$(".s", st).textContent = on ? "Concluída hoje" : "Pendente";
	});
	$("#obsB", d).onclick = () => {
		const v = $("#obsIn", d).value.trim();
		if (!v) return;
		const l = $("#obsl", d);
		if (!ob.length) l.innerHTML = "";
		ob.push(["Roberto Lima", "03/12", v]);
		OBS[c.id] = ob;
		c.f.obs = ob.length;
		l.insertAdjacentHTML(
			"beforeend",
			`<div class="obsitem"><small>Roberto Lima · agora</small>${esc(v)}</div>`
		);
		$("#obsIn", d).value = "";
	};
	$("#rRec", d).addEventListener("selchange", (e) => {
		c.rec = e.detail;
	});
	$("#rDes", d).onclick = () => {
		const k = openDialog({
			title: "Confirmar desistência",
			desc: `${esc(c.n)} sai do funil. A família pode voltar depois como novo contato.`,
			body: `<div class="field"><label class="lbl" for="motivo">Motivo (opcional)</label><textarea class="ta" id="motivo" rows="3" placeholder="Ex.: mudou de cidade"></textarea></div>`,
			foot: '<button class="btn ghost" data-x>Voltar</button><button class="btn danger" id="okDes">Registrar desistência</button>',
		});
		$("#okDes", k).onclick = () => {
			RC.splice(RC.indexOf(c), 1);
			closeDialog(k);
			closeDialog(d);
			re();
			toast("Desistência registrada.", "door-open");
		};
	};
	$("#rFila", d).onclick = () => {
		RC.splice(RC.indexOf(c), 1);
		closeDialog(d);
		re();
		toast(`${c.n.split(" ")[0]} foi para a fila de espera.`, "list-ordered");
	};
	const nx = $("#rNext", d);
	if (nx)
		nx.onclick = () => {
			c.col++;
			closeDialog(d);
			re();
			toast(`${c.n.split(" ")[0]} avançou para “${RCOLS[c.col]}”.`);
		};
	const fi = $("#rFin", d);
	if (fi)
		fi.onclick = () => {
			RC.splice(RC.indexOf(c), 1);
			closeDialog(d);
			re();
			toast("Recepção finalizada. Bem-vinda ao grupo!", "badge-check");
		};
}

/* ================= BOOT ================= */
$("#openDrawer").onclick = () => {
	openDialog({
		drawer: true,
		label: "Menu",
		body: `<div class="brand"><img src="logo.webp" alt=""><div><b>Gris</b><small>GE Serra Azul</small></div></div>${navHTML(
			curRoute
		)}`,
	});
};
$("#demoPage").onchange = (e) => {
	location.hash = e.target.value;
};
$("#dProfile").onchange = (e) => {
	PROFILE.id = e.target.value;
	meUpdate();
	if (curRoute === "inicio") go2();
};
$("#dScen").onchange = (e) => {
	HOME.s = e.target.value;
	if (curRoute === "inicio") go2();
};
function go2() {
	const pg = $("#page");
	pg.classList.add("out");
	setTimeout(() => {
		pg.innerHTML = ROUTES.inicio.html();
		ROUTES.inicio.mount();
		pg.classList.remove("out");
	}, 140);
}
$("#dPhone").onclick = (e) => {
	const on = document.body.classList.toggle("phone");
	const b = e.currentTarget;
	b.setAttribute("aria-pressed", on);
	$("use", b).setAttribute("href", on ? "#i-monitor" : "#i-smartphone");
	$("span", b).textContent = on ? "Desktop" : "Celular";
	setTimeout(() => charts.forEach((c) => c.resize()), 50);
};
$("#dTheme").onclick = (e) => {
	const r = document.documentElement;
	const dark = r.dataset.theme
		? r.dataset.theme === "dark"
		: matchMedia("(prefers-color-scheme: dark)").matches;
	r.dataset.theme = dark ? "light" : "dark";
	$("use", e.currentTarget).setAttribute("href", dark ? "#i-moon" : "#i-sun");
	if (curRoute === "associados-dashboard") ROUTES["associados-dashboard"].mount();
};
document.addEventListener("keydown", (e) => {
	if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
		e.preventDefault();
		const q = $("#q");
		q && q.focus();
	}
});
$("#q").addEventListener("keydown", (e) => {
	if (e.key === "Enter" && e.target.value.trim())
		toast(`A busca por “${e.target.value.trim()}” não faz parte deste mockup.`, "search");
});
document.addEventListener("click", (e) => {
	const t = e.target.closest(".ftog");
	if (!t) return;
	const f = t.closest(".filters");
	const o = f.classList.toggle("open");
	t.setAttribute("aria-expanded", o);
});
meUpdate();
go();
