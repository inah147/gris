/* Aba Pagamentos da página da atividade (cobrança pela InfinitePay).

   Montada pelo atividade.js, que passa as utilidades da página. Quem gere configura em
   rascunho (valores por categoria, janela de pagamento, seções, responsáveis e mensagens), vê
   o resumo refeito a cada mudança (prévia do servidor) e agenda depois de ver "o que vai
   acontecer". Depois de agendada, a aba mostra o andamento; "Editar" volta ao formulário.
   O financeiro ganha Fechamento, Repasses e Finalizar logo abaixo da linha do tempo
   (financeiro.js, passado em `ctx.financeiro`).

   Também mora aqui o diálogo "Isenção ou valor reduzido", aberto pela aba Participantes.

   O diálogo `#atv-dlg` é da página inteira: todo atributo e id daqui leva o prefixo `pg-`
   para não disparar o handler de outro módulo. Todo texto do servidor entra por `esc`. */
(() => {
	if (window.GrisPagamentos) return;

	const M = "gris.api.atividades.cobranca.";
	const ESPERA_PREVIA = 350;
	const PADRAO_INICIO = "08:00";
	const PADRAO_LIMITE = "23:59";
	const TITULO_DO_STATUS = {
		Rascunho: "Cobrança em rascunho",
		Agendado: "Cobrança agendada",
		Recebendo: "Recebendo",
		Encerrado: "Cobrança encerrada",
		Finalizado: "Cobrança finalizada",
	};
	const CLASSE_DO_PASSO = { feito: "feito", agora: "agora", depois: "depois" };

	// "R$ 1.234,56": o número pelo Intl (milhar e decimal do pt-BR), o "R$ " com espaço comum.
	const NUMERO_BR = new Intl.NumberFormat("pt-BR", {
		minimumFractionDigits: 2,
		maximumFractionDigits: 2,
	});
	const moeda = (v) => `R$ ${NUMERO_BR.format(Number(v || 0))}`;
	// Resumo grande sem centavos quando é redondo ("R$ 5.370").
	const moedaCurta = (v) => {
		const n = Number(v || 0);
		return Number.isInteger(n) ? moeda(n).replace(/,00$/, "") : moeda(n);
	};
	const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
	const temChave = (obj, k) => Object.prototype.hasOwnProperty.call(obj, k);

	function criar(ctx) {
		const { esc, icone, $, $$, chamar, aviso, caixaAviso, cabecalho } = ctx;
		const { abrirPasso, dlg, passoDinamico, irParaAba, dados, atv } = ctx;
		const painel = $("#atv-pagamentos");
		const form = $("#pg-form");
		const vista = $("#pg-vista");
		const carregando = $("#pg-carregando");
		const temParticipantes = (dados.abas || []).some((a) => a.chave === "participantes");
		const st = {
			carregado: false,
			carregando: false,
			aba: null, // resposta de abrir_cobranca
			config: null, // cópia de trabalho do formulário
			editando: false,
			previa: null,
			erroPrevia: "",
			pedido: 0,
			espera: null,
			plano: null,
			ajuste: null,
		};
		const avisarMudanca = ctx.aoMudarCobranca || (() => {});
		// Fechamento, repasses e finalização (financeiro.js), só para o financeiro.
		const financeiro = ctx.financeiro || null;
		const COM_FECHAMENTO = ["Recebendo", "Encerrado", "Finalizado"];

		/* ------------------------------------------------------------ servidor */

		async function carregar(forcar = false) {
			if (!painel || st.carregando || (st.carregado && !forcar)) return;
			st.carregando = true;
			const r = await chamar(`${M}abrir_cobranca`, { atividade: atv.name });
			st.carregando = false;
			if (!r.ok) {
				mostrar("erro");
				carregando.innerHTML = caixaAviso(
					"perigo",
					"triangle-alert",
					`${esc(
						r.erro
					)} <button type="button" class="atv-link" data-pg-acao="recarregar">Tentar de novo</button>`
				);
				return;
			}
			st.carregado = true;
			st.aba = r.dados;
			atualizarSelo(st.aba.status);
			if (st.aba.pode_configurar && (st.aba.status === "Rascunho" || st.editando))
				return abrirFormulario();
			st.editando = false;
			desenharVista();
		}

		function mostrar(qual) {
			carregando.hidden = qual !== "erro" && qual !== "carregando";
			if (form) form.hidden = qual !== "form";
			vista.hidden = qual !== "vista";
		}

		function atualizarSelo(status) {
			const selo = $("#atv-selo-cobranca");
			if (selo && temChave(TITULO_DO_STATUS, status))
				$("span", selo).textContent =
					status === "Recebendo" ? "Cobrança aberta" : TITULO_DO_STATUS[status];
		}

		/* ------------------------------------------------------------ linha do tempo */

		const linhaDoTempo = (passos) =>
			`<ol class="pg-tempo" aria-label="Etapas da cobrança">${passos
				.map((p, i) => {
					const classe = temChave(CLASSE_DO_PASSO, p.estado)
						? CLASSE_DO_PASSO[p.estado]
						: "depois";
					return `<li class="pg-tempo__passo pg-tempo__passo--${classe}"${
						classe === "agora" ? ' aria-current="step"' : ""
					}><span class="pg-tempo__n" aria-hidden="true">${
						classe === "feito" ? icone("check") : i + 1
					}</span><span class="pg-tempo__texto"><b>${esc(p.status)}</b>${
						p.texto ? `<small>${esc(p.texto)}</small>` : ""
					}</span></li>`;
				})
				.join("")}</ol>`;

		/* ------------------------------------------------------------ formulário */

		const PARTES_DATA = {
			inicio: { dia: "#pg-inicio-dia", hora: "#pg-inicio-hora", padrao: PADRAO_INICIO },
			limite: { dia: "#pg-limite-dia", hora: "#pg-limite-hora", padrao: PADRAO_LIMITE },
		};

		// Componente do design system ainda não iniciado: guarda no input escondido e aplica
		// de novo quando o Basecoat avisar que terminou.
		function definir(raiz, valor) {
			if (!raiz) return;
			const escondido = $("input[type=hidden]", raiz) || $("input", raiz);
			if (escondido) escondido.value = valor || "";
			if (Object.prototype.hasOwnProperty.call(raiz, "value")) raiz.value = valor || "";
			else
				raiz.addEventListener("basecoat:initialized", () => (raiz.value = valor || ""), {
					once: true,
				});
		}

		function preencherData(chave, valor) {
			const partes = PARTES_DATA[chave];
			const [dia, hora] = String(valor || "").split(" ");
			definir($(partes.dia), dia || "");
			definir($(partes.hora), dia ? (hora || "").slice(0, 5) : "");
		}

		function lerData(chave) {
			const partes = PARTES_DATA[chave];
			const dia = String($(partes.dia).value || "").slice(0, 10);
			if (!dia) return "";
			const hora = String($(partes.hora).value || "") || partes.padrao;
			return `${dia} ${hora}`;
		}

		function abrirFormulario() {
			if (!form) return desenharVista();
			const a = st.aba;
			st.config = JSON.parse(JSON.stringify(a.config));
			st.config.categorias.forEach((c) => (c.salva = true));
			$("#pg-tempo-form").innerHTML = linhaDoTempo(a.linha_do_tempo);
			$("#pg-cobrar input").checked = true;
			preencherData("inicio", a.config.inicio_pagamento);
			preencherData("limite", a.config.limite_vendas);
			$("#pg-responsaveis-item").hidden = !!a.so_adultos;
			$("#pg-adultos-nota").hidden = !a.so_adultos;
			$("#pg-responsaveis input").checked = !!a.config.responsaveis_participam;
			desenharMensagens();
			$("#pg-secoes-item").hidden = !!(a.todo_o_grupo || a.so_adultos);
			$("#pg-todo-nota").hidden = !a.todo_o_grupo || !!a.so_adultos;
			const rascunho = a.status === "Rascunho";
			$("#pg-salvar-rascunho").hidden = !rascunho;
			$("#pg-cancelar-edicao").hidden = rascunho;
			$("#pg-revisar").innerHTML = `${icone(rascunho ? "calendar-check" : "check")} ${
				rascunho ? "Revisar e agendar" : "Revisar e salvar"
			}`;
			desenharCategorias();
			desenharSecoes();
			mostrar("form");
			pedirPrevia(0);
		}

		// Interruptor de cada mensagem nesta atividade. Desligada para todas (Configurações de
		// Atividades), o switch aparece travado e desligado: o que vale é a de todas.
		function desenharMensagens() {
			const a = st.aba;
			$("#pg-msgs").innerHTML = (a.mensagens || [])
				.map((m) => {
					const ligada = m.global && !!a.config[m.campo];
					const id = `pg-msg-${m.tipo}`;
					return `<div class="pg-msg${ligada ? "" : " pg-msg--off"}">
						<div class="pg-msg__texto">
							<b id="${id}-rotulo">${esc(m.titulo)}</b>
							<p class="pg-msg__quando">${icone("clock")}<span>${esc(m.quando)} · <b>${esc(
						m.para
					)}</b></span></p>
							${
								m.global
									? ""
									: `<p class="pg-msg__quando">${icone(
											"lock"
									  )}<span>Desligada para todas as atividades, nas Configurações de Atividades.</span></p>`
							}
							<details class="pg-msg__exemplo"><summary>${icone("eye")} Ver texto</summary><p>${esc(
						m.texto
					)}</p></details>
						</div>
						<label class="switch pg-msg__switch"><input type="checkbox" role="switch" class="input" data-pg-msg="${esc(
							m.campo
						)}" aria-labelledby="${id}-rotulo" ${ligada ? "checked" : ""} ${
						m.global ? "" : "disabled"
					}></label>
					</div>`;
				})
				.join("");
		}

		function aberturaGlobal() {
			const m = (st.aba.mensagens || []).find((x) => x.tipo === "abertura");
			return !m || m.global;
		}

		function resumoDasMensagens(a) {
			const todas = a.mensagens || [];
			const ligadas = todas.filter((m) => m.global && a.config[m.campo]);
			if (!ligadas.length) return "Desligadas";
			if (ligadas.length === todas.length) return "Todas ligadas";
			return ligadas.map((m) => m.titulo).join(", ");
		}

		function desenharCategorias() {
			const alvo = $("#pg-categorias");
			alvo.innerHTML = st.config.categorias
				.map((c, i) => {
					const pessoas = c.pessoas || 0;
					const nome = c.salva
						? `<b>${esc(c.nome)}</b>`
						: `<input type="text" class="input pg-cat__nome" data-pg-nome="${i}" maxlength="60" value="${esc(
								c.nome
						  )}" placeholder="Nome da categoria" aria-label="Nome da nova categoria">`;
					const detalhe = pessoas
						? `${plural(pessoas, "pessoa", "pessoas")} na lista`
						: "Ninguém na lista ainda";
					const valor = window.GrisCurrencyInput
						? window.GrisCurrencyInput.render({
								id: `pg-valor-${i}`,
								value: c.valor,
								attrs: {
									"data-pg-valor": String(i),
									"aria-label": `Valor de ${esc(c.nome || "nova categoria")}`,
								},
						  })
						: `<input type="number" min="0" step="0.01" class="input" id="pg-valor-${i}" data-pg-valor="${i}" value="${esc(
								c.valor
						  )}" aria-label="Valor de ${esc(c.nome || "nova categoria")}">`;
					const remover = pessoas
						? `<button type="button" class="btn-icon-ghost" aria-disabled="true" title="Mude a categoria dessas pessoas na aba Participantes antes de tirar" aria-label="${esc(
								`${c.nome} tem ${plural(pessoas, "pessoa", "pessoas")} na lista`
						  )}">${icone("trash-2")}</button>`
						: `<button type="button" class="btn-icon-ghost" data-pg-remover-cat="${i}" aria-label="${esc(
								`Remover a categoria ${c.nome || "nova"}`
						  )}" title="Remover categoria">${icone("trash-2")}</button>`;
					return `<div class="pg-cat"><div class="pg-cat__texto">${nome}<small>${esc(
						detalhe
					)}</small></div><div class="pg-cat__valor">${valor}</div>${remover}</div>`;
				})
				.join("");
		}

		function gruposDeSecoes() {
			const grupos = [];
			const nomes = dados.secoes.map((s) => s.secao);
			const todas = dados.secoes.concat(
				nomes.includes("Diretoria") ? [] : [{ secao: "Diretoria", ramo: "Adultos" }]
			);
			for (const s of todas) {
				const rotulo = s.ramo || (s.secao === "Diretoria" ? "Adultos" : "Outras");
				let g = grupos.find((x) => x.rotulo === rotulo);
				if (!g) grupos.push((g = { rotulo, itens: [] }));
				g.itens.push(s);
			}
			// Seção configurada que saiu do catálogo continua visível (e desmarcável).
			const conhecidas = new Set(todas.map((s) => s.secao));
			const orfas = st.config.secoes_elegiveis.filter((s) => !conhecidas.has(s));
			if (orfas.length)
				grupos.push({ rotulo: "Outras", itens: orfas.map((secao) => ({ secao })) });
			return grupos;
		}

		function desenharSecoes() {
			const escolhidas = new Set(st.config.secoes_elegiveis);
			$("#pg-secoes").innerHTML = gruposDeSecoes()
				.map(
					(g) =>
						`<div class="atv-chips__linha"><span>${esc(g.rotulo)}</span><div>${g.itens
							.map(
								(s) =>
									`<button type="button" class="atv-chip" data-pg-secao="${esc(
										s.secao
									)}" aria-pressed="${escolhidas.has(s.secao)}">${esc(
										s.secao
									)}${icone("check")}</button>`
							)
							.join("")}</div></div>`
				)
				.join("");
		}

		function lerConfig() {
			const c = st.config;
			return {
				categorias: c.categorias.map((x) => ({
					nome: x.nome,
					valor: Number(x.valor) || 0,
				})),
				inicio_pagamento: lerData("inicio"),
				limite_vendas: lerData("limite"),
				secoes_elegiveis: c.secoes_elegiveis,
				responsaveis_participam: $("#pg-responsaveis input").checked ? 1 : 0,
				...Object.fromEntries(
					Array.from(document.querySelectorAll("#pg-msgs [data-pg-msg]")).map((el) => [
						el.dataset.pgMsg,
						el.checked ? 1 : 0,
					])
				),
			};
		}

		// Prévia: o servidor refaz o resumo com a configuração da tela, sem gravar. A
		// resposta de um pedido mais antigo que chega depois é descartada.
		function pedirPrevia(espera = ESPERA_PREVIA) {
			clearTimeout(st.espera);
			st.espera = setTimeout(async () => {
				const meu = ++st.pedido;
				const r = await chamar(`${M}salvar_cobranca`, {
					atividade: atv.name,
					dados: lerConfig(),
					previa: 1,
					agendar: 0,
				});
				if (meu !== st.pedido) return;
				st.previa = r.ok ? r.dados : null;
				st.erroPrevia = r.ok ? "" : r.erro;
				desenharResumo();
			}, espera);
		}

		function desenharResumo() {
			const alvo = $("#pg-resumo");
			const revisar = $("#pg-revisar");
			if (st.erroPrevia) {
				alvo.innerHTML = caixaAviso("atencao", "circle-alert", esc(st.erroPrevia));
				revisar.disabled = true;
				return;
			}
			revisar.disabled = false;
			const p = st.previa;
			if (!p) return;
			const r = p.resumo;
			const precos = {};
			st.config.categorias.forEach((c) => (precos[c.nome] = Number(c.valor) || 0));
			const linhas = r.por_categoria
				.filter((c) => c.pessoas)
				.map((c) => {
					const preco = temChave(precos, c.categoria)
						? precos[c.categoria]
						: c.bruto / c.pessoas;
					return `<div class="pg-linha"><span>${c.pessoas} × ${esc(
						moeda(preco)
					)} <small>${esc(c.categoria)}</small></span><span class="pg-num">${esc(
						moeda(c.bruto)
					)}</span></div>`;
				})
				.join("");
			const ajustes = [
				r.isentos ? plural(r.isentos, "isento", "isentos") : "",
				r.reduzidos ? plural(r.reduzidos, "reduzido", "reduzidos") : "",
			]
				.filter(Boolean)
				.join(" · ");
			const config = lerConfig();
			const inicio = config.inicio_pagamento;
			const jaComecou = inicio && new Date(inicio.replace(" ", "T")) <= new Date();
			const d = p.destinatarios;
			const quem = d.familias
				? `${plural(d.familias, "família", "famílias")}${
						d.adultos ? ` e ${plural(d.adultos, "adulto", "adultos")}` : ""
				  }`
				: plural(d.adultos, "adulto", "adultos");
			let nota = "";
			if (!config.msg_abertura || !aberturaGlobal())
				nota = caixaAviso(
					"info",
					"message-circle-off",
					"Mensagem de abertura desligada: avise as famílias por fora. O link fica na página delas no Gris."
				);
			else if (d.total && st.aba.status === "Rascunho")
				nota = caixaAviso(
					"info",
					"message-circle",
					inicio && !jaComecou
						? `Em <b>${esc(quandoTexto(inicio))}</b>, ${esc(
								quem
						  )} recebem o link do Gris pelo WhatsApp.`
						: `Ao agendar, ${esc(quem)} recebem o link do Gris pelo WhatsApp.`
				);
			const novos = p.novos
				? `<p class="pg-nota-novos">${icone("user-plus")}${esc(
						plural(p.novos, "pessoa entra", "pessoas entram")
				  )} na lista ao salvar.</p>`
				: "";
			alvo.innerHTML = `<div class="pg-contas">
					${linhas || `<p class="atv-vazio-texto">Ninguém na lista ainda.</p>`}
					${
						ajustes
							? `<div class="pg-linha pg-linha--mudo"><span>${esc(
									ajustes
							  )}</span><span class="pg-num">− ${esc(
									moeda(r.desconto)
							  )}</span></div>`
							: ""
					}
					<div class="pg-linha pg-linha--total"><b>Previsto</b><span class="pg-grande">${esc(
						moedaCurta(r.previsto)
					)}</span></div>
				</div>${novos}${nota}`;
		}

		// "2027-02-05 08:00" → "05/02 às 8h" (o mesmo texto do servidor).
		function quandoTexto(valor) {
			const [dia, hora = "00:00"] = String(valor).split(" ");
			const [, m, d] = dia.split("-");
			const [h, min] = hora.split(":");
			return `${d}/${m} às ${Number(h)}h${min !== "00" ? min : ""}`;
		}

		function novaCategoria() {
			if (st.config.categorias.length >= 12)
				return aviso("error", "Use no máximo 12 categorias.");
			st.config.categorias.push({ nome: "", valor: 0, pessoas: 0, salva: false });
			desenharCategorias();
			const campo = $(`[data-pg-nome="${st.config.categorias.length - 1}"]`);
			if (campo) campo.focus();
		}

		function removerCategoria(i) {
			st.config.categorias.splice(i, 1);
			desenharCategorias();
			pedirPrevia();
		}

		function alternarSecao(nome) {
			const lista = st.config.secoes_elegiveis;
			const i = lista.indexOf(nome);
			if (i >= 0) lista.splice(i, 1);
			else lista.push(nome);
			const ordem = gruposDeSecoes().flatMap((g) => g.itens.map((s) => s.secao));
			lista.sort((x, y) => ordem.indexOf(x) - ordem.indexOf(y));
			desenharSecoes();
			const mesmo = $(`[data-pg-secao="${CSS.escape(nome)}"]`);
			if (mesmo) mesmo.focus();
			pedirPrevia();
		}

		// Com "responsáveis participam", a categoria Responsável aparece (o servidor também a cria).
		function aoMudarResponsaveis(ligado) {
			const existe = st.config.categorias.some(
				(c) => c.nome.toLowerCase() === "responsável"
			);
			if (ligado && !existe) {
				st.config.categorias.push({
					nome: "Responsável",
					valor: 0,
					pessoas: 0,
					salva: true,
				});
				desenharCategorias();
			}
			pedirPrevia();
		}

		/* ------------------------------------------------------------ revisar e gravar */

		async function revisar(botao) {
			const rascunho = st.aba.status === "Rascunho";
			botao.disabled = true;
			const r = await chamar(`${M}salvar_cobranca`, {
				atividade: atv.name,
				dados: lerConfig(),
				previa: 1,
				agendar: rascunho ? 1 : 0,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			st.plano = r.dados;
			const abreAgora =
				r.dados.status === "Recebendo" && r.dados.status_atual !== "Recebendo";
			const titulo = rascunho
				? abreAgora
					? "Abrir a cobrança agora?"
					: "Agendar a cobrança?"
				: "Salvar as mudanças?";
			const itens = r.dados.o_que_vai_acontecer.length
				? `<ul class="pg-plano">${r.dados.o_que_vai_acontecer
						.map(
							(i) =>
								`<li><span class="pg-plano__icone" aria-hidden="true">${icone(
									i.icone
								)}</span><div><b>${esc(i.titulo)}</b><small>${esc(
									i.texto
								)}</small></div></li>`
						)
						.join("")}</ul>`
				: `<p>Nada muda para quem está na lista.</p>`;
			const nota = rascunho
				? "Depois de agendar, você ainda pode mudar valores e datas até a abertura."
				: "Quem já pagou não muda: valor, categoria e status de quem pagou ficam como estão.";
			passoDinamico.innerHTML = `${cabecalho(titulo)}
				<section>${itens}${caixaAviso("info", "info", esc(nota))}</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Voltar</button>
					<button type="button" class="btn-primary" data-pg-acao="confirmar" data-foco>${icone("check")} ${
				rascunho ? (abreAgora ? "Abrir agora" : "Agendar") : "Salvar"
			}</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		async function gravar(botao, agendar) {
			if (botao) botao.disabled = true;
			const r = await chamar(`${M}salvar_cobranca`, {
				atividade: atv.name,
				dados: lerConfig(),
				previa: 0,
				agendar: agendar ? 1 : 0,
				modificado: st.aba.modificado,
			});
			if (botao) botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			if (r.dados.conflito) {
				passoDinamico.innerHTML = `${cabecalho("A cobrança mudou")}
					<section>${caixaAviso("atencao", "circle-alert", esc(r.dados.mensagem))}</section>
					<footer><button type="button" class="btn-primary" data-pg-acao="recarregar" data-foco>${icone(
						"refresh-cw"
					)} Recarregar</button></footer>`;
				return abrirPasso("dinamico");
			}
			if (dlg && dlg.open) dlg.close();
			const status = r.dados.status;
			aviso(
				"success",
				!agendar && status === "Rascunho"
					? "Rascunho salvo."
					: status === "Agendado"
					? `Cobrança agendada: abre ${quandoTexto(r.dados.config.inicio_pagamento)}.`
					: status === "Recebendo"
					? "Cobrança aberta: quem está na lista já pode pagar."
					: "Cobrança salva."
			);
			st.editando = false;
			avisarMudanca();
			await carregar(true);
		}

		function perguntarDesligar() {
			const andando = st.aba && st.aba.status !== "Rascunho";
			passoDinamico.innerHTML = `${cabecalho("Desligar a cobrança pelo Gris?")}
				<section><p>A aba Pagamentos sai desta atividade e a lista volta a “Não liberado”.${
					andando ? " Os links de pagamento enviados deixam de funcionar." : ""
				} A configuração fica guardada se você ligar de novo.</p>
				${
					andando
						? caixaAviso(
								"atencao",
								"triangle-alert",
								"Se alguém já pagou, o Gris não deixa desligar: fale com o financeiro."
						  )
						: ""
				}</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar" data-foco>Manter ligada</button>
					<button type="button" class="btn-destructive" data-pg-acao="confirmar-desligar">${icone(
						"power"
					)} Desligar</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		async function desligar(botao) {
			botao.disabled = true;
			const r = await chamar(`${M}desligar_cobranca`, { atividade: atv.name });
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			try {
				sessionStorage.setItem("atv-salvo", "1");
			} catch (_) {
				/* sem sessionStorage: sem aviso */
			}
			const url = new URL(window.location.href);
			url.searchParams.delete("aba");
			window.location.assign(url);
		}

		/* ------------------------------------------------------------ acompanhamento */

		function prazo(a) {
			if (a.status === "Agendado")
				return { valor: "Abre", sub: a.quando.inicio ? `em ${a.quando.inicio}` : "" };
			if (a.status === "Recebendo" && a.config.limite_vendas) {
				const fim = new Date(a.config.limite_vendas.replace(" ", "T"));
				const dias = Math.max(0, Math.ceil((fim - new Date()) / 86400000));
				return {
					valor: dias <= 1 ? "Último dia" : plural(dias, "dia", "dias"),
					sub: `até ${a.quando.limite}`,
				};
			}
			return { valor: "Fechado", sub: a.quando.limite ? `em ${a.quando.limite}` : "" };
		}

		function desenharVista() {
			const a = st.aba;
			const r = a.resumo;
			if (a.status === "Rascunho") {
				vista.innerHTML = `<section class="card atv-card">
					<section class="empty atv-vazio">
						<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-idea.png" alt="" class="empty-image empty-image--md"></div>
						<h2>Cobrança em rascunho</h2>
						<p>A coordenação ainda está definindo valores e prazo. O acompanhamento aparece aqui depois que a cobrança for agendada.</p>
					</section></section>`;
				return mostrar("vista");
			}
			const pz = prazo(a);
			const pagoPct = r.previsto ? Math.round((r.arrecadado / r.previsto) * 100) : 0;
			const numero = (rotulo, valor, sub) =>
				`<div><dt>${esc(rotulo)}</dt><dd>${esc(valor)}</dd>${
					sub ? `<small>${esc(sub)}</small>` : ""
				}</div>`;
			const pendentes = a.pendentes.length
				? `<ul class="pg-pendentes">${a.pendentes
						.map(
							(p) =>
								`<li><span class="atv-pessoas__texto"><b>${esc(
									p.nome
								)}</b><small>${esc(
									p.detalhe
								)}</small></span><span class="pg-pendente__fim"><span class="badge-outline">${esc(
									moeda(p.valor)
								)}</span>${
									a.pode_reenviar
										? `<button type="button" class="btn-sm-ghost" data-pg-acao="reenviar" data-pg-participante="${esc(
												p.name
										  )}" data-pg-nome="${esc(p.nome)}">${icone(
												"send"
										  )} Reenviar link</button>`
										: ""
								}</span></li>`
						)
						.join("")}</ul>${
						r.aguardando > a.pendentes.length
							? `<p class="atv-ajuda">+ ${
									r.aguardando - a.pendentes.length
							  } aguardando</p>`
							: ""
				  }`
				: `<p class="atv-vazio-texto">${
						a.status === "Agendado"
							? `O pagamento abre ${esc(a.quando.inicio)}.`
							: a.status === "Recebendo"
							? "Ninguém pendente: todo mundo pagou ou está isento."
							: "Ninguém ficou aguardando."
				  }</p>`;
			const precos = a.config.categorias
				.map(
					(c) =>
						`<div class="pg-linha"><span>${esc(
							c.nome
						)}</span><span class="pg-num">${esc(moeda(c.valor))}</span></div>`
				)
				.join("");
			const secoes = a.todo_o_grupo
				? "Todo o grupo"
				: a.config.secoes_elegiveis.join(", ") || "Nenhuma seção";
			const comFechamento = financeiro && COM_FECHAMENTO.includes(a.status);
			vista.innerHTML = `
				<section class="card atv-card">${linhaDoTempo(a.linha_do_tempo)}</section>
				${comFechamento ? '<div id="pg-fin" class="atv-pilha"></div>' : ""}
				<section class="card atv-card" aria-labelledby="pg-andamento-titulo">
					<header class="atv-card__cabeca">
						<span class="atv-card__icone" aria-hidden="true">${icone("wallet")}</span>
						<div><h2 id="pg-andamento-titulo">${esc(TITULO_DO_STATUS[a.status] || a.status)}</h2></div>
						${
							temParticipantes
								? `<div class="atv-card__acoes"><button type="button" class="btn-sm-ghost" data-pg-acao="ver-participantes">${icone(
										"users"
								  )} Ver participantes</button></div>`
								: ""
						}
					</header>
					<dl class="pg-numeros">
						${numero("Arrecadado", moedaCurta(r.arrecadado), `de ${moedaCurta(r.previsto)} previstos`)}
						${numero("Falta receber", moedaCurta(r.pendente), plural(r.aguardando, "pessoa", "pessoas"))}
						${numero(
							"Pagos",
							`${r.pagos} de ${r.cobraveis}`,
							r.isentos ? `+ ${plural(r.isentos, "isento", "isentos")}` : ""
						)}
						${numero("Prazo", pz.valor, pz.sub)}
					</dl>
					<div class="pg-barra" role="img" aria-label="${pagoPct}% do previsto recebido"><span style="width:${pagoPct}%"></span></div>
				</section>
				<div class="pg-duas">
					<section class="card atv-card" aria-labelledby="pg-pendentes-titulo">
						<header class="atv-card__cabeca">
							<span class="atv-card__icone" aria-hidden="true">${icone("clock")}</span>
							<div><h2 id="pg-pendentes-titulo">Quem ainda não pagou</h2></div>
						</header>
						${pendentes}
					</section>
					<section class="card atv-card" aria-labelledby="pg-config-titulo">
						<header class="atv-card__cabeca">
							<span class="atv-card__icone" aria-hidden="true">${icone("settings")}</span>
							<div><h2 id="pg-config-titulo">Configuração</h2></div>
						</header>
						<div class="pg-contas">
							${precos}
							<div class="pg-linha"><span>Período</span><span>${esc(a.quando.inicio)} → ${esc(
				a.quando.limite
			)}</span></div>
							<div class="pg-linha"><span>Seções</span><span>${esc(secoes)}</span></div>
							<div class="pg-linha"><span>Mensagens</span><span>${esc(resumoDasMensagens(a))}</span></div>
						</div>
						${
							a.pode_configurar
								? `<div class="pg-acoes">${
										a.status === "Encerrado"
											? `<button type="button" class="btn-sm-outline" data-pg-acao="editar">${icone(
													"calendar-clock"
											  )} Estender prazo</button>`
											: `<button type="button" class="btn-sm-outline" data-pg-acao="editar">${icone(
													"pencil"
											  )} Editar</button>`
								  }</div>`
								: ""
						}
					</section>
				</div>`;
			mostrar("vista");
			if (comFechamento) financeiro.desenhar($("#pg-fin"));
		}

		// RF-48: a mesma mensagem de abertura, só para quem paga por esta pessoa (1 a cada 12 h).
		async function reenviar(botao) {
			botao.disabled = true;
			const r = await chamar("gris.api.atividades.mensagens.reenviar_link", {
				participante: botao.dataset.pgParticipante,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			const d = r.dados || {};
			aviso(d.ok ? "success" : "warning", d.mensagem || "");
		}

		/* ------------------------------------------------------------ isenção e categoria */

		// Chamado pela aba Participantes. `cobranca` é o bloco `cobranca` de listar_participantes.
		function abrirAjuste(p, cobranca, aoSalvar) {
			const precos = (cobranca && cobranca.precos) || {};
			st.ajuste = {
				p,
				precos,
				aoSalvar,
				categoria: p.categoria,
				tipo: p.ajuste || "Integral",
			};
			const categorias = Object.keys(precos);
			passoDinamico.innerHTML = `${cabecalho("Isenção ou valor reduzido")}
				<section>
					<div class="pg-pessoa"><b>${esc(p.nome)}</b><small id="pg-aj-sub"></small></div>
					${
						categorias.length > 1
							? `<div class="grid gap-2"><span class="label" id="pg-aj-cat-rotulo">Categoria</span>
						<div class="atv-segmento atv-segmento--cheio" role="group" aria-labelledby="pg-aj-cat-rotulo">${categorias
							.map(
								(c) =>
									`<button type="button" data-pg-aj-cat="${esc(
										c
									)}" aria-pressed="${c === p.categoria}">${esc(c)}</button>`
							)
							.join("")}</div></div>`
							: ""
					}
					<div class="grid gap-2"><span class="label" id="pg-aj-tipo-rotulo">Valor</span>
						<div class="atv-segmento atv-segmento--cheio" role="group" aria-labelledby="pg-aj-tipo-rotulo">${[
							"Integral",
							"Isento",
							"Reduzido",
						]
							.map(
								(t) =>
									`<button type="button" data-pg-aj-tipo="${t}" aria-pressed="${
										t === st.ajuste.tipo
									}">${t}</button>`
							)
							.join("")}</div>
					</div>
					<div class="grid gap-2" id="pg-aj-reduzido" hidden>
						<label class="label" for="pg-aj-valor-campo">Valor reduzido</label>
						${
							window.GrisCurrencyInput
								? window.GrisCurrencyInput.render({
										id: "pg-aj-valor",
										value: p.ajuste === "Reduzido" ? p.valor_final : "",
										attrs: {
											id: "pg-aj-valor-campo",
											"aria-describedby": "pg-aj-valor-ajuda",
										},
								  })
								: `<input type="number" min="0" step="0.01" class="input" id="pg-aj-valor" aria-describedby="pg-aj-valor-ajuda">`
						}
						<p class="atv-ajuda" id="pg-aj-valor-ajuda"></p>
					</div>
					<div class="grid gap-2" id="pg-aj-justificativa-caixa" hidden>
						<label class="label" for="pg-aj-justificativa">Justificativa <span class="atv-req" aria-hidden="true">*</span></label>
						<textarea id="pg-aj-justificativa" class="textarea" rows="3" maxlength="1000" aria-describedby="pg-aj-just-ajuda">${esc(
							p.justificativa_ajuste || ""
						)}</textarea>
						<p class="atv-ajuda" id="pg-aj-just-ajuda">Fica registrada com seu nome e a data. Não aparece para a família.</p>
					</div>
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
					<button type="button" class="btn-primary" data-pg-acao="salvar-ajuste">${icone(
						"check"
					)} Salvar</button>
				</footer>`;
			atualizarAjuste();
			abrirPasso("dinamico");
		}

		function atualizarAjuste() {
			const aj = st.ajuste;
			const preco = Number(aj.precos[aj.categoria]) || 0;
			$("#pg-aj-sub").textContent = `${aj.categoria} · ${moeda(preco)}`;
			$("#pg-aj-reduzido").hidden = aj.tipo !== "Reduzido";
			$("#pg-aj-justificativa-caixa").hidden = aj.tipo === "Integral";
			$("#pg-aj-valor-ajuda").textContent = preco
				? `Precisa ser maior que zero e menor que ${moeda(preco)}.`
				: "Esta categoria ainda não tem valor: defina na aba Pagamentos antes de reduzir.";
			$$("[data-pg-aj-tipo]", passoDinamico).forEach((b) =>
				b.setAttribute("aria-pressed", String(b.dataset.pgAjTipo === aj.tipo))
			);
			$$("[data-pg-aj-cat]", passoDinamico).forEach((b) =>
				b.setAttribute("aria-pressed", String(b.dataset.pgAjCat === aj.categoria))
			);
		}

		async function salvarAjuste(botao) {
			const aj = st.ajuste;
			const justificativa = $("#pg-aj-justificativa").value.trim();
			if (aj.tipo !== "Integral" && !justificativa) {
				const campo = $("#pg-aj-justificativa");
				campo.setAttribute("aria-invalid", "true");
				campo.focus();
				return aviso("error", "Diga por que o valor muda.");
			}
			botao.disabled = true;
			const r = await chamar(`${M}ajustar_valor`, {
				participante: aj.p.name,
				ajuste: aj.tipo,
				valor_reduzido:
					aj.tipo === "Reduzido" ? Number($("#pg-aj-valor").value) || 0 : null,
				justificativa,
				categoria: aj.categoria,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			dlg.close();
			aviso("success", `Valor de ${aj.p.nome} atualizado.`);
			st.carregado = false;
			if (aj.aoSalvar) aj.aoSalvar(r.dados);
		}

		/* ------------------------------------------------------------ eventos */

		if (form) {
			form.addEventListener("click", (ev) => {
				const el = ev.target.closest("[data-pg-secao],[data-pg-remover-cat]");
				if (!el) return;
				if (el.dataset.pgSecao !== undefined) return alternarSecao(el.dataset.pgSecao);
				if (el.dataset.pgRemoverCat !== undefined)
					return removerCategoria(Number(el.dataset.pgRemoverCat));
			});
			form.addEventListener("input", (ev) => {
				const t = ev.target;
				const nome = t.dataset.pgNome;
				if (nome !== undefined) {
					st.config.categorias[Number(nome)].nome = t.value.trim();
					return pedirPrevia();
				}
				// O `render` do currency-input põe os atributos no campo visível ("R$ 1,00"); o
				// número fica na raiz do componente (o getter `value` lê o campo escondido).
				const campo = t.closest("[data-pg-valor]");
				if (campo) {
					const raiz = t.closest("[data-currency-input]") || campo;
					st.config.categorias[Number(campo.dataset.pgValor)].valor =
						Number(raiz.value) || 0;
					pedirPrevia();
				}
			});
			form.addEventListener("change", (ev) => {
				const t = ev.target;
				if (t.closest("#pg-cobrar")) {
					if (!t.checked) {
						t.checked = true;
						perguntarDesligar();
					}
					return;
				}
				if (t.closest("#pg-responsaveis")) return aoMudarResponsaveis(t.checked);
				if (
					t.closest("#pg-msgs") ||
					t.closest("#pg-inicio-dia") ||
					t.closest("#pg-inicio-hora") ||
					t.closest("#pg-limite-dia") ||
					t.closest("#pg-limite-hora")
				)
					return pedirPrevia();
			});
		}

		if (painel) {
			painel.addEventListener("click", (ev) => {
				const el = ev.target.closest("[data-pg-acao]");
				if (!el) return;
				switch (el.dataset.pgAcao) {
					case "recarregar":
						return carregar(true);
					case "nova-categoria":
						return novaCategoria();
					case "salvar-rascunho":
						return gravar(el, false);
					case "revisar":
						return revisar(el);
					case "cancelar-edicao":
						st.editando = false;
						return desenharVista();
					case "editar":
						st.editando = true;
						return abrirFormulario();
					case "ver-participantes":
						return irParaAba("participantes");
					case "reenviar":
						return reenviar(el);
				}
			});
		}

		if (dlg) {
			dlg.addEventListener("click", (ev) => {
				const el = ev.target.closest("[data-pg-acao],[data-pg-aj-tipo],[data-pg-aj-cat]");
				if (!el || !passoDinamico.contains(el)) return;
				if (el.dataset.pgAjTipo) {
					st.ajuste.tipo = el.dataset.pgAjTipo;
					atualizarAjuste();
					if (st.ajuste.tipo === "Reduzido") {
						const campo =
							$("#pg-aj-valor input:not([type=hidden])") || $("#pg-aj-valor");
						if (campo) campo.focus();
					}
					return;
				}
				if (el.dataset.pgAjCat) {
					st.ajuste.categoria = el.dataset.pgAjCat;
					return atualizarAjuste();
				}
				switch (el.dataset.pgAcao) {
					case "confirmar":
						return gravar(el, st.aba && st.aba.status === "Rascunho");
					case "confirmar-desligar":
						return desligar(el);
					case "salvar-ajuste":
						return salvarAjuste(el);
					case "recarregar":
						dlg.close();
						st.editando = false;
						return carregar(true);
				}
			});
			dlg.addEventListener("input", (ev) => {
				if (ev.target.id === "pg-aj-justificativa")
					ev.target.removeAttribute("aria-invalid");
			});
		}

		return {
			carregar,
			abrirAjuste,
			invalidar() {
				st.carregado = false;
			},
		};
	}

	window.GrisPagamentos = { criar };
})();
