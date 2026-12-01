// Modo sessão: a pauta é a navegação; cada item tem o roteiro da mesa e o registro.
// O presidente conduz (abre, encerra e conclui os itens); o secretário registra (resultado,
// votos, eleitos e anotações) e navega pela pauta. As duas telas se acompanham.
(function () {
	const A = window.grisAssembleias;
	const raiz = document.querySelector(".asm-sessao");
	if (!A || !raiz) return;

	let sessao = A.lerJson(raiz.dataset.sessao, {});
	const registra = !!sessao.pode_registrar;
	const conduz = !!sessao.pode_conduzir;
	const estado = { name: sessao.name, modified: sessao.modified };
	let selecionado = sessao.atual;
	let mostrandoGerais = false;
	// Quem não conduz acompanha o item em andamento até navegar por conta própria.
	let seguir = !conduz;

	const RESULTADOS = ["Aprovado por aclamação", "Aprovado", "Reprovado", "Retirado de pauta"];
	const RESULTADOS_COM_VOTOS = ["Aprovado", "Reprovado"];
	const ROTULO_CURTO = {
		"Aprovado por aclamação": "Aclamação",
		"Retirado de pauta": "Retirado",
	};
	const RESULTADOS_DA_CANDIDATURA = ["Eleito", "Suplente", "Não eleito"];
	const CARGOS_DA_ELEICAO = {
		"Eleição da mesa": ["Presidente da mesa", "Secretário da mesa"],
		"Eleição de delegados": ["Delegado"],
		"Eleição da comissão fiscal": ["Comissão Fiscal"],
	};
	const DIRETORIA = "Eleição da diretoria";
	const ASSUNTOS = "Assuntos gerais";
	const EVENTO = "gris_assembleia_sessao";
	const CAMPOS_DO_REGISTRO = ["anotacoes", "resultado", "votos_favor", "votos_contra"];

	const e = A.escapeHtml;
	const itemDe = (nome) => (sessao.itens || []).find((i) => i.name === nome);
	const indiceDe = (nome) => (sessao.itens || []).findIndex((i) => i.name === nome);
	const horaDe = (valor) => String(valor || "").slice(11, 16);
	const presentes = () => Number(sessao.presentes) || 0;

	function agora() {
		const d = new Date();
		const p = (n) => String(n).padStart(2, "0");
		return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(
			d.getMinutes()
		)}:${p(d.getSeconds())}`;
	}

	/** Abstenções = presentes − a favor − contra, como o servidor grava. */
	function abstencoes(item) {
		const votos = (Number(item.votos_favor) || 0) + (Number(item.votos_contra) || 0);
		return presentes() && votos ? Math.max(presentes() - votos, 0) : 0;
	}

	// ─────────────────────────── Gravação e acompanhamento ───────────────────────────

	const indicador = document.querySelector('[data-salvamento="sessao"]');
	let ultimaEdicao = 0;

	/** Junta o estado do servidor ao da tela sem desfazer o que está sendo digitado aqui. */
	function mesclarDoServidor(novo) {
		if (registra) {
			const locais = Object.fromEntries((sessao.itens || []).map((i) => [i.name, i]));
			(novo.itens || []).forEach((i) => {
				const local = locais[i.name];
				if (local) CAMPOS_DO_REGISTRO.forEach((campo) => (i[campo] = local[campo]));
			});
			novo.anotacoes_gerais = sessao.anotacoes_gerais;
			novo.presentes = sessao.presentes;
			novo.inscricoes = sessao.inscricoes;
		}
		sessao = novo;
		estado.modified = novo.modified;
	}

	/** O palco só se redesenha quando ninguém está digitando nele. */
	function palcoLivre() {
		const ativo = document.activeElement;
		return !(ativo && ativo.closest("#se-palco") && ativo.matches("input, textarea"));
	}

	const salvamento = A.criarSalvamentoAutomatico(estado, {
		metodo: "sessao.salvar_sessao",
		aoSalvar(resposta) {
			mesclarDoServidor(resposta.sessao);
			desenharBarra();
			desenharPauta();
		},
	});
	const salvar = (campos) => {
		ultimaEdicao = Date.now();
		salvamento.agendar(campos, indicador);
	};

	let buscando = false;
	async function atualizar() {
		if (buscando || document.hidden || salvamento.temPendencia()) return;
		buscando = true;
		const inicio = Date.now();
		try {
			const resposta = await A.chamar("sessao.ler_sessao", {
				name: sessao.name,
				desde: sessao.modified,
			});
			// Uma edição feita aqui durante a consulta vale mais que a resposta.
			if (!resposta.mudou || ultimaEdicao >= inicio - 1500 || salvamento.temPendencia())
				return;
			const antes = selecionado;
			mesclarDoServidor(resposta);
			if (seguir && !mostrandoGerais) selecionado = sessao.atual;
			desenharBarra();
			desenharPauta();
			if (selecionado !== antes || palcoLivre()) desenharPalco();
		} catch (erro) {
			/* tenta de novo na próxima volta */
		} finally {
			buscando = false;
		}
	}

	// ─────────────────────────── Barra da sessão ───────────────────────────

	function desenharBarra() {
		const estadoSessao = document.getElementById("se-estado");
		if (sessao.hora_termino) {
			estadoSessao.className = "asm-sessao__estado";
			estadoSessao.textContent = `Encerrada às ${sessao.hora_termino}`;
		} else if (sessao.aberta_em) {
			estadoSessao.className = "asm-sessao__estado is-ao-vivo";
			estadoSessao.innerHTML = '<i aria-hidden="true"></i>Em sessão';
		} else {
			estadoSessao.className = "asm-sessao__estado";
			estadoSessao.textContent = "Não iniciada";
		}
		document.getElementById("se-inicio").textContent = sessao.hora_inicio || "—";

		const textoPresentes = document.getElementById("se-presentes-texto");
		if (textoPresentes) textoPresentes.textContent = presentes() || "—";
		const quorum = document.getElementById("se-quorum");
		if (!sessao.votantes) {
			quorum.textContent = "lista não gerada";
		} else {
			const atingido = presentes() >= sessao.quorum;
			quorum.innerHTML = `${sessao.quorum} de ${sessao.votantes}${
				presentes()
					? ` <span class="${
							atingido ? "badge-secondary asm-selo--ok" : "badge-outline"
					  }">${atingido ? "atingido" : "não atingido"}</span>`
					: ""
			}`;
		}

		const presidente = document.getElementById("se-presidente-nome");
		if (presidente) presidente.textContent = sessao.presidente_nome || "a eleger";
		const secretario = document.getElementById("se-secretario-nome");
		if (secretario) secretario.textContent = sessao.secretario_nome || "a eleger";

		const abrir = document.getElementById("se-abrir");
		const encerrar = document.getElementById("se-encerrar");
		if (abrir) abrir.hidden = !!sessao.aberta_em;
		if (encerrar) encerrar.hidden = !sessao.aberta_em || !!sessao.hora_termino;
	}

	// ─────────────────────────── Pauta ───────────────────────────

	function candidaturasDe(cargo) {
		const grupo = ((sessao.inscricoes || {}).cargos || []).find((g) => g.cargo === cargo);
		return (grupo && grupo.candidaturas) || [];
	}

	function resumoDoItem(item) {
		const cargos = CARGOS_DA_ELEICAO[item.finalidade];
		if (cargos) {
			const eleitos = cargos
				.flatMap(candidaturasDe)
				.filter((cand) => cand.resultado === "Eleito")
				.map((cand) => cand.nome.split(" ")[0]);
			return eleitos.length ? `Eleitos: ${eleitos.join(", ")}` : "";
		}
		if (item.finalidade === DIRETORIA) {
			const chapa = ((sessao.inscricoes || {}).chapas || []).find((ch) => ch.eleita);
			return chapa ? `${chapa.titulo} eleita` : "";
		}
		if (!item.resultado) return "";
		return RESULTADOS_COM_VOTOS.includes(item.resultado) &&
			(item.votos_favor || item.votos_contra)
			? `${item.resultado} · ${item.votos_favor} a ${item.votos_contra}`
			: item.resultado;
	}

	function desenharPauta() {
		const itens = sessao.itens || [];
		const feitos = itens.filter((i) => i.concluido).length;
		document.getElementById(
			"se-progresso"
		).textContent = `Pauta · ${feitos} de ${itens.length}`;
		const linhasGerais = (sessao.anotacoes_gerais || "")
			.split("\n")
			.filter((l) => l.trim()).length;
		document.getElementById("se-itens").innerHTML =
			itens
				.map((item, i) => {
					const atual = item.name === sessao.atual && !item.concluido;
					const estadoItem = item.concluido ? "feito" : atual ? "atual" : "aguarda";
					const resumo = item.concluido
						? resumoDoItem(item)
						: atual && item.iniciado_em
						? "em andamento"
						: "";
					return `<li><button type="button" class="asm-sessao__item" data-item="${e(
						item.name
					)}" data-estado="${estadoItem}"${
						!mostrandoGerais && item.name === selecionado ? ' aria-current="step"' : ""
					}>
						<span class="asm-sessao__marca" aria-hidden="true">${
							item.concluido ? A.icone("check", "xs") : i + 1
						}</span>
						<span class="asm-sessao__item-texto"><span>${e(item.titulo)}</span>${
						resumo ? `<small>${e(resumo)}</small>` : ""
					}</span>
					</button></li>`;
				})
				.join("") +
			`<li class="asm-sessao__gerais"><button type="button" class="asm-sessao__item" data-gerais${
				mostrandoGerais ? ' aria-current="step"' : ""
			}>
				<span class="asm-sessao__marca" aria-hidden="true">${A.icone("notebook-pen", "xs")}</span>
				<span class="asm-sessao__item-texto"><span>Anotações gerais</span><small>${
					linhasGerais
						? `${linhasGerais} ${linhasGerais === 1 ? "linha" : "linhas"}`
						: "fora da pauta"
				}</small></span>
			</button></li>`;
	}

	// ─────────────────────────── Palco ───────────────────────────

	function segmentos(opcoes, atual, atributo, rotulo) {
		return `<div class="asm-segmentos" role="group" aria-label="${e(rotulo)}">${opcoes
			.map(
				(o) =>
					`<button type="button" ${atributo}="${e(o)}" title="${e(o)}" aria-pressed="${
						o === atual
					}">${e(ROTULO_CURTO[o] || o)}</button>`
			)
			.join("")}</div>`;
	}

	function aoVivo(item) {
		const insc = sessao.inscricoes || {};
		if (item.finalidade === "Eleição de delegados") {
			return `<p class="asm-palco__fato"><strong>Vagas:</strong> ${insc.vagas_delegados}</p>`;
		}
		if (item.finalidade === "Eleição da comissão fiscal") {
			return `<p class="asm-palco__fato"><strong>Titulares:</strong> ${insc.titulares_cf} · <strong>Suplentes:</strong> ${insc.suplentes_cf}</p>`;
		}
		if (item.finalidade === ASSUNTOS) {
			const assuntos = insc.assuntos || [];
			return assuntos.length
				? `<ol class="asm-palco__assuntos">${assuntos
						.map(
							(a) =>
								`<li>${e(a.conteudo)} <span class="text-muted-foreground">· ${e(
									a.nome || ""
								)}</span></li>`
						)
						.join("")}</ol>`
				: '<p class="asm-palco__fato">Nenhum assunto enviado pelo formulário.</p>';
		}
		return "";
	}

	function eleicaoHtml(item) {
		const cargos = CARGOS_DA_ELEICAO[item.finalidade];
		if (cargos) {
			return cargos
				.map((cargo) => {
					const lista = candidaturasDe(cargo);
					const linhas = lista.length
						? lista
								.map(
									(cand) => `<li class="asm-eleito">
							<span class="asm-eleito__nome">${e(cand.nome)}${
										cand.registro_ativo
											? ""
											: ' <small class="text-muted-foreground">registro a regularizar</small>'
									}${
										cand.origem === "Manual"
											? ' <small class="text-muted-foreground">incluído manualmente</small>'
											: ""
									}</span>
							${
								registra
									? `<div class="asm-segmentos asm-segmentos--pequeno" role="group" aria-label="Resultado de ${e(
											cand.nome
									  )}">${RESULTADOS_DA_CANDIDATURA.map(
											(r) =>
												`<button type="button" data-candidatura="${e(
													cand.name
												)}" data-res="${e(r)}" aria-pressed="${
													cand.resultado === r
												}">${e(r)}</button>`
									  ).join("")}</div>`
									: `<span class="asm-eleito__resultado">${e(
											cand.resultado || "—"
									  )}</span>`
							}
						</li>`
								)
								.join("")
						: '<li class="asm-palco__fato">Nenhum candidato inscrito. Inscrições na hora entram pela mesa e vão para as anotações.</li>';
					return `<div class="asm-palco__grupo"><h4>${e(
						cargo
					)}</h4><ul class="asm-eleitos">${linhas}</ul></div>`;
				})
				.join("");
		}
		if (item.finalidade === DIRETORIA) {
			const chapas = (sessao.inscricoes || {}).chapas || [];
			if (!chapas.length) return '<p class="asm-palco__fato">Nenhuma chapa inscrita.</p>';
			return `<ul class="asm-eleitos">${chapas
				.map(
					(ch) => `<li class="asm-eleito asm-eleito--chapa">
					<span class="asm-eleito__nome">${e(ch.titulo)}<small class="text-muted-foreground">${(
						ch.membros || []
					)
						.map((m) => `${e(m.funcao)}: ${e(m.nome)}`)
						.join(" · ")}</small></span>
					${
						registra
							? `<button type="button" class="asm-chapa-eleita" data-chapa="${e(
									ch.name
							  )}" aria-pressed="${!!ch.eleita}">${A.icone(
									"check",
									"xs"
							  )}<span>Eleita</span></button>`
							: `<span class="asm-eleito__resultado">${
									ch.eleita ? "Eleita" : "—"
							  }</span>`
					}
				</li>`
				)
				.join("")}</ul>`;
		}
		return "";
	}

	/** Votos só na votação contada: a favor e contra; as abstenções vêm dos presentes. */
	function votosHtml(item) {
		if (!RESULTADOS_COM_VOTOS.includes(item.resultado)) return "";
		const soma = (Number(item.votos_favor) || 0) + (Number(item.votos_contra) || 0);
		const aviso = !presentes()
			? "Informe os presentes na barra da sessão para calcular as abstenções."
			: soma > presentes()
			? `A favor e contra somam ${soma}, mais que os ${presentes()} presentes.`
			: "";
		return `<div class="asm-palco__votos" data-votos>
			<label class="asm-palco__campo"><span>A favor</span><input type="number" min="0" class="input" data-voto="votos_favor" value="${
				item.votos_favor || ""
			}" inputmode="numeric"></label>
			<label class="asm-palco__campo"><span>Contra</span><input type="number" min="0" class="input" data-voto="votos_contra" value="${
				item.votos_contra || ""
			}" inputmode="numeric"></label>
			<div class="asm-palco__campo"><span>Abstenções</span><output class="asm-palco__calculado" data-abstencoes>${
				presentes() ? abstencoes(item) : "—"
			}</output></div>
		</div>
		<p class="asm-palco__aviso" data-aviso-votos${aviso ? "" : " hidden"}>${e(aviso)}</p>`;
	}

	function registroHtml(item) {
		const eleicao = eleicaoHtml(item);
		const partes = [];
		if (eleicao) {
			partes.push(
				`<div class="asm-palco__campo"><span>Resultado da eleição</span>${eleicao}</div>`
			);
			// Inscrição na hora (estatuto: aceita até a eleição quando faltam candidatos).
			if (registra && CARGOS_DA_ELEICAO[item.finalidade]) {
				partes.push("<div data-lugar-incluir></div>");
			}
		} else if (item.tem_votacao) {
			if (registra) {
				partes.push(
					`<div class="asm-palco__campo"><span>Resultado</span>${segmentos(
						RESULTADOS,
						item.resultado,
						"data-resultado",
						"Resultado"
					)}</div><div data-bloco-votos>${votosHtml(item)}</div>`
				);
			} else {
				const comVotos =
					RESULTADOS_COM_VOTOS.includes(item.resultado) &&
					(item.votos_favor || item.votos_contra);
				partes.push(
					`<p class="asm-palco__fato"><strong>Resultado:</strong> ${e(
						item.resultado || "ainda não registrado"
					)}${
						comVotos
							? ` · ${item.votos_favor} a favor, ${
									item.votos_contra
							  } contra, ${abstencoes(item)} abstenções`
							: ""
					}</p>`
				);
			}
		}
		partes.push(
			registra
				? `<label class="asm-palco__campo"><span>Anotações do item</span><textarea class="textarea asm-palco__anotacoes" data-anotacoes rows="7" placeholder="Quem apresentou, perguntas, como foi a votação.">${e(
						item.anotacoes
				  )}</textarea></label>`
				: `<div class="asm-palco__campo"><span>Anotações do secretário</span><p class="asm-palco__texto">${
						e(item.anotacoes) ||
						'<span class="text-muted-foreground">Nada anotado ainda.</span>'
				  }</p></div>`
		);
		return partes.join("");
	}

	function rodapeHtml(item) {
		const i = indiceDe(item.name);
		const anterior = sessao.itens[i - 1];
		const proximo = sessao.itens[i + 1];
		const voltar = anterior
			? `<button type="button" class="btn-ghost" data-ir="${e(anterior.name)}">${A.icone(
					"arrow-left"
			  )}<span>Item ${i}</span></button>`
			: "<span></span>";
		if (!conduz) {
			const irAtual =
				sessao.atual && sessao.atual !== item.name
					? `<button type="button" class="btn-outline" data-seguir>Ir para o item em andamento</button>`
					: "";
			return `${voltar}<div class="asm-acoes">${irAtual}${
				proximo
					? `<button type="button" class="btn-ghost" data-ir="${e(
							proximo.name
					  )}"><span>Item ${i + 2}</span>${A.icone("arrow-right")}</button>`
					: ""
			}</div>`;
		}
		if (item.concluido) {
			return `${voltar}<div class="asm-acoes">
				<button type="button" class="btn-outline" data-reabrir>Reabrir item</button>
				${
					proximo
						? `<button type="button" class="btn-primary" data-ir="${e(
								proximo.name
						  )}"><span>Ir para o item ${i + 2}</span>${A.icone(
								"arrow-right"
						  )}</button>`
						: ""
				}
			</div>`;
		}
		return `${voltar}<div class="asm-acoes">
			<span class="asm-palco__atalho"><kbd>Ctrl</kbd> <kbd>Enter</kbd></span>
			<button type="button" class="btn-primary" data-concluir><span>${
				proximo ? `Concluir e ir para o item ${i + 2}` : "Concluir o último item"
			}</span>${A.icone(proximo ? "arrow-right" : "check")}</button>
		</div>`;
	}

	function desenharGerais() {
		document.getElementById("se-palco").innerHTML = `<div class="asm-palco__cabeca">
				<h2 class="asm-palco__titulo">Anotações gerais</h2>
				<p class="asm-palco__meta">O que não é de um item da pauta: chegada de pessoas, questão de ordem, intervalo. Entra na ata pelo horário.</p>
			</div>
			${
				registra
					? `<textarea class="textarea asm-palco__anotacoes" data-gerais-texto rows="14" aria-label="Anotações gerais">${e(
							sessao.anotacoes_gerais
					  )}</textarea>`
					: `<p class="asm-palco__texto">${
							e(sessao.anotacoes_gerais) ||
							'<span class="text-muted-foreground">Nada anotado ainda.</span>'
					  }</p>`
			}`;
	}

	// ─── Inclusão de candidato na hora ───

	const formIncluir = document.getElementById("se-incluir");
	const guardaIncluir = document.getElementById("se-incluir-guarda");
	let cargoIncluir = null;

	/** Põe o formulário no item de eleição aberto, com os cargos daquele item. */
	function posicionarInclusao(item) {
		if (!formIncluir) return;
		const lugar = document.querySelector("#se-palco [data-lugar-incluir]");
		if (!lugar || !item) return;
		const cargos = CARGOS_DA_ELEICAO[item.finalidade] || [];
		if (!cargos.includes(cargoIncluir)) cargoIncluir = cargos[0];
		const seletor = document.getElementById("se-incluir-cargos");
		seletor.hidden = cargos.length < 2;
		seletor.innerHTML = cargos
			.map(
				(cargo) =>
					`<button type="button" data-cargo-incluir="${e(cargo)}" aria-pressed="${
						cargo === cargoIncluir
					}">${e(cargo)}</button>`
			)
			.join("");
		lugar.appendChild(formIncluir);
	}

	formIncluir?.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-cargo-incluir]");
		if (!botao) return;
		cargoIncluir = botao.dataset.cargoIncluir;
		formIncluir.querySelectorAll("[data-cargo-incluir]").forEach((b) => {
			b.setAttribute("aria-pressed", String(b === botao));
		});
	});

	formIncluir?.addEventListener("submit", async (evento) => {
		evento.preventDefault();
		const pessoa = A.valorDoSelect("se-incluir-pessoa");
		if (!pessoa) {
			A.toast("error", "Escolha a pessoa.");
			return;
		}
		const botao = document.getElementById("se-incluir-enviar");
		botao.disabled = true;
		try {
			const resposta = await A.chamar("formularios.adicionar_inscricao", {
				assembleia: sessao.name,
				cargo: cargoIncluir,
				pessoa,
				observacao: document.getElementById("se-incluir-observacao").value.trim(),
			});
			// A lista de candidatos vem do servidor; o resto do que se digitou aqui fica.
			const novo = await A.chamar("sessao.ler_sessao", { name: sessao.name });
			const inscricoes = novo.inscricoes;
			mesclarDoServidor(novo);
			sessao.inscricoes = inscricoes;
			A.definirComponente("se-incluir-pessoa", "");
			desenharPauta();
			desenharPalco();
			A.toast("success", "Candidato incluído. Fica registrado que a inclusão foi manual.");
			if (resposta.aviso) A.toast("warning", resposta.aviso);
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	});

	function desenharPalco() {
		// O formulário de inclusão sai do palco antes de ele ser redesenhado.
		if (formIncluir && guardaIncluir) guardaIncluir.appendChild(formIncluir);
		if (mostrandoGerais) {
			desenharGerais();
			return;
		}
		const palco = document.getElementById("se-palco");
		const item = itemDe(selecionado);
		if (!item) {
			palco.innerHTML = '<p class="asm-palco__fato">A pauta está vazia.</p>';
			return;
		}
		const i = indiceDe(item.name);
		const meta = [
			`Item ${i + 1} de ${sessao.itens.length}`,
			item.tem_votacao ? "Votação" : "",
			item.iniciado_em ? `iniciado às ${horaDe(item.iniciado_em)}` : "",
			item.concluido_em ? `concluído às ${horaDe(item.concluido_em)}` : "",
		]
			.filter(Boolean)
			.join(" · ");
		palco.innerHTML = `<div class="asm-palco__cabeca">
				<h2 class="asm-palco__titulo">${e(item.titulo)}</h2>
				<p class="asm-palco__meta">${e(meta)}</p>
			</div>
			<div class="asm-palco__grade">
				<section class="asm-palco__roteiro" aria-label="Roteiro para a mesa">
					<h3>Roteiro para a mesa</h3>
					<div class="asm-markdown">${item.orientacao_html || ""}</div>
					${aoVivo(item)}
					${
						sessao.orientacoes_gerais_html
							? `<details class="asm-palco__lembretes"><summary>Tipos de votação e lembretes do estatuto</summary><div class="asm-markdown">${sessao.orientacoes_gerais_html}</div></details>`
							: ""
					}
				</section>
				<section class="asm-palco__registro" aria-label="Registro do item">
					<h3>Registro</h3>
					${registroHtml(item)}
				</section>
			</div>
			<div class="asm-palco__rodape">${rodapeHtml(item)}</div>`;
		posicionarInclusao(item);
	}

	function desenharTudo() {
		desenharBarra();
		desenharPauta();
		desenharPalco();
	}

	// ─────────────────────────── Ações ───────────────────────────

	function irPara(nome) {
		mostrandoGerais = false;
		selecionado = nome;
		const item = itemDe(nome);
		// Quem conduz, ao abrir um item ainda não começado com a sessão aberta, marca o início.
		if (conduz && item && sessao.aberta_em && !item.iniciado_em && !item.concluido) {
			item.iniciado_em = agora();
			sessao.atual = item.name;
			salvar({ itens: { [nome]: { iniciar: 1 } } });
		}
		desenharPauta();
		desenharPalco();
		document.getElementById("se-palco").focus({ preventScroll: true });
	}

	function definirSeguir(valor) {
		seguir = valor;
		const chave = A.switchDe("se-seguir");
		if (chave) chave.checked = valor;
	}

	function concluir() {
		if (!conduz || mostrandoGerais) return;
		const item = itemDe(selecionado);
		if (!item || item.concluido) return;
		const proximo = sessao.itens[indiceDe(item.name) + 1];
		const campos = { itens: { [item.name]: { concluido: 1 } } };
		item.concluido = 1;
		item.concluido_em = agora();
		item.iniciado_em = item.iniciado_em || item.concluido_em;
		if (proximo && sessao.aberta_em && !proximo.iniciado_em && !proximo.concluido) {
			campos.itens[proximo.name] = { iniciar: 1 };
			proximo.iniciado_em = agora();
		}
		salvar(campos);
		sessao.atual = proximo ? proximo.name : item.name;
		if (proximo) selecionado = proximo.name;
		desenharPauta();
		desenharPalco();
		document.getElementById("se-palco").focus({ preventScroll: true });
		window.scrollTo({ top: raiz.offsetTop - 80, behavior: "smooth" });
	}

	function atualizarVotos(item) {
		const bloco = document.querySelector("[data-bloco-votos]");
		if (!bloco) return;
		const saida = bloco.querySelector("[data-abstencoes]");
		const aviso = bloco.querySelector("[data-aviso-votos]");
		if (!saida) {
			bloco.innerHTML = votosHtml(item);
			return;
		}
		const soma = (Number(item.votos_favor) || 0) + (Number(item.votos_contra) || 0);
		saida.textContent = presentes() ? abstencoes(item) : "—";
		const texto = !presentes()
			? "Informe os presentes na barra da sessão para calcular as abstenções."
			: soma > presentes()
			? `A favor e contra somam ${soma}, mais que os ${presentes()} presentes.`
			: "";
		aviso.textContent = texto;
		aviso.hidden = !texto;
	}

	raiz.addEventListener("click", (evento) => {
		const alvo = evento.target;
		const item = alvo.closest("[data-item]");
		if (item) {
			if (!conduz) definirSeguir(item.dataset.item === sessao.atual);
			irPara(item.dataset.item);
			return;
		}
		if (alvo.closest("[data-gerais]")) {
			mostrandoGerais = true;
			desenharPauta();
			desenharPalco();
			return;
		}
		const ir = alvo.closest("[data-ir]");
		if (ir) {
			if (!conduz) definirSeguir(ir.dataset.ir === sessao.atual);
			irPara(ir.dataset.ir);
			return;
		}
		if (alvo.closest("[data-seguir]")) {
			definirSeguir(true);
			irPara(sessao.atual);
			return;
		}
		if (conduz && alvo.closest("[data-concluir]")) {
			concluir();
			return;
		}
		if (conduz && alvo.closest("[data-reabrir]")) {
			const atual = itemDe(selecionado);
			atual.concluido = 0;
			atual.concluido_em = "";
			sessao.atual = atual.name;
			salvar({ itens: { [atual.name]: { concluido: 0 } } });
			desenharPauta();
			desenharPalco();
			return;
		}
		if (!registra) return;
		const resultado = alvo.closest("[data-resultado]");
		if (resultado) {
			const atual = itemDe(selecionado);
			const valor = resultado.dataset.resultado;
			atual.resultado = atual.resultado === valor ? "" : valor;
			resultado.parentElement.querySelectorAll("[data-resultado]").forEach((b) => {
				b.setAttribute("aria-pressed", String(b.dataset.resultado === atual.resultado));
			});
			const campos = { resultado: atual.resultado };
			if (!RESULTADOS_COM_VOTOS.includes(atual.resultado)) {
				// Aclamação e retirada não têm votos.
				atual.votos_favor = 0;
				atual.votos_contra = 0;
				campos.votos_favor = 0;
				campos.votos_contra = 0;
			}
			salvar({ itens: { [atual.name]: campos } });
			document.querySelector("[data-bloco-votos]").innerHTML = votosHtml(atual);
			return;
		}
		const res = alvo.closest("[data-candidatura]");
		if (res) {
			const cand = ((sessao.inscricoes || {}).cargos || [])
				.flatMap((g) => g.candidaturas || [])
				.find((c) => c.name === res.dataset.candidatura);
			if (!cand) return;
			cand.resultado = cand.resultado === res.dataset.res ? "" : res.dataset.res;
			res.parentElement.querySelectorAll("[data-res]").forEach((b) => {
				b.setAttribute("aria-pressed", String(b.dataset.res === cand.resultado));
			});
			salvar({ candidaturas: { [cand.name]: cand.resultado } });
			return;
		}
		const chapa = alvo.closest("[data-chapa]");
		if (chapa) {
			const chapas = (sessao.inscricoes || {}).chapas || [];
			const escolhida = chapas.find((ch) => ch.name === chapa.dataset.chapa);
			const eleita = !escolhida.eleita;
			chapas.forEach((ch) => {
				ch.eleita = ch === escolhida ? eleita : false;
			});
			raiz.querySelectorAll("[data-chapa]").forEach((b) => {
				b.setAttribute(
					"aria-pressed",
					String(chapas.find((ch) => ch.name === b.dataset.chapa).eleita)
				);
			});
			salvar({ chapas: { [escolhida.name]: eleita ? 1 : 0 } });
		}
	});

	raiz.addEventListener("input", (evento) => {
		if (!registra) return;
		const alvo = evento.target;
		if (alvo.matches("[data-anotacoes]")) {
			itemDe(selecionado).anotacoes = alvo.value;
			salvar({ itens: { [selecionado]: { anotacoes: alvo.value } } });
		} else if (alvo.matches("[data-voto]")) {
			const item = itemDe(selecionado);
			item[alvo.dataset.voto] = Math.max(parseInt(alvo.value, 10) || 0, 0);
			atualizarVotos(item);
			const soma = (item.votos_favor || 0) + (item.votos_contra || 0);
			// Acima dos presentes o servidor recusa: espera a correção antes de gravar.
			if (!presentes() || soma <= presentes()) {
				salvar({
					itens: {
						[selecionado]: {
							votos_favor: item.votos_favor || 0,
							votos_contra: item.votos_contra || 0,
						},
					},
				});
			}
		} else if (alvo.matches("[data-gerais-texto]")) {
			sessao.anotacoes_gerais = alvo.value;
			salvar({ ata: { anotacoes_secretario: alvo.value } });
			desenharPauta();
		} else if (alvo.id === "se-presentes") {
			sessao.presentes = Math.max(parseInt(alvo.value, 10) || 0, 0);
			salvar({ ata: { ata_presentes: sessao.presentes } });
			desenharBarra();
			const item = itemDe(selecionado);
			if (item && !mostrandoGerais) atualizarVotos(item);
		}
	});

	["presidente", "secretario"].forEach((chave) => {
		document.getElementById(`se-${chave}`)?.addEventListener("change", (evento) => {
			const valor = (evento.detail && evento.detail.value) ?? A.valorDoSelect(`se-${chave}`);
			salvar({ ata: { [chave]: valor || "" } });
		});
	});

	document.getElementById("se-abrir")?.addEventListener("click", async () => {
		const primeiro = itemDe(sessao.atual) || (sessao.itens || [])[0];
		const campos = { abrir: 1 };
		if (primeiro && !primeiro.iniciado_em && !primeiro.concluido) {
			campos.itens = { [primeiro.name]: { iniciar: 1 } };
			primeiro.iniciado_em = agora();
		}
		salvar(campos);
		try {
			await salvamento.gravarAgora();
			A.toast("success", "Sessão aberta. O horário de início foi registrado.");
		} catch (erro) {
			A.toast("error", erro.message);
		}
		desenharTudo();
	});

	document.getElementById("se-encerrar")?.addEventListener("click", () => {
		frappe.confirm(
			"Encerrar a sessão agora? O horário de término vai para a ata.",
			async () => {
				salvar({ encerrar: 1 });
				try {
					await salvamento.gravarAgora();
					A.toast("success", "Sessão encerrada.");
				} catch (erro) {
					A.toast("error", erro.message);
				}
				desenharTudo();
			}
		);
	});

	// Anotação geral: fora da pauta, com o horário e o item em andamento.
	const dialogAnotacao = document.getElementById("dialog-anotacao-geral");
	const campoAnotacao = document.getElementById("anotacao-geral-texto");

	function abrirAnotacao() {
		if (!dialogAnotacao) return;
		campoAnotacao.value = "";
		dialogAnotacao.showModal();
		campoAnotacao.focus();
	}

	function anotar() {
		const texto = campoAnotacao.value.trim();
		if (!texto) {
			dialogAnotacao.close();
			return;
		}
		const andamento = itemDe(sessao.atual);
		const contexto = andamento ? ` · durante o item ${indiceDe(andamento.name) + 1}` : "";
		const linha = `- **${agora().slice(11, 16)}${contexto}** ${texto.replace(
			/\s*\n\s*/g,
			" "
		)}`;
		sessao.anotacoes_gerais = sessao.anotacoes_gerais
			? `${sessao.anotacoes_gerais.replace(/\s+$/, "")}\n${linha}`
			: linha;
		salvar({ ata: { anotacoes_secretario: sessao.anotacoes_gerais } });
		dialogAnotacao.close();
		desenharPauta();
		if (mostrandoGerais) desenharPalco();
		A.toast("success", "Anotação registrada.");
	}

	document.getElementById("se-anotar")?.addEventListener("click", abrirAnotacao);
	document.getElementById("btn-anotar")?.addEventListener("click", anotar);
	campoAnotacao?.addEventListener("keydown", (evento) => {
		if (evento.key === "Enter" && !evento.shiftKey) {
			evento.preventDefault();
			anotar();
		}
	});

	document.addEventListener("keydown", (evento) => {
		if (!(evento.ctrlKey || evento.metaKey)) return;
		if (document.querySelector("dialog[open]")) return;
		if (evento.key === "Enter" && conduz) {
			evento.preventDefault();
			concluir();
		} else if (evento.key === "." && registra) {
			evento.preventDefault();
			abrirAnotacao();
		}
	});

	A.switchDe("se-seguir")?.addEventListener("change", (evento) => {
		seguir = evento.target.checked;
		if (seguir) irPara(sessao.atual);
	});

	// Cada tela acompanha a outra: consulta leve a cada 5 s e, com o socket do Frappe
	// disponível, o aviso chega na hora.
	setInterval(atualizar, 5000);
	document.addEventListener("visibilitychange", atualizar);
	try {
		if (window.frappe && frappe.realtime && frappe.realtime.init) {
			frappe.realtime.init();
			frappe.realtime.on(EVENTO, (mensagem) => {
				if (mensagem && mensagem.name === sessao.name) atualizar();
			});
		}
	} catch (erro) {
		/* fica a consulta periódica */
	}

	desenharTudo();
})();
