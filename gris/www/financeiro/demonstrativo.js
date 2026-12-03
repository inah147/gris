document.addEventListener("DOMContentLoaded", () => {
	const form = document.getElementById("demonstrativo-filter");
	const yearInput = document.getElementById("ano");
	const yearSelect = yearInput ? yearInput.closest(".select") : null;

	// Celular: botões de mês alternam o painel do mês.
	document.querySelectorAll(".demonstrativo-meses__botao").forEach((botao) => {
		botao.addEventListener("click", () => {
			const mes = botao.dataset.mes;
			document.querySelectorAll(".demonstrativo-meses__botao").forEach((b) => {
				b.setAttribute("aria-pressed", String(b === botao));
			});
			document.querySelectorAll("[data-mes-painel]").forEach((painel) => {
				painel.hidden = painel.dataset.mesPainel !== mes;
			});
		});
	});
	const ativo = document.querySelector('.demonstrativo-meses__botao[aria-pressed="true"]');
	if (ativo) ativo.scrollIntoView({ block: "nearest", inline: "end" });

	if (!form || !yearInput) {
		return;
	}

	// Basecoat select dispatches `change` on the wrapper element.
	const eventTarget = yearSelect || yearInput;
	eventTarget.addEventListener("change", () => {
		form.submit();
	});
});
