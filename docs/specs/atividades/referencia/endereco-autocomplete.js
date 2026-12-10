/* eslint-disable */
/* Referência (fase 1, retirada do /calendario na revisão do PR #211): autocomplete de endereço
   para o formulário "Editar dados gerais" da página da atividade (fase 2). Trechos do index.js do
   /calendario: dependem de $, $$, esc, icone, aviso, estado.rascunho e dlg daquele arquivo.
   Também lá: abrirForm preenchia os campos, lerForm lia (texto mudado = só texto), paraOServidor
   mandava endereco/coordenadores/descricao/ponto_de_encontro/tem_*, e o cancel do diálogo fechava
   primeiro a lista. Arquivo temporário: some com docs/specs/atividades na fase 9. */

// GET para os proxies do Maps (whitelist só aceita GET): mesma forma de resposta do `chamar`.
async function consultar(metodo, params) {
	let resposta;
	try {
		resposta = await fetch(`${API}${metodo}?${new URLSearchParams(params)}`, {
			headers: { "X-Requested-With": "XMLHttpRequest" },
			credentials: "same-origin",
		});
	} catch (_) {
		return { ok: false, erro: "Sem conexão. Confira a internet e tente de novo." };
	}
	let json = null;
	try {
		json = await resposta.json();
	} catch (_) {
		/* resposta sem JSON: fica a mensagem genérica */
	}
	if (!resposta.ok) return { ok: false, erro: mensagemDoErro(json, resposta.status) };
	return { ok: true, dados: json ? json.message : null };
}

const enderecoVazio = (texto = "") => ({
	texto,
	cidade: "",
	uf: "",
	place_id: "",
	lat: null,
	lng: null,
});

/* ---- endereço: sugestões do Google pelo proxy do servidor ---- */

