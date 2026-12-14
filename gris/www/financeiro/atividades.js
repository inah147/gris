/* Pagamentos de atividades: a aba escolhida vai para o endereço (?aba=), para voltar a ela
   depois de abrir uma atividade. Os dados vêm prontos do servidor. */
(() => {
	const abas = document.getElementById("fatv-abas");
	if (!abas) return;
	abas.addEventListener("click", (ev) => {
		const aba = ev.target.closest("[data-fatv-aba]");
		if (!aba) return;
		const url = new URL(window.location.href);
		url.searchParams.set("aba", aba.dataset.fatvAba);
		window.history.replaceState(null, "", url);
	});
})();
