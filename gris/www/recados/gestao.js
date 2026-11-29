// Gestão do mural de recados: lista, ordem, dialog de cadastro e configurações.
(function () {
	const raiz = document.querySelector(".ger-recados");
	if (!raiz) return;

	const API = "gris.api.recados.gestao";
	const OPCOES = lerJson(raiz.dataset.opcoes, {});
	const CATEGORIAS = {};
	(OPCOES.categorias || []).forEach((c) => (CATEGORIAS[c.nome] = c));

	const dialogRecado = document.getElementById("dialog-recado");
	const dialogExclusao = document.getElementById("dialog-excluir-recado");

	let recados = lerJson(raiz.dataset.recados, []);
	let configuracoes = lerJson(raiz.dataset.configuracoes, { grupos: [] });
	let filtro = "ativos";
	let busca = "";

	// Estado do dialog
	let publicosDoFormulario = [];
	let imagemDoFormulario = null;
	let anexoDoFormulario = null;
	let editor = null;
	let editorPronto = null;
	let conteudoPendente = "";

	const SITUACOES = {
		rascunho: { rotulo: "Rascunho", classe: "badge-outline", icone: "pencil-line" },
		agendado: { rotulo: "Agendado", classe: "badge-secondary", icone: "clock" },
		no_ar: { rotulo: "No ar", classe: "badge", icone: "radio" },
		expirado: { rotulo: "Expirado", classe: "badge-outline", icone: "calendar-x" },
		arquivado: { rotulo: "Arquivado", classe: "badge-outline", icone: "archive" },
	};

	const FILTROS = {
		ativos: (r) => ["rascunho", "agendado", "no_ar"].includes(r.situacao),
		no_ar: (r) => r.situacao === "no_ar",
		agendado: (r) => r.situacao === "agendado",
		rascunho: (r) => r.situacao === "rascunho",
		encerrados: (r) => ["expirado", "arquivado"].includes(r.situacao),
	};

	// ------------------------------------------------------------------
	// Utilitários
	// ------------------------------------------------------------------

	function lerJson(texto, padrao) {
		try {
			return JSON.parse(texto || "null") || padrao;
		} catch (e) {
			return padrao;
		}
	}

	function escapeHtml(valor) {
		return String(valor == null ? "" : valor)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function icone(nome, tamanho) {
		const seguro = String(nome || "").replace(/[^a-z0-9-]/g, "");
		return `<svg class="ds-lucide ds-lucide--${
			tamanho || "sm"
		}" aria-hidden="true" focusable="false" viewBox="0 0 24 24"><use href="/assets/gris/design_system/icons/lucide/sprite.svg#${seguro}" /></svg>`;
	}

	function textoSimples(html) {
		const doc = new DOMParser().parseFromString(String(html == null ? "" : html), "text/html");
		return (doc.body.textContent || "").trim();
	}

	function semAcento(texto) {
		return String(texto || "")
			.normalize("NFD")
			.replace(/[̀-ͯ]/g, "")
			.toLowerCase();
	}

	function toast(categoria, titulo) {
		document.dispatchEvent(
			new CustomEvent("basecoat:toast", {
				detail: { config: { category: categoria, title: titulo, duration: 4500 } },
			})
		);
	}

	function dataHoraBR(valor) {
		const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(String(valor || ""));
		if (!m) return "";
		const data = `${m[3]}/${m[2]}/${m[1]}`;
		return m[4] && !(m[4] === "00" && m[5] === "00") ? `${data} ${m[4]}:${m[5]}` : data;
	}

	function paraDatepicker(valor) {
		// O datepicker com hora usa `aaaa-mm-ddTHH:MM`; o servidor manda `aaaa-mm-dd HH:MM:SS`.
		const m = /^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(String(valor || ""));
		if (!m) return "";
		return m[2] ? `${m[1]}T${m[2]}` : m[1];
	}

	function definirValor(id, valor) {
		// Select e datepicker expõem `value` na raiz; escrever no hidden não atualizaria o rótulo.
		const elemento = document.getElementById(id);
		if (elemento) elemento.value = valor == null ? "" : String(valor);
	}

	function valorDoSelect(id) {
		const elemento = document.getElementById(id);
		if (!elemento) return "";
		const hidden = elemento.querySelector('input[type="hidden"]');
		return hidden ? hidden.value : "";
	}

	function valorDaData(id) {
		const elemento = document.getElementById(id);
		return (elemento && elemento.value) || "";
	}

	function switchDe(id) {
		const rotulo = document.getElementById(id);
		return rotulo ? rotulo.querySelector('input[type="checkbox"]') : null;
	}

	function urlSegura(arquivo) {
		const url = String(arquivo || "");
		return /^(\/|https?:\/\/)/.test(url) ? url : "";
	}

	function nomeDoArquivo(arquivo) {
		const nome = String(arquivo || "")
			.split("/")
			.pop();
		try {
			return decodeURIComponent(nome);
		} catch (e) {
			return nome;
		}
	}

	// `frappe.call` no portal engole a mensagem do `frappe.throw`, e é ela que diz
	// por que a gravação foi recusada.
	async function chamar(metodo, args) {
		const resposta = await fetch(`/api/method/${API}.${metodo}`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				Accept: "application/json",
				"X-Frappe-CSRF-Token": frappe.csrf_token || "",
			},
			credentials: "same-origin",
			body: JSON.stringify(args || {}),
		});
		const json = await resposta.json().catch(() => ({}));
		if (!resposta.ok) {
			let mensagem = "Não foi possível salvar.";
			try {
				const lista = JSON.parse(json._server_messages || "[]");
				if (lista.length) mensagem = JSON.parse(lista[0]).message;
			} catch (e) {
				/* fica a mensagem genérica */
			}
			throw new Error(textoSimples(mensagem));
		}
		return json.message;
	}

	function porName(name) {
		return recados.find((r) => r.name === name) || null;
	}

	function descreverPublico(linha) {
		if (linha.tipo === "Papel") return `Papel: ${linha.papel}`;
		const recorte = linha.secao || linha.ramo;
		return recorte ? `${linha.tipo} · ${recorte}` : linha.tipo;
	}

	// ------------------------------------------------------------------
	// Lista
	// ------------------------------------------------------------------

	function selos(recado) {
		const s = SITUACOES[recado.situacao] || SITUACOES.rascunho;
		const lista = [`<span class="${s.classe}">${icone(s.icone, "xs")} ${s.rotulo}</span>`];
		const categoria = recado.categoria && CATEGORIAS[recado.categoria];
		if (categoria) {
			lista.push(
				`<span class="badge recado-selo recado-selo--${escapeHtml(categoria.cor)}">${icone(
					categoria.icone,
					"xs"
				)} ${escapeHtml(categoria.nome)}</span>`
			);
		}
		if (recado.whatsapp_enviado_em) {
			lista.push(
				`<span class="badge-outline" title="${escapeHtml(
					recado.whatsapp_resumo || ""
				)}">${icone("message-circle", "xs")} Enviado</span>`
			);
		}
		return lista.join("");
	}

	function detalhes(recado) {
		const partes = [];
		const publicos = (recado.publicos || []).map(descreverPublico);
		if (recado.para_todos) publicos.unshift("Para todos");
		partes.push(publicos.length ? publicos.join(", ") : "Sem público");
		if (recado.publicar_em) {
			partes.push(
				`${recado.situacao === "agendado" ? "aparece em" : "desde"} ${dataHoraBR(
					recado.publicar_em
				)}`
			);
		}
		if (recado.expira_em) partes.push(`sai em ${dataHoraBR(recado.expira_em)}`);
		return partes.map(escapeHtml).join(" · ");
	}

	function acoesDeSituacao(recado) {
		const name = escapeHtml(recado.name);
		const botoes = [];
		if (recado.status !== "Publicado") {
			botoes.push(
				`<button type="button" class="btn-sm-ghost" data-acao="status" data-status="Publicado" data-name="${name}">${icone(
					"send",
					"xs"
				)}<span>Publicar</span></button>`
			);
		}
		if (recado.status !== "Arquivado") {
			botoes.push(
				`<button type="button" class="btn-sm-ghost" data-acao="status" data-status="Arquivado" data-name="${name}">${icone(
					"archive",
					"xs"
				)}<span>Arquivar</span></button>`
			);
		} else {
			botoes.push(
				`<button type="button" class="btn-sm-ghost" data-acao="status" data-status="Rascunho" data-name="${name}">${icone(
					"archive-restore",
					"xs"
				)}<span>Voltar a rascunho</span></button>`
			);
		}
		if (recado.whatsapp_enviado_em && recado.situacao === "no_ar") {
			botoes.push(
				`<button type="button" class="btn-sm-ghost" data-acao="reenviar" data-name="${name}">${icone(
					"repeat",
					"xs"
				)}<span>Reenviar</span></button>`
			);
		}
		return botoes.join("");
	}

	function renderizarLinha(recado, posicao, total) {
		const name = escapeHtml(recado.name);
		const subir = `<button type="button" class="btn-sm-ghost ger-recados__mover" data-acao="mover" data-direcao="-1" data-name="${name}" aria-label="Subir ${escapeHtml(
			recado.titulo
		)}" ${posicao === 0 ? "disabled" : ""}>${icone("arrow-up", "xs")}</button>`;
		const descer = `<button type="button" class="btn-sm-ghost ger-recados__mover" data-acao="mover" data-direcao="1" data-name="${name}" aria-label="Descer ${escapeHtml(
			recado.titulo
		)}" ${posicao === total - 1 ? "disabled" : ""}>${icone("arrow-down", "xs")}</button>`;
		const fixar = recado.fixado
			? `${icone("pin-off", "xs")}<span>Desafixar</span>`
			: `${icone("pin", "xs")}<span>Fixar</span>`;

		return `<li class="ger-recados__linha" data-name="${name}">
			<div class="ger-recados__ordem">${subir}${descer}</div>
			<div class="ger-recados__info">
				<p class="ger-recados__titulo">${escapeHtml(recado.titulo)}</p>
				<p class="ger-recados__meta">${detalhes(recado)}</p>
				<div class="ger-recados__selos">${selos(recado)}</div>
			</div>
			<div class="ger-recados__acoes">
				<button type="button" class="btn-sm-ghost" data-acao="fixar" data-name="${name}">${fixar}</button>
				${acoesDeSituacao(recado)}
				<button type="button" class="btn-sm-outline" data-acao="editar" data-name="${name}">${icone(
			"pencil",
			"xs"
		)}<span>Editar</span></button>
			</div>
		</li>`;
	}

	function filtrados() {
		const palavras = semAcento(busca).split(/\s+/).filter(Boolean);
		const teste = FILTROS[filtro] || FILTROS.ativos;
		return recados.filter((recado) => {
			if (!teste(recado)) return false;
			if (!palavras.length) return true;
			const alvo = semAcento([recado.titulo, recado.categoria].join(" "));
			return palavras.every((p) => alvo.includes(p));
		});
	}

	function plural(n) {
		return `${n} ${n === 1 ? "recado" : "recados"}`;
	}

	function renderizarGrupo(titulo, lista) {
		if (!lista.length) return "";
		return `<section class="ger-recados__grupo">
			<h2 class="ger-recados__grupo-titulo">${escapeHtml(titulo)} <span>${plural(
			lista.length
		)}</span></h2>
			<article class="card ger-recados__card">
				<ul class="ger-recados__linhas">${lista
					.map((r, i) => renderizarLinha(r, i, lista.length))
					.join("")}</ul>
			</article>
		</section>`;
	}

	function renderizar() {
		document.getElementById("recados-vazio").hidden = recados.length > 0;
		document.getElementById("recados-conteudo").hidden = recados.length === 0;
		if (!recados.length) return;

		const lista = filtrados();
		document.getElementById("recados-contagem").textContent = plural(lista.length);
		document.getElementById("recados-sem-resultado").hidden = lista.length > 0;
		// A ordem vem do servidor: fixados primeiro, depois a ordem manual, depois a data.
		document.getElementById("recados-lista").innerHTML =
			renderizarGrupo(
				"Fixados no topo",
				lista.filter((r) => r.fixado)
			) +
			renderizarGrupo(
				"Demais recados",
				lista.filter((r) => !r.fixado)
			);
	}

	function aplicarFiltro(novo) {
		filtro = novo;
		document.querySelectorAll(".ger-recados__filtro [data-filtro]").forEach((botao) => {
			const ativo = botao.dataset.filtro === novo;
			botao.setAttribute("aria-pressed", ativo ? "true" : "false");
			botao.classList.toggle("btn-sm-secondary", ativo);
			botao.classList.toggle("btn-sm-ghost", !ativo);
		});
		renderizar();
	}

	async function executar(botao, metodo, args, mensagem) {
		botao.disabled = true;
		try {
			const resultado = await chamar(metodo, args);
			recados = resultado.recados || recados;
			renderizar();
			if (mensagem) toast("success", mensagem);
			return resultado;
		} catch (erro) {
			toast("error", erro.message);
			botao.disabled = false;
			return null;
		}
	}

	function mover(botao) {
		const recado = porName(botao.dataset.name);
		if (!recado) return;
		// A ordem é a do grupo inteiro (fixados ou demais), não só a da tela filtrada.
		const grupo = recados.filter((r) => Boolean(r.fixado) === Boolean(recado.fixado));
		const de = grupo.indexOf(recado);
		const para = de + Number(botao.dataset.direcao);
		if (para < 0 || para >= grupo.length) return;
		[grupo[de], grupo[para]] = [grupo[para], grupo[de]];
		executar(botao, "reordenar", { nomes: JSON.stringify(grupo.map((r) => r.name)) });
	}

	const MENSAGENS_DE_STATUS = {
		Publicado: "Recado publicado.",
		Arquivado: "Recado arquivado.",
		Rascunho: "Recado voltou a rascunho.",
	};

	// ------------------------------------------------------------------
	// Editor de texto
	// ------------------------------------------------------------------

	function garantirEditor() {
		if (editorPronto) return editorPronto;
		const host = document.getElementById("recado-conteudo-editor");
		if (!host || !window.gris || !window.gris.editor) {
			editorPronto = Promise.resolve(null);
			return editorPronto;
		}
		editorPronto = window.gris.editor
			.create(host, { initialValue: conteudoPendente, height: "260px" })
			.then((instancia) => {
				editor = instancia;
				return instancia;
			})
			.catch(() => null);
		return editorPronto;
	}

	function definirConteudo(html) {
		conteudoPendente = html || "";
		garantirEditor().then((instancia) => {
			if (instancia) instancia.setHTML(conteudoPendente);
		});
	}

	function conteudoAtual() {
		return editor ? editor.getHTML() : conteudoPendente;
	}

	// ------------------------------------------------------------------
	// Dialog: públicos
	// ------------------------------------------------------------------

	function renderizarPublicos() {
		const alvo = document.getElementById("recado-publicos");
		if (!publicosDoFormulario.length) {
			alvo.innerHTML = `<li class="ger-recados__publico-vazio">Nenhum público escolhido.</li>`;
			return;
		}
		alvo.innerHTML = publicosDoFormulario
			.map(
				(linha, i) => `<li class="ger-recados__publico">
					<span>${escapeHtml(descreverPublico(linha))}</span>
					<button type="button" class="btn-sm-ghost" data-remover-publico="${i}" aria-label="Remover ${escapeHtml(
					descreverPublico(linha)
				)}">${icone("x", "xs")}</button>
				</li>`
			)
			.join("");
	}

	function atualizarCamposDoPublico(evento) {
		const doEvento = evento && evento.detail && evento.detail.value;
		const tipo = doEvento != null ? doEvento : valorDoSelect("publico-tipo");
		document.getElementById("publico-papel-campo").hidden = tipo !== "Papel";
		document.getElementById("publico-recorte").hidden = tipo === "Papel";
	}

	function adicionarPublico() {
		const tipo = valorDoSelect("publico-tipo");
		if (!tipo) {
			toast("error", "Escolha o público.");
			return;
		}
		const linha = { tipo, ramo: null, secao: null, papel: null };
		if (tipo === "Papel") {
			linha.papel = valorDoSelect("publico-papel");
			if (!linha.papel) {
				toast("error", "Escolha o papel.");
				return;
			}
		} else {
			linha.secao = valorDoSelect("publico-secao") || null;
			// Com seção, o ramo não muda nada: a seção tem prioridade.
			linha.ramo = linha.secao ? null : valorDoSelect("publico-ramo") || null;
		}
		const chave = JSON.stringify(linha);
		if (publicosDoFormulario.some((l) => JSON.stringify(l) === chave)) {
			toast("info", "Esse público já está na lista.");
			return;
		}
		publicosDoFormulario.push(linha);
		["publico-tipo", "publico-ramo", "publico-secao", "publico-papel"].forEach((id) =>
			definirValor(id, "")
		);
		atualizarCamposDoPublico();
		renderizarPublicos();
		limparPrevia();
	}

	// ------------------------------------------------------------------
	// Dialog: WhatsApp
	// ------------------------------------------------------------------

	function renderizarGruposDoRecado(escolhidos) {
		const alvo = document.getElementById("recado-grupos");
		const grupos = configuracoes.grupos || [];
		document.getElementById("recado-whatsapp-desligado").hidden = Boolean(
			configuracoes.whatsapp_habilitado
		);
		if (!grupos.length) {
			alvo.innerHTML = `<p class="ger-recados__dica">Nenhum grupo liberado. Escolha os grupos na aba Configurações.</p>`;
			return;
		}
		const marcados = new Set(escolhidos || []);
		alvo.innerHTML = grupos
			.map(
				(g) => `<label class="ger-recados__grupo-opcao">
					<input type="checkbox" class="input" value="${escapeHtml(g.grupo_jid)}" ${
					marcados.has(g.grupo_jid) ? "checked" : ""
				}>
					<span>${escapeHtml(g.rotulo)}</span>
				</label>`
			)
			.join("");
	}

	function gruposMarcados() {
		return Array.from(document.querySelectorAll("#recado-grupos input:checked")).map(
			(el) => el.value
		);
	}

	function limparPrevia() {
		document.getElementById("recado-previa").textContent = "";
	}

	async function previa(botao) {
		const alvo = document.getElementById("recado-previa");
		if (!publicosDoFormulario.length) {
			alvo.textContent = "Inclua um público para ver quem recebe.";
			return;
		}
		botao.disabled = true;
		alvo.textContent = "Contando…";
		try {
			const r = await chamar("previa_destinatarios", {
				payload: JSON.stringify({ publicos: publicosDoFormulario }),
			});
			const detalhe = Object.entries(r.por_tipo || {})
				.map(([tipo, n]) => `${tipo}: ${n}`)
				.join(", ");
			let texto = `${r.total} ${r.total === 1 ? "pessoa" : "pessoas"} com telefone${
				detalhe ? ` (${detalhe})` : ""
			}.`;
			if (r.acima_do_limite) {
				texto += ` Passa do limite de ${r.limite}: o envio individual não sai. Use um grupo.`;
			}
			alvo.textContent = texto;
		} catch (erro) {
			alvo.textContent = "";
			toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	}

	// ------------------------------------------------------------------
	// Dialog: arquivos
	// ------------------------------------------------------------------

	function mostrarArquivo(tipo, arquivo) {
		const alvo = document.getElementById(`recado-${tipo}-atual`);
		const url = urlSegura(arquivo);
		alvo.hidden = !url;
		alvo.innerHTML = url
			? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(
					nomeDoArquivo(arquivo)
			  )}</a> <button type="button" class="btn-sm-ghost" data-remover-arquivo="${tipo}">${icone(
					"x",
					"xs"
			  )}<span>Remover</span></button>`
			: "";
		const upload = document.getElementById(`recado-${tipo}-upload`);
		const mensagem = upload && upload.querySelector("[data-file-upload-message]");
		if (mensagem) mensagem.textContent = "";
	}

	// ------------------------------------------------------------------
	// Dialog: abrir e salvar
	// ------------------------------------------------------------------

	function abrirDialog(recado) {
		if (!dialogRecado) return;
		const edicao = Boolean(recado);
		const titulo = document.getElementById("dialog-recado-title");
		if (titulo) titulo.textContent = edicao ? "Editar recado" : "Novo recado";

		document.getElementById("recado-name").value = edicao ? recado.name : "";
		document.getElementById("recado-titulo").value = edicao ? recado.titulo : "";
		definirValor("recado-categoria", edicao ? recado.categoria : "");
		definirValor("recado-status", edicao ? recado.status : "Rascunho");
		definirValor("recado-publicar-em", edicao ? paraDatepicker(recado.publicar_em) : "");
		definirValor("recado-expira-em", edicao ? paraDatepicker(recado.expira_em) : "");
		switchDe("recado-fixado").checked = Boolean(edicao && recado.fixado);
		switchDe("recado-para-todos").checked = Boolean(edicao && recado.para_todos);
		switchDe("recado-individual").checked = Boolean(edicao && recado.enviar_individual);
		definirConteudo(edicao ? recado.conteudo : "");

		imagemDoFormulario = edicao ? recado.imagem : null;
		anexoDoFormulario = edicao ? recado.anexo : null;
		mostrarArquivo("imagem", imagemDoFormulario);
		mostrarArquivo("anexo", anexoDoFormulario);

		publicosDoFormulario = edicao
			? (recado.publicos || []).map((l) => ({
					tipo: l.tipo,
					ramo: l.ramo || null,
					secao: l.secao || null,
					papel: l.papel || null,
			  }))
			: [];
		renderizarPublicos();
		["publico-tipo", "publico-ramo", "publico-secao", "publico-papel"].forEach((id) =>
			definirValor(id, "")
		);
		atualizarCamposDoPublico();

		renderizarGruposDoRecado(edicao ? (recado.grupos || []).map((g) => g.grupo_jid) : []);
		limparPrevia();
		const info = document.getElementById("recado-envio-info");
		info.hidden = !(edicao && recado.whatsapp_enviado_em);
		info.textContent =
			edicao && recado.whatsapp_enviado_em
				? `Enviado em ${dataHoraBR(recado.whatsapp_enviado_em)}: ${
						recado.whatsapp_resumo || ""
				  }. Mudar o recado não manda de novo; use Reenviar na lista.`
				: "";

		document.getElementById("btn-excluir-recado").hidden = !edicao;
		dialogRecado.showModal();
	}

	async function salvar(botao) {
		const tituloRecado = document.getElementById("recado-titulo").value.trim();
		if (!tituloRecado) {
			toast("error", "Dê um título ao recado.");
			return;
		}
		const status = valorDoSelect("recado-status") || "Rascunho";
		const paraTodos = switchDe("recado-para-todos").checked;
		if (status === "Publicado" && !paraTodos && !publicosDoFormulario.length) {
			toast("error", "Diga quem vê o recado: marque Para todos ou inclua um público.");
			return;
		}
		const name = document.getElementById("recado-name").value;
		const dados = {
			name: name || null,
			titulo: tituloRecado,
			categoria: valorDoSelect("recado-categoria"),
			status,
			conteudo: conteudoAtual(),
			fixado: switchDe("recado-fixado").checked,
			publicar_em: valorDaData("recado-publicar-em"),
			expira_em: valorDaData("recado-expira-em"),
			imagem: imagemDoFormulario || "",
			anexo: anexoDoFormulario || "",
			para_todos: paraTodos,
			publicos: publicosDoFormulario,
			grupos: gruposMarcados(),
			enviar_individual: switchDe("recado-individual").checked,
		};

		botao.disabled = true;
		try {
			const resultado = await chamar("salvar_recado", { payload: JSON.stringify(dados) });
			recados = resultado.recados || recados;
			renderizar();
			dialogRecado.close();
			toast("success", name ? "Recado atualizado." : "Recado criado.");
		} catch (erro) {
			toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	}

	function pedirExclusao() {
		const recado = porName(document.getElementById("recado-name").value);
		if (!recado || !dialogExclusao) return;
		document.getElementById(
			"recado-exclusao-texto"
		).textContent = `"${recado.titulo}" sai do mural e é apagado. Não dá para desfazer. Para só tirar do mural, use Arquivar.`;
		dialogExclusao.showModal();
	}

	async function excluir(botao) {
		const name = document.getElementById("recado-name").value;
		if (!name) return;
		const resultado = await executar(botao, "excluir_recado", { name }, "Recado excluído.");
		if (resultado) {
			dialogExclusao.close();
			dialogRecado.close();
		}
		botao.disabled = false;
	}

	// ------------------------------------------------------------------
	// Configurações
	// ------------------------------------------------------------------

	let gruposDaConfig = (configuracoes.grupos || []).map((g) => ({ ...g }));

	function renderizarGruposDaConfig() {
		const alvo = document.getElementById("config-grupos");
		if (!gruposDaConfig.length) {
			alvo.innerHTML = `<li class="ger-recados__publico-vazio">Nenhum grupo liberado.</li>`;
			return;
		}
		alvo.innerHTML = gruposDaConfig
			.map(
				(g, i) => `<li class="ger-recados__publico">
					<span>${escapeHtml(g.rotulo)}</span>
					<button type="button" class="btn-sm-ghost" data-remover-grupo="${i}" aria-label="Remover ${escapeHtml(
					g.rotulo
				)}">${icone("x", "xs")}</button>
				</li>`
			)
			.join("");
	}

	async function buscarGrupos(botao) {
		const alvo = document.getElementById("config-grupos-disponiveis");
		botao.disabled = true;
		try {
			const r = await chamar("listar_grupos_disponiveis");
			if (!r.success) {
				toast("error", "Não foi possível falar com o WhatsApp agora.");
				return;
			}
			const liberados = new Set(gruposDaConfig.map((g) => g.grupo_jid));
			const novos = (r.grupos || []).filter((g) => !liberados.has(g.grupo_jid));
			alvo.hidden = false;
			alvo.innerHTML = novos.length
				? novos
						.map(
							(g) => `<label class="ger-recados__grupo-opcao">
								<input type="checkbox" class="input" data-rotulo="${escapeHtml(
									g.rotulo
								)}" value="${escapeHtml(g.grupo_jid)}">
								<span>${escapeHtml(g.rotulo)}</span>
							</label>`
						)
						.join("") +
				  `<button type="button" class="btn-sm-outline" id="btn-liberar-grupos">${icone(
						"plus",
						"xs"
				  )}<span>Liberar os marcados</span></button>`
				: `<p class="ger-recados__dica">Todos os grupos do número já estão liberados.</p>`;
		} catch (erro) {
			toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	}

	function liberarGruposMarcados() {
		const alvo = document.getElementById("config-grupos-disponiveis");
		alvo.querySelectorAll("input:checked").forEach((el) => {
			gruposDaConfig.push({ rotulo: el.dataset.rotulo, grupo_jid: el.value });
		});
		alvo.hidden = true;
		alvo.innerHTML = "";
		renderizarGruposDaConfig();
	}

	async function salvarConfiguracoes(botao) {
		const dados = {
			whatsapp_habilitado: switchDe("config-whatsapp").checked,
			limite_envio_individual: document.getElementById("config-limite").value,
			grupos: gruposDaConfig,
		};
		botao.disabled = true;
		try {
			const r = await chamar("salvar_configuracoes", { payload: JSON.stringify(dados) });
			configuracoes = r.configuracoes || configuracoes;
			gruposDaConfig = (configuracoes.grupos || []).map((g) => ({ ...g }));
			renderizarGruposDaConfig();
			toast("success", "Configurações salvas.");
		} catch (erro) {
			toast("error", erro.message);
		} finally {
			botao.disabled = false;
		}
	}

	// ------------------------------------------------------------------
	// Calendário por cima do dialog
	// ------------------------------------------------------------------
	// O dialog corta o popover do datepicker; ele vai para a top layer pela Popover API,
	// como em /administracao/transparencia.

	const MARGEM_DA_TELA = 8;
	const DISTANCIA_DO_CAMPO = 6;

	function posicionarCalendario(raizData, calendario) {
		const campo = raizData.querySelector(".datepicker-trigger").getBoundingClientRect();
		const altura = calendario.offsetHeight;
		const largura = calendario.offsetWidth;
		let topo = campo.bottom + DISTANCIA_DO_CAMPO;
		if (topo + altura > window.innerHeight - MARGEM_DA_TELA) {
			const acima = campo.top - DISTANCIA_DO_CAMPO - altura;
			topo =
				acima >= MARGEM_DA_TELA
					? acima
					: Math.max(MARGEM_DA_TELA, window.innerHeight - MARGEM_DA_TELA - altura);
		}
		const esquerda = Math.max(
			MARGEM_DA_TELA,
			Math.min(campo.left, window.innerWidth - MARGEM_DA_TELA - largura)
		);
		calendario.style.top = `${Math.round(topo)}px`;
		calendario.style.left = `${Math.round(esquerda)}px`;
	}

	function sobreporCalendario(raizData) {
		const calendario = raizData.querySelector(".datepicker-popover");
		if (!calendario || typeof calendario.showPopover !== "function") return;
		calendario.setAttribute("popover", "manual");
		const aberto = () => calendario.matches(":popover-open");
		new MutationObserver(() => {
			if (calendario.hidden) {
				if (aberto()) calendario.hidePopover();
			} else if (!aberto()) {
				calendario.showPopover();
				posicionarCalendario(raizData, calendario);
			}
		}).observe(calendario, { attributes: true, attributeFilter: ["hidden"] });
		const reposicionar = () => aberto() && posicionarCalendario(raizData, calendario);
		new ResizeObserver(reposicionar).observe(calendario);
		dialogRecado.addEventListener("scroll", reposicionar, true);
		window.addEventListener("resize", reposicionar);
	}

	if (dialogRecado) {
		dialogRecado.querySelectorAll("[data-datepicker]").forEach(sobreporCalendario);
		dialogRecado.addEventListener("close", () => {
			dialogRecado.querySelectorAll("[data-datepicker]").forEach((raizData) => {
				if (typeof raizData.close === "function") raizData.close();
			});
		});
	}

	// ------------------------------------------------------------------
	// Eventos
	// ------------------------------------------------------------------

	document.getElementById("publico-tipo")?.addEventListener("change", atualizarCamposDoPublico);

	document.addEventListener("gris:file-upload:success", function (evento) {
		const id = evento.target && evento.target.id;
		const arquivo = (evento.detail && evento.detail.files && evento.detail.files[0]) || null;
		if (!arquivo || !arquivo.file_url) return;
		if (id === "recado-imagem-upload") {
			imagemDoFormulario = arquivo.file_url;
			mostrarArquivo("imagem", imagemDoFormulario);
		} else if (id === "recado-anexo-upload") {
			anexoDoFormulario = arquivo.file_url;
			mostrarArquivo("anexo", anexoDoFormulario);
		}
	});

	document.getElementById("recados-busca")?.addEventListener("input", function (evento) {
		busca = evento.target.value;
		renderizar();
	});

	document.addEventListener("click", function (evento) {
		const alvo = evento.target;

		const cancelar = alvo.closest("[data-dialog-cancel]");
		if (cancelar) {
			document.getElementById(cancelar.dataset.dialogCancel)?.close();
			return;
		}

		const botaoFiltro = alvo.closest(".ger-recados__filtro [data-filtro]");
		if (botaoFiltro) {
			aplicarFiltro(botaoFiltro.dataset.filtro);
			return;
		}

		const removerPublico = alvo.closest("[data-remover-publico]");
		if (removerPublico) {
			publicosDoFormulario.splice(Number(removerPublico.dataset.removerPublico), 1);
			renderizarPublicos();
			limparPrevia();
			return;
		}

		const removerArquivo = alvo.closest("[data-remover-arquivo]");
		if (removerArquivo) {
			if (removerArquivo.dataset.removerArquivo === "imagem") imagemDoFormulario = null;
			else anexoDoFormulario = null;
			mostrarArquivo(removerArquivo.dataset.removerArquivo, null);
			return;
		}

		const removerGrupo = alvo.closest("[data-remover-grupo]");
		if (removerGrupo) {
			gruposDaConfig.splice(Number(removerGrupo.dataset.removerGrupo), 1);
			renderizarGruposDaConfig();
			return;
		}

		const acao = alvo.closest("[data-acao]");
		if (acao) {
			const tipo = acao.dataset.acao;
			if (tipo === "novo") abrirDialog(null);
			else if (tipo === "editar") abrirDialog(porName(acao.dataset.name));
			else if (tipo === "mover") mover(acao);
			else if (tipo === "fixar") {
				const recado = porName(acao.dataset.name);
				executar(
					acao,
					"alternar_fixado",
					{ name: acao.dataset.name },
					recado && recado.fixado ? "Recado desafixado." : "Recado fixado no topo."
				);
			} else if (tipo === "status") {
				executar(
					acao,
					"mudar_status",
					{ name: acao.dataset.name, status: acao.dataset.status },
					MENSAGENS_DE_STATUS[acao.dataset.status]
				);
			} else if (tipo === "reenviar") {
				executar(
					acao,
					"reenviar_whatsapp",
					{ name: acao.dataset.name },
					"Recado na fila do WhatsApp."
				);
			}
			return;
		}

		const botao = alvo.closest("button");
		if (!botao) return;
		if (botao.id === "btn-adicionar-publico") adicionarPublico();
		else if (botao.id === "btn-previa") previa(botao);
		else if (botao.id === "btn-salvar-recado") salvar(botao);
		else if (botao.id === "btn-excluir-recado") pedirExclusao();
		else if (botao.id === "btn-confirmar-exclusao") excluir(botao);
		else if (botao.id === "btn-buscar-grupos") buscarGrupos(botao);
		else if (botao.id === "btn-liberar-grupos") liberarGruposMarcados();
		else if (botao.id === "btn-salvar-config") salvarConfiguracoes(botao);
	});

	renderizar();
	renderizarGruposDaConfig();
	// O editor (Toast UI) carrega sob demanda; começa a carregar já para o dialog abrir pronto.
	if (window.gris && window.gris.editor) garantirEditor();
	else window.addEventListener("load", garantirEditor, { once: true });
})();
