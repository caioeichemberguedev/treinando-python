import os

from catalogo import nome_para_exibir
from cores import COR_TXT
from equipe import Equipe
from estatisticas import detalhe_do_confronto
from investimento import (
    COTA_POR_TEMPORADA,
    FORCA_MAXIMA,
    PRECO_PACOTE_MARKETING,
    RENDA_POR_TORCEDOR,
    TORCEDORES_POR_PACOTE,
    Compra,
    Evolucao,
    custo_da_compra,
    custo_do_ponto,
    dinheiro_disponivel,
    erros_da_compra,
    maximo_de_pacotes,
    maximo_de_pontos,
    renda_de_bilheteria,
    rivais_que_mais_cresceram,
    virar_temporada,
)
from partida import PESO_MAXIMO, PESO_MINIMO, Pesos
from campeonato import (
    completar_elenco,
    gerar_rodadas,
    exibir_rodada,
    montar_classificacao,
    placar_ida_e_volta,
    registro_da_fase,
    sortear_classificados,
)
from persistencia import (
    MENSAGEM_SAVE_TRAVADO,
    SaveTravado,
    carregar_equipes,
    salvar_equipes,
    salvar_jogo,
    gerar_nome_save,
    listar_saves,
    carregar_jogo_salvo,
    restaurar_equipes_padrao,
    excluir_jogo_salvo,
)


def escolher_valor(mensagem, minimo, maximo=None):
    while True:
        entrada = input(mensagem)
        if entrada.isdecimal():
            valor = int(entrada)
            if valor >= minimo and (maximo is None or valor <= maximo):
                return valor
        limite = f" e {maximo}" if maximo is not None else " ou mais"
        print(COR_TXT.ERRO, f"Digite um número inteiro entre {minimo}{limite}.", COR_TXT.NORMAL)


def escolher_numero(mensagem, minimo, maximo):
    return escolher_valor(mensagem, minimo, maximo)


def escolher_campeonato(equipes):
    nomes = list(equipes.keys())
    print("\nEscolha o campeonato:")
    for indice, nome in enumerate(nomes, start=1):
        print(f"{indice} - {nome}")
    escolha = escolher_numero("> ", 1, len(nomes))
    return nomes[escolha - 1]


def escolher_time(times):
    print("\nEscolha seu time:")
    for indice, equipe in enumerate(times, start=1):
        print(
            f"{indice} - {equipe.nome} "
            f"(💰 R$ {equipe.financas:,} | 👥 {equipe.fas:,} fãs | ⚡ {equipe.forca}/100 | 🏆 {equipe.titulos})"
        )
    escolha = escolher_numero("> ", 1, len(times))
    return times[escolha - 1]


def escolher_pesos():
    """Pergunta se a carreira usa os pesos padrão (equilibrado) do motor de
    partida; com "n", pede os 4 pesos (0 a 10). ENTER vale "s".
    """
    while True:
        resposta = input("Usar pesos padrão (equilibrado)? (s/n): ").strip().lower()
        if resposta in ("", "s"):
            return Pesos()
        if resposta == "n":
            break
        print(COR_TXT.ERRO, "Responda 's' ou 'n'.", COR_TXT.NORMAL)

    return _pedir_pesos()


# (campo de `Pesos`, texto da pergunta) na ordem em que são pedidos.
_PERGUNTAS_DE_PESO = (
    ("forca", "Peso da força"),
    ("financas", "Peso das finanças"),
    ("torcida", "Peso da torcida"),
    ("mando", "Peso do mando de campo"),
)


def _pedir_pesos(atuais=None):
    """Pede os 4 pesos (0 a 10) com `escolher_valor`. Com `atuais`, a
    pergunta mostra o valor de hoje (ex.: "(0 a 10, atual 5)")."""
    valores = {}
    for campo, texto in _PERGUNTAS_DE_PESO:
        faixa = f"{PESO_MINIMO} a {PESO_MAXIMO}"
        if atuais is not None:
            faixa += f", atual {getattr(atuais, campo)}"
        valores[campo] = escolher_valor(f"{texto} ({faixa}): ", PESO_MINIMO, PESO_MAXIMO)
    return Pesos(**valores)


