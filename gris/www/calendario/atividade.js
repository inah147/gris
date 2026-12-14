/* Página da atividade: abas na URL, mapa, "Editar dados gerais" com prévia e a aba
   Participantes.

   Toda gravação passa pelo servidor, que confere quem pode o quê. O formulário usa o mesmo
   `salvar_atividade` do /calendario: prévia (`previa=1`) → confirmação → gravação. */
(() => {
	const fonte = document.getElementById("atv-dados");
	if (!fonte) return;

	const API = "/api/method/";
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const RAMO_COR = {
		filhotes: "var(--ramo-filhotes)",
		lobinho: "var(--ramo-lobinho)",
		escoteiro: "var(--ramo-escoteiro)",
		senior: "var(--ramo-senior)",
		pioneiro: "var(--ramo-pioneiro)",
	};
	const M = "gris.api.atividades.participantes.";

	/* ---------------------------------------------------------------- utilidades */

	// Escapa também aspas: o texto vai parar em atributos (escapeHtml por textContent não basta).
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome, tamanho = "sm") =>
		`<svg class="ds-lucide ds-lucide--${tamanho}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));
	const semAcento = (t) =>
		String(t || "")
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "");
	const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
	// "R$ 1.234,56": o número pelo Intl (milhar e decimal do pt-BR), o "R$ " com espaço comum.
	const NUMERO_BR = new Intl.NumberFormat("pt-BR", {
		minimumFractionDigits: 2,
		maximumFractionDigits: 2,
	});
	const moeda = (v) => `R$ ${NUMERO_BR.format(Number(v || 0))}`;
	// "2027-03-15" → "15/03/2027", sem passar por Date (fuso não mexe no dia).
	const dataCurta = (iso) => {
		const [a, m, d] = String(iso || "").split("-");
		return d ? `${d}/${m}/${a}` : "";
	};

	const dados = JSON.parse(fonte.textContent);
	const atv = dados.atividade;

	function mensagemDoErro(corpo, status) {
		if (corpo && corpo.exc_type === "CSRFTokenError")
			return "A página ficou desatualizada. Recarregue para continuar.";
		// Erro inesperado do servidor: o texto da exceção não diz nada a quem usa.
		if (status >= 500)
			return "O Gris não conseguiu terminar agora. Tente de novo; se continuar, avise quem administra o Gris.";
		try {
			if (corpo && corpo._server_messages) {
				const msgs = JSON.parse(corpo._server_messages).map((m) => JSON.parse(m).message);
				// Só o texto: o DOMParser não executa nada e não deixa sobrar marcação.
				const texto = (
					new DOMParser().parseFromString(msgs.join(" "), "text/html").body
						.textContent || ""
				).trim();
				if (texto) return texto;
			}
			if (corpo && corpo.exception) {
				const t = String(corpo.exception).split(":").slice(1).join(":").trim();
				if (t) return t;
			}
		} catch (_) {
			/* resposta sem JSON: fica a mensagem genérica */
		}
		if (status === 403) return "Você não tem permissão para isso.";
		return "Não foi possível falar com o servidor. Tente de novo.";
	}

	async function responder(promessa) {
		let resposta;
		try {
			resposta = await promessa;
		} catch (_) {
			return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
		}
		let json = null;
		try {
			json = await resposta.json();
		} catch (_) {
			/* resposta sem JSON: fica a mensagem genérica */
		}
		if (!resposta.ok)
			return {
				ok: false,
				erro: mensagemDoErro(json, resposta.status),
				tipo: json && json.exc_type,
				status: resposta.status,
			};
		return { ok: true, dados: json ? json.message : null };
	}

	// Este script roda inline antes do <script> em que o Frappe põe `frappe.csrf_token`
	// (fim do <body>): um POST feito na carga da página sairia sem o token e voltaria 400.
	const paginaPronta = () =>
		document.readyState === "loading"
			? new Promise((ok) =>
					document.addEventListener("DOMContentLoaded", ok, { once: true })
			  )
			: Promise.resolve();

	// `frappe.call` do portal nunca chama `error`; com fetch dá para tratar cada falha.
	const chamar = async (metodo, corpo) => {
		await paginaPronta();
		return responder(
			fetch(API + metodo, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify(corpo || {}),
			})
		);
	};

	// GET para leituras e para os proxies do Maps (a whitelist deles só aceita GET).
	const consultar = (metodo, params) =>
		responder(
			fetch(`${API}${metodo}?${new URLSearchParams(params)}`, {
				headers: { "X-Requested-With": "XMLHttpRequest" },
				credentials: "same-origin",
			})
		);

	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, description: texto, duration: 4500 } },
			})
		);
	}

	const corDoRamo = (slug) =>
		Object.prototype.hasOwnProperty.call(RAMO_COR, slug)
			? RAMO_COR[slug]
			: "var(--muted-foreground)";
	const corDaSecao = (nome) => {
		const s = dados.secoes.find((x) => x.secao === nome);
		return corDoRamo(s && s.ramo_slug);
	};

	/* ---------------------------------------------------------------- dados gerais */

	$$("#atv-secoes [data-secao]").forEach((li) => {
		const b = $(".atv-bolinha", li);
		if (b) b.style.setProperty("--cor", corDaSecao(li.dataset.secao));
	});

	const iframeMapa = $("#atv-mapa");
	document.addEventListener("click", (ev) => {
		const b = ev.target.closest("[data-mapa]");
		if (!b || !iframeMapa || !dados.mapa) return;
		const modo = b.dataset.mapa === "rota" ? "rota" : "lugar";
		if (!dados.mapa[modo]) return;
		$$("[data-mapa]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
		iframeMapa.src = dados.mapa[modo];
	});

	async function copiarEndereco() {
		const texto = [atv.local, atv.endereco.texto].filter(Boolean).join(" · ");
		try {
			await navigator.clipboard.writeText(texto);
			aviso("success", "Endereço copiado.");
		} catch (_) {
			aviso("error", "Não foi possível copiar. Selecione o endereço e copie à mão.");
		}
	}

	/* ---------------------------------------------------------------- abas */

	function abaAtual() {
		const t = $('#atv-abas [role="tab"][aria-selected="true"]');
		return t ? t.dataset.aba : "dados";
	}

	function irParaAba(chave) {
		const tab = $(`#atv-aba-${CSS.escape(chave)}`);
		if (!tab) return;
		tab.click();
		tab.focus();
		tab.scrollIntoView({ block: "nearest" });
	}

	// O tabs.js do Basecoat troca o painel; aqui só a URL e a carga preguiçosa.
	$$('#atv-abas [role="tab"]').forEach((tab) =>
		tab.addEventListener("click", () => {
			// Basecoat ainda não iniciado: troca à mão (memória: tabs na carga).
			$$('#atv-abas [role="tab"]').forEach((t) =>
				t.setAttribute("aria-selected", String(t === tab))
			);
			$$("#atv-abas [role=tabpanel]").forEach((p) => {
				p.hidden = p.id !== tab.getAttribute("aria-controls");
			});
			const url = new URL(window.location.href);
			if (tab.dataset.aba === "dados") url.searchParams.delete("aba");
			else url.searchParams.set("aba", tab.dataset.aba);
			window.history.replaceState(null, "", url);
			if (tab.dataset.aba === "participantes") participantes.carregar();
			if (tab.dataset.aba === "seguranca" && seguranca) seguranca.carregar();
			if (tab.dataset.aba === "pagamentos" && pagamentos) pagamentos.carregar();
		})
	);

	/* ---------------------------------------------------------------- diálogo */

	const dlg = $("#atv-dlg");
	const passoForm = dlg && $('[data-passo="form"]', dlg);
	if (passoForm) {
		passoForm.addEventListener("click", (ev) => {
			const b = ev.target.closest("[data-publico]");
			if (b) return marcarPublico(b.dataset.publico);
			const chip = ev.target.closest("[data-secao-chip]");
			if (!chip || !estado.quem) return;
			const q = estado.quem,
				nome = chip.dataset.secaoChip;
			const i = q.secoes.findIndex((s) => s.secao === nome);
			if (i >= 0) q.secoes.splice(i, 1);
			else q.secoes.push({ secao: nome, visita: 0 });
			const ordem = dados.secoes.map((s) => s.secao);
			q.secoes.sort((x, y) => ordem.indexOf(x.secao) - ordem.indexOf(y.secao));
			$("#atv-f-erro-secoes").hidden = true;
			atualizarQuem();
			const mesmo = $(`[data-secao-chip="${CSS.escape(nome)}"]`, passoForm);
			if (mesmo) mesmo.focus();
		});
		passoForm.addEventListener("change", (ev) => {
			const t = ev.target;
			if (!estado.quem) return;
			if (t.closest("#atv-f-ini")) return limitarData();
			if (t.closest("#atv-f-fim") || t.closest("#atv-f-hi") || t.closest("#atv-f-hf"))
				return limitarHorario();
			if (t.closest("#atv-f-dia-inteiro")) return atualizarQuem();
			if (t.closest("#atv-f-todo")) {
				estado.quem.todo_o_grupo = t.checked ? 1 : 0;
				$("#atv-f-erro-secoes").hidden = true;
				return atualizarQuem();
			}
			if (t.dataset.visita === "todo") estado.quem.todo_visita = t.checked ? 1 : 0;
			else if (t.dataset.visita !== undefined)
				estado.quem.secoes[Number(t.dataset.visita)].visita = t.checked ? 1 : 0;
		});
		passoForm.addEventListener("input", (ev) => {
			if (ev.target.id === "atv-f-nome") ev.target.removeAttribute("aria-invalid");
		});
	}
	const passoDinamico = dlg && $('[data-passo="dinamico"]', dlg);

	function abrirPasso(qual, direcao = "entra") {
		const alvo = qual === "form" ? passoForm : passoDinamico;
		[passoForm, passoDinamico].forEach((p) => {
			if (p && p !== alvo) p.hidden = true;
		});
		alvo.hidden = false;
		alvo.classList.remove("atv-entra", "atv-volta");
		void alvo.offsetWidth;
		alvo.classList.add(direcao === "volta" ? "atv-volta" : "atv-entra");
		if (!dlg.open) dlg.showModal();
		const foco = $("[data-foco]", alvo);
		if (foco) setTimeout(() => foco.focus(), 30);
	}

	const cabecalho = (titulo, sub = "", antes = "") =>
		`<header>${antes}<h2 id="atv-dlg-titulo">${titulo}</h2>${
			sub ? `<p>${sub}</p>` : ""
		}</header>`;
	const caixaAviso = (classe, nomeIcone, html) =>
		`<div class="atv-aviso atv-aviso--${classe}">${icone(nomeIcone)}<div>${html}</div></div>`;

	// Select do design system (Basecoat) montado no JS: o mesmo HTML da macro `select`; o
	// basecoat.js o inicializa sozinho quando entra na página. O item vazio vem primeiro.
	function selectBasecoat(id, itens, selecionado, { classe = "", rotulo = "" } = {}) {
		const atual = itens.find((i) => i.value === (selecionado || "")) || itens[0];
		const opcoes = itens
			.map(
				(i, n) =>
					`<div id="${id}-items-${n + 1}" role="option" data-value="${esc(i.value)}"${
						i === atual ? ' aria-selected="true"' : ""
					}>${esc(i.label)}</div>`
			)
			.join("");
		return `<div id="${id}" class="select ${classe}">
			<button type="button" class="btn-outline" id="${id}-trigger" aria-haspopup="listbox" aria-expanded="false" aria-controls="${id}-listbox"${
			rotulo ? ` aria-label="${esc(rotulo)}"` : ""
		}>
				<span class="truncate">${esc(atual.label)}</span>
				${icone("chevron-down")}
			</button>
			<div id="${id}-popover" data-popover aria-hidden="true">
				<div role="listbox" id="${id}-listbox" aria-orientation="vertical" aria-labelledby="${id}-trigger">${opcoes}</div>
			</div>
			<input type="hidden" name="${id}-value" value="${esc(atual.value)}">
		</div>`;
	}

	/* ---- formulário "Editar dados gerais" ---- */

	// `lugar`: o último lugar do Google escolhido (ou o gravado), enquanto o diálogo está aberto.
	const estado = { rascunho: null, lugar: null };
	const enderecoVazio = (texto = "") => ({
		texto,
		cidade: "",
		uf: "",
		place_id: "",
		lat: null,
		lng: null,
		local_atividade: "",
	});
	// Texto mudado depois da escolha = só texto (o lugar do Google não vale mais). Se a pessoa
	// apaga o que digitou a mais e volta ao texto do lugar, o lugar volta junto.
	const enderecoDoTexto = (texto) =>
		estado.lugar && estado.lugar.texto === texto ? { ...estado.lugar } : enderecoVazio(texto);

	function setSwitch(id, ligado) {
		const i = $(`#${id} input`);
		if (i) i.checked = !!ligado;
	}
	const lerSwitch = (id) => {
		const i = $(`#${id} input`);
		return i ? (i.checked ? 1 : 0) : 0;
	};

	function atualizarSwitches() {
		const item = $("#atv-f-cobranca-item");
		if (!item) return;
		const comLista = !!lerSwitch("atv-f-participantes");
		const cobranca = $("#atv-f-cobranca input");
		if (!comLista) cobranca.checked = false;
		cobranca.disabled = !comLista;
		item.classList.toggle("atv-usa--off", !comLista);
	}

	// Modo "endereco": o mesmo formulário, só com Endereço e Nome do lugar à vista. Os outros
	// campos continuam preenchidos com o valor atual, então a prévia só mostra o endereço.
	function aplicarModo(modo) {
		const soEndereco = modo === "endereco";
		$$('[data-grupo="geral"]', passoForm).forEach((el) => {
			el.hidden = soEndereco;
		});
		const titulo = $("#atv-form-titulo");
		if (titulo)
			titulo.textContent = soEndereco
				? titulo.dataset.tituloEndereco
				: titulo.dataset.tituloGeral;
		passoForm.classList.toggle("atv-passo--endereco", soEndereco);
	}

	/* Nome, datas, seções e nível. Quem gere a atividade (papel do calendário ou coordenação)
	   muda tudo pela página; só o tipo do dia fica no /calendario. */
	const temCalendario = () => !!$("#atv-f-ini");

	function preencherCalendario() {
		const nome = $("#atv-f-nome");
		if (nome) {
			nome.value = atv.titulo || "";
			nome.removeAttribute("aria-invalid");
		}
		const ini = $("#atv-f-ini"),
			fim = $("#atv-f-fim");
		if ("value" in ini) ini.value = atv.ini;
		fim.dataset.min = atv.ini;
		if ("value" in fim) fim.value = atv.fim < atv.ini ? atv.ini : atv.fim;
		$("#atv-f-dia-inteiro input").checked = !atv.hi;
		$("#atv-f-hi").value = atv.hi || "09:00";
		$("#atv-f-hf").value = atv.hf || "12:00";
		limitarHorario();
		const nivel = $("#atv-f-nivel");
		if (nivel && "value" in nivel) nivel.value = atv.nivel || "";
		estado.quem = {
			todo_o_grupo: atv.todo_o_grupo ? 1 : 0,
			todo_visita: atv.todo_visita ? 1 : 0,
			secoes: atv.secoes.map((s) => ({ secao: s.secao, visita: s.visita ? 1 : 0 })),
		};
		const todo = $("#atv-f-todo input");
		if (todo) todo.checked = !!estado.quem.todo_o_grupo;
		const erro = $("#atv-f-erro-secoes");
		if (erro) erro.hidden = true;
		atualizarQuem();
	}

	function atualizarQuem() {
		$("#atv-f-horas").hidden = $("#atv-f-dia-inteiro input").checked;
		const chips = $("#atv-f-chips");
		if (!chips) return;
		const q = estado.quem;
		const escolhidas = new Set(q.secoes.map((s) => s.secao));
		const grupos = [];
		for (const s of dados.secoes) {
			const rotulo = s.ramo || (s.secao === "Diretoria" ? "Adultos" : "Outras");
			let g = grupos.find((x) => x.rotulo === rotulo);
			if (!g) grupos.push((g = { rotulo, itens: [] }));
			g.itens.push(s);
		}
		chips.innerHTML = grupos
			.map(
				(g) =>
					`<div class="atv-chips__linha"><span>${esc(g.rotulo)}</span><div>${g.itens
						.map(
							(s) =>
								`<button type="button" class="atv-chip" data-secao-chip="${esc(
									s.secao
								)}" aria-pressed="${escolhidas.has(
									s.secao
								)}"><span class="atv-bolinha" style="--cor:${corDoRamo(
									s.ramo_slug
								)}"></span>${esc(s.secao)}${icone("check")}</button>`
						)
						.join("")}</div></div>`
			)
			.join("");
		chips.classList.toggle("atv-chips--off", !!q.todo_o_grupo);
		const bloco = $("#atv-f-visitas-bloco");
		if (!bloco) return;
		const comVisitas = !!(q.todo_o_grupo || q.secoes.length);
		bloco.hidden = !comVisitas;
		$("#atv-f-visitas").innerHTML = !comVisitas
			? ""
			: q.todo_o_grupo
			? `<label class="label atv-visita"><input type="checkbox" class="input" data-visita="todo" ${
					q.todo_visita ? "checked" : ""
			  }>Todo o grupo recebe novas famílias</label>`
			: q.secoes
					.map(
						(s, i) =>
							`<label class="label atv-visita"><input type="checkbox" class="input" data-visita="${i}" ${
								s.visita ? "checked" : ""
							}>${esc(s.secao)}</label>`
					)
					.join("");
	}

	// Término nunca antes do início; no mesmo dia, o horário final não fica antes do inicial.
	function limitarData() {
		const ini = $("#atv-f-ini"),
			fim = $("#atv-f-fim");
		const diaIni = String(ini.value || "").slice(0, 10);
		if (!diaIni) return;
		fim.dataset.min = diaIni;
		const diaFim = String(fim.value || "").slice(0, 10);
		fim.value = !diaFim || diaFim < diaIni ? diaIni : diaFim;
		limitarHorario();
	}

	function limitarHorario() {
		const hi = $("#atv-f-hi"),
			hf = $("#atv-f-hf");
		const mesmoDia =
			String($("#atv-f-ini").value || "").slice(0, 10) ===
			String($("#atv-f-fim").value || "").slice(0, 10);
		const inicio = hi.value || "";
		if (mesmoDia && inicio) {
			hf.dataset.min = inicio;
			if (hf.value && hf.value < inicio) hf.value = inicio;
		} else delete hf.dataset.min;
	}

	function lerCalendario() {
		const q = estado.quem;
		const diaInteiro = $("#atv-f-dia-inteiro input").checked;
		const ini = String($("#atv-f-ini").value || atv.ini).slice(0, 10);
		const fim = String($("#atv-f-fim").value || atv.fim).slice(0, 10);
		const nome = $("#atv-f-nome");
		const nivel = $("#atv-f-nivel");
		const todo = $("#atv-f-todo input");
		const todoDoGrupo = todo ? (todo.checked ? 1 : 0) : atv.todo_o_grupo;
		return {
			titulo: nome ? nome.value.trim() : atv.titulo,
			ini,
			fim: fim < ini ? ini : fim,
			dia_inteiro: diaInteiro ? 1 : 0,
			hi: diaInteiro ? "00:00" : $("#atv-f-hi").value || "09:00",
			hf: diaInteiro ? "23:59" : $("#atv-f-hf").value || "12:00",
			nivel: nivel ? nivel.value || "" : atv.nivel,
			todo_o_grupo: todoDoGrupo,
			todo_visita: todoDoGrupo && q.todo_visita ? 1 : 0,
			secoes: todoDoGrupo
				? []
				: q.secoes.map((s) => ({ secao: s.secao, visita: s.visita ? 1 : 0 })),
		};
	}

	// O servidor também recusa; aqui é só para apontar o campo antes da prévia.
	function conferirCalendario(campos) {
		const nome = $("#atv-f-nome");
		if (nome && !campos.titulo) {
			nome.setAttribute("aria-invalid", "true");
			nome.focus();
			return false;
		}
		const erro = $("#atv-f-erro-secoes");
		if (erro && !campos.todo_o_grupo && !campos.secoes.length) {
			erro.hidden = false;
			erro.scrollIntoView({ block: "nearest" });
			return false;
		}
		return true;
	}

	function marcarPublico(valor) {
		$$("#atv-f-publico [data-publico]").forEach((b) =>
			b.setAttribute("aria-pressed", String(b.dataset.publico === (valor || "Jovens")))
		);
	}

	function abrirForm({ foco, cobranca, modo } = {}) {
		if (!dlg) return;
		aplicarModo(modo);
		const e = atv.endereco || {};
		const salvo = dados.local_salvo;
		estado.lugar =
			e.place_id || atv.local_atividade
				? {
						...e,
						local_atividade: atv.local_atividade || "",
						local_nome: salvo && salvo.name === atv.local_atividade ? salvo.nome : "",
				  }
				: null;
		estado.rascunho = {
			endereco: estado.lugar ? { ...estado.lugar } : enderecoVazio(e.texto || ""),
		};
		const campo = $("#atv-f-endereco");
		if (campo) campo.value = e.texto || "";
		const local = $("#atv-f-local");
		if (local) local.value = atv.local || "";
		const ponto = $("#atv-f-ponto");
		if (ponto) ponto.value = atv.ponto_de_encontro || "";
		$("#atv-f-descricao").value = atv.descricao || "";
		const coord = $("#atv-f-coord");
		if (coord && "value" in coord) coord.value = atv.coordenadores.map((c) => c.associado);
		marcarPublico(atv.publico);
		if (temCalendario()) preencherCalendario();
		setSwitch("atv-f-participantes", atv.tem_participantes || cobranca);
		setSwitch("atv-f-cobranca", atv.tem_cobranca || cobranca);
		atualizarSwitches();
		mostrarEnderecoEscolhido();
		abrirPasso("form");
		const alvo =
			foco === "coordenacao"
				? $("#atv-f-coord button, #atv-f-coord [role=combobox]")
				: foco === "cobranca"
				? $("#atv-f-cobranca input")
				: campo || $("#atv-f-descricao");
		if (alvo) setTimeout(() => alvo.focus(), 40);
	}

	function lerForm() {
		const r = estado.rascunho;
		const campo = $("#atv-f-endereco");
		const dadosForm = { descricao: $("#atv-f-descricao").value.trim() };
		if (campo) {
			const texto = campo.value.trim();
			if (r.endereco.texto !== texto) r.endereco = enderecoDoTexto(texto);
			dadosForm.endereco = r.endereco;
			dadosForm.local = $("#atv-f-local").value.trim();
			dadosForm.ponto_de_encontro = $("#atv-f-ponto").value.trim();
			const coord = $("#atv-f-coord");
			const v = coord && "value" in coord ? coord.value : [];
			dadosForm.coordenadores = Array.isArray(v) ? v : v ? [v] : [];
		}
		if (temCalendario()) Object.assign(dadosForm, lerCalendario());
		const publico = $("#atv-f-publico [aria-pressed=true]");
		if (publico) dadosForm.publico = publico.dataset.publico;
		if ($("#atv-f-participantes")) {
			dadosForm.tem_participantes = lerSwitch("atv-f-participantes");
			dadosForm.tem_cobranca = lerSwitch("atv-f-cobranca");
		}
		return dadosForm;
	}

	// Manda a atividade inteira (o servidor regrava tudo). Do coordenador, o servidor ignora
	// só o tipo do dia.
	function paraOServidor(campos) {
		return {
			name: atv.name,
			tipo: atv.tipo,
			titulo: atv.titulo,
			ini: atv.ini,
			fim: atv.fim,
			dia_inteiro: atv.hi ? 0 : 1,
			hi: atv.hi || "00:00",
			hf: atv.hf || "23:59",
			local: atv.local,
			nivel: atv.nivel,
			publico: atv.publico,
			todo_o_grupo: atv.todo_o_grupo,
			todo_visita: atv.todo_visita,
			secoes: atv.secoes.map((s) => ({ secao: s.secao, visita: s.visita ? 1 : 0 })),
			...campos,
		};
	}

	async function revisar(botao) {
		fecharSugestoes();
		const campos = lerForm();
		if (temCalendario() && !conferirCalendario(campos)) return;
		estado.enviar = paraOServidor(campos);
		botao.disabled = true;
		const resp = await chamar("gris.api.calendario.atividades.salvar_atividade", {
			dados: estado.enviar,
			previa: 1,
			versao: atv.versao,
		});
		botao.disabled = false;
		if (!resp.ok) return mostrarFalha(resp);
		abrirConfirmar(resp.dados.plano, resp.dados.sem_mudanca);
	}

	function mostrarFalha(resp) {
		if (resp.tipo === "TimestampMismatchError") return abrirConflito(resp.erro);
		aviso("error", resp.erro);
	}

	function abrirConflito(texto) {
		passoDinamico.innerHTML = `
			${cabecalho("Esta atividade mudou")}
			<section>${caixaAviso(
				"perigo",
				"triangle-alert",
				`<b>${esc(
					texto
				)}</b> Ninguém sobrescreve o trabalho do outro: recarregue e refaça a sua alteração.`
			)}</section>
			<footer>
				<button type="button" class="btn-outline" data-acao="fechar">Fechar</button>
				<button type="button" class="btn-primary" data-acao="recarregar" data-foco>${icone(
					"refresh-cw"
				)} Recarregar a página</button>
			</footer>`;
		abrirPasso("dinamico");
	}

	function abrirConfirmar(plano, semMudanca) {
		const mudancas = plano.mudancas.length
			? `<div class="atv-bloco"><h3>O que muda</h3><dl class="atv-diff">${plano.mudancas
					.map(
						(m) =>
							`<div><dt>${esc(m.rotulo)}</dt><dd><s>${esc(
								m.antes
							)}</s><span aria-label="passa para"> → </span><strong>${esc(
								m.depois
							)}</strong></dd></div>`
					)
					.join("")}</dl></div>`
			: "";
		// O servidor chama o grupo inteiro de "Todo o grupo", como uma seção.
		const grupo = plano.todo_o_grupo
			? "Passa a ser todo o grupo"
			: "Deixa de ser todo o grupo";
		const linhaDaSecao = (s, verbo) => (s === "Todo o grupo" ? grupo : `${s} ${verbo}`);
		const linhasDeQuem = [
			...plano.secoes_incluidas.map((s) => linhaDaSecao(s, "entra")),
			...plano.secoes_removidas.map((s) => linhaDaSecao(s, "sai")),
			...plano.visitas_incluidas.map((s) => `${s} passa a receber visitas`),
			...plano.visitas_removidas.map((s) => `${s} deixa de receber visitas`),
		];
		const quem = linhasDeQuem.length
			? `<div class="atv-bloco"><h3>Quem participa</h3><ul class="atv-quem-muda">${linhasDeQuem
					.map((t) => `<li>${esc(t)}</li>`)
					.join("")}</ul></div>`
			: "";
		passoDinamico.innerHTML = `
			${cabecalho(
				"Confirmar alteração",
				"Nada muda até você confirmar.",
				`<div class="atv-etapas" aria-hidden="true"><i class="on"></i><i class="on"></i><span>Confirmar</span></div>`
			)}
			<section>
				<div class="atv-resumo"><b>${esc(plano.resumo.titulo)}</b><small>${esc(
			plano.resumo.quando
		)}</small></div>
				${semMudanca ? caixaAviso("info", "info", "Você não mudou nada. Volte e edite, ou feche.") : ""}
				${mudancas}
				${quem}
				${plano.avisos
					.filter((a) => a.tipo !== "feriado")
					.map((a) => caixaAviso("atencao", "triangle-alert", esc(a.texto)))
					.join("")}
				${
					semMudanca || plano.avisa_metodos === false
						? ""
						: caixaAviso(
								"info",
								"message-circle",
								"A equipe de Métodos recebe um aviso no WhatsApp com o que mudou."
						  )
				}
			</section>
			<footer>
				<button type="button" class="btn-outline atv-esquerda" data-acao="voltar-form">${icone(
					"chevron-left"
				)} Voltar e editar</button>
				<button type="button" class="btn-primary" data-acao="confirmar" ${
					semMudanca ? "disabled" : "data-foco"
				}>${icone("check")} Confirmar alteração</button>
			</footer>`;
		abrirPasso("dinamico");
	}

	async function confirmar(botao) {
		botao.disabled = true;
		const resp = await chamar("gris.api.calendario.atividades.salvar_atividade", {
			dados: estado.enviar,
			previa: 0,
			versao: atv.versao,
		});
		if (!resp.ok) {
			botao.disabled = false;
			return mostrarFalha(resp);
		}
		try {
			sessionStorage.setItem("atv-salvo", "1");
		} catch (_) {
			/* sem sessionStorage: só não mostra o aviso */
		}
		window.location.reload();
	}

	/* ---- endereço: locais salvos e sugestões do Google (módulo compartilhado) ---- */

	const campoEndereco = $("#atv-f-endereco");
	const listaEnderecos = $("#atv-f-endereco-lista");

	function mostrarEnderecoEscolhido() {
		const alvo = $("#atv-f-endereco-escolhido");
		if (!alvo) return;
		const e = estado.rascunho && estado.rascunho.endereco;
		const noMapa = !!(e && e.place_id && e.lat !== null && e.lat !== undefined);
		const local = e && e.local_atividade;
		alvo.hidden = !noMapa && !local;
		if (local)
			alvo.innerHTML = `${icone("bookmark")}<span>Local salvo: <b>${esc(
				e.local_nome || "local de atividade"
			)}</b>${
				noMapa ? " · no mapa" : ""
			}. A distância da sede é calculada ao salvar.</span>`;
		else
			alvo.innerHTML = noMapa
				? `${icone("map-pin-check")}<span>No mapa${
						e.cidade ? ` · ${esc([e.cidade, e.uf].filter(Boolean).join(" – "))}` : ""
				  }. A distância da sede é calculada ao salvar.</span>`
				: "";
	}

	const endereco =
		listaEnderecos && window.GrisEndereco
			? window.GrisEndereco.montar({
					campo: campoEndereco,
					lista: listaEnderecos,
					rolavel: dlg,
					caixa: dlg && $(".atv-dlg__caixa", dlg),
					google: !!dados.busca_de_endereco,
					locais: !!dados.locais_no_endereco,
					aviso,
					aoDigitar(texto) {
						if (!estado.rascunho) return;
						estado.rascunho.endereco = enderecoDoTexto(texto);
						mostrarEnderecoEscolhido();
					},
					aoEscolher(l) {
						estado.lugar = {
							texto: l.texto,
							cidade: l.cidade,
							uf: l.uf,
							place_id: l.place_id,
							lat: l.lat,
							lng: l.lng,
							local_atividade: l.local_atividade || "",
							local_nome: l.local_atividade ? l.nome : "",
						};
						estado.rascunho.endereco = { ...estado.lugar };
						// Local salvo dá nome ao lugar; do Google, só se o campo estiver vazio.
						const local = $("#atv-f-local");
						if (local && l.nome && (l.local_atividade || !local.value.trim()))
							local.value = l.nome.slice(0, 140);
						mostrarEnderecoEscolhido();
					},
			  })
			: null;
	const fecharSugestoes = () => endereco && endereco.fechar();

	if (dlg) {
		dlg.addEventListener("close", fecharSugestoes);
		// Esc com a lista de sugestões ou um select aberto fecha só ela, não o diálogo.
		dlg.addEventListener("cancel", (ev) => {
			if (endereco && endereco.aberta()) {
				ev.preventDefault();
				fecharSugestoes();
				campoEndereco.focus();
			}
		});
		dlg.addEventListener("change", (ev) => {
			if (ev.target.closest("#atv-f-participantes")) atualizarSwitches();
		});
	}

	/* ---- "Salvar como local": o endereço da atividade vira um Local de Atividade ---- */

	function abrirSalvarComoLocal() {
		const sugestao = atv.local || atv.titulo || "";
		passoDinamico.innerHTML = `
			${cabecalho(
				"Salvar como local",
				"O endereço desta atividade vira um local de atividade, com contatos e visitas técnicas."
			)}
			<section>
				<div class="grid gap-2">
					<label class="label" for="atv-l-nome">Nome do local</label>
					<input type="text" id="atv-l-nome" class="input" maxlength="140" value="${esc(
						sugestao
					)}" data-foco>
				</div>
				<div class="grid gap-2">
					<span class="label" id="atv-l-tipo-rotulo">Tipo</span>
					<div class="atv-segmento atv-segmento--cheio" role="group" aria-labelledby="atv-l-tipo-rotulo">
						<button type="button" data-tipo-local="Particular" aria-pressed="false">Particular</button>
						<button type="button" data-tipo-local="Público" aria-pressed="false">Público</button>
					</div>
				</div>
				<p class="atv-ajuda">${icone("map-pin")}<span>${esc(atv.endereco.texto)}</span></p>
			</section>
			<footer>
				<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
				<button type="button" class="btn-primary" data-acao="confirmar-salvar-local">${icone(
					"bookmark-plus"
				)} Salvar local</button>
			</footer>`;
		abrirPasso("dinamico");
	}

	async function salvarComoLocal(botao) {
		const nome = $("#atv-l-nome").value.trim();
		if (!nome) {
			$("#atv-l-nome").focus();
			return aviso("error", "Dê um nome ao local.");
		}
		const tipo = $("[data-tipo-local][aria-pressed=true]", passoDinamico);
		botao.disabled = true;
		const resp = await chamar("gris.api.atividades.locais.salvar_como_local", {
			atividade: atv.name,
			nome,
			tipo: tipo ? tipo.dataset.tipoLocal : "",
		});
		botao.disabled = false;
		if (!resp.ok) return aviso("error", resp.erro);
		if (!resp.dados.ok) return aviso("error", resp.dados.mensagem);
		try {
			sessionStorage.setItem("atv-local-salvo", "1");
		} catch (_) {
			/* sem sessionStorage: só não mostra o aviso */
		}
		window.location.reload();
	}

	if (passoDinamico)
		passoDinamico.addEventListener("click", (ev) => {
			const b = ev.target.closest("[data-tipo-local]");
			if (!b) return;
			$$("[data-tipo-local]", passoDinamico).forEach((x) =>
				x.setAttribute(
					"aria-pressed",
					String(x === b && x.getAttribute("aria-pressed") !== "true")
				)
			);
		});

	/* ---------------------------------------------------------------- participantes */

	const participantes = (() => {
		const painel = $("#atv-participantes");
		const st = {
			carregado: false,
			carregando: false,
			lista: [],
			resumo: null,
			categorias: [],
			filtroCategoria: "",
			filtroStatus: "",
			soNaoAutorizados: false,
			busca: "",
			verRemovidos: false,
			escolhido: null,
			categoriaEscolhida: "",
		};
		const podeGerir = !!dados.pode_gerir;
		const comCobranca = !!atv.tem_cobranca;
		// Ordem do filtro. "Cancelado" é de quem foi removido, e removido não entra no filtro.
		const STATUS_DO_FILTRO = ["Não liberado", "Aguardando", "Pago", "Isento"];
		const STATUS_CLASSE = {
			Pago: "ok",
			Aguardando: "atencao",
			Isento: "violeta",
			Cancelado: "perigo",
		};
		const statusSeguro = (s) =>
			Object.prototype.hasOwnProperty.call(STATUS_CLASSE, s) ? STATUS_CLASSE[s] : "neutro";

		const iniciais = (nome) =>
			String(nome || "?")
				.split(/\s+/)
				.filter(Boolean)
				.slice(0, 2)
				.map((p) => p[0])
				.join("")
				.toUpperCase();

		async function carregar(forcar = false) {
			if (!painel || st.carregando || (st.carregado && !forcar)) return;
			st.carregando = true;
			const r = await consultar(`${M}listar_participantes`, { atividade: atv.name });
			st.carregando = false;
			if (!r.ok) {
				painel.innerHTML = `<section class="card atv-card">${caixaAviso(
					"perigo",
					"triangle-alert",
					`${esc(
						r.erro
					)} <button type="button" class="atv-link" data-acao="recarregar-lista">Tentar de novo</button>`
				)}</section>`;
				return;
			}
			st.carregado = true;
			st.lista = r.dados.participantes;
			st.resumo = r.dados.resumo;
			st.ultimoDia = r.dados.ultimo_dia;
			st.categorias = r.dados.categorias;
			st.cobranca = r.dados.cobranca || null;
			atualizarContagens();
			if (!st.lista.length) return desenharVazio();
			desenhar();
		}

		function atualizarContagens() {
			const n = st.resumo ? st.resumo.total : 0;
			const marca = $("#atv-aba-n");
			if (marca) marca.textContent = n || "";
			else if (n) {
				const tab = $("#atv-aba-participantes");
				if (tab)
					tab.insertAdjacentHTML(
						"beforeend",
						`<span class="atv-aba__n" id="atv-aba-n">${n}</span>`
					);
			}
		}

		async function desenharVazio() {
			painel.innerHTML = `<section class="card atv-card"><p class="atv-vazio-texto">Contando quem entra…</p></section>`;
			let previa = null;
			if (podeGerir) {
				const r = await chamar(`${M}gerar_participantes`, {
					atividade: atv.name,
					previa: 1,
				});
				previa = r.ok ? r.dados : null;
			}
			const paraAdultos = atv.publico === "Adultos";
			const onde = paraAdultos
				? "no grupo"
				: atv.todo_o_grupo
				? "em todo o grupo"
				: `em ${atv.secoes.map((s) => s.secao).join(", ")}`;
			const quantos = !previa
				? esc(onde)
				: paraAdultos
				? `<b>${plural(previa.adultos, "adulto", "adultos")}</b> ${esc(onde)}`
				: `<b>${plural(previa.jovens, "jovem", "jovens")}</b> e <b>${plural(
						previa.adultos,
						"adulto",
						"adultos"
				  )}</b> ${esc(onde)}`;
			const zeradas = previa ? previa.secoes.filter((s) => !s.membros) : [];
			painel.innerHTML = `<section class="card atv-card">
				<section class="empty atv-vazio">
					<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-idea.png" alt="" class="empty-image empty-image--md"></div>
					<h2>Montar a lista de participantes</h2>
					<p>${
						podeGerir
							? `O Gris busca os ${paraAdultos ? "adultos" : "associados"} ativos ${
									paraAdultos
										? "do grupo, com ou sem seção"
										: "das seções da atividade"
							  }: ${quantos}. Depois você remove quem não vai e inclui quem faltar.`
							: "A coordenação ainda não montou a lista desta atividade."
					}</p>
					${
						paraAdultos && podeGerir
							? caixaAviso(
									"info",
									"users-round",
									"Atividade para adultos: jovens não entram na lista, nem os responsáveis deles. Se precisar de alguém, use Adicionar pessoa."
							  )
							: ""
					}
					${
						zeradas.length
							? caixaAviso(
									"atencao",
									"circle-alert",
									`Nenhum membro ativo encontrado em ${esc(
										zeradas.map((s) => s.secao).join(", ")
									)}. Confira se o nome da seção é o mesmo do cadastro dos associados.`
							  )
							: ""
					}
					${
						podeGerir
							? `<div class="empty-actions">
						<button type="button" class="btn-primary" data-acao="gerar" ${
							previa && !previa.novos ? "disabled" : ""
						}>${icone("users")} Gerar lista</button>
						<button type="button" class="btn-outline" data-acao="adicionar">${icone(
							"user-plus"
						)} Adicionar pessoa</button>
					</div>`
							: ""
					}
				</section>
			</section>`;
		}

		const contaCategoria = (cat) =>
			st.lista.filter((p) => !p.removido && p.categoria === cat).length;

		function filtrados() {
			const busca = semAcento(st.busca.trim());
			return st.lista.filter(
				(p) =>
					!p.removido &&
					(!st.filtroCategoria || p.categoria === st.filtroCategoria) &&
					(!st.filtroStatus || p.status_pagamento === st.filtroStatus) &&
					(!st.soNaoAutorizados || !p.autorizado) &&
					(!busca || semAcento(`${p.nome} ${p.secao}`).includes(busca))
			);
		}

		const subtitulo = (p, ...extra) =>
			[
				p.secao,
				...extra,
				p.adulto ? "adulto" : "jovem",
				p.origem === "Manual" ? "incluído à mão" : "",
			]
				.filter(Boolean)
				.join(" · ");

		// "Equipe responsável" (o campo `acompanha`): adultos que respondem pelos jovens e
		// entram no plano de segurança com telefone. Jovem nunca é da equipe.
		function celEquipe(p) {
			if (!p.adulto) return `<span class="atv-mudo">—</span>`;
			if (!podeGerir)
				return p.acompanha ? "Na equipe" : `<span class="atv-mudo">Fora da equipe</span>`;
			return `<label class="atv-acompanha"><input type="checkbox" class="input" data-acompanha="${esc(
				p.name
			)}" ${p.acompanha ? "checked" : ""} aria-label="${esc(
				`${p.nome} na equipe responsável`
			)}"><span>Na equipe</span></label>`;
		}

		const REGISTRO_CLASSE = {
			cobre: "ok",
			vence_antes: "atencao",
			vencido: "perigo",
			sem_validade: "perigo",
			nao_se_aplica: "neutro",
		};
		const REGISTRO_ICONE = {
			cobre: "circle-check",
			vence_antes: "triangle-alert",
			vencido: "circle-x",
			sem_validade: "circle-question-mark",
			nao_se_aplica: "minus",
		};
		function celRegistro(p) {
			const r = p.registro || {};
			const classe = Object.prototype.hasOwnProperty.call(REGISTRO_CLASSE, r.estado)
				? REGISTRO_CLASSE[r.estado]
				: "neutro";
			const nomeIcone = Object.prototype.hasOwnProperty.call(REGISTRO_ICONE, r.estado)
				? REGISTRO_ICONE[r.estado]
				: "minus";
			return `<span class="atv-registro atv-registro--${classe}">${icone(nomeIcone)}${esc(
				r.texto || "—"
			)}</span>`;
		}
		const celAutorizado = (p) =>
			p.autorizado
				? `<span class="atv-autorizado">${icone("check")}Sim</span>`
				: `<span class="atv-status atv-status--perigo">${icone("ban")}Não</span>`;

		// Valor que a pessoa paga; o ajuste (isento, reduzido) aparece embaixo.
		function celValor(p) {
			if (!st.cobranca) return `<span class="atv-mudo">—</span>`;
			const nota =
				p.ajuste === "Isento"
					? "isento"
					: p.ajuste === "Reduzido"
					? `reduzido, de ${moeda(p.valor_categoria)}`
					: "";
			return `<span class="pg-valor">${esc(moeda(p.valor_final))}${
				nota ? `<small>${esc(nota)}</small>` : ""
			}</span>`;
		}
		const podeAjustar = (p) =>
			!!(st.cobranca && st.cobranca.pode_ajustar) &&
			p.status_pagamento !== "Pago" &&
			!p.removido;
		const botaoAjustar = (p) =>
			podeAjustar(p)
				? `<button type="button" class="btn-icon-ghost" data-pg-ajustar="${esc(
						p.name
				  )}" aria-label="${esc(
						`Isenção ou valor reduzido de ${p.nome}`
				  )}" title="Isenção ou valor reduzido">${icone("badge-percent")}</button>`
				: "";

		// RF-48: reenviar o link só faz sentido com a janela aberta e a pessoa aguardando.
		const podeReenviar = (p) =>
			!!(st.cobranca && st.cobranca.pode_reenviar) && p.status_pagamento === "Aguardando";
		const botaoReenviar = (p) =>
			podeReenviar(p)
				? `<button type="button" class="btn-icon-ghost" data-part-reenviar="${esc(
						p.name
				  )}" aria-label="${esc(
						`Reenviar o link de pagamento de ${p.nome}`
				  )}" title="Reenviar link de pagamento">${icone("send")}</button>`
				: "";

		function acoes(p) {
			if (!podeGerir) return "";
			const pago = p.status_pagamento === "Pago";
			return `${botaoReenviar(p)}${botaoAjustar(
				p
			)}<button type="button" class="btn-icon-ghost" data-remover="${esc(p.name)}" ${
				pago ? 'aria-disabled="true"' : ""
			} aria-label="${esc(
				pago
					? `${p.nome} já pagou: não pode ser removido`
					: `Remover ${p.nome} da atividade`
			)}" title="${
				pago ? "Quem já pagou não sai por aqui" : "Remover da atividade"
			}">${icone("user-minus")}</button>`;
		}

		function linhaTabela(p) {
			return `<tr>
				<td><span class="atv-quem"><span class="atv-avatar" aria-hidden="true">${esc(
					iniciais(p.nome)
				)}</span><span><b>${esc(p.nome)}</b><small>${esc(
				subtitulo(p)
			)}</small></span></span></td>
				<td>${esc(p.categoria)}</td>
				<td>${celRegistro(p)}</td>
				<td>${celAutorizado(p)}</td>
				<td>${celEquipe(p)}</td>
				${
					comCobranca
						? `<td><span class="pg-pagamento"><span class="atv-status atv-status--${statusSeguro(
								p.status_pagamento
						  )}">${esc(p.status_pagamento)}</span>${celValor(p)}</span></td>`
						: ""
				}
				<td class="atv-tabela__acoes">${acoes(p)}</td>
			</tr>`;
		}

		function linhaLista(p) {
			const sub = subtitulo(p, p.categoria);
			const tag = podeGerir ? "button" : "div";
			return `<li><${tag} ${
				podeGerir ? `type="button" data-folha="${esc(p.name)}"` : ""
			} class="atv-pessoa">
				<span class="atv-avatar" aria-hidden="true">${esc(iniciais(p.nome))}</span>
				<span class="atv-pessoa__texto"><b>${esc(p.nome)}</b><small>${esc(sub)}${
				p.adulto && !p.acompanha ? " · fora da equipe" : ""
			}</small>${
				p.autorizado
					? ""
					: `<span class="atv-pessoa__alerta">${icone("ban")}Não autorizado · ${esc(
							(p.registro && p.registro.texto) || ""
					  )}</span>`
			}</span>
				${
					comCobranca
						? `<span class="atv-status atv-status--${statusSeguro(
								p.status_pagamento
						  )}">${esc(p.status_pagamento)}</span>`
						: podeGerir
						? icone("ellipsis-vertical")
						: ""
				}
			</${tag}></li>`;
		}

		function linhaRemovido(p) {
			return `<li class="atv-removido">
				<span class="atv-pessoa__texto"><b>${esc(p.nome)}</b><small>${esc(
				[p.categoria, p.motivo_remocao && `motivo: ${p.motivo_remocao}`]
					.filter(Boolean)
					.join(" · ")
			)}</small></span>
				${
					podeGerir
						? `<button type="button" class="btn-sm-ghost" data-reincluir="${esc(
								p.name
						  )}">${icone("undo-2")} Incluir de novo</button>`
						: ""
				}
			</li>`;
		}

		function linhaDeDinheiro() {
			const c = st.cobranca;
			if (!c || !c.resumo) return "";
			const r = c.resumo;
			// Antes da abertura ainda não há o que receber: só o previsto.
			const aberta = !["Rascunho", "Agendado"].includes(c.status);
			const partes = [
				aberta
					? `<b>${esc(moeda(r.arrecadado))}</b> recebidos de ${esc(
							moeda(r.previsto)
					  )} previstos`
					: `<b>${esc(moeda(r.previsto))}</b> previstos (cobrança ${
							c.status === "Agendado" ? "agendada" : "em rascunho"
					  })`,
				aberta ? plural(r.pagos, "pago", "pagos") : "",
				r.isentos ? plural(r.isentos, "isento", "isentos") : "",
				r.reduzidos ? plural(r.reduzidos, "reduzido", "reduzidos") : "",
			].filter(Boolean);
			return `<p class="atv-ajuda atv-ajuda--bloco">${icone("wallet")}<span>${partes.join(
				" · "
			)}${
				$("#atv-aba-pagamentos")
					? ` · <button type="button" class="atv-link" data-ir-aba="pagamentos">Ver pagamentos</button>`
					: ""
			}</span></p>`;
		}

		function desenhar() {
			const r = st.resumo;
			const lista = filtrados();
			const removidos = st.lista.filter((p) => p.removido);
			const categorias = st.categorias.filter((c) => contaCategoria(c));
			const acompanham = st.lista.filter(
				(p) => !p.removido && p.adulto && p.acompanha
			).length;
			const origem =
				atv.publico === "Adultos"
					? "adultos do grupo"
					: atv.todo_o_grupo
					? "todo o grupo"
					: atv.secoes.map((s) => s.secao).join(", ");
			const filtrosCategoria = [{ c: "", rotulo: "Todos", n: r.total }]
				.concat(categorias.map((c) => ({ c, rotulo: c, n: contaCategoria(c) })))
				.map(
					(f) =>
						`<button type="button" data-categoria="${esc(f.c)}" aria-pressed="${
							st.filtroCategoria === f.c
						}">${esc(f.rotulo)} <span>${f.n}</span></button>`
				)
				.join("");
			const status = comCobranca
				? selectBasecoat(
						"atv-part-status",
						[{ value: "", label: "Todos os pagamentos" }].concat(
							STATUS_DO_FILTRO.map((s) => ({
								value: s,
								label: `${s} (${r.por_status[s] || 0})`,
							}))
						),
						st.filtroStatus,
						{ classe: "atv-filtro-status", rotulo: "Filtrar por status de pagamento" }
				  )
				: "";
			const naoAutorizados = r.nao_autorizados || 0;
			const avisoRegistro = naoAutorizados
				? caixaAviso(
						"atencao",
						"triangle-alert",
						`<b>${plural(
							naoAutorizados,
							"pessoa não está autorizada",
							"pessoas não estão autorizadas"
						)} a participar:</b> o registro escoteiro não fica ativo até o último dia da atividade (${esc(
							dataCurta(st.ultimoDia)
						)}). Renovação pela diretoria do grupo.
						<button type="button" class="atv-link" data-acao="so-nao-autorizados" aria-pressed="${
							st.soNaoAutorizados
						}">${st.soNaoAutorizados ? "Mostrar todos" : "Ver quem"}</button>`
				  )
				: "";
			painel.innerHTML = `
				<section class="card atv-card atv-resumo-lista" aria-label="Resumo da lista">
					<dl class="atv-resumo-lista__numeros">
						<div><dt>Na lista</dt><dd>${r.total}</dd></div>
						<div><dt>Jovens</dt><dd>${r.jovens}</dd></div>
						<div><dt>Adultos</dt><dd>${r.adultos}</dd></div>
						<div><dt>Equipe responsável</dt><dd>${acompanham}</dd></div>
					</dl>
					${linhaDeDinheiro()}
				</section>
				<section class="card atv-card" aria-labelledby="atv-part-titulo">
					<header class="atv-card__cabeca">
						<span class="atv-card__icone" aria-hidden="true">${icone("users")}</span>
						<div>
							<h2 id="atv-part-titulo">Participantes</h2>
							<p>Das seções ${esc(origem)}, mais quem foi incluído à mão.</p>
						</div>
						${
							podeGerir
								? `<div class="atv-card__acoes">
							<button type="button" class="btn-sm-ghost" data-acao="atualizar">${icone(
								"refresh-cw"
							)} Atualizar a partir das seções</button>
							<button type="button" class="btn-sm-primary" data-acao="adicionar">${icone(
								"user-plus"
							)} Adicionar pessoa</button>
						</div>`
								: ""
						}
					</header>
					<div class="atv-filtros">
						<div class="atv-segmento" role="group" aria-label="Filtrar por categoria">${filtrosCategoria}</div>
						${status}
						<label class="atv-busca">${icone(
							"search"
						)}<input type="search" class="input" id="atv-part-busca" placeholder="Buscar pessoa" aria-label="Buscar pessoa na lista" value="${esc(
				st.busca
			)}" autocomplete="off"></label>
					</div>
					${avisoRegistro}
					${
						lista.length
							? `<div class="atv-tabela-caixa"><table class="table atv-tabela">
						<thead><tr><th scope="col">Pessoa</th><th scope="col">Categoria</th><th scope="col">Registro</th><th scope="col">Autorizado a participar</th><th scope="col">Equipe responsável</th>${
							comCobranca ? `<th scope="col">Pagamento</th>` : ""
						}<th scope="col"><span class="atv-oculto">Ações</span></th></tr></thead>
						<tbody>${lista.map(linhaTabela).join("")}</tbody>
					</table></div>
					<ul class="atv-lista-pessoas">${lista.map(linhaLista).join("")}</ul>
					<p class="atv-ajuda atv-legenda">${icone(
						"info"
					)}<span><b>Equipe responsável</b>: adultos que respondem pelos jovens durante a atividade. Entram no plano de segurança com nome e telefone. Desmarque quem vai só como participante, como um pioneiro maior de idade ou um responsável acompanhando o filho.</span></p>`
							: `<p class="atv-vazio-texto">Ninguém na lista com esses filtros.</p>`
					}
					<p class="atv-rodape">Mostrando ${plural(lista.length, "pessoa", "pessoas")} de ${r.total}${
				removidos.length
					? ` · <button type="button" class="atv-link" data-acao="ver-removidos" aria-expanded="${
							st.verRemovidos
					  }">${plural(removidos.length, "removida", "removidas")} (${
							st.verRemovidos ? "esconder" : "ver"
					  })</button>`
					: ""
			}</p>
					${
						st.verRemovidos && removidos.length
							? `<ul class="atv-removidos" aria-label="Removidos da lista">${removidos
									.map(linhaRemovido)
									.join("")}</ul>`
							: ""
					}
				</section>`;
		}

		/* ---- ações ---- */

		const achar = (nome) => st.lista.find((p) => p.name === nome);

		async function previaGerar(botao) {
			botao.disabled = true;
			const r = await chamar(`${M}gerar_participantes`, { atividade: atv.name, previa: 1 });
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			const p = r.dados;
			const zeradas = p.secoes.filter((s) => !s.membros);
			passoDinamico.innerHTML = `
				${cabecalho(
					p.novos ? "Atualizar a partir das seções" : "A lista já está em dia",
					"Entra só quem falta. Quem foi removido continua fora e quem foi incluído à mão continua na lista."
				)}
				<section>
					${
						p.novos
							? `<div class="atv-resumo"><b>${plural(
									p.novos,
									"pessoa entra",
									"pessoas entram"
							  )} na lista</b><small>${
									atv.publico === "Adultos"
										? "Atividade para adultos: sem jovens e sem responsáveis"
										: `${plural(p.jovens, "jovem", "jovens")} · ${plural(
												p.adultos,
												"adulto",
												"adultos"
										  )}`
							  }</small></div>`
							: caixaAviso(
									"info",
									"circle-check-big",
									"Todos os membros ativos das seções já estão na lista (ou foram removidos de propósito)."
							  )
					}
					${
						zeradas.length
							? caixaAviso(
									"atencao",
									"circle-alert",
									`Nenhum membro ativo encontrado em ${esc(
										zeradas.map((s) => s.secao).join(", ")
									)}.`
							  )
							: ""
					}
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">${
						p.novos ? "Cancelar" : "Fechar"
					}</button>
					${
						p.novos
							? `<button type="button" class="btn-primary" data-acao="confirmar-gerar" data-foco>${icone(
									"users"
							  )} Incluir ${plural(p.novos, "pessoa", "pessoas")}</button>`
							: ""
					}
				</footer>`;
			abrirPasso("dinamico");
		}

		async function gerar(botao) {
			botao.disabled = true;
			const r = await chamar(`${M}gerar_participantes`, { atividade: atv.name, previa: 0 });
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			if (dlg.open) dlg.close();
			aviso(
				"success",
				r.dados.novos
					? `${plural(r.dados.novos, "pessoa incluída", "pessoas incluídas")} na lista.`
					: "A lista já estava em dia."
			);
			await carregar(true);
		}

		function abrirAdicionar() {
			st.escolhido = null;
			st.categoriaEscolhida = "";
			passoDinamico.innerHTML = `
				${cabecalho("Adicionar pessoa", "Associados de qualquer seção ou responsáveis.")}
				<section>
					<div class="grid gap-2">
						<label class="label" for="atv-add-busca">Pessoa</label>
						<label class="atv-busca atv-busca--cheia">${icone(
							"search"
						)}<input type="search" id="atv-add-busca" class="input" placeholder="Digite o nome" autocomplete="off" aria-controls="atv-add-resultados" data-foco></label>
					</div>
					<div id="atv-add-resultados" class="atv-resultados" role="listbox" aria-label="Pessoas encontradas"><p class="atv-nada">Digite ao menos 2 letras.</p></div>
					<div id="atv-add-categoria" hidden></div>
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
					<button type="button" class="btn-primary" data-acao="confirmar-adicionar" disabled>${icone(
						"user-plus"
					)} Adicionar</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		let esperaBusca,
			pedidoBusca = 0;
		async function buscarPessoas(termo) {
			const alvo = $("#atv-add-resultados");
			const meu = ++pedidoBusca;
			if (termo.length < 2) {
				alvo.innerHTML = `<p class="atv-nada">Digite ao menos 2 letras.</p>`;
				return;
			}
			alvo.innerHTML = `<p class="atv-nada">Buscando…</p>`;
			const r = await consultar(`${M}buscar_pessoas`, { atividade: atv.name, termo });
			if (meu !== pedidoBusca) return;
			if (!r.ok) {
				alvo.innerHTML = `<p class="atv-nada">${esc(r.erro)}</p>`;
				return;
			}
			st.resultados = r.dados;
			alvo.innerHTML = r.dados.length
				? r.dados
						.map(
							(p, i) =>
								`<button type="button" class="atv-resultado" role="option" aria-selected="false" data-resultado="${i}" ${
									p.na_lista ? "disabled" : ""
								}><span class="atv-avatar" aria-hidden="true">${esc(
									iniciais(p.nome)
								)}</span><span><b>${esc(p.nome)}</b><small>${esc(p.detalhe)}${
									p.na_lista ? " · já está na lista" : ""
								}</small></span></button>`
						)
						.join("")
				: `<p class="atv-nada">Ninguém com esse nome.</p>`;
		}

		function escolherPessoa(i) {
			const p = st.resultados && st.resultados[i];
			if (!p || p.na_lista) return;
			st.escolhido = p;
			st.categoriaEscolhida = p.categoria;
			$$("#atv-add-resultados [data-resultado]").forEach((b) =>
				b.setAttribute("aria-selected", String(b.dataset.resultado === String(i)))
			);
			desenharCategorias();
			$('[data-acao="confirmar-adicionar"]', passoDinamico).disabled = false;
		}

		function desenharCategorias() {
			const alvo = $("#atv-add-categoria");
			alvo.hidden = false;
			alvo.innerHTML = `<div class="grid gap-2"><span class="label" id="atv-add-cat-rotulo">Categoria</span>
				<div class="atv-segmento atv-segmento--cheio" role="group" aria-labelledby="atv-add-cat-rotulo">${st.categorias
					.map(
						(c) =>
							`<button type="button" data-cat="${esc(c)}" aria-pressed="${
								st.categoriaEscolhida === c
							}">${esc(c)}</button>`
					)
					.join("")}</div></div>`;
		}

		async function adicionar(botao) {
			const p = st.escolhido;
			if (!p) return;
			botao.disabled = true;
			const r = await chamar(`${M}adicionar_participante`, {
				atividade: atv.name,
				tipo_pessoa: p.tipo_pessoa,
				pessoa: p.pessoa,
				categoria: st.categoriaEscolhida,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			dlg.close();
			aviso(
				"success",
				r.dados.voltou ? `${p.nome} voltou para a lista.` : `${p.nome} entrou na lista.`
			);
			await carregar(true);
		}

		function abrirRemover(nome) {
			const p = achar(nome);
			if (!p) return;
			if (p.status_pagamento === "Pago") {
				passoDinamico.innerHTML = `
					${cabecalho(`${esc(p.nome)} já pagou`)}
					<section>${caixaAviso(
						"info",
						"info",
						"Quem já pagou não pode ser removido por aqui. Fale com o financeiro para o estorno; depois o financeiro cancela a participação."
					)}</section>
					<footer><button type="button" class="btn-outline" data-acao="fechar" data-foco>Entendi</button></footer>`;
				return abrirPasso("dinamico");
			}
			st.removendo = p.name;
			passoDinamico.innerHTML = `
				${cabecalho(`Remover ${esc(p.nome)}?`)}
				<section>
					<p>${esc(
						p.nome
					)} sai da lista desta atividade. Você pode incluir de novo depois, e gerar a lista a partir das seções não traz de volta.</p>
					<div class="grid gap-2">
						<label class="label" for="atv-remover-motivo">Motivo <span class="atv-req" aria-hidden="true">*</span></label>
						<textarea id="atv-remover-motivo" class="textarea" rows="2" maxlength="1000" required placeholder="Ex.: não vai poder ir (viagem da família)" data-foco></textarea>
					</div>
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
					<button type="button" class="btn-destructive" data-acao="confirmar-remover">${icone(
						"user-minus"
					)} Remover</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		async function remover(botao) {
			const campo = $("#atv-remover-motivo");
			const motivo = campo.value.trim();
			if (!motivo) {
				campo.setAttribute("aria-invalid", "true");
				campo.focus();
				return aviso("error", "Diga o motivo da remoção.");
			}
			botao.disabled = true;
			const r = await chamar(`${M}remover_participante`, {
				participante: st.removendo,
				motivo,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			const p = achar(st.removendo);
			dlg.close();
			aviso("success", `${p ? p.nome : "A pessoa"} saiu da lista.`);
			await carregar(true);
		}

		async function reincluir(nome, botao) {
			const p = achar(nome);
			if (!p) return;
			botao.disabled = true;
			const r = await chamar(`${M}adicionar_participante`, {
				atividade: atv.name,
				tipo_pessoa: p.tipo_pessoa,
				pessoa: p.pessoa,
				categoria: p.categoria,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			aviso("success", `${p.nome} voltou para a lista.`);
			await carregar(true);
		}

		async function reenviarLink(nome, botao) {
			botao.disabled = true;
			const r = await chamar("gris.api.atividades.mensagens.reenviar_link", {
				participante: nome,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			const d = r.dados || {};
			aviso(d.ok ? "success" : "warning", d.mensagem || "");
		}

		// O diálogo é da aba Pagamentos; ao salvar, a lista vem de novo do servidor.
		function abrirAjuste(nome) {
			const p = achar(nome);
			if (!p || !pagamentos) return;
			pagamentos.abrirAjuste(p, st.cobranca, () => {
				carregar(true);
			});
		}

		async function marcarAcompanha(caixa) {
			const p = achar(caixa.dataset.acompanha);
			caixa.disabled = true;
			const r = await chamar(`${M}marcar_acompanha`, {
				participante: caixa.dataset.acompanha,
				acompanha: caixa.checked ? 1 : 0,
			});
			caixa.disabled = false;
			if (!r.ok) {
				caixa.checked = !caixa.checked;
				return aviso("error", r.erro);
			}
			if (p) p.acompanha = r.dados.acompanha;
			if (caixa.closest(".atv-folha")) return abrirFolha(p.name);
			desenhar();
		}

		// Celular: a linha abre uma folha com as ações daquela pessoa.
		function abrirFolha(nome) {
			const p = achar(nome);
			if (!p) return;
			const pago = p.status_pagamento === "Pago";
			passoDinamico.innerHTML = `
				${cabecalho(esc(p.nome), esc(subtitulo(p, p.categoria, p.telefone)))}
				<section class="atv-folha">
					<dl class="atv-folha__dados">
						<div><dt>Registro</dt><dd>${celRegistro(p)}</dd></div>
						<div><dt>Autorizado a participar</dt><dd>${celAutorizado(p)}</dd></div>
						${comCobranca ? `<div><dt>Valor</dt><dd>${celValor(p)}</dd></div>` : ""}
					</dl>
					${
						p.adulto
							? `<label class="atv-acompanha atv-acompanha--cheio"><input type="checkbox" class="input" data-acompanha="${esc(
									p.name
							  )}" ${
									p.acompanha ? "checked" : ""
							  }><span>Na equipe responsável (responde pelos jovens e entra no plano de segurança)</span></label>`
							: ""
					}
					${
						p.telefone
							? `<a class="btn-outline atv-folha__acao" href="tel:${esc(
									p.telefone.replace(/\s+/g, "")
							  )}">${icone("phone")} Ligar</a>`
							: ""
					}
					${
						podeReenviar(p)
							? `<button type="button" class="btn-outline atv-folha__acao" data-part-reenviar="${esc(
									p.name
							  )}">${icone("send")} Reenviar link de pagamento</button>`
							: ""
					}
					${
						podeAjustar(p)
							? `<button type="button" class="btn-outline atv-folha__acao" data-pg-ajustar="${esc(
									p.name
							  )}">${icone("badge-percent")} Isenção ou valor reduzido</button>`
							: ""
					}
					<button type="button" class="btn-destructive atv-folha__acao" data-remover="${esc(p.name)}" ${
				pago ? 'aria-disabled="true"' : ""
			}>${icone("user-minus")} Remover da atividade</button>
				</section>
				<footer><button type="button" class="btn-outline" data-acao="fechar" data-foco>Fechar</button></footer>`;
			abrirPasso("dinamico");
		}

		if (painel) {
			painel.addEventListener("click", (ev) => {
				const el = ev.target.closest(
					"[data-categoria],[data-remover],[data-reincluir],[data-folha],[data-pg-ajustar],[data-part-reenviar]"
				);
				if (!el) return;
				if (el.dataset.partReenviar) return reenviarLink(el.dataset.partReenviar, el);
				if (el.dataset.pgAjustar) return abrirAjuste(el.dataset.pgAjustar);
				if (el.dataset.categoria !== undefined) {
					st.filtroCategoria = el.dataset.categoria;
					return desenhar();
				}
				if (el.dataset.remover) return abrirRemover(el.dataset.remover);
				if (el.dataset.reincluir) return reincluir(el.dataset.reincluir, el);
				if (el.dataset.folha) return abrirFolha(el.dataset.folha);
			});
			painel.addEventListener("input", (ev) => {
				if (ev.target.id !== "atv-part-busca") return;
				clearTimeout(esperaBusca);
				esperaBusca = setTimeout(() => {
					st.busca = ev.target.value;
					desenhar();
					const campo = $("#atv-part-busca");
					campo.focus();
					campo.setSelectionRange(campo.value.length, campo.value.length);
				}, 200);
			});
			painel.addEventListener("change", (ev) => {
				if (ev.target.id === "atv-part-status") {
					// O select do Basecoat avisa no próprio div, com o valor em `detail`.
					st.filtroStatus = (ev.detail && ev.detail.value) || "";
					desenhar();
					return $("#atv-part-status-trigger").focus();
				}
				if (ev.target.dataset.acompanha) marcarAcompanha(ev.target);
			});
		}
		if (dlg) {
			dlg.addEventListener("input", (ev) => {
				if (ev.target.id !== "atv-add-busca") return;
				clearTimeout(esperaBusca);
				const termo = ev.target.value.trim();
				esperaBusca = setTimeout(() => buscarPessoas(termo), 250);
			});
			dlg.addEventListener("click", (ev) => {
				const el = ev.target.closest(
					"[data-resultado],[data-cat],[data-remover],[data-pg-ajustar],[data-part-reenviar]"
				);
				if (!el || !passoDinamico.contains(el)) return;
				if (el.dataset.partReenviar) return reenviarLink(el.dataset.partReenviar, el);
				if (el.dataset.pgAjustar) return abrirAjuste(el.dataset.pgAjustar);
				if (el.dataset.resultado !== undefined)
					return escolherPessoa(Number(el.dataset.resultado));
				if (el.dataset.cat !== undefined) {
					st.categoriaEscolhida = el.dataset.cat;
					return desenharCategorias();
				}
				if (el.dataset.remover) return abrirRemover(el.dataset.remover);
			});
			dlg.addEventListener("change", (ev) => {
				if (ev.target.dataset.acompanha && passoDinamico.contains(ev.target))
					marcarAcompanha(ev.target);
			});
		}

		return {
			carregar,
			invalidar() {
				st.carregado = false;
			},
			previaGerar,
			gerar,
			abrirAdicionar,
			adicionar,
			remover,
			verRemovidos() {
				st.verRemovidos = !st.verRemovidos;
				desenhar();
			},
			soNaoAutorizados() {
				st.soNaoAutorizados = !st.soNaoAutorizados;
				desenhar();
			},
		};
	})();

	/* ---------------------------------------------------------------- segurança */

	// A aba mora em /assets/gris/js/atividades/seguranca.js; aqui só as utilidades da página.
	// `seguranca` é lido nos cliques das abas, que só acontecem depois desta linha.
	const seguranca =
		window.GrisSeguranca && $("#atv-seguranca")
			? window.GrisSeguranca.criar({
					esc,
					icone,
					$,
					$$,
					chamar,
					consultar,
					aviso,
					caixaAviso,
					cabecalho,
					selectBasecoat,
					abrirPasso,
					dlg,
					passoDinamico,
					irParaAba,
					dados,
					atv,
			  })
			: null;

	/* ---------------------------------------------------------------- pagamentos */

	// Fechamento, repasses e finalização (só o financeiro): /assets/gris/js/atividades/financeiro.js.
	// Registrar, desfazer ou finalizar muda o status e os números: a aba é refeita.
	let pagamentos = null;
	const financeiro =
		dados.eh_financeiro && window.GrisFinanceiroAtividade
			? window.GrisFinanceiroAtividade.criar({
					esc,
					icone,
					$,
					$$,
					chamar,
					aviso,
					caixaAviso,
					cabecalho,
					abrirPasso,
					dlg,
					passoDinamico,
					atv,
					aoMudar: () => pagamentos && pagamentos.carregar(true),
			  })
			: null;

	// A aba e o diálogo de isenção moram em /assets/gris/js/atividades/pagamentos.js.
	pagamentos = window.GrisPagamentos
		? window.GrisPagamentos.criar({
				esc,
				icone,
				$,
				$$,
				chamar,
				aviso,
				caixaAviso,
				cabecalho,
				abrirPasso,
				dlg,
				passoDinamico,
				irParaAba,
				dados,
				atv,
				// Configuração gravada: a lista refaz valores e status na próxima abertura.
				aoMudarCobranca: () => participantes.invalidar(),
				financeiro,
		  })
		: null;

	/* ---------------------------------------------------------------- eventos */

	document.addEventListener("click", (ev) => {
		const el = ev.target.closest("[data-acao],[data-ir-aba]");
		if (!el) return;
		if (el.dataset.irAba) return irParaAba(el.dataset.irAba);
		switch (el.dataset.acao) {
			case "editar":
				return abrirForm({ foco: el.dataset.focoCampo });
			case "editar-endereco":
				return abrirForm({ modo: "endereco" });
			case "ativar-cobranca":
				return abrirForm({ foco: "cobranca", cobranca: true });
			case "copiar-endereco":
				return copiarEndereco();
			case "salvar-como-local":
				return abrirSalvarComoLocal();
			case "confirmar-salvar-local":
				return salvarComoLocal(el);
			case "fechar":
				return dlg && dlg.close();
			case "revisar":
				return revisar(el);
			case "voltar-form":
				return abrirPasso("form", "volta");
			case "confirmar":
				return confirmar(el);
			case "recarregar":
				return window.location.reload();
			case "so-nao-autorizados":
				return participantes.soNaoAutorizados();
			case "recarregar-lista":
				return participantes.carregar(true);
			case "gerar":
				return participantes.gerar(el);
			case "atualizar":
				return participantes.previaGerar(el);
			case "confirmar-gerar":
				return participantes.gerar(el);
			case "adicionar":
				return participantes.abrirAdicionar();
			case "confirmar-adicionar":
				return participantes.adicionar(el);
			case "confirmar-remover":
				return participantes.remover(el);
			case "ver-removidos":
				return participantes.verRemovidos();
		}
	});

	if (abaAtual() === "participantes") participantes.carregar();
	if (abaAtual() === "seguranca" && seguranca) seguranca.carregar();
	if (abaAtual() === "pagamentos" && pagamentos) pagamentos.carregar();

	try {
		if (sessionStorage.getItem("atv-salvo")) {
			sessionStorage.removeItem("atv-salvo");
			aviso("success", "Alteração salva.");
		}
		if (sessionStorage.getItem("atv-local-salvo")) {
			sessionStorage.removeItem("atv-local-salvo");
			aviso("success", "Local salvo e ligado a esta atividade.");
		}
	} catch (_) {
		/* sem sessionStorage: sem aviso */
	}
})();
