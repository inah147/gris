# Prints da simulação — Recados gerais

Prints da branch `recados-gerais` (commit 16f295f, com as correções do lint e do layout), tirados no site de testes da sessão
web com dados **fictícios** (`semear_dados_ficticios.py`) e o roteiro de navegador
`simulacao.js` (Playwright), que reproduz o que a gestão de recados faz no portal:

1. mural sem login;
2. gestão: lista, configurações (liga o WhatsApp, limite 15);
3. novo recado com públicos (Responsáveis · Alcateia, Chefes de seção · Lobinho),
   grupo de WhatsApp e prévia de destinatários;
4. prévia acima do limite e validação "publicar sem público";
5. fixar, reordenar, publicar rascunho, arquivar, filtros e busca;
6. editar e agendar; excluir;
7. mural visto pela gestora, por uma responsável da Alcateia, sem login e no celular;
8. responsável sem papel tentando abrir `/recados/gestao`.

Nenhum WhatsApp foi enviado: o site de testes não tem worker nem credenciais, e os
grupos são JIDs inventados.

Para reproduzir: `gris-serve`, rodar o seed com o Python do bench e então
`node simulacao.js <pasta-de-saida>`.