def configurar_pesos(pesos_atuais):
    """Configurações da carreira (E-023): mostra os pesos da partida de
    hoje e pede os 4 novos. Devolve os `Pesos` novos (quem chama grava o
    save); eles valem a partir da próxima partida simulada.
    """
    print("\n--- Configurações da carreira: pesos da partida ---")
    print(
        f"Atuais: força {pesos_atuais.forca} | finanças {pesos_atuais.financas} | "
        f"torcida {pesos_atuais.torcida} | mando de campo {pesos_atuais.mando}"
    )
    novos = _pedir_pesos(pesos_atuais)
    print(COR_TXT.SUCESSO, "Pesos atualizados: valem a partir da próxima partida.", COR_TXT.NORMAL)
    return novos


def _placar_do_ponto_de_vista(jogo, id_time):
    """`(gols do id_time, gols do adversário)` de um jogo do histórico
    (`[id_mandante, id_visitante, gols_mandante, gols_visitante]`)."""
    id_mandante, _, gols_mandante, gols_visitante = jogo
    if id_mandante == id_time:
        return gols_mandante, gols_visitante
    return gols_visitante, gols_mandante


def _exibir_fase_do_historico(fase):
    """Imprime uma fase do histórico (em ids) com o mesmo texto do
    `exibir_rodada`: ida e volta como `A 2x1 | 0x1 B (agregado 2x2, pên.
    4x3) -> A`; fase antiga como `A 4 x 3 B -> A (jogo único (pênaltis))`.
    Os detalhes vêm só de `estatisticas.detalhe_do_confronto`.
    """
    print(f"\n--- {fase['nome_fase']} ---")
    linhas = []
    for indice, (id_a, id_b, id_vencedor, gols_a, gols_b) in enumerate(fase["confrontos"]):
        detalhe = detalhe_do_confronto(fase, indice)
        nomes = (nome_para_exibir(id_a), nome_para_exibir(id_b), nome_para_exibir(id_vencedor))
        linhas.append((nomes, id_a, gols_a, gols_b, detalhe))

    largura_a = max(len(nomes[0]) for nomes, *_ in linhas)
    largura_b = max(len(nomes[1]) for nomes, *_ in linhas)

    for (nome_a, nome_b, vencedor), id_a, gols_a, gols_b, detalhe in linhas:
        if detalhe["jogo_unico"]:
            print(
                f"{nome_a:<{largura_a}} {gols_a} x {gols_b} {nome_b:<{largura_b}} "
                f"-> {vencedor} (jogo único (pênaltis))"
            )
            continue

        ida, volta = detalhe["jogos"]
        jogos, resumo = placar_ida_e_volta(
            _placar_do_ponto_de_vista(ida, id_a),
            _placar_do_ponto_de_vista(volta, id_a),
            (gols_a, gols_b),
            detalhe["penaltis"],
        )
        print(f"{nome_a:<{largura_a}} {jogos} {nome_b:<{largura_b}} ({resumo}) -> {vencedor}")


def exibir_historico_jogos(historico):
    if not historico:
        print(COR_TXT.ATENCAO, "Nenhuma temporada concluída ainda.", COR_TXT.NORMAL)
        return

    print("\nTemporadas disputadas:")
    for indice, temporada_info in enumerate(historico, start=1):
        campeao = nome_para_exibir(temporada_info["campeao"])
        print(f"{indice} - Temporada {temporada_info['temporada']} (Campeão: {campeao})")

    indice = escolher_numero("Escolha uma temporada para ver os jogos: ", 1, len(historico))
    for fase in historico[indice - 1]["fases"]:
        _exibir_fase_do_historico(fase)


