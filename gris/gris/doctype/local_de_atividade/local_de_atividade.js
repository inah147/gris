// Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
// For license information, please see license.txt

frappe.ui.form.on("Local de Atividade", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_web_link(
			`/calendario/locais/${encodeURIComponent(frm.doc.name)}`,
			__("Abrir no portal")
		);
	},
});
