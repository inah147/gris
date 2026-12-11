/* Cadastro e edição de Local de Atividade em diálogo (folha inferior no celular).

   window.GrisFormLocal.abrir({ local, google, aviso }) — `local` vazio cria um novo.
   Grava por `gris.api.atividades.locais.salvar_local`; a regra (nome único, contato com
   telefone ou e-mail) é do servidor, e o erro volta como dado para o campo certo.
   Depende de /assets/gris/js/atividades/endereco.js para a busca do Google. */
(() => {
	if (window.GrisFormLocal) return;

	const SPRITE = "/assets/gris/design_system/icons/lucide/sprite.svg#";
	const esc = (v) =>
		String(v ?? "").replace(
			/[&<>"']/g,
			(c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
		);
	const icone = (nome) =>
		`<svg class="ds-lucide ds-lucide--sm" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="${SPRITE}${nome}"></use></svg>`;
	const $ = (sel, raiz = document) => raiz.querySelector(sel);
	const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));
	const TIPOS = ["Particular", "Público"];
	let sequencia = 0;

	async function salvar(dados, versao) {
		try {
			const r = await fetch("/api/method/gris.api.atividades.locais.salvar_local", {
				method: "POST",
				headers: {
					"Content-Type": "application/json",
					"X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "",
					"X-Requested-With": "XMLHttpRequest",
				},
				credentials: "same-origin",
				body: JSON.stringify({ dados, versao }),
			});
			const json = await r.json().catch(() => null);
			if (!r.ok) {
				let texto = "Não foi possível salvar. Tente de novo.";
				try {
					const msgs = JSON.parse(json._server_messages).map(
						(m) => JSON.parse(m).message
					);
					texto =
						new DOMParser().parseFromString(msgs.join(" "), "text/html").body
							.textContent || texto;
				} catch (_) {
					/* sem mensagem do servidor: fica a genérica */
				}
				return { ok: false, mensagem: texto };
			}
			return json.message;
		} catch (_) {
			return { ok: false, mensagem: "Sem conexão. Confira a internet e tente de novo." };
		}
	}

	function linhaContato(c = {}) {
		const n = ++sequencia;
		return `<fieldset class="lcl-contato" data-contato>
			<legend class="lcl-oculto">Contato</legend>
			<div class="grid gap-1">
				<label class="label" for="lcl-c${n}-pessoa">Pessoa</label>
				<input type="text" id="lcl-c${n}-pessoa" class="input" data-c="pessoa" maxlength="140" placeholder="Opcional" value="${esc(
			c.pessoa
		)}">
			</div>
			<div class="grid gap-1">
				<label class="label" for="lcl-c${n}-funcao">Função</label>
				<input type="text" id="lcl-c${n}-funcao" class="input" data-c="funcao" maxlength="140" placeholder="Ex.: caseiro, recepção" value="${esc(
			c.funcao
		)}">
			</div>
			<div class="grid gap-1">
				<label class="label" for="lcl-c${n}-tel">Telefone</label>
				<input type="tel" id="lcl-c${n}-tel" class="input" data-c="telefone" maxlength="40" inputmode="tel" autocomplete="off" placeholder="(00) 00000-0000" value="${esc(
			c.telefone
		)}">
			</div>
			<div class="grid gap-1">
				<label class="label" for="lcl-c${n}-email">E-mail</label>
				<input type="email" id="lcl-c${n}-email" class="input" data-c="email" maxlength="140" autocomplete="off" value="${esc(
			c.email
		)}">
			</div>
			<button type="button" class="btn-icon-ghost lcl-contato__remover" data-remover-contato aria-label="Remover contato">${icone(
				"trash-2"
			)}</button>
		</fieldset>`;
	}

	function montarDialogo({ local, google }) {
		const l = local || {};
		const e = l.endereco || {};
		const novo = !l.name;
		const dlg = document.createElement("dialog");
		dlg.className = "dialog lcl-dlg";
		dlg.setAttribute("aria-labelledby", "lcl-dlg-titulo");
		dlg.innerHTML = `<div>
			<header>
				<h2 id="lcl-dlg-titulo">${novo ? "Novo local" : "Editar local"}</h2>
				<p>${
					novo
						? "Um lugar que o grupo usa para atividades. Visitas técnicas e contatos ficam nele."
						: esc(l.nome)
				}</p>
			</header>
			<section class="lcl-form">
				<div class="lcl-form__linha">
					<div class="grid gap-2">
						<label class="label" for="lcl-f-nome">Nome</label>
						<input type="text" id="lcl-f-nome" class="input" maxlength="140" required placeholder="Ex.: Sítio Recanto" value="${esc(
							l.nome
						)}">
					</div>
					<div class="grid gap-2">
						<span class="label" id="lcl-f-tipo-rotulo">Tipo</span>
						<div class="lcl-segmento" role="group" aria-labelledby="lcl-f-tipo-rotulo">${TIPOS.map(
							(t) =>
								`<button type="button" data-tipo="${t}" aria-pressed="${String(
									l.tipo === t
								)}">${t}</button>`
						).join("")}</div>
					</div>
				</div>
				<div class="grid gap-2">
					<label class="label" for="lcl-f-endereco">Endereço</label>
					${
						google
							? `<div class="atv-endereco-campo__caixa">${icone(
									"search"
							  )}<input type="text" id="lcl-f-endereco" class="input" maxlength="500" placeholder="Busque um endereço ou lugar" autocomplete="off" role="combobox" aria-expanded="false" aria-controls="lcl-f-endereco-lista" aria-autocomplete="list" aria-describedby="lcl-f-endereco-ajuda" value="${esc(
									e.texto
							  )}"></div>
							<div id="lcl-f-endereco-lista" class="atv-sugestoes" popover="manual" role="listbox" aria-label="Sugestões de endereço"></div>
							<p class="atv-ajuda" id="lcl-f-endereco-ajuda">Busca do Google, como na atividade. Sem escolher uma sugestão, fica só o texto.</p>`
							: `<input type="text" id="lcl-f-endereco" class="input" maxlength="500" placeholder="Rua, número, bairro e cidade" aria-describedby="lcl-f-endereco-ajuda" value="${esc(
									e.texto
							  )}">
							<p class="atv-ajuda" id="lcl-f-endereco-ajuda">A busca do Google Maps está desligada: o endereço fica como texto.</p>`
					}
					<p class="atv-endereco-campo__escolhido" id="lcl-f-endereco-escolhido" hidden></p>
				</div>
				<div class="lcl-form__bloco">
					<div class="lcl-form__titulo">
						<span class="label" id="lcl-f-contatos-rotulo">Contatos</span>
						<button type="button" class="btn-sm-ghost" data-adicionar-contato>${icone(
							"plus"
						)} Adicionar contato</button>
					</div>
					<div class="lcl-contatos" id="lcl-f-contatos" role="group" aria-labelledby="lcl-f-contatos-rotulo">${(
						l.contatos || []
					)
						.map(linhaContato)
						.join("")}</div>
					<p class="atv-ajuda">Pessoa e função são opcionais. Cada contato precisa de telefone ou e-mail.</p>
				</div>
				<div class="grid gap-2">
					<label class="label" for="lcl-f-info">Informações adicionais</label>
					<textarea id="lcl-f-info" class="textarea" rows="3" maxlength="4000" placeholder="Horários, regras do local, o que levar, como reservar">${esc(
						l.informacoes
					)}</textarea>
				</div>
			</section>
			<footer>
				<button type="button" class="btn-outline" data-fechar>Cancelar</button>
				<button type="button" class="btn-primary" data-salvar>${icone("check")} Salvar local</button>
			</footer>
			<button type="button" class="btn-icon-ghost lcl-dlg__fechar" aria-label="Fechar" data-fechar>${icone(
				"x"
			)}</button>
		</div>`;
		return dlg;
	}

	function abrir({ local = null, google = false, aviso = () => {} } = {}) {
		const anterior = $(".lcl-dlg");
		if (anterior) anterior.remove();
		const dlg = montarDialogo({ local, google });
		document.body.appendChild(dlg);

		const e = (local && local.endereco) || {};
		let lugar = e.place_id ? { ...e } : null;
		let endereco = lugar ? { ...lugar } : { texto: e.texto || "" };
		const campo = $("#lcl-f-endereco", dlg);
		const escolhido = $("#lcl-f-endereco-escolhido", dlg);

		function mostrarEscolhido() {
			const noMapa = !!(
				endereco.place_id &&
				endereco.lat !== null &&
				endereco.lat !== undefined
			);
			escolhido.hidden = !noMapa;
			escolhido.innerHTML = noMapa
				? `${icone("map-pin-check")}<span>No mapa${
						endereco.cidade
							? ` · ${esc(
									[endereco.cidade, endereco.uf].filter(Boolean).join(" - ")
							  )}`
							: ""
				  }.</span>`
				: "";
		}
		const doTexto = (texto) =>
			lugar && lugar.texto === texto
				? { ...lugar }
				: { texto, cidade: "", uf: "", place_id: "" };

		const busca =
			google && window.GrisEndereco
				? window.GrisEndereco.montar({
						campo,
						lista: $("#lcl-f-endereco-lista", dlg),
						rolavel: dlg,
						caixa: dlg.firstElementChild,
						google: true,
						locais: false,
						aviso,
						aoDigitar(texto) {
							endereco = doTexto(texto);
							mostrarEscolhido();
						},
						aoEscolher(l) {
							lugar = {
								texto: l.texto,
								cidade: l.cidade,
								uf: l.uf,
								place_id: l.place_id,
								lat: l.lat,
								lng: l.lng,
							};
							endereco = { ...lugar };
							const nome = $("#lcl-f-nome", dlg);
							if (!nome.value.trim() && l.nome) nome.value = l.nome.slice(0, 140);
							mostrarEscolhido();
						},
				  })
				: null;
		mostrarEscolhido();

		const contatos = $("#lcl-f-contatos", dlg);
		if (!contatos.children.length) contatos.insertAdjacentHTML("beforeend", linhaContato());

		function lerContatos() {
			return $$("[data-contato]", contatos)
				.map((f) => {
					const c = {};
					$$("[data-c]", f).forEach((i) => (c[i.dataset.c] = i.value.trim()));
					return c;
				})
				.filter((c) => c.pessoa || c.funcao || c.telefone || c.email);
		}

		// Ajuda imediata; quem decide é o servidor.
		function marcarContatosIncompletos() {
			let primeiro = null;
			$$("[data-contato]", contatos).forEach((f) => {
				const v = (k) => $(`[data-c="${k}"]`, f).value.trim();
				const algo = v("pessoa") || v("funcao") || v("telefone") || v("email");
				const falta = algo && !v("telefone") && !v("email");
				f.classList.toggle("lcl-contato--erro", !!falta);
				$$('[data-c="telefone"], [data-c="email"]', f).forEach((i) =>
					i.setAttribute("aria-invalid", String(!!falta))
				);
				if (falta && !primeiro) primeiro = $('[data-c="telefone"]', f);
			});
			return primeiro;
		}

		async function enviar(botao) {
			if (busca) busca.fechar();
			const nome = $("#lcl-f-nome", dlg);
			if (!nome.value.trim()) {
				nome.setAttribute("aria-invalid", "true");
				nome.focus();
				return aviso("error", "Dê um nome ao local.");
			}
			const incompleto = marcarContatosIncompletos();
			if (incompleto) {
				incompleto.focus();
				return aviso("error", "Cada contato precisa de telefone ou e-mail.");
			}
			const texto = campo.value.trim();
			if (endereco.texto !== texto) endereco = doTexto(texto);
			const tipo = $("[data-tipo][aria-pressed=true]", dlg);
			botao.disabled = true;
			const r = await salvar(
				{
					name: (local && local.name) || "",
					nome: nome.value.trim(),
					tipo: tipo ? tipo.dataset.tipo : "",
					endereco,
					informacoes: $("#lcl-f-info", dlg).value.trim(),
					contatos: lerContatos(),
				},
				local && local.versao
			);
			botao.disabled = false;
			if (!r || !r.ok) {
				if (r && r.campo === "nome") {
					nome.setAttribute("aria-invalid", "true");
					nome.focus();
				}
				return aviso("error", (r && r.mensagem) || "Não foi possível salvar.");
			}
			try {
				sessionStorage.setItem("lcl-salvo", local ? "editado" : "novo");
			} catch (_) {
				/* sem sessionStorage: só não mostra o aviso */
			}
			window.location.href = r.url;
		}

		dlg.addEventListener("click", (ev) => {
			if (ev.target === dlg || ev.target.closest("[data-fechar]")) return dlg.close();
			const tipo = ev.target.closest("[data-tipo]");
			if (tipo) {
				const ligado = tipo.getAttribute("aria-pressed") !== "true";
				$$("[data-tipo]", dlg).forEach((b) =>
					b.setAttribute("aria-pressed", String(b === tipo && ligado))
				);
				return;
			}
			if (ev.target.closest("[data-adicionar-contato]")) {
				contatos.insertAdjacentHTML("beforeend", linhaContato());
				const novo = contatos.lastElementChild;
				novo.scrollIntoView({ block: "nearest" });
				$("input", novo).focus();
				return;
			}
			const remover = ev.target.closest("[data-remover-contato]");
			if (remover) {
				remover.closest("[data-contato]").remove();
				return;
			}
			const salvarBtn = ev.target.closest("[data-salvar]");
			if (salvarBtn) enviar(salvarBtn);
		});
		dlg.addEventListener("input", (ev) => {
			if (ev.target.id === "lcl-f-nome") ev.target.removeAttribute("aria-invalid");
			if (ev.target.closest("[data-contato].lcl-contato--erro")) marcarContatosIncompletos();
		});
		// Esc com a lista de sugestões aberta fecha só ela.
		dlg.addEventListener("cancel", (ev) => {
			if (busca && busca.aberta()) {
				ev.preventDefault();
				busca.fechar();
				campo.focus();
			}
		});
		dlg.addEventListener("close", () => {
			if (busca) busca.fechar();
			setTimeout(() => dlg.remove(), 250);
		});
		dlg.showModal();
		setTimeout(() => $("#lcl-f-nome", dlg).focus(), 40);
	}

	window.GrisFormLocal = { abrir };
})();
