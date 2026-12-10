// Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
// For license information, please see license.txt

// O Select do grupo não tem `options` no JSON: a lista vem da instância WhatsApp,
// como em Configurações de Assembleias.
const MODULO_ATIVIDADES =
	"gris.gris.doctype.configuracoes_de_atividades.configuracoes_de_atividades";

frappe.ui.form.on("Configuracoes de Atividades", {
	refresh(frm) {
		carregar_grupos_do_financeiro(frm);
	},
});

async function carregar_grupos_do_financeiro(frm) {
	let grupos = null;
	let erro = null;
	try {
		const { message } = await frappe.call({
			method: `${MODULO_ATIVIDADES}.grupos_para_select`,
		});
		grupos = message?.grupos ?? null;
		erro = message?.erro ?? null;
	} catch (error) {
		console.warn("Não foi possível carregar os grupos do WhatsApp.", error);
	}
	const field = frm.fields_dict.grupo_financeiro_whatsapp;
	if (!field) return;
	const options = [{ label: "", value: "" }];
	const valores = new Set();
	(grupos || []).forEach((item) => {
		const value = String(item.value || "").trim();
		if (value && !valores.has(value)) {
			valores.add(value);
			options.push({ label: String(item.label || value).trim(), value });
		}
	});
	const atual = String(frm.doc.grupo_financeiro_whatsapp || "").trim();
	if (atual && !valores.has(atual)) {
		options.push({ label: `${atual} (selecionado anteriormente)`, value: atual });
	}
	field.df.options = options;
	field.df.description =
		grupos === null
			? `Não foi possível carregar os grupos do WhatsApp${
					erro ? `: ${frappe.utils.escape_html(erro)}` : "."
			  }`
			: __("Recebe o aviso de encerramento das vendas de cada atividade.");
	frm.refresh_field("grupo_financeiro_whatsapp");
}
