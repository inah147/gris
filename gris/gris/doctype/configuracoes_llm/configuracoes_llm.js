// Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
// For license information, please see license.txt

const METODOS_LLM = "gris.api.llm.configuracoes";

frappe.ui.form.on("Configuracoes LLM", {
	refresh(frm) {
		adicionarAcoesAxon(frm);
		carregarResumoDoMes(frm);
	},
});

function adicionarAcoesAxon(frm) {
	const grupo = __("Axon");

	frm.add_custom_button(__("Testar conexão"), () => testarConexao(frm), grupo);
	frm.add_custom_button(__("Sincronizar assistants"), () => sincronizarAssistants(frm), grupo);
	frm.add_custom_button(__("Sincronizar usuários"), () => sincronizarUsuarios(frm), grupo);
}

function exigirSalvo(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Salve as configurações antes de usar as ações do Axon."));
		return false;
	}
	return true;
}

function testarConexao(frm) {
	if (!exigirSalvo(frm)) return;
	frappe.call({
		method: `${METODOS_LLM}.testar_conexao`,
		freeze: true,
		freeze_message: __("Consultando o Axon…"),
		callback(r) {
			const res = r.message || {};
			if (res.erro) {
				frappe.msgprint({
					title: __("Falha na conexão"),
					indicator: "red",
					message: frappe.utils.escape_html(res.erro),
				});
				return;
			}
			const itens = (res.itens || [])
				.map((item) => {
					const cor = item.ok ? "green" : item.critical ? "red" : "orange";
					return `<li><span class="indicator-pill ${cor}">${frappe.utils.escape_html(
						item.name || ""
					)}</span> ${frappe.utils.escape_html(item.detail || "")}</li>`;
				})
				.join("");
			const faltando = (res.escopos_faltando || []).length
				? `<p class="text-danger">${__("A chave não tem os escopos: {0}.", [
						frappe.utils.escape_html(res.escopos_faltando.join(", ")),
				  ])}</p><p>${__(
						"O Gris precisa de {0} (tarefas e lista de assistants), {1} (emitir a chave delegada de cada pessoa) e {2} (criar a conta no Axon). Emita na console do Axon uma chave de sistema com os três.",
						["<code>inference</code>", "<code>keys</code>", "<code>users</code>"]
				  )}</p>`
				: "";
			const avisos = (res.avisos || [])
				.map((aviso) => `<p class="text-warning">${frappe.utils.escape_html(aviso)}</p>`)
				.join("");
			frappe.msgprint({
				title: res.ok ? __("Axon conectado") : __("Axon com problemas"),
				indicator: res.ok ? "green" : "orange",
				message: `
					<p>${__("Status")}: <b>${frappe.utils.escape_html(res.status || "?")}</b></p>
					<p>${__("Chave")}: <code>${frappe.utils.escape_html(res.subject || "?")}</code> · ${__(
					"escopos"
				)}: ${frappe.utils.escape_html((res.escopos || []).join(", "))}</p>
					<p>${__("Grupos")}: ${frappe.utils.escape_html((res.grupos || []).join(", ") || "—")}</p>
					${faltando}
					${avisos}
					${itens ? `<ul class="list-unstyled">${itens}</ul>` : ""}
				`,
			});
		},
	});
}

function sincronizarAssistants(frm) {
	if (!exigirSalvo(frm)) return;
	frappe.call({
		method: `${METODOS_LLM}.sincronizar_assistants_agora`,
		freeze: true,
		freeze_message: __("Buscando os assistants…"),
		callback(r) {
			const res = r.message || {};
			if (!res.ok) {
				frappe.msgprint({
					title: __("Falha ao sincronizar"),
					indicator: "red",
					message: frappe.utils.escape_html(res.erro || ""),
				});
				return;
			}
			frappe.show_alert({
				message: __("{0} assistants disponíveis; {1} deixaram de existir.", [
					res.total,
					res.indisponiveis,
				]),
				indicator: "green",
			});
		},
	});
}

