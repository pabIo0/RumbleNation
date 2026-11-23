"""
Treino do Q-learning do Rumble Nation (etapa 4).

O agente (qlearning.py) joga partidas completas contra um adversário de treino e atualiza a tabela Q a
cada decisão. Este arquivo faz o treino, mede o resultado e grava a tabela que a apresentação só carrega.

Como o treino funciona:
  - Partidas de 36 tropas (a partida padrão, a mesma dos testes da etapa 3).
  - A semente de cada partida é sorteada (muda o mapa, o mercado e os dados) e o agente alterna o
    lado: metade das partidas como J1, metade como J2.
  - O plano de treino é uma lista de etapas (adversário, número de partidas): primeiro o jogador
    aleatório, depois o Alfa-Beta de nível 1 (o da etapa 3).
  - A exploração (ε) e a taxa de aprendizado caem a cada partida, até o mínimo de cada uma.
  - O sorteio do treino tem semente fixa (SEMENTE_DO_SORTEIO): rodar de novo dá a mesma tabela e os
    mesmos números de vitórias. Só o tempo depende da máquina.

Como o resultado é medido:
  - Durante o treino: as vitórias do agente em cada bloco de partidas. É o modelo que está
    aprendendo, ainda explorando (com ε alto, boa parte das jogadas é sorteada).
  - Avaliação: de tempos em tempos, a tabela daquele momento joga congelada (ε = 0, sem aprender)
    contra adversários fixos, em sementes que o treino nunca usa, como J1 e como J2. Além do
    aleatório e dos Alfa-Beta 1 e 2, entram no gráfico o Alfa-Beta 4 e o 6 (AVALIACOES_EXTRAS),
    contra os quais a tabela perde mais. Avaliar não muda a tabela: o treino aprende igual.
  - As partidas de cada avaliação são divididas entre os núcleos do processador, porque os
    Alfa-Beta mais fortes são lentos. O resultado é o mesmo de jogar uma partida depois da outra.

Rodar:  python treino_qlearning.py                               treino completo (o plano padrão, logo abaixo);
                                                                 leva perto de 1 hora, quase tudo na avaliação
        python treino_qlearning.py aleatorio 3000                 treino curto: 3.000 partidas contra o aleatório
        python treino_qlearning.py aleatorio 5000 alfabeta2 5000  outro plano, em duas etapas
        python treino_qlearning.py aleatorio 10000 mistura 10000  "mistura": a cada partida, um dos
                                                                 adversários de MISTURA, sorteado
Para comparar vários planos de treino entre si: python comparar_treinos.py

Arquivos gravados na pasta de onde o Python foi chamado:
    tabela_q.json           a tabela treinada (para jogar, ela é só carregada)
    treino_qlearning.csv    planilha para o Excel (separador ';' e vírgula decimal), uma linha por bloco
    treino_qlearning.png    gráfico partidas jogadas x vitórias (precisa do matplotlib)
Um plano passado na linha de comando grava com o sufixo "_teste" (tabela_q_teste.json etc.), para um
teste não trocar sem querer a tabela da apresentação. O plano oficial é o PLANO_DE_TREINO deste arquivo.
"""
import csv
import multiprocessing
import os
import random
import signal
import sys
import time
from collections import defaultdict
from datetime import datetime

from logica_jogo import LogicaJogo
from ia import TipoJogador, NOMES_TIPO, escolher_jogada
import qlearning
from qlearning import (EPSILON_INICIAL, EPSILON_MIN, EPSILON_DECAY,
                       TAXA_APRENDIZADO, TAXA_APRENDIZADO_MIN, TAXA_APRENDIZADO_DECAY,
                       escolher_acao, atualizar_q, saldo_projetado, recompensa_de_shaping, recompensa_do_fim)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")  # Evita erro com 'ε' e '×' em consoles antigos

# ==========================================
# PARÂMETROS DO TREINO
# ==========================================

TROPAS = 36                                    # partida padrão (a rápida tem 18)
# Etapas (adversário, partidas); ex.: "alfabeta2", "minimax1". Com o estado versão 2 (tabela maior), 40.000
# partidas foram melhores que 20.000 contra o Aleatório e o Alfa-Beta 1 (python comparar_treinos.py --estados).
PLANO_DE_TREINO = [("aleatorio", 20000), ("alfabeta1", 20000)]
MISTURA = ("alfabeta1", "alfabeta2", "alfabeta3")  # o adversário "mistura": um destes, sorteado a cada partida
BLOCO = 500                                    # partidas por linha da planilha e por ponto do gráfico

SEMENTE_DO_SORTEIO = 2026                      # semente do sorteio do treino (sementes das partidas e exploração)
SEMENTES_DE_TREINO = (100_000, 999_999)        # faixa de onde sai a semente de cada partida de treino

# Avaliação: sementes que o treino nunca sorteia (ficam fora da faixa acima). Começam na 123, a dos testes da etapa 3.
SEMENTES_DE_AVALIACAO = range(123, 623)        # 500 sementes x 2 lados = 1.000 partidas por adversário
ADVERSARIOS_DE_AVALIACAO = ("aleatorio", "alfabeta1", "alfabeta2")
AVALIAR_A_CADA = 1000                          # partidas de treino entre duas avaliações (múltiplo do BLOCO)
# Avaliação extra, contra os Alfa-Beta mais fortes: entra no gráfico, na planilha e no resumo do treino, nas
# mesmas sementes. O comparar_treinos.py e o convergencia_qlearning.py continuam só com os ADVERSARIOS_DE_AVALIACAO.
# (adversário, a cada quantas partidas de treino; múltiplo de AVALIAR_A_CADA). O 6 é umas 8 vezes mais lento que o 4.
AVALIACOES_EXTRAS = (("alfabeta4", 1000), ("alfabeta6", 4000))
# Sementes por tarefa na avaliação em paralelo (cada semente são 2 partidas). Adversário mais lento, tarefa menor.
SEMENTES_POR_TAREFA = {"aleatorio": 500, "alfabeta1": 250, "alfabeta2": 100, "alfabeta3": 50, "alfabeta4": 25}
SEMENTES_POR_TAREFA_PADRAO = 10                # os outros (Alfa-Beta 5 em diante)

