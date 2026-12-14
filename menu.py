import os

from catalogo import nome_para_exibir
from cores import COR_TXT
from partida import PESO_MAXIMO, PESO_MINIMO, Pesos
from campeonato import (
    gerar_rodadas,
    exibir_rodada,
    montar_classificacao,
    registro_da_fase,
    sortear_classificados,
    unificar_time_escolhido,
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
        if entrada.isdigit():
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

    faixa = f"({PESO_MINIMO} a {PESO_MAXIMO})"
    return Pesos(
        forca=escolher_valor(f"Peso da força {faixa}: ", PESO_MINIMO, PESO_MAXIMO),
        financas=escolher_valor(f"Peso das finanças {faixa}: ", PESO_MINIMO, PESO_MAXIMO),
        torcida=escolher_valor(f"Peso da torcida {faixa}: ", PESO_MINIMO, PESO_MAXIMO),
        mando=escolher_valor(f"Peso do mando de campo {faixa}: ", PESO_MINIMO, PESO_MAXIMO),
    )


def _confrontos_com_nomes(confrontos):
    """Troca os ids de cada confronto do histórico ([id_a, id_b,
    id_vencedor, gols_a, gols_b]) pelos nomes para exibir, no formato de
    tupla esperado por `exibir_rodada`.
    """
    return [
        (nome_para_exibir(time_a), nome_para_exibir(time_b), nome_para_exibir(vencedor), gols_a, gols_b)
        for time_a, time_b, vencedor, gols_a, gols_b in confrontos
    ]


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
        exibir_rodada(fase["nome_fase"], _confrontos_com_nomes(fase["confrontos"]))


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


def menu_pos_temporada(campeonato, temporada, campeao, historico):
    """Mostrado ao fim de cada temporada. Retorna True se o jogador quiser
    seguir direto para a próxima temporada, False para voltar ao menu principal.
    """
    while True:
        print(f"\n=== Temporada {temporada} encerrada - {campeonato} ===")
        print("Campeão:", campeao)
        print("1 - Ver histórico de jogos")
        print("2 - Ver times campeões")
        print("3 - Ver classificação por temporada")
        print("4 - Seguir para a próxima temporada")
        print("5 - Voltar ao menu principal")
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
        else:
            print(COR_TXT.ERRO, "Opção inválida.", COR_TXT.NORMAL)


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
    """
    historico = historico or []
    fases_da_temporada = list(fases_da_temporada or [])
    pesos = pesos if pesos is not None else Pesos()

    if classificados is None:
        fases_da_temporada = []  # temporada recém-sorteada não tem fases jogadas
        fase_parcial = None
        if len(times) < 2:
            print(COR_TXT.ERRO, "Esse campeonato não tem equipes suficientes para a nova temporada.", COR_TXT.NORMAL)
            return
        classificados = sortear_classificados(times)
        if not _salvar_com_retentativa(
            nome_save, campeonato, time_escolhido, temporada, classificados, historico, pesos=pesos
        ):
            return

    # Lista da fase em jogo: é ela que vai para o save junto da fase parcial.
    classificados_da_fase = classificados

    def gravar_fase_parcial(parcial):
        # Se o jogador desistir de salvar (save travado), o jogo segue em memória.
        _salvar_com_retentativa(
            nome_save, campeonato, time_escolhido, temporada, classificados_da_fase, historico,
            list(fases_da_temporada), pesos=pesos, fase_parcial=parcial,
        )

    os.system('cls')
    print("Campeonato:", campeonato)
    print("Temporada:", temporada)
    print("Seu time:", time_escolhido)

    rodadas = gerar_rodadas(
        classificados,
        time_escolhido,
        campeonato,
        pesos=pesos,
        fases_da_temporada=fases_da_temporada,
        fase_parcial=fase_parcial,
        ao_gravar_fase_parcial=gravar_fase_parcial,
    )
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
                nome_save, campeonato, time_escolhido, proxima_temporada, None, historico, pesos=pesos
            ):
                return

            if menu_pos_temporada(campeonato, temporada, campeao.nome, historico):
                rodar_temporada(
                    nome_save, campeonato, time_escolhido, proxima_temporada, None, times, historico, None, pesos
                )
            return

        # Fase fechada: o retrato vai sem fase parcial (apaga a gravada).
        classificados_da_fase = proximos
        if not _salvar_com_retentativa(
            nome_save, campeonato, time_escolhido, temporada, proximos, historico, list(fases_da_temporada),
            pesos=pesos,
        ):
            return

        escolha = input("\nENTER para a próxima fase, ou digite 'sair' para voltar ao menu: ").strip().lower()
        if escolha == "sair":
            print("\nProgresso salvo! Use 'Carregar jogo' no menu para continuar depois.")
            return


def novo_jogo(equipes):
    campeonato = escolher_campeonato(equipes)
    times = equipes[campeonato]

    if len(times) < 2:
        print(COR_TXT.ERRO, "Esse campeonato precisa de pelo menos 2 equipes.", COR_TXT.NORMAL)
        return

    time_escolhido = escolher_time(times)
    pesos = escolher_pesos()
    temporada = 2026
    classificados = sortear_classificados(times)
    nome_save = gerar_nome_save()
    if not _salvar_com_retentativa(nome_save, campeonato, time_escolhido, temporada, classificados, pesos=pesos):
        return
    print(COR_TXT.SUCESSO, f"Nova carreira criada: {nome_save}", COR_TXT.NORMAL)
    rodar_temporada(nome_save, campeonato, time_escolhido, temporada, classificados, times, [], [], pesos)


def carregar_jogo(equipes):
    nome_save = escolher_save("carregar")
    if nome_save is None:
        return

    dados = carregar_jogo_salvo(nome_save)
    campeonato = dados["campeonato"]
    # B-020: no elenco base, o time do jogador é o `time_escolhido` carregado
    # (com os títulos da carreira) — vale para o sorteio de agora e dos próximos.
    times = unificar_time_escolhido(dados["time_escolhido"], equipes.get(campeonato, []))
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
