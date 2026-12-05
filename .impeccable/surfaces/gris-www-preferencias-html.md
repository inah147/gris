---
version: 1
slug: "gris-www-preferencias-html"
primary_target: "gris/www/preferencias.html"
related_targets: ["gris/templates/includes/bottom_bar.html"]
---

# Superfície: Preferências do portal (/preferencias)

Modo: Operate. Público: qualquer pessoa logada (voluntário, responsável, diretoria, jovem), no celular e no computador com o mesmo peso.
Tarefa: escolher e ordenar os atalhos da barra inferior do celular (Início fixo + até 4) e da página inicial (até 8), sem precisar salvar.
Restrições: mundo do DESIGN.md sem desvio (azul único, cartões de raio 14, pastilha de seção, Figtree/Bricolage); Basecoat + Jinja; só os módulos que a pessoa acessa.

## Direction contract

THESIS: Uma tela de ajuste curta e previsível: dois cartões irmãos, um por lugar onde o atalho aparece, cada um com prévia do resultado e uma lista de fixados/outros. Recusa diálogo, arrastar-e-soltar sem alternativa de teclado e botão "Salvar".
STORY: A pessoa abre pelo menu do usuário, vê como a barra está hoje, fixa ou desafixa com um toque, ajusta a ordem com ↑/↓ e vê "Salvo"; no celular a barra de verdade muda na mesma hora.
FIRST VIEWPORT: Título "Preferências" + descrição; cartão "Barra do celular" com prévia da pílula (computador), contagem "3 de 4" e a lista começando pelo Início travado.
FINISH: implementado em 05/12/2026; verificado em 390, 360 e 1280px.
