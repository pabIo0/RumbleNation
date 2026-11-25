"""
Q-learning do Rumble Nation (etapa 4): o agente que aprende jogando.

Segue a estrutura do Q-learning dado em aula (jogo_da_velha.ipynb): os parâmetros no topo e as funções
estado, ações disponíveis, escolher ação (ε-guloso) e atualizar Q. O treino fica no treino_qlearning.py;
para jogar, a interface e o simulador pedem a jogada ao ia.py, que consulta a tabela treinada.
Este arquivo usa só o motor (LogicaJogo) e a biblioteca padrão: não conhece a interface nem a busca.

    estado(motor, jogada)             estado resumido em que o agente enxerga uma jogada (a chave da tabela)
    contexto_da_decisao(motor)        o que as versões 2 a 4 do estado calculam uma vez por decisão (auditoria projetada)
    acoes_disponiveis(motor)          o que o agente pode fazer: alocar em cada castelo, rerrolar ou passar
    obter_q(tabela, estado, acao)     valor Q guardado na tabela (0 se o par ainda não foi visitado)
    escolher_acao(...)                ε-guloso: sorteia uma ação (exploração) ou pega a de maior Q
    atualizar_q(...)                  a regra do Q-learning
    saldo_projetado(motor, jogador)   placar projetado (eu − adversário), a base do potencial Φ
    recompensa_de_shaping(...)        F = γ · Φ(s') − Φ(s), a recompensa de cada decisão
    salvar_tabela / carregar_tabela   tabela_q.json
    tabela_treinada()                 a tabela de tabela_q.json, lida uma vez só, para jogar

A TABELA Q
  Um dicionário  estado resumido -> {ação: valor}.  Exemplo de duas linhas:
      "meio|perdendo_1-2|9-12|3+|1":  {"alocar": 0.31}
      "meio":                         {"rerrolar": 0.12}
  É uma tabela só, escrita do ponto de vista de quem joga (eu x adversário), então serve para o
  agente jogar como J1 e como J2.

O ESTADO RESUMIDO
  O tabuleiro inteiro teria estados demais para uma tabela. O agente enxerga cada alocação possível
  por cinco características (3 x 6 x 3 x 3 x 3 = 486 estados):
      fase da partida             inicio | meio | fim (terços das tropas já colocadas no tabuleiro)
      situação do castelo-alvo    vazio | ganhando_1-2 | ganhando_3+ | empatado | perdendo_1-2 | perdendo_3+
      valor do castelo            2-5 | 6-8 | 9-12
      tropas da jogada            1 | 2 | 3+
      vizinhos maiores            0 | 1 | 2+ (castelos que receberiam a cascata se o agente vencer o alvo)
  Rerrolar e passar não têm castelo-alvo: o estado deles é só a fase.

  Essa é a versão 1 do estado. A versão 2 (VERSAO_ESTADO = 2) corrige o que a versão 1 não enxerga
  da auditoria final (3 x 7 x 3 x 3 x 3 x 3 = 1.701 estados de alocação, mais 9):
      situação do castelo-alvo    a situação que a auditoria daria se a partida terminasse agora:
                                  conta as tropas que a cascata dos castelos menores vai trazer e
                                  separa o empate que eu levo do empate que o adversário leva
                                  (vazio | ganhando_1-2 | ganhando_3+ | empate_meu | empate_dele |
                                  perdendo_1-2 | perdendo_3+)
      corrida para terminar       termino_antes | corrida_empatada | termino_depois: o meu estoque
                                  depois da jogada comparado com o do adversário. Quem esvazia o
                                  estoque primeiro ganha 2 medalhas, e as medalhas desempatam os
                                  castelos na auditoria.
      (fase, valor, tropas e vizinhos maiores ficam como na versão 1)
  Na versão 2, o estado de rerrolar e passar é a fase mais o placar geral projetado (atras |
  equilibrado | a_frente): rerrolar é arriscar, e arriscar vale mais para quem está perdendo.

  A versão 3 (VERSAO_ESTADO = 3) foi testada e não ficou. Ela muda duas características da versão 2
  (3 x 8 x 3 x 3 x 3 x 3 = 1.944 estados de alocação, mais os mesmos 9 de rerrolar e passar):
      situação do castelo-alvo    perdendo_3+ vira perdendo_3 (uma jogada de 3 tropas ainda empata)
                                  e perdendo_4+ (nenhuma jogada sozinha empata): a ideia de desistir
                                  de um castelo que já está perdido
      castelos que a cascata vira 0 | 1 | 2+, no lugar dos vizinhos maiores: simula a jogada, refaz
                                  a auditoria e conta os castelos maiores que o alvo que passam a ser
                                  meus (pela cascata ou pelas medalhas de quem esvazia o estoque)
  Na comparação (python comparar_treinos.py --estados e --confirmar), a versão 3 empatou com a 2,
  então a tabela oficial continua na versão 2.

  A versão 4 (VERSAO_ESTADO = 4), em teste, é a versão 2 com a fase em 5 faixas no lugar de 3: a parte
  das tropas dos dois jogadores que já está no tabuleiro, em quintos (0-20% | 20-40% | 40-60% | 60-80% |
  80-100%). São 5 x 7 x 3 x 3 x 3 x 3 = 2.835 estados de alocação, mais 15 de rerrolar e passar.
  Não é por rodada porque o número de rodadas depende dos dados: na mesma rodada, uma partida pode
  estar no meio e outra quase no fim. Ela é a variante 8 do comparar_treinos.py --estados.
  A versão fica gravada na tabela, e quem carrega uma tabela passa a usar a versão dela.

AS AÇÕES
  alocar (uma por castelo que os dados permitem), rerrolar e passar. Nesta versão o agente não usa
  cartas (são opcionais); o adversário pode usar.

A RECOMPENSA
  A recompensa do jogo só existe no fim da partida, como no notebook: vitória (+1), empate (0) ou
  derrota (−1). Sozinha ela ensina pouco, porque chega fraca às primeiras decisões. Por isso cada
  decisão recebe também o shaping baseado em potencial de Ng, Harada e Russell (1999):
      F = γ · Φ(s') − Φ(s)
  O potencial Φ é o placar projetado de quem joga (meus pontos − os do adversário) vezes
  POTENCIAL_POR_PONTO. s é a posição da decisão e s' é a da próxima decisão do agente, já com a
  resposta do adversário. No estado final o potencial vale 0: o que o shaping adiantou ao longo da
  partida é devolvido e sobra só o resultado. O artigo prova que um shaping dessa forma não muda
  qual é a melhor política: o objetivo continua sendo ganhar a partida, e o placar projetado só
  ajuda a aprender mais depressa.

DIFERENÇAS EM RELAÇÃO AO NOTEBOOK DA AULA
  - A linha da tabela é um dicionário {ação: valor}, e não um vetor fixo de 9 posições, porque as
    ações mudam com os dados. E é uma tabela só, em vez de uma para cada jogador.
  - O próximo estado da atualização é a PRÓXIMA DECISÃO DO PRÓPRIO AGENTE, depois da jogada do
    adversário. No notebook é o estado da vez do adversário, que a tabela do jogador nunca treina
    (fica em zero), então lá o termo γ · max Q não contribui.
  - A recompensa de vitória, empate ou derrota continua vindo só no fim da partida, mas cada
    decisão recebe também o shaping baseado em potencial (acima).
  - A taxa de aprendizado cai ao longo do treino, de TAXA_APRENDIZADO até TAXA_APRENDIZADO_MIN (no
    notebook é fixa). Com a taxa fixa, os valores da tabela continuam oscilando com a sorte dos dados.
  - A tabela treinada é salva em tabela_q.json. Para jogar, ela é só carregada, com ε = 0 e sem
    atualizar (congelada): o modelo que joga é exatamente o que foi medido.
"""
import json
import random
from collections import namedtuple

