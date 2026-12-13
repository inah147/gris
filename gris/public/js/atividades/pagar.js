/*
 * Pagamento de atividades no portal: /responsavel/atividades, /meu_painel/atividades e
 * /atividade/pagar/<código> (sem login).
 *
 * - "Pagar": abre a folha "Indo para o pagamento…", pede o link da InfinitePay e segue
 *   para o checkout. Erro (fora da janela, InfinitePay fora do ar, muitas tentativas)
 *   aparece na própria folha com "Tentar de novo".
 * - Volta da InfinitePay com ?pago=<participante>: esconde os cartões, mostra
 *   "Confirmando seu pagamento…" e consulta o status a cada 5 s por até 2 min. Pago: a
 *   página recarrega com ?confirmado=<participante> e o servidor desenha a celebração e o
 *   comprovante (só com URL segura).
 *
 * Todo texto vindo do servidor entra por textContent.
 */
(function () {
	"use strict";

	const raiz = document.querySelector("[data-ap-pagina]");
	if (!raiz) return;

	const modo = raiz.dataset.apModo === "token" ? "token" : "sessao";
	const token = raiz.dataset.apToken || "";
	const INTERVALO_MS = 5000;
	const TENTATIVAS = 24; // 2 min
	const MSG_FALHA =
		"Não foi possível gerar o link de pagamento agora. Tente de novo em instantes.";
	const MSG_MUITAS = "Muitas tentativas seguidas. Aguarde um minuto e tente de novo.";

	// O Frappe põe `frappe.csrf_token` num <script> depois do conteúdo da página.
	const paginaPronta = () =>
		document.readyState === "loading"
			? new Promise((ok) =>
					document.addEventListener("DOMContentLoaded", ok, { once: true })
			  )
			: Promise.resolve();

	async function postar(metodo, corpo) {
		await paginaPronta();
		return fetch("/api/method/" + metodo, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
				"X-Requested-With": "XMLHttpRequest",
			},
			credentials: "same-origin",
			body: JSON.stringify(corpo),
		});
	}

	function consultar(metodo, params) {
		const busca = new URLSearchParams(params).toString();
		return fetch("/api/method/" + metodo + "?" + busca, {
			headers: { "X-Requested-With": "XMLHttpRequest" },
			credentials: "same-origin",
		});
	}

	function pedirLink(participante) {
		if (modo === "token") {
			return postar("gris.api.atividades.pagamento_publico.gerar_link_pelo_token", {
				token: token,
				participante: participante,
			});
		}
		return postar("gris.api.atividades.cobranca.gerar_link_pagamento", {
			participante: participante,
			origem: window.location.pathname,
		});
	}

	function pedirStatus(participante) {
		if (modo === "token") {
			return consultar("gris.api.atividades.pagamento_publico.status_pelo_token", {
				token: token,
				participante: participante,
			});
		}
		return consultar("gris.api.atividades.pagamento_publico.status_do_pagamento", {
			participante: participante,
		});
	}

	// ------------------------------------------------------------ folha "Indo para o pagamento…"

	const folha = document.getElementById("ap-folha");
	const folhaTitulo = document.getElementById("ap-folha-titulo");
	const folhaProduto = document.getElementById("ap-folha-produto");
	const folhaValor = document.getElementById("ap-folha-valor");
	const folhaNota = document.getElementById("ap-folha-nota");
	const folhaErro = document.getElementById("ap-folha-erro");
	const folhaRodape = document.getElementById("ap-folha-rodape");
	let emCurso = null;

	function abrirFolha(linha) {
		if (!folha) return;
		folha.dataset.participante = linha.dataset.participante || "";
		folhaTitulo.textContent = "Indo para o pagamento…";
		folhaProduto.textContent =
			(linha.dataset.atividade || "") + " — " + (linha.dataset.nome || "");
		folhaValor.textContent = linha.dataset.valor || "";
		folhaNota.hidden = false;
		folhaErro.hidden = true;
		folhaErro.textContent = "";
		folhaRodape.hidden = true;
		if (!folha.open) folha.showModal();
		// Foco no título: o leitor de tela anuncia o que está acontecendo, e o X não fica marcado.
		folhaTitulo.focus();
	}

	function falhar(texto) {
		if (!folha) return;
		folhaTitulo.textContent = "Não deu para abrir o pagamento";
		folhaNota.hidden = true;
		folhaErro.textContent = texto;
		folhaErro.hidden = false;
		folhaRodape.hidden = false;
	}

	async function mensagemDoErro(resposta) {
		if (resposta.status === 429) return MSG_MUITAS;
		try {
			const dados = await resposta.json();
			const lista =
				dados && dados._server_messages ? JSON.parse(dados._server_messages) : [];
			const primeira = lista.length ? JSON.parse(lista[0]) : null;
			if (primeira && primeira.message) {
				// DOMParser não executa nada (sem onerror de <img>), só tira as tags.
				const doc = new DOMParser().parseFromString(String(primeira.message), "text/html");
				return doc.body.textContent || MSG_FALHA;
			}
		} catch (e) {
			// Resposta sem JSON: fica a mensagem genérica.
		}
		return MSG_FALHA;
	}

	async function pagar(botao) {
		const linha = botao.closest(".ap-pessoa");
		if (!linha || emCurso) return;
		emCurso = linha;
		botao.setAttribute("aria-busy", "true");
		abrirFolha(linha);
		try {
			const resposta = await pedirLink(linha.dataset.participante || "");
			if (!resposta.ok) {
				falhar(await mensagemDoErro(resposta));
				return;
			}
			const dados = (await resposta.json()).message || {};
			if (!dados.ok || !dados.link) {
				falhar(dados.mensagem || MSG_FALHA);
				return;
			}
			window.location.assign(dados.link);
			return;
		} catch (e) {
			falhar(MSG_FALHA);
		} finally {
			botao.removeAttribute("aria-busy");
			emCurso = null;
		}
	}

	raiz.addEventListener("click", (evento) => {
		const botao = evento.target.closest("[data-ap-pagar]");
		if (botao && !botao.disabled) pagar(botao);
	});

	if (folha) {
		folha.addEventListener("click", (evento) => {
			if (evento.target.closest("[data-ap-fechar]")) {
				folha.close();
				return;
			}
			if (evento.target.closest("[data-ap-tentar]")) {
				const participante = folha.dataset.participante || "";
				const botao = Array.from(raiz.querySelectorAll("[data-ap-pagar]")).find(
					(b) => b.dataset.apPagar === participante
				);
				if (botao) pagar(botao);
			}
		});
	}

	// ------------------------------------------------------------ volta da InfinitePay

	const pago = new URLSearchParams(window.location.search).get("pago");
	const painel = document.getElementById("ap-confirmando");
	if (!pago || !painel || document.getElementById("ap-pago")) return;

	const cartoes = document.getElementById("ap-cartoes");
	const titulo = document.getElementById("ap-confirmando-titulo");
	const texto = document.getElementById("ap-confirmando-texto");
	const verificando = document.getElementById("ap-verificando");
	const voltar = document.getElementById("ap-confirmando-voltar");
	if (cartoes) cartoes.hidden = true;
	painel.hidden = false;
	let tentativas = 0;

	function desistir() {
		titulo.textContent = "Ainda confirmando…";
		texto.textContent =
			"Ainda não recebemos a confirmação da InfinitePay. Pode fechar esta página: o pagamento aparece aqui assim que chegar.";
		verificando.hidden = true;
		voltar.hidden = false;
	}

	async function conferir() {
		tentativas += 1;
		try {
			const resposta = await pedirStatus(pago);
			if (resposta.status === 403 || resposta.status === 404) {
				desistir();
				return;
			}
			if (resposta.ok) {
				const dados = (await resposta.json()).message || {};
				if (dados.ok && dados.estado === "pago" && dados.participante) {
					window.location.replace(
						"?confirmado=" + encodeURIComponent(dados.participante)
					);
					return;
				}
			}
		} catch (e) {
			// Rede instável no celular: segue tentando até o limite.
		}
		if (tentativas < TENTATIVAS) {
			setTimeout(conferir, INTERVALO_MS);
		} else {
			desistir();
		}
	}

	conferir();
})();
