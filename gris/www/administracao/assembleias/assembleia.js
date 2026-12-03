// Página da assembleia, em quatro etapas: Edital, Inscrições, Sessão e Ata.
// Tudo grava pelo salvamento automático (`pagina.salvar_campos`), numa fila só.
(function () {
	const A = window.grisAssembleias;
	const raiz = document.querySelector(".asm-assembleia");
	if (!A || !raiz) return;

	let dados = A.lerJson(raiz.dataset.dados, {});
	const finalidades = A.lerJson(raiz.dataset.finalidades, []);
	const publicado = !!(dados.edital && dados.edital.publicado);

	// Estado compartilhado pelas gravações: cada uma devolve o `modified` novo.
	const estado = { name: dados.name, modified: dados.modified, assinaturas: dados.assinaturas };
	const indicador = document.querySelector('[data-salvamento="pagina"]');

	// Aviso guardado antes de recarregar (ex.: edital publicado sem o PDF final).
	const avisoPendente = sessionStorage.getItem("asm-aviso");
	if (avisoPendente) {
		sessionStorage.removeItem("asm-aviso");
		const [categoria, texto] = avisoPendente.includes("|")
			? avisoPendente.split("|", 2)
			: ["warning", avisoPendente];
		setTimeout(() => A.toast(categoria, texto), 300);
	}

	document.querySelectorAll("[data-data-br]").forEach((el) => {
		el.textContent = A.dataBR(el.dataset.dataBr);
	});
	["dialog-previa-edital", "dialog-publicar"].forEach((id) =>
		A.calendariosPorCimaDoDialog(document.getElementById(id))
	);

	// ─────────────────────────── Salvamento automático ───────────────────────────

	let editorPauta = null;
	let ata = A.lerJson(raiz.dataset.ata, {});

	const salvamento = A.criarSalvamentoAutomatico(estado, {
		metodo: "pagina.salvar_campos",
		aoSalvar(resposta) {
			if ("marcadores" in resposta) {
				ata.marcadores = resposta.marcadores;
				desenharStatusDaAta();
			}
			if (!resposta.pagina) return;
			// Data, tipo, primeira convocação ou pauta trocada mudam título e prazos.
			if (resposta.recarregar) {
				sessionStorage.setItem("asm-aviso", "success|Dados salvos.");
				window.location.reload();
				return;
			}
			dados = resposta.pagina;
			if (editorPauta) editorPauta.sincronizarNomes(dados.pauta);
			desenharInscricoes();
			desenharTarefas();
			desenharEtapas();
			desenharResumoDaSessao();
		},
	});

	const salvar = (campos) => salvamento.agendar(campos, indicador);

	// ─────────────────────────── Etapas ───────────────────────────

	const ETAPAS = ["edital", "inscricoes", "sessao", "ata"];
	const ICONE_DO_TOM = {
		alerta: "triangle-alert",
		aviso: "circle-alert",
		info: "calendar-clock",
	};
	const tablist = document.querySelector("#asm-etapas [role=tablist]");

	function desenharEtapas() {
		const etapas = dados.etapas || {};
		(etapas.itens || []).forEach((item, i) => {
			const aba = tablist?.querySelector(`[data-etapa="${item.chave}"]`);
			if (!aba) return;
			aba.dataset.estado = item.estado;
			aba.querySelector("[data-estado-etapa]").textContent = item.descricao;
			aba.querySelector(".asm-etapa__marca").innerHTML =
				item.estado === "feito" ? A.icone("check", "xs") : String(i + 1);
		});

		const alvo = document.getElementById("asm-proximo");
		const p = etapas.proximo;
		alvo.innerHTML = p
			? `<div class="asm-proximo" data-tom="${A.escapeHtml(p.tom)}" role="status">
				${A.icone(ICONE_DO_TOM[p.tom] || "calendar-clock")}
				<div class="asm-proximo__texto">
					<p class="asm-proximo__titulo">${A.escapeHtml(p.titulo)}</p>
					<p class="asm-proximo__descricao">${A.escapeHtml(p.texto)}</p>
				</div>
				<button type="button" class="${
					p.tom === "alerta" ? "btn-sm-primary" : "btn-sm-outline"
				}" data-ir-etapa="${A.escapeHtml(p.etapa)}" data-alvo="${A.escapeHtml(
					p.alvo || ""
			  )}"><span>${A.escapeHtml(p.acao)}</span>${A.icone("arrow-right")}</button>
			</div>`
			: "";
	}

	function mostrarMomento(momento) {
		document.querySelectorAll("[data-momento]").forEach((botao) => {
			botao.setAttribute("aria-pressed", String(botao.dataset.momento === momento));
		});
		document.querySelectorAll("[data-momento-painel]").forEach((painel) => {
			painel.hidden = painel.dataset.momentoPainel !== momento;
		});
	}

	/** Seleciona a aba direto, sem `click()`: na carga da página o script das abas do
	 * Basecoat pode ainda não ter ligado o clique. */
	function selecionarAba(aba) {
		tablist.querySelectorAll("[role=tab]").forEach((outra) => {
			const ativa = outra === aba;
			outra.setAttribute("aria-selected", String(ativa));
			outra.setAttribute("tabindex", ativa ? "0" : "-1");
			const painel = document.getElementById(outra.getAttribute("aria-controls"));
			if (painel) painel.hidden = !ativa;
		});
		history.replaceState(null, "", `#${aba.dataset.etapa}`);
	}

	function irParaEtapa(chave, alvoId) {
		const aba = tablist?.querySelector(`[data-etapa="${chave}"]`);
		if (!aba) return;
		selecionarAba(aba);
		const alvo = alvoId && document.getElementById(alvoId);
		if (!alvo) return;
		const painelDoMomento = alvo.closest("[data-momento-painel]");
		if (painelDoMomento && painelDoMomento.hidden) {
			mostrarMomento(painelDoMomento.dataset.momentoPainel);
		}
		alvo.scrollIntoView({ behavior: "smooth", block: "start" });
	}

	// A etapa vai na URL (#edital, #inscricoes, #sessao, #ata) para dar para linkar direto.
	tablist?.addEventListener("click", (evento) => {
		const aba = evento.target.closest("[data-etapa]");
		if (aba) history.replaceState(null, "", `#${aba.dataset.etapa}`);
	});
	const etapaDaUrl = window.location.hash.slice(1);
	if (ETAPAS.includes(etapaDaUrl)) irParaEtapa(etapaDaUrl);
	// Link para outra etapa, ou voltar no histórico, troca a etapa sem recarregar.
	window.addEventListener("hashchange", () => {
		const etapa = window.location.hash.slice(1);
		if (ETAPAS.includes(etapa)) irParaEtapa(etapa);
	});

	raiz.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-ir-etapa]");
		if (botao) irParaEtapa(botao.dataset.irEtapa, botao.dataset.alvo);
	});

	document.querySelectorAll("[data-momento]").forEach((botao) => {
		botao.addEventListener("click", () => mostrarMomento(botao.dataset.momento));
	});

	desenharEtapas();

	// ─────────────────────────── Tarefas do checklist ───────────────────────────

	function detalheDaTarefa(e) {
		if (e.chave === "divulgar_edital") {
			return e.concluido
				? "Marcada ao publicar o edital."
				: `Prazo: ${A.dataBR(dados.prazo_edital)}. Marcada sozinha ao publicar o edital.`;
		}
		if (e.chave === "separar_materiais" && (dados.materiais || []).length) {
			return dados.materiais.map(A.escapeHtml).join(" · ");
		}
		if (e.concluido && e.concluido_por) {
			return `Marcada por ${A.escapeHtml(e.concluido_por)}${
				e.concluido_em ? ` em ${A.dataBR(e.concluido_em)}` : ""
			}`;
		}
		return "";
	}

	function desenharTarefas() {
		const porChave = Object.fromEntries((dados.checklist || []).map((e) => [e.chave, e]));
		document.querySelectorAll("[data-tarefas]").forEach((lista) => {
			const tarefas = lista.dataset.tarefas
				.split(",")
				.map((chave) => porChave[chave])
				.filter(Boolean);
			const secao = lista.closest(".asm-tarefas");
			secao.hidden = !tarefas.length;
			const feitas = tarefas.filter((e) => e.concluido).length;
			secao.querySelector("[data-progresso]").textContent = `${feitas} de ${tarefas.length}`;
			lista.innerHTML = tarefas
				.map((e) => {
					const detalhe = detalheDaTarefa(e);
					return `<li><label class="asm-checklist__item">
						<input type="checkbox" class="input" data-tarefa="${A.escapeHtml(e.chave)}"${
						e.concluido ? " checked" : ""
					}${e.automatico ? " disabled" : ""}>
						<span><span>${A.escapeHtml(e.titulo)}</span>${
						detalhe ? `<span class="asm-checklist__detalhe">${detalhe}</span>` : ""
					}</span>
					</label></li>`;
				})
				.join("");
		});
	}

	raiz.addEventListener("change", (evento) => {
		const caixa = evento.target.closest("[data-tarefa]");
		if (!caixa) return;
		const chave = caixa.dataset.tarefa;
		const tarefa = (dados.checklist || []).find((e) => e.chave === chave);
		if (tarefa) tarefa.concluido = caixa.checked ? 1 : 0;
		const secao = caixa.closest(".asm-tarefas");
		const caixas = secao.querySelectorAll("[data-tarefa]");
		const feitas = Array.from(caixas).filter((c) => c.checked).length;
		secao.querySelector("[data-progresso]").textContent = `${feitas} de ${caixas.length}`;
		salvar({ checklist: { [chave]: caixa.checked ? 1 : 0 } });
	});

	desenharTarefas();

	// ─────────────────────────── 1. Edital: convocação ───────────────────────────

	document.getElementById("vg-data")?.addEventListener("datepicker:change", () => {
		const valor = A.valorDaData("vg-data");
		if (valor && valor !== dados.data) salvar({ dados: { data: valor } });
	});

	const dialogTrocarPauta = document.getElementById("dialog-trocar-pauta");
	let tipoEscolhido = null;
	document.getElementById("vg-tipo")?.addEventListener("change", (evento) => {
		const tipo = (evento.detail && evento.detail.value) || A.valorDoSelect("vg-tipo");
		if (!tipo || tipo === dados.tipo) return;
		tipoEscolhido = tipo;
		dialogTrocarPauta.showModal();
	});
	function trocarTipo(trocarPauta) {
		const tipo = tipoEscolhido;
		tipoEscolhido = null;
		dialogTrocarPauta.close();
		salvar({ dados: { tipo, trocar_pauta: trocarPauta ? 1 : 0 } });
		salvamento.gravarAgora().catch((erro) => A.toast("error", erro.message));
	}
	document.getElementById("btn-trocar-pauta")?.addEventListener("click", () => trocarTipo(true));
	document
		.getElementById("btn-manter-pauta")
		?.addEventListener("click", () => trocarTipo(false));
	// Fechar o diálogo sem escolher desfaz a troca na tela.
	dialogTrocarPauta?.addEventListener("close", () => {
		if (tipoEscolhido) {
			tipoEscolhido = null;
			A.definirComponente("vg-tipo", dados.tipo);
		}
	});

	// A segunda convocação acompanha a primeira (+30 min).
	const horaPrimeira = document.getElementById("vg-hora-primeira");
	const horaSegunda = document.getElementById("vg-hora-segunda");
	horaPrimeira?.addEventListener("change", () => {
		const [h, m] = horaPrimeira.value.split(":").map(Number);
		if (Number.isNaN(h) || Number.isNaN(m)) return;
		const total = (h * 60 + m + 30) % (24 * 60);
		horaSegunda.value = `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(
			total % 60
		).padStart(2, "0")}`;
		salvar({ dados: { hora_primeira: horaPrimeira.value, hora_segunda: horaSegunda.value } });
	});
	horaSegunda?.addEventListener("change", () => {
		salvar({ dados: { hora_segunda: horaSegunda.value } });
	});

	document.getElementById("vg-local")?.addEventListener("input", (evento) => {
		const local = evento.target.value.trim();
		if (local) salvar({ dados: { local } });
		// A prévia lê o local gravado: espera o salvamento.
		setTimeout(() => {
			ultimaPrevia = "";
			agendarPrevia();
		}, 1500);
	});

	// ─────────────────────────── 1. Edital: pauta e textos ───────────────────────────

	function payloadDoEdital() {
		return {
			pauta: editorPauta.itens(),
			texto_topo: document.getElementById("ed-topo").value,
			texto_rodape: document.getElementById("ed-rodape").value,
			data_publicacao: A.valorDaData("ed-data-publicacao"),
			incluir_links: A.switchDe("ed-links")?.checked ? 1 : 0,
		};
	}

	// Prévia ao vivo, ao lado da edição em telas largas. Vem do servidor (as variáveis
	// são resolvidas lá) a partir do que está na tela, sem gravar.
	const previaViva = document.getElementById("ed-previa-viva");
	const telaLarga = window.matchMedia("(min-width: 1280px)");
	let timerDaPrevia = null;
	let ultimaPrevia = "";

	async function atualizarPrevia() {
		if (!previaViva || !telaLarga.matches) return;
		const payload = publicado ? null : JSON.stringify(payloadDoEdital());
		if (payload && payload === ultimaPrevia) return;
		ultimaPrevia = payload;
		const estadoPrevia = document.getElementById("ed-previa-estado");
		previaViva.classList.add("is-atualizando");
		try {
			const resposta = await A.chamar("pagina.previa_edital", { name: dados.name, payload });
			previaViva.innerHTML = resposta.html; // sanitizado no servidor
			estadoPrevia.textContent = "papel timbrado só no documento gerado";
		} catch (erro) {
			ultimaPrevia = "";
			estadoPrevia.textContent = erro.message;
		} finally {
			previaViva.classList.remove("is-atualizando");
		}
	}

	const agendarPrevia = () => {
		clearTimeout(timerDaPrevia);
		timerDaPrevia = setTimeout(atualizarPrevia, 500);
	};

	function contarPauta() {
		const contagem = document.getElementById("ed-contagem");
		// Publicado, a pauta é só leitura e não tem campos de título para contar.
		const n = publicado
			? (dados.pauta || []).length
			: editorPauta.itens().filter((i) => i.titulo).length;
		if (contagem) contagem.textContent = `· ${n} ${n === 1 ? "item" : "itens"}`;
	}

	const agendarEdital = () => {
		contarPauta();
		agendarPrevia();
		if (!publicado) salvar({ edital: payloadDoEdital() });
	};

	editorPauta = A.criarPautaCompacta(document.getElementById("ed-pauta"), dados.pauta, {
		finalidades,
		somenteLeitura: publicado,
		aoMudar: agendarEdital,
	});
	contarPauta();
	atualizarPrevia();
	telaLarga.addEventListener("change", atualizarPrevia);
	document
		.getElementById("ed-adicionar")
		?.addEventListener("click", () => editorPauta.adicionar());
	["ed-topo", "ed-rodape"].forEach((id) =>
		document.getElementById(id)?.addEventListener("input", agendarEdital)
	);
	// Textos com as variáveis em badges; o textarea segue guardando o texto com chaves.
	const variaveis = A.lerJson(raiz.dataset.variaveis, []);
	const editoresDeTexto = ["ed-topo", "ed-rodape"]
		.map((id) => document.getElementById(id))
		.filter(Boolean)
		.map((campo) => A.criarEditorDeVariaveis(campo, { variaveis, somenteLeitura: publicado }));
	const paleta = document.querySelector(".asm-paleta");
	if (paleta) A.ligarPaletaDeVariaveis(paleta, editoresDeTexto);
	A.switchDe("ed-links")?.addEventListener("change", agendarEdital);
	document
		.getElementById("ed-data-publicacao")
		?.addEventListener("datepicker:change", agendarEdital);

	document.getElementById("ed-previa")?.addEventListener("click", async (evento) => {
		const botao = evento.currentTarget;
		botao.disabled = true;
		try {
			const resposta = await A.chamar("pagina.previa_edital", {
				name: dados.name,
				payload: publicado ? null : JSON.stringify(payloadDoEdital()),
			});
			// HTML sanitizado no servidor (markdown_em_html).
			document.getElementById("previa-edital").innerHTML = resposta.html;
			document.getElementById("dialog-previa-edital").showModal();
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	});

	function restaurar(pergunta, metodo) {
		frappe.confirm(pergunta, async () => {
			try {
				await salvamento.gravarAgora();
				await A.chamar(metodo, { name: dados.name });
				window.location.reload();
			} catch (erro) {
				A.toast("error", erro.message);
			}
		});
	}
	document
		.getElementById("ed-restaurar-textos")
		?.addEventListener("click", () =>
			restaurar(
				"Trocar os textos antes e depois da pauta pelos textos padrão das configurações?",
				"pagina.restaurar_textos_padrao"
			)
		);
	document
		.getElementById("ed-restaurar")
		?.addEventListener("click", () =>
			restaurar(
				"Trocar a pauta atual pela pauta padrão das configurações? As mudanças feitas nela se perdem.",
				"pagina.restaurar_pauta_padrao"
			)
		);

	// ─────────────────────────── 1. Edital: publicar ───────────────────────────

	const DIA = 24 * 60 * 60 * 1000;
	const paraData = (iso) => {
		const [a, m, d] = String(iso).slice(0, 10).split("-").map(Number);
		return new Date(a, m - 1, d);
	};

	function resumoDaPublicacao() {
		const hoje = new Date();
		hoje.setHours(0, 0, 0, 0);
		const antecedencia = Math.round((paraData(dados.data) - hoje) / DIA);
		const exigidos = Math.round((paraData(dados.data) - paraData(dados.prazo_edital)) / DIA);
		const itens = editorPauta.itens().filter((i) => i.titulo);
		const formularios = (dados.formularios || []).filter((f) => f.previsto);
		const links = A.switchDe("ed-links")?.checked;
		const linhas = [
			`${itens.length} ${itens.length === 1 ? "item" : "itens"} na pauta`,
			formularios.length
				? `${formularios.length} formulário${
						formularios.length === 1 ? "" : "s"
				  } de inscrição${links ? ", com os links no edital" : ", sem os links no edital"}`
				: "Nenhum formulário de inscrição previsto na pauta",
			`Publicado hoje, a ${antecedencia} dia${
				antecedencia === 1 ? "" : "s"
			} da assembleia (o estatuto pede ${exigidos})`,
		];
		document.getElementById("publicar-resumo").innerHTML = linhas
			.map((l) => `<li>${A.escapeHtml(l)}</li>`)
			.join("");
	}

	const dialogPublicar = document.getElementById("dialog-publicar");
	const botaoConfirmarPublicacao = document.getElementById("btn-confirmar-publicacao");
	let foraDoPrazo = false;
	document.getElementById("ed-publicar")?.addEventListener("click", () => {
		foraDoPrazo = false;
		document.getElementById("publicar-aviso-prazo").hidden = true;
		botaoConfirmarPublicacao.textContent = "Publicar";
		resumoDaPublicacao();
		dialogPublicar.showModal();
	});
	botaoConfirmarPublicacao?.addEventListener("click", async () => {
		const botao = botaoConfirmarPublicacao;
		botao.disabled = true;
		try {
			// Grava o que estiver na tela antes de travar.
			await salvamento.gravarAgora();
			const publicar = () =>
				A.chamar("pagina.marcar_edital_publicado", {
					name: dados.name,
					fora_do_prazo: foraDoPrazo ? 1 : 0,
				});
			// Com o prazo vencido, a primeira resposta só pede a confirmação: sem barra.
			const vaiGerar = !dados.prazo_vencido || foraDoPrazo;
			const resposta = vaiGerar
				? await A.comProgresso("Publicando o edital e gerando o PDF final", publicar)
				: await publicar();
			if (resposta.precisa_confirmar) {
				foraDoPrazo = true;
				const aviso = document.getElementById("publicar-aviso-prazo");
				aviso.textContent = `O estatuto exige ${
					resposta.dias
				} dias de antecedência, e o prazo terminou em ${A.dataBR(
					resposta.prazo
				)}. Publicar mesmo assim?`;
				aviso.hidden = false;
				botao.textContent = "Publicar mesmo assim";
				return;
			}
			sessionStorage.setItem(
				"asm-aviso",
				resposta.aviso ? `warning|${resposta.aviso}` : "success|Edital publicado."
			);
			window.location.hash = "inscricoes";
			window.location.reload();
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	});

	// ─────────────────────────── 2. Inscrições ───────────────────────────

	let inscricoes = A.lerJson(raiz.dataset.inscricoes, {});

	// Um bloco por cargo, ligado ao formulário que recebe a inscrição.
	const CARGOS = [
		{
			chave: "presidente",
			nome: "Presidente da mesa",
			formulario: "mesa",
			cargo: "Presidente da mesa",
			precisa: () => 1,
		},
		{
			chave: "secretario",
			nome: "Secretário da mesa",
			formulario: "mesa",
			cargo: "Secretário da mesa",
			precisa: () => 1,
		},
		{
			chave: "delegados",
			nome: "Delegados",
			formulario: "delegado",
			cargo: "Delegado",
			precisa: () => Number(inscricoes.vagas_delegados) || 0,
			vagas: true,
		},
		{
			chave: "comissao",
			nome: "Comissão fiscal",
			formulario: "comissao_fiscal",
			cargo: "Comissão Fiscal",
			precisa: () =>
				(Number(inscricoes.titulares_cf) || 0) + (Number(inscricoes.suplentes_cf) || 0),
		},
		{
			chave: "diretoria",
			nome: "Diretoria",
			formulario: "diretoria",
			chapas: true,
			precisa: () => 1,
		},
		{
			chave: "assuntos",
			nome: "Assuntos gerais",
			formulario: "assuntos_gerais",
			assuntos: true,
		},
	];
	let cargoSelecionado = null;

	const formularioDe = (chave) => (dados.formularios || []).find((f) => f.chave === chave) || {};
	const ativos = (lista) => lista.filter((i) => i.status !== "Retirada");
	const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

	function inscritosDe(cargo) {
		if (cargo.assuntos) return inscricoes.assuntos || [];
		if (cargo.chapas) return inscricoes.chapas || [];
		const grupo = (inscricoes.cargos || []).find((g) => g.cargo === cargo.cargo);
		return (grupo && grupo.candidaturas) || [];
	}

	function dataHoraBR(valor) {
		const texto = String(valor || "");
		const hora = texto.slice(11, 16);
		return hora ? `${A.dataBR(texto)} às ${hora}` : A.dataBR(texto);
	}

	function seloDoFormulario(f) {
		if (!f.previsto) return '<span class="badge-outline">Fora da pauta</span>';
		if (f.aguardando_edital) return '<span class="badge-outline">Abre com o edital</span>';
		if (f.reaberto) return '<span class="badge-secondary asm-selo--aviso">Reaberto</span>';
		if (f.aberto) {
			return `<span class="badge-secondary asm-selo--aberto">Até ${A.escapeHtml(
				A.dataBR(f.fecha_em)
			)}</span>`;
		}
		return `<span class="badge-outline">Encerrado ${A.escapeHtml(
			A.dataBR(f.fecha_em)
		)}</span>`;
	}

	function resumoDoCargo(cargo) {
		const n = ativos(inscritosDe(cargo)).length;
		const m = cargo.precisa ? cargo.precisa() : 0;
		if (cargo.assuntos)
			return { n, rotulo: n === 1 ? "enviado" : "enviados", direita: "", m: 0 };
		if (cargo.chapas) {
			return {
				n,
				rotulo: n === 1 ? "chapa" : "chapas",
				direita: "precisa de 1 completa",
				m,
			};
		}
		if (cargo.chave === "comissao") {
			return {
				n,
				rotulo: n === 1 ? "inscrito" : "inscritos",
				direita: `${inscricoes.titulares_cf} titulares + ${inscricoes.suplentes_cf} suplentes`,
				m,
			};
		}
		if (cargo.vagas) {
			return {
				n,
				rotulo: n === 1 ? "inscrito" : "inscritos",
				direita: plural(m, "vaga", "vagas"),
				m,
			};
		}
		return { n, rotulo: n === 1 ? "inscrito" : "inscritos", direita: "precisa de 1", m };
	}

	function medidor(n, m) {
		if (!m) return "";
		const total = Math.min(m, 12);
		const cheios = m <= 12 ? Math.min(n, m) : Math.round((Math.min(n, m) / m) * 12);
		return `<span class="asm-medidor" aria-hidden="true">${Array.from(
			{ length: total },
			(_, i) => `<i${i < cheios ? ' class="is-cheio"' : ""}></i>`
		).join("")}</span>`;
	}

	function iniciais(nome) {
		const partes = String(nome || "?")
			.trim()
			.split(/\s+/);
		return A.escapeHtml(
			(
				(partes[0] || "?")[0] + (partes.length > 1 ? partes[partes.length - 1][0] : "")
			).toUpperCase()
		);
	}

	function textoLongo(rotulo, valor) {
		return valor
			? `<p class="asm-candidato__rotulo">${rotulo}</p><p class="asm-candidato__texto">${A.escapeHtml(
					valor
			  )}</p>`
			: "";
	}

	/** Marca de inclusão manual: quem incluiu, quando e por quê. */
	function marcaManual(item, rotulo = "Incluída") {
		if (item.origem !== "Manual") return "";
		const observacao = item.observacao_inclusao
			? ` · ${A.escapeHtml(item.observacao_inclusao)}`
			: "";
		return `<p class="asm-inscrito__manual">${A.icone(
			"hand",
			"xs"
		)}<span>${rotulo} manualmente por ${A.escapeHtml(
			item.incluida_por_nome || "—"
		)} em ${dataHoraBR(item.incluida_em)}${observacao}</span></p>`;
	}

	function linhaDeInscrito(cand, { retirar, funcao } = {}) {
		const retirada = cand.status === "Retirada";
		const meta = [
			cand.registro ? `Registro ${A.escapeHtml(cand.registro)}` : "Sem registro informado",
			cand.creation && cand.origem !== "Manual"
				? `enviada em ${dataHoraBR(cand.creation)}`
				: "",
			cand.registro_ativo ? "" : "registro a regularizar até a posse",
		]
			.filter(Boolean)
			.join(" · ");
		const textos =
			textoLongo("Motivação", cand.motivacao) + textoLongo("Biografia", cand.biografia);
		return `<li class="asm-inscrito${retirada ? " is-retirada" : ""}">
			<span class="asm-inscrito__avatar" aria-hidden="true">${iniciais(cand.nome)}</span>
			<div class="asm-inscrito__texto">
				${funcao ? `<p class="asm-candidato__funcao">${A.escapeHtml(funcao)}</p>` : ""}
				<p class="asm-inscrito__nome">${A.escapeHtml(cand.nome)}</p>
				<p class="asm-inscrito__meta">${meta}${
			retirada ? ` · retirada: ${A.escapeHtml(cand.motivo_retirada || "")}` : ""
		}</p>
				${marcaManual(cand)}
				${
					textos
						? `<details class="asm-inscrito__mais"><summary>Motivação e biografia</summary>${textos}</details>`
						: ""
				}
			</div>
			<div class="asm-inscrito__acoes">${
				retirada
					? '<span class="badge-outline">Retirada</span>'
					: retirar
					? `<button type="button" class="btn-sm-ghost" data-retirar="${retirar}" data-retirar-name="${A.escapeHtml(
							cand.name
					  )}" data-retirar-nome="${A.escapeHtml(cand.nome)}">${A.icone(
							"user-x"
					  )}<span>Retirar</span></button>`
					: ""
			}</div>
		</li>`;
	}

	function detalheDoCargo(cargo) {
		const lista = inscritosDe(cargo);
		if (!lista.length) {
			return `<p class="asm-secao__vazio">${
				cargo.assuntos ? "Nenhum assunto enviado." : "Nenhuma inscrição ainda."
			}</p>`;
		}
		if (cargo.assuntos) {
			return `<ol class="asm-assuntos">${lista
				.map(
					(a) =>
						`<li><p class="asm-inscrito__meta">${A.escapeHtml(a.nome || "—")}${
							a.origem === "Manual" ? "" : ` · ${dataHoraBR(a.creation)}`
						}</p><p class="asm-candidato__texto">${A.escapeHtml(
							a.conteudo
						)}</p>${marcaManual(a, "Incluído")}</li>`
				)
				.join("")}</ol>`;
		}
		if (cargo.chapas) {
			return lista
				.map((chapa) => {
					const retirada = chapa.status === "Retirada";
					return `<section class="asm-chapa${retirada ? " is-retirada" : ""}">
						<div class="asm-bloco__topo">
							<h3 class="asm-chapa__titulo">${A.escapeHtml(chapa.titulo)}${
						retirada ? ' <span class="badge-outline">Retirada</span>' : ""
					}</h3>
							${
								retirada
									? ""
									: `<button type="button" class="btn-sm-ghost" data-retirar="chapa" data-retirar-name="${A.escapeHtml(
											chapa.name
									  )}" data-retirar-nome="${A.escapeHtml(
											chapa.titulo
									  )}">${A.icone("user-x")}<span>Retirar chapa</span></button>`
							}
						</div>
						${
							chapa.origem === "Manual"
								? marcaManual(chapa)
								: `<p class="asm-inscrito__meta">Inscrita por ${A.escapeHtml(
										chapa.responsavel_nome || "—"
								  )} em ${dataHoraBR(chapa.creation)}.</p>`
						}${
						retirada
							? `<p class="asm-inscrito__meta">Retirada. Motivo: ${A.escapeHtml(
									chapa.motivo_retirada || ""
							  )}</p>`
							: ""
					}
						<ul class="asm-inscritos__lista">${(chapa.membros || [])
							.map((m) =>
								linhaDeInscrito(
									{ ...m, status: chapa.status },
									{ funcao: m.funcao }
								)
							)
							.join("")}</ul>
					</section>`;
				})
				.join("");
		}
		return `<ul class="asm-inscritos__lista">${lista
			.map((cand) => linhaDeInscrito(cand, { retirar: "candidatura" }))
			.join("")}</ul>`;
	}

	function desenharInscricoes() {
		const grade = document.getElementById("in-cargos");
		if (grade) {
			if (!cargoSelecionado) {
				const primeiro =
					CARGOS.find((c) => formularioDe(c.formulario).previsto) || CARGOS[0];
				cargoSelecionado = primeiro.chave;
			}
			grade.innerHTML = CARGOS.map((cargo) => {
				const f = formularioDe(cargo.formulario);
				const r = resumoDoCargo(cargo);
				return `<button type="button" class="asm-cargo" role="listitem" data-cargo="${
					cargo.chave
				}" aria-pressed="${cargo.chave === cargoSelecionado}"${
					f.previsto ? "" : " data-fora"
				}>
					<span class="asm-cargo__topo"><span class="asm-cargo__nome">${A.escapeHtml(
						cargo.nome
					)}</span>${seloDoFormulario(f)}</span>
					<span class="asm-cargo__contagem"><span><strong>${r.n}</strong> ${
					r.rotulo
				}</span><span>${A.escapeHtml(r.direita)}</span></span>
					${medidor(r.n, r.m)}
				</button>`;
			}).join("");

			const cargo = CARGOS.find((c) => c.chave === cargoSelecionado);
			const f = formularioDe(cargo.formulario);
			document.getElementById("in-detalhe-titulo").textContent = cargo.nome;
			document.getElementById("in-vagas").hidden = !cargo.vagas;
			document.getElementById("in-detalhe-descricao").innerHTML = f.previsto
				? `<span>Inscrições até ${A.escapeHtml(f.prazo)}.</span>
					<a class="btn-sm-ghost" href="${A.escapeHtml(f.link)}" target="_blank" rel="noopener">${A.icone(
						"external-link"
				  )}<span>Abrir formulário</span></a>
					<button type="button" class="btn-sm-ghost" data-copiar="${A.escapeHtml(f.link)}">${A.icone(
						"copy"
				  )}<span>Copiar link</span></button>`
				: "A pauta não tem este item. Inclua na etapa Edital para abrir o formulário.";
			document.getElementById("cd-inscricoes").innerHTML = detalheDoCargo(cargo);
			ajustarInclusao(cargo, f);
		}
	}

	// ─── Inclusão manual de candidatura, chapa ou assunto geral ───

	const formIncluir = document.getElementById("in-incluir");
	const botaoIncluir = document.getElementById("in-incluir-abrir");

	function abrirInclusao(aberta) {
		if (!formIncluir) return;
		formIncluir.hidden = !aberta;
		botaoIncluir.setAttribute("aria-expanded", String(aberta));
		if (aberta)
			formIncluir.querySelector("[data-modo]:not([hidden]) .select > button")?.focus();
	}

	const modoDaInclusao = (cargo) =>
		cargo.assuntos ? "assunto" : cargo.chapas ? "chapa" : "pessoa";

	/** O formulário acompanha o cargo: pessoa, uma pessoa por função na chapa, ou o assunto. */
	function ajustarInclusao(cargo, formulario) {
		if (!formIncluir) return;
		const pode = !!formulario.previsto;
		botaoIncluir.hidden = !pode;
		if (!pode) abrirInclusao(false);
		const modo = modoDaInclusao(cargo);
		formIncluir.querySelectorAll("[data-modo]").forEach((el) => {
			el.hidden = !el.dataset.modo.split(" ").includes(modo);
		});
		// Sem função eleita marcada não há chapa a montar: o aviso explica onde marcar.
		document.getElementById("in-incluir-enviar").disabled =
			modo === "chapa" && !formIncluir.querySelector("[data-funcao]");
		document.getElementById("in-incluir-titulo").textContent = {
			assunto: "Novo assunto geral",
			chapa: "Nova chapa para a diretoria",
			pessoa: `Nova candidatura: ${cargo.nome}`,
		}[modo];
	}

	function limparInclusao() {
		formIncluir.querySelectorAll(".select").forEach((el) => A.definirComponente(el.id, ""));
		[
			"in-incluir-biografia",
			"in-incluir-motivacao",
			"in-incluir-conteudo",
			"in-incluir-observacao",
		].forEach((id) => {
			document.getElementById(id).value = "";
		});
	}

	botaoIncluir?.addEventListener("click", () => abrirInclusao(formIncluir.hidden));
	document.getElementById("in-incluir-cancelar")?.addEventListener("click", () => {
		limparInclusao();
		abrirInclusao(false);
	});
	formIncluir?.addEventListener("submit", async (evento) => {
		evento.preventDefault();
		const cargo = CARGOS.find((c) => c.chave === cargoSelecionado);
		const modo = modoDaInclusao(cargo);
		const argumentos = {
			assembleia: dados.name,
			cargo: { assunto: "assuntos_gerais", chapa: "diretoria", pessoa: cargo.cargo }[modo],
			observacao: document.getElementById("in-incluir-observacao").value.trim(),
		};
		if (modo === "assunto") {
			argumentos.pessoa = A.valorDoSelect("in-incluir-autor");
			argumentos.conteudo = document.getElementById("in-incluir-conteudo").value.trim();
			if (!argumentos.pessoa) {
				A.toast("error", "Escolha quem enviou o assunto.");
				return;
			}
			if (!argumentos.conteudo) {
				A.toast("error", "Escreva o assunto.");
				return;
			}
		} else if (modo === "chapa") {
			argumentos.membros = JSON.stringify(
				Array.from(formIncluir.querySelectorAll("[data-funcao]")).map((bloco) => ({
					funcao: bloco.dataset.funcao,
					pessoa: bloco.querySelector('.select input[type="hidden"]').value,
				}))
			);
		} else {
			argumentos.pessoa = A.valorDoSelect("in-incluir-pessoa");
			if (!argumentos.pessoa) {
				A.toast("error", "Escolha a pessoa da candidatura.");
				return;
			}
			argumentos.biografia = document.getElementById("in-incluir-biografia").value;
			argumentos.motivacao = document.getElementById("in-incluir-motivacao").value;
		}
		const botao = document.getElementById("in-incluir-enviar");
		botao.disabled = true;
		try {
			const resposta = await A.chamar("formularios.adicionar_inscricao", argumentos);
			inscricoes = { ...inscricoes, ...resposta };
			limparInclusao();
			abrirInclusao(false);
			desenharInscricoes();
			A.toast(
				"success",
				{
					assunto: "Assunto incluído manualmente.",
					chapa: "Chapa incluída manualmente.",
					pessoa: "Candidatura incluída manualmente.",
				}[modo]
			);
			if (resposta.aviso) A.toast("warning", resposta.aviso);
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	});

	desenharInscricoes();

	document.getElementById("in-cargos")?.addEventListener("click", (evento) => {
		const bloco = evento.target.closest("[data-cargo]");
		if (!bloco) return;
		cargoSelecionado = bloco.dataset.cargo;
		desenharInscricoes();
		document.querySelector(`[data-cargo="${cargoSelecionado}"]`)?.focus();
	});

	document.addEventListener("click", async (evento) => {
		const copiar = evento.target.closest("[data-copiar]");
		if (!copiar) return;
		try {
			await navigator.clipboard.writeText(copiar.dataset.copiar);
			A.toast("success", "Link copiado.");
		} catch (e) {
			A.toast("error", "Não foi possível copiar. Selecione o link e copie manualmente.");
		}
	});

	// Convite pronto para colar no grupo: data, local e os formulários que vão abrir.
	function textoDoConvite() {
		const linhas = [
			`Assembleia ${dados.tipo} — ${dados.data_extenso}, às ${dados.hora_primeira}`,
			`Local: ${dados.local}`,
			"",
			"Inscrições (entre com o seu login do GRIS):",
		];
		(dados.formularios || [])
			.filter((f) => f.previsto && (f.aberto || f.aguardando_edital))
			.forEach((f) => linhas.push(`• ${f.rotulo}, até ${f.prazo}: ${f.link}`));
		linhas.push(
			"",
			`Candidatos inscritos: ${
				window.location.origin
			}/assembleias/candidaturas?assembleia=${encodeURIComponent(dados.name)}`
		);
		return linhas.join("\n");
	}

	document.getElementById("in-convite")?.addEventListener("click", async () => {
		if (!dados.edital.publicado) {
			A.toast(
				"warning",
				"Os formulários só abrem com o edital publicado. O convite já vai com os links."
			);
		}
		try {
			await navigator.clipboard.writeText(textoDoConvite());
			A.toast("success", "Convite copiado. Cole no grupo.");
		} catch (e) {
			A.toast("error", "Não foi possível copiar o convite.");
		}
	});

	document.getElementById("vg-vagas-delegados")?.addEventListener("input", (evento) => {
		if (evento.target.value === "") return;
		const vagas = Math.max(parseInt(evento.target.value, 10) || 0, 0);
		inscricoes.vagas_delegados = vagas;
		salvar({ dados: { vagas_delegados: vagas } });
		const bloco = document.querySelector('[data-cargo="delegados"]');
		if (bloco) {
			const r = resumoDoCargo(CARGOS.find((c) => c.chave === "delegados"));
			bloco.querySelector(".asm-cargo__contagem").lastElementChild.textContent = r.direita;
			bloco.querySelector(".asm-medidor")?.remove();
			bloco.insertAdjacentHTML("beforeend", medidor(r.n, r.m));
		}
	});

	const dialogRetirar = document.getElementById("dialog-retirar");
	let retirando = null;
	raiz.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-retirar]");
		if (!botao) return;
		retirando = { tipo: botao.dataset.retirar, name: botao.dataset.retirarName };
		document.getElementById("retirar-nome").textContent = botao.dataset.retirarNome;
		document.getElementById("retirar-motivo").value = "";
		dialogRetirar.showModal();
	});
	document
		.getElementById("btn-confirmar-retirada")
		?.addEventListener("click", async (evento) => {
			const motivo = document.getElementById("retirar-motivo").value.trim();
			if (!motivo) {
				A.toast("error", "Informe o motivo.");
				return;
			}
			const botao = evento.currentTarget;
			botao.disabled = true;
			try {
				const resposta = await A.chamar("formularios.retirar_inscricao", {
					...retirando,
					motivo,
				});
				inscricoes = { ...inscricoes, ...resposta };
				desenharInscricoes();
				dialogRetirar.close();
				A.toast("success", "Inscrição retirada.");
			} catch (erro) {
				A.toast("error", erro.message);
			} finally {
				botao.disabled = false;
			}
		});

	// ─────────────────────────── 3. Sessão: preparar ───────────────────────────

	document.getElementById("vg-credenciamento")?.addEventListener("change", (evento) => {
		const valor =
			(evento.detail && evento.detail.value) ?? A.valorDoSelect("vg-credenciamento");
		salvar({ dados: { credenciamento: valor || "" } });
	});

	let lista = A.lerJson(raiz.dataset.lista, {});
	const RAMOS_AVISO = { Lobinho: "Lobinho", Escoteiro: "Escoteiro", Sênior: "Sênior" };

	function detalheDaLinha(linha) {
		if (linha.tipo_linha === "Jovem representado")
			return "representado por seu responsável legal";
		if (linha.tipo_linha === "Representante de equipe")
			return "nome do representante na assinatura";
		return "";
	}

	let filtroTipo = "";
	let buscaNaLista = "";
	const semAcento = (texto) =>
		String(texto || "")
			.normalize("NFD")
			.replace(/[\u0300-\u036f]/g, "")
			.toLowerCase()
			.trim();

	document.getElementById("lp-busca")?.addEventListener("input", (evento) => {
		buscaNaLista = evento.target.value;
		desenharLista();
	});
	document.getElementById("lp-filtros")?.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-filtro-tipo]");
		if (!botao) return;
		filtroTipo = botao.dataset.filtroTipo;
		desenharLista();
	});

	function desenharLista() {
		const corpo = document.getElementById("lp-corpo");
		if (!corpo) return;
		const editavel = !!lista.editavel;
		const gerada = document.getElementById("lp-gerada");
		gerada.textContent = lista.gerada_em
			? `Gerada em ${A.dataBR(lista.gerada_em)} às ${String(lista.gerada_em).slice(11, 16)}.`
			: "Ainda não gerada.";
		const botaoGerar = document.getElementById("lp-gerar");
		if (botaoGerar) {
			botaoGerar.querySelector("span").textContent = lista.gerada_em
				? "Gerar de novo"
				: "Gerar lista";
		}

		// Avisos: quem ficou de fora e por quê (CA-07.2).
		const avisos = lista.avisos || {};
		const blocos = [];
		if (avisos.registro_vencido) {
			const n = avisos.registro_vencido;
			blocos.push(
				n === 1
					? "1 associado ativo ficou de fora por registro vencido."
					: `${n} associados ativos ficaram de fora por registro vencido.`
			);
		}
		if (avisos.sem_nascimento) {
			blocos.push(
				`${avisos.sem_nascimento} beneficiário${
					avisos.sem_nascimento === 1 ? "" : "s"
				} sem data de nascimento: fica${
					avisos.sem_nascimento === 1 ? "" : "m"
				} de fora até a data ser preenchida.`
			);
		}
		Object.entries(avisos.sem_equipe || {}).forEach(([ramo, n]) => {
			blocos.push(
				`${n} jove${n === 1 ? "m" : "ns"} do ramo ${A.escapeHtml(
					RAMOS_AVISO[ramo] || ramo
				)} sem equipe cadastrada.`
			);
		});
		document.getElementById("lp-avisos").innerHTML = blocos
			.map(
				(texto) =>
					`<div class="alert">${A.icone(
						"triangle-alert"
					)}<section><p class="m-0">${texto} <a href="/associados">Ver associados</a></p></section></div>`
			)
			.join("");

		const t = lista.totais || {};
		document.getElementById("lp-totais").innerHTML = t.total
			? `<span class="asm-total"><strong>${t.total}</strong> com direito a voto</span>
			   <span class="asm-total"><strong>${t.maioria_absoluta}</strong> para a maioria absoluta (primeira convocação)</span>`
			: "";

		// Os totais por tipo viram filtros; com a busca, filtram a tabela sem ir ao servidor.
		const filtros = document.getElementById("lp-filtros");
		if (filtros) {
			const opcoes = [{ tipo: "", total: t.total || 0 }, ...(t.por_tipo || [])];
			filtros.innerHTML = t.total
				? opcoes
						.map(
							(p) =>
								`<button type="button" class="asm-filtro" data-filtro-tipo="${A.escapeHtml(
									p.tipo
								)}" aria-pressed="${p.tipo === filtroTipo}">${A.escapeHtml(
									p.tipo || "Todos"
								)} <strong>${p.total}</strong></button>`
						)
						.join("")
				: "";
		}
		document.querySelector(".asm-lista-busca")?.toggleAttribute("hidden", !t.total);

		const termo = semAcento(buscaNaLista);
		const linhas = (lista.linhas || []).filter(
			(l) =>
				(!filtroTipo || l.tipo_linha === filtroTipo) &&
				(!termo || semAcento(l.nome).includes(termo))
		);
		corpo.innerHTML = linhas.length
			? linhas
					.map(
						(l) => `<tr>
				<td><span class="font-medium">${A.escapeHtml(l.nome)}</span>${
							detalheDaLinha(l)
								? `<span class="asm-tabela__detalhe">${detalheDaLinha(l)}</span>`
								: ""
						}</td>
				<td>${A.escapeHtml(l.tipo_linha)}</td>
				<td>${A.escapeHtml([l.ramo, l.equipe].filter(Boolean).join(" · "))}</td>
				<td class="asm-tabela__acoes">${
					editavel
						? `<button type="button" class="btn-sm-ghost" data-remover-linha="${A.escapeHtml(
								l.name
						  )}" aria-label="Remover ${A.escapeHtml(l.nome)}">${A.icone(
								"x"
						  )}</button>`
						: ""
				}</td>
			</tr>`
					)
					.join("")
			: `<tr><td colspan="4" class="text-muted-foreground">${
					(lista.linhas || []).length
						? "Ninguém com esse nome ou tipo de voto."
						: lista.gerada_em
						? "Ninguém na lista."
						: "Gere a lista para ver quem vota nesta assembleia."
			  }</td></tr>`;

		const removidas = lista.removidas || [];
		const blocoRemovidos = document.getElementById("lp-removidos-bloco");
		blocoRemovidos.hidden = !removidas.length;
		blocoRemovidos.querySelector("summary").textContent = `${removidas.length} removido${
			removidas.length === 1 ? "" : "s"
		} da lista`;
		document.getElementById("lp-removidos").innerHTML = removidas
			.map(
				(l) =>
					`<li>${A.escapeHtml(
						l.nome
					)} <span class="text-muted-foreground">· ${A.escapeHtml(l.tipo_linha)}</span>${
						editavel
							? ` <button type="button" class="btn-sm-ghost" data-restaurar-linha="${A.escapeHtml(
									l.name
							  )}">${A.icone("undo-2")}<span>Desfazer</span></button>`
							: ""
					}</li>`
			)
			.join("");
	}

	async function acaoDaLista(metodo, args, botao) {
		if (botao) botao.disabled = true;
		try {
			// A lista grava direto: antes, o que estiver na fila, para não disputar o `modified`.
			await salvamento.gravarAgora();
			lista = await A.chamar(`votantes.${metodo}`, { name: dados.name, ...args });
			estado.modified = lista.modified;
			desenharLista();
			return true;
		} catch (erro) {
			A.toast("error", erro.message);
			return false;
		} finally {
			if (botao) botao.disabled = false;
		}
	}

	desenharLista();

	document.getElementById("lp-gerar")?.addEventListener("click", async (evento) => {
		if (await acaoDaLista("gerar_lista", {}, evento.currentTarget)) {
			A.toast("success", "Lista gerada.");
		}
	});
	document.getElementById("lp-incluir")?.addEventListener("click", async (evento) => {
		const pessoa = A.valorDoSelect("lp-pessoa");
		const campoNome = document.getElementById("lp-nome-livre");
		const ok = await acaoDaLista(
			"incluir_votante",
			{ pessoa, nome_livre: pessoa ? "" : campoNome.value.trim() },
			evento.currentTarget
		);
		if (ok) {
			campoNome.value = "";
			A.definirComponente("lp-pessoa", "");
			A.toast("success", "Incluído na lista.");
		}
	});
	raiz.addEventListener("click", (evento) => {
		const remover = evento.target.closest("[data-remover-linha]");
		if (remover) {
			acaoDaLista("remover_votante", { linha: remover.dataset.removerLinha }, remover);
			return;
		}
		const restaurarLinha = evento.target.closest("[data-restaurar-linha]");
		if (restaurarLinha)
			acaoDaLista(
				"restaurar_votante",
				{ linha: restaurarLinha.dataset.restaurarLinha },
				restaurarLinha
			);
	});

	// ─────────────────────────── 3. Sessão: conduzir ───────────────────────────

	/** Resumo da sessão na entrada do modo sessão. */
	function desenharResumoDaSessao() {
		const alvo = document.getElementById("se-resumo");
		if (!alvo) return;
		const pauta = dados.pauta || [];
		const feitos = pauta.filter((i) => i.concluido).length;
		let situacao = "Não iniciada";
		if (dados.hora_termino_sessao) situacao = `Encerrada às ${dados.hora_termino_sessao}`;
		else if (dados.sessao_aberta_em)
			situacao = `Em andamento desde ${dados.hora_inicio_sessao}`;
		const linhas = [
			["Sessão", situacao],
			["Pauta", `${feitos} de ${pauta.length} itens concluídos`],
			["Presidente da mesa", dados.presidente || "a eleger no item 1"],
			["Secretário da mesa", dados.secretario || "a eleger no item 1"],
		];
		alvo.innerHTML = linhas
			.map(
				([rotulo, valor]) => `<div><dt>${rotulo}</dt><dd>${A.escapeHtml(valor)}</dd></div>`
			)
			.join("");
	}

	desenharResumoDaSessao();

	const agendarAta = (campos) => salvar({ ata: campos });

	// ─────────────────────────── 4. Ata ───────────────────────────
	//
	// O card do texto tem duas abas. Edição livre: o editor. Revisão assistida: a ata só
	// leitura, com cada [A CONFIRMAR] destacado como um trecho que recebe uma orientação
	// para a IA; a primeira orientação ativa "Atualizar ata", e a IA reescreve só os
	// trechos orientados (`ata_ia.solicitar_revisao_ia`).

	let editorAta = null;
	let acompanhamento = null;
	let aplicandoDoServidor = false;
	let timerDoTexto = null;
	// Geração em andamento pedida pela revisão (e não "do zero") e quantos trechos levou.
	let gerandoPelaRevisao = false;
	let trechosEnviados = 0;
	// "atualizada" | "restaurada" | "gerada" | null: o que a última troca de texto fez.
	let ultimaTroca = null;
	// Texto de antes da última atualização, para pintar de verde o que a IA mudou.
	let textoAntesDaAtualizacao = null;

	// Aceita também a forma curta "[A CONFIRM: …]" que o modelo às vezes devolve.
	const MARCADOR = /\[A CONFIRM(?:AR)?:?\s*([^\]]*)\]/g;
	const textoDaAta = () => (editorAta ? String(editorAta.getMarkdown() || "") : ata.texto || "");
	const contarMarcadores = (texto) => (texto.match(/\[A CONFIRM/g) || []).length;
	const semMovimento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
	const podeDestacar = !!(window.CSS && CSS.highlights && window.Highlight);

	// ─── Trechos: mesma chave do servidor (`ata.chave_do_ponto`) ───

	const TAMANHO_DA_CHAVE = 40;
	const normalizarTrecho = (texto) =>
		String(texto || "")
			.replace(/[*_#>\\]/g, "")
			.split(/\s+/)
			.filter(Boolean)
			.join(" ");
	const chaveDoPonto = (oque, antes) =>
		`${normalizarTrecho(oque).toLowerCase()}|${normalizarTrecho(antes)
			.slice(-TAMANHO_DA_CHAVE)
			.toLowerCase()}`;
	const semBarras = (texto) => String(texto || "").replace(/\\/g, "");

	function pontosDoTexto(texto) {
		const pontos = [];
		for (const achado of texto.matchAll(MARCADOR)) {
			const fim = achado.index + achado[0].length;
			const antes = normalizarTrecho(
				texto.slice(Math.max(0, achado.index - 120), achado.index)
			);
			const oque = achado[1].trim();
			pontos.push({
				chave: chaveDoPonto(oque, antes),
				oque,
				antes,
				depois: normalizarTrecho(texto.slice(fim, fim + 120)),
			});
		}
		return pontos;
	}

	/** Para cada ponto do texto, o índice da orientação guardada (ou -1). Igual ao servidor. */
	function casarPontos(doTexto, guardados) {
		const livres = guardados.map((_, i) => i);
		const casados = doTexto.map(() => -1);
		const tirar = (k, achar) => {
			const j = livres.findIndex(achar);
			if (j !== -1) casados[k] = livres.splice(j, 1)[0];
		};
		doTexto.forEach((p, k) => tirar(k, (i) => guardados[i].chave === p.chave));
		doTexto.forEach((p, k) => {
			if (casados[k] !== -1) return;
			const alvo = normalizarTrecho(p.oque).toLowerCase();
			tirar(k, (i) => normalizarTrecho(guardados[i].oque).toLowerCase() === alvo);
		});
		return casados;
	}

	function lerOrientacoes(bruta) {
		const r = bruta && typeof bruta === "object" ? bruta : {};
		return {
			pontos: (Array.isArray(r.pontos) ? r.pontos : []).map((p) => ({
				chave: String(p.chave || ""),
				oque: String(p.oque || ""),
				antes: String(p.antes || ""),
				depois: String(p.depois || ""),
				comentario: String(p.comentario || ""),
				ignorado: Boolean(Number(p.ignorado) || p.ignorado === true),
			})),
			geral: String(r.geral || ""),
		};
	}

	// As orientações gravadas (`ata_revisao`) e os trechos do texto atual, já casados.
	let orientacoes = lerOrientacoes(ata.revisao);
	let pontos = [];
	let selecionado = null;

	// Ignorado: sai da revisão e da contagem, mas o [A CONFIRMAR] fica no texto e a IA
	// não mexe nele. A orientação escrita antes de ignorar fica guardada, sem ir à IA.
	const temOrientacao = (p) => !p.ignorado && !!(p.comentario || "").trim();
	const trechosAtivos = () => pontos.filter((p) => !p.ignorado);
	const classeDoPonto = (p) =>
		!p ? "" : p.ignorado ? "is-ignorado" : temOrientacao(p) ? "is-orientado" : "";
	const situacaoDoPonto = (p) =>
		p.ignorado ? "ignorado" : temOrientacao(p) ? "com orientação" : "sem orientação";
	const totalDeOrientacoes = () =>
		pontos.filter(temOrientacao).length + (orientacoes.geral.trim() ? 1 : 0);
	const assinaturaDasOrientacoes = () =>
		JSON.stringify([
			orientacoes.geral,
			orientacoes.pontos
				.filter((p) => p.ignorado || (p.comentario || "").trim())
				.map((p) => [p.chave, p.comentario, !!p.ignorado]),
		]);

	function gravarOrientacoes() {
		agendarAta({ ata_revisao: JSON.stringify({ ...orientacoes, atual: 0 }) });
	}

	/** Relê os trechos do texto. Trecho corrigido à mão sai da revisão com a orientação. */
	function sincronizarPontos() {
		const antes = assinaturaDasOrientacoes();
		const doTexto = pontosDoTexto(textoDaAta());
		const casados = casarPontos(doTexto, orientacoes.pontos);
		pontos = doTexto.map((p, k) => ({
			...p,
			comentario: casados[k] === -1 ? "" : orientacoes.pontos[casados[k]].comentario,
			ignorado: casados[k] === -1 ? false : !!orientacoes.pontos[casados[k]].ignorado,
		}));
		orientacoes.pontos = pontos.map((p) => ({ ...p }));
		if (selecionado !== null && selecionado >= pontos.length) {
			selecionado = pontos.length ? pontos.length - 1 : null;
		}
		return assinaturaDasOrientacoes() !== antes;
	}

	// ─── Status da geração e versão anterior ───

	function desenharStatusDaAta() {
		const alvo = document.getElementById("at-status");
		if (!alvo) return;
		const botao = document.getElementById("at-gerar-ia");
		const gerando = ata.status_geracao === "Gerando";
		botao.disabled = gerando;
		botao.querySelector("span").textContent = gerando
			? "Gerando…"
			: textoDaAta().trim()
			? "Gerar do zero"
			: "Gerar ata com IA";
		const partes = [];
		if (gerando) {
			const texto = gerandoPelaRevisao
				? "Atualizando a ata com as suas orientações. Só os trechos orientados mudam."
				: "Gerando a ata. Pode continuar escrevendo as anotações: o texto aparece aqui quando ficar pronto.";
			partes.push(
				`<div class="alert">${A.icone(
					"loader-circle"
				)}<section><p class="m-0">${texto}</p></section></div>`
			);
		} else if (ata.status_geracao === "Falhou" && ata.erro_geracao) {
			partes.push(
				`<div class="alert-destructive">${A.icone(
					"triangle-alert"
				)}<section><p class="m-0">${A.escapeHtml(ata.erro_geracao)}</p></section></div>`
			);
		}
		if (!gerando && ata.tem_versao_anterior) {
			partes.push(linhaDaVersao());
		}
		alvo.innerHTML = partes.join("");
		if (editorAta) {
			const host = document.getElementById("at-editor");
			host.classList.toggle("is-readonly", gerando);
			// As bolinhas dos trechos também têm contenteditable, mas são sempre só leitura.
			host.querySelectorAll("[contenteditable]:not([data-ponto-editor])").forEach((el) =>
				el.setAttribute("contenteditable", gerando ? "false" : "true")
			);
		}
		desenharBarraDaRevisao();
		document.getElementById("at-rev-texto")?.classList.toggle("is-gerando", gerando);
	}

	function linhaDaVersao() {
		const emRevisao = trechosAtivos().length;
		let aviso = "A versão de antes da última geração ficou guardada.";
		let botao = "Voltar à versão anterior";
		let classe = "";
		if (ultimaTroca === "atualizada") {
			classe = " is-sucesso";
			const reescritos = trechosEnviados
				? `${trechosEnviados} trecho${trechosEnviados === 1 ? "" : "s"} reescrito${
						trechosEnviados === 1 ? "" : "s"
				  } pela IA`
				: "versão mais nova de volta";
			const resto = emRevisao ? `${emRevisao} ainda em revisão` : "nada mais em revisão";
			aviso = `Ata atualizada: ${reescritos}, ${resto}.${
				podeDestacar ? " O que mudou está em verde na revisão." : ""
			}`;
			botao = "Desfazer";
		} else if (ultimaTroca === "restaurada") {
			aviso = "Você voltou à versão anterior da ata.";
			botao = "Refazer";
		} else if (ultimaTroca === "gerada") {
			aviso = "Ata nova no editor. A versão de antes ficou guardada.";
		}
		return `<div class="asm-ata-versao${classe}" role="status">${A.icone(
			ultimaTroca === "atualizada" ? "circle-check" : "undo-2",
			"sm"
		)}<span>${aviso}</span>
			<button type="button" class="btn-sm-outline" id="at-restaurar">${A.icone(
				"undo-2",
				"sm"
			)}<span>${botao}</span></button></div>`;
	}

	// ─── Abas ───

	const abas = {
		livre: document.getElementById("at-aba-livre"),
		revisao: document.getElementById("at-aba-revisao"),
	};
	const paineis = {
		livre: document.getElementById("at-painel-livre"),
		revisao: document.getElementById("at-painel-revisao"),
	};
	let abaAtual = "livre";

	function mostrarAba(nome, { focar = false } = {}) {
		if (!abas.livre || !abas.revisao) return;
		abaAtual = nome;
		Object.entries(abas).forEach(([chave, aba]) => {
			const ativa = chave === nome;
			aba.setAttribute("aria-selected", ativa ? "true" : "false");
			aba.tabIndex = ativa ? 0 : -1;
			paineis[chave].hidden = !ativa;
		});
		document.getElementById("at-texto-bloco")?.setAttribute("data-aba", nome);
		if (focar) abas[nome].focus();
		if (nome === "revisao") {
			sincronizarPontos();
			desenharRevisaoAssistida();
		} else {
			if (podeDestacar) CSS.highlights.delete("asm-rev-novo");
			atualizarBolinhasDoEditor();
		}
	}

	Object.entries(abas).forEach(([nome, aba]) => {
		aba?.addEventListener("click", () => mostrarAba(nome));
		aba?.addEventListener("keydown", (evento) => {
			if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(evento.key)) return;
			evento.preventDefault();
			mostrarAba(nome === "livre" ? "revisao" : "livre", { focar: true });
		});
	});

	// ─── Revisão assistida: o texto com os trechos ───

	/** A ata em HTML: parágrafos, negrito e itálico; cada [A CONFIRMAR] vira `trecho(i)`. */
	function htmlDaAta(texto, trecho) {
		const brutos = [];
		const comMarcas = texto.replace(MARCADOR, (bruto) => {
			brutos.push(bruto);
			return `\u0000${brutos.length - 1}\u0000`;
		});
		const html = comMarcas
			.split(/\n{2,}/)
			.filter((par) => par.trim())
			.map((par) => {
				let h = A.escapeHtml(par.replace(/\\([\\`*_{}[\]()#+\-.!>|])/g, "$1"));
				h = h
					.replace(/\*\*([\s\S]+?)\*\*/g, "<strong>$1</strong>")
					.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
					.replace(/\n/g, "<br>");
				return `<p>${h}</p>`;
			})
			.join("");
		return html.replace(/\u0000(\d+)\u0000/g, (_, i) =>
			trecho ? trecho(Number(i)) : A.escapeHtml(semBarras(brutos[Number(i)]))
		);
	}

	/** No texto, o trecho em revisão é só a bolinha numerada; o que falta fica no painel. */
	function htmlDoTrecho(i) {
		const ponto = pontos[i];
		if (!ponto) return "";
		const oque = A.escapeHtml(semBarras(ponto.oque) || "trecho a confirmar");
		const atual = selecionado === i;
		return `<a href="#at-rev-painel" class="asm-trecho ${classeDoPonto(ponto)}${
			atual ? " is-atual" : ""
		}" data-ponto="${i}"${atual ? ' aria-current="true"' : ""} aria-label="Trecho ${
			i + 1
		}, ${situacaoDoPonto(ponto)}: ${oque}" title="${oque}">${i + 1}</a>`;
	}

	function desenharTextoDaRevisao() {
		const alvo = document.getElementById("at-rev-texto-corpo");
		if (!alvo) return;
		const texto = textoDaAta();
		alvo.innerHTML = texto.trim()
			? htmlDaAta(texto, htmlDoTrecho)
			: '<p class="asm-rev__vazio">Gere a ata ou escreva o texto na Edição livre para revisar aqui.</p>';
		pintarOQueMudou();
	}

	// ─── O que a IA mudou, em verde (sem tocar no DOM: CSS Custom Highlight) ───

	function textoVisivel(raiz) {
		const nos = [];
		let texto = "";
		const caminho = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT, {
			acceptNode: (no) =>
				no.parentElement.closest(".asm-trecho")
					? NodeFilter.FILTER_REJECT
					: NodeFilter.FILTER_ACCEPT,
		});
		while (caminho.nextNode()) {
			const no = caminho.currentNode;
			nos.push({
				no,
				inicio: texto.length,
				trecho: !!no.parentElement.closest(".asm-trecho"),
			});
			texto += no.textContent;
		}
		return { texto, nos };
	}

	/** Quais palavras de `novas` não estão em `antigas` (maior subsequência comum). */
	function palavrasNovas(antigas, novas) {
		const n = antigas.length;
		const m = novas.length;
		if (!m || n * m > 4_000_000) return null;
		const tabela = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
		for (let i = n - 1; i >= 0; i--) {
			for (let j = m - 1; j >= 0; j--) {
				tabela[i][j] =
					antigas[i] === novas[j]
						? tabela[i + 1][j + 1] + 1
						: Math.max(tabela[i + 1][j], tabela[i][j + 1]);
			}
		}
		const marcadas = new Array(m).fill(false);
		let i = 0;
		let j = 0;
		while (i < n && j < m) {
			if (antigas[i] === novas[j]) {
				i += 1;
				j += 1;
			} else if (tabela[i + 1][j] >= tabela[i][j + 1]) {
				i += 1;
			} else {
				marcadas[j] = true;
				j += 1;
			}
		}
		while (j < m) marcadas[j++] = true;
		// Uma ou duas palavras iguais no meio de um trecho reescrito ("votos", "a") não
		// partem o destaque em pedaços.
		for (let k = 0; k < m; k++) {
			if (marcadas[k]) continue;
			let fim = k;
			while (fim < m && !marcadas[fim]) fim += 1;
			if (k > 0 && fim < m && fim - k <= 2) marcadas.fill(true, k, fim);
			k = fim;
		}
		return marcadas;
	}

	function pintarOQueMudou() {
		if (!podeDestacar) return;
		CSS.highlights.delete("asm-rev-novo");
		const raiz = document.getElementById("at-rev-texto-corpo");
		if (!raiz || ultimaTroca !== "atualizada" || !textoAntesDaAtualizacao) return;
		const antes = document.createElement("div");
		antes.innerHTML = htmlDaAta(textoAntesDaAtualizacao, null);
		const palavrasAntes = antes.textContent.match(/\S+/g) || [];
		const agora = textoVisivel(raiz);
		const achados = [...agora.texto.matchAll(/\S+/g)];
		const marcadas = palavrasNovas(
			palavrasAntes,
			achados.map((a) => a[0])
		);
		if (!marcadas) return;
		const noDe = (offset) => {
			let k = agora.nos.length - 1;
			while (k > 0 && agora.nos[k].inicio > offset) k -= 1;
			return agora.nos[k];
		};
		const posicao = (offset) => {
			const { no, inicio } = noDe(offset);
			return [no, Math.min(offset - inicio, no.textContent.length)];
		};
		// Trecho ainda em revisão fica no âmbar ou no azul: o verde não entra nele.
		const pintavel = achados.map(
			(a, k) =>
				marcadas[k] && !noDe(a.index).trecho && !noDe(a.index + a[0].length - 1).trecho
		);
		const intervalos = [];
		for (let k = 0; k < achados.length; k++) {
			if (!pintavel[k]) continue;
			let fim = k;
			while (fim + 1 < achados.length && pintavel[fim + 1]) fim += 1;
			const intervalo = document.createRange();
			intervalo.setStart(...posicao(achados[k].index));
			intervalo.setEnd(...posicao(achados[fim].index + achados[fim][0].length));
			intervalos.push(intervalo);
			k = fim;
		}
		if (intervalos.length)
			CSS.highlights.set("asm-rev-novo", new window.Highlight(...intervalos));
	}

	// ─── Revisão assistida: barra, painel e navegação ───

	function desenharBarraDaRevisao() {
		const total = trechosAtivos().length;
		const ignorados = pontos.length - total;
		const orientados = pontos.filter(temOrientacao).length;
		const contador = document.getElementById("at-rev-total");
		if (contador) contador.textContent = String(total || "");
		const rotulo = document.getElementById("at-rev-posicao");
		if (rotulo) {
			rotulo.textContent =
				selecionado !== null && pontos[selecionado]
					? `Trecho ${selecionado + 1} de ${pontos.length}`
					: total
					? `${total} trecho${total === 1 ? "" : "s"}`
					: "Nada em revisão";
		}
		const resumo = document.getElementById("at-rev-resumo");
		if (resumo) {
			const partes = pontos.length
				? [`${total} em revisão`, `${orientados} com orientação`]
				: [];
			if (ignorados) partes.push(`${ignorados} ignorado${ignorados === 1 ? "" : "s"}`);
			resumo.textContent = partes.join(" · ");
		}
		const gerando = ata.status_geracao === "Gerando";
		document.querySelectorAll("[data-rev-navegar]").forEach((b) => {
			b.disabled = !total || gerando;
		});
		const n = totalDeOrientacoes();
		// O da barra e, no celular, o do painel que sobe com o trecho.
		document.querySelectorAll("[data-rev-atualizar]").forEach((botao) => {
			botao.disabled = !n || gerando;
			botao.querySelector("span").textContent =
				gerando && gerandoPelaRevisao
					? "Atualizando…"
					: n
					? `Atualizar ata · ${n}`
					: "Atualizar ata";
		});
		const dica = document.getElementById("at-rev-dica");
		if (dica) dica.hidden = !!n || gerando;
	}

	function painelGeral() {
		const itens = pontos
			.map((p, i) => {
				const status = situacaoDoPonto(p);
				return `<li><button type="button" data-ponto="${i}" class="${classeDoPonto(p)}">
					<span class="asm-trecho__numero" aria-hidden="true">${i + 1}</span>
					<span class="asm-rev-lista__texto"><span>${A.escapeHtml(
						semBarras(p.oque) || "Trecho a confirmar"
					)}</span><small>${status[0].toUpperCase()}${status.slice(1)}</small></span>
				</button></li>`;
			})
			.join("");
		return `<div class="asm-rev-painel__topo">
				<h3 class="asm-rev-painel__titulo">Trechos em revisão</h3>
				<p class="asm-rev-painel__dica">${
					pontos.length
						? "Clique num trecho destacado no texto, ou use as setas, para orientar a IA."
						: "Nenhum [A CONFIRMAR] no texto. Ainda dá para pedir um ajuste geral."
				}</p>
			</div>
			${itens ? `<ol class="asm-rev-lista">${itens}</ol>` : ""}
			<div class="asm-rev-painel__campo">
				<label class="label" for="at-rev-geral">Orientação geral <span class="asm-rev-painel__opcional">(opcional)</span></label>
				<textarea class="textarea" id="at-rev-geral" rows="3" maxlength="5000"
					placeholder="Ex.: trocar “Sr.” por “o associado” em todo o texto."></textarea>
				<p class="asm-rev-painel__dica">Vale para a ata inteira e também ativa Atualizar ata.</p>
			</div>`;
	}

	function painelDoTrecho(i) {
		const p = pontos[i];
		return `<div class="asm-rev-painel__cabeca">
				<button type="button" class="btn-sm-ghost" data-rev-fechar>${A.icone(
					"chevron-left",
					"sm"
				)}<span>Todos os trechos</span></button>
				<span class="asm-rev-painel__posicao">Trecho ${i + 1} de ${pontos.length}</span>
			</div>
			<div class="asm-rev-painel__falta">
				<span>O que falta</span>
				<p>${A.escapeHtml(semBarras(p.oque) || "Trecho a confirmar")}</p>
			</div>
			<p class="asm-rev-painel__contexto">${
				p.antes ? `…${A.escapeHtml(semBarras(p.antes).slice(-90))} ` : ""
			}<span class="asm-trecho ${classeDoPonto(p)}" aria-hidden="true">${i + 1}</span>${
			p.depois ? ` ${A.escapeHtml(semBarras(p.depois).slice(0, 90))}…` : ""
		}</p>
			${
				p.ignorado
					? `<div class="asm-rev-painel__ignorado">${A.icone("eye-off", "sm")}<div>
						<p class="asm-rev-painel__ignorado-titulo">Ponto ignorado</p>
						<p class="asm-rev-painel__dica">O [A CONFIRMAR] continua no texto e a IA não mexe nele.</p>
					</div></div>
					<button type="button" class="btn-sm-outline" data-rev-ignorar>${A.icone(
						"rotate-ccw",
						"sm"
					)}<span>Voltar a revisar</span></button>`
					: `<div class="asm-rev-painel__campo">
						<label class="label" for="at-rev-orientacao">Orientação para a IA</label>
						<textarea class="textarea" id="at-rev-orientacao" rows="5" maxlength="5000"
							placeholder="Ex.: Foi por aclamação, ninguém se opôs."></textarea>
						<p class="asm-rev-painel__dica">A IA reescreve só este trecho seguindo a sua orientação. Em branco, ele continua em revisão.</p>
					</div>
					<button type="button" class="btn-sm-ghost asm-rev-painel__ignorar" data-rev-ignorar>${A.icone(
						"eye-off",
						"sm"
					)}<span>Ignorar este ponto</span></button>`
			}
			<div class="asm-rev-painel__navegacao">
				<button type="button" class="btn-sm-outline" data-rev-navegar="-1">${A.icone(
					"chevron-left",
					"sm"
				)}<span>Anterior</span></button>
				<button type="button" class="btn-sm-outline" data-rev-navegar="1"><span>Próximo</span>${A.icone(
					"chevron-right",
					"sm"
				)}</button>
			</div>
			<button type="button" class="btn-primary asm-rev-painel__atualizar" data-rev-atualizar>${A.icone(
				"refresh-cw",
				"sm"
			)}<span>Atualizar ata</span></button>`;
	}

	function desenharPainel({ focar = false } = {}) {
		const alvo = document.getElementById("at-rev-painel");
		if (!alvo) return;
		const aberto = selecionado !== null && pontos[selecionado];
		alvo.innerHTML = aberto ? painelDoTrecho(selecionado) : painelGeral();
		document
			.getElementById("at-painel-revisao")
			?.toggleAttribute("data-trecho-aberto", !!aberto);
		const campo = alvo.querySelector("textarea");
		// Por propriedade, nunca por innerHTML: a orientação é texto livre.
		if (campo) campo.value = aberto ? pontos[selecionado].comentario : orientacoes.geral;
		const gerando = ata.status_geracao === "Gerando";
		if (campo) campo.disabled = gerando;
		const alvoDoFoco = campo || alvo.querySelector("[data-rev-ignorar]");
		if (focar && alvoDoFoco && !gerando) alvoDoFoco.focus({ preventScroll: true });
	}

	function desenharRevisaoAssistida(opcoes) {
		desenharTextoDaRevisao();
		desenharPainel(opcoes);
		desenharBarraDaRevisao();
		atualizarBolinhasDoEditor();
	}

	function abrirTrecho(i, { rolar = true } = {}) {
		selecionado = i;
		desenharRevisaoAssistida({ focar: true });
		if (!rolar) return;
		const trecho = document.querySelector(`#at-rev-texto-corpo [data-ponto="${i}"]`);
		trecho?.scrollIntoView({ block: "nearest", behavior: semMovimento() ? "auto" : "smooth" });
	}

	/** Anda pelos trechos em revisão, pulando os ignorados. */
	function navegar(passo) {
		const ordem = pontos.map((_, i) => i).filter((i) => !pontos[i].ignorado);
		if (!ordem.length) return;
		const ultimo = ordem[ordem.length - 1];
		let destino;
		if (selecionado === null) destino = passo > 0 ? ordem[0] : ultimo;
		else if (passo > 0) destino = ordem.find((i) => i > selecionado) ?? ultimo;
		else destino = [...ordem].reverse().find((i) => i < selecionado) ?? ordem[0];
		abrirTrecho(destino);
	}

	function marcarTrechoNoTexto(i) {
		const trecho = document.querySelector(`#at-rev-texto-corpo [data-ponto="${i}"]`);
		trecho?.classList.toggle("is-orientado", temOrientacao(pontos[i]));
		trecho?.classList.toggle("is-ignorado", !!pontos[i].ignorado);
	}

	const painelDaRevisao = document.getElementById("at-painel-revisao");

	painelDaRevisao?.addEventListener("click", (evento) => {
		const trecho = evento.target.closest("[data-ponto]");
		if (trecho) {
			evento.preventDefault();
			abrirTrecho(Number(trecho.dataset.ponto), {
				rolar: !trecho.closest("#at-rev-texto-corpo"),
			});
			return;
		}
		const navegacao = evento.target.closest("[data-rev-navegar]");
		if (navegacao) {
			navegar(Number(navegacao.dataset.revNavegar));
			return;
		}
		if (evento.target.closest("[data-rev-ignorar]") && selecionado !== null) {
			const ignorar = !pontos[selecionado].ignorado;
			pontos[selecionado].ignorado = ignorar;
			orientacoes.pontos[selecionado].ignorado = ignorar;
			gravarOrientacoes();
			desenharRevisaoAssistida({ focar: true });
			return;
		}
		if (evento.target.closest("[data-rev-fechar]")) {
			selecionado = null;
			desenharRevisaoAssistida();
			return;
		}
		const atualizar = evento.target.closest("[data-rev-atualizar]");
		if (atualizar) atualizarAta(atualizar);
	});

	painelDaRevisao?.addEventListener("input", (evento) => {
		const campo = evento.target;
		if (campo.id === "at-rev-orientacao" && selecionado !== null) {
			pontos[selecionado].comentario = campo.value;
			orientacoes.pontos[selecionado].comentario = campo.value;
			marcarTrechoNoTexto(selecionado);
		} else if (campo.id === "at-rev-geral") {
			orientacoes.geral = campo.value;
		} else return;
		gravarOrientacoes();
		desenharBarraDaRevisao();
	});

	painelDaRevisao?.addEventListener("keydown", (evento) => {
		if (
			evento.key === "Escape" &&
			selecionado !== null &&
			evento.target.closest("#at-rev-painel")
		) {
			selecionado = null;
			desenharRevisaoAssistida();
			document.getElementById("at-rev-atualizar")?.focus();
		}
	});

	async function atualizarAta(botao) {
		botao.disabled = true;
		try {
			// Orientações e texto pendentes vão antes: a IA lê o que está no banco.
			await salvamento.gravarAgora();
			const resposta = await A.chamar("ata_ia.solicitar_revisao_ia", { name: dados.name });
			ata = { ...ata, ...resposta };
			gerandoPelaRevisao = true;
			trechosEnviados = pontos.filter(temOrientacao).length;
			selecionado = null;
			desenharStatusDaAta();
			desenharRevisaoAssistida();
			acompanharGeracao();
		} catch (erro) {
			A.toast("error", erro.message);
			desenharBarraDaRevisao();
		}
	}

	/** Fim da geração (do zero ou pela revisão), com o texto de antes dela. */
	function aoTerminarGeracao(resposta, textoAnterior) {
		const pelaRevisao = gerandoPelaRevisao;
		gerandoPelaRevisao = false;
		if (resposta.status_geracao === "Concluída") {
			// O servidor encerra a revisão: as orientações foram usadas.
			orientacoes = lerOrientacoes(resposta.revisao);
			selecionado = null;
			ultimaTroca = pelaRevisao ? "atualizada" : "gerada";
			textoAntesDaAtualizacao = pelaRevisao ? textoAnterior : null;
			sincronizarPontos();
			A.toast(
				"success",
				pelaRevisao ? "Ata atualizada." : "Ata gerada. Revise os trechos destacados."
			);
			if (!pelaRevisao && pontos.length) mostrarAba("revisao");
		}
		desenharRevisaoAssistida();
	}

	async function restaurarVersaoAnterior(botao) {
		botao.disabled = true;
		try {
			await salvamento.gravarAgora();
			const textoAntes = textoDaAta();
			const resposta = await A.chamar("ata_ia.restaurar_versao_anterior", {
				name: dados.name,
			});
			ata = { ...ata, ...resposta };
			estado.modified = resposta.modified;
			if (resposta.assinaturas) estado.assinaturas = resposta.assinaturas;
			if (editorAta) {
				aplicandoDoServidor = true;
				editorAta.setMarkdown(resposta.texto || "", false);
				aplicandoDoServidor = false;
				ultimoTextoDoEditor = String(editorAta.getMarkdown() || "");
			}
			if (ultimaTroca === "restaurada") {
				// Refazer: de volta à versão mais nova, com o que muda pintado de novo.
				ultimaTroca = "atualizada";
				textoAntesDaAtualizacao = textoAntes;
			} else {
				ultimaTroca = "restaurada";
			}
			sincronizarPontos();
			desenharStatusDaAta();
			desenharRevisaoAssistida();
			A.toast(
				"success",
				ultimaTroca === "restaurada"
					? "Versão anterior restaurada."
					: "Versão mais nova de volta."
			);
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	}

	document.getElementById("at-status")?.addEventListener("click", (evento) => {
		const botao = evento.target.closest("#at-restaurar");
		if (botao) restaurarVersaoAnterior(botao);
	});

	/** O que vai para a IA, para quem revisa saber de onde vem cada lacuna. */
	function desenharFontes() {
		const alvo = document.getElementById("at-fontes");
		if (!alvo) return;
		const pauta = dados.pauta || [];
		const comRegistro = pauta.filter((i) => i.tem_registro).length;
		const eleicoes = pauta.some((i) =>
			[
				"Eleição da mesa",
				"Eleição de delegados",
				"Eleição da comissão fiscal",
				"Eleição da diretoria",
			].includes(i.finalidade)
		);
		const eleitos =
			((inscricoes.cargos || [])
				.flatMap((g) => g.candidaturas || [])
				.filter((c) => c.resultado === "Eleito").length || 0) +
			((inscricoes.chapas || []).some((ch) => ch.eleita) ? 1 : 0);
		const linhas = [
			[
				!!(dados.hora_inicio_sessao && dados.hora_termino_sessao),
				dados.hora_inicio_sessao && dados.hora_termino_sessao
					? `Início às ${dados.hora_inicio_sessao} e término às ${dados.hora_termino_sessao}`
					: "Início ou término da sessão sem registro",
			],
			[
				!!ata.presentes,
				ata.presentes ? `${ata.presentes} presentes` : "Presentes sem registro",
			],
			[
				!!(dados.presidente && dados.secretario),
				dados.presidente && dados.secretario ? "Mesa registrada" : "Mesa sem registro",
			],
			[
				comRegistro === pauta.length && pauta.length > 0,
				`${comRegistro} de ${pauta.length} itens com registro na sessão`,
			],
		];
		if (eleicoes) {
			linhas.push([
				eleitos > 0,
				eleitos ? "Eleitos marcados na sessão" : "Nenhum eleito marcado",
			]);
		}
		linhas.push([!!(ata.anotacoes || "").trim(), "Anotações gerais da sessão"]);
		alvo.innerHTML = linhas
			.map(
				([ok, texto]) =>
					`<li class="${ok ? "is-ok" : "is-falta"}">${A.icone(
						ok ? "check" : "circle-alert",
						"xs"
					)}<span>${A.escapeHtml(texto)}</span></li>`
			)
			.join("");
	}

	// ─── Edição livre: o [A CONFIRMAR] aparece só como a bolinha numerada ───
	//
	// Decorações do ProseMirror: o texto do marcador fica escondido e uma bolinha é
	// desenhada antes dele. O markdown salvo não muda. Clicar na bolinha abre o trecho na
	// Revisão assistida.

	let vistaDoEditor = null;
	let ultimoTextoDoEditor = null;

	function bolinhaDoEditor(i) {
		const ponto = pontos[i];
		const oque = semBarras(ponto?.oque) || "trecho a confirmar";
		const bolinha = document.createElement("button");
		bolinha.type = "button";
		bolinha.className = `asm-trecho ${classeDoPonto(ponto)}`;
		bolinha.contentEditable = "false";
		bolinha.dataset.pontoEditor = String(i);
		bolinha.textContent = String(i + 1);
		bolinha.title = oque;
		bolinha.setAttribute("aria-label", `Trecho ${i + 1}: ${oque}. Abrir na revisão assistida`);
		return bolinha;
	}

	function pluginDosTrechos(contexto) {
		const { Plugin, TextSelection } = contexto.pmState;
		const { Decoration, DecorationSet } = contexto.pmView;
		const MARCADOR_NO_FIM = /\[A CONFIRM(?:AR)?:?\s*[^\]]*\]$/;
		const MARCADOR_NO_INICIO = /^\[A CONFIRM(?:AR)?:?\s*[^\]]*\]/;

		/** Com o cursor encostado numa bolinha, apagar ou andar trata o marcador como uma
		 * peça só. Sem isso o navegador, que não vê o texto escondido, apaga também o que
		 * está antes dele. */
		function teclaNaBolinha(vista, evento) {
			if (evento.ctrlKey || evento.metaKey || evento.altKey || evento.shiftKey) return false;
			const { state } = vista;
			if (!state.selection.empty) return false;
			const $cursor = state.selection.$from;
			if (!$cursor.parent.isTextblock) return false;
			const texto = $cursor.parent.textBetween(
				0,
				$cursor.parent.content.size,
				null,
				"\ufffc"
			);
			const inicio = $cursor.start();
			const offset = $cursor.parentOffset;
			let de;
			let ate;
			if (evento.key === "Backspace" || evento.key === "ArrowLeft") {
				const achado = texto.slice(0, offset).match(MARCADOR_NO_FIM);
				if (!achado) return false;
				de = inicio + offset - achado[0].length;
				ate = inicio + offset;
			} else if (evento.key === "Delete" || evento.key === "ArrowRight") {
				const achado = texto.slice(offset).match(MARCADOR_NO_INICIO);
				if (!achado) return false;
				de = inicio + offset;
				ate = de + achado[0].length;
			} else {
				return false;
			}
			const tr = evento.key.startsWith("Arrow")
				? state.tr.setSelection(
						TextSelection.create(state.doc, evento.key === "ArrowLeft" ? de : ate)
				  )
				: state.tr.delete(de, ate);
			vista.dispatch(tr.scrollIntoView());
			return true;
		}
		return {
			wysiwygPlugins: [
				() =>
					new Plugin({
						view(vista) {
							vistaDoEditor = vista;
							return {};
						},
						// O cursor nunca fica dentro de um marcador escondido: vai para o fim dele.
						appendTransaction(_transacoes, _anterior, novo) {
							const selecao = novo.selection;
							if (!selecao.empty || !selecao.$from.parent.isTextblock) return null;
							const $cursor = selecao.$from;
							const texto = $cursor.parent.textBetween(
								0,
								$cursor.parent.content.size,
								null,
								"\ufffc"
							);
							for (const achado of texto.matchAll(MARCADOR)) {
								const fim = achado.index + achado[0].length;
								if (
									$cursor.parentOffset > achado.index &&
									$cursor.parentOffset < fim
								) {
									return novo.tr.setSelection(
										TextSelection.create(novo.doc, $cursor.start() + fim)
									);
								}
							}
							return null;
						},
						props: {
							handleKeyDown: teclaNaBolinha,
							decorations(estadoDoEditor) {
								const decoracoes = [];
								let n = 0;
								estadoDoEditor.doc.descendants((no, pos) => {
									if (!no.isText) return;
									for (const achado of no.text.matchAll(MARCADOR)) {
										const i = n++;
										const de = pos + achado.index;
										decoracoes.push(
											Decoration.inline(de, de + achado[0].length, {
												class: "asm-marcador-oculto",
											}),
											Decoration.widget(de, () => bolinhaDoEditor(i), {
												side: -1,
												key: `asm-trecho-${i}-${classeDoPonto(pontos[i])}`,
												stopEvent: () => true,
												ignoreSelection: true,
											})
										);
									}
								});
								return DecorationSet.create(estadoDoEditor.doc, decoracoes);
							},
						},
					}),
			],
		};
	}

	/** Redesenha as bolinhas do editor depois que a situação dos trechos mudou. */
	function atualizarBolinhasDoEditor() {
		if (!vistaDoEditor) return;
		vistaDoEditor.dispatch(vistaDoEditor.state.tr.setMeta("asm-trechos", Date.now()));
	}

	const hostDoEditor = document.getElementById("at-editor");
	hostDoEditor?.addEventListener("mousedown", (evento) => {
		if (evento.target.closest("[data-ponto-editor]")) evento.preventDefault();
	});
	hostDoEditor?.addEventListener("click", (evento) => {
		const bolinha = evento.target.closest("[data-ponto-editor]");
		if (!bolinha) return;
		evento.preventDefault();
		mostrarAba("revisao");
		abrirTrecho(Number(bolinha.dataset.pontoEditor));
	});

	async function iniciarEditorDaAta() {
		const host = document.getElementById("at-editor");
		if (!host || !window.gris?.editor?.create) return;
		try {
			editorAta = await window.gris.editor.create(host, {
				initialValue: ata.texto || "",
				height: "560px",
				toolbarItems: [["bold", "italic"], ["ul", "ol"], ["hr"]],
				plugins: [pluginDosTrechos],
			});
			ultimoTextoDoEditor = String(editorAta.getMarkdown() || "");
			editorAta.on("change", () => {
				// Texto que veio do servidor (a ata gerada) não é edição de quem está na tela.
				if (aplicandoDoServidor) return;
				const texto = String(editorAta.getMarkdown() || "");
				// Redesenhar as bolinhas também passa por aqui, sem mudar o texto.
				if (texto === ultimoTextoDoEditor) return;
				ultimoTextoDoEditor = texto;
				ata.marcadores = contarMarcadores(texto);
				agendarAta({ ata_texto: texto });
				clearTimeout(timerDoTexto);
				timerDoTexto = setTimeout(() => {
					// Edição à mão: o verde do que a IA mudou deixa de valer.
					textoAntesDaAtualizacao = null;
					// Um [A CONFIRMAR] apagado sai da revisão; um novo entra nela.
					if (sincronizarPontos()) gravarOrientacoes();
					if (abaAtual === "revisao") desenharRevisaoAssistida();
					else desenharBarraDaRevisao();
				}, 300);
			});
			desenharStatusDaAta();
		} catch (erro) {
			host.innerHTML =
				'<p class="text-muted-foreground">Não foi possível abrir o editor.</p>';
		}
	}

	function acompanharGeracao() {
		clearInterval(acompanhamento);
		acompanhamento = setInterval(async () => {
			try {
				const resposta = await A.chamar("ata_ia.status_ata_ia", { name: dados.name });
				if (resposta.status_geracao === "Gerando") return;
				clearInterval(acompanhamento);
				const textoAnterior = textoDaAta();
				ata = resposta;
				// A geração grava o texto da ata: a tela passa a conhecer a versão nova.
				if (estado.assinaturas) estado.assinaturas.ata_texto = resposta.assinatura_texto;
				if (editorAta && resposta.status_geracao === "Concluída") {
					aplicandoDoServidor = true;
					editorAta.setMarkdown(resposta.texto || "", false);
					aplicandoDoServidor = false;
					ultimoTextoDoEditor = String(editorAta.getMarkdown() || "");
				}
				aoTerminarGeracao(resposta, textoAnterior);
				desenharStatusDaAta();
			} catch (erro) {
				clearInterval(acompanhamento);
				A.toast("error", erro.message);
			}
		}, 4000);
	}

	async function pedirAta(substituir) {
		try {
			// Grava as anotações pendentes antes: a IA lê o que está no banco.
			await salvamento.gravarAgora();
			const resposta = await A.chamar("ata_ia.solicitar_ata_ia", {
				name: dados.name,
				substituir_texto: substituir ? 1 : 0,
			});
			if (resposta.precisa_confirmar) {
				frappe.confirm(
					"Já existe um texto da ata. Gerar do zero substitui esse texto, inclusive o que foi revisado. Continuar?",
					() => pedirAta(true)
				);
				return;
			}
			ata = resposta;
			gerandoPelaRevisao = false;
			desenharStatusDaAta();
			desenharRevisaoAssistida();
			acompanharGeracao();
		} catch (erro) {
			A.toast("error", erro.message);
		}
	}

	document.getElementById("at-gerar-ia")?.addEventListener("click", () => pedirAta(false));
	sincronizarPontos();
	desenharStatusDaAta();
	desenharFontes();
	// Abre na revisão quando há o que revisar; senão, no editor.
	mostrarAba(trechosAtivos().length || totalDeOrientacoes() ? "revisao" : "livre");
	if (ata.status_geracao === "Gerando") acompanharGeracao();
	// O wrapper do editor é carregado com `defer`: só existe depois do parse.
	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", iniciarEditorDaAta);
	} else {
		iniciarEditorDaAta();
	}

	// ─────────────────────────── Documentos no timbrado ───────────────────────────

	const NOMES_DE_ARQUIVO = { edital: "edital", lista: "lista-de-presenca", ata: "ata" };

	const TITULO_DO_PDF = {
		edital: "Gerando o edital no papel timbrado",
		lista: "Gerando a lista de presença no papel timbrado",
		ata: "Gerando a ata no papel timbrado",
	};

	async function baixar(tipo, botao) {
		botao.disabled = true;
		try {
			await salvamento.gravarAgora();
			await A.comProgresso(TITULO_DO_PDF[tipo], () =>
				A.baixarPdf(
					"documentos.baixar_pdf",
					{ name: dados.name, tipo },
					`${NOMES_DE_ARQUIVO[tipo]}-${dados.name}.pdf`
				)
			);
			A.toast("success", "PDF gerado. O documento editável ficou na pasta da assembleia.");
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	}

	raiz.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-baixar-pdf]");
		if (!botao) return;
		const tipo = botao.dataset.baixarPdf;
		if (tipo === "ata") {
			const texto = editorAta ? String(editorAta.getMarkdown() || "") : ata.texto || "";
			const pendentes = (texto.match(/\[A CONFIRM/g) || []).length;
			if (!texto.trim()) {
				A.toast("error", "Escreva ou gere o texto da ata antes de gerar o PDF.");
				return;
			}
			if (pendentes) {
				frappe.confirm(
					`A ata ainda tem ${pendentes} trecho${
						pendentes === 1 ? "" : "s"
					} [A CONFIRMAR]. Gerar o PDF mesmo assim?`,
					() => baixar(tipo, botao)
				);
				return;
			}
		}
		baixar(tipo, botao);
	});

	// ─────────────────────────── Menu da assembleia ───────────────────────────

	document.getElementById("vg-criar-pasta")?.addEventListener("click", async (evento) => {
		const botao = evento.currentTarget;
		botao.disabled = true;
		try {
			const resposta = await A.chamar("documentos.criar_pasta", { name: dados.name });
			if (resposta.link) {
				sessionStorage.setItem("asm-aviso", "success|Pasta criada no Drive.");
				window.location.reload();
				return;
			}
			A.toast("error", resposta.erro);
		} catch (erro) {
			A.toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	});

	const dialogExcluir = document.getElementById("dialog-excluir-assembleia");
	document
		.querySelector("[data-excluir-assembleia]")
		?.addEventListener("click", () => dialogExcluir?.showModal());
	document
		.getElementById("btn-confirmar-exclusao")
		?.addEventListener("click", async (evento) => {
			const botao = evento.currentTarget;
			botao.disabled = true;
			try {
				await A.chamar("endpoints.excluir_assembleia", { name: dados.name });
				window.location.href = "/administracao/assembleias";
			} catch (erro) {
				A.toast("error", erro.message);
				botao.disabled = false;
			}
		});
})();
