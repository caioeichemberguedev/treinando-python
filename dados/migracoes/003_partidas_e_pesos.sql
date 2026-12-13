-- Migração 003 — partidas de 2 tempos com ida e volta (E-023).
--
-- O confronto deixa de ir direto para os pênaltis: vira 2 jogos (ida e
-- volta) e só vai para os pênaltis se o agregado empatar. Esta migração:
--   * põe os pesos do motor de partida na carreira (peso_*);
--   * cria as partidas (os 2 jogos) de cada confronto, do histórico e da
--     temporada em andamento;
--   * põe os pênaltis do desempate (penaltis_a/penaltis_b) nos confrontos;
--   * cria a fase parcial: a fase em jogo salva depois do jogo de ida do
--     jogador (ou da volta empatada, com os pênaltis ainda por bater).
--
-- Formato antigo x novo: confronto SEM linhas em partidas é do formato
-- antigo (jogo único direto nos pênaltis; gols_a/gols_b são os gols de
-- pênalti). Confronto COM linhas em partidas é do formato novo: gols_a/
-- gols_b são o agregado dos 2 jogos e penaltis_a/penaltis_b (NULL = não
-- houve pênaltis) são o desempate. Convenção de mando: time_a manda o jogo
-- de ida (ordem 1) e time_b manda a volta (ordem 2).
--
-- Saves da versão 2 migram sozinhos: a carreira ganha os pesos no padrão
-- equilibrado (5 em todos), os confrontos antigos ficam com pênaltis NULL e
-- sem partidas (ou seja, formato antigo) e não há fase parcial.
-- A transação e o número da versão ficam a cargo do dados/migrar.py.


-- Pesos do motor de partida (0 = parâmetro desligado, 10 = efeito
-- máximo). Escolhidos ao criar a carreira e ajustáveis depois.
ALTER TABLE carreira ADD COLUMN peso_forca INTEGER NOT NULL DEFAULT 5
    CHECK (peso_forca BETWEEN 0 AND 10);
ALTER TABLE carreira ADD COLUMN peso_financas INTEGER NOT NULL DEFAULT 5
    CHECK (peso_financas BETWEEN 0 AND 10);
ALTER TABLE carreira ADD COLUMN peso_torcida INTEGER NOT NULL DEFAULT 5
    CHECK (peso_torcida BETWEEN 0 AND 10);
ALTER TABLE carreira ADD COLUMN peso_mando INTEGER NOT NULL DEFAULT 5
    CHECK (peso_mando BETWEEN 0 AND 10);

-- Pênaltis do desempate do agregado (NULL = sem pênaltis). penaltis_a é
-- do time_a. Em confronto antigo ficam NULL: lá os gols já são pênaltis.
ALTER TABLE confrontos ADD COLUMN penaltis_a INTEGER CHECK (penaltis_a >= 0);
ALTER TABLE confrontos ADD COLUMN penaltis_b INTEGER CHECK (penaltis_b >= 0);
ALTER TABLE confrontos_em_andamento ADD COLUMN penaltis_a INTEGER
    CHECK (penaltis_a >= 0);
ALTER TABLE confrontos_em_andamento ADD COLUMN penaltis_b INTEGER
    CHECK (penaltis_b >= 0);

