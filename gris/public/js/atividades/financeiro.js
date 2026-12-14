/* Financeiro da atividade, na aba Pagamentos: Fechamento, Repasses e Finalizar (RF-40 a RF-41).

   Montado pelo atividade.js só para o financeiro; o pagamentos.js chama `desenhar(alvo)` logo
   abaixo da linha do tempo. O Visualizador Financeiro só lê: os botões vêm de `pode_*` do
   servidor, que confere de novo em cada endpoint (gris.api.atividades.financeiro).

   Repasse é vínculo: o financeiro escolhe a saída da carteira de recebimento e a chegada no
   destino, que já vieram pela importação do extrato. O Gris sugere e só marca sozinho quando há
   uma única candidata de valor igual. Sem chegada, registra só a saída ("Aguardando chegada").
   A saída pode passar do saldo (aporte): o diálogo avisa, pede confirmação, e o fechamento mostra
   em violeta quanto foi repassado acima do arrecadado.

   O diálogo `#atv-dlg` é da página inteira: todo id e atributo daqui leva o prefixo `fin-` para
   não disparar o handler de outro módulo. Todo texto do servidor entra por `esc`. */
(() => {
	if (window.GrisFinanceiroAtividade) return;

	const M = "gris.api.atividades.financeiro.";
	const SEP = "::";
	const ESPERA_BUSCA = 350;
	const CENTAVO = 0.005;
	// Folga do servidor (R$ 1,00): até ela, passar do saldo é arredondamento e não pede confirmação.
	const TOLERANCIA = 1;
	const GRUPOS_DE_DESTINO = [
		["Carteira", "Carteiras"],
		["Instituicao Financeira", "Contas"],
	];

	// "R$ 1.234,56": o número pelo Intl (milhar e decimal do pt-BR), o "R$ " com espaço comum.
	const NUMERO_BR = new Intl.NumberFormat("pt-BR", {
		minimumFractionDigits: 2,
		maximumFractionDigits: 2,
	});
	const moeda = (v) => `R$ ${NUMERO_BR.format(Number(v || 0))}`;
	const moedaCurta = (v) => {
		const n = Number(v || 0);
		return Number.isInteger(n) ? moeda(n).replace(/,00$/, "") : moeda(n);
	};
	const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

	function criar(ctx) {
		const { esc, icone, $, $$, chamar, aviso, caixaAviso, cabecalho } = ctx;
		const { abrirPasso, dlg, passoDinamico, atv } = ctx;
		const aoMudar = ctx.aoMudar || (() => {});
		const st = {
			alvo: null,
			dados: null,
			// Diálogo de repasse aberto: modo "registrar" ou "vincular" (chegada de um pendente).
			rep: null,
			espera: null,
		};

		/* ------------------------------------------------------------ servidor */

		async function desenhar(alvo) {
			st.alvo = alvo;
			if (!alvo) return;
			alvo.innerHTML = `<section class="card atv-card"><p class="atv-vazio-texto">Carregando o fechamento…</p></section>`;
			const r = await chamar(`${M}abrir_financeiro`, { atividade: atv.name });
			if (st.alvo !== alvo) return;
			if (!r.ok) {
				alvo.innerHTML = `<section class="card atv-card">${caixaAviso(
					"perigo",
					"triangle-alert",
					`${esc(
						r.erro
					)} <button type="button" class="atv-link" data-fin-acao="recarregar">Tentar de novo</button>`
				)}</section>`;
				return;
			}
			st.dados = r.dados;
			desenharBloco();
		}

		function mudou(mensagem) {
			if (dlg && dlg.open) dlg.close();
			if (mensagem) aviso("success", mensagem);
			aoMudar();
		}

		/* ------------------------------------------------------------ bloco na aba */

		const numero = (rotulo, valor, sub, classe = "") =>
			`<div><dt>${esc(rotulo)}</dt><dd class="${classe}">${esc(valor)}</dd>${
				sub ? `<small>${esc(sub)}</small>` : ""
			}</div>`;

		function cartaoFinalizar(d) {
			let corpo;
			if (d.finalizado) {
				corpo = `<p>Finalizada ${esc(d.finalizado.em)}${
					d.finalizado.por ? ` por ${esc(d.finalizado.por)}` : ""
				}. A cobrança fica só para consulta.</p>${
					d.finalizado.justificativa
						? `<div class="fin-justificativa"><span class="label">Justificativa</span><p>${esc(
								d.finalizado.justificativa
						  )}</p></div>`
						: ""
				}`;
			} else {
				const intro =
					d.status === "Encerrado"
						? `Encerrado ${esc(d.encerramento.limite)}.${
								d.encerramento.avisado
									? " O grupo do financeiro recebeu o resumo."
									: ""
						  }`
						: `O pagamento fecha ${esc(
								d.encerramento.limite
						  )}. Dá para registrar repasses parciais antes.`;
				const bloqueios = d.pendencias.filter(
					(p) => p.bloqueia && d.status === "Encerrado"
				);
				corpo = `<p class="atv-ajuda">${intro}</p>${
					bloqueios.length
						? `<ul class="fin-pendencias">${bloqueios
								.map((p) => `<li>${icone("clock")} ${esc(p.texto)}</li>`)
								.join("")}</ul>`
						: ""
				}${
					d.pode_finalizar
						? `<button type="button" class="btn-outline fin-largo" data-fin-acao="finalizar">${icone(
								"flag"
						  )} Finalizar atividade</button>`
						: ""
				}<p class="atv-ajuda">${
					d.eh_gestor
						? d.status === "Encerrado"
							? "Depois de finalizada, a cobrança fica só para consulta."
							: "Finalizar fica disponível depois do encerramento."
						: "Só o Gestor Financeiro finaliza."
				}</p>`;
			}
			return `<section class="card atv-card" aria-labelledby="fin-final-titulo">
				<header class="atv-card__cabeca">
					<span class="atv-card__icone" aria-hidden="true">${icone("flag")}</span>
					<div><h2 id="fin-final-titulo">Finalizar</h2></div>
				</header>
				${corpo}
			</section>`;
		}

		function linhaRepasse(r, d) {
			const ponta = (rotulo, nomeIcone, p, extra = "") =>
				p
					? `<span class="fin-ponta-linha">${icone(nomeIcone)}<span>${esc(
							rotulo
					  )} · ${esc(p.data)} ${esc(p.descricao)}${extra}</span></span>`
					: "";
			const dif =
				r.chegada && Math.abs(r.diferenca) >= CENTAVO
					? ` <b class="fin-dif">· ${esc(
							r.diferenca < 0
								? `${moeda(-r.diferenca)} a menos`
								: `${moeda(r.diferenca)} a mais`
					  )}</b>`
					: "";
			const chegada = r.chegada
				? ponta("Chegada", "arrow-down-left", r.chegada, dif)
				: `<span class="fin-ponta-linha fin-ponta-linha--falta">${icone(
						"arrow-down-left"
				  )}<span>Chegada · aguardando o extrato de ${esc(r.destino)}</span></span>`;
			const aguardando = r.status === "Aguardando chegada";
			const acoes = [
				aguardando && d.pode_desfazer
					? `<button type="button" class="btn-sm-outline" data-fin-acao="vincular" data-fin-repasse="${esc(
							r.name
					  )}">${icone("link-2")} Vincular chegada</button>`
					: "",
				d.pode_desfazer
					? `<button type="button" class="btn-sm-ghost" data-fin-acao="desfazer" data-fin-repasse="${esc(
							r.name
					  )}">${icone("undo-2")} Desfazer</button>`
					: "",
			].join("");
			const quem = r.vinculado_por === "Sistema" ? " · chegada vinculada pelo Gris" : "";
			return `<li class="fin-rep">
				<div class="fin-rep__destino"><b>${esc(r.destino)}</b><small>${esc(r.data)}${
				r.registrado_por ? ` · ${esc(r.registrado_por)}` : ""
			}${esc(quem)}</small></div>
				<span class="fin-rep__valor pg-num">${esc(moeda(r.valor))}</span>
				<div class="fin-rep__pontas">${ponta("Saída", "arrow-up-right", r.saida)}${chegada}${
				r.observacao ? `<small class="fin-rep__obs">${esc(r.observacao)}</small>` : ""
			}</div>
				<span class="fin-rep__status"><span class="atv-status atv-status--${
					aguardando ? "atencao" : "ok"
				}">${esc(r.status)}</span></span>
				${acoes ? `<div class="fin-rep__acoes">${acoes}</div>` : ""}
			</li>`;
		}

		function desenharBloco() {
			const d = st.dados;
			const f = d.fechamento;
			const saldoAtencao = f.saldo > CENTAVO && d.status !== "Recebendo";
			const repasses = d.repasses.length
				? `<ul class="fin-reps">${d.repasses.map((r) => linhaRepasse(r, d)).join("")}</ul>`
				: `<p class="atv-vazio-texto">${
						d.pode_registrar
							? "Nenhum repasse ainda. Quando o dinheiro sair da carteira de recebimento e o extrato for importado, registre aqui."
							: "Nenhum repasse registrado."
				  }</p>`;
			st.alvo.innerHTML = `
				<div class="fin-colunas">
					<section class="card atv-card" aria-labelledby="fin-fech-titulo">
						<header class="atv-card__cabeca">
							<span class="atv-card__icone" aria-hidden="true">${icone("scale")}</span>
							<div><h2 id="fin-fech-titulo">Fechamento</h2></div>
						</header>
						<dl class="pg-numeros fin-numeros">
							${numero(
								"Arrecadado",
								moedaCurta(f.arrecadado),
								`${f.pagos} de ${f.cobraveis} ${
									f.pagos === 1 ? "pagou" : "pagaram"
								}`
							)}
							${numero("Repassado", moedaCurta(f.repassado), plural(f.repasses, "repasse", "repasses"))}
							${
								f.excedente
									? numero(
											"Repassado a mais",
											moedaCurta(f.excedente),
											"acima do arrecadado (aporte?)",
											"fin-acima"
									  )
									: numero(
											"Saldo",
											moedaCurta(f.saldo),
											`na carteira ${d.carteira}`,
											saldoAtencao ? "fin-atencao" : ""
									  )
							}
						</dl>
					</section>
					${cartaoFinalizar(d)}
				</div>
				<section class="card atv-card" aria-labelledby="fin-rep-titulo">
					<header class="atv-card__cabeca">
						<span class="atv-card__icone" aria-hidden="true">${icone("arrow-right-left")}</span>
						<div><h2 id="fin-rep-titulo">Repasses</h2><p>Cada repasse liga a saída da carteira ${esc(
							d.carteira
						)} à chegada no destino, já importadas no extrato.</p></div>
						${
							d.pode_registrar
								? `<div class="atv-card__acoes"><button type="button" class="btn-sm" data-fin-acao="registrar">${icone(
										"plus"
								  )} Registrar repasse</button></div>`
								: ""
						}
					</header>
					${repasses}
				</section>`;
		}

		/* ------------------------------------------------------------ candidatas */

		function botaoCandidata(c, ponta, selecionada, rep) {
			const credito = ponta === "chegada";
			const tag =
				c.name === rep[`${ponta}Sugestao`].pre_selecionada
					? `<span class="badge-secondary fin-tag">Sugerida</span>`
					: c.name === rep[`${ponta}Sugestao`].mais_provavel
					? `<span class="badge-outline fin-tag">Mais provável</span>`
					: "";
			return `<button type="button" class="fin-cand" data-fin-${ponta}="${esc(
				c.name
			)}" aria-pressed="${c.name === selecionada}">
				<span class="fin-cand__marca" aria-hidden="true"></span>
				<span class="fin-cand__texto"><span class="fin-cand__titulo">${esc(c.data)} · ${esc(
				c.descricao || "Sem descrição"
			)}${tag}</span><small>${esc(c.sub)}</small></span>
				<span class="fin-cand__valor pg-num${credito ? " fin-credito" : ""}">${credito ? "+" : "−"} ${esc(
				moeda(c.valor)
			)}</span>
			</button>`;
		}

		function listaCandidatas(ponta) {
			const rep = st.rep;
			const lista = rep[`${ponta}Busca`] !== null ? rep[`${ponta}Busca`] : rep[`${ponta}s`];
			const selecionada = rep[ponta];
			if (!lista) return `<p class="atv-ajuda">Carregando…</p>`;
			if (!lista.length) return "";
			return `<div class="fin-cands" role="group" aria-labelledby="fin-${ponta}-titulo">${lista
				.map((c) => botaoCandidata(c, ponta, selecionada, rep))
				.join("")}</div>`;
		}

		function buscaHtml(ponta) {
			const rep = st.rep;
			if (rep[`${ponta}Busca`] === null)
				return `<button type="button" class="atv-link fin-buscar" data-fin-acao="buscar" data-fin-ponta="${ponta}">${icone(
					"search"
				)} Buscar outra transação</button>`;
			return `<div class="fin-busca">
				<label class="fin-busca__campo">${icone(
					"search"
				)}<input type="search" class="input" id="fin-busca-${ponta}" data-fin-busca="${ponta}" placeholder="Descrição, valor (1.920,00) ou data (05/02)" aria-label="Buscar transação de ${
				ponta === "saida" ? "saída" : "chegada"
			}" autocomplete="off" value="${esc(rep[`${ponta}Termo`] || "")}"></label>
				<button type="button" class="atv-link" data-fin-acao="fechar-busca" data-fin-ponta="${ponta}">Voltar às sugestões</button>
			</div>`;
		}

		function desenharSaida() {
			const rep = st.rep;
			const caixa = $("#fin-ponta-saida", passoDinamico);
			if (!caixa) return;
			const lista = rep.saidaBusca !== null ? rep.saidaBusca : rep.saidas;
			const vazio =
				lista && !lista.length
					? rep.saidaBusca !== null
						? `<p class="atv-ajuda">Nenhuma transação encontrada.</p>`
						: `<div class="atv-aviso atv-aviso--info">${icone(
								"inbox"
						  )}<div>Nenhum débito na carteira ${esc(
								rep.carteira
						  )} cabe no saldo desde o início do pagamento. Confira se o extrato foi importado.</div></div>`
					: "";
			caixa.innerHTML = `<div class="fin-ponta__cabeca"><b id="fin-saida-titulo">1. Saída da carteira ${esc(
				rep.carteira
			)}</b><span class="atv-ajuda">${esc(rep.regraSaida)}</span></div>
				${listaCandidatas("saida")}${vazio}${buscaHtml("saida")}`;
		}

		function desenharChegada() {
			const rep = st.rep;
			const caixa = $("#fin-ponta-chegada", passoDinamico);
			if (!caixa) return;
			const destino = rep.destino ? rep.destino.split(SEP)[1] : "";
			const titulo = `<div class="fin-ponta__cabeca"><b id="fin-chegada-titulo">${
				rep.modo === "vincular" ? "" : "2. "
			}Chegada${destino ? ` em ${esc(destino)}` : ""}</b><span class="atv-ajuda">${esc(
				rep.regraChegada || ""
			)}</span></div>`;
			if (!rep.destino || !rep.saida) {
				caixa.innerHTML = `${titulo}<p class="atv-ajuda">Escolha o destino e a saída para ver os créditos que podem ser a chegada.</p>`;
				return;
			}
			const lista = rep.chegadaBusca !== null ? rep.chegadaBusca : rep.chegadas;
			let vazio = "";
			if (lista && !lista.length) {
				vazio =
					rep.chegadaBusca !== null
						? `<p class="atv-ajuda">Nenhuma transação encontrada.</p>`
						: `<div class="atv-aviso atv-aviso--info">${icone(
								"inbox"
						  )}<div><b>Nenhum crédito de ${esc(
								moeda(rep.valorSaida)
						  )} nessa janela.</b> ${
								rep.importadoAte
									? `O extrato de ${esc(destino)} foi importado até ${esc(
											rep.importadoAte
									  )}.`
									: `Ainda não há extrato de ${esc(destino)} no Gris.`
						  }</div></div>`;
			}
			caixa.innerHTML = `${titulo}${listaCandidatas("chegada")}${vazio}${buscaHtml(
				"chegada"
			)}`;
		}

		function candidataEscolhida(ponta) {
			const rep = st.rep;
			const nome = rep[ponta];
			if (!nome) return null;
			return (
				[...(rep[`${ponta}s`] || []), ...(rep[`${ponta}Busca`] || [])].find(
					(c) => c.name === nome
				) || rep[`${ponta}Escolhida`]
			);
		}

		function desenharRodape() {
			const rep = st.rep;
			const valor = $("#fin-valor", passoDinamico);
			const nota = $("#fin-nota", passoDinamico);
			const botao = $("#fin-confirmar", passoDinamico);
			const saida = candidataEscolhida("saida");
			const chegada = candidataEscolhida("chegada");
			if (saida) rep.saidaEscolhida = saida;
			if (chegada) rep.chegadaEscolhida = chegada;
			const valorSaida = saida ? saida.valor : rep.valorSaida;
			if (valor)
				valor.innerHTML = valorSaida
					? `<span>Valor do repasse</span><span><b class="pg-num">${esc(
							moeda(valorSaida)
					  )}</b> <small>· vem da saída</small></span>`
					: "";
			valor && (valor.hidden = !valorSaida);
			const diferenca =
				chegada && valorSaida ? Math.round((chegada.valor - valorSaida) * 100) / 100 : 0;
			rep.diferenca = diferenca;
			let html = "";
			if (chegada && Math.abs(diferenca) >= CENTAVO) {
				html += `<div class="atv-aviso atv-aviso--atencao">${icone(
					"triangle-alert"
				)}<div>A chegada tem <b>${esc(
					diferenca < 0 ? `${moeda(-diferenca)} a menos` : `${moeda(diferenca)} a mais`
				)}</b> que a saída (tarifa?). O repasse vale o valor da saída.
					<label class="fin-confirma"><input type="checkbox" class="input" id="fin-conf-dif"${
						rep.confirmouDiferenca ? " checked" : ""
					}> Confirmo a diferença</label></div></div>`;
			}
			const excedente =
				rep.modo === "registrar" && valorSaida
					? Math.round((valorSaida - (rep.saldo || 0)) * 100) / 100
					: 0;
			rep.excedente = excedente > TOLERANCIA ? excedente : 0;
			const caixaExcedente = $("#fin-excedente", passoDinamico);
			let htmlExcedente = "";
			if (rep.excedente) {
				const saldoVisivel = Math.max(rep.saldo || 0, 0);
				htmlExcedente = `<div class="atv-aviso fin-aviso-acima">${icone(
					"arrow-up"
				)}<div><b>Repasse acima do saldo.</b> A saída de ${esc(
					moeda(valorSaida)
				)} passa do saldo a repassar (${esc(
					moeda(saldoVisivel)
				)}): o repassado fica <b>${esc(
					moeda(rep.excedente)
				)} acima do arrecadado</b>. Use quando houver aporte e conte de onde veio na observação.
					<label class="fin-confirma"><input type="checkbox" class="input" id="fin-conf-exc"${
						rep.confirmouExcedente ? " checked" : ""
					}> Confirmo o repasse acima do saldo</label></div></div>`;
			}
			if (caixaExcedente) caixaExcedente.innerHTML = htmlExcedente;
			if (rep.modo === "registrar" && rep.saida && !chegada) {
				html += `<div class="atv-aviso atv-aviso--info">${icone(
					"clock"
				)}<div>Pode registrar só a saída: o repasse fica <b>Aguardando chegada</b> e o Gris vincula sozinho quando o extrato do destino trouxer um único crédito desse valor. Enquanto isso, a atividade não pode ser finalizada.</div></div>`;
			} else if (rep.modo === "registrar" && rep.saida) {
				html += `<div class="atv-aviso atv-aviso--info">${icone(
					"arrow-right-left"
				)}<div>Nada é lançado: as duas transações já estão no Extrato Geral. Elas ganham a marca de repasse e o nome da atividade, e saem dos totais de receita e despesa.</div></div>`;
			}
			if (nota) nota.innerHTML = html;
			if (botao) {
				const pronto = rep.modo === "vincular" ? !!chegada : !!(rep.destino && rep.saida);
				botao.disabled = !pronto || rep.gravando;
				botao.innerHTML =
					rep.modo === "vincular"
						? `${icone("link-2")} Vincular chegada`
						: chegada || !rep.saida
						? `${icone("check")} Registrar repasse`
						: `${icone("clock")} Registrar só a saída`;
			}
		}

		async function carregarSaidas() {
			const rep = st.rep;
			const pedido = ++rep.pedido;
			const r = await chamar(`${M}sugerir_saidas`, {
				atividade: atv.name,
				destino: rep.destino ? rep.destino.split(SEP)[1] : "",
			});
			if (st.rep !== rep || pedido !== rep.pedido) return;
			if (!r.ok) return aviso("error", r.erro);
			const d = r.dados;
			rep.saidas = d.candidatas;
			rep.saidaSugestao = {
				pre_selecionada: d.pre_selecionada,
				mais_provavel: d.mais_provavel,
			};
			rep.regraSaida = d.regra;
			rep.carteira = d.carteira;
			rep.saldo = d.saldo;
			desenharSaldo();
			// Só a sugestão única entra marcada, e só se nada foi escolhido à mão.
			if (!rep.saida && d.pre_selecionada) rep.saida = d.pre_selecionada;
			desenharSaida();
			desenharRodape();
			carregarChegadas();
		}

		async function carregarChegadas() {
			const rep = st.rep;
			rep.chegadas = null;
			rep.chegadaBusca = null;
			if (rep.modo === "registrar") rep.chegada = null;
			if (!rep.destino || !rep.saida) {
				desenharChegada();
				return desenharRodape();
			}
			desenharChegada();
			const [tipo, destino] = rep.destino.split(SEP);
			const pedido = ++rep.pedidoChegada;
			const r = await chamar(`${M}sugerir_chegadas`, {
				atividade: atv.name,
				transacao_saida: rep.saida,
				destino_tipo: tipo,
				destino,
			});
			if (st.rep !== rep || pedido !== rep.pedidoChegada) return;
			if (!r.ok) return aviso("error", r.erro);
			const d = r.dados;
			rep.chegadas = d.candidatas;
			rep.chegadaSugestao = {
				pre_selecionada: d.pre_selecionada,
				mais_provavel: d.mais_provavel,
			};
			rep.regraChegada = d.regra;
			rep.importadoAte = d.importado_ate;
			rep.valorSaida = d.valor_saida;
			if (!rep.chegada && d.pre_selecionada) rep.chegada = d.pre_selecionada;
			desenharChegada();
			desenharRodape();
		}

		function buscar(ponta, termo) {
			const rep = st.rep;
			rep[`${ponta}Termo`] = termo;
			clearTimeout(st.espera);
			st.espera = setTimeout(async () => {
				const pedido = ++rep.pedidoBusca;
				if (!termo.trim()) {
					rep[`${ponta}Busca`] = [];
					return ponta === "saida" ? desenharSaida() : desenharChegada();
				}
				const [tipo, destino] = (rep.destino || SEP).split(SEP);
				const r = await chamar(`${M}buscar_transacoes`, {
					atividade: atv.name,
					ponta,
					termo,
					destino_tipo: tipo,
					destino,
					transacao_saida: rep.saida || "",
				});
				if (st.rep !== rep || pedido !== rep.pedidoBusca) return;
				if (!r.ok) return aviso("error", r.erro);
				rep[`${ponta}Busca`] = r.dados.candidatas;
				const campo = $(`#fin-busca-${ponta}`, passoDinamico);
				const cursor = campo ? campo.selectionStart : null;
				if (ponta === "saida") desenharSaida();
				else desenharChegada();
				const novo = $(`#fin-busca-${ponta}`, passoDinamico);
				if (novo) {
					novo.focus();
					if (cursor !== null) novo.setSelectionRange(cursor, cursor);
				}
			}, ESPERA_BUSCA);
		}

		/* ------------------------------------------------------------ diálogos */

		function comboboxDestino(destinos) {
			let n = 0;
			const opcao = (valor, rotulo) =>
				`<div id="fin-destino-items-${++n}" role="option" data-value="${esc(valor)}"${
					valor ? "" : ' aria-selected="true"'
				}>${esc(rotulo)}</div>`;
			const grupos = GRUPOS_DE_DESTINO.map(([tipo, titulo], i) => {
				const itens = destinos.filter((d) => d.tipo === tipo);
				if (!itens.length) return "";
				return `<div role="group" aria-labelledby="fin-destino-grupo-${i}"><div role="heading" id="fin-destino-grupo-${i}">${esc(
					titulo
				)}</div>${itens
					.map((d) => opcao(`${d.tipo}${SEP}${d.nome}`, d.nome))
					.join("")}</div>`;
			}).join("");
			return `<div id="fin-destino" class="select fin-destino">
				<button type="button" class="btn-outline" id="fin-destino-trigger" aria-haspopup="listbox" aria-expanded="false" aria-controls="fin-destino-listbox" aria-labelledby="fin-destino-rotulo fin-destino-trigger">
					<span class="truncate">Escolha o destino</span>${icone("chevrons-up-down")}
				</button>
				<div id="fin-destino-popover" data-popover aria-hidden="true">
					<header>${icone(
						"search"
					)}<input type="text" value="" placeholder="Buscar carteira ou conta" autocomplete="off" autocorrect="off" spellcheck="false" aria-autocomplete="list" role="combobox" aria-expanded="false" aria-controls="fin-destino-listbox" aria-labelledby="fin-destino-trigger"></header>
					<div role="listbox" id="fin-destino-listbox" aria-orientation="vertical" aria-labelledby="fin-destino-trigger">${opcao(
						"",
						"Escolha o destino"
					)}${grupos}</div>
				</div>
				<input type="hidden" name="fin-destino-value" value="">
			</div>`;
		}

		function novoRep(modo, extra = {}) {
			return {
				modo,
				destino: "",
				saida: null,
				chegada: null,
				saidas: null,
				chegadas: null,
				saidaBusca: null,
				chegadaBusca: null,
				saidaTermo: "",
				chegadaTermo: "",
				saidaSugestao: {},
				chegadaSugestao: {},
				regraSaida: "",
				regraChegada: "",
				carteira: st.dados.carteira,
				valorSaida: 0,
				importadoAte: "",
				confirmouDiferenca: false,
				saldo: 0,
				excedente: 0,
				confirmouExcedente: false,
				gravando: false,
				pedido: 0,
				pedidoChegada: 0,
				pedidoBusca: 0,
				...extra,
			};
		}

		function desenharSaldo() {
			const rep = st.rep;
			const saldo = $("#fin-saldo", passoDinamico);
			const nota = $("#fin-saldo-nota", passoDinamico);
			if (!rep || !saldo) return;
			saldo.textContent = moeda(Math.max(rep.saldo || 0, 0));
			if (nota)
				nota.textContent =
					rep.saldo < -CENTAVO ? `já repassado ${moeda(-rep.saldo)} a mais` : "";
		}

		function abrirRegistrar() {
			const d = st.dados;
			st.rep = novoRep("registrar", { saldo: d.fechamento.saldo });
			passoDinamico.innerHTML = `${cabecalho(
				"Registrar repasse",
				"Escolha as duas pontas no extrato. O Gris sugere o par mais provável."
			)}
				<section class="fin-form">
					<div class="fin-topo">
						<div class="grid gap-2">
							<span class="label" id="fin-destino-rotulo">Destino</span>
							${comboboxDestino(d.destinos)}
							<p class="atv-ajuda">Carteira ou conta que recebeu o dinheiro.</p>
						</div>
						<div class="fin-saldo"><span class="label">Saldo a repassar</span><b id="fin-saldo" class="pg-num"></b><small id="fin-saldo-nota" class="fin-acima"></small></div>
					</div>
					<div class="fin-ponta" id="fin-ponta-saida"><p class="atv-ajuda">Carregando…</p></div>
					<div class="fin-ponta" id="fin-ponta-chegada"></div>
					<div class="fin-valor" id="fin-valor" hidden></div>
					<div id="fin-excedente" class="fin-excedente" aria-live="polite"></div>
					<div class="grid gap-2">
						<label class="label" for="fin-obs">Observação</label>
						<textarea id="fin-obs" class="textarea" rows="2" maxlength="500" placeholder="Opcional"></textarea>
					</div>
					<div id="fin-nota" class="fin-nota" aria-live="polite"></div>
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
					<button type="button" class="btn-primary" id="fin-confirmar" data-fin-acao="confirmar-repasse" disabled>${icone(
						"check"
					)} Registrar repasse</button>
				</footer>`;
			desenharSaldo();
			desenharChegada();
			abrirPasso("dinamico");
			carregarSaidas();
		}

		function abrirVincular(nome) {
			const r = st.dados.repasses.find((x) => x.name === nome);
			if (!r || !r.saida) return;
			st.rep = novoRep("vincular", {
				repasse: r.name,
				destino: `${r.destino_tipo}${SEP}${r.destino}`,
				saida: r.saida.name,
				valorSaida: r.valor,
			});
			passoDinamico.innerHTML = `${cabecalho(
				"Vincular a chegada",
				`Saída de ${esc(moeda(r.valor))} em ${esc(r.saida.data)} para ${esc(r.destino)}.`
			)}
				<section class="fin-form">
					<div class="fin-ponta" id="fin-ponta-chegada"></div>
					<div class="fin-valor" id="fin-valor" hidden></div>
					<div id="fin-nota" class="fin-nota" aria-live="polite"></div>
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
					<button type="button" class="btn-primary" id="fin-confirmar" data-fin-acao="confirmar-repasse" disabled>${icone(
						"link-2"
					)} Vincular chegada</button>
				</footer>`;
			abrirPasso("dinamico");
			carregarChegadas();
		}

		async function confirmarRepasse(botao) {
			const rep = st.rep;
			const confirma = $("#fin-conf-dif", passoDinamico);
			if (Math.abs(rep.diferenca) >= CENTAVO && !(confirma && confirma.checked)) {
				if (confirma) confirma.focus();
				return aviso("error", "Confirme a diferença entre a saída e a chegada.");
			}
			const confirmaExc = $("#fin-conf-exc", passoDinamico);
			if (rep.excedente && !(confirmaExc && confirmaExc.checked)) {
				if (confirmaExc) confirmaExc.focus();
				return aviso("error", "Confirme o repasse acima do saldo.");
			}
			rep.gravando = true;
			botao.disabled = true;
			const [tipo, destino] = rep.destino.split(SEP);
			const r =
				rep.modo === "vincular"
					? await chamar(`${M}vincular_chegada`, {
							atividade: atv.name,
							repasse: rep.repasse,
							transacao_chegada: rep.chegada,
							confirmar_diferenca: confirma && confirma.checked ? 1 : 0,
					  })
					: await chamar(`${M}registrar_repasse`, {
							atividade: atv.name,
							destino_tipo: tipo,
							destino,
							transacao_saida: rep.saida,
							transacao_chegada: rep.chegada || "",
							observacao: ($("#fin-obs", passoDinamico) || {}).value || "",
							confirmar_diferenca: confirma && confirma.checked ? 1 : 0,
							confirmar_excedente: confirmaExc && confirmaExc.checked ? 1 : 0,
					  });
			rep.gravando = false;
			if (st.rep !== rep) return;
			if (!r.ok) {
				desenharRodape();
				return aviso("error", r.erro);
			}
			if (r.dados && r.dados.precisa_confirmar) {
				// Outro financeiro registrou nesse meio-tempo: o saldo mudou e o aviso aparece.
				if (r.dados.excedente) {
					rep.saldo =
						Math.round((rep.saidaEscolhida.valor - r.dados.excedente) * 100) / 100;
					rep.confirmouExcedente = false;
					desenharSaldo();
				}
				desenharRodape();
				return aviso("warning", r.dados.mensagem);
			}
			st.rep = null;
			mudou(r.dados.mensagem);
		}

		function perguntarDesfazer(nome) {
			const r = st.dados.repasses.find((x) => x.name === nome);
			if (!r) return;
			passoDinamico.innerHTML = `${cabecalho(
				`Desfazer o repasse de ${esc(moeda(r.valor))}?`
			)}
				<section>
					<p>${
						r.chegada
							? "A saída e a chegada voltam a ficar como estavam no extrato antes do vínculo"
							: "A saída volta a ficar como estava no extrato antes do registro"
					}, e o valor volta para o saldo a repassar.</p>
					${caixaAviso(
						"info",
						"info",
						"Nada é apagado do extrato: só a marca de repasse sai das transações."
					)}
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar" data-foco>Manter</button>
					<button type="button" class="btn-destructive" data-fin-acao="confirmar-desfazer" data-fin-repasse="${esc(
						r.name
					)}">${icone("undo-2")} Desfazer repasse</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		async function desfazer(botao) {
			botao.disabled = true;
			const r = await chamar(`${M}desfazer_repasse`, {
				atividade: atv.name,
				repasse: botao.dataset.finRepasse,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			mudou(r.dados.mensagem);
		}

		function abrirFinalizar() {
			const d = st.dados;
			const f = d.fechamento;
			const comSaldo = f.saldo > CENTAVO;
			const bloqueios = d.pendencias.filter((p) => p.bloqueia);
			passoDinamico.innerHTML = `${cabecalho(
				`Finalizar ${esc(d.titulo)}?`,
				"Depois de finalizada, a cobrança fica só para consulta."
			)}
				<section>
					<div class="fin-conferencia">
						<div class="pg-linha"><span>Arrecadado</span><span class="pg-num">${esc(
							moeda(f.arrecadado)
						)}</span></div>
						<div class="pg-linha"><span>Repassado</span><span class="pg-num">${esc(
							moeda(f.repassado)
						)}</span></div>
						<div class="pg-linha"><span>Repasses vinculados no extrato</span><span class="pg-num">${
							f.vinculados
						} de ${f.repasses}</span></div>
						${
							f.excedente
								? `<div class="pg-linha pg-linha--total"><b>Repassado a mais que o arrecadado</b><b class="pg-num fin-acima">${esc(
										moeda(f.excedente)
								  )}</b></div>`
								: `<div class="pg-linha pg-linha--total"><b>Saldo não repassado</b><b class="pg-num${
										comSaldo ? " fin-atencao" : ""
								  }">${esc(moeda(f.saldo))}</b></div>`
						}
					</div>
					${
						f.excedente
							? `<div class="atv-aviso fin-aviso-acima">${icone(
									"arrow-up"
							  )}<div>Os repasses passaram ${esc(
									moeda(f.excedente)
							  )} do arrecadado. Confira se o aporte está explicado na observação do repasse.</div></div>`
							: ""
					}
					${bloqueios
						.map((p) =>
							caixaAviso(
								"perigo",
								"circle-alert",
								`${esc(p.texto)}: resolva antes de finalizar.`
							)
						)
						.join("")}
					${
						comSaldo
							? `${caixaAviso(
									"atencao",
									"triangle-alert",
									"Ainda há saldo. Registre o repasse antes ou explique por que o valor fica com o grupo."
							  )}
						<div class="grid gap-2">
							<label class="label" for="fin-justificativa">Justificativa <span class="atv-req" aria-hidden="true">*</span></label>
							<textarea id="fin-justificativa" class="textarea" rows="3" maxlength="1000" placeholder="Ex.: saldo fica no caixa geral para a próxima atividade da seção."></textarea>
						</div>`
							: ""
					}
					<label class="fin-confirma"><input type="checkbox" class="input" id="fin-conferi"> Conferi os pagamentos e os repasses.</label>
				</section>
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
					<button type="button" class="btn-primary" data-fin-acao="confirmar-finalizar"${
						bloqueios.length ? " disabled" : ""
					}>${icone("flag")} Finalizar</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		async function finalizar(botao) {
			const conferi = $("#fin-conferi", passoDinamico);
			const just = $("#fin-justificativa", passoDinamico);
			if (just && just.value.trim().length < 10) {
				just.setAttribute("aria-invalid", "true");
				just.focus();
				return aviso("error", "Explique por que o saldo fica (pelo menos 10 letras).");
			}
			if (!conferi.checked) {
				conferi.focus();
				return aviso("error", "Marque que conferiu os pagamentos e os repasses.");
			}
			botao.disabled = true;
			const r = await chamar(`${M}finalizar`, {
				atividade: atv.name,
				justificativa: just ? just.value.trim() : "",
				conferido: 1,
			});
			botao.disabled = false;
			if (!r.ok) return aviso("error", r.erro);
			mudou(r.dados.mensagem);
		}

		/* ------------------------------------------------------------ eventos */

		document.addEventListener("click", (ev) => {
			const el = ev.target.closest("[data-fin-acao]");
			if (!el || !st.alvo || !st.alvo.contains(el)) return;
			switch (el.dataset.finAcao) {
				case "recarregar":
					return desenhar(st.alvo);
				case "registrar":
					return abrirRegistrar();
				case "vincular":
					return abrirVincular(el.dataset.finRepasse);
				case "desfazer":
					return perguntarDesfazer(el.dataset.finRepasse);
				case "finalizar":
					return abrirFinalizar();
			}
		});

		if (dlg) {
			dlg.addEventListener("click", (ev) => {
				const el = ev.target.closest(
					"[data-fin-acao],[data-fin-saida],[data-fin-chegada]"
				);
				if (!el || !passoDinamico.contains(el)) return;
				const rep = st.rep;
				if (el.dataset.finSaida && rep) {
					rep.saida = el.dataset.finSaida;
					rep.confirmouDiferenca = false;
					rep.confirmouExcedente = false;
					desenharSaida();
					desenharRodape();
					return carregarChegadas();
				}
				if (el.dataset.finChegada && rep) {
					rep.chegada =
						rep.chegada === el.dataset.finChegada ? null : el.dataset.finChegada;
					rep.confirmouDiferenca = false;
					desenharChegada();
					return desenharRodape();
				}
				switch (el.dataset.finAcao) {
					case "buscar": {
						const ponta = el.dataset.finPonta;
						rep[`${ponta}Busca`] = [];
						if (ponta === "saida") desenharSaida();
						else desenharChegada();
						const campo = $(`#fin-busca-${ponta}`, passoDinamico);
						return campo && campo.focus();
					}
					case "fechar-busca": {
						const ponta = el.dataset.finPonta;
						rep[`${ponta}Busca`] = null;
						rep[`${ponta}Termo`] = "";
						return ponta === "saida" ? desenharSaida() : desenharChegada();
					}
					case "confirmar-repasse":
						return confirmarRepasse(el);
					case "confirmar-desfazer":
						return desfazer(el);
					case "confirmar-finalizar":
						return finalizar(el);
				}
			});
			dlg.addEventListener("input", (ev) => {
				const t = ev.target;
				if (!passoDinamico.contains(t)) return;
				if (t.dataset.finBusca && st.rep) return buscar(t.dataset.finBusca, t.value);
				if (t.id === "fin-justificativa") t.removeAttribute("aria-invalid");
			});
			dlg.addEventListener("change", (ev) => {
				const t = ev.target;
				if (!passoDinamico.contains(t) || !st.rep) return;
				if (t.id === "fin-conf-dif") {
					st.rep.confirmouDiferenca = t.checked;
					return;
				}
				if (t.id === "fin-conf-exc") {
					st.rep.confirmouExcedente = t.checked;
					return;
				}
				const select = t.closest && t.closest("#fin-destino");
				if (select && ev.detail && ev.detail.value !== undefined) {
					st.rep.destino = ev.detail.value || "";
					// O destino reordena as saídas (semelhança) e troca as chegadas.
					carregarSaidas();
				}
			});
			dlg.addEventListener("close", () => {
				st.rep = null;
			});
		}

		return { desenhar };
	}

	window.GrisFinanceiroAtividade = { criar };
})();
