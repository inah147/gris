// Casa do projeto — /projetos/projeto?projeto=<name>[&aba=<aba>]
//
// A página chega pronta do servidor (fase, próximo passo, abas). Aqui ficam só as
// ações. Toda ação que muda o projeto recarrega a página no mesmo lugar, com o aviso
// guardado para aparecer depois da recarga: o usuário nunca volta para o quadro.
(function () {
	const RAIZ = "gris.gestao_de_projetos.doctype.projeto.projeto.";
	const AVISO_APOS_RECARGA = "gris:projeto-aviso";
	const GERANDO = "Gerando resumo...";

	const pagina = document.getElementById("pjPagina");
	if (!pagina) return;
	const dados = JSON.parse(document.getElementById("pjDados").textContent || "{}");
	const perm = dados.permissoes || {};

	// ─── utilitários ────────────────────────────────────────────

	function toast(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 4500 } },
			})
		);
	}

	function textoSimples(html) {
		const doc = new DOMParser().parseFromString(String(html == null ? "" : html), "text/html");
		return (doc.body.textContent || "").trim();
	}

	/** Escapa para texto e para atributo (aspas incluídas). */
	function esc(valor) {
		return String(valor == null ? "" : valor)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	// `frappe.call` no portal não chama `error`: sem o fetch, a mensagem do
	// `frappe.throw` se perderia.
	async function chamar(metodo, argumentos) {
		const resposta = await fetch(
			`/api/method/${metodo.includes(".") ? metodo : RAIZ + metodo}`,
			{
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					Accept: "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
				},
				credentials: "same-origin",
				body: JSON.stringify(argumentos || {}),
			}
		);
		const corpo = await resposta.json().catch(() => ({}));
		if (!resposta.ok) {
			let mensagem = "Não foi possível concluir. Tente de novo.";
			try {
				const lista = JSON.parse(corpo._server_messages || "[]");
				const ultima = lista.length ? JSON.parse(lista[lista.length - 1]) : null;
				if (ultima && ultima.message) mensagem = textoSimples(ultima.message);
			} catch (e) {
				if (corpo.exception)
					mensagem = textoSimples(String(corpo.exception).split(":").slice(1).join(":"));
			}
			throw new Error(mensagem);
		}
		return corpo.message;
	}

	/** Recarrega no mesmo projeto e mostra o aviso depois da recarga. */
	function recarregar(aviso, aba, extras) {
		if (aviso) sessionStorage.setItem(AVISO_APOS_RECARGA, aviso);
		const url = new URL(window.location.href);
		if (aba) url.searchParams.set("aba", aba);
		url.searchParams.delete("pessoa");
		Object.entries(extras || {}).forEach(([chave, valor]) =>
			url.searchParams.set(chave, valor)
		);
		if (url.href === window.location.href) window.location.reload();
		else window.location.replace(url.href);
	}

	const avisoGuardado = sessionStorage.getItem(AVISO_APOS_RECARGA);
	if (avisoGuardado) {
		sessionStorage.removeItem(AVISO_APOS_RECARGA);
		setTimeout(() => toast("success", avisoGuardado), 150);
	}

	function abrir(id) {
		const dlg = document.getElementById(id);
		if (dlg && !dlg.open) dlg.showModal();
		return dlg;
	}

	function fechar(id) {
		const dlg = document.getElementById(id);
		if (dlg && dlg.open) dlg.close();
	}

	/** Trava o botão enquanto a ação roda; devolve o rótulo no fim. */
	async function comBotao(botao, rotuloOcupado, fn) {
		if (!botao || botao.disabled) return;
		const original = botao.innerHTML;
		botao.disabled = true;
		botao.setAttribute("aria-busy", "true");
		botao.textContent = rotuloOcupado;
		try {
			await fn();
		} catch (erro) {
			toast("error", erro.message);
			botao.innerHTML = original;
			botao.disabled = false;
			botao.removeAttribute("aria-busy");
		}
	}

	// ─── abas ───────────────────────────────────────────────────

	function irParaAba(aba, alvo) {
		const botao = pagina.querySelector(`#pjAbas [role="tab"][data-aba="${aba}"]`);
		if (!botao) return;
		botao.click();
		const destino =
			(alvo && document.querySelector(alvo)) || document.getElementById("pjAbas");
		destino.scrollIntoView({
			behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
			block: "start",
		});
	}

	pagina.addEventListener("click", (evento) => {
		const aba = evento.target.closest('#pjAbas [role="tab"][data-aba]');
		if (!aba) return;
		const url = new URL(window.location.href);
		url.searchParams.set("aba", aba.dataset.aba);
		history.replaceState(null, "", url.href);
	});

	// ─── ações do ciclo ─────────────────────────────────────────

	const acoes = {
		async enviar(botao) {
			await comBotao(botao, "Enviando…", async () => {
				await chamar("enviar_projeto_para_aprovacao", { projeto_name: dados.projeto });
				recarregar("Enviado para aprovação. Quem aprova recebeu o aviso.", "resumo");
			});
		},
		async aprovar(botao) {
			await comBotao(botao, "Aprovando…", async () => {
				const r = await chamar("aprovar_projeto_etapa", { projeto_name: dados.projeto });
				recarregar(
					r.status === "Aprovado"
						? "Projeto aprovado em todas as etapas. A coordenação foi avisada."
						: "Etapa aprovada. O projeto seguiu para a próxima etapa."
				);
			});
		},
		async ajustes(botao) {
			const campo = document.getElementById("pjAjustesTexto");
			const texto = (campo.value || "").trim();
			if (!texto) {
				campo.setAttribute("aria-invalid", "true");
				campo.focus();
				toast("error", "Escreva o que precisa mudar.");
				return;
			}
			await comBotao(botao, "Enviando…", async () => {
				await chamar("solicitar_alteracoes_projeto", {
					projeto_name: dados.projeto,
					comentarios: texto,
				});
				recarregar("Pedido enviado. A coordenação recebeu seu comentário.");
			});
		},
		async iniciar(botao) {
			await comBotao(botao, "Iniciando…", async () => {
				await chamar("iniciar_execucao_projeto", { projeto_name: dados.projeto });
				recarregar("Execução iniciada. Bom trabalho!", "tarefas");
			});
		},
		async encerrar(botao) {
			await comBotao(botao, "Enviando convites…", async () => {
				await chamar("iniciar_avaliacao_projeto", { projeto_name: dados.projeto });
				recarregar("Convites de avaliação enviados.", "avaliacao");
			});
		},
		async concluir(botao) {
			await comBotao(botao, "Concluindo…", async () => {
				await chamar("concluir_projeto_execucao", {
					projeto_name: dados.projeto,
					confirmar_sem_avaliacao: 1,
				});
				recarregar("Projeto concluído.", "resumo");
			});
		},
		async cancelar(botao) {
			await comBotao(botao, "Cancelando…", async () => {
				await chamar("cancelar_projeto", { projeto_name: dados.projeto });
				recarregar("Projeto cancelado.", "resumo");
			});
		},
		async pessoa(botao) {
			await salvarPessoa(botao);
		},
		async remover(botao) {
			const idx = Number(document.getElementById("dlgRemoverPessoa").dataset.idx);
			const linhas = dados.envolvidos.filter((_, i) => i !== idx);
			await comBotao(botao, "Removendo…", async () => {
				await chamar("salvar_envolvidos_projeto_execucao", {
					projeto_name: dados.projeto,
					envolvidos: linhas,
				});
				recarregar("Pessoa removida do projeto.", "pessoas");
			});
		},
		async reuniao(botao) {
			await salvarReuniao(botao);
		},
	};

	async function concluirProjeto(botao) {
		const enc = dados.encerramento || {};
		if (!enc.completo) {
			const faltas = [];
			const semResposta = (enc.total || 0) - (enc.respostas || 0);
			if (semResposta > 0)
				faltas.push(
					semResposta === 1
						? "1 avaliação individual"
						: `${semResposta} avaliações individuais`
				);
			if (!enc.geral_preenchida) faltas.push("a avaliação geral");
			document.getElementById("pjConcluirTexto").textContent = `Ainda faltam ${faltas.join(
				" e "
			)}. Você pode concluir agora e completar a avaliação geral depois, mas quem não respondeu deixa de receber lembretes.`;
			abrir("dlgConcluir");
			return;
		}
		await comBotao(botao, "Concluindo…", async () => {
			await chamar("concluir_projeto_execucao", { projeto_name: dados.projeto });
			recarregar("Projeto concluído.", "resumo");
		});
	}

	document.addEventListener("click", async (evento) => {
		const alvo = evento.target;

		const abrirDlg = alvo.closest("[data-pj-abrir]");
		if (abrirDlg && !abrirDlg.disabled) {
			abrir(abrirDlg.dataset.pjAbrir);
			return;
		}

		const acao = alvo.closest("[data-pj-acao]");
		if (acao && acoes[acao.dataset.pjAcao]) {
			await acoes[acao.dataset.pjAcao](acao);
			return;
		}

		const aba = alvo.closest("[data-pj-aba]");
		if (aba) {
			const dlg = aba.closest("dialog");
			if (dlg && dlg.open) dlg.close();
			irParaAba(aba.dataset.pjAba, aba.dataset.pjIr);
			return;
		}

		const concluir = alvo.closest("[data-pj-concluir]");
		if (concluir) {
			await concluirProjeto(concluir);
			return;
		}

		const resolver = alvo.closest("[data-pj-resolver]");
		if (resolver) {
			await comBotao(resolver, "Salvando…", async () => {
				await chamar("resolver_comentario_revisao", {
					projeto_name: dados.projeto,
					comentario_name: resolver.dataset.pjResolver,
				});
				recarregar("Pedido marcado como resolvido.");
			});
			return;
		}

		const copiarLink = alvo.closest("[data-pj-copiar-link]");
		if (copiarLink) {
			await copiar(
				new URL(copiarLink.dataset.pjCopiarLink, window.location.origin).href,
				"Link do projeto copiado."
			);
			return;
		}

		const copiarTexto = alvo.closest("[data-copiar]");
		if (copiarTexto) {
			await copiar(copiarTexto.dataset.copiar, "E-mail copiado.");
			return;
		}

		const ver = alvo.closest("[data-pj-ver]");
		if (ver) {
			verPessoa(Number(ver.dataset.pjVer));
			return;
		}

		const pessoa = alvo.closest("[data-pj-pessoa]");
		if (pessoa) {
			fechar("dlgPessoaCartao");
			abrirPessoa(pessoa.dataset.pjPessoa);
			return;
		}

		const remover = alvo.closest("[data-pj-remover]");
		if (remover) {
			fechar("dlgPessoaCartao");
			const dlg = document.getElementById("dlgRemoverPessoa");
			const linha = dados.envolvidos[Number(remover.dataset.pjRemover)] || {};
			dlg.dataset.idx = remover.dataset.pjRemover;
			dlg.querySelector("h2").textContent = `Remover ${
				linha.nome || "esta pessoa"
			} do projeto?`;
			abrir("dlgRemoverPessoa");
			return;
		}

		const reuniao = alvo.closest("[data-pj-reuniao]");
		if (reuniao) {
			await abrirReuniao(reuniao.dataset.pjReuniao);
			return;
		}

		const reenviar = alvo.closest("[data-pj-reenviar]");
		if (reenviar) {
			await comBotao(reenviar, "Enviando…", async () => {
				await chamar("reenviar_email_avaliacao", {
					projeto_name: dados.projeto,
					avaliador_idx: Number(reenviar.dataset.pjReenviar),
				});
				reenviar.textContent = "Reenviado";
				toast("success", "Convite reenviado por e-mail e WhatsApp.");
			});
			return;
		}

		const resposta = alvo.closest("[data-pj-resposta]");
		if (resposta) {
			mostrarResposta(Number(resposta.dataset.pjResposta));
			return;
		}

		const resumo = alvo.closest("[data-pj-resumo]");
		if (resumo) {
			const metodo =
				resumo.dataset.pjResumo === "completo"
					? "solicitar_resumo_avaliacao_completa"
					: "solicitar_resumo_avaliacoes_individuais";
			await comBotao(resumo, "Pedindo o resumo…", async () => {
				await chamar(metodo, { projeto_name: dados.projeto });
				recarregar("Resumo sendo gerado. Leva cerca de um minuto.", "avaliacao");
			});
		}
	});

	async function copiar(texto, aviso) {
		try {
			await navigator.clipboard.writeText(texto);
			toast("success", aviso);
		} catch (e) {
			toast("error", "Não deu para copiar. Selecione e copie à mão.");
		}
	}

	// ─── pessoas ────────────────────────────────────────────────

	let pessoaEmEdicao = null;

	function tipoEscolhido() {
		const marcado = document.querySelector('#pjFormPessoa input[name="tipo_pessoa"]:checked');
		return marcado ? marcado.value : "Associado";
	}

	function mostrarCamposDoTipo() {
		const tipo = tipoEscolhido();
		document.querySelectorAll("#pjFormPessoa [data-tipo]").forEach((el) => {
			el.hidden = el.dataset.tipo !== tipo;
		});
	}

	document.addEventListener("change", (evento) => {
		if (evento.target.matches('#pjFormPessoa input[name="tipo_pessoa"]'))
			mostrarCamposDoTipo();
		if (evento.target.matches('#pjFormAvaliacao input[type="radio"]')) {
			const linha = evento.target.closest(".pj-objat-linha");
			const motivo = linha && linha.querySelector(".pj-objat-motivo");
			if (motivo) motivo.hidden = !["Nao", "Parcialmente"].includes(evento.target.value);
		}
	});

	function abrirPessoa(indice) {
		const dlg = document.getElementById("dlgPessoa");
		if (!dlg) return;
		const form = document.getElementById("pjFormPessoa");
		const nova = indice === "" || indice == null;
		pessoaEmEdicao = nova ? null : Number(indice);
		const linha = nova ? {} : dados.envolvidos[pessoaEmEdicao] || {};

		dlg.querySelector("h2").textContent = nova
			? "Adicionar pessoa"
			: `Editar ${linha.nome || "pessoa"}`;
		form.querySelector("[data-so-nova]").hidden = !nova;
		// Na edição, "recebe a avaliação" fica no cartão da pessoa.
		form.querySelector("[data-so-nova-aval]").hidden = !nova;
		const nome = form.querySelector("[data-so-edicao]");
		nome.hidden = nova;
		nome.textContent = linha.nome || "";
		document.getElementById("pjPesFuncao").value = linha.funcao || "";
		document.getElementById("pjPesAvalia").checked = nova
			? true
			: Boolean(Number(linha.participa_avaliacao));
		if (nova) {
			form.querySelectorAll(
				'input[type="text"], input[type="email"], input[type="tel"]'
			).forEach((el) => {
				if (el.id !== "pjPesFuncao") el.value = "";
			});
			form.querySelectorAll(".select").forEach((el) => {
				el.value = "";
			});
			form.querySelector('input[name="tipo_pessoa"][value="Associado"]').checked = true;
			mostrarCamposDoTipo();
		}
		abrir("dlgPessoa");
	}

	async function salvarPessoa(botao) {
		const linhas = dados.envolvidos.map((e) => ({ ...e }));
		const funcao = document.getElementById("pjPesFuncao").value.trim();
		const avalia = document.getElementById("pjPesAvalia").checked ? 1 : 0;

		if (pessoaEmEdicao != null) {
			Object.assign(linhas[pessoaEmEdicao], { funcao, participa_avaliacao: avalia });
		} else {
			const tipo = tipoEscolhido();
			const nova = {
				tipo_pessoa: tipo,
				funcao,
				participa_avaliacao: avalia,
				coordenador: 0,
				padrinho_orientador: 0,
				aprovador: 0,
			};
			if (tipo === "Outro") {
				nova.nome = document.getElementById("pjPesNome").value.trim();
				nova.email = document.getElementById("pjPesEmail").value.trim();
				nova.telefone = document.getElementById("pjPesTelefone").value.trim();
				if (!nova.nome || !nova.email || !nova.telefone) {
					toast("error", "Preencha nome, e-mail e telefone.");
					return;
				}
			} else {
				const campo = tipo === "Associado" ? "associado" : "responsavel";
				const escolha = document.getElementById(
					tipo === "Associado" ? "pjPesAssociado" : "pjPesResponsavel"
				);
				nova[campo] = escolha ? escolha.value : "";
				if (!nova[campo]) {
					toast(
						"error",
						tipo === "Associado" ? "Escolha o associado." : "Escolha o responsável."
					);
					return;
				}
			}
			linhas.push(nova);
		}

		await comBotao(botao, "Salvando…", async () => {
			await chamar("salvar_envolvidos_projeto_execucao", {
				projeto_name: dados.projeto,
				envolvidos: linhas,
			});
			fechar("dlgPessoa");
			recarregar(
				pessoaEmEdicao == null ? "Pessoa adicionada ao projeto." : "Pessoa atualizada.",
				"pessoas",
				pessoaEmEdicao == null ? {} : { pessoa: pessoaEmEdicao }
			);
		});
	}

	// Cartão da pessoa: painel ao lado no computador, folha que sobe no celular.
	const largo = matchMedia("(min-width: 1024px)");

	function verPessoa(indice, abrirFolha = true) {
		const molde = document.getElementById(`pjCartao-${indice}`);
		if (!molde || (!largo.matches && !abrirFolha)) return;
		const cartao = molde.content.cloneNode(true);
		const nome = cartao.querySelector(".pj-pes-cartao").dataset.nome || "Pessoa";
		pagina.querySelectorAll("[data-pj-ver]").forEach((linha) => {
			linha.setAttribute("aria-pressed", String(Number(linha.dataset.pjVer) === indice));
		});
		if (largo.matches) {
			document.getElementById("pjPessoaPainel").replaceChildren(cartao);
		} else if (abrirFolha) {
			const dlg = document.getElementById("dlgPessoaCartao");
			dlg.querySelector("h2").textContent = nome;
			document.getElementById("pjPessoaCartaoCorpo").replaceChildren(cartao);
			abrir("dlgPessoaCartao");
		}
	}

	const listaPessoas = document.getElementById("pjPessoas");
	if (listaPessoas) {
		const aberta = listaPessoas.dataset.aberta;
		if (aberta !== "") verPessoa(Number(aberta));
		else {
			const primeira = listaPessoas.querySelector("[data-pj-ver]");
			if (primeira) verPessoa(Number(primeira.dataset.pjVer), false);
		}
	}

	document.addEventListener("change", async (evento) => {
		const chave = evento.target.closest("[data-pj-avalia]");
		if (!chave) return;
		const indice = Number(chave.dataset.pjAvalia);
		const linhas = dados.envolvidos.map((e, i) =>
			i === indice ? { ...e, participa_avaliacao: chave.checked ? 1 : 0 } : { ...e }
		);
		chave.disabled = true;
		try {
			await chamar("salvar_envolvidos_projeto_execucao", {
				projeto_name: dados.projeto,
				envolvidos: linhas,
			});
			recarregar(
				chave.checked
					? "Vai receber o convite de avaliação."
					: "Não vai receber o convite de avaliação.",
				"pessoas",
				{ pessoa: indice }
			);
		} catch (erro) {
			chave.checked = !chave.checked;
			chave.disabled = false;
			toast("error", erro.message);
		}
	});

	// ─── reuniões ───────────────────────────────────────────────

	const editores = { pauta: null, ata: null };
	let reuniaoAtual = null;

	function paraCampoDeData(valor) {
		const texto = String(valor || "").trim();
		const m = texto.match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/);
		return m ? `${m[1]}T${m[2]}` : "";
	}

	function doCampoDeData(valor) {
		const texto = String(valor || "").trim();
		if (!texto) return "";
		return texto.length === 16 ? `${texto.replace("T", " ")}:00` : texto.replace("T", " ");
	}

	async function criarEditor(id) {
		const host = document.getElementById(id);
		if (!host || !window.gris?.editor?.create) return null;
		try {
			return await window.gris.editor.create(host, {
				initialValue: "",
				height: "220px",
				toolbarItems: [["heading", "bold", "italic"], ["ul", "ol", "task"], ["link"]],
			});
		} catch (e) {
			return null;
		}
	}

	function somenteLeitura(editor, id, travar) {
		const host = document.getElementById(id);
		if (!host) return;
		host.classList.toggle("is-readonly", travar);
		host.querySelectorAll("[contenteditable]").forEach((el) =>
			el.setAttribute("contenteditable", travar ? "false" : "true")
		);
	}

	async function abrirReuniao(nome) {
		const dlg = document.getElementById("dlgReuniao");
		if (!dlg) return;
		if (!editores.pauta)
			[editores.pauta, editores.ata] = await Promise.all([
				criarEditor("pjReuPauta"),
				criarEditor("pjReuAta"),
			]);

		reuniaoAtual = nome ? (dados.reunioes || []).find((r) => r.name === nome) || null : null;
		const editavel = Boolean(perm.pode_editar_execucao);
		dlg.querySelector("h2").textContent = reuniaoAtual
			? reuniaoAtual.descricao || "Reunião"
			: "Marcar reunião";
		document.getElementById("pjReuDescricao").value = reuniaoAtual
			? reuniaoAtual.descricao || ""
			: "";
		const data = document.getElementById("pjReuData");
		if (data) data.value = paraCampoDeData(reuniaoAtual && reuniaoAtual.data_hora);
		if (editores.pauta) editores.pauta.setHTML((reuniaoAtual && reuniaoAtual.pauta) || "");
		if (editores.ata) editores.ata.setHTML((reuniaoAtual && reuniaoAtual.ata) || "");
		somenteLeitura(editores.pauta, "pjReuPauta", !editavel);
		// A ata só existe para reunião já salva.
		const comAta = Boolean(reuniaoAtual);
		document.getElementById("pjReuAta").hidden = !comAta;
		document.getElementById("pjReuAtaDica").hidden = comAta;
		somenteLeitura(editores.ata, "pjReuAta", !editavel);
		abrir("dlgReuniao");
	}

	async function salvarReuniao(botao) {
		const descricao = document.getElementById("pjReuDescricao").value.trim();
		const dataHora = doCampoDeData(document.getElementById("pjReuData")?.value);
		if (!descricao || !dataHora) {
			toast(
				"error",
				!descricao ? "Informe o assunto da reunião." : "Escolha a data e a hora."
			);
			return;
		}
		const payload = {
			name: reuniaoAtual ? reuniaoAtual.name : "",
			descricao,
			data_hora: dataHora,
			pauta: editores.pauta
				? editores.pauta.getHTML()
				: (reuniaoAtual && reuniaoAtual.pauta) || "",
			ata: reuniaoAtual && editores.ata ? editores.ata.getHTML() : "",
		};
		await comBotao(botao, "Salvando…", async () => {
			await chamar("salvar_reuniao_projeto_execucao", {
				projeto_name: dados.projeto,
				reuniao: payload,
			});
			fechar("dlgReuniao");
			recarregar(
				reuniaoAtual
					? "Reunião atualizada."
					: "Reunião marcada. A equipe vê na agenda do projeto.",
				"reunioes"
			);
		});
	}

	// ─── avaliação ──────────────────────────────────────────────

	const ROTULOS_RESPOSTA = [
		["resultado_projeto", "Nota para o resultado"],
		["satisfacao_colaboracao", "Nota para a colaboração da equipe"],
		["objetivos_atingidos", "Os objetivos foram atingidos?"],
		["muito_bom", "O que foi muito bom"],
		["pontos_melhoria", "O que pode melhorar"],
	];

	function mostrarResposta(indice) {
		const r = (dados.individuais || [])[indice];
		if (!r) return;
		const dlg = document.getElementById("dlgResposta");
		dlg.querySelector("h2").textContent = `Resposta de ${
			r.avaliador || r.email || "avaliador"
		}`;
		document.getElementById("pjRespostaCorpo").innerHTML = ROTULOS_RESPOSTA.map(
			([campo, rotulo]) => {
				const valor = r[campo];
				const texto =
					valor == null || valor === ""
						? "Não respondeu."
						: campo.startsWith("resultado") || campo.startsWith("satisfacao")
						? `${valor} de 10`
						: valor;
				return `<div><dt>${esc(rotulo)}</dt><dd>${esc(texto)}</dd></div>`;
			}
		).join("");
		abrir("dlgResposta");
	}

	const formAvaliacao = document.getElementById("pjFormAvaliacao");
	if (formAvaliacao) {
		formAvaliacao.addEventListener("submit", async (evento) => {
			evento.preventDefault();
			const objetivos = [...formAvaliacao.querySelectorAll(".pj-objat-linha")].map(
				(linha) => ({
					objetivo: linha.dataset.objetivo || "",
					objetivo_atingido:
						(linha.querySelector('input[type="radio"]:checked') || {}).value || "",
					porque_nao_foi_atingido:
						(linha.querySelector("[data-motivo]") || {}).value || "",
				})
			);
			const dadosAvaliacao = { objetivos_atingidos: objetivos };
			formAvaliacao.querySelectorAll("textarea[name]").forEach((campo) => {
				dadosAvaliacao[campo.name] = campo.value;
			});
			await comBotao(document.getElementById("pjSalvarAvaliacao"), "Salvando…", async () => {
				await chamar("salvar_avaliacao_geral_projeto", {
					projeto_name: dados.projeto,
					data: JSON.stringify(dadosAvaliacao),
				});
				recarregar("Avaliação geral salva.", "avaliacao");
			});
		});
	}

	// Resumo por IA em geração: consulta a cada 5 s e recarrega quando terminar.
	if (pagina.querySelector("[data-pj-gerando]")) {
		let tentativas = 0;
		const timer = setInterval(async () => {
			tentativas += 1;
			try {
				const r = await chamar("consultar_resumo_avaliacao", {
					projeto_name: dados.projeto,
				});
				const pronto =
					r.resumo_avaliacoes_individuais !== GERANDO &&
					r.resumo_avaliacao_completa !== GERANDO;
				if (pronto) {
					clearInterval(timer);
					recarregar("Resumo pronto.", "avaliacao");
				}
			} catch (e) {
				clearInterval(timer);
			}
			if (tentativas > 60) clearInterval(timer);
		}, 5000);
	}

	// ─── quadro de tarefas ──────────────────────────────────────

	function iniciarQuadro() {
		if (!window.GrisKanbanTarefas || !document.getElementById("taskKanban")) return;
		const quadro = new window.GrisKanbanTarefas("#taskKanban", {
			mode: "projeto",
			currentUser: String(dados.usuario || ""),
			currentUserFullName: String(dados.usuario_nome || ""),
			canEdit: Boolean(perm.pode_editar_execucao),
			responsavelOptions: dados.responsavel_options || [],
			onSaveTask: async (tarefa) => {
				const r = await chamar("salvar_tarefa_projeto_execucao", {
					projeto_name: dados.projeto,
					tarefa,
				});
				return { tarefas: r.tarefas || [] };
			},
			onMoveTask: async (nome, status) => {
				const r = await chamar("atualizar_status_tarefa_projeto_execucao", {
					projeto_name: dados.projeto,
					tarefa_name: nome,
					status,
				});
				return { tarefas: r.tarefas || [] };
			},
			onLoadComments: async (nome) => {
				const r = await chamar("get_tarefa_projeto_execucao_comentarios", {
					projeto_name: dados.projeto,
					tarefa_name: nome,
				});
				return { comentarios: r.comentarios || [] };
			},
			onAddComment: async (nome, texto) => {
				const r = await chamar("adicionar_comentario_tarefa_projeto_execucao", {
					projeto_name: dados.projeto,
					tarefa_name: nome,
					conteudo: texto,
				});
				return { comentarios: r.comentarios || [] };
			},
			onEditComment: async (comentario, texto) => {
				const r = await chamar("editar_comentario_tarefa_projeto_execucao", {
					projeto_name: dados.projeto,
					tarefa_name: quadro.activeTask?.name || "",
					comentario_name: comentario,
					conteudo: texto,
				});
				return { comentarios: r.comentarios || [] };
			},
			onDeleteComment: async (comentario) => {
				const r = await chamar("apagar_comentario_tarefa_projeto_execucao", {
					projeto_name: dados.projeto,
					tarefa_name: quadro.activeTask?.name || "",
					comentario_name: comentario,
				});
				return { comentarios: r.comentarios || [] };
			},
		});
		quadro.setTasks(dados.tarefas || []);
		if (!perm.pode_editar_execucao && quadro.setHint) quadro.setHint("");
	}

	if (document.readyState === "loading")
		document.addEventListener("DOMContentLoaded", iniciarQuadro);
	else iniciarQuadro();
})();
