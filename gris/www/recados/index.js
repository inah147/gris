// Mural de recados: destaca o recado do link (#recado-...) e copia o link de cada um.
(function () {
	const mural = document.querySelector(".recados-mural");
	if (!mural) return;

	function toast(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 3500 } },
			})
		);
	}

	function destacarDoEndereco() {
		const id = decodeURIComponent((window.location.hash || "").slice(1));
		if (!id.startsWith("recado-")) return;
		const cartao = document.getElementById(id);
		if (!cartao) return;
		mural
			.querySelectorAll(".recado-card--destacado")
			.forEach((el) => el.classList.remove("recado-card--destacado"));
		cartao.classList.add("recado-card--destacado");
		cartao.scrollIntoView({ behavior: "smooth", block: "start" });
	}

	async function copiar(texto) {
		if (navigator.clipboard && window.isSecureContext) {
			await navigator.clipboard.writeText(texto);
			return;
		}
		const campo = document.createElement("textarea");
		campo.value = texto;
		campo.setAttribute("readonly", "");
		campo.style.position = "fixed";
		campo.style.opacity = "0";
		document.body.appendChild(campo);
		campo.select();
		document.execCommand("copy");
		campo.remove();
	}

	mural.addEventListener("click", async function (evento) {
		const botao = evento.target.closest("[data-copiar-link]");
		if (!botao) return;
		const url = `${window.location.origin}${window.location.pathname}#${botao.dataset.copiarLink}`;
		try {
			await copiar(url);
			toast("success", "Link do recado copiado.");
		} catch (erro) {
			toast("error", "Não foi possível copiar o link.");
		}
	});

	window.addEventListener("hashchange", destacarDoEndereco);
	destacarDoEndereco();
})();
