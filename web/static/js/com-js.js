/*
 * Anti-spoiler da partida (E-023-T18). Carregado SEM defer, antes do card,
 * só quando a tela vai rodar o relógio ao vivo (partida.js).
 *
 * Marca <html class="com-js">: o CSS esconde (visibility) placar, gols,
 * agregado e próxima ação até o partida.js pôr `partida-pronta` (ele põe em
 * todos os caminhos de saída, inclusive erro). Sem JavaScript esta marca
 * não existe e a tela mostra o resultado inteiro.
 *
 * Rede de segurança: o evento `load` só dispara depois dos scripts com
 * defer — se o partida.js nem chegou a rodar (falha ao baixar), a tela é
 * liberada aqui mesmo, com o resultado final.
 */
(function () {
    "use strict";
    var raiz = document.documentElement;
    raiz.classList.add("com-js");
    window.addEventListener("load", function () {
        raiz.classList.add("partida-pronta");
    });
})();