def exibir_campeoes(historico):
    if not historico:
        print(COR_TXT.ATENCAO, "Nenhum campeão ainda.", COR_TXT.NORMAL)
        return

    print("\n--- Campeões por temporada ---")
    contagem = {}
    for temporada_info in historico:
        id_campeao = temporada_info["campeao"]
        print(f"{temporada_info['temporada']}: {nome_para_exibir(id_campeao)}")
        contagem[id_campeao] = contagem.get(id_campeao, 0) + 1

    print("\n--- Títulos por time ---")
    for id_time, titulos in sorted(contagem.items(), key=lambda item: -item[1]):
        print(f"{nome_para_exibir(id_time)}: {titulos} título(s)")


def exibir_classificacao(historico):
    if not historico:
        print(COR_TXT.ATENCAO, "Nenhuma temporada concluída ainda.", COR_TXT.NORMAL)
        return

    print("\nTemporadas disponíveis:")
    for indice, temporada_info in enumerate(historico, start=1):
        print(f"{indice} - Temporada {temporada_info['temporada']}")

    indice = escolher_numero("Escolha uma temporada: ", 1, len(historico))
    temporada_info = historico[indice - 1]

    print(f"\n--- Classificação final: Temporada {temporada_info['temporada']} ---")
    for rotulo, integrantes in montar_classificacao(temporada_info["fases"]):
        print(f"{rotulo}: {', '.join(nome_para_exibir(time) for time in integrantes)}")


def escolher_save(acao):
    """Lista as carreiras salvas e deixa o jogador escolher uma pelo nome.
    `acao` só entra no texto do prompt (ex.: "carregar", "excluir"). Retorna
    o nome do save escolhido, ou None se não houver nenhuma carreira salva.
    """
    nomes = listar_saves()
    if not nomes:
        print(COR_TXT.ATENCAO, "Nenhuma carreira salva encontrada.", COR_TXT.NORMAL)
        return None

    print(f"\nCarreiras salvas para {acao}:")
    for indice, nome in enumerate(nomes, start=1):
        dados = carregar_jogo_salvo(nome)
        print(
            f"{indice} - {nome} — {dados['time_escolhido']} ({dados['campeonato']}) "
            f"— Temporada {dados['temporada']}"
        )
    escolha = escolher_numero("> ", 1, len(nomes))
    return nomes[escolha - 1]


CONFIGURAR_PESOS = "configurar_pesos"
"""Resposta de `menu_pos_temporada` para "abrir as configurações da carreira"."""


def menu_pos_temporada(campeonato, temporada, campeao, historico):
    """Mostrado ao fim de cada temporada. Retorna True se o jogador quiser
    seguir direto para a próxima temporada, False para voltar ao menu
    principal, ou `CONFIGURAR_PESOS` se escolheu as configurações da
    carreira (quem chama pede os pesos, grava e mostra o menu de novo).
    """
    while True:
        print(f"\n=== Temporada {temporada} encerrada - {campeonato} ===")
        print("Campeão:", campeao)
        print("1 - Ver histórico de jogos")
        print("2 - Ver times campeões")
        print("3 - Ver classificação por temporada")
        print("4 - Seguir para a próxima temporada")
        print("5 - Voltar ao menu principal")
        print("6 - Configurações da carreira (pesos da partida)")
        opcao = input("> ").strip()

        if opcao == "1":
            exibir_historico_jogos(historico)
        elif opcao == "2":
            exibir_campeoes(historico)
        elif opcao == "3":
            exibir_classificacao(historico)
        elif opcao == "4":
            return True
        elif opcao == "5":
            return False
        elif opcao == "6":
            return CONFIGURAR_PESOS
        else:
            print(COR_TXT.ERRO, "Opção inválida.", COR_TXT.NORMAL)


