/*
 * Relógio ao vivo da partida (E-023-T16, decisão 8).
 *
 * O servidor já manda a partida inteira calculada: placar final, a lista
 * de gols (<ol class="gols-partida"> com <li data-minuto data-lado>) e a
 * próxima ação. Sem JavaScript a tela mostra tudo isso de uma vez.
 *
 * Com JavaScript, este arquivo "passa o jogo de novo": esconde os gols, o
 * agregado e a próxima ação, roda o relógio 0' -> 45' -> "Intervalo" ->
 * 46' -> 90' e vai revelando cada gol no seu minuto. É só apresentação:
 * nada é sorteado aqui e nada é enviado ao servidor, então recarregar a
 * página recomeça a animação com o mesmo placar.
 *
 * Regras: sem biblioteca, sem innerHTML (todo texto entra por
 * textContent), sem estilo inline (esconder = tirar o elemento do DOM e
 * devolver depois no mesmo lugar, o que funciona mesmo quando o CSS da
 * classe define `display`, que passaria por cima do atributo `hidden`).
 * Não há transições: com prefers-reduced-motion o relógio continua igual.
 *
 * Anti-spoiler (E-023-T18): o com-js.js marca <html class="com-js"> e o CSS
 * esconde o resultado até este arquivo pôr `partida-pronta` no <html>. A
 * marca entra em TODOS os caminhos de saída (`try/finally` no fim do
 * arquivo): animação montada, partida sem o que animar ou erro.
 */
