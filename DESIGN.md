---
name: Gris
description: Portal de gestão de Grupos Escoteiros — painel familiar de produto, jovial, com o mascote Gris e as cores dos ramos.
colors:
  primary: "#1f6aa5"
  primary-hover: "#195a8d"
  primary-foreground: "#ffffff"
  tint: "#e5f0f9"
  tint-foreground: "#1f6aa5"
  background: "#ffffff"
  card: "#ffffff"
  foreground: "#151a1e"
  muted-foreground: "#5d6873"
  soft: "#f3f5f7"
  soft-2: "#eceff2"
  border: "#e6e9ed"
  card-line: "#f1f3f5"
  success: "#16a34a"
  success-bg: "#dcfce7"
  success-ink: "#15803d"
  warning: "#f59e0b"
  warning-bg: "#fef3c7"
  warning-ink: "#92400e"
  warning-foreground: "#3a2400"
  destructive: "#e11d48"
  destructive-bg: "#ffe4e6"
  destructive-ink: "#be123c"
  violet-bg: "#ede9fe"
  violet-ink: "#6d28d9"
  magenta-bg: "#fce7f3"
  magenta-ink: "#be185d"
  teal-bg: "#ccfbf1"
  teal-ink: "#0f766e"
  ramo-filhotes: "#E14B0E"
  ramo-lobinho: "#FCB81F"
  ramo-escoteiro: "#94C11F"
  ramo-senior: "#A9133D"
  ramo-pioneiro: "#E30613"
  chart-1: "#4477AA"
  chart-2: "#EE6677"
  chart-3: "#228833"
  chart-4: "#CCBB44"
  chart-5: "#66CCEE"
  chart-6: "#AA3377"
  chart-7: "#BBBBBB"
typography:
  display:
    fontFamily: "Bricolage Grotesque, Figtree Variable, system-ui, sans-serif"
    fontSize: "clamp(2.5rem, 5vw, 4rem)"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.02em"
    fontVariation: "'opsz' 72"
  headline:
    fontFamily: "Bricolage Grotesque, Figtree Variable, system-ui, sans-serif"
    fontSize: "clamp(1.875rem, 3.2vw, 2.375rem)"
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: "-0.015em"
    fontVariation: "'opsz' 72"
  number:
    fontFamily: "Bricolage Grotesque, Figtree Variable, system-ui, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 600
    lineHeight: 1.05
    letterSpacing: "-0.02em"
    fontFeature: "'tnum'"
    fontVariation: "'opsz' 72"
  title:
    fontFamily: "Bricolage Grotesque, Figtree Variable, system-ui, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Figtree Variable, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.5
  body-strong:
    fontFamily: "Figtree Variable, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 500
    lineHeight: 1.3
  label:
    fontFamily: "Figtree Variable, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 500
    lineHeight: 1.25
  caption:
    fontFamily: "Figtree Variable, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.35
rounded:
  sm: "6px"
  md: "8px"
  lg: "10px"
  item: "12px"
  xl: "14px"
  full: "9999px"
spacing:
  unit: "4px"
  hairline-gap: "2px"
  tight: "6px"
  stack: "8px"
  row: "10px"
  control-gap: "12px"
  gutter-min: "16px"
  toolbar-gap: "20px"
  section-gap: "22px"
  card-pad: "24px"
  gutter-max: "36px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-foreground}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    padding: "0 16px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-outline:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    padding: "0 16px"
    height: "36px"
  button-outline-hover:
    backgroundColor: "{colors.soft}"
  button-destructive:
    backgroundColor: "{colors.destructive-bg}"
    textColor: "{colors.destructive-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    padding: "0 16px"
    height: "36px"
  input:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    typography: "{typography.body}"
    rounded: "{rounded.lg}"
    height: "40px"
  card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.xl}"
    padding: "24px"
  dialog:
    backgroundColor: "{colors.card}"
    rounded: "{rounded.xl}"
    width: "512px"
  badge-success:
    backgroundColor: "{colors.success-bg}"
    textColor: "{colors.success-ink}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
  badge-warning:
    backgroundColor: "{colors.warning-bg}"
    textColor: "{colors.warning-ink}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
  badge-destructive:
    backgroundColor: "{colors.destructive-bg}"
    textColor: "{colors.destructive-ink}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
  badge-info:
    backgroundColor: "{colors.tint}"
    textColor: "{colors.tint-foreground}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
  status-pill-ok:
    backgroundColor: "{colors.success-bg}"
    textColor: "{colors.success-ink}"
    rounded: "{rounded.full}"
    padding: "0 10px"
    height: "24px"
  status-pill-danger:
    backgroundColor: "{colors.destructive-bg}"
    textColor: "{colors.destructive-ink}"
    rounded: "{rounded.full}"
    padding: "0 10px"
    height: "24px"
  chip:
    backgroundColor: "{colors.soft}"
    textColor: "{colors.foreground}"
    typography: "{typography.label}"
    rounded: "{rounded.full}"
    padding: "0 12px"
    height: "32px"
  nav-item:
    textColor: "{colors.muted-foreground}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.item}"
    padding: "8px 12px"
    height: "40px"
  nav-item-hover:
    backgroundColor: "{colors.soft}"
    textColor: "{colors.foreground}"
  nav-item-active:
    backgroundColor: "{colors.soft-2}"
    textColor: "{colors.foreground}"
  shortcut-circle:
    backgroundColor: "{colors.tint}"
    textColor: "{colors.tint-foreground}"
    rounded: "{rounded.full}"
    size: "58px"
  shortcut-circle-hot:
    backgroundColor: "{colors.warning}"
    textColor: "{colors.warning-foreground}"
  kanban-column:
    backgroundColor: "{colors.soft}"
    rounded: "{rounded.xl}"
    padding: "10px"
    width: "272px"
  kanban-card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.lg}"
    padding: "12px 14px"
  table-header:
    textColor: "{colors.muted-foreground}"
    typography: "{typography.caption}"
    padding: "12px 12px 6px"
  table-row-hover:
    backgroundColor: "{colors.soft}"