# Quantas partidas bastam: a taxa da avaliação "estabilizou" quando a média de algumas avaliações seguidas
# deixa de se afastar do nível final mais que a tolerância
ULTIMAS_AVALIACOES = 5                         # o nível final é a média destas últimas avaliações
AVALIACOES_POR_MEDIA = 3                       # avaliações seguidas em cada média (uma avaliação sozinha oscila demais)
TOLERANCIA_PONTOS = 3.0                        # pontos percentuais

ARQUIVO_TABELA = qlearning.ARQUIVO_TABELA
ARQUIVO_CSV = "treino_qlearning.csv"
ARQUIVO_GRAFICO = "treino_qlearning.png"
SUFIXO_DE_TESTE = "_teste"


# =============================================================================
#  ADVERSÁRIOS
# =============================================================================

def normalizar_chave(chave):
    """'Alfa-Beta 2' -> 'alfabeta2'; 'Aleatório' -> 'aleatorio'."""
    return chave.strip().lower().replace("ó", "o").replace("-", "").replace("_", "").replace(" ", "")


def e_mistura(chave):
    return normalizar_chave(chave) == "mistura"


def tipo_e_nivel(chave):
    """'alfabeta2' -> (TipoJogador.ALFA_BETA, 2); 'minimax3' -> (TipoJogador.MINIMAX, 3); 'aleatorio' -> (None, None)."""
    chave = normalizar_chave(chave)
    if chave == "aleatorio":
        return None, None
    for prefixo, tipo in (("alfabeta", TipoJogador.ALFA_BETA), ("minimax", TipoJogador.MINIMAX)):
        if chave.startswith(prefixo) and chave[len(prefixo):].isdigit() and int(chave[len(prefixo):]) >= 1:
            return tipo, int(chave[len(prefixo):])
    raise ValueError(f"Adversário desconhecido: '{chave}'. Use aleatorio, alfabetaN, minimaxN (N = nível, a partir de 1) ou mistura.")


def nome_do_adversario(chave):
    """'aleatorio' -> 'Aleatório'; 'alfabeta2' -> 'Alfa-Beta 2'; 'mistura' -> 'Alfa-Beta 1, 2 ou 3'."""
    if e_mistura(chave):
        partes = [tipo_e_nivel(opcao) for opcao in MISTURA]
        if partes[0][0] is not None and all(tipo == partes[0][0] for tipo, _ in partes):  # todos do mesmo tipo
            nomes = [f"{NOMES_TIPO[partes[0][0]]} {partes[0][1]}"] + [str(nivel) for _, nivel in partes[1:]]
        else:
            nomes = [nome_do_adversario(opcao) for opcao in MISTURA]
        return ", ".join(nomes[:-1]) + " ou " + nomes[-1]
    tipo, nivel = tipo_e_nivel(chave)
    if tipo is None:
        return "Aleatório"
    return f"{NOMES_TIPO[tipo]} {nivel}"


def criar_adversario(chave, sorteio):
    """
    Devolve a função que escolhe a jogada do adversário (recebe o motor, devolve a Jogada).
    O aleatório sorteia entre TODAS as jogadas possíveis, inclusive as cartas.
    O Minimax e o Alfa-Beta são os da etapa 3 (ia.py), no nível pedido.
    A mistura sorteia, no começo de cada partida, um dos adversários de MISTURA, que joga a partida toda.
    """
    if e_mistura(chave):
        opcoes = [criar_adversario(opcao, sorteio) for opcao in MISTURA]
        da_partida = {"motor": None, "escolher": None}

        def escolher(motor):
            if motor is not da_partida["motor"]:  # primeira jogada do adversário numa partida nova
                da_partida["motor"] = motor
                da_partida["escolher"] = sorteio.choice(opcoes)
            return da_partida["escolher"](motor)
        return escolher

    tipo, nivel = tipo_e_nivel(chave)
    if tipo is None:
        return lambda motor: sorteio.choice(motor.gerar_jogadas_possiveis())
    return lambda motor: escolher_jogada(motor, tipo, nivel).jogada


# =============================================================================
#  UMA PARTIDA
# =============================================================================

def jogar_partida(tabela, semente, lado, adversario, epsilon=0.0, sorteio=None, taxa=None):
    """
    Joga uma partida inteira: o agente de um lado (1 = J1, 2 = J2) e o adversário do outro.

    Treino (taxa informada): a tabela é atualizada a cada decisão do agente. A atualização de uma
    decisão só acontece na decisão SEGUINTE do agente, quando ele já vê a resposta do adversário:
        recompensa     = shaping γ · Φ(s') − Φ(s), com o placar projetado das duas decisões
        próximo estado = a posição dessa decisão seguinte
    A última decisão é fechada no fim da partida: o estado final tem potencial zero, e entra a
    recompensa de vitória, empate ou derrota.

    Avaliação e jogo de verdade (taxa=None, epsilon=0): a tabela não muda e nada é sorteado.

    :return: Saldo final do agente (meus pontos − pontos do adversário na auditoria): > 0 é vitória.
    """
    aprender = taxa is not None
    motor = LogicaJogo(TROPAS, seed=semente)
    anterior = None  # (estado, ação, saldo projetado) da última decisão do agente, à espera da consequência

    while motor.gerar_jogadas_possiveis():
        if motor.id_jogador_atual != lado:
            motor.aplicar_jogada(adversario(motor), conferir=False)
            continue

        saldo = saldo_projetado(motor, lado) if aprender else None
        if aprender and anterior is not None:
            estado_antigo, acao, saldo_antes = anterior
            atualizar_q(tabela, estado_antigo, acao, recompensa_de_shaping(saldo_antes, saldo), motor, taxa)

        jogada, estado, _ = escolher_acao(tabela, motor, epsilon, sorteio)
        anterior = (estado, jogada.tipo, saldo)
        motor.aplicar_jogada(jogada, conferir=False)

    saldo_final = saldo_projetado(motor, lado)  # num estado final, o placar projetado é o placar real
    if aprender and anterior is not None:
        estado_antigo, acao, saldo_antes = anterior
        recompensa = recompensa_de_shaping(saldo_antes, 0) + recompensa_do_fim(saldo_final)  # Φ = 0 no estado final
        atualizar_q(tabela, estado_antigo, acao, recompensa, None, taxa)
    return saldo_final


