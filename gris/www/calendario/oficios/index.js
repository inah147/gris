/* Lista de ofícios: só a busca. A lista vem pronta do servidor. */
(() => {
	const busca = document.getElementById("ofcs-busca");
	if (!busca) return;
	const semAcento = (t) =>
		String(t || "")
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "");
	const linhas = Array.from(document.querySelectorAll(".ofcs-linha[data-busca]"));
	const vazio = document.getElementById("ofcs-sem-resultado");
	busca.addEventListener("input", () => {
		const termo = semAcento(busca.value.trim());
		let visiveis = 0;
		linhas.forEach((l) => {
			const mostra = !termo || semAcento(l.dataset.busca).includes(termo);
			l.hidden = !mostra;
			if (mostra) visiveis += 1;
		});
		if (vazio) vazio.hidden = visiveis > 0;
	});
})();