-- Os 2 jogos de cada confronto do histórico: ordem 1 = ida, 2 = volta.
-- Só o placar de cada jogo (os minutos dos gols não são guardados).
-- Ids de time sem FK para times, como em confrontos: a identidade vem do
-- catálogo. Apagar o confronto apaga os jogos dele (cascata).
CREATE TABLE partidas (
    id INTEGER PRIMARY KEY,
    confronto_id INTEGER NOT NULL REFERENCES confrontos(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL CHECK (ordem IN (1, 2)),
    mandante_id INTEGER NOT NULL,
    visitante_id INTEGER NOT NULL,
    gols_mandante INTEGER NOT NULL CHECK (gols_mandante >= 0),
    gols_visitante INTEGER NOT NULL CHECK (gols_visitante >= 0),
    CHECK (mandante_id <> visitante_id),
    UNIQUE (confronto_id, ordem)
);

-- Espelho de partidas para os confrontos da temporada em andamento.
CREATE TABLE partidas_em_andamento (
    id INTEGER PRIMARY KEY,
    confronto_id INTEGER NOT NULL
        REFERENCES confrontos_em_andamento(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL CHECK (ordem IN (1, 2)),
    mandante_id INTEGER NOT NULL,
    visitante_id INTEGER NOT NULL,
    gols_mandante INTEGER NOT NULL CHECK (gols_mandante >= 0),
    gols_visitante INTEGER NOT NULL CHECK (gols_visitante >= 0),
    CHECK (mandante_id <> visitante_id),
    UNIQUE (confronto_id, ordem)
);

-- Fase parcial: a fase em jogo, salva no meio (depois da ida do jogador ou
-- da volta empatada). Sempre uma linha só (id = 1); sem linha = não há
-- fase parcial. Guarda o confronto do jogador ainda pendente: time_a manda
-- a ida. gols_volta_* NULL = volta ainda não jogada; os dois gols da volta
-- são preenchidos juntos ou nenhum. O bye não é gravado aqui: ele sai da
-- tabela classificados (o último em total ímpar).
CREATE TABLE fase_parcial (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    nome TEXT NOT NULL,
    time_a_id INTEGER NOT NULL,
    time_b_id INTEGER NOT NULL,
    gols_ida_a INTEGER NOT NULL CHECK (gols_ida_a >= 0),
    gols_ida_b INTEGER NOT NULL CHECK (gols_ida_b >= 0),
    gols_volta_a INTEGER CHECK (gols_volta_a >= 0),
    gols_volta_b INTEGER CHECK (gols_volta_b >= 0),
    CHECK (time_a_id <> time_b_id),
    CHECK ((gols_volta_a IS NULL) = (gols_volta_b IS NULL))
);

-- Confrontos dos bots já decididos na fase parcial (simulados ao montar a
-- fase), na ordem 1..N. Mesmas regras de confrontos_em_andamento. Não
-- precisam de FK para uma fase: são sempre da fase_parcial (só existe uma).
CREATE TABLE confrontos_fase_parcial (
    id INTEGER PRIMARY KEY,
    ordem INTEGER NOT NULL UNIQUE CHECK (ordem >= 1),
    time_a_id INTEGER NOT NULL,
    time_b_id INTEGER NOT NULL,
    vencedor_id INTEGER NOT NULL,
    gols_a INTEGER NOT NULL CHECK (gols_a >= 0),
    gols_b INTEGER NOT NULL CHECK (gols_b >= 0),
    penaltis_a INTEGER CHECK (penaltis_a >= 0),
    penaltis_b INTEGER CHECK (penaltis_b >= 0),
    CHECK (time_a_id <> time_b_id),
    CHECK (vencedor_id IN (time_a_id, time_b_id))
);

-- Os 2 jogos de cada confronto da fase parcial (cascata, como partidas).
CREATE TABLE partidas_fase_parcial (
    id INTEGER PRIMARY KEY,
    confronto_id INTEGER NOT NULL
        REFERENCES confrontos_fase_parcial(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL CHECK (ordem IN (1, 2)),
    mandante_id INTEGER NOT NULL,
    visitante_id INTEGER NOT NULL,
    gols_mandante INTEGER NOT NULL CHECK (gols_mandante >= 0),
    gols_visitante INTEGER NOT NULL CHECK (gols_visitante >= 0),
    CHECK (mandante_id <> visitante_id),
    UNIQUE (confronto_id, ordem)
);

-- Busca "jogos de um confronto" e cascata sem varrer a tabela inteira.
CREATE INDEX idx_partidas_confronto ON partidas(confronto_id);
CREATE INDEX idx_partidas_em_andamento_confronto
    ON partidas_em_andamento(confronto_id);
CREATE INDEX idx_partidas_fase_parcial_confronto
    ON partidas_fase_parcial(confronto_id);
