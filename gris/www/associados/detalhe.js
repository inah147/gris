// Ficha do associado — /associados/detalhe e /meu_painel/minha_ficha.
//
// A ficha é de leitura. E-mail, id@escoteiros e telefone têm botão de copiar (e o
// telefone, de abrir o WhatsApp). Só os anos de afastamento e a guarda se editam, cada
// um no seu bloco, pelo lápis; salvar reescreve o texto de leitura sem recarregar.
(function () {
	const AVISO_APOS_RECARGA = "gris:ficha-aviso";

	function toast(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 4000 } },
			})
		);
	}

	/** Texto puro da mensagem do servidor (que pode vir em HTML). */
	function textoSimples(html) {
		const doc = new DOMParser().parseFromString(String(html == null ? "" : html), "text/html");
		return (doc.body.textContent || "").trim();
	}

	// `frappe.call` no portal não chama `error` (ver frappe-call-do-portal): sem o
	// fetch, a mensagem do `frappe.throw` se perderia.
	async function chamar(metodo, argumentos) {
		const resposta = await fetch(`/api/method/${metodo}`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Accept: "application/json",
				"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
			},
			credentials: "same-origin",
			body: JSON.stringify(argumentos || {}),
		});
		const corpo = await resposta.json().catch(() => ({}));
		if (!resposta.ok) {
			let mensagem = "Não foi possível concluir. Tente de novo.";
			try {
				const lista = JSON.parse(corpo._server_messages || "[]");
				if (lista.length) mensagem = textoSimples(JSON.parse(lista[0]).message);
			} catch (e) {
				/* fica a mensagem genérica */
			}
			throw new Error(mensagem);
		}
		return corpo.message;
	}

	function recarregarComAviso(mensagem) {
		try {
			sessionStorage.setItem(AVISO_APOS_RECARGA, mensagem);
		} catch (e) {
			/* sem sessionStorage o aviso só não aparece */
		}
		window.location.reload();
	}

	document.addEventListener("DOMContentLoaded", function () {
		try {
			const aviso = sessionStorage.getItem(AVISO_APOS_RECARGA);
			if (aviso) {
				sessionStorage.removeItem(AVISO_APOS_RECARGA);
				toast("success", aviso);
			}
		} catch (e) {
			/* nada a mostrar */
		}

		// Botões "Cancelar" dos dialogs da página.
		document.addEventListener("click", function (evento) {
			const botao = evento.target.closest("[data-dialog-close]");
			if (botao) botao.closest("dialog")?.close();
		});

		const ficha = document.getElementById("ficha");
		if (!ficha) return;
		const associado = ficha.dataset.name || "";

		// ====================================================== copiar
		// `navigator.clipboard` só existe em contexto seguro (https/localhost); fora dele
		// o atalho antigo do textarea ainda funciona.
		async function copiarTexto(texto) {
			if (navigator.clipboard && window.isSecureContext) {
				await navigator.clipboard.writeText(texto);
				return;
			}
			const area = document.createElement("textarea");
			area.value = texto;
			area.setAttribute("readonly", "");
			area.style.position = "fixed";
			area.style.opacity = "0";
			document.body.appendChild(area);
			area.select();
			const ok = document.execCommand("copy");
			area.remove();
			if (!ok) throw new Error("copy");
		}

		ficha.addEventListener("click", async function (evento) {
			const botao = evento.target.closest("[data-copiar]");
			if (!botao) return;
			try {
				await copiarTexto(botao.dataset.copiar);
				botao.setAttribute("data-copiado", "");
				botao.dataset.tooltip = "Copiado";
				clearTimeout(botao._timer);
				botao._timer = setTimeout(() => {
					botao.removeAttribute("data-copiado");
					botao.dataset.tooltip = "Copiar";
				}, 1600);
			} catch (e) {
				toast("error", "Não foi possível copiar.");
			}
		});

		// ====================================================== edição em bloco
		// Só os anos de afastamento e a guarda se editam. Cada um é um `[data-edicao]`
		// com lápis (`[data-editar]`), salvar e cancelar; as linhas editáveis de dentro
		// guardam o valor salvo em `data-original`.
		function controleDe(linha) {
			return linha.querySelector("[data-controle]");
		}

		function linhasDe(bloco) {
			return bloco.matches(".ficha-campo--editavel")
				? [bloco]
				: Array.from(bloco.querySelectorAll(".ficha-campo--editavel"));
		}

		function valorAtual(linha) {
			const controle = controleDe(linha);
			if (!controle) return linha.dataset.original || "";
			switch (linha.dataset.tipo) {
				case "check":
					return controle.querySelector('input[type="checkbox"]').checked ? "1" : "0";
				case "select":
					return controle.querySelector('.select input[type="hidden"]')?.value || "";
				default:
					return (controle.querySelector("input")?.value || "").trim();
			}
		}

		function editando(bloco) {
			return bloco.hasAttribute("data-editando");
		}

		function valorDoCampo(nome) {
			const linha = ficha.querySelector(`.ficha-campo[data-campo="${nome}"]`);
			if (!linha) return "";
			const bloco = linha.closest("[data-edicao]");
			return bloco && editando(bloco) ? valorAtual(linha) : linha.dataset.original || "";
		}

		// Os dois "é guardião legal" só fazem sentido com pais divorciados e guarda
		// unilateral — a regra é a mesma de `montar_ficha`.
		function atualizarGuardioes() {
			const mostrar =
				valorDoCampo("pais_divorciados") === "Sim" &&
				valorDoCampo("tipo_guarda").toLowerCase() === "unilateral";
			ficha.querySelectorAll("[data-guardiao]").forEach((linha) => {
				linha.hidden = !mostrar;
			});
		}

		function restaurar(linha) {
			const controle = controleDe(linha);
			const original = linha.dataset.original || "";
			if (!controle) return;
			if (linha.dataset.tipo === "check") {
				controle.querySelector('input[type="checkbox"]').checked = original === "1";
			} else if (linha.dataset.tipo === "select") {
				const select = controle.querySelector(".select");
				if (select && "value" in select) select.value = original;
			} else {
				const input = controle.querySelector("input");
				if (input) {
					input.value = original || "0";
					input.removeAttribute("aria-invalid");
				}
			}
		}

		/** Texto de leitura do valor salvo. Tudo por textContent. */
		function pintarLeitura(linha, valor) {
			const alvo = linha.querySelector("[data-valor]");
			if (!alvo) return;
			alvo.replaceChildren();
			const tipo = linha.dataset.tipo;
			if (tipo === "check") {
				alvo.textContent = valor === "1" ? "Sim" : "Não";
			} else if (linha.dataset.campo === "anos_afastamento") {
				const anos = parseInt(valor, 10) || 0;
				alvo.textContent = anos <= 0 ? "Nenhum" : anos === 1 ? "1 ano" : `${anos} anos`;
			} else if (!valor || valor === "-") {
				const vazio = document.createElement("span");
				vazio.className = "ficha-campo__vazio";
				vazio.textContent = "Não informado";
				alvo.appendChild(vazio);
			} else {
				alvo.textContent = valor;
			}
		}

		function abrir(bloco) {
			// Um bloco por vez: abrir outro descarta o que estava aberto.
			ficha.querySelectorAll("[data-edicao][data-editando]").forEach(fechar);
			bloco.setAttribute("data-editando", "");
			atualizarGuardioes();
			const alvo = linhasDe(bloco)
				.map(controleDe)
				.find(Boolean)
				?.querySelector("input:not([type=hidden]), button");
			alvo?.focus();
			if (alvo?.select) alvo.select();
		}

		function fechar(bloco, { focar = false } = {}) {
			linhasDe(bloco).forEach(restaurar);
			bloco.removeAttribute("data-editando");
			atualizarGuardioes();
			if (focar) bloco.querySelector("[data-editar]")?.focus();
		}

		function valorParaEnvio(linha, valor) {
			if (linha.dataset.tipo === "check") return valor === "1" ? 1 : 0;
			if (linha.dataset.tipo === "int") return valor === "" ? 0 : parseInt(valor, 10);
			return valor;
		}

		async function salvar(bloco) {
			const linhas = linhasDe(bloco);
			const invalido = linhas
				.map((linha) => controleDe(linha)?.querySelector("input.input"))
				.find((input) => input && !input.checkValidity());
			if (invalido) {
				invalido.setAttribute("aria-invalid", "true");
				invalido.reportValidity();
				return;
			}

			const mudou = linhas.filter(
				(linha) => valorAtual(linha) !== (linha.dataset.original || "")
			);
			if (!mudou.length) {
				fechar(bloco, { focar: true });
				return;
			}
			const alteracoes = {};
			mudou.forEach((linha) => {
				alteracoes[linha.dataset.campo] = valorParaEnvio(linha, valorAtual(linha));
			});

			const botoes = bloco.querySelectorAll("[data-salvar], [data-cancelar]");
			botoes.forEach((b) => (b.disabled = true));
			bloco.setAttribute("aria-busy", "true");
			try {
				const resposta = await chamar("gris.api.members_portal.update_member", {
					name: associado,
					changes: JSON.stringify(alteracoes),
				});
				const aplicados = (resposta && resposta.applied) || {};
				if (!resposta || !resposta.success || !Object.keys(aplicados).length) {
					throw new Error((resposta && resposta.message) || "Não foi possível salvar.");
				}
				mudou.forEach((linha) => {
					if (!(linha.dataset.campo in aplicados)) return;
					const valor = valorAtual(linha);
					linha.dataset.original = valor;
					pintarLeitura(linha, valor);
				});
				fechar(bloco, { focar: true });
				toast("success", bloco.dataset.sucesso || "Alteração salva.");
			} catch (erro) {
				toast("error", erro.message || "Não foi possível salvar.");
			} finally {
				botoes.forEach((b) => (b.disabled = false));
				bloco.removeAttribute("aria-busy");
			}
		}

		ficha.addEventListener("click", function (evento) {
			const alvo = evento.target.closest("[data-editar], [data-salvar], [data-cancelar]");
			const bloco = alvo?.closest("[data-edicao]");
			if (!bloco) return;
			if (alvo.hasAttribute("data-editar")) abrir(bloco);
			else if (alvo.hasAttribute("data-salvar")) salvar(bloco);
			else fechar(bloco, { focar: true });
		});

		// Enter salva e Esc cancela, dentro do bloco aberto.
		ficha.addEventListener("keydown", function (evento) {
			const bloco = evento.target.closest?.("[data-edicao][data-editando]");
			if (!bloco) return;
			if (evento.key === "Enter" && evento.target.matches("input.input")) {
				evento.preventDefault();
				salvar(bloco);
			} else if (
				evento.key === "Escape" &&
				!evento.target.closest('[aria-expanded="true"]')
			) {
				evento.preventDefault();
				fechar(bloco, { focar: true });
			}
		});

		ficha.addEventListener("change", function (evento) {
			if (evento.target.closest?.("[data-edicao][data-editando]")) atualizarGuardioes();
		});

		// ====================================================== criar usuário
		const btnCriarUsuario = document.getElementById("btn-criar-usuario");
		const dlgCriarUsuario = document.getElementById("modalCreateUserConfirm");
		const btnConfirmarUsuario = document.getElementById("btn-confirm-create-user");

		btnCriarUsuario?.addEventListener("click", () => dlgCriarUsuario?.showModal());
		btnConfirmarUsuario?.addEventListener("click", async function () {
			btnConfirmarUsuario.disabled = true;
			const texto = btnConfirmarUsuario.textContent;
			btnConfirmarUsuario.textContent = "Criando…";
			try {
				const resultado =
					(await chamar("gris.api.users.user_manager.create_associate_user_manually", {
						associate_name: associado,
					})) || {};
				dlgCriarUsuario?.close();
				toast(
					"success",
					resultado.created
						? `Usuário criado: ${resultado.email || ""}`
						: `Já existia um usuário para ${resultado.email || "este associado"}.`
				);
				btnCriarUsuario.remove();
			} catch (erro) {
				dlgCriarUsuario?.close();
				toast("error", erro.message || "Não foi possível criar o usuário.");
			} finally {
				btnConfirmarUsuario.disabled = false;
				btnConfirmarUsuario.textContent = texto;
			}
		});

		// ====================================================== afastamento
		const btnAfastar = document.getElementById("btn-afastar");
		const dlgAfastar = document.getElementById("confirmAfastarDialog");
		const btnConfirmarAfastar = document.getElementById("btn-confirm-afastar");

		btnAfastar?.addEventListener("click", () => dlgAfastar?.showModal());
		btnConfirmarAfastar?.addEventListener("click", async function () {
			btnConfirmarAfastar.disabled = true;
			try {
				const resposta = await chamar("gris.api.members_portal.set_member_leave", {
					name: associado,
				});
				if (!resposta || !resposta.success) {
					throw new Error("Não há período em andamento para encerrar.");
				}
				recarregarComAviso("Afastamento registrado.");
			} catch (erro) {
				dlgAfastar?.close();
				btnConfirmarAfastar.disabled = false;
				toast("error", erro.message || "Não foi possível registrar o afastamento.");
			}
		});

		// ====================================================== histórico no grupo
		const dlgHistorico = document.getElementById("modalHistorico");
		const btnGerenciar = document.getElementById("btn-edit-historico");
		const lista = document.getElementById("historico-list");
		const molde = document.getElementById("tpl-historico-linha");
		const btnAdicionarPeriodo = document.getElementById("btn-add-historico");
		const btnSalvarHistorico = document.getElementById("btn-save-historico");
		let sequencia = 0;

		function mostrarVazio() {
			if (!lista || lista.querySelector("[data-linha]")) {
				lista?.querySelector(".ficha-hist-vazio")?.remove();
				return;
			}
			if (!lista.querySelector(".ficha-hist-vazio")) {
				const vazio = document.createElement("p");
				vazio.className = "ficha-hist-vazio";
				vazio.textContent =
					"Nenhum período. Use “Adicionar período” para registrar o primeiro.";
				lista.appendChild(vazio);
			}
		}

		function adicionarPeriodo(periodo) {
			if (!lista || !molde) return null;
			sequencia += 1;
			const caixa = document.createElement("div");
			caixa.innerHTML = molde.innerHTML.replaceAll("__ID__", `hist-${sequencia}`);
			const linha = caixa.firstElementChild;
			// O datepicker lê o valor inicial do input escondido ao inicializar.
			const ingresso = linha.querySelector(
				'[data-campo-hist="ingresso"] [data-datepicker-value]'
			);
			const desligamento = linha.querySelector(
				'[data-campo-hist="desligamento"] [data-datepicker-value]'
			);
			if (ingresso) ingresso.value = (periodo && periodo.ingresso) || "";
			if (desligamento) desligamento.value = (periodo && periodo.desligamento) || "";
			lista.appendChild(linha);
			mostrarVazio();
			return linha;
		}

		function valorHist(linha, campo) {
			return (
				linha.querySelector(`[data-campo-hist="${campo}"] [data-datepicker-value]`)
					?.value || ""
			);
		}

		function fecharCalendarios() {
			dlgHistorico?.querySelectorAll("[data-datepicker]").forEach((raiz) => raiz.close?.());
		}

		btnGerenciar?.addEventListener("click", async function () {
			if (!dlgHistorico || !lista) return;
			btnGerenciar.disabled = true;
			try {
				const resposta = await chamar("gris.api.members_portal.get_member_history", {
					name: associado,
				});
				lista.replaceChildren();
				((resposta && resposta.history) || []).forEach(adicionarPeriodo);
				// Sem período nenhum, o diálogo já abre com uma linha para o ingresso.
				if (!lista.querySelector("[data-linha]")) adicionarPeriodo(null);
				mostrarVazio();
				dlgHistorico.showModal();
			} catch (erro) {
				toast("error", erro.message || "Não foi possível abrir o histórico.");
			} finally {
				btnGerenciar.disabled = false;
			}
		});

		dlgHistorico?.addEventListener("close", fecharCalendarios);

		btnAdicionarPeriodo?.addEventListener("click", function () {
			const linha = adicionarPeriodo(null);
			linha?.querySelector(".datepicker-trigger")?.focus();
		});

		lista?.addEventListener("click", function (evento) {
			const botao = evento.target.closest("[data-remover]");
			if (!botao) return;
			botao.closest("[data-linha]")?.remove();
			mostrarVazio();
		});

		lista?.addEventListener("change", function (evento) {
			evento.target
				.closest("[data-linha]")
				?.querySelectorAll(".datepicker-trigger[aria-invalid]")
				.forEach((t) => t.removeAttribute("aria-invalid"));
		});

		btnSalvarHistorico?.addEventListener("click", async function () {
			const periodos = Array.from(lista.querySelectorAll("[data-linha]")).map((linha) => ({
				linha,
				ingresso: valorHist(linha, "ingresso"),
				desligamento: valorHist(linha, "desligamento"),
			}));

			const semIngresso = periodos.find((p) => !p.ingresso);
			if (semIngresso) {
				const gatilho = semIngresso.linha.querySelector(
					'[data-campo-hist="ingresso"] .datepicker-trigger'
				);
				gatilho?.setAttribute("aria-invalid", "true");
				gatilho?.focus();
				toast("error", "Informe a data de ingresso de todos os períodos.");
				return;
			}
			const invertido = periodos.find((p) => p.desligamento && p.desligamento < p.ingresso);
			if (invertido) {
				const gatilho = invertido.linha.querySelector(
					'[data-campo-hist="desligamento"] .datepicker-trigger'
				);
				gatilho?.setAttribute("aria-invalid", "true");
				gatilho?.focus();
				toast("error", "O desligamento não pode ser antes do ingresso.");
				return;
			}

			btnSalvarHistorico.disabled = true;
			const texto = btnSalvarHistorico.textContent;
			btnSalvarHistorico.textContent = "Salvando…";
			try {
				const resposta = await chamar("gris.api.members_portal.update_member_history", {
					name: associado,
					history: JSON.stringify(
						periodos.map((p) => ({
							ingresso: p.ingresso,
							desligamento: p.desligamento,
						}))
					),
				});
				if (!resposta || !resposta.success) {
					throw new Error(
						(resposta && resposta.message) || "Não foi possível salvar o histórico."
					);
				}
				recarregarComAviso("Histórico atualizado.");
			} catch (erro) {
				toast("error", erro.message || "Não foi possível salvar o histórico.");
				btnSalvarHistorico.disabled = false;
				btnSalvarHistorico.textContent = texto;
			}
		});

		atualizarGuardioes();
	});
})();
