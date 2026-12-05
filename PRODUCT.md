# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

O Gris é usado por quatro públicos de uma mesma Unidade Escoteira Local (UEL), todos pela mesma porta de entrada (`/inicio`):

- **Escotistas e voluntários**: adultos que tocam seção, tarefas, festas, recepção de novos membros e manutenção da sede. São quem mais circula entre módulos.
- **Responsáveis**: pais e mães de jovens associados (beneficiários). Querem saber se o registro do filho está em dia, se há contribuição a pagar e qual é a próxima atividade.
- **Diretoria e administrativo da UEL**: financeiro, associados, assembleias, acessos e transparência.
- **Jovens associados** com login próprio (sênior e pioneiro): consultam a própria situação e as atividades.

O uso é equilibrado entre celular (PWA instalado, consulta rápida em casa ou na reunião de sábado) e computador (trabalho de gestão).

## Product Purpose

Gestão complementar de Grupos Escoteiros: cadastro e situação de associados, contribuições mensais, calendário, tarefas, festas, compras, manutenção, assembleias, captação de recursos e transparência. Complementa os sistemas oficiais da UEB (o registro escoteiro em si é feito fora, no SIGUE). Sucesso é cada pessoa saber, em poucos segundos, o que precisa de atenção dela e chegar ao módulo certo sem procurar.

## Operating Context

- Portal web em Frappe (`gris/www/`), com shell autenticado em `templates/web_sidebar_base.html`.
- Desk do Frappe continua existindo para operação administrativa e usa só componentes nativos; não recebe a UI do portal.
- Mensagens automáticas por WhatsApp e e-mail (lembretes de vencimento do registro, cobranças, convites).
- Assistente de IA embutido no portal (chat lateral).
- Acesso por papel: cada módulo do portal tem papéis próprios (`gris/api/portal_access.py`); quem não tem acesso não vê o módulo.

## Capabilities and Constraints

- Stack fixa: Frappe + Jinja no servidor, design system Basecoat local em `gris/public/design_system/` (macros Jinja, ícones Lucide locais), sem framework de front-end.
- Sem `frappe.cache`; regras de negócio sempre no servidor.
- Registro escoteiro: `Associado.validade_registro` e status (Válido / Vencido / Desconhecido / isento); régua de aviso a partir de 30 dias.
- Contribuições: `Pagamento Contribuicao Mensal` por associado e competência (Pago / Em Aberto / Atrasado); só para categorias contribuintes.
- Tarefas: quadros com responsável, prazo e status (inclui "Atrasado" e "Validar").
- Calendário da UEL com seção em texto livre; não há vínculo forte entre atividade e associado.
- O módulo de insígnias foi substituído por Compras; não há dado de progressão pessoal.
- Não há registro de "convites que eu tenho para vender" por pessoa.
- Atalhos por usuário (página inicial e barra inferior do celular) ficam em `frappe.defaults` do usuário, escolhidos em `/preferencias` (`gris/api/preferencias.py`).

## Brand Commitments

- **Cores dos ramos são intocáveis**: Filhotes, Lobinho, Escoteiro, Sênior e Pioneiro (`--ramo-*` em `theme-shadcn.css`, logos em `gris/public/images/logos_ramos/`).
- Interface em português do Brasil, voz clara, respeitosa e prestativa: verbos de ação, sem jargão técnico, sem culpar o usuário (guia em `.claude/skills/gris-brand-guide/references/voice-ptbr.md`). "Administrativo da UEL", não "secretaria".
- Revisáveis por decisão do dono do produto: logo do lobo geométrico, mascote Gris (lobinho ilustrado) e a fonte Figtree.
- **Direção escolhida (03/12/2026)**: o padrão da categoria (painel no estilo Linear/Notion/shadcn bem acabado), mas **jovial**. Referência de identidade trazida pelo dono do produto: app financeiro "mango" — fundo branco, cartão de saudação grande e arredondado com tom informal e personagem ilustrado, atalhos em círculos de cor clara com rótulo, cartão "Precisa da sua atenção". A referência dá o tom e o acabamento; o conteúdo financeiro dela não se aplica.
- **Tipografia definida pelo dono do produto (03/12/2026)**: Bricolage Grotesque nos títulos e números de destaque; Figtree no texto de interface (já servida em `gris/public/design_system/fonts/figtree/`). Servidas localmente, nunca pelo Google Fonts. Cartões com borda quase invisível e sombra curta; barra lateral sem linha divisória.

## Evidence on Hand

- Logo: `gris/public/images/icons/logo_gris.png` (lobo poligonal com flor-de-lis, azul-petróleo).
- Mascote: `gris/public/images/gris-character/` (idle, sad, search, idea, excited, confused e outros).
- Logos dos ramos: `gris/public/images/logos_ramos/`.
- O repositório é público e o ambiente de desenvolvimento tem dados de voluntários reais: mockups, prints e demonstrações usam sempre dados sintéticos e rotulados. Nunca inventar números ou depoimentos apresentados como reais.

## Product Principles

1. **O que precisa de mim vem primeiro.** Pendências reais e datas de vencimento antes de navegação.
2. **Um portal, quatro pessoas.** A mesma tela serve voluntário, responsável, diretoria e jovem; cada um vê só o que é seu, sem telas vazias de módulos que não usa.
3. **Celular e computador são iguais.** Nenhum fluxo principal é de segunda classe em uma das duas larguras.
4. **Escoteiro, não corporativo.** A identidade vem do movimento (ramos, seções, vida de grupo), não de painel de SaaS genérico.

## Accessibility & Inclusion

- Paleta de gráficos segura para daltonismo (Paul Tol), já adotada.
- Público adulto amplo e voluntário, com pouca familiaridade técnica em parte dele: contraste AA, alvos de toque confortáveis, foco visível, texto em linguagem simples.