from logica_jogo import TipoJogada

# ==========================================
# PARÂMETROS
# ==========================================

TAXA_APRENDIZADO = 0.1            # no começo do treino
TAXA_APRENDIZADO_MIN = 0.01
TAXA_APRENDIZADO_DECAY = 0.9998   # a cada partida de treino

FATOR_DESCONTO = 0.9

EPSILON_INICIAL = 1.0
EPSILON_MIN = 0.01
EPSILON_DECAY = 0.9998            # a cada partida de treino

RECOMPENSA_VITORIA = 1
RECOMPENSA_EMPATE = 0
PENALIDADE_DERROTA = -1

# Potencial Φ do shaping, por ponto de placar projetado (eu − adversário).
# Com 1/20, uma vantagem de 20 pontos no placar projetado tem potencial 1, o tamanho da recompensa de vitória.
POTENCIAL_POR_PONTO = 1 / 20

# Versão do estado resumido (ver O ESTADO RESUMIDO, no começo do arquivo): 1 = as cinco características;
# 2 = a situação vista na auditoria (cascata e desempate), a corrida para terminar e o placar geral.
# Na comparação (python comparar_treinos.py --estados), a versão 2 ganhou de 6 a 9 pontos a mais que a 1
# contra o Alfa-Beta 2 a 6, e é a da tabela oficial.
# 3 = a 2 com perdendo_3 e perdendo_4+ separados e os castelos que a cascata vira no lugar dos vizinhos
# maiores. Foi testada (variante 4 do comparar_treinos.py --estados) e empatou com a 2.
# 4 = a 2 com a fase em 5 faixas (quintos das tropas já colocadas) no lugar de 3 (variante 8, em teste).
VERSAO_ESTADO = 2
LIMITE_PLACAR = 5   # versão 2: saldo projetado a partir do qual o agente está "a_frente" (ou "atras", se negativo)

