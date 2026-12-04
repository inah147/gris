// Entrada "Projetos": Meus/Todos, busca, cancelados e quadro/lista, tudo no navegador
// sobre a lista que o servidor já montou. A escolha fica na URL (dá para mandar o link).
(function () {
	const raiz = document.getElementById("pvg");
	if (!raiz || !document.getElementById("pvgBusca")) return;

	const estado = {
		escopo: raiz.dataset.escopo || "todos",
		vista: raiz.dataset.vista || "quadro",
		busca: "",
		cancelados: false,
	};
	const busca = document.getElementById("pvgBusca");
	const cancelados = document.getElementById("pvgCancelados");

	function normalizar(texto) {
		return String(texto || "")
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "");
	}

	function visivel(el) {
		if (estado.escopo === "meus" && el.dataset.meu !== "1") return false;
		if (!estado.cancelados && el.dataset.status === "Cancelado") return false;
		return !estado.busca || normalizar(el.dataset.busca).includes(estado.busca);
	}

	function aplicar() {
		let total = 0;
		raiz.querySelectorAll("#pvgQuadro [data-pvg-item]").forEach((el) => {
			const ok = visivel(el);
			el.hidden = !ok;
			if (ok) total += 1;
		});
		raiz.querySelectorAll("#pvgLista [data-pvg-item]").forEach((el) => {
			el.hidden = !visivel(el);
		});

		raiz.querySelectorAll("[data-pvg-coluna]").forEach((coluna) => {
			const n = coluna.querySelectorAll("[data-pvg-item]:not([hidden])").length;
			coluna.querySelector("[data-pvg-contagem]").textContent = n;
			coluna.querySelector("[data-pvg-coluna-vazia]").hidden = n > 0;
			coluna.hidden = coluna.dataset.pvgColuna === "Cancelado" && !estado.cancelados;
		});
		raiz.querySelectorAll("[data-pvg-grupo]").forEach((grupo) => {
			const n = grupo.querySelectorAll("[data-pvg-item]:not([hidden])").length;
			grupo.hidden = n === 0;
			grupo.querySelector("[data-pvg-grupo-contagem]").textContent = n;
		});

		const semMeus = total === 0 && estado.escopo === "meus" && !estado.busca;
		const semBusca = total === 0 && !semMeus;
		document.getElementById("pvgVazioMeus").hidden = !semMeus;
		document.getElementById("pvgVazioBusca").hidden = !semBusca;
		if (semBusca) {
			document.getElementById("pvgVazioBuscaTitulo").textContent = busca.value.trim()
				? `Nenhum projeto com “${busca.value.trim()}”`
				: "Nenhum projeto aqui";
		}
		raiz.dataset.vazio = total === 0 ? "1" : "0";
		raiz.dataset.vista = estado.vista;

		raiz.querySelectorAll("[data-pvg-escopo]").forEach((b) => {
			if (b.closest(".pvg-seg"))
				b.setAttribute("aria-pressed", String(b.dataset.pvgEscopo === estado.escopo));
		});
		raiz.querySelectorAll("[data-pvg-vista]").forEach((b) =>
			b.setAttribute("aria-pressed", String(b.dataset.pvgVista === estado.vista))
		);

		const url = new URL(window.location.href);
		url.searchParams.set("escopo", estado.escopo);
		url.searchParams.set("vista", estado.vista);
		history.replaceState(null, "", url.href);
	}

	raiz.addEventListener("click", (evento) => {
		const escopo = evento.target.closest("[data-pvg-escopo]");
		if (escopo) {
			estado.escopo = escopo.dataset.pvgEscopo;
			aplicar();
			return;
		}
		const vista = evento.target.closest("[data-pvg-vista]");
		if (vista) {
			estado.vista = vista.dataset.pvgVista;
			aplicar();
			return;
		}
		if (evento.target.closest("[data-pvg-limpar]")) {
			busca.value = "";
			estado.busca = "";
			aplicar();
			busca.focus();
		}
	});

	busca.addEventListener("input", () => {
		estado.busca = normalizar(busca.value.trim());
		aplicar();
	});
	cancelados.addEventListener("change", () => {
		estado.cancelados = cancelados.checked;
		aplicar();
	});

	aplicar();
})();