(function () {
    "use strict";

    /* Milissegundos por minuto de jogo: 90 min -> ~90 s, ~30 s, ~9 s. */
    var VELOCIDADES = { lenta: 1000, normal: 333, rapida: 100 };
    var VELOCIDADE_PADRAO = "normal";
    var MINUTOS_PRIMEIRO_TEMPO = 45;
    var MINUTOS_DA_PARTIDA = 90;
    /* O intervalo dura alguns "minutos" da velocidade escolhida, com um piso
       para dar tempo de ler "Intervalo" mesmo na rápida. */
    var MINUTOS_DE_INTERVALO = 3;
    var PAUSA_MINIMA_INTERVALO = 800;

    function marcarPronta() {
        document.documentElement.classList.add("partida-pronta");
    }

    function iniciar() {
        var card = document.querySelector(".card-partida");
        if (!card) {
            return;
        }
        var relogio = card.querySelector(".relogio");
        var estado = card.querySelector(".estado-partida");
        var placarMandante = card.querySelector('[data-placar="mandante"]');
        var placarVisitante = card.querySelector('[data-placar="visitante"]');
        var placarTimes = card.querySelector(".placar-partida");
        var narracao = card.querySelector("[data-narracao]");
        var controles = card.querySelector(".controles-velocidade");
        var listaGols = card.querySelector(".gols-partida");
        if (!relogio || !placarMandante || !placarVisitante || !controles) {
            return;
        }
        /* "90'" para quem vê, "90 minutos" para o leitor de tela (T18). */
        var relogioVisivel = relogio.querySelector("[data-relogio-visivel]");
        var relogioFalado = relogio.querySelector("[data-relogio-falado]");

        var golsFinaisMandante = parseInt(placarMandante.textContent, 10);
        var golsFinaisVisitante = parseInt(placarVisitante.textContent, 10);
        var itensGols = listaGols ? Array.prototype.slice.call(listaGols.querySelectorAll("li[data-minuto]")) : [];

        /* Partida retomada de save não traz os minutos dos gols: a lista não
           bate com o placar, então não há o que animar (fica o placar final). */
        if (isNaN(golsFinaisMandante) || isNaN(golsFinaisVisitante)) {
            return;
        }
        if (itensGols.length !== golsFinaisMandante + golsFinaisVisitante) {
            return;
        }

        var nomeMandante = placarTimes ? placarTimes.getAttribute("data-nome-mandante") || "" : "";
        var nomeVisitante = placarTimes ? placarTimes.getAttribute("data-nome-visitante") || "" : "";

        var gols = itensGols.map(function (item) {
            return {
                item: item,
                minuto: parseInt(item.getAttribute("data-minuto"), 10) || 0,
                lado: item.getAttribute("data-lado"),
            };
        });

        /* --- esconder e devolver elementos -------------------------------------- */

        /* Tira o elemento do DOM deixando um marcador (comentário) no lugar;
           devolve uma função que o recoloca exatamente ali. */
        function retirar(elemento) {
            if (!elemento || !elemento.parentNode) {
                return function () {};
            }
            var marcador = document.createComment("partida.js");
            elemento.parentNode.replaceChild(marcador, elemento);
            return function () {
                if (marcador.parentNode) {
                    marcador.parentNode.replaceChild(elemento, marcador);
                }
            };
        }

        /* Spoilers do resultado: agregado (já soma este jogo), a legenda
           "Sem gols" e a próxima ação (botão da volta/pênaltis/Seguir). */
        var devolucoes = [
            retirar(card.querySelector(".placar-legenda")),
            retirar(document.querySelector(".card-agregado")),
            retirar(document.querySelector(".proxima-acao")),
        ];
        gols.forEach(function (gol) {
            gol.item.parentNode.removeChild(gol.item);
        });

        /* --- estado da animação ------------------------------------------------- */

        var minuto = 0;
        var intervaloFeito = false;
        var noIntervalo = false;
        var proximoGol = 0;
        var golsMandante = 0;
        var golsVisitante = 0;
        var velocidade = VELOCIDADE_PADRAO;
        var agendado = null;
        var terminou = false;

        function textoPlacar() {
            return nomeMandante + " " + golsMandante + " x " + golsVisitante + " " + nomeVisitante;
        }

        function narrar(texto) {
            if (narracao) {
                narracao.textContent = texto;
            }
        }

        function mostrarEstado(texto) {
            if (estado) {
                estado.textContent = texto;
            }
        }

        /* `minutoDeJogo` numérico vira "23'" / "23 minutos"; texto ("Intervalo")
           vai igual nos dois. Sem os spans (HTML antigo), escreve no .relogio. */
        function mostrarRelogio(minutoDeJogo) {
            var visivel = String(minutoDeJogo);
            var falado = visivel;
            if (typeof minutoDeJogo === "number") {
                visivel = minutoDeJogo + "'";
                falado = minutoDeJogo + (minutoDeJogo === 1 ? " minuto" : " minutos");
            }
            if (relogioVisivel && relogioFalado) {
                relogioVisivel.textContent = visivel;
                relogioFalado.textContent = falado;
            } else {
                relogio.textContent = visivel;
            }
        }

        function mostrarPlacar() {
            placarMandante.textContent = String(golsMandante);
            placarVisitante.textContent = String(golsVisitante);
        }

        function msPorMinuto() {
            return VELOCIDADES[velocidade];
        }

        function pausaDoIntervalo() {
            return Math.max(PAUSA_MINIMA_INTERVALO, MINUTOS_DE_INTERVALO * msPorMinuto());
        }

        function agendar(espera) {
            window.clearTimeout(agendado);
            agendado = window.setTimeout(passo, espera);
        }

        function revelarGolsAte(limite) {
            while (proximoGol < gols.length && gols[proximoGol].minuto <= limite) {
                var gol = gols[proximoGol];
                listaGols.appendChild(gol.item);
                var nome;
                if (gol.lado === "mandante") {
                    golsMandante += 1;
                    nome = nomeMandante;
                } else {
                    golsVisitante += 1;
                    nome = nomeVisitante;
                }
                mostrarPlacar();
                narrar("Gol de " + nome + " aos " + gol.minuto + " minutos. " + textoPlacar() + ".");
                proximoGol += 1;
            }
        }

        function passo() {
            agendado = null;
            if (terminou) {
                return;
            }
            if (minuto === MINUTOS_PRIMEIRO_TEMPO && !intervaloFeito) {
                intervaloFeito = true;
                noIntervalo = true;
                mostrarRelogio("Intervalo");
                mostrarEstado("Intervalo");
                narrar("Intervalo. " + textoPlacar() + ".");
                agendar(pausaDoIntervalo());
                return;
            }
            noIntervalo = false;
            minuto += 1;
            mostrarRelogio(minuto);
            mostrarEstado(minuto <= MINUTOS_PRIMEIRO_TEMPO ? "1º tempo" : "2º tempo");
            revelarGolsAte(minuto);
            if (minuto >= MINUTOS_DA_PARTIDA) {
                terminar();
                return;
            }
            agendar(msPorMinuto());
        }

        function terminar() {
            if (terminou) {
                return;
            }
            terminou = true;
            window.clearTimeout(agendado);
            agendado = null;

            /* O que faltar (pular para o fim) entra de uma vez, sem narrar gol a gol. */
            while (proximoGol < gols.length) {
                listaGols.appendChild(gols[proximoGol].item);
                proximoGol += 1;
            }
            golsMandante = golsFinaisMandante;
            golsVisitante = golsFinaisVisitante;
            mostrarPlacar();
            mostrarRelogio(MINUTOS_DA_PARTIDA);
            mostrarEstado("Fim de jogo");
            narrar("Fim de jogo. " + textoPlacar() + ".");

            var focoNosControles = controles.contains(document.activeElement);
            controles.parentNode.removeChild(controles);
            devolucoes.forEach(function (devolver) {
                devolver();
            });
            /* O botão clicado sumiu: o foco vai para a próxima ação. */
            if (focoNosControles) {
                var acao = document.querySelector(".proxima-acao a, .proxima-acao button");
                if (acao) {
                    acao.focus();
                }
            }
        }

        /* --- controles de velocidade -------------------------------------------- */

        var botoes = Array.prototype.slice.call(controles.querySelectorAll("button[data-velocidade]"));

        function marcarVelocidade() {
            botoes.forEach(function (botao) {
                var nome = botao.getAttribute("data-velocidade");
                if (VELOCIDADES.hasOwnProperty(nome)) {
                    botao.setAttribute("aria-pressed", nome === velocidade ? "true" : "false");
                }
            });
        }

        botoes.forEach(function (botao) {
            botao.addEventListener("click", function () {
                var nome = botao.getAttribute("data-velocidade");
                if (nome === "fim") {
                    terminar();
                    return;
                }
                if (!VELOCIDADES.hasOwnProperty(nome) || terminou) {
                    return;
                }
                velocidade = nome;
                marcarVelocidade();
                /* A nova velocidade vale já no próximo passo. */
                agendar(noIntervalo ? pausaDoIntervalo() : msPorMinuto());
            });
            botao.hidden = false;
        });
        controles.hidden = false;
        marcarVelocidade();

        /* --- início: 0', placar zerado ------------------------------------------ */

        mostrarRelogio(0);
        mostrarEstado("1º tempo");
        mostrarPlacar();
        agendar(msPorMinuto());
    }

    try {
        iniciar();
    } finally {
        marcarPronta();
    }
})();