ARQUIVO_TABELA = "tabela_q.json"
FORMATO_TABELA = "tabela_q_rumble_nation"
VERSAO_TABELA = 1

# ==========================================
# ESTADO
# ==========================================

FASES = ("inicio", "meio", "fim")
SITUACOES = ("vazio", "ganhando_1-2", "ganhando_3+", "empatado", "perdendo_1-2", "perdendo_3+")
VALORES = ("2-5", "6-8", "9-12")
TROPAS = ("1", "2", "3+")
VIZINHOS = ("0", "1", "2+")
CAMPOS_DO_ESTADO = ("fase", "situacao do castelo-alvo", "valor do castelo", "tropas da jogada", "vizinhos maiores")

# Versão 2
SITUACOES_NA_AUDITORIA = ("vazio", "ganhando_1-2", "ganhando_3+", "empate_meu", "empate_dele", "perdendo_1-2", "perdendo_3+")
CORRIDAS = ("termino_antes", "corrida_empatada", "termino_depois")
PLACARES = ("atras", "equilibrado", "a_frente")
CAMPOS_DO_ESTADO_V2 = ("fase", "situacao do castelo-alvo na auditoria", "valor do castelo", "tropas da jogada",
                       "vizinhos maiores", "corrida para terminar")

# Versão 3 (testada, não ficou): "perdendo_3+" dividido em 3 (uma jogada de 3 tropas empata) e 4+ (nenhuma
# jogada empata), e "vizinhos maiores" trocado por quantos castelos maiores a jogada vira para mim
SITUACOES_V3 = ("vazio", "ganhando_1-2", "ganhando_3+", "empate_meu", "empate_dele", "perdendo_1-2", "perdendo_3",
                "perdendo_4+")
CASCATAS = ("0", "1", "2+")
CAMPOS_DO_ESTADO_V3 = ("fase", "situacao do castelo-alvo na auditoria", "valor do castelo", "tropas da jogada",
                       "castelos que a cascata vira", "corrida para terminar")

# Versão 4 (teste): a versão 2 com a fase em 5 faixas (quintos das tropas já colocadas no tabuleiro)
FASES_V4 = ("0-20%", "20-40%", "40-60%", "60-80%", "80-100%")
CAMPOS_DO_ESTADO_V4 = ("fase (quintos das tropas já colocadas)", "situacao do castelo-alvo na auditoria",
                       "valor do castelo", "tropas da jogada", "vizinhos maiores", "corrida para terminar")