const campoEndereco = $("#cal-f-endereco");
const listaEnderecos = $("#cal-f-endereco-lista");
const novaSessao = () =>
	window.crypto && crypto.randomUUID
		? crypto.randomUUID()
		: `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
let sessaoMaps = novaSessao(),
	esperaEndereco,
	pedidoEndereco = 0;

function mostrarEnderecoEscolhido() {
	const alvo = $("#cal-f-endereco-escolhido");
	const e = estado.rascunho && estado.rascunho.endereco;
	const noMapa = e && e.place_id && e.lat !== null;
	alvo.hidden = !noMapa;
	alvo.innerHTML = noMapa
		? `${icone("map-pin-check")}<span>No mapa${
				e.cidade ? ` · ${esc([e.cidade, e.uf].filter(Boolean).join(" – "))}` : ""
		  }. A distância da sede é calculada ao salvar.</span>`
		: "";
}

// Abre embaixo do campo; sem espaço embaixo e com mais em cima, abre em cima.
function posicionarSugestoes() {
	const r = campoEndereco.getBoundingClientRect();
	const abaixo = window.innerHeight - r.bottom - 12;
	const acima = r.top - 12;
	const emCima = abaixo < 200 && acima > abaixo;
	const altura = Math.min(288, emCima ? acima : abaixo);
	Object.assign(listaEnderecos.style, {
		top: emCima ? "auto" : `${r.bottom + 4}px`,
		bottom: emCima ? `${window.innerHeight - r.top + 4}px` : "auto",
		left: `${r.left}px`,
		width: `${r.width}px`,
		maxHeight: `${Math.max(altura, 120)}px`,
	});
}

function abrirSugestoes(html) {
	listaEnderecos.innerHTML = html;
	posicionarSugestoes();
	if (!listaEnderecos.matches(":popover-open")) listaEnderecos.showPopover();
	campoEndereco.setAttribute("aria-expanded", "true");
}

function fecharSugestoes() {
	if (listaEnderecos && listaEnderecos.matches(":popover-open")) listaEnderecos.hidePopover();
	if (campoEndereco) campoEndereco.setAttribute("aria-expanded", "false");
}

async function sugerirEnderecos(texto) {
	const meu = ++pedidoEndereco;
	abrirSugestoes(`<p class="cal-nada">Buscando…</p>`);
	const r = await consultar("gris.api.atividades.mapas.sugerir_enderecos", {
		texto,
		sessao: sessaoMaps,
	});
	if (meu !== pedidoEndereco) return;
	const dados = r.ok ? r.dados : null;
	if (!dados || !dados.ok) {
		const erro = (dados && dados.erro) || r.erro || "Não foi possível buscar agora.";
		return abrirSugestoes(
			`<p class="cal-nada">${esc(erro)} O texto digitado fica como endereço.</p>`
		);
	}
	if (!dados.sugestoes.length)
		return abrirSugestoes(
			`<p class="cal-nada">Nada encontrado. O texto digitado fica como endereço.</p>`
		);
	abrirSugestoes(
		dados.sugestoes
			.map(
				(s) =>
					`<button type="button" class="cal-sugestao" role="option" data-lugar="${esc(
						s.place_id
					)}">${icone("map-pin")}<span><b>${esc(s.titulo)}</b><small>${esc(
						s.detalhe
					)}</small></span></button>`
			)
			.join("") + `<p class="cal-sugestoes__google">powered by Google</p>`
	);
}

async function escolherLugar(placeId) {
	fecharSugestoes();
	campoEndereco.disabled = true;
	const r = await consultar("gris.api.atividades.mapas.detalhar_endereco", {
		place_id: placeId,
		sessao: sessaoMaps,
	});
	campoEndereco.disabled = false;
	sessaoMaps = novaSessao(); // a sessão do Google termina no detalhe
	const dados = r.ok ? r.dados : null;
	if (!dados || !dados.ok) {
		campoEndereco.focus();
		return aviso("error", (dados && dados.erro) || r.erro);
	}
	const l = dados.lugar;
	estado.rascunho.endereco = {
		texto: l.endereco,
		cidade: l.cidade,
		uf: l.uf,
		place_id: l.place_id,
		lat: l.latitude,
		lng: l.longitude,
	};
	campoEndereco.value = l.endereco;
	const local = $("#cal-f-local");
	if (!local.value.trim() && l.nome) local.value = l.nome.slice(0, 140);
	mostrarEnderecoEscolhido();
	campoEndereco.focus();
}

if (listaEnderecos) {
	campoEndereco.addEventListener("input", () => {
		clearTimeout(esperaEndereco);
		if (estado.rascunho) {
			estado.rascunho.endereco = enderecoVazio(campoEndereco.value.trim());
			mostrarEnderecoEscolhido();
		}
		const texto = campoEndereco.value.trim();
		if (texto.length < 3) {
			pedidoEndereco++;
			return fecharSugestoes();
		}
		esperaEndereco = setTimeout(() => sugerirEnderecos(texto), 300);
	});
	campoEndereco.addEventListener("keydown", (ev) => {
		if (ev.key === "ArrowDown" && listaEnderecos.matches(":popover-open")) {
			const primeiro = $(".cal-sugestao", listaEnderecos);
			if (primeiro) {
				ev.preventDefault();
				primeiro.focus();
			}
		}
	});
	listaEnderecos.addEventListener("keydown", (ev) => {
		const itens = $$(".cal-sugestao", listaEnderecos);
		const i = itens.indexOf(document.activeElement);
		if (ev.key === "ArrowDown" && i < itens.length - 1) {
			ev.preventDefault();
			itens[i + 1].focus();
		} else if (ev.key === "ArrowUp") {
			ev.preventDefault();
			(i > 0 ? itens[i - 1] : campoEndereco).focus();
		}
	});
	listaEnderecos.addEventListener("click", (ev) => {
		const item = ev.target.closest("[data-lugar]");
		if (item) escolherLugar(item.dataset.lugar);
	});
	document.addEventListener("pointerdown", (ev) => {
		if (!ev.target.closest("#cal-f-endereco-lista, #cal-f-endereco")) fecharSugestoes();
	});
	// Rolar o diálogo leva a lista junto com o campo; fora da área visível, ela fecha.
	dlg.addEventListener(
		"scroll",
		() => {
			if (!listaEnderecos.matches(":popover-open")) return;
			// O <dialog> mede 0 de altura: a área visível é a da caixa.
			const caixa = $(".cal-dlg__caixa", dlg).getBoundingClientRect();
			const campo = campoEndereco.getBoundingClientRect();
			if (campo.bottom < caixa.top || campo.top > caixa.bottom) fecharSugestoes();
			else posicionarSugestoes();
		},
		true
	);
	window.addEventListener("resize", fecharSugestoes);
	dlg.addEventListener("close", fecharSugestoes);
}