---

# Design System: Gris

## Overview

**Creative North Star: "A Sede de Sábado"**

O Gris é o painel de um grupo escoteiro, não de uma empresa: um painel de produto familiar (a família Linear / shadcn, bem acabada) que fala como gente do grupo. A base é branca, limpa e calma; a personalidade entra por três portas só, e todas medidas: o mascote Gris (lobinho ilustrado) reagindo ao estado da pessoa, os títulos e números grandes em Bricolage Grotesque, e o azul do Gris — derivado do petróleo do logo — como única cor de ação. Todo o resto é cinza frio, discreto, para que pendências reais (vencido, atrasado, em aberto) sejam o que salta aos olhos.

A densidade é de ferramenta de gestão: tabelas sem bordas, linhas de 40–48px, cartões com borda quase invisível e sombra curta. A jovialidade não vem de cor espalhada nem de gradiente; vem do tom informal ("Oi, Marina!"), de círculos de atalho em tinta clara, de pílulas arredondadas para contexto e de um mascote que pula ao entrar. Celular e computador têm o mesmo peso: a tabela vira lista própria no celular, o diálogo vira folha que sobe de baixo, e a barra inferior flutuante substitui a lateral.

Rejeições confirmadas pelo dono do produto e pelo redesign: o mural de cartões-atalho com descrição; selo colorido em cada linha para dado descritivo; métrica-herói com barra de progresso decorativa; gradientes; pesos 700/800; cartão dentro de cartão; caixa-alta em cabeçalho de tabela e de coluna.

