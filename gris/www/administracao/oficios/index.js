/* Lista de ofícios: só a busca. A lista vem pronta do servidor e o filtro de situação é
   um link (?situacao=). */
(() => {
	const busca = document.getElementById("ofs-busca");
	if (!busca) return;
	const semAcento = (t) =>
		String(t || "")
			.toLowerCase()
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "");
	const linhas = Array.from(document.querySelectorAll(".ofs-tabela tbody tr[data-busca]"));
	const tabela = document.querySelector(".ofs-tabela");
	const vazio = document.getElementById("ofs-sem-resultado");
	busca.addEventListener("input", () => {
		const termo = semAcento(busca.value.trim());
		let visiveis = 0;
		linhas.forEach((l) => {
			const mostra = !termo || semAcento(l.dataset.busca).includes(termo);
			l.hidden = !mostra;
			if (mostra) visiveis += 1;
		});
		if (tabela) tabela.hidden = visiveis === 0;
		if (vazio) vazio.hidden = visiveis > 0;
	});
})();