def _exibir_opcoes_de_investimento(time: Equipe, temporada: int, pesos: Pesos) -> None:
    """Mostra saldo, cota, bilheteria, preços e avisos da etapa de investimento."""
    disponivel = dinheiro_disponivel(time)
    print(f"\n=== Investimento para a temporada {temporada} ===")
    print(f"{time.nome}: ⚡ força {time.forca}/{FORCA_MAXIMA} | 👥 {time.fas:,} torcedores")
    print(
        f"💰 Saldo R$ {time.financas:,} + cota da temporada R$ {COTA_POR_TEMPORADA:,} "
        f"+ bilheteria R$ {renda_de_bilheteria(time):,} = R$ {disponivel:,} disponíveis"
    )
    if time.forca < FORCA_MAXIMA:
        print(
            f"Reforços: o próximo ponto de força custa R$ {custo_do_ponto(time.forca + 1):,} e cada ponto "
            f"é mais caro que o anterior (dá para comprar até {maximo_de_pontos(time.forca, disponivel)})."
        )
    else:
        print("Reforços: a força do time já está no máximo.")
    print(
        f"Marketing: cada pacote custa R$ {PRECO_PACOTE_MARKETING:,} e traz {TORCEDORES_POR_PACOTE:,} "
        f"torcedores (dá para comprar até {maximo_de_pacotes(disponivel)}). "
        f"Cada torcedor rende R$ {RENDA_POR_TORCEDOR:,} de bilheteria todo ano, a partir da próxima virada."
    )

    if pesos.financas > 0:
        avisos = ["Guardar uma reserva também ajuda nas partidas, mas pouco."]
    else:
        avisos = ["O peso das finanças é 0: o dinheiro guardado não muda as partidas."]
    if pesos.forca == 0:
        avisos.append("O peso da força é 0: reforços não mudam as partidas.")
    if pesos.torcida == 0:
        avisos.append(
            "O peso da torcida é 0: marketing não muda as partidas, mas continua rendendo bilheteria todo ano."
        )
    for aviso in avisos:
        print(COR_TXT.ATENCAO, aviso, COR_TXT.NORMAL)


def _pedir_compra(time: Equipe) -> Compra:
    """Pede os pontos de força e os pacotes de marketing, repetindo cada
    pergunta até a compra ser válida (`investimento.erros_da_compra`)."""
    disponivel = dinheiro_disponivel(time)

    maximo = maximo_de_pontos(time.forca, disponivel)
    while True:
        compra = Compra(pontos_forca=escolher_valor(f"Pontos de força (0 a {maximo}): ", 0))
        erros = erros_da_compra(time, compra)
        if not erros:
            break
        print(COR_TXT.ERRO, " ".join(erros), COR_TXT.NORMAL)

    pontos = compra.pontos_forca
    maximo = maximo_de_pacotes(disponivel - custo_da_compra(time.forca, compra))
    while True:
        compra = Compra(pontos, escolher_valor(f"Pacotes de marketing (0 a {maximo}): ", 0))
        erros = erros_da_compra(time, compra)
        if not erros:
            return compra
        print(COR_TXT.ERRO, " ".join(erros), COR_TXT.NORMAL)


def _confirmar_compra(time: Equipe, compra: Compra) -> bool:
    """Mostra o total da compra (já validada) e pergunta se é para fechar."""
    custo = custo_da_compra(time.forca, compra)
    print(
        f"\nTotal: R$ {custo:,} (+{compra.pontos_forca} de força, "
        f"+{compra.pacotes_marketing * TORCEDORES_POR_PACOTE:,} torcedores). "
        f"Sobram R$ {dinheiro_disponivel(time) - custo:,}."
    )
    while True:
        resposta = input("Confirmar o investimento? (s/n): ").strip().lower()
        if resposta in ("s", "n"):
            return resposta == "s"
        print(COR_TXT.ERRO, "Responda 's' ou 'n'.", COR_TXT.NORMAL)


