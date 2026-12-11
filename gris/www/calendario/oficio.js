/* Formulário do ofício: campos automáticos editáveis, prévia e exportação.

   O servidor é a fonte de tudo: a cada mudança, `oficios.montar` devolve os campos (com o
   valor automático e a marca de "alterado"), o número e a prévia já renderizada. Aqui só se
   desenha, guarda o que a pessoa digitou e exporta. */
(() => {
	const fonte = document.getElementById("ofc-dados");
	if (!fonte) return;

	const API = "/api/method/gris.api.atividades.oficios.";
	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;

	const inicial = JSON.parse(fonte.textContent);
	let estado = inicial.estado; // null enquanto não há atividade escolhida
	const valorDoSelect = (id) => {
		const oculto = document.querySelector(`#${id} input[type="hidden"]`);
		return oculto ? oculto.value : "";
	};
	const selecao = {
		modelo: estado ? estado.modelo.name : valorDoSelect("ofc-modelo"),
		atividade: estado ? estado.atividade : valorDoSelect("ofc-atividade"),
	};

	function aviso(categoria, texto) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, description: texto, duration: 5000 } },
			})
		);
	}

	/* ---------------------------------------------------------------- servidor */

	function mensagemDoErro(json, status) {
		try {
			const lista = JSON.parse((json && json._server_messages) || "[]");
			const ultima = lista.length ? JSON.parse(lista[lista.length - 1]) : null;
			if (ultima && ultima.message) {
				const div = document.createElement("div");
				div.innerHTML = ultima.message;
				return div.textContent.trim();
			}
		} catch (_) {
			/* mensagem fora do formato: fica a genérica */
		}
		if (status === 403) return "Você não tem acesso a este ofício.";
		return "Não foi possível concluir agora. Tente de novo.";
	}

	// `frappe.call` do portal nunca chama `error`; com fetch dá para tratar cada falha.
	async function chamar(metodo, corpo) {
		let resposta;
		try {
			resposta = await fetch(API + metodo, {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify(corpo || {}),
			});
		} catch (_) {
			return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
		}
		let json = null;
		try {
			json = await resposta.json();
		} catch (_) {
			/* resposta sem JSON */
		}
		if (!resposta.ok) return { ok: false, erro: mensagemDoErro(json, resposta.status) };
		return { ok: true, dados: json ? json.message : null };
	}

	/* ---------------------------------------------------------------- campos */

	const digitados = {}; // variável automática → valor na tela
	// O total acompanha crianças + adultos até a pessoa digitar nele.
	let totalManual = false;
	const PARTES = ["qtd_criancas", "qtd_adultos"];
	const campoDe = (chave) => estado && estado.campos.find((c) => c.chave === chave);
	function totalFoiDigitado() {
		const [c, a, t] = ["qtd_criancas", "qtd_adultos", "qtd_total"].map(campoDe);
		if (!c || !a || !t || !t.alterado) return false;
		return Number(t.valor) !== Number(c.valor) + Number(a.valor);
	}

	// Uma linha embaixo do campo diz de onde veio o valor: "da atividade", "alterado · era X ·
	// voltar ao automático" ou "sem dado".
	function campoHtml(c) {
		const id = `ofc-v-${esc(c.chave)}`;
		const vazio = !c.automatico && !c.alterado;
		const origem = c.alterado
			? `<span class="ofc-tag ofc-tag--alterado">${icone("pencil")}alterado</span>
				<span>era ${c.automatico ? `<b>${esc(c.automatico)}</b>` : "vazio"}</span>
				<button type="button" class="ofc-link" data-voltar="${esc(c.chave)}">voltar ao automático</button>`
			: vazio
			? `<span class="ofc-tag ofc-tag--vazio">${icone("circle-dashed")}sem dado</span>
				<span>a atividade não informa</span>`
			: `<span class="ofc-tag">${icone("sparkles")}${esc(c.origem)}</span>`;
		return `<div class="ofc-campo ofc-campo--${esc(c.largura)}${
			c.alterado ? " ofc-campo--alterado" : ""
		}" data-campo="${esc(c.chave)}">
			<label class="label" for="${id}">${esc(c.rotulo)}</label>
			<input type="text" class="input" id="${id}" data-auto="${esc(c.chave)}" value="${esc(
			c.valor
		)}" maxlength="300" autocomplete="off" aria-describedby="${id}-origem"${
			c.numero ? ' inputmode="numeric" pattern="[0-9]*"' : ""
		}>
			<p class="ofc-origem" id="${id}-origem">${origem}</p>
		</div>`;
	}

	function desenharCampos() {
		const alvo = $("#ofc-automaticos");
		if (!estado) return;
		const ativo = document.activeElement;
		const focado = ativo && ativo.dataset ? ativo.dataset.auto : null;
		const cursor = focado ? [ativo.selectionStart, ativo.selectionEnd] : null;
		alvo.innerHTML = estado.campos.map(campoHtml).join("");
		estado.campos.forEach((c) => (digitados[c.chave] = c.valor));
		if (focado) {
			const novo = $(`[data-auto="${CSS.escape(focado)}"]`, alvo);
			if (novo) {
				novo.focus();
				if (cursor) novo.setSelectionRange(cursor[0], cursor[1]);
			}
		}
	}

	function aplicar(novo) {
		estado = novo;
		selecao.modelo = novo.modelo.name;
		selecao.atividade = novo.atividade;
		// Valor digitado que o servidor reescreveu (ex.: total seguindo a soma) vem da resposta;
		// o campo em que a pessoa está digitando não perde o que já tem.
		const ativo = document.activeElement;
		const focado = ativo && ativo.dataset ? ativo.dataset.auto : null;
		if (focado) {
			const campo = novo.campos.find((c) => c.chave === focado);
			if (campo && campo.valor !== ativo.value) campo.valor = ativo.value;
		}
		desenharCampos();
		$("#ofc-previa").innerHTML = novo.previa;
		$("#ofc-modelo-texto").textContent = novo.modelo.corpo;
		$("#ofc-contagem").textContent = novo.contagem.texto;
		$("#ofc-subtitulo").textContent = `${novo.modelo.titulo} · ${novo.titulo_atividade}`;
		$("#ofc-nota-texto").textContent = novo.numero_provisorio
			? `O número ${novo.numero} é reservado quando você exportar pela primeira vez.`
			: `Este ofício mantém o número ${novo.numero} em todas as exportações.`;
		["#ofc-corpo-form", "#ofc-acoes-topo", "#ofc-acoes-baixo", "#ofc-nota"].forEach((s) => {
			const el = $(s);
			if (el) el.hidden = false;
		});
	}

	function livres() {
		const saida = {};
		$$("[data-livre]").forEach((el) => (saida[el.dataset.livre] = el.value));
		return saida;
	}

	function pedido() {
		const base =
			estado && estado.oficio
				? { oficio: estado.oficio }
				: { modelo: selecao.modelo, atividade: selecao.atividade };
		return { ...base, valores: { ...digitados }, ...livres() };
	}

	let ultimo = 0;
	let pendente = null;
	async function atualizar({ semValores = false } = {}) {
		if (!selecao.atividade || !selecao.modelo) return;
		const n = ++ultimo;
		const corpo = pedido();
		if (semValores) corpo.valores = {};
		$("#ofc-previa").setAttribute("aria-busy", "true");
		const r = await chamar("montar", { dados: corpo });
		if (n !== ultimo) return; // chegou uma resposta mais nova antes
		$("#ofc-previa").removeAttribute("aria-busy");
		if (!r.ok) return aviso("error", r.erro);
		aplicar(r.dados);
	}
	function atualizarDepois() {
		clearTimeout(pendente);
		pendente = setTimeout(() => atualizar(), 350);
	}

	/* ---------------------------------------------------------------- eventos */

	document.addEventListener("input", (ev) => {
		const t = ev.target;
		if (t.dataset.auto) {
			if (t.inputMode === "numeric") t.value = t.value.replace(/\D/g, "");
			digitados[t.dataset.auto] = t.value;
			if (t.dataset.auto === "qtd_total") totalManual = true;
			if (PARTES.includes(t.dataset.auto) && !totalManual) delete digitados.qtd_total;
			return atualizarDepois();
		}
		if (t.dataset.livre) atualizarDepois();
	});

	document.addEventListener("change", (ev) => {
		const t = ev.target;
		if (t.id === "ofc-modelo") {
			if (!ev.detail || ev.detail.value === selecao.modelo) return;
			selecao.modelo = ev.detail.value;
			return atualizar();
		}
		if (t.id === "ofc-atividade") {
			if (!ev.detail || ev.detail.value === selecao.atividade) return;
			selecao.atividade = ev.detail.value;
			// Outra atividade: os valores mudados eram da anterior e voltam ao automático.
			Object.keys(digitados).forEach((k) => delete digitados[k]);
			if (selecao.atividade) atualizar({ semValores: true });
		}
	});

	document.addEventListener("click", (ev) => {
		const voltar = ev.target.closest("[data-voltar]");
		if (voltar) {
			const chave = voltar.dataset.voltar;
			const campo = estado && estado.campos.find((c) => c.chave === chave);
			if (!campo) return;
			digitados[chave] = campo.automatico;
			if (chave === "qtd_total") totalManual = false;
			if (PARTES.includes(chave) && !totalManual) delete digitados.qtd_total;
			atualizar().then(() => {
				const input = $(`[data-auto="${CSS.escape(chave)}"]`);
				if (input) input.focus();
			});
			return;
		}
		const vista = ev.target.closest(".ofc-segmento [data-vista]");
		if (vista) {
			$(".ofc-pagina").dataset.vista = vista.dataset.vista;
			$$(".ofc-segmento [data-vista]").forEach((b) =>
				b.setAttribute("aria-pressed", String(b === vista))
			);
			return;
		}
		const exportar = ev.target.closest("[data-exportar]");
		if (exportar) exportarComo(exportar.dataset.exportar);
	});

	/* ---------------------------------------------------------------- exportação */

	let exportando = false;
	function ocupado(sim, tipo) {
		exportando = sim;
		$$("[data-exportar]").forEach((b) => {
			b.disabled = sim;
			if (b.dataset.exportar === tipo) b.setAttribute("aria-busy", String(sim));
		});
	}

	function baixar(url) {
		const a = document.createElement("a");
		a.href = url;
		a.download = "";
		document.body.appendChild(a);
		a.click();
		a.remove();
	}

	function numerado(d) {
		if (!d || !d.oficio) return;
		const primeiraVez = !estado.oficio;
		estado.oficio = d.oficio;
		estado.numero = d.numero;
		estado.numero_provisorio = false;
		if (primeiraVez) {
			history.replaceState(null, "", d.url);
			const titulo = `Ofício nº ${d.numero}`;
			$("#ofc-titulo").textContent = titulo;
			document.title = document.title.replace("Novo ofício", titulo);
			$$("#ofc-modelo > button, #ofc-atividade > button").forEach(
				(b) => (b.disabled = true)
			);
		}
		$(
			"#ofc-nota-texto"
		).textContent = `Este ofício mantém o número ${d.numero} em todas as exportações.`;
		// A prévia passa a mostrar o número definitivo.
		atualizar();
	}

	async function exportarComo(tipo) {
		if (exportando || !estado) return;
		clearTimeout(pendente);
		ocupado(true, tipo);
		// A janela abre no clique: aberta depois da resposta, o navegador bloqueia.
		let janela = null;
		if (tipo === "docs") {
			janela = window.open("", "_blank");
			if (janela) {
				janela.opener = null;
				janela.document.title = "Gerando o ofício…";
				janela.document.body.textContent = "Gerando o ofício no Google Docs…";
			}
		}
		const r = await chamar(tipo === "docs" ? "exportar_google_docs" : "exportar_pdf", {
			dados: pedido(),
		});
		ocupado(false, tipo);
		if (!r.ok) {
			if (janela) janela.close();
			return aviso("error", r.erro);
		}
		const d = r.dados;
		numerado(d);
		if (!d.ok) {
			if (janela) janela.close();
			return aviso("error", d.erro);
		}
		if (tipo === "pdf") {
			baixar(d.baixar);
			return aviso("success", `Ofício nº ${d.numero} gerado. O download começou.`);
		}
		if (janela) janela.location.href = d.google_doc_url;
		else window.open(d.google_doc_url, "_blank", "noopener");
		aviso(
			"success",
			d.reaproveitado
				? `Nada mudou desde o último: abrimos o mesmo documento do ofício nº ${d.numero}.`
				: `Ofício nº ${d.numero} criado no Google Docs, na pasta dos ofícios.`
		);
	}

	if (estado) {
		desenharCampos();
		totalManual = totalFoiDigitado();
	}
})();
