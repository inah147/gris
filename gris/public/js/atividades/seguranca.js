/* Aba Segurança da página da atividade (plano de segurança).

   Montada pelo atividade.js, que passa as utilidades da página (chamadas ao servidor, diálogo,
   select do design system). Quem gere abre o plano por `abrir_plano` (POST: cria e semeia na
   primeira vez); quem só consulta lê por `ler_plano` e recebe sem os telefones pessoais.

   Gravação por bloco: campos soltos salvam sozinhos (ao sair do campo ou depois de uma pausa
   na digitação) e mostram "Salvo às 14:32" no cabeçalho do bloco; ações de linha (conferir,
   incluir, editar, excluir) gravam na hora e redesenham só o bloco delas. Todo texto do
   servidor entra por `esc`, que escapa também aspas (vai parar em atributos). */
(() => {
	if (window.GrisSeguranca) return;

	const M = "gris.api.atividades.seguranca.";
	const ICONE_DO_TIPO = {
		Hospital: "hospital",
		UPA: "siren",
		UBS: "stethoscope",
		Bombeiros: "flame",
		Delegacia: "landmark",
		Outro: "phone",
	};
	const URGENTE = new Set(["Hospital", "UPA"]);
	// Partes do plano na navegação. `blocos` são os cartões de cada uma (e as chaves das
	// pendências que o servidor devolve); o Resumo junta o que falta e o hospital de referência.
	const SECOES = [
		{ id: "resumo", titulo: "Resumo", icone: "layout-list", blocos: [] },
		{
			id: "servicos",
			titulo: "Serviços e hospital",
			icone: "hospital",
			blocos: ["servicos", "hospital"],
		},
		{ id: "riscos", titulo: "Riscos e ações", icone: "triangle-alert", blocos: ["riscos"] },
		{ id: "checklist", titulo: "Checklist", icone: "list-checks", blocos: ["checklist"] },
		{ id: "pessoas", titulo: "Pessoas", icone: "users", blocos: ["escotistas", "apoio"] },
		{ id: "transporte", titulo: "Transporte", icone: "bus", blocos: ["transporte"] },
		{ id: "visita", titulo: "Visita técnica", icone: "clipboard-check", blocos: ["visita"] },
	];
	const secaoDoBloco = (bloco) => (SECOES.find((s) => s.blocos.includes(bloco)) || SECOES[0]).id;
	function secaoDaUrl() {
		const pedida = new URL(window.location.href).searchParams.get("secao");
		return SECOES.some((s) => s.id === pedida) ? pedida : "resumo";
	}
	const ESPERA_DIGITACAO = 900;

	function criar(ctx) {
		const { esc, icone, $, $$, chamar, consultar, aviso, caixaAviso, cabecalho } = ctx;
		const { selectBasecoat, abrirPasso, dlg, passoDinamico, irParaAba, dados, atv } = ctx;
		const painel = $("#atv-seguranca");
		const podeGerir = !!dados.pode_gerir;
		const temParticipantes = (dados.abas || []).some((a) => a.chave === "participantes");
		const st = {
			carregado: false,
			carregando: false,
			plano: null,
			verFora: false,
			notaAberta: null,
			esperas: {},
			pendentes: {},
			// Última busca no Google: null | buscando | erro | aviso (com o texto).
			busca: null,
			// Parte do plano na tela (?secao=): uma por vez, como a pauta da assembleia.
			secao: secaoDaUrl(),
		};
		const temOpcao = (lista, valor) => Object.prototype.hasOwnProperty.call(lista, valor);
		const iconeDoTipo = (tipo) =>
			temOpcao(ICONE_DO_TIPO, tipo) ? ICONE_DO_TIPO[tipo] : "phone";
		const iniciais = (nome) =>
			String(nome || "?")
				.split(/\s+/)
				.filter(Boolean)
				.slice(0, 2)
				.map((p) => p[0])
				.join("")
				.toUpperCase();
		const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
		// Uma gravação por vez: a resposta de uma mais antiga não pode chegar depois e
		// redesenhar o plano com o valor velho de um campo recém-gravado.
		let fila = Promise.resolve();
		const gravar = (metodo, args) => {
			const vez = fila.then(() => chamar(metodo, args));
			fila = vez.catch(() => {});
			return vez;
		};

		/* ------------------------------------------------------------ carga */

		async function carregar(forcar = false) {
			if (!painel || st.carregando || (st.carregado && !forcar)) return;
			st.carregando = true;
			const r = podeGerir
				? await gravar(`${M}abrir_plano`, { atividade: atv.name })
				: await consultar(`${M}ler_plano`, { atividade: atv.name });
			st.carregando = false;
			if (!r.ok) {
				// Sessão vencida não volta tentando de novo: só recarregando a página.
				const recarregarPagina = r.tipo === "CSRFTokenError";
				painel.innerHTML = `<section class="card atv-card">
					<section class="empty atv-vazio seg-falha-carga" role="alert">
						<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-sad.png" alt="" class="empty-image empty-image--sm"></div>
						<h3>Não foi possível abrir o plano de segurança</h3>
						<p>${esc(r.erro)}</p>
						<div class="empty-actions"><button type="button" class="btn-outline" data-seg="${
							recarregarPagina ? "recarregar-pagina" : "recarregar"
						}">${icone("rotate-ccw")} ${
					recarregarPagina ? "Recarregar a página" : "Tentar de novo"
				}</button></div>
					</section>
				</section>`;
				return;
			}
			st.carregado = true;
			st.plano = podeGerir ? r.dados.plano : r.dados;
			desenhar();
		}

		// Resposta de gravação: guarda o plano novo e redesenha o que mudou.
		function aplicar(r, blocos = []) {
			if (!r.ok) {
				aviso("error", r.erro);
				return false;
			}
			if (r.dados && r.dados.ok === false) {
				const erros = r.dados.erros || {};
				const primeiro = Object.values(erros)[0] || r.dados.erro;
				if (primeiro) aviso("error", primeiro);
				return false;
			}
			st.plano = r.dados.plano;
			blocos.forEach(redesenhar);
			desenharSituacao();
			return true;
		}

		/* ------------------------------------------------------------ peças */

		const p = () => st.plano;

		function cabecalhoBloco(nome, { titulo, sub = "", nomeIcone, acoes = "", extra = "" }) {
			return `<header class="atv-card__cabeca seg-cabeca">
				<span class="atv-card__icone" aria-hidden="true">${icone(nomeIcone)}</span>
				<div>
					<h2 id="seg-titulo-${nome}">${titulo}</h2>
					${sub ? `<p>${sub}</p>` : ""}
				</div>
				<div class="atv-card__acoes seg-cabeca__acoes">
					<span class="seg-salvo" data-salvo="${nome}" aria-live="polite"></span>
					${extra}
					${acoes}
				</div>
			</header>`;
		}

		function bloco(nome, opcoes, corpo) {
			return `<section class="card atv-card seg-bloco" id="seg-${nome}" aria-labelledby="seg-titulo-${nome}">
				${cabecalhoBloco(nome, opcoes)}
				<div class="seg-corpo" id="seg-corpo-${nome}">${corpo}</div>
			</section>`;
		}

		const linkTel = (tel, texto, classe = "seg-tel") =>
			tel ? `<a class="${classe}" href="tel:${esc(tel)}">${esc(texto)}</a>` : esc(texto);

		const botaoLigar = (tel, nome) =>
			tel
				? `<a class="btn-icon-secondary seg-ligar" href="tel:${esc(
						tel
				  )}" aria-label="Ligar para ${esc(nome)}">${icone("phone")}</a>`
				: "";

		const campo = (
			id,
			rotulo,
			valor,
			{ tipo = "text", ajuda = "", max = 140, extra = "" } = {}
		) =>
			`<div class="grid gap-2 seg-campo">
				<label class="label" for="${id}">${rotulo}</label>
				<input type="${tipo}" id="${id}" class="input" maxlength="${max}" value="${esc(valor)}" ${extra}>
				${ajuda ? `<p class="seg-ajuda">${ajuda}</p>` : ""}
				<p class="seg-erro" data-erro-de="${id}" hidden></p>
			</div>`;

		/* ------------------------------------------------------------ topo */

		function emergencia() {
			const [samu, ...outros] = p().numeros_publicos;
			return `<div class="seg-emergencia">
				<a class="seg-samu" href="tel:${esc(samu.numero)}">${icone(
				"siren",
				"md"
			)}<span>Emergência: <b>${esc(samu.nome)} ${esc(samu.numero)}</b></span></a>
				<p class="seg-numeros">${outros
					.map(
						(n) =>
							`<a href="tel:${esc(n.numero)}">${esc(n.nome)} <b>${esc(
								n.numero
							)}</b></a>`
					)
					.join("")}</p>
			</div>`;
		}

		const botaoPdf = () =>
			`<a class="${podeGerir ? "btn-primary" : "btn-outline"} seg-pdf" href="${esc(
				p().pdf_url
			)}" download>${icone("file-down")} ${podeGerir ? "Exportar PDF" : "Baixar PDF"}</a>`;

		// Estado de cada parte na navegação: ok, pendente (com o que falta) ou neutro.
		function estadoDaSecao(s) {
			const plano = p();
			if (s.id === "resumo")
				return {
					estado: "neutro",
					sub: podeGerir ? "O que falta e o hospital" : "Hospital e PDF",
				};
			if (s.id === "visita") {
				const v = plano.visita;
				return {
					estado: "neutro",
					sub: v && v.existe ? `Visita de ${v.data_br}` : "Sem visita concluída",
				};
			}
			const faltam = (plano.pendencias || []).filter((f) => s.blocos.includes(f.bloco));
			if (podeGerir && faltam.length)
				return {
					estado: "pendente",
					sub:
						faltam[0].texto +
						(faltam.length > 1 ? ` e mais ${faltam.length - 1}` : ""),
				};
			const servicos = plano.servicos || [];
			const resumo = {
				servicos: plural(servicos.length, "serviço", "serviços"),
				riscos: plural(
					(plano.riscos || []).filter((r) => r.aplica).length,
					"risco",
					"riscos"
				),
				checklist: plural((plano.checklist || []).length, "pergunta", "perguntas"),
				pessoas: plural(
					(plano.escotistas && plano.escotistas.total) || 0,
					"escotista",
					"escotistas"
				),
				transporte: plano.transporte_contratado ? "Contratado" : "Próprio",
			}[s.id];
			return {
				estado: podeGerir ? "ok" : "neutro",
				sub: podeGerir ? `Pronto · ${resumo}` : resumo,
			};
		}

		function navegacao() {
			const contaveis = SECOES.filter((s) => s.id !== "resumo" && s.id !== "visita");
			const prontas = contaveis.filter((s) => estadoDaSecao(s).estado === "ok").length;
			const itens = SECOES.map((s) => {
				const { estado, sub } = estadoDaSecao(s);
				const marca =
					estado === "ok"
						? icone("circle-check-big")
						: estado === "pendente"
						? icone("circle-dashed")
						: icone(s.icone);
				return `<li><button type="button" class="seg-nav__item" data-seg="secao" data-secao="${
					s.id
				}" data-estado="${estado}"${s.id === st.secao ? ' aria-current="true"' : ""}>
					<span class="seg-nav__marca" aria-hidden="true">${marca}</span>
					<span class="seg-nav__texto"><span>${esc(s.titulo)}</span><small>${esc(sub)}</small></span>
					${estado === "pendente" ? `<span class="seg-oculto">, falta: ${esc(sub)}</span>` : ""}
				</button></li>`;
			}).join("");
			return `<p class="seg-nav__titulo">${
				podeGerir
					? `Plano · ${prontas} de ${contaveis.length} partes prontas`
					: "Plano de segurança"
			}</p>
				<ul class="seg-nav__lista">${itens}</ul>
				<div class="seg-nav__pdf">${botaoPdf()}</div>`;
		}

		function blocoResumo() {
			const plano = p();
			const faltam = podeGerir ? plano.pendencias || [] : [];
			const titulo = SECOES.reduce((m, s) => ({ ...m, [s.id]: s.titulo }), {});
			let corpo;
			if (!podeGerir) {
				corpo = `<p class="seg-resumo__texto">Plano preparado pela coordenação. Tenha à mão o hospital de referência e os telefones de quem acompanha.</p>`;
			} else if (faltam.length) {
				corpo = `<ul class="seg-faltam">${faltam
					.map(
						(f) =>
							`<li><button type="button" class="seg-faltam__item" data-seg="ir" data-bloco="${esc(
								f.bloco
							)}">${icone("circle-dashed")}<span><b>${esc(
								f.texto.charAt(0).toUpperCase() + f.texto.slice(1)
							)}</b><small>${esc(
								titulo[secaoDoBloco(f.bloco)]
							)}</small></span>${icone("chevron-right")}</button></li>`
					)
					.join("")}</ul>`;
			} else {
				corpo = `<div class="atv-aviso seg-aviso--ok">${icone(
					"circle-check-big"
				)}<div><b>Plano completo.</b> Exporte o PDF e anexe a programação, as fichas médicas e as autorizações.</div></div>`;
			}
			const h = plano.hospital;
			const hospital = h
				? `<div class="seg-resumo__hospital">
					<p class="seg-resumo__rotulo">Hospital de referência</p>
					<div class="seg-hospital__texto">
						${tile(h.tipo)}
						<span><b>${esc(h.nome)}${seloNatureza(h)}</b><small>${esc(
						[h.rota_texto ? `${h.rota_texto} de carro` : "", h.telefone]
							.filter(Boolean)
							.join(" · ")
				  )}</small></span>
						${botaoLigar(h.tel, h.nome)}
					</div>
					${
						h.rota_url
							? `<div class="atv-links"><a class="btn-sm-outline" href="${esc(
									h.rota_url
							  )}" target="_blank" rel="noopener noreferrer">${icone(
									"route"
							  )} Abrir rota no Maps</a></div>`
							: ""
					}
				</div>`
				: "";
			return bloco(
				"resumo",
				{
					titulo: podeGerir
						? faltam.length
							? `Faltam ${plural(
									faltam.length,
									"item",
									"itens"
							  )} para fechar o plano`
							: "Plano completo"
						: "Plano de segurança",
					sub: podeGerir ? "Toque num item para ir direto a ele." : "",
					nomeIcone: "layout-list",
				},
				`${corpo}${hospital}<div class="seg-resumo__pdf">${botaoPdf()}</div>`
			);
		}

		function conteudoDaSecao() {
			const i = SECOES.findIndex((s) => s.id === st.secao);
			const s = SECOES[i];
			const corpo =
				s.id === "resumo" ? blocoResumo() : s.blocos.map((b) => BLOCOS[b]()).join("");
			const proxima = SECOES[i + 1];
			return `${corpo || `<p class="atv-vazio-texto">Nada nesta parte.</p>`}${
				proxima
					? `<div class="seg-proxima"><button type="button" class="btn-outline" data-seg="secao" data-secao="${
							proxima.id
					  }">Próxima: ${esc(proxima.titulo)} ${icone("arrow-right")}</button></div>`
					: ""
			}`;
		}

		function trocarSecao(id, { foco = true } = {}) {
			if (!SECOES.some((s) => s.id === id)) return;
			st.secao = id;
			const url = new URL(window.location.href);
			if (id === "resumo") url.searchParams.delete("secao");
			else url.searchParams.set("secao", id);
			window.history.replaceState(null, "", url);
			desenharNavegacao();
			const conteudo = $("#seg-conteudo");
			if (!conteudo) return;
			conteudo.innerHTML = conteudoDaSecao();
			conteudo.setAttribute("aria-label", SECOES.find((s) => s.id === id).titulo);
			// Volta ao começo da parte se a pessoa já tinha rolado além dele.
			const layout = $(".seg-layout");
			const topo = parseFloat(getComputedStyle(painel).getPropertyValue("--seg-topo")) || 0;
			const faixa = $(".seg-nav");
			const presa =
				faixa && getComputedStyle(faixa).position === "sticky" && faixa.offsetHeight < 120;
			const folga = topo + (presa ? faixa.offsetHeight : 0) + 8;
			if (layout && layout.getBoundingClientRect().top < folga)
				window.scrollTo({
					top: window.scrollY + layout.getBoundingClientRect().top - topo - 8,
				});
			const atual = $(".seg-nav__item[aria-current]");
			if (atual) atual.scrollIntoView({ block: "nearest", inline: "center" });
			if (foco) conteudo.focus({ preventScroll: true });
		}

		function desenharNavegacao() {
			const nav = $("#seg-nav");
			if (nav) nav.innerHTML = navegacao();
		}

		function desenharSituacao() {
			desenharNavegacao();
			if (st.secao === "resumo") redesenhar("resumo");
		}

		/* ------------------------------------------------------------ serviços */

		function celConferido(s) {
			if (!podeGerir)
				return s.conferido
					? `<span class="seg-conferido">${icone("badge-check")}Conferido</span>`
					: `<span class="atv-mudo">Não conferido</span>`;
			return s.conferido
				? `<button type="button" class="seg-conferido seg-conferido--botao" data-seg="conferir" data-linha="${esc(
						s.name
				  )}" data-valor="0" aria-pressed="true" title="Conferido em ${esc(
						s.conferido_em
				  )}. Toque para desmarcar.">${icone("badge-check")}Conferido</button>`
				: `<button type="button" class="btn-sm-ghost" data-seg="conferir" data-linha="${esc(
						s.name
				  )}" data-valor="1" aria-pressed="false">${icone(
						"check"
				  )} Marcar conferido</button>`;
		}

		const acoesDoServico = (s) =>
			podeGerir
				? `<span class="seg-acoes">
					<button type="button" class="btn-icon-ghost" data-seg="editar-servico" data-linha="${esc(
						s.name
					)}" aria-label="Editar ${esc(s.nome)}" data-tooltip="Editar">${icone(
						"pencil"
				  )}</button>
					<button type="button" class="btn-icon-ghost" data-seg="excluir-servico" data-linha="${esc(
						s.name
					)}" aria-label="Excluir ${esc(s.nome)}" data-tooltip="Excluir">${icone(
						"x"
				  )}</button>
				</span>`
				: "";

		const tile = (tipo) =>
			`<span class="seg-tile${
				URGENTE.has(tipo) ? " seg-tile--urgente" : ""
			}" aria-hidden="true">${icone(iconeDoTipo(tipo))}</span>`;

		// Público, privado ou filantrópico (CNES ou escolha da coordenação). Sem natureza, nada:
		// um selo "Não sei" em cada linha seria ruído.
		const seloNatureza = (s) =>
			s.natureza
				? ` <span class="badge-outline seg-natureza seg-natureza--${esc(
						s.natureza === "Público" ? "publico" : "outro"
				  )}">${esc(s.natureza)}</span>`
				: "";

		// Num grupo de um tipo só (Bombeiros, Polícia), repetir o tipo em cada linha é ruído.
		const subServico = (s, comRota, comTipo = true) =>
			[comTipo ? s.rotulo || s.tipo : "", comRota ? s.rota_texto : s.endereco]
				.filter(Boolean)
				.join(" · ");
		const misturaTipos = (g) => new Set(g.itens.map((s) => s.tipo)).size > 1;

		function linhaServico(s, comTipo = true) {
			return `<tr>
				<td><span class="seg-servico">${tile(s.tipo)}<span><b>${esc(s.nome)}${seloNatureza(
				s
			)}</b><small>${esc(subServico(s, false, comTipo))}</small></span></span></td>
				<td>${s.telefone ? linkTel(s.tel, s.telefone) : `<span class="atv-mudo">Sem telefone</span>`}</td>
				<td class="seg-num">${s.rota_texto ? esc(s.rota_texto) : `<span class="atv-mudo">—</span>`}</td>
				<td>${celConferido(s)}</td>
				<td class="atv-tabela__acoes">${acoesDoServico(s)}</td>
			</tr>`;
		}

		function itemServico(s, comTipo = true) {
			return `<li class="seg-linha">
				<div class="seg-linha__topo">
					${tile(s.tipo)}
					<span class="seg-linha__texto"><b>${esc(s.nome)}${seloNatureza(s)}</b><small>${esc(
				subServico(s, true, comTipo)
			)}</small>${
				s.telefone ? `<small class="seg-num">${esc(s.telefone)}</small>` : ""
			}</span>
					${botaoLigar(s.tel, s.nome)}
				</div>
				${podeGerir ? `<div class="seg-linha__acoes">${celConferido(s)}${acoesDoServico(s)}</div>` : ""}
			</li>`;
		}

		// Quem lê o selo precisa saber de onde ele vem e que, na urgência, ele não decide nada.
		const notaDaNatureza = (servicos) =>
			servicos.some((s) => s.natureza)
				? `<p class="seg-nota-natureza">Público, privado ou filantrópico conforme o CNES, cadastro do Ministério da Saúde. Na emergência, vá ao mais próximo: hospital privado não pode exigir garantia de pagamento para o primeiro atendimento.</p>`
				: "";

		const buscando = () => Boolean(st.busca && st.busca.estado === "buscando");

		// O botão que buscou mostra o andamento (3 a 8 segundos de Google).
		function botaoBuscar(classe, rotulo, nomeIcone) {
			return buscando()
				? `<button type="button" class="${classe} seg-girando" disabled aria-busy="true">${icone(
						"loader-circle"
				  )} Buscando no Google…</button>`
				: `<button type="button" class="${classe}" data-seg="buscar">${icone(
						nomeIcone
				  )} ${rotulo}</button>`;
		}

		// Resultado da última busca que não deu certo por inteiro: fica no bloco até buscar de novo.
		function resultadoDaBusca(temServicos) {
			const b = st.busca;
			if (!b || buscando()) return "";
			if (b.estado === "aviso") return caixaAviso("atencao", "circle-alert", esc(b.texto));
			return `<div class="atv-aviso atv-aviso--perigo seg-falha" id="seg-busca-falha" role="alert" tabindex="-1">${icone(
				"triangle-alert"
			)}<div>
				<b>Não foi possível buscar os serviços.</b> ${esc(b.texto)}
				${temServicos ? "<small>A lista abaixo continua a da última busca.</small>" : ""}
				<div class="seg-falha__acoes">${botaoBuscar(
					"btn-sm-outline",
					"Tentar de novo",
					"rotate-ccw"
				)}</div>
			</div></div>`;
		}

		function blocoServicos() {
			const plano = p();
			const servicos = plano.servicos || [];
			const podeBuscar = podeGerir && plano.maps_disponivel && plano.tem_coordenadas;
			const acoes = podeGerir
				? `${
						podeBuscar && servicos.length
							? botaoBuscar("btn-sm-ghost", "Buscar de novo", "refresh-cw")
							: ""
				  }<button type="button" class="btn-sm-outline" data-seg="incluir-servico">${icone(
						"plus"
				  )} Incluir à mão</button>`
				: "";
			let corpo;
			const resultado = resultadoDaBusca(servicos.length > 0);
			if (!servicos.length && resultado && st.busca.estado === "erro") {
				corpo = resultado;
			} else if (!servicos.length) {
				if (podeBuscar)
					corpo = `<section class="empty atv-vazio">
						<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-search.png" alt="" class="empty-image empty-image--sm"></div>
						<h3>Hospital, UPA, UBS, bombeiros e delegacia</h3>
						<p>O Gris busca os mais próximos do local, com telefone e tempo de carro. Depois, ligue e confira cada um.</p>
						<div class="empty-actions">${botaoBuscar(
							"btn-primary",
							"Buscar serviços próximos",
							"search"
						)}</div>
					</section>`;
				else if (podeGerir && !plano.tem_coordenadas)
					corpo = caixaAviso(
						"info",
						"map-pin",
						`Para buscar os serviços, o endereço da atividade precisa estar no mapa. <button type="button" class="atv-link" data-acao="editar-endereco">${
							atv.endereco && atv.endereco.texto
								? "Alterar endereço"
								: "Adicionar endereço"
						}</button> ou inclua os serviços à mão.`
					);
				else if (podeGerir)
					corpo = caixaAviso(
						"info",
						"info",
						"A busca do Google Maps está desligada neste Gris. Inclua à mão o hospital e os outros serviços."
					);
				else
					corpo = `<p class="atv-vazio-texto">A coordenação ainda não incluiu os serviços próximos.</p>`;
			} else {
				const nota =
					podeGerir && plano.buscado_em
						? caixaAviso(
								"info",
								"info",
								`Encontrados pelo Google Maps em ${esc(
									plano.buscado_em
								)}. <b>Ligue e confira</b> antes de imprimir: telefones de serviços públicos mudam.`
						  )
						: "";
				const grupos = plano.servicos_por_grupo || [
					{ titulo: "", nota: "", itens: servicos },
				];
				const tituloDoGrupo = (g) =>
					`${esc(g.titulo)}${g.nota ? ` <small>${esc(g.nota)}</small>` : ""}`;
				const corpos = grupos
					.map(
						(g) => `<tbody>
							<tr class="seg-grupo"><th colspan="5" scope="rowgroup">${tituloDoGrupo(g)}</th></tr>
							${g.itens.map((x) => linhaServico(x, misturaTipos(g))).join("")}
						</tbody>`
					)
					.join("");
				const listas = grupos
					.map(
						(g) => `<h3 class="seg-grupo-titulo">${tituloDoGrupo(g)}</h3>
						<ul class="seg-lista">${g.itens.map((x) => itemServico(x, misturaTipos(g))).join("")}</ul>`
					)
					.join("");
				corpo = `${resultado || nota}
					<div class="atv-tabela-caixa"><table class="table atv-tabela seg-tabela seg-tabela--servicos">
						<thead><tr><th>Serviço</th><th>Telefone</th><th>Distância do local</th><th><span class="seg-oculto">Conferido</span></th><th><span class="seg-oculto">Ações</span></th></tr></thead>
						${corpos}
					</table></div>
					<div class="seg-lista-grupos">${listas}</div>
					${notaDaNatureza(servicos)}`;
			}
			return bloco(
				"servicos",
				{
					titulo: "Serviços de emergência próximos",
					sub: `Raio de ${esc(plano.raio_km)} km a partir do local da atividade.`,
					nomeIcone: "hospital",
					acoes,
				},
				corpo
			);
		}

		/* ------------------------------------------------------------ hospital */

		function blocoHospital() {
			const plano = p();
			const h = plano.hospital;
			const resumo = h
				? `<div class="seg-hospital">
					${
						h.embed
							? `<div class="atv-mapa seg-mapa"><iframe title="Rota do local até ${esc(
									h.nome
							  )}" src="${esc(
									h.embed
							  )}" loading="lazy" referrerpolicy="no-referrer-when-downgrade"></iframe></div>`
							: ""
					}
					<div class="seg-hospital__texto">
						${tile(h.tipo)}
						<span><b>${esc(h.nome)}${seloNatureza(h)}</b><small>${esc(
						[
							h.automatico ? "O mais próximo" : "Escolhido pela coordenação",
							h.rota_texto,
						]
							.filter(Boolean)
							.join(" · ")
				  )}</small></span>
						${botaoLigar(h.tel, h.nome)}
					</div>
					<div class="atv-links">
						${h.telefone ? linkTel(h.tel, h.telefone, "btn-sm-outline seg-num") : ""}
						${
							h.rota_url
								? `<a class="btn-sm-outline" href="${esc(
										h.rota_url
								  )}" target="_blank" rel="noopener noreferrer">${icone(
										"route"
								  )} Abrir rota no Maps</a>`
								: ""
						}
					</div>
				</div>`
				: `<p class="atv-vazio-texto">${
						podeGerir
							? "Busque ou inclua um hospital nos serviços próximos para escolher o de referência."
							: "Hospital de referência ainda não definido."
				  }</p>`;
			let lado;
			if (podeGerir) {
				const hospitais = (plano.servicos || []).filter((s) => URGENTE.has(s.tipo));
				const maisPerto = hospitais.length
					? hospitais
							.slice()
							.sort((a, b) =>
								a.tipo === b.tipo ? 0 : a.tipo === "Hospital" ? -1 : 1
							)[0]
					: null;
				const itens = [
					{
						value: "",
						label: maisPerto ? `O mais próximo (${maisPerto.nome})` : "O mais próximo",
					},
				].concat(
					hospitais.map((s) => ({
						value: s.name,
						label: [s.nome, s.tipo, s.natureza].filter(Boolean).join(" · "),
					}))
				);
				const escolhido = h && !h.automatico ? h.name : "";
				lado = `<div class="seg-form" data-bloco-campos="hospital">
					<div class="grid gap-2 seg-campo seg-campo--cheio">
						<span class="label" id="seg-hospital-rotulo">Hospital de referência</span>
						${selectBasecoat("seg-hospital-ref", itens, escolhido, {
							classe: "seg-select",
							rotulo: "Hospital de referência",
						})}
					</div>
					${campo("seg-veiculo_apoio", "Veículo de apoio", plano.veiculo_apoio, {
						extra: 'data-campo="veiculo_apoio" placeholder="Ex.: Spin prata, placa ABC-1D23"',
					})}
					${campo("seg-condutor_apoio", "Condutor", plano.condutor_apoio, {
						extra: 'data-campo="condutor_apoio" autocomplete="off"',
					})}
					${campo("seg-telefone_condutor", "Telefone do condutor", plano.telefone_condutor, {
						tipo: "tel",
						max: 40,
						extra: 'data-campo="telefone_condutor" inputmode="tel" autocomplete="off"',
					})}
				</div>`;
			} else {
				lado = `<dl class="atv-kv seg-kv">
					<div><dt>Veículo de apoio</dt><dd>${esc(plano.veiculo_apoio || "—")}</dd></div>
					<div><dt>Condutor</dt><dd>${esc(plano.condutor_apoio || "—")}${
					plano.telefone_condutor
						? ` · ${linkTel(plano.tel_condutor, plano.telefone_condutor)}`
						: ""
				}</dd></div>
				</dl>`;
			}
			return bloco(
				"hospital",
				{
					titulo: "Transporte até o hospital",
					sub: "Quem leva, em quê e para onde, se alguém precisar de atendimento.",
					nomeIcone: "ambulance",
				},
				`<div class="seg-duas">${resumo}${lado}</div>`
			);
		}

		/* ------------------------------------------------------------ riscos */

		// Medidor de 1 a 3 tracinhos: baixa fica verde, média amarela, alta vermelha. A cor não
		// fala sozinha: o número de tracinhos e o rótulo (leitor de tela e title) dizem o nível.
		// Em branco é o normal no começo: a nota de pendências já conta quantos faltam.
		const GRAU = { Baixa: 1, Média: 2, Alta: 3 };
		const NO_MASCULINO = { Baixa: "baixo", Média: "médio", Alta: "alto" };
		function nivel(valor, eixo) {
			const grau = GRAU[valor];
			if (!grau) return `<span class="atv-mudo">—</span>`;
			const texto =
				eixo === "impacto"
					? `Impacto ${NO_MASCULINO[valor]}`
					: `Probabilidade ${valor.toLowerCase()}`;
			return `<span class="seg-nivel seg-nivel--${grau}" role="img" aria-label="${esc(
				texto
			)}" title="${esc(texto)}"><span></span><span></span><span></span></span>`;
		}
		const semAcao = () => `<span class="atv-mudo">Ação a descrever</span>`;

		function blocoRiscos() {
			const riscos = p().riscos || [];
			const valem = riscos.filter((r) => r.aplica);
			const fora = riscos.filter((r) => !r.aplica);
			const abrir = (r, conteudo) =>
				podeGerir
					? `<button type="button" class="seg-abrir" data-seg="editar-risco" data-linha="${esc(
							r.name
					  )}">${conteudo}</button>`
					: conteudo;
			// A linha toda abre o diálogo (o clique sobe até o data-seg do <tr>); o botão do nome
			// continua sendo o alvo do teclado.
			const linhas = valem
				.map(
					(r) => `<tr${
						podeGerir
							? ` class="seg-linha-clicavel" data-seg="editar-risco" data-linha="${esc(
									r.name
							  )}"`
							: ""
					}>
						<td>${abrir(r, `<b>${esc(r.risco)}</b>`)}${
						r.tipo ? `<small class="seg-meta">${esc(r.tipo)}</small>` : ""
					}</td>
						<td>${nivel(r.probabilidade, "probabilidade")}</td>
						<td>${nivel(r.impacto, "impacto")}</td>
						<td>${r.acao ? esc(r.acao) : semAcao()}</td>
						<td class="atv-mudo">${esc(r.responsavel)}</td>
					</tr>`
				)
				.join("");
			const avaliacao = (r) =>
				r.probabilidade || r.impacto
					? `<span class="seg-avaliacao"><span>Probabilidade ${nivel(
							r.probabilidade,
							"probabilidade"
					  )}</span><span>Impacto ${nivel(r.impacto, "impacto")}</span></span>`
					: `<small>Sem probabilidade e impacto</small>`;
			const itens = valem
				.map(
					(r) =>
						`<li class="seg-linha">${abrir(
							r,
							`<span class="seg-linha__texto"><b>${esc(r.risco)}</b>${avaliacao(
								r
							)}<small>${r.acao ? esc(r.acao) : semAcao()}</small></span>${
								podeGerir ? icone("chevron-right") : ""
							}`
						)}</li>`
				)
				.join("");
			const listaFora = st.verFora
				? `<ul class="seg-fora" id="seg-riscos-fora">${fora
						.map(
							(r) =>
								`<li><span>${esc(r.risco)}${
									r.tipo ? `<small class="seg-meta">${esc(r.tipo)}</small>` : ""
								}</span>${
									podeGerir
										? `<button type="button" class="btn-sm-ghost" data-seg="reativar-risco" data-linha="${esc(
												r.name
										  )}">${icone("rotate-ccw")} Vale nesta atividade</button>`
										: ""
								}</li>`
						)
						.join("")}</ul>`
				: "";
			const rodape = `<div class="seg-rodape">
				${
					fora.length
						? `<button type="button" class="atv-link" data-seg="ver-fora" aria-expanded="${
								st.verFora
						  }" aria-controls="seg-riscos-fora">${plural(
								fora.length,
								"risco não se aplica",
								"riscos não se aplicam"
						  )} a esta atividade</button>`
						: `<span class="atv-mudo">Todos os riscos do modelo valem nesta atividade.</span>`
				}
				${
					podeGerir
						? `<button type="button" class="btn-sm-ghost" data-seg="incluir-risco">${icone(
								"plus"
						  )} Adicionar risco</button>`
						: ""
				}
			</div>${listaFora}`;
			const corpo = valem.length
				? `<div class="atv-tabela-caixa"><table class="table atv-tabela seg-tabela seg-tabela--riscos">
						<thead><tr><th>Risco</th><th>Probabilidade</th><th>Impacto</th><th>Ação de prevenção</th><th>Responsável</th></tr></thead>
						<tbody>${linhas}</tbody>
					</table></div>
					<ul class="seg-lista">${itens}</ul>${rodape}`
				: `<p class="atv-vazio-texto">Nenhum risco marcado para esta atividade.</p>${rodape}`;
			return bloco(
				"riscos",
				{
					titulo: "Riscos e ações",
					sub: "Começa com os 15 riscos do modelo do Manual do Escotista (Anexo 3). Ajuste o que vale para esta atividade.",
					nomeIcone: "triangle-alert",
				},
				corpo
			);
		}

		/* ------------------------------------------------------------ checklist */

		function respostaDoItem(i) {
			if (!podeGerir)
				return i.resposta
					? `<span class="seg-resposta seg-resposta--${
							i.resposta === "Sim" ? "sim" : "nao"
					  }">${esc(i.resposta)}</span>`
					: `<span class="atv-mudo">Sem resposta</span>`;
			return `<div class="atv-segmento seg-simnao" role="group" aria-label="Resposta: ${esc(
				i.item
			)}">
				${["Sim", "Não"]
					.map(
						(v) =>
							`<button type="button" data-seg="responder" data-linha="${esc(
								i.name
							)}" data-valor="${v}" aria-pressed="${i.resposta === v}">${v}</button>`
					)
					.join("")}
			</div>`;
		}

		function notaDoItem(i) {
			if (!podeGerir)
				return i.observacao ? `<p class="seg-obs">${esc(i.observacao)}</p>` : "";
			if (st.notaAberta === i.name)
				return `<div class="seg-nota">
					<label class="seg-oculto" for="seg-nota-${esc(i.name)}">Observação sobre: ${esc(i.item)}</label>
					<input type="text" class="input" id="seg-nota-${esc(i.name)}" data-nota="${esc(
					i.name
				)}" maxlength="500" value="${esc(
					i.observacao
				)}" placeholder="Ex.: faltam 4 fichas, lista enviada aos chefes">
				</div>`;
			return i.observacao ? `<p class="seg-obs">${esc(i.observacao)}</p>` : "";
		}

		const botaoAnotar = (i) =>
			podeGerir
				? `<button type="button" class="btn-icon-ghost seg-anotar" data-seg="anotar" data-linha="${esc(
						i.name
				  )}" aria-label="${
						i.observacao ? "Editar a observação" : "Anotar uma observação"
				  }: ${esc(i.item)}" data-tooltip="${
						i.observacao ? "Editar observação" : "Anotar"
				  }">${icone(i.observacao ? "pencil" : "notebook-pen")}</button>`
				: "";

		function blocoChecklist() {
			const itens = p().checklist || [];
			const feitos = itens.filter((i) => i.resposta).length;
			const completo = feitos === itens.length;
			const selo = itens.length
				? `<span class="atv-status atv-status--${
						completo ? "ok" : "atencao"
				  }">${feitos} de ${itens.length} respondidos</span>`
				: "";
			const corpo = `<ul class="seg-checklist">${itens
				.map(
					(i) => `<li>
						<div class="seg-checklist__texto"><p>${esc(i.item)}</p>${notaDoItem(i)}</div>
						<div class="seg-checklist__resposta">${
							st.notaAberta === i.name ? "" : botaoAnotar(i)
						}${respostaDoItem(i)}</div>
					</li>`
				)
				.join("")}</ul>
				<p class="seg-caixa">${icone("info")}<span>${esc(p().observacao_adultos)}</span></p>`;
			return bloco(
				"checklist",
				{
					titulo: "Checklist de segurança",
					sub: "Anexo 1 do manual.",
					nomeIcone: "list-checks",
					extra: selo,
				},
				corpo
			);
		}

		/* ------------------------------------------------------------ pessoas */

		function linhaPessoa(c, tabela) {
			const editar =
				podeGerir && tabela
					? `<button type="button" class="btn-icon-ghost" data-seg="editar-contato" data-tabela="${tabela}" data-linha="${esc(
							c.name
					  )}" aria-label="Editar ${esc(c.nome)}" data-tooltip="Editar">${icone(
							"pencil"
					  )}</button>`
					: "";
			return `<li>
				<span class="atv-avatar" aria-hidden="true">${esc(iniciais(c.nome))}</span>
				<span class="atv-pessoas__texto"><b>${esc(c.nome)}</b>${
				c.funcao ? `<small>${esc(c.funcao)}</small>` : ""
			}${
				c.telefone
					? `<small class="seg-num seg-pessoa-tel">${esc(c.telefone)}</small>`
					: ""
			}</span>
				<span class="atv-pessoas__acoes">${botaoLigar(c.tel, c.nome)}${editar}</span>
			</li>`;
		}

		function blocoEscotistas() {
			const e = p().escotistas;
			let acoes = "";
			if (podeGerir && e.fonte === "lista" && e.tem_adultos)
				acoes = `<button type="button" class="btn-sm-ghost" data-seg="ajustar-escotistas">${icone(
					"pencil"
				)} Ajustar</button>`;
			if (podeGerir && e.fonte === "manual")
				acoes = `<button type="button" class="btn-sm-ghost" data-seg="incluir-contato" data-tabela="escotistas">${icone(
					"plus"
				)} Adicionar</button>`;
			let corpo;
			if (e.itens.length) {
				corpo = `<ul class="atv-pessoas seg-pessoas">${e.itens
					.map((c) => linhaPessoa(c, e.fonte === "manual" ? "escotistas" : ""))
					.join("")}</ul>`;
				if (e.fonte === "lista")
					corpo += `<p class="seg-rodape-texto">Da lista de participantes: a equipe responsável.</p>`;
			} else if (e.fonte === "lista" && !e.tem_adultos) {
				corpo = `<p class="atv-vazio-texto">A lista de participantes ainda não tem adultos.</p>${
					temParticipantes
						? `<button type="button" class="btn-sm-outline atv-alinha-inicio" data-ir-aba="participantes">${icone(
								"users"
						  )} Abrir participantes</button>`
						: ""
				}`;
			} else if (e.fonte === "lista") {
				corpo = `<p class="atv-vazio-texto">Nenhum adulto da lista está na equipe responsável.</p>`;
			} else {
				corpo = `<p class="atv-vazio-texto">${
					podeGerir
						? "Esta atividade não tem lista de participantes: diga quem acompanha, com telefone."
						: "Ninguém informado ainda."
				}</p>`;
			}
			if (!p().ve_telefones && e.itens.length)
				corpo += `<p class="seg-rodape-texto">${icone(
					"eye-off"
				)} Telefones pessoais ficam com a coordenação.</p>`;
			return bloco(
				"escotistas",
				{ titulo: esc(e.titulo), nomeIcone: "users", acoes },
				corpo
			);
		}

		function blocoApoio() {
			const apoio = p().apoio || [];
			const acoes = podeGerir
				? `<button type="button" class="btn-sm-ghost" data-seg="incluir-contato" data-tabela="apoio">${icone(
						"plus"
				  )} Adicionar</button>`
				: "";
			const corpo = apoio.length
				? `<ul class="atv-pessoas seg-pessoas">${apoio
						.map((c) => linhaPessoa(c, "apoio"))
						.join("")}</ul>`
				: `<p class="atv-vazio-texto">${
						podeGerir
							? "Quem ajuda de fora: responsável pelo local, plantão na sede, motorista de reserva."
							: "Nenhum contato de apoio."
				  }</p>`;
			return bloco("apoio", { titulo: "Apoio adicional", nomeIcone: "phone", acoes }, corpo);
		}

		/* ------------------------------------------------------------ transporte */

		function blocoTransporte() {
			const t = p().transporte || {};
			let corpo;
			if (!podeGerir) {
				corpo = t.contratado
					? `<dl class="atv-kv seg-kv">
						<div><dt>Empresa</dt><dd>${esc(t.empresa_nome || "—")}${
							t.empresa_cnpj ? ` · CNPJ ${esc(t.empresa_cnpj)}` : ""
					  }</dd></div>
						<div><dt>Contato</dt><dd>${esc(t.contato_nome || "—")}${
							t.contato_telefone ? ` · ${esc(t.contato_telefone)}` : ""
					  }</dd></div>
					</dl>`
					: `<p>${esc(t.descricao || "Não informado.")}</p>`;
			} else {
				const campos = t.contratado
					? `<div class="seg-form">
						${campo("seg-empresa_nome", "Empresa", t.empresa_nome, { extra: 'data-campo="empresa_nome"' })}
						${campo("seg-empresa_cnpj", "CNPJ", t.empresa_cnpj, {
							max: 18,
							ajuda: "Confira a situação do CNPJ antes de fechar.",
							extra: 'data-campo="empresa_cnpj" inputmode="numeric" placeholder="00.000.000/0000-00"',
						})}
						${campo("seg-contato_nome", "Contato", t.contato_nome, { extra: 'data-campo="contato_nome"' })}
						${campo("seg-contato_telefone", "Telefone do contato", t.contato_telefone, {
							tipo: "tel",
							max: 40,
							extra: 'data-campo="contato_telefone" inputmode="tel"',
						})}
					</div>`
					: `<div class="grid gap-2 seg-campo">
						<label class="label" for="seg-transporte_descricao">Como o grupo vai</label>
						<textarea id="seg-transporte_descricao" class="textarea" rows="2" maxlength="1000" data-campo="transporte_descricao" placeholder="Ex.: carona dos pais até o sítio, saindo da sede às 7h30">${esc(
							t.descricao
						)}</textarea>
					</div>`;
				corpo = `<div class="seg-switch">
						<span><b id="seg-contratado-rotulo">Transporte contratado</b><small>Empresa de ônibus, van ou fretamento.</small></span>
						<label class="switch"><input type="checkbox" role="switch" class="input" id="seg-contratado" aria-labelledby="seg-contratado-rotulo"${
							t.contratado ? " checked" : ""
						}></label>
					</div>${campos}`;
			}
			return bloco("transporte", { titulo: "Transporte", nomeIcone: "bus" }, corpo);
		}

		/* ------------------------------------------------------------ visita técnica */

		function blocoVisita() {
			const v = p().visita;
			if (!v) return "";
			const local = `<a class="atv-link" href="${esc(v.local_url)}">${esc(
				v.local_nome
			)}</a>`;
			let corpo;
			if (!v.existe) {
				corpo = `<p class="atv-vazio-texto">${local} ainda não tem visita técnica concluída. A visita é o primeiro item do checklist.</p>`;
			} else {
				const pontos = v.pontos.length
					? `<ul class="seg-pontos">${v.pontos
							.map(
								(pt) =>
									`<li>${icone("circle-x")}<span><b>${esc(pt.texto)}</b>: ${esc(
										pt.resposta
									)}${pt.obs ? `<small>${esc(pt.obs)}</small>` : ""}</span></li>`
							)
							.join("")}</ul>`
					: `<p class="seg-pontos-ok">${icone(
							"circle-check-big"
					  )} Nenhum ponto de atenção.</p>`;
				const titulo = `Visita de ${v.data_br}`;
				const fotos = v.fotos.length
					? `<ul class="seg-fotos" aria-label="Fotos da visita de ${esc(
							v.data_br
					  )}">${v.fotos
							.map(
								(f) =>
									`<li><a href="${esc(
										f.url
									)}" target="_blank" rel="noopener" data-galeria="seg-visita" data-titulo="${esc(
										titulo
									)}" data-legenda="${esc(f.legenda)}" data-item="${esc(
										f.item
									)}" data-data="${esc(v.data_br)}" data-quem="${esc(
										v.quem
									)}"><img src="${esc(f.url)}" alt="${esc(
										f.legenda || f.item || "Foto da visita"
									)}" loading="lazy"></a></li>`
							)
							.join("")}</ul>`
					: "";
				corpo = `<p class="seg-visita-linha"><b>${esc(titulo)}</b>${
					v.quem ? ` · ${esc(v.quem)}` : ""
				}${
					v.faltam
						? ` · ${plural(
								v.faltam,
								"pergunta sem resposta",
								"perguntas sem resposta"
						  )}`
						: ""
				}</p>
					${pontos}
					${fotos}
					<div class="atv-links"><a class="btn-sm-outline" href="${esc(v.url)}">${icone(
					"clipboard-check"
				)} Ver a visita completa</a></div>`;
			}
			return bloco(
				"visita",
				{ titulo: "Visita técnica ao local", sub: local, nomeIcone: "clipboard-check" },
				corpo
			);
		}

		/* ------------------------------------------------------------ desenho */

		const BLOCOS = {
			resumo: blocoResumo,
			servicos: blocoServicos,
			hospital: blocoHospital,
			riscos: blocoRiscos,
			checklist: blocoChecklist,
			escotistas: blocoEscotistas,
			apoio: blocoApoio,
			transporte: blocoTransporte,
			visita: blocoVisita,
		};

		function desenhar() {
			const plano = p();
			if (!plano.existe) {
				painel.innerHTML = `${emergencia()}
					<section class="card atv-card">
						<section class="empty atv-vazio">
							<div class="empty-media"><img src="/assets/gris/images/gris-character/gris-sad.png" alt="" class="empty-image empty-image--sm"></div>
							<h2>Plano ainda não preenchido</h2>
							<p>A coordenação monta aqui os serviços de emergência, os riscos, o checklist e os contatos da atividade.</p>
						</section>
					</section>
					${blocoVisita()}`;
				return;
			}
			const atual = SECOES.find((s) => s.id === st.secao);
			painel.innerHTML = `${emergencia()}
				<div class="seg-layout">
					<nav class="seg-nav" id="seg-nav" aria-label="Partes do plano de segurança">${navegacao()}</nav>
					<div class="seg-conteudo" id="seg-conteudo" tabindex="-1" role="region" aria-label="${esc(
						atual.titulo
					)}">${conteudoDaSecao()}</div>
				</div>`;
			// A faixa do celular gruda logo abaixo da barra do portal (que também é fixa).
			const barra = document.querySelector(".portal-topbar");
			painel.style.setProperty("--seg-topo", `${barra ? barra.offsetHeight : 0}px`);
		}

		function redesenhar(nome) {
			const atual = $(`#seg-${nome}`);
			if (!atual || !BLOCOS[nome]) return;
			const ativo = document.activeElement;
			const chave =
				ativo && atual.contains(ativo)
					? ativo.dataset.seg &&
					  `[data-seg="${ativo.dataset.seg}"]${
							ativo.dataset.linha
								? `[data-linha="${CSS.escape(ativo.dataset.linha)}"]`
								: ""
					  }`
					: null;
			atual.outerHTML = BLOCOS[nome]();
			if (chave) {
				const volta = $(`#seg-${nome} ${chave}`);
				if (volta) volta.focus();
			}
		}

		/* ------------------------------------------------------------ gravação */

		function marcarSalvo(nome, texto) {
			const alvo = $(`[data-salvo="${nome}"]`);
			if (alvo) alvo.textContent = texto;
		}

		function erroDoCampo(id, texto) {
			const alvo = $(`[data-erro-de="${id}"]`);
			const input = $(`#${id}`);
			if (alvo) {
				alvo.textContent = texto || "";
				alvo.hidden = !texto;
			}
			if (input) {
				if (texto) input.setAttribute("aria-invalid", "true");
				else input.removeAttribute("aria-invalid");
			}
		}

		async function salvarCampos(nome, campos, { redesenharBloco = false } = {}) {
			marcarSalvo(nome, "Salvando…");
			const r = await gravar(`${M}salvar_campos`, { atividade: atv.name, campos });
			if (!r.ok) {
				marcarSalvo(nome, "Não salvou");
				return aviso("error", r.erro);
			}
			st.plano = r.dados.plano;
			const erros = r.dados.erros || {};
			Object.keys(campos).forEach((c) => {
				erroDoCampo(`seg-${c}`, erros[c] || "");
				// O servidor devolve o CNPJ pontuado; não mexer enquanto a pessoa digita.
				const input = $(`#seg-${c}`);
				if (c === "empresa_cnpj" && !erros[c] && input && document.activeElement !== input)
					input.value = (st.plano.transporte || {}).empresa_cnpj || "";
			});
			if (redesenharBloco) redesenhar(nome);
			desenharSituacao();
			marcarSalvo(
				nome,
				Object.keys(erros).length
					? "Revise o campo marcado"
					: `Salvo às ${r.dados.salvo_em}`
			);
		}

		function blocoDe(el) {
			const s = el.closest(".seg-bloco");
			return s ? s.id.replace(/^seg-/, "") : "";
		}

		function agendar(input, imediato) {
			const nome = blocoDe(input);
			const campoNome = input.dataset.campo;
			st.pendentes[nome] = { ...(st.pendentes[nome] || {}), [campoNome]: input.value };
			clearTimeout(st.esperas[nome]);
			const enviar = () => {
				const campos = st.pendentes[nome];
				st.pendentes[nome] = {};
				if (campos && Object.keys(campos).length) salvarCampos(nome, campos);
			};
			if (imediato) enviar();
			else st.esperas[nome] = setTimeout(enviar, ESPERA_DIGITACAO);
		}

		async function buscar() {
			if (buscando()) return;
			st.busca = { estado: "buscando" };
			redesenhar("servicos");
			const r = await gravar(`${M}buscar_servicos`, { atividade: atv.name });
			if (!r.ok || !r.dados.ok) {
				st.busca = { estado: "erro", texto: r.ok ? r.dados.erro : r.erro };
				redesenhar("servicos");
				// O botão clicado sumiu: o foco vai para o aviso, que diz o que houve.
				const caixa = $("#seg-busca-falha");
				if (caixa) caixa.focus();
				return;
			}
			st.plano = r.dados.plano;
			st.busca = r.dados.aviso ? { estado: "aviso", texto: r.dados.aviso } : null;
			redesenhar("servicos");
			redesenhar("hospital");
			desenharSituacao();
			if (!r.dados.aviso) aviso("success", "Serviços atualizados. Ligue e confira cada um.");
		}

		async function acaoDeLinha(metodo, corpo, blocos, botao) {
			if (botao) botao.disabled = true;
			const r = await gravar(M + metodo, { atividade: atv.name, ...corpo });
			if (botao && botao.isConnected) botao.disabled = false;
			return aplicar(r, blocos);
		}

		/* ------------------------------------------------------------ diálogos */

		const achar = (tabela, nome) => (p()[tabela] || []).find((x) => x.name === nome);
		const valorSelect = (id) => {
			const i = $(`#${id} input[type="hidden"]`);
			return i ? i.value : "";
		};
		const rodape = (acao, rotulo, nomeIcone, excluir = "") =>
			`<footer>
				${excluir}
				<button type="button" class="btn-outline" data-acao="fechar">Cancelar</button>
				<button type="button" class="btn-primary" data-seg="${acao}">${icone(nomeIcone)} ${rotulo}</button>
			</footer>`;

		const ehSaude = (tipo) => (p().tipos_de_saude || []).includes(tipo);

		function abrirServico(nome) {
			const s = nome ? achar("servicos", nome) : { tipo: "Hospital" };
			if (!s) return;
			st.editando = { tabela: "servicos", name: nome || "" };
			const tipos = p().tipos_de_servico.map((t) => ({ value: t, label: t }));
			passoDinamico.innerHTML = `
				${cabecalho(
					nome ? "Editar serviço" : "Incluir serviço",
					"Serviço incluído ou editado à mão não é trocado quando o plano busca de novo."
				)}
				<section>
					<div class="grid gap-2"><span class="label" id="seg-s-tipo-rotulo">Tipo</span>${selectBasecoat(
						"seg-s-tipo",
						tipos,
						s.tipo,
						{ classe: "seg-select", rotulo: "Tipo do serviço" }
					)}</div>
					${campo("seg-s-nome", "Nome", s.nome || "", { extra: "data-foco required" })}
					<div class="grid gap-2" id="seg-s-natureza-campo"${
						ehSaude(s.tipo) ? "" : " hidden"
					}><span class="label" id="seg-s-natureza-rotulo">Natureza</span>${selectBasecoat(
				"seg-s-natureza",
				[{ value: "", label: "Não informada" }].concat(
					p().naturezas.map((n) => ({ value: n, label: n }))
				),
				s.natureza || "",
				{ classe: "seg-select", rotulo: "Natureza do serviço de saúde" }
			)}</div>
					${campo("seg-s-telefone", "Telefone", s.telefone || "", {
						tipo: "tel",
						max: 40,
						extra: 'inputmode="tel"',
					})}
					${campo("seg-s-endereco", "Endereço", s.endereco || "", { max: 500 })}
				</section>
				${rodape("salvar-servico", nome ? "Salvar" : "Incluir", nome ? "check" : "plus")}`;
			abrirPasso("dinamico");
		}

		async function salvarServico(botao) {
			const servico = {
				name: st.editando.name,
				tipo: valorSelect("seg-s-tipo"),
				natureza: valorSelect("seg-s-natureza"),
				nome: $("#seg-s-nome").value,
				telefone: $("#seg-s-telefone").value,
				endereco: $("#seg-s-endereco").value,
			};
			if (!servico.nome.trim()) {
				erroDoCampo("seg-s-nome", "Diga o nome do serviço.");
				return $("#seg-s-nome").focus();
			}
			if (
				await acaoDeLinha("salvar_servico", { servico }, ["servicos", "hospital"], botao)
			) {
				dlg.close();
				aviso("success", "Serviço salvo.");
			}
		}

		function confirmarExclusao(acao, linha, titulo, texto, tabela = "") {
			st.editando = { name: linha, tabela };
			passoDinamico.innerHTML = `
				${cabecalho(titulo, texto)}
				<footer>
					<button type="button" class="btn-outline" data-acao="fechar" data-foco>Cancelar</button>
					<button type="button" class="btn-destructive" data-seg="${acao}">${icone(
				"trash-2"
			)} Excluir</button>
				</footer>`;
			abrirPasso("dinamico");
		}

		function abrirRisco(nome) {
			const r = nome ? achar("riscos", nome) : { aplica: 1, tipo: "" };
			if (!r) return;
			st.editando = { tabela: "riscos", name: nome || "" };
			const tipos = [{ value: "", label: "Sem tipo" }].concat(
				p().tipos_de_risco.map((t) => ({ value: t, label: t }))
			);
			const niveis = [{ value: "", label: "Avaliar" }].concat(
				p().niveis.map((n) => ({ value: n, label: n }))
			);
			const excluir =
				nome && !r.padrao
					? `<button type="button" class="btn-ghost atv-esquerda seg-perigo" data-seg="excluir-risco">${icone(
							"trash-2"
					  )} Excluir</button>`
					: "";
			passoDinamico.innerHTML = `
				${cabecalho(
					nome ? "Editar risco" : "Adicionar risco",
					r.padrao ? "Risco do modelo do manual (Anexo 3)." : ""
				)}
				<section>
					${campo("seg-r-risco", "Risco", r.risco || "", { extra: "data-foco required" })}
					<div class="seg-dlg-duas">
						<div class="grid gap-2"><span class="label">Tipo</span>${selectBasecoat(
							"seg-r-tipo",
							tipos,
							r.tipo,
							{
								classe: "seg-select",
								rotulo: "Tipo do risco",
							}
						)}</div>
						${campo("seg-r-responsavel", "Responsável", r.responsavel || "", {
							extra: 'placeholder="Quem cuida disso"',
						})}
						<div class="grid gap-2"><span class="label">Probabilidade</span>${selectBasecoat(
							"seg-r-probabilidade",
							niveis,
							r.probabilidade,
							{ classe: "seg-select", rotulo: "Probabilidade" }
						)}</div>
						<div class="grid gap-2"><span class="label">Impacto</span>${selectBasecoat(
							"seg-r-impacto",
							niveis,
							r.impacto,
							{ classe: "seg-select", rotulo: "Impacto" }
						)}</div>
					</div>
					<div class="grid gap-2">
						<label class="label" for="seg-r-acao">Ação de prevenção</label>
						<textarea id="seg-r-acao" class="textarea" rows="4" maxlength="1000" placeholder="Explique o que será feito para reduzir este risco nesta atividade: o que, quem faz, quando e com quais recursos.">${esc(
							r.acao || ""
						)}</textarea>
					</div>
					<div class="seg-switch">
						<span><b id="seg-r-aplica-rotulo">Existe nesta atividade</b><small>Desligado, o risco fica recolhido e fora do PDF.</small></span>
						<label class="switch"><input type="checkbox" role="switch" class="input" id="seg-r-aplica" aria-labelledby="seg-r-aplica-rotulo"${
							r.aplica ? " checked" : ""
						}></label>
					</div>
				</section>
				${rodape("salvar-risco", nome ? "Salvar" : "Adicionar", nome ? "check" : "plus", excluir)}`;
			abrirPasso("dinamico");
		}

		async function salvarRisco(botao) {
			const risco = {
				name: st.editando.name,
				risco: $("#seg-r-risco").value,
				tipo: valorSelect("seg-r-tipo"),
				probabilidade: valorSelect("seg-r-probabilidade"),
				impacto: valorSelect("seg-r-impacto"),
				responsavel: $("#seg-r-responsavel").value,
				acao: $("#seg-r-acao").value,
				aplica: $("#seg-r-aplica").checked ? 1 : 0,
			};
			if (!risco.risco.trim()) {
				erroDoCampo("seg-r-risco", "Diga qual é o risco.");
				return $("#seg-r-risco").focus();
			}
			if (await acaoDeLinha("salvar_risco", { risco }, ["riscos"], botao)) {
				dlg.close();
				aviso("success", "Risco salvo.");
			}
		}

		const TITULO_CONTATO = { apoio: "contato de apoio", escotistas: "escotista" };

		function abrirContato(tabela, nome) {
			const c = nome
				? tabela === "apoio"
					? achar("apoio", nome)
					: p().escotistas.itens.find((x) => x.name === nome)
				: {};
			if (!c) return;
			st.editando = { tabela, name: nome || "" };
			const rotulo = TITULO_CONTATO[tabela] || "contato";
			const excluir = nome
				? `<button type="button" class="btn-ghost atv-esquerda seg-perigo" data-seg="excluir-contato">${icone(
						"trash-2"
				  )} Excluir</button>`
				: "";
			passoDinamico.innerHTML = `
				${cabecalho(nome ? `Editar ${rotulo}` : `Adicionar ${rotulo}`)}
				<section>
					${campo("seg-c-nome", "Nome", c.nome || "", { extra: 'data-foco required autocomplete="off"' })}
					${campo("seg-c-telefone", "Telefone", c.telefone || "", {
						tipo: "tel",
						max: 40,
						extra: 'inputmode="tel" required autocomplete="off"',
					})}
					${campo("seg-c-funcao", "Função", c.funcao || "", {
						extra: `placeholder="${
							tabela === "apoio"
								? "Ex.: responsável pelo local"
								: "Ex.: chefe da tropa, socorrista"
						}"`,
					})}
				</section>
				${rodape("salvar-contato", nome ? "Salvar" : "Adicionar", nome ? "check" : "plus", excluir)}`;
			abrirPasso("dinamico");
		}

		async function salvarContato(botao) {
			const contato = {
				name: st.editando.name,
				nome: $("#seg-c-nome").value,
				telefone: $("#seg-c-telefone").value,
				funcao: $("#seg-c-funcao").value,
			};
			let falta = false;
			[
				["seg-c-nome", contato.nome, "Diga o nome."],
				["seg-c-telefone", contato.telefone, "Diga o telefone: o plano serve para ligar."],
			].forEach(([id, valor, texto]) => {
				erroDoCampo(id, valor.trim() ? "" : texto);
				if (!valor.trim() && !falta) {
					falta = true;
					$(`#${id}`).focus();
				}
			});
			if (falta) return;
			const tabela = st.editando.tabela;
			if (await acaoDeLinha("salvar_contato", { tabela, contato }, [tabela], botao)) {
				dlg.close();
				aviso("success", "Contato salvo.");
			}
		}

		function abrirAjustarEscotistas() {
			const e = p().escotistas;
			passoDinamico.innerHTML = `
				${cabecalho(
					"Equipe responsável",
					"Adultos da lista de participantes. Quem sai da equipe sai do plano e do PDF, mas continua na lista."
				)}
				<section>
					<ul class="seg-ajustar">${e.adultos
						.map(
							(a) => `<li><label class="seg-ajustar__item">
								<input type="checkbox" class="input" data-seg-acompanha="${esc(a.name)}"${
								a.acompanha ? " checked" : ""
							}>
								<span><b>${esc(a.nome)}</b>${a.detalhe ? `<small>${esc(a.detalhe)}</small>` : ""}</span>
							</label></li>`
						)
						.join("")}</ul>
				</section>
				<footer><button type="button" class="btn-primary" data-acao="fechar" data-foco>Pronto</button></footer>`;
			abrirPasso("dinamico");
		}

		async function marcarAcompanha(caixa) {
			caixa.disabled = true;
			const r = await chamar("gris.api.atividades.participantes.marcar_acompanha", {
				participante: caixa.dataset.segAcompanha,
				acompanha: caixa.checked ? 1 : 0,
			});
			caixa.disabled = false;
			if (!r.ok) {
				caixa.checked = !caixa.checked;
				return aviso("error", r.erro);
			}
			st.precisaRecarregar = true;
		}

		/* ------------------------------------------------------------ eventos */

		const ACOES = {
			recarregar: (el) => {
				el.disabled = true;
				el.classList.add("seg-girando");
				el.innerHTML = `${icone("loader-circle")} Abrindo…`;
				carregar(true);
			},
			"recarregar-pagina": () => window.location.reload(),
			secao: (el) => trocarSecao(el.dataset.secao),
			ir: (el) => {
				const nome = el.dataset.bloco;
				trocarSecao(secaoDoBloco(nome), { foco: false });
				const alvo = $(`#seg-${nome}`);
				if (alvo) {
					alvo.scrollIntoView({ behavior: "smooth", block: "start" });
					const foco = $("button, input, a", $(`#seg-corpo-${nome}`)) || alvo;
					setTimeout(() => foco.focus({ preventScroll: true }), 350);
				}
			},
			buscar: () => buscar(),
			conferir: (el) =>
				acaoDeLinha(
					"conferir_servico",
					{ linha: el.dataset.linha, conferido: el.dataset.valor },
					["servicos"],
					el
				),
			"incluir-servico": () => abrirServico(""),
			"editar-servico": (el) => abrirServico(el.dataset.linha),
			"salvar-servico": (el) => salvarServico(el),
			"excluir-servico": (el) => {
				const s = achar("servicos", el.dataset.linha);
				if (s)
					confirmarExclusao(
						"confirmar-excluir-servico",
						s.name,
						`Excluir ${esc(s.nome)}?`,
						"Sai do plano. Se ele aparecer de novo numa busca, volta como não conferido."
					);
			},
			"confirmar-excluir-servico": async (el) => {
				if (
					await acaoDeLinha(
						"remover_servico",
						{ linha: st.editando.name },
						["servicos", "hospital"],
						el
					)
				)
					dlg.close();
			},
			"incluir-risco": () => abrirRisco(""),
			"editar-risco": (el) => abrirRisco(el.dataset.linha),
			"salvar-risco": (el) => salvarRisco(el),
			"excluir-risco": async (el) => {
				if (
					await acaoDeLinha("remover_risco", { linha: st.editando.name }, ["riscos"], el)
				)
					dlg.close();
			},
			"reativar-risco": (el) =>
				acaoDeLinha(
					"marcar_risco",
					{ linha: el.dataset.linha, aplica: 1 },
					["riscos"],
					el
				),
			"ver-fora": () => {
				st.verFora = !st.verFora;
				redesenhar("riscos");
				const b = $('#seg-riscos [data-seg="ver-fora"]');
				if (b) b.focus();
			},
			responder: (el) => {
				const valor = el.getAttribute("aria-pressed") === "true" ? "" : el.dataset.valor;
				return acaoDeLinha(
					"responder_item",
					{ linha: el.dataset.linha, resposta: valor },
					["checklist"],
					el
				);
			},
			anotar: (el) => {
				st.notaAberta = el.dataset.linha;
				redesenhar("checklist");
				const i = $(`[data-nota="${CSS.escape(el.dataset.linha)}"]`);
				if (i) i.focus();
			},
			"incluir-contato": (el) => abrirContato(el.dataset.tabela, ""),
			"editar-contato": (el) => abrirContato(el.dataset.tabela, el.dataset.linha),
			"salvar-contato": (el) => salvarContato(el),
			"excluir-contato": async (el) => {
				const tabela = st.editando.tabela;
				if (
					await acaoDeLinha(
						"remover_contato",
						{ tabela, linha: st.editando.name },
						[tabela],
						el
					)
				)
					dlg.close();
			},
			"ajustar-escotistas": () => abrirAjustarEscotistas(),
		};

		function aoClicar(ev) {
			const el = ev.target.closest("[data-seg]");
			if (!el) return;
			const dentro =
				(painel && painel.contains(el)) || (passoDinamico && passoDinamico.contains(el));
			if (!dentro || !Object.prototype.hasOwnProperty.call(ACOES, el.dataset.seg)) return;
			ACOES[el.dataset.seg](el);
		}

		async function salvarNota(input) {
			const linha = input.dataset.nota;
			const item = achar("checklist", linha);
			st.notaAberta = null;
			if (!item || item.observacao === input.value.trim()) return redesenhar("checklist");
			await acaoDeLinha("responder_item", { linha, observacao: input.value }, ["checklist"]);
		}

		if (painel) {
			document.addEventListener("click", aoClicar);
			painel.addEventListener("input", (ev) => {
				if (ev.target.dataset.campo) agendar(ev.target, false);
			});
			painel.addEventListener("focusout", (ev) => {
				const t = ev.target;
				if (t.dataset.campo) agendar(t, true);
				else if (t.dataset.nota !== undefined) salvarNota(t);
			});
			painel.addEventListener("keydown", (ev) => {
				const t = ev.target;
				if (t.dataset.nota === undefined) return;
				if (ev.key === "Enter") {
					ev.preventDefault();
					t.blur();
				} else if (ev.key === "Escape") {
					// Esc fecha a nota sem salvar, e não chega a nenhum diálogo.
					ev.stopPropagation();
					st.notaAberta = null;
					redesenhar("checklist");
				}
			});
			painel.addEventListener("change", (ev) => {
				const t = ev.target;
				if (t.id === "seg-contratado")
					return salvarCampos(
						"transporte",
						{ transporte_contratado: t.checked ? 1 : 0 },
						{ redesenharBloco: true }
					);
				if (t.closest && t.closest("#seg-hospital-ref"))
					return salvarCampos(
						"hospital",
						{ hospital_referencia: (ev.detail && ev.detail.value) || "" },
						{ redesenharBloco: true }
					);
			});
		}
		if (passoDinamico)
			passoDinamico.addEventListener("change", (ev) => {
				if (ev.target.dataset.segAcompanha) marcarAcompanha(ev.target);
				// Natureza só existe para hospital, UPA e UBS.
				if (ev.target.closest && ev.target.closest("#seg-s-tipo")) {
					const natureza = $("#seg-s-natureza-campo");
					if (natureza) natureza.hidden = !ehSaude((ev.detail && ev.detail.value) || "");
				}
			});
		if (dlg)
			dlg.addEventListener("close", () => {
				// Ajustar quem acompanha muda a lista de escotistas e as pendências.
				if (!st.precisaRecarregar) return;
				st.precisaRecarregar = false;
				carregar(true);
			});

		return { carregar };
	}

	window.GrisSeguranca = { criar };
})();
