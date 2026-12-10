// Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
// For license information, please see license.txt

frappe.ui.form.on("Configuracoes de Localizacao", {
	refresh(frm) {
		frm.add_custom_button(__("Localizar a sede"), async () => {
			const { message } = await frappe.call({
				method: "gris.gris.doctype.configuracoes_de_localizacao.configuracoes_de_localizacao.geocodificar_sede",
				freeze: true,
			});
			if (message && message.ok) {
				frappe.show_alert({
					message: __(
						"Sede localizada no mapa. As distâncias das próximas atividades são recalculadas em seguida."
					),
					indicator: "green",
				});
			} else {
				frappe.msgprint(
					frappe.utils.escape_html(
						(message && message.erro) || __("Não foi possível localizar a sede.")
					)
				);
			}
			frm.reload_doc();
		});
	},
});
