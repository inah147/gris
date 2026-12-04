---
version: 1
slug: "gris-www-inicio-html"
primary_target: "gris/www/inicio.html"
related_targets: []
---

# Superfície: página inicial do portal (/inicio)

Modo: Operate. Público: escotistas/voluntários, responsáveis, diretoria e jovens associados, em celular e desktop com o mesmo peso.
Tarefa: saber em segundos o que precisa de mim (registro, contribuições, tarefas, agenda) e chegar aos módulos favoritos.
Restrições: cores dos ramos intocáveis; Basecoat + Jinja na implementação; dados de exemplo sintéticos.

## Direction contract

THESIS: Um painel familiar de produto (padrão Linear/shadcn) que fala como gente do grupo: saudação informal, o mascote Gris reagindo ao estado da pessoa e só o que precisa dela. Recusa o mural de cartões-atalho com descrição que existe hoje.
OWN-WORLD: Fundo branco puro, cartões brancos com raio 14px, borda quase invisível e sombra curta (botões e campos 10px, selos 6px); um azul do Gris vivo derivado do petróleo do logo como cor de ação, círculos de atalho em tinta clara desse azul; âmbar e vermelho só para estado; cores dos ramos só junto do nome do ramo. Figtree. Linhas topográficas finas atrás do mascote.
STORY: A pessoa entra, é cumprimentada pelo nome, vê a próxima atividade em destaque, os atalhos que fixou e a lista "Precisa da sua atenção"; resolve o urgente (pagar, renovar registro, abrir tarefa) em um toque.
FIRST VIEWPORT: Barra lateral clara à esquerda (desktop) ou barra superior (celular). Cartão de saudação largo: "Oi, Marina!", próxima atividade em tamanho grande, chips de contexto; mascote à direita sobre curvas de nível. Abaixo, faixa de atalhos circulares (favoritos + Todos), depois "Precisa da sua atenção". Ação primária: o item mais urgente da lista.
FORM: canon (saída padrão escolhida pelo dono, com referência própria). seed: none (pinned) — "gostei mais do padrão da categoria, mas ainda não é bem isso quero que seja mais jovial" + imagem de referência do app mango.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