**Key Characteristics:**
- Fundo branco puro (#ffffff), cartões brancos separados por borda #f1f3f5 e sombra curta, nunca por cor de fundo.
- Uma cor de ação (azul Gris); âmbar, vermelho e verde só para estado, sempre como par fundo + tinta.
- Duas vozes tipográficas: Bricolage Grotesque (títulos, números de destaque) e Figtree (todo o resto), pesos 600 / 500 / 400.
- Cores dos ramos intocáveis e sempre junto do nome do ramo, como bolinha de 8px.
- Mascote Gris nos estados vazios e na saudação; ícones Lucide em traço fino em todo o resto.
- Modo escuro completo via classe `.dark`, com os mesmos papéis e pares de estado.

## Colors

Uma paleta fria e quase monocromática, com um único azul vivo para ação e pares pastel/tinta reservados a estado.

### Primary
- **Azul Gris** (#1f6aa5): botão primário, link de ação ("Ver calendário"), ícone do item ativo da barra lateral, fundo do item ativo da barra inferior, barra do Gantt, anel de foco, contorno de alvo de arraste. Escurece para **Azul Gris Fundo** (#195a8d) no hover do botão e do link.
- **Névoa Azul** (#e5f0f9) com tinta **Azul Gris** (#1f6aa5): fundo dos círculos de atalho, dos ícones de módulo, dos selos informativos, da linha de resultado final do demonstrativo e da seleção de texto. É a forma "suave" do azul; nunca carrega texto longo.

### Secondary
- **Âmbar de Aviso** (#f59e0b): só estado de atenção — ponto de "vence em breve", coluna "Validar", círculo de atalho "quente" (com tinta #3a2400). Em texto e selo vira o par **Creme Âmbar** (#fef3c7) + **Âmbar Queimado** (#92400e).
- **Vermelho Alerta** (#e11d48): só estado negativo — ponto de "atrasado/vencido", coluna "Atrasado", grupo de saídas. Em texto e selo vira o par **Rosa Claro** (#ffe4e6) + **Carmim** (#be123c). O botão destrutivo usa o par, não o vermelho sólido.
- **Verde Ok** (#16a34a): só estado positivo — coluna "Concluído", grupo de entradas. Em texto e selo vira o par **Menta** (#dcfce7) + **Verde Mata** (#15803d).

### Tertiary
- **Pares de prioridade da recepção**: Violeta (#ede9fe / #6d28d9), Magenta (#fce7f3 / #be185d) e Verde-azulado (#ccfbf1 / #0f766e). Usados nos selos e molduras do quadro de novos associados ("registro definitivo", "sem número", "só falta acolhida") e no selo de quadro "projeto" das tarefas. Azul não entra aqui: colide com "Visita confirmada" e com o Pioneiro.
- **Cores dos ramos** (intocáveis): Filhotes #E14B0E, Lobinho #FCB81F, Escoteiro #94C11F, Sênior #A9133D, Pioneiro #E30613. Também usadas nos logos em `gris/public/images/logos_ramos/`.
- **Paleta de gráficos Paul Tol Bright** (segura para daltonismo): #4477AA, #EE6677, #228833, #CCBB44, #66CCEE, #AA3377, #BBBBBB, na ordem `--chart-1` a `--chart-7`; no escuro, #63A3D3, #F28E88, #4DB266, #E6DD77, #8AD0EC, #C97BAD, #DDDDDD.

### Neutral
- **Branco Sede** (#ffffff): fundo da página, da barra lateral, dos cartões, popovers e diálogos.
- **Grafite Gris** (#151a1e): texto principal, títulos, números.
- **Cinza Ardósia** (#5d6873): texto secundário, rótulos, cabeçalhos de tabela, ícones em repouso, itens da barra lateral em repouso.
- **Cinza Névoa** (#f3f5f7): hover de linha e de item, fundo das colunas de quadro, chips, iniciais, trilho das abas, faixa de seção do demonstrativo.
- **Cinza Névoa 2** (#eceff2): item ativo na barra lateral e no índice "Nesta página"; hover sobre algo já cinza (iniciais e chip dentro de linha em hover).
- **Linha** (#e6e9ed): borda de campo, de botão contorno, divisórias internas (entre indicadores, linha-guia de subpágina), eixos de gráfico.
- **Linha de Cartão** (#f1f3f5): borda quase invisível de cartão e de cartão de quadro.

### Modo escuro
Ativado pela classe `.dark` no `<html>`; os papéis são os mesmos.

| Papel | Claro | Escuro |
| :--- | :--- | :--- |
| background / sidebar | #ffffff | #0f1417 |
| card / popover / dialog | #ffffff | #151c20 |
| foreground | #151a1e | #eceff1 |
| muted-foreground | #5d6873 | #9ba8b1 |
| primary / ring | #1f6aa5 | #64b2e8 (texto sobre ele #0a1a25) |
| primary-hover | #195a8d | #7fc0ee |
| tint / tint-foreground | #e5f0f9 / #1f6aa5 | #183244 / #8cc6ef |
| soft / soft-2 | #f3f5f7 / #eceff2 | #1c252a / #222d33 |
| border / card-line | #e6e9ed / #f1f3f5 | #26323a / #1c252b |
| success / -bg / -ink | #16a34a / #dcfce7 / #15803d | #4ade80 / #12301e / #86efac |
| warning / -bg / -ink | #f59e0b / #fef3c7 / #92400e | #fbbf24 / #3a2c0c / #fcd34d |
| destructive / -bg / -ink | #e11d48 / #ffe4e6 / #be123c | #fb7185 / #3d1520 / #fda4af |
| violet-bg / -ink | #ede9fe / #6d28d9 | #2a2145 / #c4b5fd |
| magenta-bg / -ink | #fce7f3 / #be185d | #3b1430 / #f9a8d4 |
| teal-bg / -ink | #ccfbf1 / #0f766e | #0f2f2b / #5eead4 |

No escuro a profundidade vem do degrau fundo (#0f1417) → cartão (#151c20); as sombras viram preto translúcido.

### Named Rules
**A Regra do Azul Único.** O azul Gris é a única cor de ação. Se um elemento não é clicável nem está em foco ou selecionado, ele não é azul (exceções: a tinta azul suave dos círculos de atalho e ícones de módulo, que são clicáveis, e a pastilha de ícone dos títulos de cartão e dos fatos da ficha, que orienta o olho — em névoa azul, e só enche de azul cheio no efeito de água ao passar o mouse; e o caminho já percorrido em linhas de progresso — linha do ciclo do projeto e etapas de aprovação —, decisão do dono do produto em 04/12/2026).

**A Regra do Par Fundo/Tinta.** Estado se escreve com o par pastel + tinta escura (`*-bg` + `*-ink`), nunca com texto branco sobre cor saturada. A cor sólida (`--success`, `--warning`, `--destructive`) só aparece em pontos de 7–9px, bolinhas de coluna e no círculo de atalho "quente".

**A Regra do Ramo Intocável.** As cores `--ramo-*` nunca mudam e só aparecem coladas ao nome do ramo, como bolinha (8px) + nome. Nunca como fundo tingido, borda colorida ou cor de destaque de outra coisa. Exceção: o emblema oficial do ramo (recorte do círculo de `gris/public/images/logos_ramos/Logo_ramo_*_principal.png`, sem a palavra, em `emblema-<ramo>.webp` de 160px) no cartão de identidade da ficha do associado.

## Typography

**Display Font:** Bricolage Grotesque (variável 200–800, eixo `opsz`), com Figtree Variable e system-ui de reserva
**Body Font:** Figtree Variable (100–900), com system-ui e sans-serif de reserva

Ambas servidas localmente de `gris/public/design_system/fonts/` (nunca Google Fonts), com subsets latin e latin-ext.

**Character:** Bricolage dá aos títulos e números um desenho de cartaz, levemente excêntrico e simpático — é onde mora a jovialidade; Figtree é geométrica, limpa e muito legível em 13–15px, e carrega toda a interface. O par só funciona porque Bricolage aparece pouco.

### Hierarchy
- **Display** (Bricolage 600, clamp(2.5rem, 5vw, 4rem), altura 1, −0.02em, opsz 72; 2.25rem no celular): o dado-herói da saudação ("Sábado" — o próximo compromisso). Um por tela, no máximo.
- **Headline** (Bricolage 600, clamp(1.875rem, 3.2vw, 2.375rem), altura 1.1, −0.015em, opsz 72): `h1` da página e saudação ("Oi, Marina!"). No celular, 1.625rem. Telas de módulo usam clamp(1.75rem, 2.6vw, 2.125rem).
- **Number** (Bricolage 600, 2.25rem, altura 1.05, −0.02em, tabular): valor de indicador (faixa de KPIs, saldo). 1.875rem no celular. Unidade em Figtree 400 0.9375rem cinza ao lado.
- **Title** (Bricolage 600, 1.0625–1.125rem, −0.01em): título de cartão (`h2`/`h3` do cabeçalho). Título de diálogo: 1.1875rem, altura 1.25.
- **Body** (Figtree 400, 0.9375rem / 15px, altura 1.5): texto de tabela, de campo, de lista. Texto de linha secundária: 0.875rem cinza.
- **Body strong** (Figtree 500, 0.9375rem, altura 1.3): título de item de lista, de cartão de quadro e de item da barra lateral.
- **Label** (Figtree 500, 0.875rem): rótulo de campo, botão, chip, rótulo de indicador, rótulo de valor ("Próximo compromisso"), título de coluna de quadro (600).
- **Caption** (Figtree 400, 0.8125rem / 13px, cinza): cabeçalho de tabela, metadados, prazo do cartão de quadro, data. Iniciais em círculo: 0.6875rem 600, +0.02em.

### Named Rules
**A Regra das Duas Vozes.** Bricolage só em `h1`–`h3`, no dado-herói, em números de destaque e na marca "Gris". Título de coluna de quadro, título de cartão de tarefa, rótulos e tabela ficam em Figtree, mesmo quando são "títulos".

**A Regra do Peso Leve.** Títulos 600, rótulos e botões 500, texto 400. Nada de 700 ou 800 — o tema força 600 nos títulos mesmo com `.font-bold`.

**A Regra do Número Tabular.** Todo número que se compara (valores, datas, contagens, dias restantes) usa `font-variant-numeric: tabular-nums`, em Figtree ou Bricolage. Nunca fonte monoespaçada para números.

## Layout

**Shell.** Barra lateral clara de 17rem (272px) à esquerda, mesma cor do fundo e sem linha divisória; topo marcado por logo de 36px + "Gris" (Bricolage 600 1.1875rem) + nome da UEL em caption. Itens com 2px de intervalo, subpáginas recuadas com uma linha-guia de 1px. Rodapé com o usuário. No desktop a barra pode recolher para só ícones. Barra superior sem borda, translúcida (fundo a 92% com desfoque de 10px), altura mínima 68px: alternância da lateral + breadcrumb à esquerda, busca (até 21rem, com atalho "Ctrl K") ao centro-direita, tarefas (com contador) e assistente à direita.

**Página.** Conteúdo em largura total, sem largura máxima de leitura: margem lateral `clamp(1rem, 2.4vw, 2.25rem)`, 8px no topo e 48px embaixo (112px no celular, por causa da barra inferior). Blocos verticais da página com 22px (1.375rem) de intervalo; 18px no celular. Cabeçalho de página = `h1` + descrição cinza + ações à direita, com 20px até o próximo bloco.

**Ritmo.** Unidade de 4px (Tailwind v4, `--spacing: 0.25rem`). Valores recorrentes: 2px entre itens de navegação, 6px dentro de chips e pílulas, 8px entre chips, 10px de padding vertical de célula, 12px entre ícone e texto em linhas, 14px de intervalo entre colunas de quadro, 16px de intervalo entre filtros, 24px de padding de cartão (22×26px nos cartões da página inicial).

**Tabela no formato de referência.** Direto no cartão, sem bordas nem zebra. Cabeçalho em caption cinza 400, sem fundo e sem caixa-alta; seta de ordenação invisível até o hover ou até a coluna estar ordenada (aí o cabeçalho fica em grafite). Células 10×12px; primeira e última coluna com 20px de recuo para alinhar ao cartão. Coluna principal: iniciais num círculo cinza de 32px + nome (400) + linha secundária em caption cinza. Ramo como chip cinza arredondado com bolinha da cor do ramo. Status em pílula com bolinha, alinhado à direita. Hover pinta a linha inteira de ponta a ponta em cinza névoa. Nome e seção quebram linha para a tabela caber sem rolagem a partir de 1280px. Em matrizes largas (demonstrativo), a primeira coluna fica fixa ao rolar, seções viram faixas cinza e a linha de resultado final fica em névoa azul.

**Filtros como barra.** Filtros ficam direto na página, sem cartão: campos de 12rem lado a lado, o de busca por nome flexível (mín. 14rem), ações ("Colunas", "Aplicar", "Limpar") à direita. Abaixo de 768px a barra empilha e recolhe num botão contorno "Filtros", deixando só a busca por nome visível.

**Quadros (kanban).** Um componente só para todo quadro do portal (tarefas, funil e fila da recepção, projetos, captação, sugestões): `design_system/css/kanban.css` + macros `kanban_quadro`/`kanban_coluna` em `components/composed/kanban.html.jinja`; quadros montados em JS emitem as mesmas classes `kanban-*`. Sem cartão em volta. Colunas de no mínimo 17rem em cinza névoa, raio 14, padding 10px, sem borda nem sombra; cabeçalho com bolinha (`data-tom`: neutro, azul, vermelho, âmbar, verde ou a cor do ramo), título em Figtree 600 0.875rem, contagem numa pílula branca e, se preciso, uma nota cinza abaixo (vagas do ramo). Cartões brancos com 10px de intervalo: selos no topo, título 500, subtítulo cinza, rodapé. O quadro tem a altura da tela (`100dvh − 6rem`, no celular `− 11rem`) e cada coluna rola por dentro, para a barra de rolagem horizontal ficar sempre à vista.

**Faixa de indicadores.** Um único cartão dividido em colunas por linhas verticais de 1px (primeira coluna 1.6× mais larga), cada uma com rótulo, número e percentual colorido pelo estado. No celular vira grade 2×N com a primeira célula ocupando a linha toda.

**Formulário longo.** Coluna principal + índice "Nesta página" fixo de 13rem à direita (só ≥1280px). Barra de ações fixa no rodapé, translúcida com desfoque, raio 14 e sombra de popover; no celular sobe para 92px do fundo, acima da barra inferior.

**Celular.** Breakpoints em uso: 640px (diálogo vira folha), 768px (shell, tabelas, filtros e colunas da página inicial), 1024px (barra inferior some), 1280px (índice do formulário). Abaixo de 768px:
- Tabela vira lista própria (iniciais + nome + status à direita, metadados numa segunda linha), nunca rolagem lateral.
- Matriz (demonstrativo) vira seletor de mês em botões roláveis + lista vertical de linhas rótulo/valor.
- Tabela de formulário empilha: cada linha vira bloco com o rótulo da coluna em caption acima do valor e a ação de excluir no canto.
- Atalhos viram uma faixa horizontal rolável com encaixe, sangrando até a borda da tela.
- Lista de abas rola na horizontal em vez de alargar a página.
- Grades de duas colunas viram uma.

## Elevation & Depth

Híbrido contido: a página é plana e branca, e a profundidade vem de uma sombra curta e difusa nos cartões somada a uma borda quase invisível. Colunas de quadro e faixas de seção ficam "afundadas" em cinza névoa sem sombra nenhuma; o que está dentro delas (cartões) flutua levemente. Sombra maior só para o que paira sobre a página (popovers, menus, diálogos, barra de ações fixa). No escuro, o degrau entre fundo e cartão faz a maior parte do trabalho.

### Shadow Vocabulary
- **Cartão** (`box-shadow: 0 1px 2px #0f172a0d, 0 6px 20px -8px #0f172a1f`; escuro `0 1px 2px #00000040, 0 6px 20px -8px #00000066`): todo `.card`, sempre com a borda `--card-line`.
- **Popover** (`box-shadow: 0 4px 8px -2px #0f172a14, 0 18px 40px -12px #0f172a40`; escuro `0 4px 8px -2px #00000066, 0 18px 40px -12px #000000aa`): select, datepicker, menu, command, barra de ações fixa.
- **Diálogo** (`box-shadow: 0 24px 60px -12px #0f172a66`): caixa do diálogo modal.
- **Cartão de quadro** (`box-shadow: 0 1px 2px rgb(15 23 42 / .08), 0 0 0 1px var(--card-line)`; hover acrescenta `0 8px 18px -10px rgb(15 23 42 / .25)` e troca o anel por `--border`): a borda é desenhada pela própria sombra.
- **Moldura de prioridade** (`box-shadow: 0 0 0 1.5px <tinta>`): contorno inteiro do cartão da recepção na tinta do estado (violeta, magenta, verde-azulado, verde).
- **Mascote** (`filter: drop-shadow(0 10px 14px rgb(15 23 42 / .15))`): só na ilustração da saudação.

### Named Rules
**A Regra da Borda Quase Invisível.** Cartão é branco sobre branco: quem separa é a borda #f1f3f5 mais a sombra curta. Não use fundo cinza para separar cartões, nem sombra mais pesada que a de cartão para coisas que não pairam.

**A Regra da Coluna Afundada.** Agrupadores (colunas de quadro, faixas de seção, cartão do Gantt) são cinza névoa sem borda e sem sombra. Só o conteúdo dentro deles ganha elevação.

## Shapes

Cantos suaves e consistentes, derivados de `--radius` = 10px: selos 6px, itens de menu e botões de mês 8px, botões e campos 10px, itens de lista e de navegação 12px, cartões, colunas de quadro e diálogos 14px. O arredondado total (9999px) é reservado a chips de contexto, pílulas de status, contadores e etiquetas de ramo; o círculo, a avatares/iniciais, círculos de atalho (58px; 54px no celular), ícones de módulo (36px), pontos de estado e bolinhas de ramo. No celular o diálogo vira folha com raio 14 só em cima. A barra inferior flutuante é uma pílula de 34px de raio. Linhas topográficas finas (curvas de nível em azul a 22% de opacidade; 16% no celular) ficam atrás do mascote na saudação e no cartão de identidade da ficha do associado (26%, desbotando para a esquerda) — o único elemento decorativo.

**A Regra do Botão Não-Pílula.** Botão tem 10px de raio, sempre. Pílula é para o que informa (chip, status, contagem), não para o que age.

## Components

### Buttons
Sóbrios e firmes; o primário é o único bloco de cor cheia da tela.
- **Shape:** cantos suaves (10px). Alturas Basecoat: 36px padrão (padding 0 16px), 32px `sm` (0 12px), 40px `lg` (0 24px). Texto Figtree 500.
- **Primary:** azul Gris com texto branco; hover escurece para #195a8d.
- **Outline:** fundo de cartão, borda #e6e9ed, sem sombra; hover cinza névoa. É o botão secundário padrão ("Criar usuários pendentes", "Limpar", "Filtros").
- **Ghost:** sem fundo; hover cinza. Ações de ícone na barra superior.
- **Destructive:** par rosa claro + carmim (não vermelho sólido); hover mistura 20% do vermelho no fundo.
- **Press:** todo botão habilitado encolhe para `scale(0.97)` ao pressionar; transição de 160ms em `cubic-bezier(0.23, 1, 0.32, 1)`.
- **Tamanho pequeno:** sempre a classe combinada `btn-sm-<variante>`; nunca `btn-outline btn-sm`.
- **Alternância (aria-pressed):** botões de fixar e de mês ficam preenchidos quando ativos (fixar: azul; mês: grafite com texto branco).

### Chips
- **Contexto (saudação):** pílula cinza névoa de 32px, texto Figtree 500 0.875rem, ícone Lucide cinza à esquerda, texto truncado com reticências. Variante link sem fundo, azul no hover.
- **Etiqueta em tabela/lista:** pílula cinza de 24px, 0.8125rem, com bolinha de 7px quando é ramo.
- **Ramo fora da tabela:** sem fundo nenhum — bolinha de 8px na cor oficial + nome em Figtree 500.
- **Contadores:** pílula de 22px com borda de 2px na cor do fundo (atalhos: grafite com texto branco; coluna de quadro: branca com texto cinza 600).

### Badges e pílulas de status
- **Selo (`badge`):** raio 6px, Figtree 500 0.75rem, sem borda; variantes só de estado — sucesso, aviso, destrutivo, informativo (névoa azul), secundário (cinza), contorno (cinza).
- **Pílula de status em tabela:** 24px, raio total, bolinha de 7px em `currentColor` + texto 500 no par de estado ("Válido", "Vencido", "Pendente"). Sempre alinhada à direita da linha.
- **Dias restantes:** texto colorido pela tinta do estado (cinza / âmbar / carmim), sem fundo.

### Cards / Containers
- **Corner Style:** 14px.
- **Background:** branco (#ffffff; escuro #151c20).
- **Shadow Strategy:** sombra de cartão (ver Elevation & Depth).
- **Border:** 1px #f1f3f5.
- **Internal Padding:** 24px (padrão Basecoat, com 24px entre cabeçalho e corpo); cartões da página inicial 22×26px (18px no celular). Cabeçalho = título Title + descrição caption cinza; link de ação azul à direita ("Ver calendário ›").
- **Lista dentro de cartão:** linhas sem divisória, hover cinza com raio 12 sangrando 8px para fora do texto.

### Inputs / Fields
- **Style:** fundo de cartão, borda 1px #e6e9ed, raio 10px, sem sombra, altura única de 40px para texto, select e datepicker lado a lado; texto 0.9375rem. Rótulo Figtree 500 acima.
- **Focus:** anel na cor `--ring` (azul Gris) do Basecoat.
- **Select / datepicker:** popover na top layer, raio 10px, sombra de popover; opções com raio 8px. Datas sempre pela macro `datepicker`, nunca `<input type="date">`.
- **Busca global:** gatilho de 40px na barra superior com ícone de lupa, texto "Buscar no portal…" e tecla "Ctrl K".
- **Error / Disabled:** desabilitado a 45–55% de opacidade com cursor bloqueado; erro pela cor destrutiva do Basecoat + mensagem orientada à ação.
- **Obrigatório:** asterisco depois do rótulo em `span.req` (cor destrutiva, `aria-hidden`); quem anuncia a obrigatoriedade é o `required` do campo.
- **Interruptor (`role="switch"`):** desligado em trilho cinza #7d8994 (escuro #4a5864), com 3:1 sobre o cartão; ligado em azul Gris.

### Navigation
- **Barra lateral:** itens de 40px, padding 8×12px, raio 12px, Figtree 500 0.9375rem em cinza ardósia; hover cinza névoa com texto grafite; ativo cinza névoa 2 com texto grafite e ícone azul. Subitens de 34px, 0.875rem, sem ícone, com linha-guia à esquerda. Chevron indica grupo expansível.
- **Breadcrumb:** Figtree 500 0.875rem cinza, página atual em grafite.
- **Barra inferior (celular, <1024px):** pílula branca flutuante, 68px de altura, até 560px de largura, centralizada a 16px do fundo, sombra azulada suave; Início fixo + até quatro atalhos que cada pessoa escolhe em Preferências (sem escolha, Calendário, Associados e Financeiro, conforme o acesso); ícone de 24px e rótulo curto de 11px 500 ("Novos", "Adultos", "Tarefas"), com reticências como segurança e o nome inteiro no `aria-label`; ativo (pelo prefixo do módulo) vira pílula cheia em azul Gris, 52px de altura e raio 26, um pouco mais larga que os outros itens, com ícone e rótulo em branco (a tinta do primário); foco com contorno azul de 2px.
- **Abas:** trilho cinza névoa, abas Figtree 500; rolam na horizontal quando não cabem.
- **Índice "Nesta página":** links de 0.875rem 500 cinza, hover cinza névoa, atual cinza névoa 2.

### Dialogs
- **Desktop:** caixa centralizada de até 512px, raio 14, borda #e6e9ed, sombra de diálogo; título Bricolage 600 1.1875rem; corpo rolável com cabeçalho e rodapé fixos.
- **Celular (<640px):** folha presa ao fundo, largura total, até 92dvh, raio 14 só nos cantos de cima.

### Saudação com mascote (assinatura)
Cartão largo (mín. 300px de altura) em duas colunas: texto à esquerda (headline "Oi, Nome!", data cinza, rótulo "Próximo compromisso", dado-herói em Display, chips de contexto, link "Ver agenda") e arte à direita (até 40%): curvas de nível azuis atrás do mascote Gris, que entra com um pulinho. No celular a arte encolhe para uma coluna de 7rem com o mascote de 128px no canto.

### Atalhos circulares (assinatura)
Faixa de até 7 atalhos: círculo de 58px em névoa azul com ícone azul, rótulo Figtree 500 0.875rem centralizado embaixo (largura 92px). Hover sobe 2px; press encolhe para 0.94. Atalho "quente" (há pendência) vira círculo âmbar sólido; contador em pílula grafite no canto. A escolha e a ordem dos atalhos ficam em Preferências (`/preferencias`), não na página inicial; sem atalho fixado, a faixa mostra uma linha cinza com o link para lá.

### Preferências
`/preferencias`, aberta pelo menu do usuário ("Preferências", entre os acessos e o tema). Dois cartões irmãos (lado a lado a partir de 1024px): "Barra do celular" e "Página inicial", cada um com pastilha de seção, descrição curta, contagem "3 de 4" e status de salvamento à direita. No computador, uma prévia em cinza névoa mostra a pílula da barra (vagas livres como pontos) ou os círculos da página inicial; no celular a prévia da barra é a própria barra inferior, que muda na hora. Lista em dois grupos: fixados (com ↑/↓ e botão "Fixado" em azul cheio, `aria-pressed`) e "Outros módulos que você acessa" (ícone em cinza névoa, botão "Fixar" com contorno; desabilitado no limite, com a linha "Limite de 4 atalhos. Desafixe um para trocar."). Na barra, o Início abre a lista travado ("Sempre aparece", cadeado). **Salva sozinho**, sem botão: "Salvando…", "Salvo" com check em verde-tinta, erro em vermelho-tinta com "Tentar de novo". Linha que troca de lugar desliza 180ms (desligado em movimento reduzido). Abaixo de 480px o botão vira só ícone.

### Lista "Precisa da sua atenção" (assinatura)
Cartão com título e contagem cinza ("3 itens"); itens em duas colunas (uma no celular), cada um com ponto de estado de 9px (vermelho/âmbar), título body-strong, detalhe em cinza e chevron à direita; a linha inteira é link com hover cinza. Vazio: mascote `gris-excited` de 88px + título 500 ("Tudo em dia por aqui.") + texto cinza.

### Cartão de quadro
Branco, raio 10px, padding 12×14px, anel de 1px desenhado pela sombra; selos no topo, título body-strong, rodapé caption com prazo (carmim 500 quando atrasado, âmbar quando próximo). Lixeira aparece só no hover/foco (sempre visível em telas sem hover). Arrastando: 45% de opacidade; coluna-alvo ganha névoa azul com contorno interno azul de 2px.

### Gráficos
Sempre ECharts via `window.GrisCharts`: paleta Paul Tol em `--chart-*`, texto Figtree 13px cinza, eixos e linhas de grade em `--border` (grade tracejada), sem marcas de eixo, tooltip em fundo de cartão com borda, legenda no topo à esquerda com ícone circular de 9px, `aria` ligado; redesenha ao trocar o tema. Sem gradiente decorativo.

### Ficha de pessoa (assinatura)
`/associados/detalhe` e `/meu_painel/minha_ficha`. **Cartão de identidade** no topo: emblema do ramo em círculo branco de 72px (sem ramo, iniciais Bricolage em névoa azul), nome em `h1`, pílula de status (a validade vencida força "Vencido"), contexto "ramo · categoria · seção" e uma faixa de fatos (Registro, Validade, No grupo desde), cada um com ícone numa pastilha de 28px em névoa azul; validade com estado em texto e ponto (verde "em dia", âmbar a 60 dias, carmim vencido). **Cartões** com pastilha de 32px (raio 10, névoa azul, ícone Lucide azul) antes do título. **Linhas** rótulo/valor com ícone Lucide cinza de 16px antes do rótulo; ações da linha (WhatsApp, copiar, lápis) em azul Gris de 28px, névoa azul no hover, nessa ordem. **Histórico** como linha do tempo: trilho cinza de 2px, ponto verde com halo no período em andamento. Um mascote só por página.

### Casa do projeto (assinatura)
`/projetos/projeto`, a mesma página em qualquer fase. **Cartão de identidade** (emblema em névoa azul de 56px, título, pílula de etapa, contexto "Coordenação · Padrinho ou orientador", faixa de fatos com pastilhas) que termina numa **linha do ciclo** em faixa cinza névoa: cinco fases (Rascunho · Aprovação · Execução · Encerramento · Concluído) com o marcador centrado em cada fase e o trilho passando por baixo; o que já foi em azul Gris cheio (marcador e trilho), a fase atual com anel azul e halo em névoa azul, sub-etapa em caption ("Etapa 2 de 3"); no celular vira "Fase 3 de 5" com cinco tracinhos. Logo abaixo, o **cartão "Próximo passo"**: pastilha de 40px (âmbar sólido com tinta escura quando a ação é de quem está olhando, névoa azul quando é informativo, cinza quando não há nada a fazer), título em Bricolage, texto cinza, conteúdo (checklist em duas colunas, pedidos de ajuste, três passos do encerramento) e as ações. O servidor decide o passo de cada pessoa; a página só desenha. Abas aparecem conforme a fase e o link guarda a aba (`?aba=`). **Pessoas** em grupos (Coordenação · Aprovação · Equipe), linha inteira clicável com chevron; a escolhida abre o cartão da pessoa (contato com Copiar e WhatsApp, papéis, "recebe o convite de avaliação" e editar/remover) num painel fixo ao lado (≥1024px) ou numa folha que sobe (celular). Nada de ícones soltos na linha. Depois de uma ação, a página recarrega no mesmo lugar e mostra o aviso.

**Etapas do projeto em pílula:** Rascunho cinza, Em aprovação âmbar, Aprovado verde-azulado, Em execução verde, Concluído cinza, Cancelado carmim. O verde-azulado também existe como tom de coluna do quadro único (`data-tom="verde-azulado"`).

### Formulário em partes (termo de abertura)
`/projetos/cadastrar_novo_projeto`: formulário longo dividido nas mesmas partes do checklist que a casa do projeto mostra. **Trilha** à esquerda (15rem, presa no topo): marcador de 24px por parte — azul Gris cheio com check quando a parte está completa, anel âmbar e "falta" em caption quando não, anel azul com halo em névoa azul na parte atual, fundo cinza névoa 2 na linha atual; "Revisar e enviar" separado por um filete no fim e "Ajustes pedidos" (âmbar, com a contagem) no começo quando houver. No celular a trilha vira um botão "Parte 3 de 8 · Sobre o projeto" com tracinhos de progresso que abre a lista por cima. **Uma parte por vez** num cartão com pastilha de seção (efeito de água). **Salva sozinho**: status ao lado do título ("Salvando…", "Salvo às 14:32", erro com "Tentar de novo"); sem botão "Salvar". Pessoas entram por uma **busca única** (combobox, associados e responsáveis agrupados, setas e Enter, "Adicionar … sem cadastro" no fim); pessoa escolhida vira linha em cinza névoa com iniciais e "Trocar". Coleções são **listas de blocos** em cinza névoa com campos brancos, não tabelas de campos; ODS é uma grade de opções marcáveis, cada uma com o ícone oficial do ODS (44px, raio 6) e "ODS 04" em caption acima do nome (marcada em névoa azul com contorno azul). Na casa do projeto os ODS escolhidos aparecem só como os ícones oficiais (76px, raio 6, em linha que quebra), sem etiqueta de texto; os ícones vêm da ONU Brasil em `gris/public/images/ods/` e nunca são recoloridos nem redesenhados. Navegação no pé: voltar com o nome da parte anterior, posição no meio, próximo em botão primário (contorno quando o próximo é "Revisar e enviar"); no celular a barra fica presa acima da barra inferior do app. "Revisar e enviar" junta o checklist com "Completar" em cada pendência, quem aprova, a revisão por IA e o envio, que só libera com tudo pronto.

### Estados vazios
Macro `empty`. Lista vazia usa o mascote `gris-sad`, busca sem resultado usa `gris-search`; ícone Lucide (passado como SVG via `lucide_icon`) só em vazio utilitário. Tamanhos de imagem 96 / 160 / 240px.

### Movimento
Curto e com saída suave; nada decorativo em loop.
- **Curva padrão:** `cubic-bezier(0.23, 1, 0.32, 1)` (`--ease-out`).
- **Botões:** 160ms em cor, sombra, transform e opacidade; press `scale(0.97)`.
- **Hover de linha, item e navegação:** 150ms em fundo e cor.
- **Atalhos:** 200ms; hover sobe 2px (só em ponteiro fino), press `scale(0.94)`.
- **Cartão de quadro:** 150ms de sombra e transform.
- **Pastilha que enche de água (assinatura):** ao passar o mouse no componente que contém a pastilha de seção (cartão, fato da ficha, cabeçalho da casa do projeto), a névoa azul enche de azul Gris de baixo para cima, com a borda em onda (forma arredondada girando), em 0.42s `cubic-bezier(0.4, 0, 0.2, 1)`; o ícone fica branco quando a água passa do meio dele (atraso de 0.1s) e volta ao azul ao esvaziar. Classes `.agua` (pastilha) e `.agua-gatilho` (componente) em `theme-gris.css`. Só em ponteiro fino; no teclado, foco visível dentro do componente. Movimento reduzido: enche sem a onda.
- **Seta de ordenação:** aparece com opacidade em 150ms.
- **Mascote da saudação:** pulinho único de 0.55s ao carregar (sobe 10px, passa 6px, assenta).
- **Movimento reduzido:** `prefers-reduced-motion: reduce` zera toda transição e animação, inclusive o pulinho.

### Acessibilidade
- Contraste AA nos pares de estado (tinta escura sobre pastel) e no texto cinza #5d6873 sobre branco e sobre #f3f5f7.
- Foco visível sempre: `:focus-visible` com contorno em `--ring`; linha de tabela clicável com contorno interno de 2px; barra inferior com contorno de 2px e afastamento de 4px.
- Alvos de toque: campos de 40px, itens de navegação de 40px, atalhos de 54–58px, itens da barra inferior com ícone de 24px e área da altura da barra.
- Estado nunca só por cor: ponto + texto ("Vencido", "há 272 dias"), contagem em texto.
- Paleta de gráficos segura para daltonismo; gráficos com `aria` ligado.
- Mascote decorativo com `alt=""` quando o texto ao lado já diz o estado (saudação, "Tudo em dia por aqui."); alt curto em PT-BR só quando a imagem carrega sentido próprio.
- Interface inteira em português do Brasil, voz clara e sem culpar o usuário.

## Do's and Don'ts

### Do:
- **Do** use o azul Gris (#1f6aa5; #64b2e8 no escuro) como a única cor de ação, e a névoa azul (#e5f0f9) para o destaque suave de algo clicável.
- **Do** escreva estado com o par fundo + tinta (`--success-bg`/`--success-ink`, `--warning-*`, `--destructive-*`) e reserve a cor sólida a pontos de 7–9px.
- **Do** mostre o ramo como bolinha de 8px na cor oficial + nome; em tabela, dentro de uma etiqueta cinza arredondada.
- **Do** use Bricolage Grotesque 600 só em títulos, no dado-herói e em números de destaque; Figtree em todo o resto, com pesos 600 / 500 / 400.
- **Do** use `tabular-nums` em todo número comparável.
- **Do** monte cartões com borda #f1f3f5 + sombra de cartão e raio 14px; botões e campos com 10px; selos com 6px.
- **Do** monte tabelas no formato de referência: sem bordas, cabeçalho 13px 400 cinza sem caixa-alta, hover de ponta a ponta, status em pílula à direita.
- **Do** troque a tabela por uma lista própria abaixo de 768px, e a matriz por seletor + lista vertical.
- **Do** deixe filtros e quadros direto na página, com filtros recolhíveis num botão "Filtros" no celular.
- **Do** use o mascote Gris nos estados vazios de alta visibilidade e na saudação, e ícones Lucide do sprite local no resto.
- **Do** carregue gráficos por `window.GrisCharts`, com a paleta Paul Tol.
- **Do** respeite `prefers-reduced-motion` e mantenha o foco sempre visível.

### Don't:
- **Don't** mude nem reinterprete as cores dos ramos (#E14B0E, #FCB81F, #94C11F, #A9133D, #E30613), nem as use como fundo tingido ou destaque de outra coisa.
- **Don't** use selo colorido para dado descritivo (categoria, seção, função): isso vai em texto cinza ou etiqueta neutra.
- **Don't** use pesos 700 ou 800, nem fonte monoespaçada para números.
- **Don't** use gradiente — nem em fundo, nem em botão, nem em gráfico.
- **Don't** ponha cartão dentro de cartão, nem caixa em volta de filtros ou quadros.
- **Don't** escreva cabeçalho de tabela ou título de coluna em caixa-alta, nem com fundo, nem com bordas entre linhas.
- **Don't** faça botão em pílula; o arredondado total é de chips, status e contadores.
- **Don't** monte métrica-herói com barra de progresso decorativa, avatar repetido sem informação ou texto de dica explicando o óbvio.
- **Don't** use rolagem lateral como solução de tabela no celular (exceto a lista de abas e a faixa de atalhos).
- **Don't** use azul para estado ou prioridade (colide com a ação, com "Visita confirmada" e com o Pioneiro).
- **Don't** misture tinta azul em cartão com `color-mix(in oklch, …)`: sai lavanda; use `in srgb`.
- **Don't** carregue fontes pelo Google Fonts nem leve Basecoat, macros ou `/assets/gris/design_system/*` para o Desk.
- **Don't** use `<input type="date">` no portal, nem componha `btn-<variante> btn-sm`.