def escolher_investimento(time: Equipe, temporada: int, pesos: Pesos) -> Compra | None:
    """Etapa de investimento antes da `temporada` (E-024). Devolve a compra
    do jogador (`Compra()` se pulou) ou `None` se ele quis sair.

    Só pergunta: cota, bilheteria e compras são aplicadas por quem chama, com
    `investimento.virar_temporada`.
    """
    while True:
        _exibir_opcoes_de_investimento(time, temporada, pesos)
        escolha = input(
            "\nENTER para pular e guardar o dinheiro, 's' para investir, "
            "ou digite 'sair' para voltar ao menu: "
        ).strip().lower()
        if escolha == "":
            return Compra()
        if escolha == "sair":
            return None
        if escolha != "s":
            print(COR_TXT.ERRO, "Opção inválida.", COR_TXT.NORMAL)
            continue
        compra = _pedir_compra(time)
        if _confirmar_compra(time, compra):
            return compra


def _texto_da_evolucao(evolucao: Evolucao) -> str:
    """`São Paulo: força 50 -> 55 (+5) | torcida 1,000 -> 31,000 (+30,000)`."""
    ganho_forca = evolucao.forca_depois - evolucao.forca_antes
    ganho_torcida = evolucao.torcida_depois - evolucao.torcida_antes
    return (
        f"{nome_para_exibir(evolucao.id_time)}: "
        f"força {evolucao.forca_antes} -> {evolucao.forca_depois} (+{ganho_forca}) | "
        f"torcida {evolucao.torcida_antes:,} -> {evolucao.torcida_depois:,} (+{ganho_torcida:,})"
    )


def exibir_resumo_do_investimento(evolucoes: list[Evolucao], time: Equipe) -> None:
    """Mostra o que mudou no time do jogador e os rivais que mais cresceram."""
    do_jogador = next(evolucao for evolucao in evolucoes if evolucao.id_time == time.id)
    print("\n--- Resumo dos investimentos ---")
    print(_texto_da_evolucao(do_jogador))
    print(f"Gasto: R$ {do_jogador.gasto:,} | Saldo: R$ {time.financas:,}")
    print("Rivais que mais cresceram:")
    for evolucao in rivais_que_mais_cresceram(evolucoes, time.id):
        print(f"- {_texto_da_evolucao(evolucao)}")


def _salvar_com_retentativa(*args, **kwargs) -> bool:
    """Chama `salvar_jogo(*args, **kwargs)`; se o save estiver travado, avisa e deixa o
    jogador tentar de novo (ENTER, sem limite) ou desistir ('sair').
    Retorna True se gravou, False se o jogador desistiu.
    """
    while True:
        try:
            salvar_jogo(*args, **kwargs)
            return True
        except SaveTravado:
            print(COR_TXT.ERRO, MENSAGEM_SAVE_TRAVADO, COR_TXT.NORMAL)
            escolha = input(
                "ENTER para tentar de novo, ou digite 'sair' para voltar ao menu sem salvar: "
            ).strip().lower()
            if escolha == "sair":
                print(COR_TXT.ATENCAO, "O último progresso salvo continua valendo.", COR_TXT.NORMAL)
                return False