function sincronizarUsuarios(frm) {
	if (!exigirSalvo(frm)) return;
	frappe.confirm(
		__("Criar contas no Axon para quem tem o papel {0} e revogar quem perdeu o acesso?", [
			`<b>${frappe.utils.escape_html(frm.doc.axon_papel_usuarios || "")}</b>`,
		]),
		() =>
			frappe.call({
				method: `${METODOS_LLM}.sincronizar_usuarios_agora`,
				callback(r) {
					const res = r.message || {};
					if (!res.ok) {
						frappe.msgprint({
							title: __("Não foi possível sincronizar"),
							indicator: "red",
							message: frappe.utils.escape_html(res.erro || ""),
						});
						return;
					}
					frappe.show_alert({
						message: __("Sincronização iniciada em segundo plano."),
						indicator: "blue",
					});
				},
			})
	);
}

function formatarUsd(valor) {
	const numero = Number(valor || 0);
	const casas = numero !== 0 && Math.abs(numero) < 0.01 ? 4 : 2;
	return `US$ ${numero.toLocaleString("pt-BR", {
		minimumFractionDigits: casas,
		maximumFractionDigits: casas,
	})}`;
}

function carregarResumoDoMes(frm) {
	const campo = frm.get_field("axon_resumo_mes");
	if (!campo) return;
	campo.$wrapper.html(`<p class="text-muted">${__("Carregando…")}</p>`);

	frappe.call({
		method: `${METODOS_LLM}.resumo_do_mes`,
		callback(r) {
			campo.$wrapper.html(montarResumo(r.message || {}));
		},
		error() {
			campo.$wrapper.html(
				`<p class="text-muted">${__("Não foi possível carregar o resumo.")}</p>`
			);
		},
	});
}

function montarResumo(res) {
	const esc = frappe.utils.escape_html;
	const ag = res.agregado || {};
	const linhas = [];

	if (res.modo === "Limite por usuário") {
		linhas.push(
			`<p>${__("Limite por usuário")}: <b>${formatarUsd(res.limite_individual)}</b> · ${__(
				"contas ativas"
			)}: ${res.contas_ativas}</p>`
		);
	} else if (res.total) {
		const pct = res.total.percentual != null ? ` (${res.total.percentual}%)` : "";
		const cor = res.total.esgotado ? "red" : res.total.percentual >= 80 ? "orange" : "green";
		linhas.push(
			`<p><span class="indicator-pill ${cor}">${formatarUsd(
				res.total.gasto
			)}${pct}</span> ${__("de")} ${
				res.total.limite ? formatarUsd(res.total.limite) : __("sem orçamento definido")
			}</p>`
		);
	}

	linhas.push(
		`<p class="text-muted">${__("Mês {0}", [esc(res.mes || "")])} · ${ag.chamadas || 0} ${__(
			"chamadas"
		)} · ${ag.erros || 0} ${__("com erro")}</p>`
	);

	if (ag.sem_custo || ag.parciais) {
		linhas.push(
			`<p class="text-warning">${__(
				"{0} chamadas sem custo informado e {1} com custo parcial. O gasto real pode ser maior.",
				[ag.sem_custo || 0, ag.parciais || 0]
			)}</p>`
		);
	}

	if (res.axon) {
		linhas.push(
			res.axon.erro
				? `<p class="text-muted">${__("Relatório do Axon indisponível")}: ${esc(
						res.axon.erro
				  )}</p>`
				: `<p class="text-muted">${
						res.axon.todas_as_origens
							? __("Total no Axon (todas as origens)")
							: __("Total no Axon (chaves pessoais do chat)")
				  }: ${formatarUsd(res.axon.total)}${
						res.axon.incompleto ? ` · ${__("incompleto")}` : ""
				  }</p>`
		);
	}

	if ((res.por_usuario || []).length) {
		const corpo = res.por_usuario
			.map(
				(u) =>
					`<tr><td>${esc(u.usuario || __("Sistema"))}</td><td class="text-right">${
						u.chamadas
					}</td><td class="text-right">${formatarUsd(u.gasto)}</td></tr>`
			)
			.join("");
		linhas.push(`
			<table class="table table-sm table-bordered" style="max-width: 640px">
				<thead><tr><th>${__("Usuário")}</th><th class="text-right">${__(
			"Chamadas"
		)}</th><th class="text-right">${__("Gasto")}</th></tr></thead>
				<tbody>${corpo}</tbody>
			</table>`);
	}

	return linhas.join("");
}
