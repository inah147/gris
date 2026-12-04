// Avaliação individual — página pública aberta pelo link com token.
// `frappe.call` no portal não chama `error`: o envio usa fetch para mostrar a falha.
(function () {
	const METODO =
		"gris.gestao_de_projetos.doctype.avaliacao_de_projeto.avaliacao_de_projeto.submeter_avaliacao_individual";

	const form = document.getElementById("avaliacaoForm");
	if (!form) return;
	const erro = document.getElementById("avErro");

	function mostrarErro(mensagem, campo) {
		erro.textContent = mensagem;
		erro.hidden = false;
		if (campo) {
			campo.focus({ preventScroll: true });
			campo.scrollIntoView({ behavior: "smooth", block: "center" });
		}
	}

	function textoSimples(html) {
		const doc = new DOMParser().parseFromString(String(html || ""), "text/html");
		return (doc.body.textContent || "").trim();
	}

	function nota(nome) {
		const marcada = form.querySelector(`input[name="${nome}"]:checked`);
		return marcada ? marcada.value : null;
	}

	form.addEventListener("submit", async (evento) => {
		evento.preventDefault();
		erro.hidden = true;

		const dados = {
			token: document.getElementById("avaliacaoToken").value,
			resultado_projeto: nota("resultado_projeto"),
			satisfacao_colaboracao: nota("satisfacao_colaboracao"),
			objetivos_atingidos: form.objetivos_atingidos.value.trim(),
			muito_bom: form.muito_bom.value.trim(),
			pontos_melhoria: form.pontos_melhoria.value.trim(),
		};

		if (dados.resultado_projeto === null)
			return mostrarErro(
				"Dê uma nota para o resultado do projeto.",
				form.querySelector('input[name="resultado_projeto"]')
			);
		if (dados.satisfacao_colaboracao === null)
			return mostrarErro(
				"Dê uma nota para a colaboração da equipe.",
				form.querySelector('input[name="satisfacao_colaboracao"]')
			);
		for (const [campo, texto] of [
			["objetivos_atingidos", "Conte se os objetivos foram atingidos."],
			["muito_bom", "Conte o que foi muito bom."],
			["pontos_melhoria", "Conte o que pode melhorar."],
		]) {
			if (!dados[campo]) return mostrarErro(texto, form[campo]);
		}

		const botao = document.getElementById("btnSubmitAvaliacao");
		const rotulo = botao.innerHTML;
		botao.disabled = true;
		botao.textContent = "Enviando…";
		try {
			const resposta = await fetch(`/api/method/${METODO}`, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					Accept: "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "",
				},
				credentials: "same-origin",
				body: JSON.stringify(dados),
			});
			const corpo = await resposta.json().catch(() => ({}));
			if (!resposta.ok || !(corpo.message && corpo.message.ok)) {
				let mensagem = "Não deu para enviar agora. Tente de novo em instantes.";
				try {
					const lista = JSON.parse(corpo._server_messages || "[]");
					if (lista.length)
						mensagem = textoSimples(JSON.parse(lista[lista.length - 1]).message);
				} catch (e) {
					/* mantém a mensagem padrão */
				}
				throw new Error(mensagem);
			}
			document.getElementById("avFormulario").hidden = true;
			const sucesso = document.getElementById("avSucesso");
			sucesso.hidden = false;
			sucesso.scrollIntoView({ block: "start" });
		} catch (e) {
			mostrarErro(e.message);
			botao.disabled = false;
			botao.innerHTML = rotulo;
		}
	});
})();