def rodar_temporada(
    nome_save,
    campeonato,
    time_escolhido,
    temporada,
    classificados,
    times,
    historico=None,
    fases_da_temporada=None,
    pesos=None,
    fase_parcial=None,
):
    """Joga a temporada fase a fase, gravando o retrato da carreira a cada
    fase fechada. `fases_da_temporada` = fases já jogadas desta temporada
    antes de carregar o save (mesmo formato de `historico[i]["fases"]`,
    E-014); as fases jogadas agora são somadas a elas.

    `pesos` = pesos do motor de partida da carreira (`None` = `Pesos()`),
    passados a toda gravação e à próxima temporada. `fase_parcial` = jogo
    de ida salvo (E-023): a primeira fase continua dali. Ao fim da ida e da
    volta empatada do jogador o retrato é gravado com a fase parcial; ao
    fechar a fase, gravado sem ela (apaga a anterior).

    Configurações da carreira (E-023-T14): `config` no prompt entre fases e
    a opção do `menu_pos_temporada` trocam os pesos e regravam o mesmo
    retrato com eles; a próxima fase já é simulada com os pesos novos.

    Investimento (E-024): com `classificados=None` e `historico`, a virada
    começa pela etapa de investimento. Cota, bilheteria, compras (do jogador
    e dos rivais) e sorteio acontecem juntos, ao confirmar ou pular, e vão para o
    save numa gravação só; `sair` não muda nada e carregar volta à etapa.
    Por isso `time_escolhido` e os `classificados` precisam ser os próprios
    objetos de `times`, o elenco inteiro que vai em toda gravação.
    """
    historico = historico or []
    fases_da_temporada = list(fases_da_temporada or [])
    pesos = pesos if pesos is not None else Pesos()
    evolucoes = None

    if classificados is None:
        fases_da_temporada = []  # temporada recém-sorteada não tem fases jogadas
        fase_parcial = None
        if len(times) < 2:
            print(COR_TXT.ERRO, "Esse campeonato não tem equipes suficientes para a nova temporada.", COR_TXT.NORMAL)
            return
        if historico:
            compra = escolher_investimento(time_escolhido, temporada, pesos)
            if compra is None:
                print("\nNada foi investido. Use 'Carregar jogo' no menu para voltar a esta etapa.")
                return
            evolucoes = virar_temporada(times, time_escolhido, compra)
        classificados = sortear_classificados(times)
        if not _salvar_com_retentativa(
            nome_save, campeonato, time_escolhido, temporada, classificados, historico,
            pesos=pesos, elenco=times,
        ):
            return

    # Lista da fase em jogo: é ela que vai para o save junto da fase parcial.
    classificados_da_fase = classificados

    def gravar_fase_parcial(parcial):
        # Se o jogador desistir de salvar (save travado), o jogo segue em memória.
        _salvar_com_retentativa(
            nome_save, campeonato, time_escolhido, temporada, classificados_da_fase, historico,
            list(fases_da_temporada), pesos=pesos, fase_parcial=parcial, elenco=times,
        )

    os.system('cls')
    print("Campeonato:", campeonato)
    print("Temporada:", temporada)
    print("Seu time:", time_escolhido)
    if evolucoes is not None:
        exibir_resumo_do_investimento(evolucoes, time_escolhido)

    def gravar_fase_fechada():
        # Fase fechada: o retrato vai sem fase parcial (apaga a gravada).
        return _salvar_com_retentativa(
            nome_save, campeonato, time_escolhido, temporada, classificados_da_fase, historico,
            list(fases_da_temporada), pesos=pesos, elenco=times,
        )

    # Mudar os pesos em `config` recomeça o generator a partir da próxima
    # fase (ele guarda os pesos com que foi criado); senão, roda até o fim.
    while True:
        rodadas = gerar_rodadas(
            classificados_da_fase,
            time_escolhido,
            campeonato,
            pesos=pesos,
            fases_da_temporada=fases_da_temporada,
            fase_parcial=fase_parcial,
            ao_gravar_fase_parcial=gravar_fase_parcial,
        )
        fase_parcial = None  # só vale para a primeira fase
        recomecar = False
        for nome_fase, confrontos, proximos in rodadas:
            exibir_rodada(nome_fase, confrontos)
            fases_da_temporada.append(registro_da_fase(nome_fase, confrontos))

            if len(proximos) == 1:
                campeao = proximos[0]
                campeao.sagrar_campea()
                print(f"\n🏆 Campeão da {campeonato} {temporada}:", campeao)
                if time_escolhido == campeao:
                    print(COR_TXT.SUCESSO, "🎉 PARABÉNS! Você foi campeão!", COR_TXT.NORMAL)
                else:
                    print(COR_TXT.ATENCAO, "😢 Você não foi campeão.", COR_TXT.NORMAL)

                historico = historico + [{
                    "temporada": temporada,
                    "campeao": campeao.id,
                    "fases": list(fases_da_temporada),
                }]

                proxima_temporada = temporada + 1
                if not _salvar_com_retentativa(
                    nome_save, campeonato, time_escolhido, proxima_temporada, None, historico,
                    pesos=pesos, elenco=times,
                ):
                    return

                while True:
                    escolha = menu_pos_temporada(campeonato, temporada, campeao.nome, historico)
                    if escolha != CONFIGURAR_PESOS:
                        break
                    pesos = configurar_pesos(pesos)
                    # Mesmo retrato do fim da temporada, com os pesos novos.
                    # Se o jogador desistir de salvar, os pesos seguem em memória.
                    _salvar_com_retentativa(
                        nome_save, campeonato, time_escolhido, proxima_temporada, None, historico,
                        pesos=pesos, elenco=times,
                    )

                if escolha:
                    rodar_temporada(
                        nome_save, campeonato, time_escolhido, proxima_temporada, None, times, historico, None, pesos
                    )
                return

            classificados_da_fase = proximos
            if not gravar_fase_fechada():
                return

            pesos_da_fase = pesos
            while True:
                escolha = input(
                    "\nENTER para a próxima fase, 'config' para mudar os pesos da partida, "
                    "ou digite 'sair' para voltar ao menu: "
                ).strip().lower()
                if escolha == "sair":
                    print("\nProgresso salvo! Use 'Carregar jogo' no menu para continuar depois.")
                    return
                if escolha != "config":
                    break
                pesos = configurar_pesos(pesos)
                # Mesmo retrato da fase fechada, com os pesos novos (não há fase
                # parcial aqui). Se o jogador desistir de salvar, segue em memória.
                gravar_fase_fechada()

            if pesos != pesos_da_fase:
                rodadas.close()
                recomecar = True
                break

        if not recomecar:
            # Fim do generator sem campeão: o jogador saiu entre ida e volta.
            return


