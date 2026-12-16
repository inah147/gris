/* Ofício: escolha do modelo, elaboração e ofício emitido.

   O servidor é a fonte de tudo. Aqui fica só o rascunho da tela (o que a pessoa escolheu
   e digitou); a cada mudança `montar` devolve os campos do modelo (valor, sugestão da
   atividade e se foi alterado), as partes sugeridas, as pendências e a folha já pronta.

   Modo Livre ("Editar o texto"): o corpo e o encerramento da folha viram o `gris.editor`.
   O formulário continua redesenhando cabeçalho, destinatário e assinaturas em volta do
   editor, que nunca sai do lugar (o cursor fica onde está). Quem decide o texto nas ações
   (editar, restaurar, gerar de novo) é o servidor: a tela adota o rascunho que ele devolve. */
(() => {
	const API = "/api/method/gris.api.oficios.api.";
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const PARTES = ["assunto", "enderecamento", "saudacao", "encerramento"];
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;

	// A descrição do toast vira innerHTML: o texto vai escapado.
	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: {
					config: {
						category: categoria,
						description: esc(texto).replace(/\n/g, "<br>"),
						duration: categoria === "error" ? 8000 : 5000,
					},
				},
			})
		);
	}

	/* ---------------------------------------------------------------- servidor */

	function mensagemDoErro(json, status) {
		try {
			const lista = JSON.parse((json && json._server_messages) || "[]");
			const ultima = lista.length ? JSON.parse(lista[lista.length - 1]) : null;
			if (ultima && ultima.message) {
				// DOMParser não executa nada do que lê: só tira as tags da mensagem.
				const html = String(ultima.message).replace(/<br\s*\/?>/gi, "\n");
				return new DOMParser().parseFromString(html, "text/html").body.textContent.trim();
			}
		} catch (_) {
			/* mensagem fora do formato: fica a genérica */
		}
		if (status === 403) return "Você não tem acesso a este ofício.";
		return "Não foi possível concluir agora. Tente de novo.";
	}

	async function responder(resposta) {
		let json = null;
		try {
			json = await resposta.json();
		} catch (_) {
			/* resposta sem JSON */
		}
		if (!resposta.ok) return { ok: false, erro: mensagemDoErro(json, resposta.status) };
		return { ok: true, ...((json && json.message) || {}) };
	}

	// `frappe.call` do portal nunca chama `error`; com fetch dá para tratar cada falha.
	async function chamar(metodo, corpo, arquivo) {
		const cabecalhos = {
			"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
			"X-Requested-With": "XMLHttpRequest",
		};
		let body;
		if (arquivo) {
			body = new FormData();
			Object.entries(corpo || {}).forEach(([k, v]) => body.append(k, v));
			body.append("arquivo", arquivo, arquivo.name);
		} else {
			cabecalhos["Content-Type"] = "application/json";
			body = JSON.stringify(corpo || {});
		}
		try {
			const resposta = await fetch(API + metodo, {
				method: "POST",
				headers: cabecalhos,
				credentials: "same-origin",
				body,
			});
			return await responder(resposta);
		} catch (_) {
			return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
		}
	}

	async function comBotao(botao, tarefa) {
		const botoes = botao ? [botao] : [];
		botoes.forEach((b) => {
			b.disabled = true;
			b.setAttribute("aria-busy", "true");
		});
		try {
			return await tarefa();
		} finally {
			botoes.forEach((b) => {
				b.disabled = false;
				b.removeAttribute("aria-busy");
			});
		}
	}

	function ligarDialogos() {
		$$("dialog.ofp-dialogo").forEach((dlg) => {
			dlg.addEventListener("click", (ev) => {
				if (ev.target === dlg || ev.target.closest("[data-fechar]")) dlg.close();
			});
		});
	}

	/* ================================================================ escolha do modelo */

	function iniciarEscolha() {
		const busca = $("#ofp-busca-modelo");
		if (!busca) return;
		const normal = (t) =>
			String(t || "")
				.toLowerCase()
				.normalize("NFD")
				.replace(/[̀-ͯ]/g, "");
		busca.addEventListener("input", () => {
			const termos = normal(busca.value).split(/\s+/).filter(Boolean);
			let algum = false;
			$$("[data-categoria]").forEach((cat) => {
				let visiveis = 0;
				$$(".ofp-modelo", cat).forEach((m) => {
					const texto = normal(m.dataset.busca);
					const mostra = termos.every((t) => texto.includes(t));
					m.hidden = !mostra;
					if (mostra) visiveis += 1;
				});
				cat.hidden = visiveis === 0;
				if (visiveis) algum = true;
			});
			$("#ofp-sem-modelo").hidden = algum;
		});
	}

	/* ================================================================ ofício emitido */

	function iniciarEmitido(dados) {
		const oficio = dados.estado.oficio;
		ligarDialogos();

		async function agir(botao, metodo, corpo, depois) {
			const r = await comBotao(botao, () => chamar(metodo, corpo));
			if (!r.ok) {
				aviso("error", r.erro);
				return;
			}
			depois(r);
		}

		document.addEventListener("click", async (ev) => {
			const botao = ev.target.closest("[data-acao]");
			if (!botao) return;
			const acao = botao.dataset.acao;
			if (acao === "marcar_enviado") {
				await agir(botao, "marcar_enviado", { oficio }, () => window.location.reload());
			} else if (acao === "duplicar") {
				await agir(botao, "duplicar", { oficio }, (r) => {
					window.location.href = r.url;
				});
			} else if (acao === "google_docs") {
				// A janela abre já no clique: depois do await o navegador a bloquearia.
				const janela = window.open("", "_blank");
				const r = await comBotao(botao, () => chamar("exportar_google_docs", { oficio }));
				if (!r.ok || !r.google_doc_url) {
					if (janela) janela.close();
					aviso(
						"error",
						r.erro || "Não foi possível criar o documento no Google agora."
					);
					return;
				}
				if (janela) {
					janela.opener = null;
					janela.location.href = r.google_doc_url;
				} else {
					window.location.href = r.google_doc_url;
				}
			} else if (acao === "cancelar") {
				$("#ofp-motivo").value = "";
				$("#ofp-dlg-cancelar").showModal();
				$("#ofp-motivo").focus();
			}
		});

		const confirmar = $("#ofp-confirmar-cancelar");
		if (confirmar) {
			confirmar.addEventListener("click", async () => {
				const motivo = $("#ofp-motivo").value.trim();
				if (!motivo) {
					aviso("error", "Conte o motivo do cancelamento.");
					$("#ofp-motivo").focus();
					return;
				}
				await agir(confirmar, "cancelar", { oficio, motivo }, () =>
					window.location.reload()
				);
			});
		}
	}

	/* ================================================================ elaboração */

	function iniciarElaboracao(dados) {
		const form = $("#ofp-form");
		const folha = $("#ofp-folha");
		let estado = dados.estado;
		let oficio = estado.oficio || null;
		const rascunho = JSON.parse(JSON.stringify(estado.rascunho));
		// A apresentação acompanha o modelo até a pessoa escolher outra à mão.
		let apresentacaoManual = rascunho.apresentacao !== estado.modelo.apresentacao;
		let versao = 0; // muda a cada edição: diz se há algo não salvo
		let salva = 0;
		let pedido = 0; // descarta respostas de `montar` que chegaram fora de ordem
		let espera = null;
		let chaveDosCampos = "";

		ligarDialogos();

		const payload = () => ({ dados: { ...rascunho, oficio } });
		const LIVRE = "Livre";
		const emLivre = () => rascunho.modo === LIVRE;
		// Editores da folha no modo Livre e o quadro que os envolve.
		const livre = { corpo: null, encerramento: null, moldura: null, abrindo: null };
		let desfazer = null; // estado do texto antes da última troca, para "Desfazer"
		let ia = null; // assistente de IA (só quando o servidor o pôs na página)

		/* ---------------------------------------------------------- desenho */

		function resumo(id, texto) {
			const alvo = $(`[data-resumo="${id}"]`);
			if (alvo) alvo.textContent = texto;
		}

		function desenharPartes() {
			PARTES.forEach((parte) => {
				const campo = $(`[data-parte="${parte}"]`);
				const personalizado = !!rascunho[`${parte}_personalizado`];
				if (campo && !personalizado && document.activeElement !== campo) {
					campo.value = estado.partes[parte] || "";
				}
				const origem = $(`[data-origem="${parte}"]`);
				if (!origem) return;
				$("[data-tag-sugerido]", origem).hidden = personalizado;
				$("[data-tag-personalizado]", origem).hidden = !personalizado;
				$("[data-restaurar]", origem).hidden = !personalizado;
			});
		}

		function desenharDestinatario() {
			const alvo = $("#ofp-inferencia span");
			const d = estado.destinatario || {};
			if (d.tipo) {
				alvo.innerHTML = `${esc(d.descricao)} Saudação: <b>“${esc(
					estado.partes.saudacao
				)}”</b>`;
			} else {
				alvo.textContent = "Preencha o nome da pessoa, a entidade ou os dois.";
			}
			const r = rascunho.destinatario;
			const partes = [r.nome, r.cargo, r.entidade].filter(Boolean);
			resumo("destinatario", partes.length ? partes.join(" · ") : "Ninguém ainda");
		}

		function idDoCampo(c) {
			return `ofp-c-${esc(c.chave)}`;
		}

		function htmlDoCampo(c) {
			const id = idDoCampo(c);
			const largura =
				{ meia: "", terco: "ofp-campo--terco", inteira: "ofp-campo--inteira" }[
					c.largura
				] || "";
			const ajuda = c.ajuda
				? `<p class="ofp-dica" id="${id}-ajuda">${esc(c.ajuda)}</p>`
				: "";
			const descrita = c.ajuda ? ` aria-describedby="${id}-ajuda"` : "";
			const origem = c.da_atividade
				? `<span class="ofp-origem" data-origem-campo="${esc(c.chave)}"></span>`
				: "";
			const cabeca = `<div class="ofp-campo__linha"><label class="label" for="${id}" id="${id}-rotulo">${esc(
				c.rotulo
			)}</label>${origem}</div>`;
			if (c.tipo === "sim") {
				return `<div class="ofp-campo ofp-campo--inteira ofp-campo--sim" data-campo="${esc(
					c.chave
				)}" data-tipo="sim">
					<span class="ofp-campo__textos"><label class="label" for="${id}">${esc(c.rotulo)}</label>${
					c.ajuda ? `<span class="ofp-dica">${esc(c.ajuda)}</span>` : ""
				}</span>
					<label class="switch"><input type="checkbox" role="switch" class="input" id="${id}"></label>
				</div>`;
			}
			let controle;
			if (c.tipo === "texto") {
				controle = `<textarea class="textarea" id="${id}" rows="3" maxlength="4000"${descrita}></textarea>`;
			} else if (c.tipo === "data" || c.tipo === "hora") {
				controle =
					c.tipo === "data"
						? "<div data-modelo-data></div>"
						: "<div data-modelo-hora></div>";
			} else if (c.tipo === "numero") {
				controle = `<input type="text" class="input" id="${id}" inputmode="numeric" maxlength="6" autocomplete="off"${descrita}>`;
			} else {
				controle = `<input type="text" class="input" id="${id}" maxlength="300" autocomplete="off"${descrita}>`;
			}
			const classeLargura = c.tipo === "texto" ? "ofp-campo--inteira" : largura;
			return `<div class="ofp-campo ${classeLargura}" data-campo="${esc(
				c.chave
			)}" data-tipo="${esc(c.tipo)}">${cabeca}${controle}${ajuda}</div>`;
		}

		// Data e hora vêm dos componentes do design system, clonados do <template>; o
		// MutationObserver do Basecoat inicializa o que entra na página.
		function montarSeletor(caixa, c) {
			const id = idDoCampo(c);
			const data = c.tipo === "data";
			const molde = document.getElementById(data ? "ofp-modelo-data" : "ofp-modelo-hora");
			const el = molde.content.firstElementChild.cloneNode(true);
			[el, ...el.querySelectorAll("*")].forEach((no) => {
				Array.from(no.attributes).forEach((attr) => {
					if (attr.value.includes("__ID__"))
						no.setAttribute(attr.name, attr.value.replaceAll("__ID__", id));
				});
			});
			if (data) {
				$("[data-datepicker-value]", el).value = c.valor || "";
				$(".datepicker-trigger", el).setAttribute("aria-labelledby", `${id}-rotulo`);
			} else {
				$("[data-timepicker-value]", el).value = c.valor || "";
				$("[data-timepicker-campo]", el).value = c.valor || "";
				$("[data-timepicker-campo]", el).setAttribute("aria-labelledby", `${id}-rotulo`);
			}
			$(`label[for="${id}"]`, caixa)?.removeAttribute("for");
			caixa
				.querySelector(data ? "[data-modelo-data]" : "[data-modelo-hora]")
				.replaceWith(el);
		}

		function valorNaTela(caixa) {
			const tipo = caixa.dataset.tipo;
			if (tipo === "sim") return $("input", caixa).checked ? "1" : "0";
			if (tipo === "data") return $("[data-datepicker-value]", caixa)?.value || "";
			if (tipo === "hora") return $("[data-timepicker-value]", caixa)?.value || "";
			return $("input, textarea", caixa).value;
		}

		function porNaTela(caixa, valor) {
			const tipo = caixa.dataset.tipo;
			if (tipo === "sim") {
				$("input", caixa).checked = valor === "1";
				return;
			}
			if (tipo === "data" || tipo === "hora") return; // só muda pela pessoa ou ao redesenhar
			const campo = $("input, textarea", caixa);
			if (document.activeElement !== campo) campo.value = valor || "";
		}

		function desenharCampos() {
			const campos = estado.campos || [];
			const chave = `${estado.modelo.chave}|${estado.atividade.name}`;
			const caixas = {
				atividade: $("#ofp-campos-atividade"),
				modelo: $("#ofp-campos-modelo"),
			};
			if (chave !== chaveDosCampos) {
				chaveDosCampos = chave;
				Object.entries(caixas).forEach(([grupo, caixa]) => {
					const doGrupo = campos.filter(
						(c) => (c.grupo === "atividade" ? "atividade" : "modelo") === grupo
					);
					caixa.innerHTML = doGrupo.map(htmlDoCampo).join("");
					doGrupo.forEach((c) => {
						const el = $(`[data-campo="${c.chave}"]`, caixa);
						if (c.tipo === "data" || c.tipo === "hora") montarSeletor(el, c);
					});
				});
				$("#ofp-bloco-modelo").hidden = !campos.some((c) => c.grupo !== "atividade");
			}
			const efetivos = Object.fromEntries(campos.map((c) => [c.chave, c.valor]));
			let preenchidos = 0;
			let doModelo = 0;
			campos.forEach((c) => {
				const caixa = $(`[data-campo="${c.chave}"]`, form);
				if (!caixa) return;
				porNaTela(caixa, c.valor);
				caixa.hidden = !!c.se && efetivos[c.se] !== "1";
				caixa.classList.toggle("ofp-campo--alterado", !!c.alterado);
				const origem = $(`[data-origem-campo="${c.chave}"]`, caixa);
				if (origem) {
					if (c.alterado) {
						origem.innerHTML = `<span class="ofp-tag ofp-tag--alterado">${icone(
							"pencil"
						)} alterado</span><button type="button" class="ofp-link" data-restaurar-campo="${esc(
							c.chave
						)}">usar da atividade</button>`;
					} else if (c.sugerido && c.valor === c.sugerido) {
						origem.innerHTML = `<span class="ofp-tag">${icone(
							"sparkles"
						)} da atividade</span>`;
					} else {
						origem.innerHTML = "";
					}
				}
				if (c.grupo !== "atividade" && c.tipo !== "sim" && !caixa.hidden) {
					doModelo += 1;
					if (c.valor) preenchidos += 1;
				}
			});
			resumo("modelo", doModelo ? `${preenchidos} de ${doModelo} preenchidos` : "");
			$("#ofp-contagem").textContent = estado.atividade.contagem || "";
			resumo("atividade", estado.atividade.titulo || "Sem atividade");
		}

		function desenharApresentacao() {
			$$('input[name="ofp-apresentacao"]').forEach((r) => {
				r.checked = r.value === estado.apresentacao;
			});
			$$("[data-sugerida]").forEach((s) => {
				s.hidden = s.dataset.sugerida !== estado.modelo.apresentacao;
			});
			const opcao = (dados.apresentacoes || []).find((a) => a.valor === estado.apresentacao);
			const sugerida =
				estado.apresentacao === estado.modelo.apresentacao
					? " (sugerida pelo modelo)"
					: "";
			resumo("apresentacao", opcao ? opcao.rotulo + sugerida : "");
		}

		function desenharSignatarios() {
			const lista = $("#ofp-signatarios");
			lista.innerHTML = rascunho.signatarios
				.map(
					(s, i) => `<li class="ofp-signatario" data-indice="${i}">
					<span class="ofp-signatario__nome">${esc(s.nome)}</span>
					<input type="text" class="input" data-cargo maxlength="140" autocomplete="off" value="${esc(
						s.cargo
					)}" placeholder="Cargo" aria-label="Cargo de ${esc(s.nome)}">
					<button type="button" class="btn-sm-icon-ghost" data-remover aria-label="Tirar ${esc(
						s.nome
					)}">${icone("x")}</button>
				</li>`
				)
				.join("");
			$("#ofp-add-signatario-campo").hidden =
				rascunho.signatarios.length >= dados.limite_signatarios;
			resumo(
				"signatarios",
				rascunho.signatarios.length
					? rascunho.signatarios.map((s) => s.nome).join(" e ")
					: "Ninguém ainda"
			);
		}

		function desenharAnexos() {
			const lista = $("#ofp-anexos");
			const pode = !!estado.acoes.anexar || !oficio;
			lista.innerHTML = (estado.anexos || [])
				.map(
					(a) => `<li>${icone("paperclip")}
					<span class="ofp-anexos__nome">${esc(a.nome)}</span>
					<a class="btn-sm-icon-ghost" href="${esc(a.baixar)}" aria-label="Baixar ${esc(a.nome)}">${icone(
						"download"
					)}</a>
					${
						pode
							? `<button type="button" class="btn-sm-icon-ghost" data-remover-anexo="${esc(
									a.name
							  )}" aria-label="Remover ${esc(a.nome)}">${icone("trash-2")}</button>`
							: ""
					}
				</li>`
				)
				.join("");
			const n = (estado.anexos || []).length;
			resumo("anexos", n ? `${n} ${n === 1 ? "anexo" : "anexos"}` : "Nenhum anexo");
			resumo(
				"adicionais",
				rascunho.informacoes_adicionais
					? rascunho.informacoes_adicionais.slice(0, 80)
					: "Nada a acrescentar"
			);
		}

		function desenharPendencias(alvo, lista) {
			const caixa = $(alvo);
			if (!caixa) return;
			caixa.hidden = !lista.length;
			$("ul", caixa).innerHTML = lista.map((p) => `<li>${esc(p)}</li>`).join("");
		}

		function desenharModo() {
			const ligado = emLivre();
			$("#ofp-faixa-livre").hidden = !ligado;
			$("#ofp-dica-livre").hidden = !ligado;
			$("#ofp-folha-barra").dataset.modo = ligado ? "livre" : "orientado";
			if (ligado) resumo("modelo", "Não alteram mais o corpo");
			const enc = livre.encerramento;
			if (
				enc &&
				!enc.quill.hasFocus() &&
				enc.getTexto() !== (estado.partes.encerramento || "")
			)
				enc.setTexto(estado.partes.encerramento || "");
		}

		function desenhar() {
			desenharPartes();
			desenharDestinatario();
			desenharCampos();
			desenharApresentacao();
			desenharSignatarios();
			desenharAnexos();
			desenharPendencias("#ofp-pendencias", estado.pendencias || []);
			$("#ofp-proximo").textContent = estado.proximo_numero || "";
			const vinculo = estado.atividade.titulo
				? ` · vinculado a ${estado.atividade.titulo}`
				: "";
			$("#ofp-subtitulo").textContent = `${estado.modelo.titulo}${vinculo}`;
			desenharModo();
		}

		/* ---------------------------------------------------------- servidor */

		function mudou() {
			versao += 1;
			clearTimeout(espera);
			espera = setTimeout(montar, 350);
		}

		async function montar() {
			clearTimeout(espera);
			const meu = ++pedido;
			folha.setAttribute("aria-busy", "true");
			const r = await chamar("montar", payload());
			if (meu !== pedido) return r;
			folha.removeAttribute("aria-busy");
			if (!r.ok) {
				aviso("error", r.erro);
				return r;
			}
			estado = r;
			desenhar();
			pintarFolha(r);
			return r;
		}

		// A folha vem pronta do servidor (texto já escapado lá) e só das respostas da API:
		// a primeira já está na página, renderizada pelo Jinja. No modo Livre, o que está em
		// volta do quadro do editor é trocado, e o quadro fica onde está.
		function pintarFolha(resposta) {
			if (typeof resposta.folha !== "string") return;
			const moldura = livre.moldura;
			const atual = folha.querySelector(".ofc-folha");
			if (!emLivre() || !moldura || !atual || moldura.parentNode !== atual) {
				folha.innerHTML = resposta.folha;
				if (emLivre() && moldura) encaixarMoldura();
				return;
			}
			const molde = document.createElement("template");
			molde.innerHTML = resposta.folha;
			const nova = molde.content.querySelector(".ofc-folha");
			if (!nova) return;
			const antes = [];
			const depois = [];
			let passou = false;
			Array.from(nova.childNodes).forEach((no) => {
				if (no.nodeType === 1 && no.classList.contains("ofc-corpo")) passou = true;
				else if (no.nodeType === 1 && no.classList.contains("ofc-encerramento")) return;
				else (passou ? depois : antes).push(no);
			});
			Array.from(atual.childNodes).forEach((no) => {
				if (no !== moldura) no.remove();
			});
			moldura.before(...antes);
			moldura.after(...depois);
		}

		/* ---------------------------------------------------------- modo Livre */

		// editor.js vem com defer: depois do DOMContentLoaded ele já está carregado.
		function editorPronto() {
			if (window.gris && window.gris.editor) return Promise.resolve(window.gris.editor);
			return new Promise((ok, falha) => {
				window.addEventListener(
					"DOMContentLoaded",
					() =>
						window.gris && window.gris.editor
							? ok(window.gris.editor)
							: falha(new Error("Editor indisponível")),
					{ once: true }
				);
			});
		}

		// O quadro entra no lugar do corpo e do encerramento que o servidor desenhou.
		function encaixarMoldura() {
			const corpo = folha.querySelector(".ofc-corpo");
			if (!corpo) return;
			corpo.replaceWith(livre.moldura);
			folha.querySelectorAll(".ofc-encerramento").forEach((no) => no.remove());
		}

		async function abrirEditores() {
			if (livre.corpo) return;
			if (livre.abrindo) {
				await livre.abrindo;
				return;
			}
			livre.abrindo = (async () => {
				const editor = await editorPronto();
				const moldura = document.createElement("div");
				moldura.className = "ofp-moldura";
				moldura.id = "ofp-moldura";
				const hostCorpo = document.createElement("div");
				hostCorpo.className = "ofp-editor-corpo";
				const hostEncerramento = document.createElement("div");
				hostEncerramento.className = "ofp-editor-encerramento";
				moldura.append(hostCorpo, hostEncerramento);
				livre.moldura = moldura;
				encaixarMoldura();
				const corpo = await editor.create(hostCorpo, {
					formato: "markdown",
					initialValue: rascunho.corpo || "",
					height: "auto",
					placeholder: "Escreva o texto do ofício…",
					ariaLabel: "Texto do ofício",
					toolbarItems: [
						["bold", "italic"],
						["ul", "ol"],
						["undo", "redo"],
					],
					// Colado de outro lugar, título, link ou cor entram como texto simples.
					formatos: ["bold", "italic", "list", "indent"],
				});
				const encerramento = await editor.create(hostEncerramento, {
					linhaUnica: true,
					placeholder: "Encerramento",
					ariaLabel: "Encerramento do ofício",
				});
				encerramento.setTexto(estado.partes.encerramento || "");
				const barra = hostCorpo.querySelector(".ql-toolbar");
				if (barra) $("#ofp-barra-editor").replaceChildren(barra);
				// O botão do assistente vai para a mesma caixa da barra (prancheta 8).
				const botaoIa = $('[data-ia="abrir"]');
				if (botaoIa) $("#ofp-barra-editor").append(botaoIa);
				corpo.on("change", () => {
					rascunho.corpo = corpo.getMarkdown();
					esquecerDesfazer();
					mudou();
				});
				encerramento.on("change", () => {
					rascunho.encerramento = encerramento.getTexto();
					rascunho.encerramento_personalizado = 1;
					const campo = $("#ofp-encerramento");
					if (campo) campo.value = rascunho.encerramento;
					desenharPartes();
					mudou();
				});
				livre.corpo = corpo;
				livre.encerramento = encerramento;
				if (ia) ia.ligarEditor();
			})();
			try {
				await livre.abrindo;
			} catch (_) {
				fecharEditores();
				aviso("error", "Não foi possível abrir o editor agora. Recarregue a página.");
			} finally {
				livre.abrindo = null;
			}
		}

		function fecharEditores() {
			livre.corpo = null;
			livre.encerramento = null;
			if (livre.moldura) livre.moldura.remove();
			livre.moldura = null;
			const botaoIa = $('#ofp-barra-editor [data-ia="abrir"]');
			if (botaoIa) $("#ofp-barra-editor").after(botaoIa);
			$("#ofp-barra-editor").replaceChildren();
		}

		// Depois de uma ação no texto: editores abertos só no Livre, com o texto do servidor.
		async function acompanharModo(trocouTexto) {
			if (!emLivre()) {
				fecharEditores();
				return;
			}
			if (!livre.corpo) {
				await abrirEditores();
			} else if (trocouTexto) {
				livre.corpo.setMarkdown(rascunho.corpo || "");
				livre.encerramento.setTexto(estado.partes.encerramento || "");
			}
		}

		const CAMPOS_DO_TEXTO = [
			"modelo",
			"modo",
			"corpo",
			"encerramento",
			"encerramento_personalizado",
		];

		// O encerramento aparece em dois lugares: no formulário e na folha (modo Livre).
		function porEncerramento(texto) {
			const campo = $("#ofp-encerramento");
			if (campo) campo.value = texto || "";
			if (livre.encerramento) livre.encerramento.setTexto(texto || "");
		}

		function fotoDoTexto() {
			return Object.fromEntries(CAMPOS_DO_TEXTO.map((k) => [k, rascunho[k]]));
		}

		function esquecerDesfazer() {
			if (!desfazer) return;
			desfazer = null;
			$("#ofp-desfazer").hidden = true;
		}

		function oferecerDesfazer(foto, texto) {
			desfazer = foto;
			$("#ofp-desfazer-texto").textContent = texto;
			$("#ofp-desfazer").hidden = false;
		}

		// O servidor aplica a ação e devolve o rascunho com o texto que ficou.
		async function acaoNoTexto(acao, extra, botao) {
			clearTimeout(espera);
			const meu = ++pedido;
			folha.setAttribute("aria-busy", "true");
			const r = await comBotao(botao, () =>
				chamar("montar", { dados: { ...rascunho, ...(extra || {}), oficio, acao } })
			);
			if (meu === pedido) folha.removeAttribute("aria-busy");
			if (!r.ok) {
				aviso("error", r.erro);
				return r;
			}
			CAMPOS_DO_TEXTO.forEach((k) => {
				rascunho[k] = r.rascunho[k];
			});
			porEncerramento(r.partes.encerramento);
			versao += 1;
			estado = r;
			if (meu === pedido) {
				desenhar();
				pintarFolha(r);
			}
			await acompanharModo(acao !== "editar");
			return r;
		}

		async function editarTexto(botao) {
			const r = await acaoNoTexto("editar", null, botao);
			if (!r.ok) return;
			if ($(".ofp-pagina").dataset.vista === "preencher") verParte("previa");
			if (livre.corpo) livre.corpo.focus();
		}

		// Restaurar e gerar de novo pedem confirmação só quando há edição a perder.
		async function trocarTexto(acao, botao) {
			const r = await montar();
			if (!r || !r.ok) return;
			const executar = async () => {
				const foto = fotoDoTexto();
				const feito = await acaoNoTexto(acao, null, botao);
				if (feito.ok && r.corpo_editado)
					oferecerDesfazer(
						foto,
						acao === "restaurar"
							? "O texto voltou ao sugerido pelo modelo."
							: "O texto voltou a acompanhar o formulário."
					);
			};
			if (!r.corpo_editado) {
				await executar();
				return;
			}
			const dlg = $("#ofp-dlg-texto");
			$("#ofp-dlg-texto-titulo").textContent =
				acao === "restaurar" ? "Restaurar o texto sugerido?" : "Gerar o texto de novo?";
			$("#ofp-confirmar-texto span").textContent =
				acao === "restaurar" ? "Restaurar sugerido" : "Gerar de novo";
			confirmacaoDoTexto = executar;
			dlg.showModal();
		}
		let confirmacaoDoTexto = null;

		async function voltarTexto() {
			if (!desfazer) return;
			const foto = desfazer;
			esquecerDesfazer();
			Object.assign(rascunho, { ...foto, modelo: rascunho.modelo });
			versao += 1;
			await acompanharModo(true);
			await montar();
			porEncerramento(estado.partes.encerramento);
			aviso("success", "Seu texto voltou.");
		}

		// Troca de modelo. Orientado: o texto acompanha. Livre sem edição: o texto do novo
		// modelo, ainda livre. Livre com edição: a pessoa escolhe manter ou gerar.
		let modeloPedido = null;

		async function trocarModelo(chave) {
			const m = dados.modelos[chave];
			const aplicarModelo = () => {
				rascunho.modelo = chave;
				if (m && !apresentacaoManual) rascunho.apresentacao = m.apresentacao;
			};
			if (!emLivre()) {
				aplicarModelo();
				mudou();
				montar();
				return;
			}
			const r = await montar();
			if (!r || !r.ok) {
				$("#ofp-modelo").selectByValue(rascunho.modelo);
				return;
			}
			if (!r.corpo_editado) {
				aplicarModelo();
				await acaoNoTexto("restaurar");
				return;
			}
			modeloPedido = { chave, aplicarModelo };
			$("#ofp-dlg-modelo-titulo").textContent = `Trocar para “${m ? m.titulo : chave}”?`;
			$('input[name="ofp-troca-texto"][value="manter"]').checked = true;
			$("#ofp-dlg-modelo").showModal();
		}

		function irPara(url) {
			salva = versao; // nada a perder: o aviso de saída não aparece
			window.location.href = url;
		}

		async function salvar(botao) {
			const versaoEnviada = versao;
			const r = await comBotao(botao, () => chamar("salvar", payload()));
			if (!r.ok) {
				aviso("error", r.erro);
				return null;
			}
			salva = versaoEnviada;
			const novo = !oficio;
			oficio = r.oficio;
			if (novo) {
				// O endereço passa a ser o do rascunho; recarregar traz as ações de um ofício salvo.
				irPara(r.url);
				return r;
			}
			estado = r;
			desenhar();
			pintarFolha(r);
			aviso("success", "Rascunho salvo.");
			return r;
		}

		/* ---------------------------------------------------------- assistente de IA */

		/* Só existe quando o servidor pôs o painel na página (acesso à IA + assistant
		   configurado). Nunca aplica sozinho: a sugestão aparece ao lado do texto atual e a
		   pessoa decide. A consulta é periódica (sem socket.io no dev) e dá para parar de
		   esperar a qualquer momento; a edição nunca trava. Tudo o que vem da IA entra na
		   página por textContent. */
		function iniciarAssistente() {
			const painel = $("#ofp-ia");
			if (!painel || !dados.assistente || !dados.assistente.acoes) return null;
			const pagina = $(".ofp-pagina");
			const abrir = $('[data-ia="abrir"]');
			const el = {
				alvo: $("#ofp-ia-alvo"),
				inteiro: $('[data-ia="inteiro"]', painel),
				atual: $("#ofp-ia-atual"),
				resultado: $("#ofp-ia-resultado"),
				sobre: $("#ofp-ia-sobre"),
				tempo: $("#ofp-ia-tempo"),
				espera: $("#ofp-ia-espera"),
				sugestao: $("#ofp-ia-sugestao"),
				lista: $("#ofp-ia-lista"),
				nota: $("#ofp-ia-nota-lista"),
				aviso: $("#ofp-ia-aviso"),
				botoes: $("#ofp-ia-botoes"),
				aplicar: $('[data-ia="aplicar"]', painel),
			};
			const acoes = Object.fromEntries(dados.assistente.acoes.map((a) => [a.chave, a]));
			const celular = window.matchMedia("(max-width: 900px)");
			const ESPERA_MAXIMA = 10 * 60 * 1000;
			let selecao = null; // trecho do editor ({indice, tamanho, texto, markdown}) ou null = texto inteiro
			let atual = null; // pedido em andamento ou sugestão pronta
			let consulta = null;
			let relogio = null;
			let confirmarSubstituicao = false;
			let botaoDoTrecho = null;

			const aberto = () => !painel.hidden;
			const planificar = (md) =>
				String(md || "")
					.replace(/^\s*(?:[-*•]|\d+[.)])\s+/gm, "")
					.replace(/[*_`\\]/g, "")
					.replace(/\s+/g, " ")
					.trim();

			/* ------------------------------------------ desenho */

			// Markdown restrito da folha (parágrafos, listas, **negrito**, _itálico_) em nós
			// DOM: nada do que a IA escreveu vira HTML.
			function inline(pai, texto) {
				String(texto)
					.split(/(\*\*[^*]+\*\*|_[^_\s][^_]*_)/)
					.forEach((parte) => {
						if (!parte) return;
						if (/^\*\*[^*]+\*\*$/.test(parte)) {
							const forte = document.createElement("strong");
							inline(forte, parte.slice(2, -2));
							pai.append(forte);
						} else if (/^_[^_\s][^_]*_$/.test(parte)) {
							const enfase = document.createElement("em");
							enfase.textContent = parte.slice(1, -1);
							pai.append(enfase);
						} else {
							pai.append(document.createTextNode(parte));
						}
					});
			}

			function pintarMarkdown(alvo, md) {
				alvo.replaceChildren();
				const item = /^\s*(?:[-*•]|\d+[.)])\s+/;
				String(md || "")
					.split(/\n\s*\n/)
					.forEach((bloco) => {
						let lista = null;
						let paragrafo = [];
						const fecharParagrafo = () => {
							if (!paragrafo.length) return;
							const p = document.createElement("p");
							inline(p, paragrafo.join(" "));
							alvo.append(p);
							paragrafo = [];
						};
						bloco
							.split("\n")
							.filter((l) => l.trim())
							.forEach((linha) => {
								if (item.test(linha)) {
									fecharParagrafo();
									const numerada = /^\s*\d/.test(linha);
									if (!lista || (lista.tagName === "OL") !== numerada) {
										lista = document.createElement(numerada ? "ol" : "ul");
										alvo.append(lista);
									}
									const li = document.createElement("li");
									inline(li, linha.replace(item, ""));
									lista.append(li);
								} else {
									lista = null;
									paragrafo.push(linha.trim());
								}
							});
						fecharParagrafo();
					});
			}

			function desenharAlvo() {
				const temTrecho = !!selecao;
				el.alvo.textContent = temTrecho
					? "Sobre o trecho selecionado"
					: "Sobre o texto inteiro";
				el.inteiro.hidden = !temTrecho;
				el.atual.hidden = !temTrecho;
				el.atual.textContent = temTrecho ? selecao.texto.trim() : "";
			}

			function marcarAcao(acao) {
				$$("[data-ia-acao]", painel).forEach((b) =>
					b.setAttribute("aria-pressed", String(b.dataset.iaAcao === acao))
				);
			}

			function avisoNoPainel(texto) {
				el.aviso.hidden = !texto;
				$("span", el.aviso).textContent = texto || "";
			}

			function pararConsulta() {
				clearTimeout(consulta);
				clearInterval(relogio);
				consulta = null;
				relogio = null;
			}

			function limparResultado() {
				el.resultado.hidden = true;
				el.espera.hidden = true;
				el.sugestao.hidden = true;
				el.sugestao.replaceChildren();
				el.lista.hidden = true;
				el.lista.replaceChildren();
				el.nota.hidden = true;
				el.botoes.hidden = true;
				el.tempo.textContent = "";
				avisoNoPainel("");
				confirmarSubstituicao = false;
				$("span", el.aplicar).textContent = "Aplicar";
				marcarAcao(null);
				if (abrir) abrir.classList.remove("ofp-ia-abrir--pronta");
			}

			function mostrarEspera(acao) {
				limparResultado();
				marcarAcao(acao);
				el.resultado.hidden = false;
				el.espera.hidden = false;
				el.sobre.textContent = `Sugestão · ${acoes[acao].rotulo}`;
				el.tempo.textContent = "0 s";
			}

			function mostrarErro(texto) {
				pararConsulta();
				el.espera.hidden = true;
				el.resultado.hidden = false;
				avisoNoPainel(texto);
				el.botoes.hidden = false;
				el.aplicar.hidden = true;
			}

			function botaoIrPara(chave) {
				const rotulos = {
					destinatario: ["#ofp-d-nome", "Destinatário"],
					assunto: ["#ofp-assunto", "Assunto"],
					informacoes_adicionais: ["#ofp-adicionais", "Informações adicionais"],
				};
				let rotulo = rotulos[chave] && rotulos[chave][1];
				if (!rotulo) {
					const caixa = form.querySelector(`[data-campo="${CSS.escape(chave)}"]`);
					if (!caixa || caixa.hidden) return null;
					rotulo = ($(".label", caixa) || {}).textContent || "";
				}
				if (!rotulo) return null;
				const botao = document.createElement("button");
				botao.type = "button";
				botao.className = "ofp-link";
				botao.dataset.iaCampo = chave;
				botao.textContent = `Ir para ${rotulo.trim()}`;
				return botao;
			}

			// No celular a sugestão fica abaixo das ações: a tela desce até ela quando chega.
			function mostrarResultadoNaTela() {
				if (!aberto()) return;
				requestAnimationFrame(() =>
					el.resultado.scrollIntoView({ block: celular.matches ? "start" : "nearest" })
				);
			}

			function mostrarSugestao(r) {
				el.espera.hidden = true;
				el.resultado.hidden = false;
				avisoNoPainel(r.aviso || "");
				el.aplicar.hidden = r.tipo === "lista";
				el.botoes.hidden = false;
				if (r.tipo === "lista") {
					const itens = Array.isArray(r.resultado) ? r.resultado : [];
					el.sobre.textContent = "O que pode estar faltando";
					el.tempo.textContent = itens.length
						? `${itens.length} ${itens.length === 1 ? "ponto" : "pontos"}`
						: "";
					itens.forEach((x) => {
						const li = document.createElement("li");
						li.insertAdjacentHTML("afterbegin", icone("circle-alert"));
						const textos = document.createElement("div");
						const titulo = document.createElement("b");
						titulo.textContent = x.titulo || "";
						textos.append(titulo);
						if (x.detalhe) {
							const detalhe = document.createElement("span");
							detalhe.textContent = x.detalhe;
							textos.append(detalhe);
						}
						const ir = x.campo ? botaoIrPara(x.campo) : null;
						if (ir) textos.append(ir);
						li.append(textos);
						el.lista.append(li);
					});
					if (!itens.length) {
						const li = document.createElement("li");
						li.insertAdjacentHTML("afterbegin", icone("circle-check"));
						const texto = document.createElement("span");
						texto.textContent = "O assistente não achou nada importante faltando.";
						li.append(texto);
						el.lista.append(li);
					}
					el.lista.hidden = false;
					el.nota.hidden = false;
					mostrarResultadoNaTela();
					return;
				}
				mostrarResultadoNaTela();
				el.tempo.textContent = `pronta em ${r.duracao || 1} s`;
				el.sugestao.classList.toggle("ofp-ia__sugestao--assunto", r.tipo === "assunto");
				if (r.tipo === "assunto") el.sugestao.textContent = r.resultado;
				else pintarMarkdown(el.sugestao, r.resultado);
				el.sugestao.hidden = false;
			}

			/* ------------------------------------------ painel */

			function abrirPainel(trecho) {
				selecao = trecho && trecho.tamanho ? trecho : null;
				pagina.dataset.assistente = "aberto";
				painel.hidden = false;
				if (abrir) {
					abrir.setAttribute("aria-expanded", "true");
					abrir.classList.remove("ofp-ia-abrir--pronta");
				}
				if (celular.matches) verParte("preencher");
				desenharAlvo();
				painel.scrollIntoView({ block: "nearest" });
				($("[data-ia-acao]", painel) || painel).focus({ preventScroll: true });
			}

			// Fechar só esconde: o pedido segue e a sugestão espera a volta.
			function fecharPainel() {
				delete pagina.dataset.assistente;
				painel.hidden = true;
				if (abrir) abrir.setAttribute("aria-expanded", "false");
			}

			/* ------------------------------------------ trecho no editor */

			// O intervalo onde o trecho está agora (pode ter andado com edições antes dele);
			// null se ele já não está lá como era.
			function localizarTrecho(alvo) {
				if (!alvo || !livre.corpo) return null;
				const quill = livre.corpo.quill;
				if (quill.getText(alvo.indice, alvo.tamanho) === alvo.texto) {
					return { indice: alvo.indice, tamanho: alvo.tamanho };
				}
				const tudo = quill.getText();
				const i = tudo.indexOf(alvo.texto);
				if (i >= 0 && tudo.indexOf(alvo.texto, i + 1) < 0) {
					return { indice: i, tamanho: alvo.tamanho };
				}
				return null;
			}

			function posicionarBotao(intervalo) {
				const quill = livre.corpo && livre.corpo.quill;
				const moldura = livre.moldura;
				if (!quill || !moldura || !botaoDoTrecho) return;
				const limites = quill.getBounds(intervalo.index, intervalo.length);
				if (!limites) return;
				const base = quill.container.getBoundingClientRect();
				const quadro = moldura.getBoundingClientRect();
				botaoDoTrecho.hidden = false;
				const alto = botaoDoTrecho.offsetHeight;
				const largo = botaoDoTrecho.offsetWidth;
				let topo = base.top - quadro.top + limites.top - alto - 6;
				if (topo < 0) topo = base.top - quadro.top + limites.bottom + 6;
				const esquerda = Math.min(
					Math.max(0, base.left - quadro.left + limites.left),
					Math.max(0, quadro.width - largo)
				);
				botaoDoTrecho.style.top = `${topo}px`;
				botaoDoTrecho.style.left = `${esquerda}px`;
			}

			// Chamado a cada vez que o editor da folha abre (o quadro é recriado).
			function ligarEditor() {
				const corpo = livre.corpo;
				if (!corpo || !livre.moldura) return;
				botaoDoTrecho = document.createElement("button");
				botaoDoTrecho.type = "button";
				botaoDoTrecho.className = "ofp-ia-trecho";
				botaoDoTrecho.hidden = true;
				botaoDoTrecho.setAttribute(
					"aria-label",
					"Pedir ao assistente sobre o trecho selecionado"
				);
				botaoDoTrecho.innerHTML = `${icone("sparkles")}<span>Assistente</span>`;
				// Sem tirar o foco do editor: a seleção continua lá.
				botaoDoTrecho.addEventListener("mousedown", (ev) => ev.preventDefault());
				botaoDoTrecho.addEventListener("click", () => {
					botaoDoTrecho.hidden = true;
					abrirPainel(corpo.selecao());
				});
				livre.moldura.append(botaoDoTrecho);
				const botao = botaoDoTrecho;
				corpo.quill.on("selection-change", (intervalo) => {
					if (botao !== botaoDoTrecho) return;
					if (intervalo && intervalo.length) posicionarBotao(intervalo);
					else if (intervalo) botao.hidden = true;
					else
						setTimeout(() => {
							if (document.activeElement !== botao) botao.hidden = true;
						}, 150);
				});
			}

			/* ------------------------------------------ pedido e espera */

			async function pedir(acao, botao) {
				const definicao = acoes[acao];
				if (!definicao) return;
				let trecho = "";
				if (selecao && definicao.tipo === "texto") {
					const onde = localizarTrecho(selecao);
					if (!onde) {
						selecao = null;
						desenharAlvo();
						aviso(
							"info",
							"O trecho selecionado mudou. Selecione de novo ou peça sobre o texto inteiro."
						);
						return;
					}
					selecao = { ...selecao, ...onde };
					trecho = selecao.markdown;
				}
				pararConsulta();
				atual = null;
				mostrarEspera(acao);
				const r = await comBotao(botao, () =>
					chamar("assistir", { acao, trecho, dados: { ...rascunho, oficio } })
				);
				if (!r.ok) {
					mostrarErro(r.erro);
					return;
				}
				atual = {
					nome: r.nome,
					acao,
					tipo: r.tipo,
					alvo: trecho ? { ...selecao } : null,
					textoBase: r.texto_base || "",
					inicio: Date.now(),
					resposta: null,
				};
				acompanhar(atual);
			}

			function acompanhar(pedido) {
				const tique = () => {
					el.tempo.textContent = `${Math.round((Date.now() - pedido.inicio) / 1000)} s`;
				};
				relogio = setInterval(tique, 1000);
				const passo = async () => {
					if (atual !== pedido) return;
					const r = await chamar("status_da_sugestao", { nome: pedido.nome });
					if (atual !== pedido) return;
					if (!r.ok) {
						mostrarErro(r.erro);
						return;
					}
					if (r.situacao === "Gerando") {
						if (Date.now() - pedido.inicio > ESPERA_MAXIMA) {
							mostrarErro(
								"O assistente demorou demais. Tente de novo daqui a pouco."
							);
							return;
						}
						consulta = setTimeout(
							passo,
							Date.now() - pedido.inicio < 20000 ? 2000 : 4000
						);
						return;
					}
					pararConsulta();
					if (r.situacao !== "Pronta") {
						mostrarErro(r.erro || "Não foi possível gerar a sugestão agora.");
						return;
					}
					pedido.resposta = r;
					mostrarSugestao(r);
					if (!aberto()) {
						if (abrir) abrir.classList.add("ofp-ia-abrir--pronta");
						aviso(
							"info",
							"A sugestão do assistente está pronta: abra o Assistente para ver."
						);
					}
				};
				consulta = setTimeout(passo, 1500);
			}

			function pararDeEsperar() {
				pararConsulta();
				atual = null;
				limparResultado();
				aviso("info", "O assistente parou de esperar. O seu texto não mudou.");
			}

			/* ------------------------------------------ aplicar */

			function aplicado(texto) {
				aviso("success", texto);
				atual = null;
				limparResultado();
				if (celular.matches) verParte("previa");
			}

			function aplicarAssunto(linha) {
				const campo = $("#ofp-assunto");
				if (campo) campo.value = linha;
				rascunho.assunto = linha;
				rascunho.assunto_personalizado = 1;
				desenharPartes();
				mudou();
				aplicado("Assunto aplicado.");
			}

			function aplicarNoTrecho(pedido, md) {
				const onde = localizarTrecho(pedido.alvo);
				if (!onde) {
					avisoNoPainel(
						"O trecho mudou depois do pedido, e a sugestão não entra por cima de um texto diferente. Selecione de novo e peça outra sugestão."
					);
					el.aplicar.hidden = true;
					return;
				}
				// Entra como edição da pessoa: o "change" do editor atualiza o rascunho e o
				// Ctrl+Z desfaz.
				const novo = livre.corpo.substituirSelecao(md, onde);
				if (novo) {
					selecao = {
						...novo,
						texto: livre.corpo.quill.getText(novo.indice, novo.tamanho),
						markdown: md,
					};
					desenharAlvo();
				}
				aplicado("Sugestão aplicada no trecho. Ctrl+Z desfaz.");
			}

			async function aplicarNoTexto(pedido, md) {
				const r = await montar();
				if (!r || !r.ok) return;
				if (
					planificar(estado.corpo) !== planificar(pedido.textoBase) &&
					!confirmarSubstituicao
				) {
					confirmarSubstituicao = true;
					avisoNoPainel(
						"O texto mudou depois do pedido. Aplicar troca o texto inteiro pela sugestão, inclusive o que você mudou."
					);
					$("span", el.aplicar).textContent = "Substituir mesmo assim";
					return;
				}
				const foto = fotoDoTexto();
				if (!emLivre()) {
					// Orientado: passa para Livre com o texto do modelo e só então substitui.
					const feito = await acaoNoTexto("editar");
					if (!feito.ok) return;
				}
				await abrirEditores();
				if (!livre.corpo) return;
				const quill = livre.corpo.quill;
				livre.corpo.substituirSelecao(md, { indice: 0, tamanho: quill.getLength() - 1 });
				rascunho.corpo = livre.corpo.getMarkdown();
				selecao = null;
				desenharAlvo();
				oferecerDesfazer(foto, "A sugestão do assistente entrou no lugar do texto.");
				aplicado("Sugestão aplicada no texto inteiro.");
			}

			async function aplicar() {
				const pedido = atual;
				if (!pedido || !pedido.resposta) return;
				const resultado = pedido.resposta.resultado;
				if (pedido.tipo === "assunto") aplicarAssunto(resultado);
				else if (pedido.tipo !== "texto") return;
				else if (pedido.alvo) aplicarNoTrecho(pedido, resultado);
				else await comBotao(el.aplicar, () => aplicarNoTexto(pedido, resultado));
			}

			function irParaCampo(chave) {
				const fixos = {
					destinatario: "#ofp-d-nome",
					assunto: "#ofp-assunto",
					informacoes_adicionais: "#ofp-adicionais",
				};
				const caixa = fixos[chave]
					? null
					: form.querySelector(`[data-campo="${CSS.escape(chave)}"]`);
				const campo = fixos[chave]
					? $(fixos[chave])
					: caixa && $("input:not([type=hidden]), textarea, button", caixa);
				if (!campo) return;
				fecharPainel();
				const bloco = campo.closest("details");
				if (bloco) bloco.open = true;
				campo.scrollIntoView({ block: "center" });
				campo.focus({ preventScroll: true });
			}

			/* ------------------------------------------ eventos */

			document.addEventListener("click", async (ev) => {
				const acao = ev.target.closest("[data-ia-acao]");
				if (acao && painel.contains(acao)) {
					await pedir(acao.dataset.iaAcao, acao);
					return;
				}
				const campo = ev.target.closest("[data-ia-campo]");
				if (campo && painel.contains(campo)) {
					irParaCampo(campo.dataset.iaCampo);
					return;
				}
				const botao = ev.target.closest("[data-ia]");
				if (!botao) return;
				const qual = botao.dataset.ia;
				if (qual === "abrir") {
					if (aberto()) fecharPainel();
					else abrirPainel(livre.corpo ? livre.corpo.selecao() : null);
				} else if (qual === "fechar") {
					fecharPainel();
					if (abrir) abrir.focus();
				} else if (qual === "inteiro") {
					selecao = null;
					desenharAlvo();
				} else if (qual === "parar") {
					pararDeEsperar();
				} else if (qual === "descartar") {
					pararConsulta();
					atual = null;
					limparResultado();
					($("[data-ia-acao]", painel) || painel).focus();
				} else if (qual === "de-novo") {
					const anterior = atual
						? atual.acao
						: $('[data-ia-acao][aria-pressed="true"]', painel)?.dataset.iaAcao;
					if (anterior) await pedir(anterior, botao);
				} else if (qual === "aplicar") {
					await aplicar();
				}
			});

			painel.addEventListener("keydown", (ev) => {
				if (ev.key === "Escape") {
					fecharPainel();
					if (abrir) abrir.focus();
				}
			});

			return { ligarEditor };
		}

		/* ---------------------------------------------------------- eventos */

		form.addEventListener("input", (ev) => {
			const alvo = ev.target;
			if (alvo.dataset.parte === "encerramento" && livre.encerramento)
				livre.encerramento.setTexto(alvo.value);
			if (alvo.dataset.dest) {
				rascunho.destinatario[alvo.dataset.dest] = alvo.value;
				mudou();
			} else if (alvo.dataset.parte) {
				rascunho[alvo.dataset.parte] = alvo.value;
				rascunho[`${alvo.dataset.parte}_personalizado`] = 1;
				desenharPartes();
				mudou();
			} else if (alvo.dataset.raiz) {
				rascunho[alvo.dataset.raiz] = alvo.value;
				mudou();
			} else if (alvo.hasAttribute("data-cargo")) {
				const i = Number(alvo.closest("[data-indice]").dataset.indice);
				rascunho.signatarios[i].cargo = alvo.value;
				mudou();
			} else {
				const caixa = alvo.closest("[data-campo]");
				if (caixa && ["linha", "texto", "numero"].includes(caixa.dataset.tipo)) {
					rascunho.campos[caixa.dataset.campo] = valorNaTela(caixa);
					mudou();
				}
			}
		});

		form.addEventListener("change", (ev) => {
			const alvo = ev.target;
			if (alvo.id === "ofp-modelo") {
				const chave = ev.detail && ev.detail.value;
				if (!chave || chave === rascunho.modelo) return;
				trocarModelo(chave);
				return;
			}
			if (alvo.id === "ofp-tratamento") {
				rascunho.destinatario.tratamento = (ev.detail && ev.detail.value) || "";
				mudou();
				return;
			}
			if (alvo.id === "ofp-atividade") {
				const nome = (ev.detail && ev.detail.value) || "";
				if (nome === rascunho.atividade) return;
				rascunho.atividade = nome;
				mudou();
				montar();
				return;
			}
			if (alvo.id === "ofp-add-signatario") {
				const associado = ev.detail && ev.detail.value;
				if (!associado) return;
				alvo.value = "";
				if (rascunho.signatarios.some((s) => s.associado === associado)) {
					aviso("info", "Essa pessoa já assina o ofício.");
					return;
				}
				const s = (dados.signatarios || []).find((x) => x.associado === associado);
				if (!s) return;
				rascunho.signatarios.push({
					associado: s.associado,
					nome: s.nome,
					cargo: s.cargo || "",
				});
				desenharSignatarios();
				mudou();
				return;
			}
			if (alvo.name === "ofp-apresentacao") {
				rascunho.apresentacao = alvo.value;
				apresentacaoManual = true;
				mudou();
				return;
			}
			if (alvo.id === "ofp-arquivo") {
				const arquivo = alvo.files && alvo.files[0];
				alvo.value = "";
				if (arquivo) anexar(arquivo);
				return;
			}
			const caixa = alvo.closest("[data-campo]");
			if (caixa && ["sim", "data", "hora"].includes(caixa.dataset.tipo)) {
				rascunho.campos[caixa.dataset.campo] = valorNaTela(caixa);
				mudou();
				if (caixa.dataset.tipo === "sim") montar();
			}
		});

		form.addEventListener("click", async (ev) => {
			const restaurar = ev.target.closest("[data-restaurar]");
			if (restaurar) {
				const parte = restaurar.dataset.restaurar;
				rascunho[`${parte}_personalizado`] = 0;
				rascunho[parte] = "";
				desenharPartes();
				mudou();
				await montar();
				if (parte === "encerramento") porEncerramento(estado.partes.encerramento);
				return;
			}
			const restaurarCampo = ev.target.closest("[data-restaurar-campo]");
			if (restaurarCampo) {
				const chave = restaurarCampo.dataset.restaurarCampo;
				delete rascunho.campos[chave];
				const caixa = $(
					`[data-campo="${chave}"] input, [data-campo="${chave}"] textarea`,
					form
				);
				if (caixa) caixa.blur();
				mudou();
				await montar();
				return;
			}
			const remover = ev.target.closest("[data-remover]");
			if (remover) {
				const i = Number(remover.closest("[data-indice]").dataset.indice);
				rascunho.signatarios.splice(i, 1);
				desenharSignatarios();
				mudou();
				return;
			}
			const removerAnexo = ev.target.closest("[data-remover-anexo]");
			if (removerAnexo) {
				const r = await comBotao(removerAnexo, () =>
					chamar("remover_anexo", { oficio, arquivo: removerAnexo.dataset.removerAnexo })
				);
				if (!r.ok) {
					aviso("error", r.erro);
					return;
				}
				estado.anexos = r.anexos;
				await montar(); // a folha lista os anexos
			}
		});

		async function anexar(arquivo) {
			if (arquivo.size > dados.limite_anexo) {
				aviso("error", "O anexo precisa ter até 10 MB.");
				return;
			}
			const rotulo = $(".ofp-anexar");
			rotulo.setAttribute("aria-busy", "true");
			try {
				// Anexo pertence a um ofício gravado: o rascunho novo é salvo antes.
				if (!oficio || versao !== salva) {
					const versaoEnviada = versao;
					const r = await chamar("salvar", payload());
					if (!r.ok) {
						aviso("error", r.erro);
						return;
					}
					salva = versaoEnviada;
					const novo = !oficio;
					oficio = r.oficio;
					if (novo) history.replaceState(null, "", r.url);
				}
				const r = await chamar("anexar", { oficio }, arquivo);
				if (!r.ok) {
					aviso("error", r.erro);
					return;
				}
				estado.anexos = r.anexos;
				estado.acoes = r.acoes;
				await montar();
				aviso("success", `${arquivo.name} anexado.`);
			} finally {
				rotulo.removeAttribute("aria-busy");
			}
		}

		/* ---------------------------------------------------------- ações do ciclo */

		async function abrirEmissao() {
			const r = await montar();
			if (!r || !r.ok) return;
			$("#ofp-emitir-numero").textContent = estado.proximo_numero || "";
			$("#ofp-emitir-assunto").textContent = estado.partes.assunto || "—";
			$("#ofp-emitir-signatarios").textContent =
				rascunho.signatarios
					.map((s) => (s.cargo ? `${s.nome} (${s.cargo})` : s.nome))
					.join(", ") || "—";
			desenharPendencias("#ofp-emitir-pendencias", estado.pendencias || []);
			$("#ofp-confirmar-emitir").disabled = (estado.pendencias || []).length > 0;
			$("#ofp-dlg-emitir").showModal();
		}

		$("#ofp-confirmar-emitir").addEventListener("click", async (ev) => {
			const botao = ev.currentTarget;
			const r = await comBotao(botao, () => chamar("emitir", payload()));
			if (!r.ok) {
				aviso("error", r.erro);
				return;
			}
			irPara(r.url);
		});

		const confirmarExclusao = $("#ofp-confirmar-excluir");
		confirmarExclusao.addEventListener("click", async () => {
			const r = await comBotao(confirmarExclusao, () => chamar("excluir", { oficio }));
			if (!r.ok) {
				aviso("error", r.erro);
				return;
			}
			irPara(r.url);
		});

		$("#ofp-confirmar-texto").addEventListener("click", async (ev) => {
			$("#ofp-dlg-texto").close();
			const executar = confirmacaoDoTexto;
			confirmacaoDoTexto = null;
			if (executar) await executar(ev.currentTarget);
		});

		$("#ofp-confirmar-modelo").addEventListener("click", async () => {
			const pedidoDeModelo = modeloPedido;
			modeloPedido = null;
			$("#ofp-dlg-modelo").close();
			if (!pedidoDeModelo) return;
			const gerar = $('input[name="ofp-troca-texto"]:checked').value === "gerar";
			pedidoDeModelo.aplicarModelo();
			if (!gerar) {
				mudou();
				await montar();
				return;
			}
			const foto = { ...fotoDoTexto(), modelo: rascunho.modelo };
			const r = await acaoNoTexto("gerar_de_novo");
			if (r.ok) oferecerDesfazer(foto, "O texto do novo modelo entrou no lugar do seu.");
		});

		// Fechar a escolha do modelo sem confirmar devolve o select ao modelo de antes.
		$("#ofp-dlg-modelo").addEventListener("close", () => {
			if (!modeloPedido) return;
			modeloPedido = null;
			$("#ofp-modelo").selectByValue(rascunho.modelo);
		});

		function verParte(parte) {
			$(".ofp-pagina").dataset.vista = parte;
			$$("[data-ver]").forEach((b) =>
				b.setAttribute("aria-pressed", String(b.dataset.ver === parte))
			);
		}

		document.addEventListener("click", async (ev) => {
			const doTexto = ev.target.closest("[data-texto]");
			if (doTexto) {
				const acao = doTexto.dataset.texto;
				if (acao === "editar") await editarTexto(doTexto);
				else if (acao === "desfazer") await voltarTexto();
				else await trocarTexto(acao, doTexto);
				return;
			}
			const botao = ev.target.closest("[data-acao]");
			if (botao) {
				const acao = botao.dataset.acao;
				if (acao === "salvar") {
					await salvar(botao);
				} else if (acao === "emitir") {
					await abrirEmissao();
				} else if (acao === "excluir") {
					$("#ofp-dlg-excluir").showModal();
				} else if (acao === "pedir_revisao") {
					const r = await comBotao(botao, () => chamar("pedir_revisao", payload()));
					if (!r.ok) aviso("error", r.erro);
					else irPara(r.url);
				} else if (acao === "voltar_ao_rascunho") {
					const r = await comBotao(botao, () =>
						chamar("voltar_ao_rascunho", { oficio })
					);
					if (!r.ok) aviso("error", r.erro);
					else irPara(r.url);
				}
				return;
			}
			const ver = ev.target.closest("[data-ver]");
			if (ver) verParte(ver.dataset.ver);
		});

		window.addEventListener("beforeunload", (ev) => {
			if (versao !== salva) {
				ev.preventDefault();
				ev.returnValue = "";
			}
		});

		ia = iniciarAssistente();
		desenhar();
		if (emLivre()) abrirEditores();
	}

	/* ================================================================ início */

	iniciarEscolha();
	const fonte = document.getElementById("ofp-dados");
	if (!fonte) return;
	const dados = JSON.parse(fonte.textContent);
	if (document.getElementById("ofp-form")) iniciarElaboracao(dados);
	else iniciarEmitido(dados);
})();