# =============================================================================
#  AVALIAÇÃO (tabela congelada, sementes que o treino não usa)
# =============================================================================

class Avaliacao:
    """Resultado de uma avaliação contra um adversário: vitórias, empates, derrotas e saldo médio de pontos."""
    def __init__(self, vitorias, empates, derrotas, saldo_medio):
        self.vitorias = vitorias
        self.empates = empates
        self.derrotas = derrotas
        self.saldo_medio = saldo_medio

    def partidas(self):
        return self.vitorias + self.empates + self.derrotas

    def taxa(self):
        """Taxa de vitórias, em %."""
        return 100.0 * self.vitorias / self.partidas()


def avaliar(tabela, chave_adversario, sementes=None):
    """
    A tabela joga congelada (ε = 0, sem aprender) contra o adversário: cada semente duas vezes, uma
    com o agente como J1 e outra como J2. Contra o aleatório, o sorteio do adversário sai da semente
    e do lado, então a mesma tabela dá sempre o mesmo resultado.
    :param sementes: Sementes das partidas (sem informar, as SEMENTES_DE_AVALIACAO).
    """
    vitorias, empates, derrotas, soma = _jogar_avaliacao(tabela, chave_adversario, sementes)
    return Avaliacao(vitorias, empates, derrotas, soma / (vitorias + empates + derrotas))


def _jogar_avaliacao(tabela, chave_adversario, sementes=None):
    """As partidas de avaliar(): devolve (vitórias, empates, derrotas, soma dos saldos)."""
    vitorias = empates = derrotas = soma = 0
    for semente in (SEMENTES_DE_AVALIACAO if sementes is None else sementes):
        for lado in (1, 2):
            adversario = criar_adversario(chave_adversario, random.Random(f"avaliacao:{semente}:{lado}"))
            saldo = jogar_partida(tabela, semente, lado, adversario)
            soma += saldo
            if saldo > 0:
                vitorias += 1
            elif saldo < 0:
                derrotas += 1
            else:
                empates += 1
    return vitorias, empates, derrotas, soma


def adversarios_avaliados(partidas_jogadas):
    """Contra quem a avaliação padrão joga nesse ponto do treino: os ADVERSARIOS_DE_AVALIACAO sempre e os
    AVALIACOES_EXTRAS nos pontos da frequência de cada um (o ponto de partida conta para todos)."""
    return list(ADVERSARIOS_DE_AVALIACAO) + [chave for chave, a_cada in AVALIACOES_EXTRAS if partidas_jogadas % a_cada == 0]


def adversarios_do_grafico():
    """Todos os adversários da avaliação padrão, na ordem das colunas da planilha e da legenda do gráfico."""
    return list(ADVERSARIOS_DE_AVALIACAO) + [chave for chave, _ in AVALIACOES_EXTRAS]


def frequencia_da_avaliacao(chave):
    """A cada quantas partidas de treino esse adversário entra na avaliação padrão."""
    return dict(AVALIACOES_EXTRAS).get(chave, AVALIAR_A_CADA)


# O grupo de processos das avaliações: aberto pelo main() durante o treino. Sem ele (quando outro programa
# chama treinar() sem informar a avaliação), a avaliação padrão joga uma partida depois da outra.
_PROCESSOS = None