def fase_da_partida(motor):
    """
    Início, meio ou fim, pela parte das tropas dos dois jogadores que já está no tabuleiro (terços).
    Na versão 4, a mesma medida em 5 faixas (quintos): 0-20%, 20-40%, 40-60%, 60-80% e 80-100%.
    """
    no_tabuleiro = sum(castelo.tropas[1] + castelo.tropas[2] for castelo in motor.castelos.values())
    no_estoque = motor.jogadores[1].tropas + motor.jogadores[2].tropas
    total = no_tabuleiro + no_estoque
    if VERSAO_ESTADO == 4:
        return FASES_V4[min(len(FASES_V4) - 1, len(FASES_V4) * no_tabuleiro // total)]
    if 3 * no_tabuleiro < total:
        return FASES[0]
    if 3 * no_tabuleiro < 2 * total:
        return FASES[1]
    return FASES[2]


def situacao_do_castelo(castelo, eu):
    """Como o castelo está para mim agora, antes da jogada: vazio, ganhando, empatado ou perdendo."""
    minhas = castelo.tropas[eu]
    do_adversario = castelo.tropas[3 - eu]
    return situacao_pelas_tropas(minhas, do_adversario)


def situacao_pelas_tropas(minhas, do_adversario):
    """Vazio, ganhando por 1-2 ou 3+, empatado, ou perdendo por 1-2 ou 3+."""
    if minhas == 0 and do_adversario == 0:
        return "vazio"
    if minhas == do_adversario:
        return "empatado"
    if minhas > do_adversario:
        return "ganhando_1-2" if minhas - do_adversario <= 2 else "ganhando_3+"
    return "perdendo_1-2" if do_adversario - minhas <= 2 else "perdendo_3+"


def tropas_da_alocacao(motor, id_castelo):
    """
    Quantas tropas a alocação nesse castelo coloca (o dado que sobra, convertido, limitado ao estoque).
    Usa os mesmos métodos com que o motor executa a alocação, para a conta nunca divergir da regra.
    """
    par = motor._indices_do_castelo(id_castelo)
    dado_de_tropas = motor.dados_atuais[3 - par[0] - par[1]]
    return motor._quantidade_de_tropas(dado_de_tropas, motor.jogadores[motor.id_jogador_atual])


ContextoDaDecisao = namedtuple("ContextoDaDecisao", "na_auditoria desempate_meu placar meu_estoque estoque_do_adversario donos",
                               defaults=(None,))


def contexto_da_decisao(motor):
    """
    O que as versões 2 a 4 do estado precisam saber da posição. Vale para todas as jogadas possíveis da
    decisão, então é calculado uma vez só. Roda a auditoria numa cópia, como o placar_projetado()
    do motor, anotando as tropas de cada castelo no momento em que ele é auditado (já com as tropas
    que a cascata dos castelos menores trouxe).
    :return: ContextoDaDecisao, do ponto de vista do jogador da vez:
             na_auditoria          {castelo: (minhas tropas, tropas do adversário)} na hora da auditoria
             desempate_meu         True se um empate na auditoria fica comigo (regra das medalhas)
             placar                atras | equilibrado | a_frente, pelo placar projetado
             meu_estoque, estoque_do_adversario   tropas que cada um ainda tem para colocar
             donos                 só na versão 3: {castelo: 'eu' | 'ele' | None} na auditoria
    """
    eu = motor.id_jogador_atual
    copia = motor.clonar()
    na_auditoria = {}
    terminou = False
    while not terminou:
        if copia.castelo_resolucao_atual <= 12:
            castelo = copia.castelos[copia.castelo_resolucao_atual]
            na_auditoria[castelo.id_castelo] = (castelo.tropas[eu], castelo.tropas[3 - eu])
        terminou, _ = copia.resolver_batalha_atual()

    saldo = copia.pontuacao_parcial[eu] - copia.pontuacao_parcial[3 - eu]
    if saldo >= LIMITE_PLACAR:
        placar = "a_frente"
    elif saldo <= -LIMITE_PLACAR:
        placar = "atras"
    else:
        placar = "equilibrado"

    # A mesma regra da auditoria (logica_jogo.resolver_batalha_atual): no empate, o J1 só leva se tiver mais medalhas
    dono_do_desempate = 1 if motor.jogadores[1].medalhas > motor.jogadores[2].medalhas else 2
    donos = None
    if VERSAO_ESTADO == 3:
        donos = {}
        for id_castelo, (minhas, dele) in na_auditoria.items():
            if minhas == 0 and dele == 0:
                donos[id_castelo] = None
            elif minhas > dele or (minhas == dele and dono_do_desempate == eu):
                donos[id_castelo] = "eu"
            else:
                donos[id_castelo] = "ele"
    return ContextoDaDecisao(na_auditoria, dono_do_desempate == eu, placar,
                             motor.jogadores[eu].tropas, motor.jogadores[3 - eu].tropas, donos)


def situacao_na_auditoria(contexto, id_castelo):
    """Versão 2: a situação do castelo na hora da auditoria, com o empate separado em meu e dele."""
    minhas, do_adversario = contexto.na_auditoria[id_castelo]
    if minhas == do_adversario and minhas > 0:
        return "empate_meu" if contexto.desempate_meu else "empate_dele"
    return situacao_pelas_tropas(minhas, do_adversario)


def situacao_na_auditoria_v3(contexto, id_castelo):
    """Versão 3: como a 2, mas separa perdendo por exatamente 3 de perdendo por 4 ou mais."""
    minhas, do_adversario = contexto.na_auditoria[id_castelo]
    if minhas == do_adversario and minhas > 0:
        return "empate_meu" if contexto.desempate_meu else "empate_dele"
    if do_adversario - minhas == 3:
        return "perdendo_3"
    if do_adversario - minhas >= 4:
        return "perdendo_4+"
    return situacao_pelas_tropas(minhas, do_adversario)


def donos_na_auditoria(motor, eu, copiar=True):
    """
    Quem leva cada castelo se a partida terminasse agora: {castelo: 'eu' | 'ele' | None (vazio)}.
    :param copiar: False quando o motor já é uma cópia descartável (a auditoria mexe nele).
    """
    copia = motor.clonar() if copiar else motor
    desempate_meu = (1 if copia.jogadores[1].medalhas > copia.jogadores[2].medalhas else 2) == eu
    donos = {}
    terminou = False
    while not terminou:
        if copia.castelo_resolucao_atual <= 12:
            castelo = copia.castelos[copia.castelo_resolucao_atual]
            minhas, dele = castelo.tropas[eu], castelo.tropas[3 - eu]
            if minhas == 0 and dele == 0:
                donos[castelo.id_castelo] = None
            elif minhas > dele or (minhas == dele and desempate_meu):
                donos[castelo.id_castelo] = "eu"
            else:
                donos[castelo.id_castelo] = "ele"
        terminou, _ = copia.resolver_batalha_atual()
    return donos


def castelos_que_a_cascata_vira(motor, jogada, donos_antes):
    """
    Versão 3: quantos castelos maiores que o alvo passam a ser meus na auditoria se eu fizer esta jogada.
    Simula a jogada numa cópia e refaz a auditoria: conta as cadeias de cascata e também os empates que
    mudam de dono quando a jogada esvazia o estoque e dá as medalhas.
    """
    eu = motor.id_jogador_atual
    alvo = jogada.args[0]
    copia = motor.clonar()
    copia.aplicar_jogada(jogada, conferir=False)
    donos_depois = donos_na_auditoria(copia, eu, copiar=False)
    viradas = sum(1 for castelo, dono in donos_depois.items()
                  if castelo > alvo and dono == "eu" and donos_antes.get(castelo) != "eu")
    return "2+" if viradas >= 2 else str(viradas)


def corrida_para_terminar(contexto, tropas_da_jogada):
    """
    Versão 2: quem tende a esvaziar o estoque primeiro (e ganhar as 2 medalhas que desempatam a
    auditoria), comparando o meu estoque DEPOIS desta jogada com o do adversário.
    """
    meu_depois = contexto.meu_estoque - tropas_da_jogada
    do_adversario = contexto.estoque_do_adversario
    if do_adversario == 0 or meu_depois > do_adversario:  # ele já terminou (e levou as 2 medalhas) ou tem menos
        return "termino_depois"
    if meu_depois < do_adversario:
        return "termino_antes"
    return "corrida_empatada"


def estado(motor, jogada, contexto=None):
    """
    Chave do estado resumido em que o agente enxerga a jogada, do ponto de vista do jogador da vez.
    Versão 1, alocação: "fase|situação do castelo-alvo|valor do castelo|tropas da jogada|vizinhos maiores";
              rerrolar e passar: só a fase (não há castelo-alvo).
    Versão 2, alocação: "fase|situação na auditoria|valor|tropas|vizinhos maiores|corrida para terminar";
              rerrolar e passar: "fase|placar geral".
    Versão 3, alocação: como a 2, com perdendo_3 e perdendo_4+ separados e os castelos que a cascata
              vira no lugar dos vizinhos maiores; rerrolar e passar: como na versão 2.
    Versão 4: como a 2, com a fase em 5 faixas (0-20% ... 80-100% das tropas colocadas).
    :param contexto: Nas versões 2 a 4: o contexto_da_decisao() da posição, calculado uma vez para
                     todas as jogadas. Sem informar, é calculado aqui.
    """
    fase = fase_da_partida(motor)
    if VERSAO_ESTADO >= 2 and contexto is None:
        contexto = contexto_da_decisao(motor)
    if jogada.tipo != TipoJogada.ALOCAR:
        return fase if VERSAO_ESTADO == 1 else f"{fase}|{contexto.placar}"

    id_castelo = jogada.args[0]
    castelo = motor.castelos[id_castelo]
    if VERSAO_ESTADO == 1:
        situacao = situacao_do_castelo(castelo, motor.id_jogador_atual)
    elif VERSAO_ESTADO in (2, 4):
        situacao = situacao_na_auditoria(contexto, id_castelo)
    else:
        situacao = situacao_na_auditoria_v3(contexto, id_castelo)

    if id_castelo <= 5:
        valor = "2-5"
    elif id_castelo <= 8:
        valor = "6-8"
    else:
        valor = "9-12"

    quantas_tropas = tropas_da_alocacao(motor, id_castelo)
    tropas = "3+" if quantas_tropas >= 3 else str(quantas_tropas)

    if VERSAO_ESTADO == 3:
        if getattr(contexto, "donos", None) is None:
            contexto = contexto._replace(donos=donos_na_auditoria(motor, motor.id_jogador_atual))
        maiores = castelos_que_a_cascata_vira(motor, jogada, contexto.donos)
    else:
        maiores = sum(1 for vizinho in castelo.vizinhos if vizinho > id_castelo)
        maiores = "2+" if maiores >= 2 else str(maiores)

    if VERSAO_ESTADO == 1:
        return f"{fase}|{situacao}|{valor}|{tropas}|{maiores}"
    return f"{fase}|{situacao}|{valor}|{tropas}|{maiores}|{corrida_para_terminar(contexto, quantas_tropas)}"


# ==========================================
# AÇÕES DISPONÍVEIS
# ==========================================

ACOES_DO_AGENTE = (TipoJogada.ALOCAR, TipoJogada.RERROLAR, TipoJogada.PASSAR)


def acoes_disponiveis(motor):
    """
    As jogadas que o agente considera: alocar em cada castelo que os dados permitem, rerrolar e passar.
    As cartas ficam de fora nesta versão. Se só houver jogadas de carta (alguém ativou uma carta e
    deixou o alvo pendente antes de o agente assumir), devolve essas mesmas para a partida não travar.
    """
    jogadas = motor.gerar_jogadas_possiveis()
    do_agente = [jogada for jogada in jogadas if jogada.tipo in ACOES_DO_AGENTE]
    return do_agente or jogadas


# ==========================================
# OBTER Q VALUES
# ==========================================

def obter_q(tabela, est, acao):
    """Valor Q do par (estado, ação). Um par que nunca foi visitado vale 0."""
    return tabela.get(est, {}).get(acao, 0.0)


def valores_das_acoes(tabela, motor):
    """[(jogada, estado, valor Q), ...] de cada ação disponível na posição atual."""
    contexto = contexto_da_decisao(motor) if VERSAO_ESTADO >= 2 else None  # uma vez para todas as jogadas
    valores = []
    for jogada in acoes_disponiveis(motor):
        est = estado(motor, jogada, contexto)
        valores.append((jogada, est, obter_q(tabela, est, jogada.tipo)))
    return valores


# ==========================================
# ESCOLHA DE AÇÃO
# ==========================================

def escolher_acao(tabela, motor, epsilon, sorteio=random):
    """
    ε-guloso. Devolve (jogada, estado, valor Q) da ação escolhida.
    Com ε = 0 (jogo de verdade) é sempre a ação de maior Q e nada é sorteado; no empate fica a
    primeira da lista, então a mesma tabela joga sempre a mesma partida.
    """
    valores = valores_das_acoes(tabela, motor)

    # EXPLORAÇÃO
    if epsilon > 0 and sorteio.random() < epsilon:
        return sorteio.choice(valores)

    # APROVEITAMENTO (o "exploitation" do notebook)
    return max(valores, key=lambda item: item[2])


# ==========================================
# Q-LEARNING
# ==========================================

def atualizar_q(tabela, estado_antigo, acao, recompensa, proximo, taxa=TAXA_APRENDIZADO):
    """
    Q(s, a) <- Q(s, a) + taxa · (recompensa + γ · max Q(s', a') − Q(s, a))
    :param proximo: O motor na PRÓXIMA DECISÃO DO AGENTE (depois da jogada do adversário), de onde
                    sai o max Q(s', a') sobre as ações disponíveis lá. None se a partida terminou
                    (não há futuro: o termo vale 0).
    :param taxa: Taxa de aprendizado desta atualização (o treino começa em TAXA_APRENDIZADO e vai
                 baixando até TAXA_APRENDIZADO_MIN).
    """
    valor_antigo = obter_q(tabela, estado_antigo, acao)

    melhor_futuro = 0.0
    if proximo is not None:
        melhor_futuro = max(valor for _, _, valor in valores_das_acoes(tabela, proximo))

    novo_valor = valor_antigo + taxa * (
        recompensa + FATOR_DESCONTO * melhor_futuro - valor_antigo
    )

    tabela.setdefault(estado_antigo, {})[acao] = novo_valor


# ==========================================
# RECOMPENSA
# ==========================================

def saldo_projetado(motor, jogador):
    """
    Meus pontos menos os do adversário no placar projetado (o que a auditoria daria se a partida
    terminasse agora, com cascata e desempate por medalhas). No fim da partida é o saldo real.
    É a mesma conta da heurística do Minimax, só que vista por quem joga, e não sempre pelo J1.
    """
    pontos_j1, pontos_j2 = motor.placar_projetado()
    if jogador == 1:
        return pontos_j1 - pontos_j2
    return pontos_j2 - pontos_j1


def recompensa_de_shaping(saldo_antes, saldo_depois):
    """
    Shaping baseado em potencial (Ng, Harada e Russell, 1999):  F = γ · Φ(s') − Φ(s),
    com o potencial Φ = POTENCIAL_POR_PONTO x saldo projetado de quem joga.
    :param saldo_antes: Saldo projetado na decisão que está sendo recompensada (s).
    :param saldo_depois: Saldo projetado na próxima decisão do agente (s'), já com a resposta do
                         adversário. No fim da partida é 0: o estado final tem potencial zero.
    """
    return POTENCIAL_POR_PONTO * (FATOR_DESCONTO * saldo_depois - saldo_antes)


def recompensa_do_fim(saldo_final):
    """A recompensa do jogo: vitória, empate ou derrota, pelo saldo de pontos da auditoria."""
    if saldo_final > 0:
        return RECOMPENSA_VITORIA
    if saldo_final < 0:
        return PENALIDADE_DERROTA
    return RECOMPENSA_EMPATE


# ==========================================
# SALVAR E CARREGAR A TABELA
# ==========================================

def parametros():
    """Os parâmetros deste arquivo, para ficarem anotados junto com a tabela treinada."""
    return {
        "taxa_aprendizado": TAXA_APRENDIZADO,
        "taxa_aprendizado_min": TAXA_APRENDIZADO_MIN,
        "taxa_aprendizado_decay": TAXA_APRENDIZADO_DECAY,
        "fator_desconto": FATOR_DESCONTO,
        "epsilon_inicial": EPSILON_INICIAL,
        "epsilon_min": EPSILON_MIN,
        "epsilon_decay": EPSILON_DECAY,
        "recompensa_vitoria": RECOMPENSA_VITORIA,
        "recompensa_empate": RECOMPENSA_EMPATE,
        "penalidade_derrota": PENALIDADE_DERROTA,
        "potencial_por_ponto": POTENCIAL_POR_PONTO,
        "versao_estado": VERSAO_ESTADO,
    }


def campos_do_estado():
    """As características que formam a chave do estado, na versão em uso."""
    return {1: CAMPOS_DO_ESTADO, 2: CAMPOS_DO_ESTADO_V2, 3: CAMPOS_DO_ESTADO_V3, 4: CAMPOS_DO_ESTADO_V4}[VERSAO_ESTADO]


def _ordem_do_estado(chave):
    """Ordena as linhas da tabela pela fase e pelas características, e não em ordem alfabética."""
    partes = chave.split("|")
    if len(partes) == 6 and VERSAO_ESTADO == 3:  # versão 3, alocação
        caracteristicas = (SITUACOES_V3, VALORES, TROPAS, CASCATAS, CORRIDAS)
    elif len(partes) == 6:  # versão 2, alocação
        caracteristicas = (SITUACOES_NA_AUDITORIA, VALORES, TROPAS, VIZINHOS, CORRIDAS)
    elif len(partes) == 2:  # versão 2, rerrolar e passar
        caracteristicas = (PLACARES,)
    else:                   # versão 1
        caracteristicas = (SITUACOES, VALORES, TROPAS, VIZINHOS)
    try:
        posicoes = [(FASES_V4 if VERSAO_ESTADO == 4 else FASES).index(partes[0])]
        for parte, opcoes in zip(partes[1:], caracteristicas):
            posicoes.append(opcoes.index(parte))
    except ValueError:
        return (1, [], chave)
    return (0, posicoes, chave)


def salvar_tabela(tabela, arquivo=ARQUIVO_TABELA, treino=None):
    """
    Grava a tabela treinada, com uma linha do arquivo por estado (fica fácil de ler e de mostrar).
    Os valores vão com todas as casas decimais: a tabela carregada é exatamente a que foi treinada e medida.
    :param treino: Dicionário com o resumo do treino (partidas, adversários, semente), só informativo.
    """
    cabecalho = {
        "formato": FORMATO_TABELA,
        "versao": VERSAO_TABELA,
        "campos_do_estado": list(campos_do_estado()),
        "parametros": parametros(),
        "treino": treino or {},
        "estados": len(tabela),
    }
    linhas = [f' {json.dumps(chave)}: {json.dumps(valor, ensure_ascii=False)},' for chave, valor in cabecalho.items()]
    estados = [f'  {json.dumps(est, ensure_ascii=False)}: {json.dumps(dict(sorted(tabela[est].items())))}'
               for est in sorted(tabela, key=_ordem_do_estado)]
    texto = "{\n" + "\n".join(linhas) + '\n "tabela": {\n' + ",\n".join(estados) + "\n }\n}\n"

    with open(arquivo, "w", encoding="utf-8") as saida:
        saida.write(texto)
    return arquivo


def carregar_tabela(arquivo=ARQUIVO_TABELA):
    """
    Lê a tabela treinada. Não treina nada: é o que a interface e o simulador usam para jogar.
    Uma tabela só vale com o estado resumido com que foi treinada, então carregar a tabela também
    passa VERSAO_ESTADO para a versão gravada nela (as tabelas sem a versão gravada são da versão 1).
    """
    global VERSAO_ESTADO
    dados = _ler_arquivo(arquivo)
    VERSAO_ESTADO = versao_do_estado(dados, arquivo)
    return dados["tabela"]


def versao_do_estado(dados, arquivo=ARQUIVO_TABELA):
    """A versão do estado com que a tabela foi treinada (1 se o arquivo não disser)."""
    versao = (dados.get("parametros") or {}).get("versao_estado", 1)
    if versao not in (1, 2, 3, 4):
        raise ValueError(f"'{arquivo}' usa uma versão do estado que este programa não conhece ({versao}).")
    return versao


def _ler_arquivo(arquivo):
    """O conteúdo inteiro do arquivo da tabela, já conferido. Levanta um erro que diz o que fazer."""
    try:
        with open(arquivo, "r", encoding="utf-8") as entrada:
            dados = json.load(entrada)
    except FileNotFoundError:
        raise FileNotFoundError(f"Tabela '{arquivo}' não encontrada. Rode antes: python treino_qlearning.py") from None
    except ValueError:  # não é um JSON (arquivo cortado ou alterado à mão)
        raise ValueError(f"'{arquivo}' não pôde ser lido. Treine de novo: python treino_qlearning.py") from None

    if (not isinstance(dados, dict) or dados.get("formato") != FORMATO_TABELA or dados.get("versao") != VERSAO_TABELA
            or not isinstance(dados.get("tabela"), dict)):
        raise ValueError(f"'{arquivo}' não é uma tabela Q desta versão. Treine de novo: python treino_qlearning.py")
    return dados


def informacoes_da_tabela(arquivo=ARQUIVO_TABELA):
    """Os parâmetros e o resumo do treino guardados junto com a tabela (sem a tabela)."""
    return {chave: valor for chave, valor in _ler_arquivo(arquivo).items() if chave != "tabela"}


# ==========================================
# JOGAR (tabela treinada, congelada)
# ==========================================

_tabelas_carregadas = {}  # arquivo -> tabela já lida (cada arquivo é lido uma vez só enquanto o programa está aberto)


def tabela_treinada(arquivo=ARQUIVO_TABELA):
    """
    A tabela treinada, para jogar. O arquivo é lido na primeira vez que a tabela é pedida e ela fica
    guardada na memória: a interface e o simulador a carregam ao iniciar, e depois cada jogada só
    consulta a tabela. Quem joga escolhe com ε = 0 e nunca chama atualizar_q, então a tabela fica
    congelada: é exatamente o modelo que foi treinado e medido.
    """
    global VERSAO_ESTADO
    if arquivo not in _tabelas_carregadas:
        tabela = carregar_tabela(arquivo)
        _tabelas_carregadas[arquivo] = (tabela, VERSAO_ESTADO)
    tabela, VERSAO_ESTADO = _tabelas_carregadas[arquivo]  # a versão do estado acompanha a tabela
    return tabela
