// Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
// For license information, please see license.txt

frappe.ui.form.on("Visita Tecnica", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.local) return;
		const url = `/calendario/locais/${encodeURIComponent(
			frm.doc.local
		)}/visita?v=${encodeURIComponent(frm.doc.name)}`;
		frm.add_web_link(url, __("Abrir no portal"));
		if (frm.doc.status === "Concluída") frm.disable_form();
	},
});