def _copiar_times(times: list[Equipe]) -> list[Equipe]:
    """Lista nova com uma cópia independente de cada time: a carreira evolui
    as cópias e o elenco base do menu principal fica como está (E-024-T4)."""
    return [Equipe.from_dict(time.to_dict()) for time in times]


def novo_jogo(equipes):
    campeonato = escolher_campeonato(equipes)
    times = _copiar_times(equipes[campeonato])

    if len(times) < 2:
        print(COR_TXT.ERRO, "Esse campeonato precisa de pelo menos 2 equipes.", COR_TXT.NORMAL)
        return

    time_escolhido = escolher_time(times)
    pesos = escolher_pesos()
    temporada = 2026
    classificados = sortear_classificados(times)
    nome_save = gerar_nome_save()
    if not _salvar_com_retentativa(
        nome_save, campeonato, time_escolhido, temporada, classificados, pesos=pesos, elenco=times
    ):
        return
    print(COR_TXT.SUCESSO, f"Nova carreira criada: {nome_save}", COR_TXT.NORMAL)
    rodar_temporada(nome_save, campeonato, time_escolhido, temporada, classificados, times, [], [], pesos)


def carregar_jogo(equipes):
    nome_save = escolher_save("carregar")
    if nome_save is None:
        return

    dados = carregar_jogo_salvo(nome_save)
    campeonato = dados["campeonato"]
    # Os times do save (com a evolução da carreira) no lugar dos do elenco base;
    # `time_escolhido` e `classificados` são os mesmos objetos de `elenco`. Rival
    # ausente (save antigo) entra como cópia, para não alterar o elenco base.
    times = completar_elenco(dados["elenco"], _copiar_times(equipes.get(campeonato, [])))
    historico = dados.get("historico", [])
    rodar_temporada(
        nome_save,
        campeonato,
        dados["time_escolhido"],
        dados["temporada"],
        dados["classificados"],
        times,
        historico,
        dados.get("fases_da_temporada", []),
        dados.get("pesos"),
        dados.get("fase_parcial"),
    )


