/* Time picker do design system, no estilo do Google Agenda: campo de texto que aceita
   digitação ("2130", "21:30", "21h30", "9h") e uma lista de horários num popover em top
   layer. Com `data-min`, a lista começa nele e cada opção mostra a duração ("21:30 (1 h)").
   Macro: components/generated/timepicker.html.jinja. */
(() => {
	const doisDigitos = (n) => String(n).padStart(2, "0");
	const emMinutos = (hora) => {
		const [h, m] = hora.split(":").map(Number);
		return h * 60 + m;
	};
	const deMinutos = (total) =>
		`${doisDigitos(Math.floor(total / 60))}:${doisDigitos(total % 60)}`;

	// Aceita "9", "09", "930", "0930", "9:30", "9h", "9h30", "21.30". Devolve "HH:MM" ou "".
	const interpretar = (texto) => {
		const limpo = String(texto || "")
			.trim()
			.toLowerCase()
			.replace(/\s+/g, "");
		if (!limpo) return "";
		let h;
		let m = 0;
		const comSeparador = /^(\d{1,2})[:h.](\d{0,2})$/.exec(limpo);
		const soDigitos = /^\d{1,4}$/.exec(limpo);
		if (comSeparador) {
			h = Number(comSeparador[1]);
			m = Number(comSeparador[2] || 0);
		} else if (soDigitos) {
			if (limpo.length <= 2) h = Number(limpo);
			else {
				h = Number(limpo.slice(0, limpo.length - 2));
				m = Number(limpo.slice(-2));
			}
		} else return "";
		if (h > 23 || m > 59) return "";
		return `${doisDigitos(h)}:${doisDigitos(m)}`;
	};

	// "30 min", "1 h", "1,5 h", "2 h 15 min".
	const duracao = (minutos) => {
		if (minutos < 60) return `${minutos} min`;
		if (minutos % 60 === 0) return `${minutos / 60} h`;
		if (minutos % 30 === 0) return `${String(minutos / 60).replace(".", ",")} h`;
		return `${Math.floor(minutos / 60)} h ${minutos % 60} min`;
	};

	const initTimepicker = (root) => {
		if (root.dataset.timepickerInitialized === "true") return;

		const campo = root.querySelector("[data-timepicker-campo]");
		const input = root.querySelector("[data-timepicker-value]");
		const popover = root.querySelector("[data-timepicker-popover]");
		const lista = root.querySelector("[data-timepicker-lista]");
		if (!campo || !input || !popover || !lista) return;

		const passo = Math.max(5, Number(root.dataset.step) || 15);
		let valor = interpretar(input.value || campo.value);
		let realcado = -1;

		const limites = () => ({
			min: interpretar(root.dataset.min),
			max: interpretar(root.dataset.max),
		});

		const opcoes = () => {
			const { min, max } = limites();
			const inicio = min ? emMinutos(min) : 0;
			const fim = max ? emMinutos(max) : 24 * 60 - 1;
			const itens = [];
			for (let t = inicio; t <= fim; t += passo) {
				const hora = deMinutos(t);
				itens.push({ hora, rotulo: min ? `${hora} (${duracao(t - inicio)})` : hora });
			}
			return itens;
		};

		const ajustar = (hora) => {
			const { min, max } = limites();
			if (!hora) return "";
			if (min && hora < min) return min;
			if (max && hora > max) return max;
			return hora;
		};

		const escolher = (hora, avisar = true) => {
			const anterior = valor;
			valor = ajustar(interpretar(hora));
			input.value = valor;
			campo.value = valor;
			if (!avisar || valor === anterior) return;
			input.dispatchEvent(new Event("change", { bubbles: true }));
			root.dispatchEvent(
				new CustomEvent("timepicker:change", { detail: { value: valor }, bubbles: true })
			);
		};

		const desenhar = () => {
			const itens = opcoes();
			lista.replaceChildren(
				...itens.map((item, i) => {
					const el = document.createElement("div");
					el.id = `${root.id}-opcao-${i}`;
					el.className = "timepicker-opcao";
					el.setAttribute("role", "option");
					el.setAttribute("aria-selected", String(item.hora === valor));
					el.dataset.hora = item.hora;
					el.textContent = item.rotulo;
					return el;
				})
			);
			return itens;
		};

		const realcar = (i, rolar = true) => {
			const els = lista.querySelectorAll(".timepicker-opcao");
			if (!els.length) return;
			realcado = Math.max(0, Math.min(els.length - 1, i));
			els.forEach((el, j) =>
				el.classList.toggle("timepicker-opcao--realce", j === realcado)
			);
			campo.setAttribute("aria-activedescendant", els[realcado].id);
			if (rolar) els[realcado].scrollIntoView({ block: "nearest" });
		};

		const usaTopLayer = typeof popover.showPopover === "function";
		if (usaTopLayer && !popover.hasAttribute("popover"))
			popover.setAttribute("popover", "manual");

		const posicionar = () => {
			if (!usaTopLayer || popover.hidden) return;
			const GAP = 4;
			const r = campo.getBoundingClientRect();
			popover.style.width = `${Math.max(r.width, 176)}px`;
			const h = popover.offsetHeight;
			const abaixo = window.innerHeight - r.bottom - GAP;
			const acima = r.top - GAP;
			const top =
				h > abaixo && acima > abaixo ? Math.max(GAP, r.top - h - GAP) : r.bottom + GAP;
			popover.style.top = `${top}px`;
			popover.style.left = `${Math.min(
				Math.max(GAP, r.left),
				window.innerWidth - popover.offsetWidth - GAP
			)}px`;
		};
		const aoRolar = (ev) => {
			if (ev && lista.contains(ev.target)) return;
			posicionar();
		};

		const aberto = () => campo.getAttribute("aria-expanded") === "true";

		const open = () => {
			if (aberto()) return;
			document.dispatchEvent(
				new CustomEvent("basecoat:popover", { detail: { source: root } })
			);
			const itens = desenhar();
			campo.setAttribute("aria-expanded", "true");
			popover.hidden = false;
			if (usaTopLayer) {
				try {
					popover.showPopover();
				} catch (_) {
					/* já aberto ou fora do documento: segue no fluxo normal */
				}
				posicionar();
				window.addEventListener("scroll", aoRolar, true);
				window.addEventListener("resize", aoRolar);
			}
			// Abre já no horário escolhido (ou no mais próximo depois dele), como no Google Agenda.
			const atual = valor || "08:00";
			let i = itens.findIndex((item) => item.hora >= atual);
			if (i < 0) i = itens.length - 1;
			realcar(i, false);
			const el = lista.querySelectorAll(".timepicker-opcao")[i];
			if (el) lista.scrollTop = el.offsetTop - lista.clientHeight / 2 + el.offsetHeight / 2;
		};

		const close = () => {
			if (!aberto()) return;
			campo.setAttribute("aria-expanded", "false");
			campo.removeAttribute("aria-activedescendant");
			if (usaTopLayer) {
				try {
					popover.hidePopover();
				} catch (_) {
					/* já fechado */
				}
				window.removeEventListener("scroll", aoRolar, true);
				window.removeEventListener("resize", aoRolar);
			}
			popover.hidden = true;
			realcado = -1;
		};

		// Texto digitado vira horário ao sair do campo ou com Enter; inválido volta ao anterior.
		const confirmarDigitado = () => {
			const lido = interpretar(campo.value);
			if (lido) escolher(lido);
			else campo.value = valor;
		};

		campo.addEventListener("focus", () => {
			campo.select();
			open();
		});
		campo.addEventListener("click", open);
		campo.addEventListener("input", () => {
			if (!aberto()) open();
			const lido = interpretar(campo.value);
			if (!lido) return;
			const itens = opcoes();
			const i = itens.findIndex((item) => item.hora >= lido);
			if (i >= 0) realcar(i);
		});
		campo.addEventListener("keydown", (ev) => {
			const total = lista.querySelectorAll(".timepicker-opcao").length;
			if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
				ev.preventDefault();
				if (!aberto()) return open();
				realcar((realcado < 0 ? 0 : realcado) + (ev.key === "ArrowDown" ? 1 : -1));
			} else if (ev.key === "PageDown" || ev.key === "PageUp") {
				ev.preventDefault();
				realcar(realcado + (ev.key === "PageDown" ? 4 : -4));
			} else if (ev.key === "Enter") {
				ev.preventDefault();
				const el = lista.querySelectorAll(".timepicker-opcao")[realcado];
				const digitado = interpretar(campo.value);
				if (digitado && digitado !== valor && (!el || el.dataset.hora !== digitado))
					escolher(digitado);
				else if (aberto() && el && total) escolher(el.dataset.hora);
				else confirmarDigitado();
				close();
			} else if (ev.key === "Escape") {
				if (!aberto()) return;
				ev.preventDefault();
				ev.stopPropagation();
				campo.value = valor;
				close();
			} else if (ev.key === "Tab") {
				confirmarDigitado();
				close();
			}
		});
		campo.addEventListener("blur", () => {
			// O clique numa opção acontece antes (pointerdown); aqui só confirma o que foi digitado.
			setTimeout(() => {
				if (document.activeElement === campo) return;
				confirmarDigitado();
				close();
			}, 120);
		});

		lista.addEventListener("pointerdown", (ev) => {
			const el = ev.target.closest(".timepicker-opcao");
			if (!el) return;
			ev.preventDefault(); // não tira o foco do campo
			escolher(el.dataset.hora);
			close();
		});
		lista.addEventListener("pointermove", (ev) => {
			const el = ev.target.closest(".timepicker-opcao");
			if (!el) return;
			const i = Array.prototype.indexOf.call(lista.children, el);
			if (i !== realcado) realcar(i, false);
		});

		document.addEventListener("pointerdown", (ev) => {
			if (!aberto() || root.contains(ev.target) || popover.contains(ev.target)) return;
			close();
		});
		document.addEventListener("basecoat:popover", (ev) => {
			if (ev.detail?.source !== root) close();
		});

		Object.defineProperty(root, "value", {
			configurable: true,
			get: () => valor || null,
			set: (proximo) => {
				escolher(proximo, false);
			},
		});
		root.open = open;
		root.close = close;

		campo.value = valor;
		root.dataset.timepickerInitialized = "true";
		root.dispatchEvent(new CustomEvent("basecoat:initialized"));
	};

	if (window.basecoat) {
		window.basecoat.register(
			"timepicker",
			".timepicker:not([data-timepicker-initialized])",
			initTimepicker
		);
	}
})();
