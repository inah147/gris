/* Ofício: escolha do modelo, elaboração e ofício emitido.

   O servidor é a fonte de tudo. Aqui fica só o rascunho da tela (o que a pessoa escolheu
   e digitou); a cada mudança `montar` devolve os campos do modelo (valor, sugestão da
   atividade e se foi alterado), as partes sugeridas, as pendências e a folha já pronta. */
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
		// a primeira já está na página, renderizada pelo Jinja.
		function pintarFolha(resposta) {
			if (typeof resposta.folha === "string") folha.innerHTML = resposta.folha;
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

		/* ---------------------------------------------------------- eventos */

		form.addEventListener("input", (ev) => {
			const alvo = ev.target;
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
				rascunho.modelo = chave;
				const m = dados.modelos[chave];
				if (m && !apresentacaoManual) rascunho.apresentacao = m.apresentacao;
				mudou();
				montar();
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
				montar();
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

		document.addEventListener("click", async (ev) => {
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
			if (ver) {
				$(".ofp-pagina").dataset.vista = ver.dataset.ver;
				$$("[data-ver]").forEach((b) => b.setAttribute("aria-pressed", String(b === ver)));
			}
		});

		window.addEventListener("beforeunload", (ev) => {
			if (versao !== salva) {
				ev.preventDefault();
				ev.returnValue = "";
			}
		});

		desenhar();
	}

	/* ================================================================ início */

	iniciarEscolha();
	const fonte = document.getElementById("ofp-dados");
	if (!fonte) return;
	const dados = JSON.parse(fonte.textContent);
	if (document.getElementById("ofp-form")) iniciarElaboracao(dados);
	else iniciarEmitido(dados);
})();
