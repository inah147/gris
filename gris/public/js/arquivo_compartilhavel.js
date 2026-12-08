/* Arquivos gerados pelo servidor (PDF) que a pessoa compartilha ou baixa.

   Abrir o PDF por navegação (`window.open` na URL da API) no PWA instalado cai num
   visualizador sem compartilhar nem salvar. Aqui o arquivo vem sempre por `fetch`, como
   `File`, e sai pela folha de compartilhar do sistema (`navigator.share`) ou por download.

   `navigator.share` precisa do gesto da pessoa: busque o arquivo ANTES (ao abrir o
   diálogo) e chame `compartilhar` direto no clique. O iOS recusa se houver um fetch
   demorado entre o toque e a chamada. */
(() => {
	if (window.GrisArquivo) return;

	const csrf = () => (window.frappe && window.frappe.csrf_token) || "";

	function nomeDoCabecalho(resposta, reserva) {
		const disposicao = resposta.headers.get("Content-Disposition") || "";
		const achado = disposicao.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
		return achado ? decodeURIComponent(achado[1]) : reserva;
	}

	async function lerErro(resposta) {
		try {
			const corpo = await resposta.json();
			if (corpo._server_messages) {
				const html = JSON.parse(corpo._server_messages)
					.map((m) => JSON.parse(m).message)
					.join(" ");
				// Só o texto: o DOMParser não executa nada e não deixa sobrar marcação.
				const texto = (
					new DOMParser().parseFromString(html, "text/html").body.textContent || ""
				).trim();
				if (texto) return texto;
			}
		} catch (_) {
			/* resposta sem JSON: fica a mensagem genérica */
		}
		return resposta.status === 403
			? "Você não tem permissão para gerar este arquivo."
			: "Não foi possível gerar o PDF.";
	}

	/** POST num método whitelisted que devolve PDF. Resolve `{file}` ou `{erro}`. */
	async function buscarPdf(metodo, corpo, nomeReserva = "documento.pdf") {
		let resposta;
		try {
			resposta = await fetch(`/api/method/${metodo}`, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					Accept: "application/pdf, application/json",
					"X-Frappe-CSRF-Token": csrf(),
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify(corpo || {}),
			});
		} catch (_) {
			return { erro: "Sem conexão. Confira a internet e tente de novo." };
		}
		if (!resposta.ok) return { erro: await lerErro(resposta) };
		const blob = await resposta.blob();
		const nome = nomeDoCabecalho(resposta, nomeReserva);
		return { file: new File([blob], nome, { type: "application/pdf" }) };
	}

	function podeCompartilhar(arquivo) {
		try {
			return !!(
				arquivo &&
				navigator.canShare &&
				navigator.share &&
				navigator.canShare({ files: [arquivo] })
			);
		} catch (_) {
			return false;
		}
	}

	/** Abre a folha de compartilhar. Resolve "ok", "cancelado" ou "erro". */
	async function compartilhar(arquivo, texto) {
		try {
			await navigator.share({
				files: [arquivo],
				title: texto || arquivo.name,
				text: texto || "",
			});
			return "ok";
		} catch (erro) {
			// Fechar a folha sem escolher nada não é erro para a pessoa.
			return erro && erro.name === "AbortError" ? "cancelado" : "erro";
		}
	}

	function baixar(arquivo) {
		const url = URL.createObjectURL(arquivo);
		const link = document.createElement("a");
		link.href = url;
		link.download = arquivo.name;
		document.body.appendChild(link);
		link.click();
		link.remove();
		setTimeout(() => URL.revokeObjectURL(url), 10000);
	}

	/** Abre o WhatsApp (app ou web) com o texto pronto; a pessoa escolhe o contato. */
	function abrirWhatsApp(texto) {
		const link = document.createElement("a");
		link.href = `https://wa.me/?text=${encodeURIComponent(texto || "")}`;
		link.target = "_blank";
		link.rel = "noopener";
		document.body.appendChild(link);
		link.click();
		link.remove();
	}

	window.GrisArquivo = { buscarPdf, podeCompartilhar, compartilhar, baixar, abrirWhatsApp };
})();
