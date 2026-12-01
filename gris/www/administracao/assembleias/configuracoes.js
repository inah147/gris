// Configurações de assembleias: cinco abas na ordem da assembleia, tudo salvo sozinho.
(function () {
	const A = window.grisAssembleias;
	const raiz = document.querySelector(".asm-config");
	if (!A || !raiz) return;

	const dados = A.lerJson(raiz.dataset.config, {});
	const indicador = document.querySelector('[data-salvamento="config"]');

	// ─────────────────────────── Abas ───────────────────────────

	const ABAS = ["edital", "pautas", "inscricoes", "sessao", "ata"];
	const tablist = document.querySelector("#cfg-abas [role=tablist]");

	/** Seleciona a aba direto: na carga, o script das abas do Basecoat pode não ter ligado. */
	function selecionarAba(chave) {
		const aba = tablist?.querySelector(`[data-aba="${chave}"]`);
		if (!aba) return;
		tablist.querySelectorAll("[role=tab]").forEach((outra) => {
			const ativa = outra === aba;
			outra.setAttribute("aria-selected", String(ativa));
			outra.setAttribute("tabindex", ativa ? "0" : "-1");
			const painel = document.getElementById(outra.getAttribute("aria-controls"));
			if (painel) painel.hidden = !ativa;
		});
	}

	tablist?.addEventListener("click", (evento) => {
		const aba = evento.target.closest("[data-aba]");
		if (aba) history.replaceState(null, "", `#${aba.dataset.aba}`);
	});
	const abaDaUrl = () => window.location.hash.slice(1);
	if (ABAS.includes(abaDaUrl())) selecionarAba(abaDaUrl());
	// Link para outra aba, ou voltar no histórico, troca a aba sem recarregar.
	window.addEventListener("hashchange", () => {
		if (ABAS.includes(abaDaUrl())) selecionarAba(abaDaUrl());
	});

	// ─────────────────────────── Salvamento automático ───────────────────────────

	let timer = null;
	let gravando = false;
	let pendente = false;

	function indicar(texto, estado) {
		indicador.textContent = texto;
		indicador.dataset.estado = estado;
	}

	async function gravar() {
		timer = null;
		if (gravando) {
			pendente = true;
			return;
		}
		gravando = true;
		pendente = false;
		indicar("Salvando…", "salvando");
		try {
			await A.chamar("endpoints.salvar_configuracoes", {
				payload: JSON.stringify(coletar()),
			});
			const agora = new Date();
			indicar(
				`Salvo às ${String(agora.getHours()).padStart(2, "0")}:${String(
					agora.getMinutes()
				).padStart(2, "0")}`,
				"salvo"
			);
		} catch (erro) {
			// Sem nova tentativa sozinha: um texto inválido falharia sempre. A próxima
			// mudança, ou o clique no indicador, tenta de novo.
			indicar("Não foi possível salvar — tentar de novo", "erro");
			A.toast("error", erro.message);
		} finally {
			gravando = false;
			if (pendente) agendar();
		}
	}

	function agendar() {
		indicar("Alterações não salvas", "pendente");
		clearTimeout(timer);
		timer = setTimeout(gravar, 800);
	}

	indicador.addEventListener("click", () => {
		if (indicador.dataset.estado === "erro") gravar();
	});
	window.addEventListener("beforeunload", (evento) => {
		if (timer || gravando) {
			evento.preventDefault();
			evento.returnValue = "";
		}
	});

	// Toda mudança de campo grava; listas e editores avisam por `agendar` direto.
	raiz.addEventListener("input", (evento) => {
		// O material novo só conta depois de "Adicionar"; a busca do select não é dado.
		if (evento.target.id === "cfg-novo-material" || evento.target.closest("[data-popover]"))
			return;
		if (evento.target.closest("input, textarea")) agendar();
	});
	raiz.addEventListener("change", (evento) => {
		if (evento.target.closest(".select, input[type=checkbox]")) agendar();
		atualizarDependentes();
	});

	// ─────────────────────────── Edital e Ata: textos com variáveis ───────────────────────────

	const variaveis = dados.variaveis || [];
	const editoresDoEdital = ["cfg-topo", "cfg-rodape"].map((id) =>
		A.criarEditorDeVariaveis(document.getElementById(id), { variaveis })
	);
	A.ligarPaletaDeVariaveis(
		document.querySelector('[data-paleta="cfg-paleta-edital"]'),
		editoresDoEdital
	);
	const editorDaAta = A.criarEditorDeVariaveis(document.getElementById("cfg-modelo-ata"), {
		variaveis,
	});
	A.ligarPaletaDeVariaveis(document.querySelector('[data-paleta="cfg-paleta-ata"]'), [
		editorDaAta,
	]);
	editorDaAta.editor.classList.add("asm-texto-variaveis--alto");

	// Assinatura antiga no fim do texto: um clique a tira (o documento monta a assinatura).
	raiz.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-remover-assinatura]");
		if (!botao) return;
		if (botao.dataset.removerAssinatura === "rodape") {
			editoresDoEdital[1].definir(dados.rodape_sem_assinatura || "");
		} else {
			editorDaAta.definir(dados.modelo_sem_assinatura || "");
		}
		botao.closest("[data-aviso-assinatura]").remove();
		A.toast("success", "Assinatura removida do texto.");
	});

	// ─────────────────────────── Pautas ───────────────────────────

	const orientacaoPadrao = (finalidade) =>
		(dados.orientacoes || {})[finalidade] || dados.orientacao_simples || "";
	const editores = {};
	let pautaVisivel = "pauta_ordinaria";

	function contarPautas() {
		Object.entries(editores).forEach(([chave, editor]) => {
			const n = editor.itens().filter((i) => i.titulo).length;
			const alvo = raiz.querySelector(`[data-conta="${chave}"]`);
			if (alvo) alvo.textContent = `· ${n}`;
		});
	}

	raiz.querySelectorAll("[data-pauta]").forEach((container) => {
		const chave = container.dataset.pauta;
		editores[chave] = A.criarPautaCompacta(container, dados[chave] || [], {
			finalidades: dados.finalidades,
			comOrientacao: true,
			orientacaoPadrao,
			aoMudar: () => {
				contarPautas();
				agendar();
			},
		});
	});
	contarPautas();

	raiz.addEventListener("click", (evento) => {
		const tipo = evento.target.closest("[data-pauta-tipo]");
		if (!tipo) return;
		pautaVisivel = tipo.dataset.pautaTipo;
		raiz.querySelectorAll("[data-pauta-tipo]").forEach((botao) => {
			botao.setAttribute("aria-pressed", String(botao === tipo));
		});
		raiz.querySelectorAll("[data-pauta]").forEach((container) => {
			container.hidden = container.dataset.pauta !== pautaVisivel;
		});
	});
	document
		.getElementById("cfg-adicionar-item")
		.addEventListener("click", () => editores[pautaVisivel].adicionar());

	// ─────────────────────────── Prazos ───────────────────────────

	raiz.querySelectorAll("[data-prazo]").forEach((linha) => {
		linha.addEventListener("click", (evento) => {
			const botao = evento.target.closest("[data-unidade]");
			if (!botao) return;
			const unidade = botao.dataset.unidade;
			linha.querySelectorAll("[data-unidade]").forEach((b) => {
				b.setAttribute("aria-pressed", String(b === botao));
			});
			const valor = linha.querySelector("[data-valor-prazo]");
			valor.hidden = unidade === "Sem limite";
			linha.querySelector("[data-sufixo]").textContent =
				unidade === "Dias" ? "dias antes" : "horas antes";
			if (!valor.hidden) valor.querySelector("input").focus();
			agendar();
		});
	});

	function unidadeDe(chave) {
		const pressionado = raiz.querySelector(`[data-prazo="${chave}"] [aria-pressed="true"]`);
		return pressionado ? pressionado.dataset.unidade : "Sem limite";
	}

	// ─────────────────────────── Quem vota: campos dependentes ───────────────────────────

	const ligado = (id) => (A.switchDe(id)?.checked ? 1 : 0);

	/** A idade só vale com o voto ligado: desligado, o campo fica inativo. */
	function atualizarDependentes() {
		[
			["cfg-voto-jovens", "cfg-idade-voto"],
			["cfg-representacao", "cfg-idade-representacao"],
		].forEach(([interruptor, campo]) => {
			const entrada = document.getElementById(campo);
			const ativo = !!ligado(interruptor);
			entrada.disabled = !ativo;
			entrada.closest(".asm-ajuste").classList.toggle("is-inativo", !ativo);
		});
	}
	atualizarDependentes();

	// ─────────────────────────── Materiais ───────────────────────────

	let materiais = (dados.materiais || []).slice();
	const listaMateriais = document.getElementById("cfg-materiais");

	function desenharMateriais() {
		listaMateriais.innerHTML = materiais
			.map(
				(item, i) =>
					`<li><span class="asm-material">${A.escapeHtml(
						item
					)}<button type="button" data-remover-material="${i}" aria-label="Remover ${A.escapeHtml(
						item
					)}">${A.icone("x", "xs")}</button></span></li>`
			)
			.join("");
	}
	desenharMateriais();

	listaMateriais.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-remover-material]");
		if (!botao) return;
		materiais.splice(Number(botao.dataset.removerMaterial), 1);
		desenharMateriais();
		agendar();
	});

	function adicionarMaterial() {
		const campo = document.getElementById("cfg-novo-material");
		const valor = campo.value.trim();
		if (!valor) return;
		materiais.push(valor);
		campo.value = "";
		desenharMateriais();
		campo.focus();
		agendar();
	}
	document.getElementById("cfg-adicionar-material").addEventListener("click", adicionarMaterial);
	document.getElementById("cfg-novo-material").addEventListener("keydown", (evento) => {
		if (evento.key === "Enter") {
			evento.preventDefault();
			adicionarMaterial();
		}
	});

	// ─────────────────────────── O que vai para o servidor ───────────────────────────

	const valor = (id) => (document.getElementById(id)?.value || "").trim();
	const inteiro = (id) => parseInt(valor(id), 10) || 0;

	function coletar() {
		const payload = {
			dias_limite_edital: inteiro("cfg-dias-limite"),
			local_padrao: valor("cfg-local"),
			cidade: valor("cfg-cidade"),
			grupo_diretoria_whatsapp: A.valorDoSelect("cfg-grupo"),
			texto_topo_edital: valor("cfg-topo"),
			texto_rodape_edital: valor("cfg-rodape"),
			orientacoes_gerais: valor("cfg-orientacoes"),
			voto_escotistas: ligado("cfg-voto-escotistas"),
			voto_dirigentes: ligado("cfg-voto-dirigentes"),
			voto_demais_associados: ligado("cfg-voto-demais"),
			exigir_registro_ativo: ligado("cfg-registro-ativo"),
			voto_jovens: ligado("cfg-voto-jovens"),
			idade_minima_voto_jovem: inteiro("cfg-idade-voto"),
			voto_representado_por_responsavel: ligado("cfg-representacao"),
			// Na tela em anos (6,5); no banco em meses, para não depender de float.
			idade_minima_representacao_meses: Math.round(
				(parseFloat(valor("cfg-idade-representacao").replace(",", ".")) || 0) * 12
			),
			voto_por_matilha: ligado("cfg-matilha"),
			voto_por_patrulha_escoteiro: ligado("cfg-patrulha-escoteiro"),
			voto_por_patrulha_senior: ligado("cfg-patrulha-senior"),
			manter_aberto_sem_candidatos: ligado("cfg-manter-aberto"),
			vagas_comissao_fiscal: inteiro("cfg-vagas-cf"),
			suplentes_comissao_fiscal: inteiro("cfg-suplentes-cf"),
			associados_por_delegado: inteiro("cfg-por-delegado"),
			modelo_ata: valor("cfg-modelo-ata"),
			pauta_ordinaria: editores.pauta_ordinaria.itens(),
			pauta_extraordinaria: editores.pauta_extraordinaria.itens(),
			materiais,
		};
		["mesa", "diretoria", "comissao_fiscal", "delegado", "assuntos_gerais"].forEach(
			(chave) => {
				const unidade = unidadeDe(chave);
				payload[`prazo_${chave}_unidade`] = unidade;
				payload[`prazo_${chave}_valor`] =
					unidade === "Sem limite" ? 0 : inteiro(`cfg-prazo-${chave}-valor`);
			}
		);
		return payload;
	}
})();