def editar_valores_equipe(equipe):
    while True:
        print(f"\n--- Editar {equipe.nome} ---")
        print(f"1 - Finanças (atual: R$ {equipe.financas:,})")
        print(f"2 - Fãs (atual: {equipe.fas:,})")
        print(f"3 - Força (atual: {equipe.forca}/100)")
        print("v - Voltar")
        opcao = input("> ").strip().lower()

        if opcao == "1":
            equipe.financas = escolher_valor("Novo valor de finanças (R$): ", 0)
        elif opcao == "2":
            equipe.fas = escolher_valor("Novo valor de fãs: ", 0)
        elif opcao == "3":
            equipe.forca = escolher_valor("Nova força (0 a 100): ", 0, 100)
        elif opcao == "v":
            return
        else:
            print(COR_TXT.ERRO, "Opção inválida.", COR_TXT.NORMAL)


def editar_equipes(equipes):
    while True:
        campeonato = escolher_campeonato(equipes)
        times = equipes[campeonato]

        while True:
            print(f"\n--- Equipes: {campeonato} ---")
            for indice, equipe in enumerate(times, start=1):
                print(
                    f"{indice} - {equipe.nome} "
                    f"(💰 R$ {equipe.financas:,} | 👥 {equipe.fas:,} fãs | ⚡ {equipe.forca}/100 | 🏆 {equipe.titulos})"
                )
            print(
                COR_TXT.ATENCAO,
                "As alterações valem só para carreiras novas — "
                "cada carreira salva guarda sua própria cópia dos times.",
                COR_TXT.NORMAL,
            )
            print("\ne - Editar finanças/fãs/força")
            print("v - Voltar")
            opcao = input("> ").strip().lower()

            if opcao == "e":
                if not times:
                    print(COR_TXT.ERRO, "Não há equipes para editar.", COR_TXT.NORMAL)
                else:
                    indice = escolher_numero("Número da equipe a editar: ", 1, len(times))
                    editar_valores_equipe(times[indice - 1])
                    salvar_equipes(equipes)
            elif opcao == "v":
                break
            else:
                print(COR_TXT.ERRO, "Opção inválida.", COR_TXT.NORMAL)

        continuar = input("\nEditar outro campeonato? (s/n): ").strip().lower()
        if continuar != "s":
            break


def menu_principal():
    equipes = carregar_equipes()

    while True:
        saves = listar_saves()
        if saves:
            plural = "s" if len(saves) != 1 else ""
            print(f"\nVocê tem {len(saves)} carreira{plural} salva{plural}. Use 'Carregar jogo' para ver.")

        print("\n=== Simulador de Copa ===")
        print("1 - Novo jogo")
        print("2 - Carregar jogo")
        print("3 - Editar equipes")
        print("4 - Restaurar equipes para os valores padrão")
        print("5 - Excluir jogo salvo")
        print("6 - Sair")
        opcao = input("> ").strip()

        if opcao == "1":
            novo_jogo(equipes)
        elif opcao == "2":
            carregar_jogo(equipes)
        elif opcao == "3":
            editar_equipes(equipes)
        elif opcao == "4":
            confirmacao = input(
                "Isso vai apagar todas as edições de elenco, finanças, fãs e força feitas até agora "
                "(o jogo salvo em andamento não é afetado). Confirmar? (s/n): "
            ).strip().lower()
            if confirmacao == "s":
                equipes = restaurar_equipes_padrao()
                print(COR_TXT.SUCESSO, "Equipes restauradas para os valores padrão.", COR_TXT.NORMAL)
            else:
                print("Restauração cancelada.")
        elif opcao == "5":
            nome_save = escolher_save("excluir")
            if nome_save is not None:
                confirmacao = input(
                    f"Isso vai apagar a carreira '{nome_save}' (progresso da temporada e histórico). "
                    "Confirmar? (s/n): "
                ).strip().lower()
                if confirmacao == "s":
                    excluir_jogo_salvo(nome_save)
                    print(COR_TXT.SUCESSO, "Jogo salvo excluído.", COR_TXT.NORMAL)
                else:
                    print("Exclusão cancelada.")
        elif opcao == "6":
            print("Até a próxima!")
            break
        else:
            print(COR_TXT.ERRO, "Opção inválida.", COR_TXT.NORMAL)