def _ignorar_ctrl_c():
    """Nos processos da avaliação: o Ctrl+C fica só para o processo principal, que encerra os outros."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def _avaliar_parte(tarefa):
    """Num processo da avaliação: uma parte das sementes contra um adversário. Devolve os totais, para somar."""
    tabela, versao_do_estado, chave, sementes = tarefa
    qlearning.VERSAO_ESTADO = versao_do_estado  # a mesma versão do estado do processo principal
    return (chave, sementes[0]) + _jogar_avaliacao(tabela, chave, sementes)


def avaliacao_padrao(tabela, partidas_jogadas=None):
    """
    A avaliação do treino: contra cada um dos ADVERSARIOS_DE_AVALIACAO e, na frequência de cada um, os
    AVALIACOES_EXTRAS, todos nas SEMENTES_DE_AVALIACAO. Com o grupo de processos aberto, as partidas são
    divididas entre os núcleos (as partes mais demoradas primeiro); o resultado é o mesmo de jogar tudo aqui.
    """
    chaves = adversarios_avaliados(partidas_jogadas or 0)
    if _PROCESSOS is None:
        return {chave: avaliar(tabela, chave) for chave in chaves}
    sementes = list(SEMENTES_DE_AVALIACAO)
    tarefas = []
    for chave in sorted(chaves, key=lambda c: SEMENTES_POR_TAREFA.get(c, SEMENTES_POR_TAREFA_PADRAO)):
        passo = SEMENTES_POR_TAREFA.get(chave, SEMENTES_POR_TAREFA_PADRAO)
        tarefas += [(tabela, qlearning.VERSAO_ESTADO, chave, sementes[i:i + passo]) for i in range(0, len(sementes), passo)]
    partes = defaultdict(list)
    for chave, primeira_semente, *totais in _PROCESSOS.imap_unordered(_avaliar_parte, tarefas):
        partes[chave].append((primeira_semente, totais))
    resultado = {}
    for chave in chaves:
        vitorias = empates = derrotas = soma = 0
        for _, (v, e, d, s) in sorted(partes[chave]):
            vitorias, empates, derrotas, soma = vitorias + v, empates + e, derrotas + d, soma + s
        resultado[chave] = Avaliacao(vitorias, empates, derrotas, soma / (vitorias + empates + derrotas))
    return resultado


# =============================================================================
#  TREINO
# =============================================================================

class Bloco:
    """
    Uma linha do resultado: o que aconteceu num bloco de partidas de treino.
    A primeira linha é o ponto de partida (0 partidas): só a avaliação da tabela ainda vazia.
    """
    def __init__(self, partidas_jogadas, adversario, epsilon, taxa, vitorias, empates, derrotas, vitorias_acumuladas):
        self.partidas_jogadas = partidas_jogadas        # total de partidas de treino até o fim deste bloco
        self.adversario = adversario                    # chave do adversário de treino neste bloco
        self.epsilon = epsilon                          # ε no fim do bloco
        self.taxa = taxa                                # taxa de aprendizado no fim do bloco
        self.vitorias = vitorias                        # do agente, neste bloco
        self.empates = empates
        self.derrotas = derrotas
        self.vitorias_acumuladas = vitorias_acumuladas  # desde a primeira partida
        self.avaliacoes = {}                            # chave do adversário -> Avaliacao (só nos blocos avaliados)

    def partidas(self):
        return self.vitorias + self.empates + self.derrotas

    def taxa_de_vitorias(self):
        """Vitórias do agente neste bloco, em % (None no ponto de partida, que não tem partidas de treino)."""
        if self.partidas() == 0:
            return None
        return 100.0 * self.vitorias / self.partidas()


def conferir_plano(plano):
    """Levanta ValueError se o plano não puder ser treinado (adversário desconhecido ou etapa que não fecha blocos)."""
    if not plano:
        raise ValueError("o plano de treino está vazio")
    if AVALIAR_A_CADA % BLOCO != 0:
        raise ValueError(f"AVALIAR_A_CADA ({AVALIAR_A_CADA}) deve ser múltiplo do BLOCO ({BLOCO})")
    for chave, partidas in plano:
        for opcao in (MISTURA if e_mistura(chave) else [chave]):
            tipo_e_nivel(opcao)
        if partidas < BLOCO or partidas % BLOCO != 0:
            raise ValueError(f"o número de partidas de cada etapa deve ser múltiplo de {BLOCO}")


def treinar(plano=PLANO_DE_TREINO, mostrar=True, avaliacao=None, semente_do_sorteio=None):
    """
    Treina uma tabela nova, do zero, seguindo o plano [(adversário, partidas), ...].
    :param avaliacao: Função (tabela, partidas jogadas) -> {adversário: Avaliacao}, chamada no ponto
                      de partida e a cada AVALIAR_A_CADA partidas. Sem informar, a avaliacao_padrao.
                      O comparar_treinos.py usa outra (outros adversários e sementes, só no fim).
    :param semente_do_sorteio: Semente do sorteio do treino. Sem informar, SEMENTE_DO_SORTEIO.
    :return: (tabela, blocos) — a tabela Q treinada e a lista de Bloco: o ponto de partida (a tabela
             vazia, só avaliada) e depois um a cada BLOCO partidas.
    """
    conferir_plano(plano)
    if avaliacao is None:
        avaliacao = avaliacao_padrao
    sorteio = random.Random(SEMENTE_DO_SORTEIO if semente_do_sorteio is None else semente_do_sorteio)
    tabela = {}
    epsilon = EPSILON_INICIAL
    taxa = TAXA_APRENDIZADO

    partidas_jogadas = 0
    vitorias_acumuladas = 0
    vitorias = empates = derrotas = 0

    # Ponto de partida: a tabela vazia (todo Q vale 0, então o agente joga sempre a primeira ação da lista)
    ponto_de_partida = Bloco(0, plano[0][0], epsilon, taxa, 0, 0, 0, 0)
    ponto_de_partida.avaliacoes = dict(avaliacao(tabela, 0))
    blocos = [ponto_de_partida]
    if mostrar:
        print(linha_do_bloco(ponto_de_partida), flush=True)

    for chave_adversario, partidas in plano:
        adversario = criar_adversario(chave_adversario, sorteio)

        for _ in range(partidas):
            semente = sorteio.randint(*SEMENTES_DE_TREINO)
            lado = 1 if partidas_jogadas % 2 == 0 else 2  # alterna: metade como J1, metade como J2

            saldo = jogar_partida(tabela, semente, lado, adversario, epsilon, sorteio, taxa)

            partidas_jogadas += 1
            if saldo > 0:
                vitorias += 1
                vitorias_acumuladas += 1
            elif saldo < 0:
                derrotas += 1
            else:
                empates += 1

            epsilon = max(EPSILON_MIN, epsilon * EPSILON_DECAY)
            taxa = max(TAXA_APRENDIZADO_MIN, taxa * TAXA_APRENDIZADO_DECAY)

            if partidas_jogadas % BLOCO == 0:
                bloco = Bloco(partidas_jogadas, chave_adversario, epsilon, taxa, vitorias, empates, derrotas,
                              vitorias_acumuladas)
                if partidas_jogadas % AVALIAR_A_CADA == 0:
                    bloco.avaliacoes = dict(avaliacao(tabela, partidas_jogadas))
                blocos.append(bloco)
                vitorias = empates = derrotas = 0
                if mostrar:
                    print(linha_do_bloco(bloco), flush=True)

    return tabela, blocos


# =============================================================================
#  QUANTAS PARTIDAS BASTAM
# =============================================================================

def ponto_de_estabilizacao(blocos, chave_adversario):
    """
    Em que partida a taxa de vitórias da avaliação estabilizou contra esse adversário.
      - O nível final é a média das ULTIMAS_AVALIACOES.
      - Uma avaliação sozinha oscila alguns pontos para cima e para baixo (são poucas centenas de
        partidas), então a conta usa a média de AVALIACOES_POR_MEDIA avaliações seguidas.
      - O ponto de estabilização é a primeira avaliação a partir da qual TODAS essas médias ficam a
        no máximo TOLERANCIA_PONTOS do nível final.
    :return: (partidas, nível final em %), ou None se houver avaliações de menos para dizer.
    """
    pontos = [(bloco.partidas_jogadas, bloco.avaliacoes[chave_adversario].taxa())
              for bloco in blocos if chave_adversario in bloco.avaliacoes]
    if len(pontos) < ULTIMAS_AVALIACOES + AVALIACOES_POR_MEDIA:
        return None
    nivel_final = sum(taxa for _, taxa in pontos[-ULTIMAS_AVALIACOES:]) / ULTIMAS_AVALIACOES

    estavel_desde = None
    for i in range(len(pontos) - AVALIACOES_POR_MEDIA + 1):
        media = sum(taxa for _, taxa in pontos[i:i + AVALIACOES_POR_MEDIA]) / AVALIACOES_POR_MEDIA
        if abs(media - nivel_final) <= TOLERANCIA_PONTOS:
            if estavel_desde is None:
                estavel_desde = pontos[i][0]
        else:
            estavel_desde = None
    return estavel_desde, nivel_final


# =============================================================================
#  TEXTO, PLANILHA E GRÁFICO
# =============================================================================

def virgula(numero, casas=1):
    """Número com vírgula decimal: 52.4 -> '52,4'."""
    return f"{numero:.{casas}f}".replace(".", ",")


def milhar(numero):
    """Inteiro com separador de milhar: 12345 -> '12.345'."""
    return f"{numero:,}".replace(",", ".")


def contar(numero, singular, plural):
    """Quantidade com a palavra no número certo: '1 empate', '2 empates'."""
    return f"{milhar(numero)} {singular if numero == 1 else plural}"


def texto_do_plano(plano):
    return ", depois ".join(f"{milhar(partidas)} contra o {nome_do_adversario(chave)}" for chave, partidas in plano)


def linha_do_bloco(bloco):
    """Uma linha de andamento para a tela."""
    if bloco.partidas() == 0:
        linha = f"{'0':>8s} partidas | tabela vazia, antes do treino"
    else:
        linha = (f"{milhar(bloco.partidas_jogadas):>8s} partidas | {nome_do_adversario(bloco.adversario):<11s} | "
                 f"ε {virgula(bloco.epsilon, 3)} | taxa {virgula(bloco.taxa, 3)} | "
                 f"vitórias no bloco {bloco.vitorias:>4d} ({virgula(bloco.taxa_de_vitorias()):>5s}%)")
    if bloco.avaliacoes:
        linha += " | avaliação: " + ", ".join(f"{nome_do_adversario(chave)} {virgula(avaliacao.taxa())}%"
                                               for chave, avaliacao in bloco.avaliacoes.items())
    return linha


def gravar_csv(blocos, arquivo):
    """Planilha no padrão do Excel em português: separador ';', vírgula decimal e acentos (UTF-8 com BOM)."""
    cabecalho = ["Partidas jogadas", "Adversário de treino", "Epsilon", "Taxa de aprendizado",
                 "Vitórias no bloco", "Empates no bloco", "Derrotas no bloco", "Taxa de vitórias no bloco (%)",
                 "Vitórias acumuladas", "Taxa de vitórias acumulada (%)"]
    for chave in adversarios_do_grafico():
        nome = nome_do_adversario(chave)
        cabecalho += [f"Avaliação x {nome}: vitórias", f"Avaliação x {nome}: partidas", f"Avaliação x {nome} (%)",
                      f"Avaliação x {nome}: saldo médio de pontos"]

    with open(arquivo, "w", newline="", encoding="utf-8-sig") as saida:
        escritor = csv.writer(saida, delimiter=";")
        escritor.writerow(cabecalho)
        for bloco in blocos:
            if bloco.partidas() == 0:  # ponto de partida: só tem a avaliação da tabela vazia
                linha = [0, "(antes do treino)", virgula(bloco.epsilon, 4), virgula(bloco.taxa, 4), "", "", "", "", "", ""]
            else:
                linha = [bloco.partidas_jogadas, nome_do_adversario(bloco.adversario), virgula(bloco.epsilon, 4),
                         virgula(bloco.taxa, 4), bloco.vitorias, bloco.empates, bloco.derrotas,
                         virgula(bloco.taxa_de_vitorias()), bloco.vitorias_acumuladas,
                         virgula(100.0 * bloco.vitorias_acumuladas / bloco.partidas_jogadas)]
            for chave in adversarios_do_grafico():
                avaliacao = bloco.avaliacoes.get(chave)
                if avaliacao is None:
                    linha += ["", "", "", ""]
                else:
                    linha += [avaliacao.vitorias, avaliacao.partidas(), virgula(avaliacao.taxa()),
                              virgula(avaliacao.saldo_medio)]
            escritor.writerow(linha)


# Cores do gráfico: uma por adversário, a mesma nos dois painéis
COR_DO_ADVERSARIO = {"aleatorio": "#2a78d6", "alfabeta1": "#eb6834", "alfabeta2": "#1baf7a"}
CORES_EXTRAS = ("#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
COR_FUNDO = "#fcfcfb"
COR_TEXTO = "#0b0b0b"
COR_TEXTO_SECUNDARIO = "#52514e"
COR_GRADE = "#e1e0d9"
COR_EIXO = "#c3c2b7"


DISTANCIA_ENTRE_ROTULOS = 4.5  # pontos percentuais, no eixo das vitórias


def afastar(valores, distancia):
    """
    Alturas dos rótulos de valores, na ordem dos valores: o mais perto possível de cada valor, com pelo
    menos `distancia` entre dois rótulos vizinhos. Rótulos que se encostariam formam um grupo, centrado
    na média dos valores dele.
    """
    grupos = []
    for i in sorted(range(len(valores)), key=lambda j: valores[j]):
        grupos.append([i])
        while len(grupos) > 1:
            de_baixo, de_cima = grupos[-2], grupos[-1]
            if _base_do_grupo(valores, de_cima, distancia) < _base_do_grupo(valores, de_baixo, distancia) + len(de_baixo) * distancia:
                grupos[-2:] = [de_baixo + de_cima]
            else:
                break
    alturas = [0.0] * len(valores)
    for grupo in grupos:
        base = _base_do_grupo(valores, grupo, distancia)
        for posicao, i in enumerate(grupo):
            alturas[i] = base + posicao * distancia
    return alturas


def _base_do_grupo(valores, grupo, distancia):
    """Altura do rótulo mais baixo de um grupo de rótulos centrado na média dos valores."""
    return sum(valores[i] for i in grupo) / len(grupo) - (len(grupo) - 1) * distancia / 2


def gravar_grafico(blocos, arquivo, titulo):
    """
    Gráfico partidas jogadas x vitórias, em dois painéis com o mesmo eixo de partidas:
      1. vitórias do modelo durante o treino, por bloco (a cor é a do adversário de treino);
      2. vitórias da tabela congelada na avaliação, contra cada adversário fixo.
    :return: False se o matplotlib não estiver instalado (o gráfico é opcional; a planilha tem os mesmos números).
    """
    try:
        import matplotlib
        matplotlib.use("Agg")  # grava o arquivo sem abrir janela
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter
        from matplotlib.transforms import offset_copy
    except ImportError:
        return False

    cores = dict(COR_DO_ADVERSARIO)
    extras = iter(CORES_EXTRAS)  # na ordem fixa da paleta: Alfa-Beta 4 amarelo, Alfa-Beta 6 magenta
    for chave in [bloco.adversario for bloco in blocos] + adversarios_do_grafico():
        if chave not in cores:
            cores[chave] = next(extras, COR_TEXTO_SECUNDARIO)

    figura, (treino, avaliacao) = plt.subplots(2, 1, sharex=True, figsize=(9.5, 7.6), dpi=150,
                                               gridspec_kw={"hspace": 0.32})
    figura.patch.set_facecolor(COR_FUNDO)
    for painel in (treino, avaliacao):
        painel.set_facecolor(COR_FUNDO)
        painel.grid(axis="y", color=COR_GRADE, linewidth=0.8)
        painel.set_axisbelow(True)
        for lado in ("top", "right", "left"):
            painel.spines[lado].set_visible(False)
        painel.spines["bottom"].set_color(COR_EIXO)
        painel.tick_params(colors=COR_TEXTO_SECUNDARIO, length=0, labelsize=9)
        painel.set_ylim(0, 100)
        painel.set_yticks(range(0, 101, 20))
        painel.yaxis.set_major_formatter(FuncFormatter(lambda valor, _: f"{valor:.0f}%"))
    avaliacao.tick_params(axis="x", length=3, color=COR_EIXO)
    avaliacao.xaxis.set_major_formatter(FuncFormatter(lambda valor, _: milhar(int(valor))))
    avaliacao.set_xlabel("Partidas de treino jogadas", color=COR_TEXTO_SECUNDARIO, fontsize=10)
    total = blocos[-1].partidas_jogadas
    avaliacao.set_xlim(-0.015 * total, 1.09 * total)  # folga para o ponto da partida 0 e para os valores do fim das linhas

    # Painel 1: o modelo aprendendo. Cada etapa do plano é um trecho da linha, na cor do adversário de treino.
    jogados = [bloco for bloco in blocos if bloco.partidas() > 0]
    xs = [bloco.partidas_jogadas for bloco in jogados]
    ys = [bloco.taxa_de_vitorias() for bloco in jogados]
    inicio = 0
    for i in range(1, len(jogados) + 1):
        if i == len(jogados) or jogados[i].adversario != jogados[inicio].adversario:
            de = max(inicio - 1, 0)  # liga o trecho ao último ponto do trecho anterior
            treino.plot(xs[de:i], ys[de:i], color=cores[jogados[inicio].adversario], linewidth=2,
                        solid_capstyle="round", solid_joinstyle="round")
            inicio = i
            if inicio < len(jogados):
                # Troca de adversário de treino: um fio vertical nos dois painéis e o aviso no de cima
                troca_em = xs[inicio - 1]
                for painel in (treino, avaliacao):
                    painel.axvline(troca_em, color=COR_EIXO, linewidth=0.8, zorder=1)
                treino.annotate(f"daqui em diante, treino contra o {nome_do_adversario(jogados[inicio].adversario)}",
                                (troca_em, 100), xytext=(5, -3), textcoords="offset points", va="top", fontsize=8.5,
                                color=COR_TEXTO_SECUNDARIO)
    treino.annotate(f"{virgula(ys[-1])}%", (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=9, color=COR_TEXTO)
    treino.set_title(f"Vitórias do modelo durante o treino (a cada {milhar(BLOCO)} partidas, ainda explorando)",
                     loc="left", fontsize=10.5, color=COR_TEXTO, pad=8)

    # Painel 2: a tabela congelada (ε = 0) contra adversários fixos, em sementes que o treino não usa
    finais = []
    for chave in adversarios_do_grafico():
        pontos = [(bloco.partidas_jogadas, bloco.avaliacoes[chave].taxa()) for bloco in blocos if chave in bloco.avaliacoes]
        if not pontos:
            continue
        avaliacao.plot([x for x, _ in pontos], [y for _, y in pontos], color=cores[chave], linewidth=2,
                       marker="o", markersize=5, markeredgecolor=COR_FUNDO, markeredgewidth=1.2,
                       solid_capstyle="round", solid_joinstyle="round", label=nome_do_adversario(chave))
        finais.append(pontos[-1])
    # Valor no fim de cada linha; rótulos que ficariam encostados são afastados na vertical
    ao_lado = offset_copy(avaliacao.transData, fig=figura, x=6, y=0, units="points")
    for (x, y), altura in zip(finais, afastar([y for _, y in finais], DISTANCIA_ENTRE_ROTULOS)):
        avaliacao.text(x, altura, f"{virgula(y)}%", transform=ao_lado, va="center", fontsize=9, color=COR_TEXTO)
    partidas_da_avaliacao = 2 * len(SEMENTES_DE_AVALIACAO)
    avaliacao.set_title(f"Vitórias da tabela congelada (ε = 0) em {milhar(partidas_da_avaliacao)} partidas de avaliação, "
                        f"com sementes fora do treino", loc="left", fontsize=10.5, color=COR_TEXTO, pad=8)

    # Uma legenda só: a cor é o adversário, nos dois painéis (em duas linhas quando são mais de 4)
    chaves = list(dict.fromkeys([bloco.adversario for bloco in blocos] + adversarios_do_grafico()))
    marcas = [plt.Line2D([], [], color=cores[chave], linewidth=2) for chave in chaves]
    rotulos = []
    for chave in chaves:
        rotulo = f"contra o {nome_do_adversario(chave)}"
        if frequencia_da_avaliacao(chave) != AVALIAR_A_CADA:
            rotulo += f" (avaliado a cada {milhar(frequencia_da_avaliacao(chave))} partidas)"
        rotulos.append(rotulo)
    colunas = len(chaves) if len(chaves) <= 4 else (len(chaves) + 1) // 2  # em duas linhas, lida coluna por coluna
    legenda = figura.legend(marcas, rotulos, loc="upper left", bbox_to_anchor=(0.06, 0.935), ncol=colunas,
                            frameon=False, fontsize=9.5, handlelength=1.6, columnspacing=1.8)
    for texto in legenda.get_texts():
        texto.set_color(COR_TEXTO_SECUNDARIO)

    figura.suptitle(titulo, x=0.065, y=0.975, ha="left", fontsize=13, color=COR_TEXTO, fontweight="bold")
    figura.subplots_adjust(left=0.075, right=0.975, top=0.84 if colunas == len(chaves) else 0.815, bottom=0.085)
    figura.savefig(arquivo, facecolor=COR_FUNDO)
    plt.close(figura)
    return True


def salvar(escrever, arquivo):
    """Grava o arquivo; se ele estiver aberto e travado (o Excel trava a planilha), grava com outro nome."""
    try:
        escrever(arquivo)
        return arquivo
    except PermissionError:
        base, extensao = arquivo.rsplit(".", 1)
        alternativo = f"{base}_{datetime.now():%Y-%m-%d_%H%M%S}.{extensao}"
        escrever(alternativo)
        return alternativo


def com_sufixo(arquivo, sufixo):
    base, extensao = arquivo.rsplit(".", 1)
    return f"{base}{sufixo}.{extensao}"


def resumo(tabela, blocos, plano, segundos):
    """As linhas do resumo final: tamanho da tabela, última avaliação e quantas partidas bastaram."""
    partidas = blocos[-1].partidas_jogadas
    pares = sum(len(acoes) for acoes in tabela.values())
    linhas = [f"Treino: {milhar(partidas)} partidas de {TROPAS} tropas ({texto_do_plano(plano)}), em {formatar_duracao(segundos)}.",
              f"Tabela: {len(tabela)} estados e {pares} pares (estado, ação)."]

    avaliados = [bloco for bloco in blocos if bloco.avaliacoes]
    if avaliados:
        ultima = avaliados[-1]
        linhas.append(f"Última avaliação (tabela congelada, ε = 0, {milhar(2 * len(SEMENTES_DE_AVALIACAO))} partidas por adversário, "
                      f"sementes {SEMENTES_DE_AVALIACAO[0]} a {SEMENTES_DE_AVALIACAO[-1]}):")
        for chave, avaliacao in ultima.avaliacoes.items():
            linhas.append(f"  contra o {nome_do_adversario(chave):<11s}: {contar(avaliacao.vitorias, 'vitória', 'vitórias')}, "
                          f"{contar(avaliacao.empates, 'empate', 'empates')} e {contar(avaliacao.derrotas, 'derrota', 'derrotas')} "
                          f"({virgula(avaliacao.taxa())}% de vitórias), saldo médio de {virgula(avaliacao.saldo_medio):s} pontos")
        linhas.append(f"Quantas partidas bastam (a média de {AVALIACOES_POR_MEDIA} avaliações seguidas fica a no máximo "
                      f"{virgula(TOLERANCIA_PONTOS, 0)} pontos percentuais do nível final, que é a média das {ULTIMAS_AVALIACOES} últimas):")
        for chave in ultima.avaliacoes:
            ponto = ponto_de_estabilizacao(blocos, chave)
            if ponto is None:
                linhas.append(f"  contra o {nome_do_adversario(chave):<11s}: avaliações de menos para dizer")
            elif ponto[0] is None:
                linhas.append(f"  contra o {nome_do_adversario(chave):<11s}: ainda não estabilizou (nível final de {virgula(ponto[1])}%)")
            else:
                linhas.append(f"  contra o {nome_do_adversario(chave):<11s}: estável a partir de {milhar(ponto[0])} partidas "
                              f"(nível final de {virgula(ponto[1])}%)")
            if frequencia_da_avaliacao(chave) != AVALIAR_A_CADA:
                linhas[-1] += f"; avaliado a cada {milhar(frequencia_da_avaliacao(chave))} partidas"
    return linhas


def formatar_duracao(segundos):
    """'45 s', '3 min 20 s' ou '1 h 05 min'."""
    segundos = int(round(segundos))
    if segundos < 60:
        return f"{segundos} s"
    if segundos < 3600:
        return f"{segundos // 60} min {segundos % 60:02d} s"
    return f"{segundos // 3600} h {segundos % 3600 // 60:02d} min"


# =============================================================================
#  EXECUÇÃO
# =============================================================================

def ler_plano(argumentos):
    """Plano da linha de comando: pares 'adversário partidas'. Sem argumentos, o plano padrão."""
    if not argumentos:
        return PLANO_DE_TREINO, ""
    if len(argumentos) % 2 != 0:
        raise ValueError("faltou o número de partidas de uma etapa")
    plano = []
    for chave, partidas in zip(argumentos[::2], argumentos[1::2]):
        if not partidas.isdigit():
            raise ValueError(f"'{partidas}' não é um número de partidas")
        plano.append((chave.lower(), int(partidas)))
    conferir_plano(plano)
    return plano, SUFIXO_DE_TESTE


def main():
    try:
        plano, sufixo = ler_plano(sys.argv[1:])
        conferir_plano(plano)
    except ValueError as erro:
        print(f"Plano inválido: {str(erro).rstrip('.')}.")
        print("Uso: python treino_qlearning.py                               (plano padrão)")
        print("     python treino_qlearning.py aleatorio 3000                 (um treino curto de teste)")
        print("     python treino_qlearning.py aleatorio 5000 alfabeta2 5000  (duas etapas)")
        print("     python treino_qlearning.py aleatorio 10000 mistura 10000  (mistura: " + nome_do_adversario("mistura") + ")")
        sys.exit(1)

    sempre = [nome_do_adversario(chave) for chave in adversarios_do_grafico() if frequencia_da_avaliacao(chave) == AVALIAR_A_CADA]
    processos = os.cpu_count() or 1
    print(f"=== TREINO DO Q-LEARNING: {texto_do_plano(plano)} ===")
    print(f"Partidas de {TROPAS} tropas, sementes sorteadas (sorteio {SEMENTE_DO_SORTEIO}). A cada {milhar(AVALIAR_A_CADA)} partidas, "
          f"a tabela é avaliada em {milhar(2 * len(SEMENTES_DE_AVALIACAO))} partidas contra cada adversário: "
          f"{', '.join(sempre[:-1])} e {sempre[-1]}" +
          "".join(f"; {nome_do_adversario(chave)}, a cada {milhar(a_cada)}" for chave, a_cada in AVALIACOES_EXTRAS
                  if a_cada != AVALIAR_A_CADA) + ".")
    print(f"A avaliação é a parte mais demorada: as partidas dela são divididas entre {processos} processos.")
    print("Ctrl+C interrompe sem gravar nada.\n")

    global _PROCESSOS
    inicio = time.perf_counter()
    contexto = multiprocessing.get_context("spawn")  # o mesmo jeito de criar processos no Windows e no Linux
    _PROCESSOS = contexto.Pool(processos, initializer=_ignorar_ctrl_c)
    try:
        tabela, blocos = treinar(plano)
    except KeyboardInterrupt:
        _PROCESSOS.terminate()
        _PROCESSOS.join()
        print("\n[!] Treino interrompido. Nenhum arquivo foi gravado.")
        sys.exit(1)
    except BaseException:
        _PROCESSOS.terminate()
        _PROCESSOS.join()
        raise
    _PROCESSOS.close()
    _PROCESSOS.join()
    _PROCESSOS = None
    segundos = time.perf_counter() - inicio

    print()
    for linha in resumo(tabela, blocos, plano, segundos):
        print(linha)

    avaliados = [bloco for bloco in blocos if bloco.avaliacoes]
    treino = {
        "partidas": blocos[-1].partidas_jogadas,
        "tropas": TROPAS,
        "plano": [[nome_do_adversario(chave), partidas] for chave, partidas in plano],
        "semente_do_sorteio": SEMENTE_DO_SORTEIO,
        "sementes_de_treino": list(SEMENTES_DE_TREINO),
        "avaliacao_final": {nome_do_adversario(chave): {"vitorias": a.vitorias, "empates": a.empates, "derrotas": a.derrotas}
                            for chave, a in (avaliados[-1].avaliacoes.items() if avaliados else [])},
        "sementes_de_avaliacao": [SEMENTES_DE_AVALIACAO[0], SEMENTES_DE_AVALIACAO[-1]],
        "avaliacao_a_cada": {nome_do_adversario(chave): frequencia_da_avaliacao(chave) for chave in adversarios_do_grafico()},
    }
    titulo = f"Q-learning no Rumble Nation: {milhar(blocos[-1].partidas_jogadas)} partidas de treino"

    print()
    arquivo = salvar(lambda nome: qlearning.salvar_tabela(tabela, nome, treino), com_sufixo(ARQUIVO_TABELA, sufixo))
    print(f"Tabela salva em {arquivo}")
    arquivo = salvar(lambda nome: gravar_csv(blocos, nome), com_sufixo(ARQUIVO_CSV, sufixo))
    print(f"Planilha salva em {arquivo}")
    arquivo_grafico = com_sufixo(ARQUIVO_GRAFICO, sufixo)
    if gravar_grafico(blocos, arquivo_grafico, titulo):
        print(f"Gráfico salvo em {arquivo_grafico}")
    else:
        print("[AVISO] Gráfico não gravado: o matplotlib não está instalado. Instale com  pip install matplotlib  "
              "e rode de novo, ou faça o gráfico no Excel com a planilha.")


if __name__ == "__main__":
    main()
