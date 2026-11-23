"""
Inteligência Artificial do Rumble Nation: Minimax com antecipação limitada e poda alfa-beta (etapa 3)
e Q-Learning (etapa 4).

    heuristica(motor)        avaliação de um estado: pontos do J1 menos pontos do J2 no placar
                             projetado (o que a auditoria daria se a partida terminasse agora)
    minimax(...)             busca com antecipação limitada, sem poda
    alfa_beta(...)           a mesma busca, com poda alfa-beta
    escolher_jogada(...)     ponto de entrada: decide a jogada do jogador da vez (Minimax, Alfa-Beta
                             ou Q-Learning)
    carregar_q_learning()    carrega a tabela treinada do Q-Learning (uma vez, ao iniciar o programa)
    TemposMedios             tempo médio de execução por algoritmo e nível

Convenções:
  - O J1 é sempre o MAX e o J2 é sempre o MIN (valor positivo = bom para o J1).
  - Um turno pode ter várias jogadas seguidas do mesmo jogador (rerrolar, usar carta, alocar).
    Por isso quem maximiza ou minimiza em cada nó é o jogador da vez daquele estado, e não a
    profundidade ser par ou ímpar.
  - O nível de antecipação é o número de jogadas olhadas à frente, ou seja, níveis da árvore de
    estados (as mesmas arestas da etapa 2).
  - Os dados são determinísticos (vêm da semente), então a IA enxerga os dados futuros: a árvore
    de busca é exatamente a árvore de estados do jogo.
  - O Q-Learning (qlearning.py) não faz busca e não enxerga os dados futuros: decide só com o estado
    atual e a tabela treinada (tabela_q.json). Aqui a tabela é só carregada e consultada, com ε = 0
    e sem atualizar: o modelo que joga é exatamente o que foi treinado e medido. Ele não tem nível.

Este arquivo usa só o motor (LogicaJogo) e o agente do Q-Learning (qlearning.py). Não conhece a
interface nem a árvore de estados.
"""
import time

from logica_jogo import LogicaJogo
import qlearning

INFINITO = float("inf")


class TipoJogador:
    """Quem controla cada jogador da partida."""
    HUMANO = "humano"
    MINIMAX = "minimax"
    ALFA_BETA = "alfabeta"
    Q_LEARNING = "qlearning"


NOMES_TIPO = {
    TipoJogador.HUMANO: "Humano",
    TipoJogador.MINIMAX: "Minimax",
    TipoJogador.ALFA_BETA: "Alfa-Beta",
    TipoJogador.Q_LEARNING: "Q-Learning",
}

# Só as IAs de busca têm nível de antecipação. O Q-Learning joga pela tabela treinada, sem busca.
TIPOS_COM_NIVEL = (TipoJogador.MINIMAX, TipoJogador.ALFA_BETA)


def nome_da_ia(tipo, nivel):
    """'Alfa-Beta nível 4' para uma IA de busca; só 'Q-Learning' para quem não tem nível."""
    if tipo in TIPOS_COM_NIVEL:
        return f"{NOMES_TIPO[tipo]} nível {nivel}"
    return NOMES_TIPO[tipo]


class Participante:
    def __init__(self, tipo=TipoJogador.HUMANO, nivel=3):
        """
        Configuração de um jogador da partida.
        :param tipo: Um dos valores de TipoJogador.
        :param nivel: Nível de antecipação (quantas jogadas a IA olha à frente). Só vale para o
                      Minimax e o Alfa-Beta: humanos e o Q-Learning não usam.
        """
        self.tipo = tipo
        self.nivel = nivel

    def e_ia(self):
        return self.tipo != TipoJogador.HUMANO

    def usa_nivel(self):
        """True para o Minimax e o Alfa-Beta, que fazem busca com antecipação limitada."""
        return self.tipo in TIPOS_COM_NIVEL

    def nome(self):
        if self.usa_nivel():
            return f"{NOMES_TIPO[self.tipo]} (nível {self.nivel})"
        return NOMES_TIPO[self.tipo]


# =============================================================================
#  HEURÍSTICA
# =============================================================================

def heuristica(motor):
    """
    Função de avaliação de um estado, do ponto de vista do J1 (MAX).
    É a diferença de pontos no placar projetado: quanto o J1 faria a mais que o J2 se a partida
    fosse auditada agora. Num estado final (todas as tropas no tabuleiro) é o resultado exato.
    """
    pontos_j1, pontos_j2 = motor.placar_projetado()
    return pontos_j1 - pontos_j2


def avaliar_estado(estado):
    """A mesma heurística, a partir do dicionário de estado (é o que cada nó da árvore guarda)."""
    return heuristica(LogicaJogo(estado=estado))


# =============================================================================
#  BUSCA
# =============================================================================

class Contadores:
    """Estatísticas de uma busca."""
    def __init__(self):
        self.nos_visitados = 0  # estados alcançados pela busca (a raiz e cada chamada recursiva)
        self.avaliacoes = 0     # quantas vezes a heurística foi calculada (folhas e estados finais)
        self.cortes = 0         # podas alfa-beta (laços interrompidos antes de ver todos os irmãos)


def _filho(motor, jogada):
    """Estado resultante da jogada, numa cópia independente (o motor recebido não muda)."""
    copia = motor.clonar()
    copia.aplicar_jogada(jogada, conferir=False)  # a jogada veio do gerar_jogadas_possiveis() do pai
    return copia


def minimax(motor, nivel, contadores):
    """
    Valor minimax do estado, olhando 'nivel' jogadas à frente.
    No nível 0, ou num estado final, o valor é a heurística.
    """
    contadores.nos_visitados += 1
    jogadas = motor.gerar_jogadas_possiveis()
    if nivel == 0 or not jogadas:
        contadores.avaliacoes += 1
        return heuristica(motor)

    if motor.id_jogador_atual == 1:  # MAX
        melhor = -INFINITO
        for jogada in jogadas:
            valor = minimax(_filho(motor, jogada), nivel - 1, contadores)
            if valor > melhor:
                melhor = valor
        return melhor

    melhor = INFINITO  # MIN
    for jogada in jogadas:
        valor = minimax(_filho(motor, jogada), nivel - 1, contadores)
        if valor < melhor:
            melhor = valor
    return melhor


def alfa_beta(motor, nivel, alfa, beta, contadores):
    """
    O mesmo valor do minimax, sem visitar os ramos que não podem mudar a decisão.
    :param alfa: Melhor valor que o MAX já tem garantido no caminho até este nó.
    :param beta: Melhor valor que o MIN já tem garantido no caminho até este nó.
    Quando alfa >= beta, o jogador de cima nunca deixaria a partida chegar a este nó, então os
    irmãos que faltam são podados.
    """
    contadores.nos_visitados += 1
    jogadas = motor.gerar_jogadas_possiveis()
    if nivel == 0 or not jogadas:
        contadores.avaliacoes += 1
        return heuristica(motor)

    if motor.id_jogador_atual == 1:  # MAX
        melhor = -INFINITO
        for jogada in jogadas:
            valor = alfa_beta(_filho(motor, jogada), nivel - 1, alfa, beta, contadores)
            if valor > melhor:
                melhor = valor
            if melhor > alfa:
                alfa = melhor
            if alfa >= beta:
                contadores.cortes += 1
                break
        return melhor

    melhor = INFINITO  # MIN
    for jogada in jogadas:
        valor = alfa_beta(_filho(motor, jogada), nivel - 1, alfa, beta, contadores)
        if valor < melhor:
            melhor = valor
        if melhor < beta:
            beta = melhor
        if alfa >= beta:
            contadores.cortes += 1
            break
    return melhor


# =============================================================================
#  DECISÃO (raiz da busca)
# =============================================================================

class Decisao:
    def __init__(self, jogador, tipo, nivel, jogada, valor, valores, contadores, tempo):
        """
        Resultado de uma busca feita no estado atual da partida.
        :param valores: [(jogada, valor, exato), ...] para cada jogada possível da raiz. Com poda,
                        'exato' é False quando o ramo foi podado e o número é só um limite: o valor
                        real é menor ou igual (raiz do J1) ou maior ou igual (raiz do J2).
        :param tempo: Segundos gastos na busca.
        """
        self.jogador = jogador
        self.tipo = tipo
        self.nivel = nivel
        self.jogada = jogada
        self.valor = valor
        self.valores = valores
        self.nos_visitados = contadores.nos_visitados
        self.avaliacoes = contadores.avaliacoes
        self.cortes = contadores.cortes
        self.tempo = tempo

    def resumo(self):
        """Uma linha para a interface e o terminal."""
        jogada = self.jogada.rotulo.replace("\n", " ")
        return (f"{jogada} · v = {formatar_valor(self.valor)} · {formatar_inteiro(self.nos_visitados)} nós · "
                f"{formatar_tempo(self.tempo)} ({NOMES_TIPO[self.tipo]} nível {self.nivel})")

    def para_dict(self):
        """Formato da decisão dentro do JSON da árvore (fica no nó onde a IA decidiu)."""
        return {
            "jogador": self.jogador,
            "algoritmo": NOMES_TIPO[self.tipo],
            "nivel": self.nivel,
            "jogada": self.jogada.chave,
            "valor": self.valor,
            "nos_visitados": self.nos_visitados,
            "avaliacoes": self.avaliacoes,
            "cortes": self.cortes,
            "tempo_s": round(self.tempo, 6),
            "valores": [{"jogada": jogada.chave, "valor": valor, "exato": exato}
                        for jogada, valor, exato in self.valores],
        }


class DecisaoQ(Decisao):
    def __init__(self, jogador, jogada, estado, valor, consultas, tempo):
        """
        Decisão do Q-Learning no estado atual da partida. Não houve busca: o agente consultou a tabela
        treinada uma vez para cada ação disponível e ficou com a de maior valor Q.
        :param estado: Estado resumido (a linha da tabela) em que o agente enxergou a jogada escolhida.
        :param valor: Valor Q da jogada escolhida.
        :param consultas: [(jogada, estado resumido, valor Q), ...] de cada ação que o agente considerou.
        :param tempo: Segundos gastos na escolha.
        """
        contadores = Contadores()
        contadores.nos_visitados = 1  # só o estado atual: o Q-Learning não olha nenhuma jogada à frente
        valores = [(opcao, q, True) for opcao, _, q in consultas]
        super().__init__(jogador, TipoJogador.Q_LEARNING, None, jogada, valor, valores, contadores, tempo)
        self.estado = estado
        self.consultas = consultas

    def resumo(self):
        """Uma linha para o terminal: a jogada, o valor Q e a linha da tabela que decidiu."""
        jogada = self.jogada.rotulo.replace("\n", " ")
        return (f"{jogada} · Q = {formatar_valor(self.valor)} · estado {self.estado} · "
                f"{formatar_tempo(self.tempo)} ({NOMES_TIPO[self.tipo]}, sem busca)")

    def para_dict(self):
        """Formato da decisão dentro do JSON da árvore: o mesmo da busca, mais o que foi lido da tabela."""
        dados = super().para_dict()
        dados["estado"] = self.estado
        dados["valores"] = [{"jogada": opcao.chave, "estado": estado, "valor": q, "exato": True}
                            for opcao, estado, q in self.consultas]
        dados["texto"] = f"{NOMES_TIPO[self.tipo]}: Q = {formatar_valor(self.valor)}"  # linha do nó no Graphviz
        return dados


def texto_da_decisao(decisao):
    """
    Uma decisão guardada na árvore (o dicionário do para_dict()) em poucas palavras:
    'Alfa-Beta nível 4: v = +5' ou 'Q-Learning: Q = +0,85'.
    """
    if decisao.get("texto"):
        return decisao["texto"]
    return f"{decisao['algoritmo']} nível {decisao['nivel']}: v = {formatar_valor(decisao['valor'])}"


def escolher_jogada(motor, tipo, nivel):
    """
    Decide a jogada do jogador da vez com o algoritmo pedido (Minimax, Alfa-Beta ou Q-Learning).
    O motor recebido não muda: cada jogada é simulada numa cópia.
    :param tipo: TipoJogador.MINIMAX, TipoJogador.ALFA_BETA ou TipoJogador.Q_LEARNING.
    :param nivel: Nível de antecipação (>= 1): quantas jogadas a busca olha à frente. O Q-Learning
                  não usa (não faz busca).
    :return: Decisao com a jogada escolhida, o valor minimax e as estatísticas da busca
             (para o Q-Learning, uma DecisaoQ com o valor Q e o que foi consultado na tabela).
    """
    if tipo == TipoJogador.Q_LEARNING:
        return escolher_jogada_q(motor)
    if nivel < 1:
        raise ValueError("O nível de antecipação deve ser pelo menos 1.")
    jogadas = motor.gerar_jogadas_possiveis()
    if not jogadas:
        raise ValueError("Não há jogadas possíveis: a partida terminou.")

    inicio = time.perf_counter()
    contadores = Contadores()
    contadores.nos_visitados += 1  # a própria raiz
    maximizando = motor.id_jogador_atual == 1
    alfa, beta = -INFINITO, INFINITO
    melhor_jogada = None
    melhor_valor = -INFINITO if maximizando else INFINITO
    valores = []

    for jogada in jogadas:
        filho = _filho(motor, jogada)
        if tipo == TipoJogador.ALFA_BETA:
            valor = alfa_beta(filho, nivel - 1, alfa, beta, contadores)
            # Fora da janela (alfa, beta) o número devolvido é só um limite do valor real
            exato = valor > alfa if maximizando else valor < beta
        else:
            valor = minimax(filho, nivel - 1, contadores)
            exato = True
        valores.append((jogada, valor, exato))

        # Empate fica com a primeira jogada: assim Minimax e Alfa-Beta escolhem a mesma jogada
        if (maximizando and valor > melhor_valor) or (not maximizando and valor < melhor_valor):
            melhor_jogada, melhor_valor = jogada, valor
        if maximizando and melhor_valor > alfa:
            alfa = melhor_valor
        if not maximizando and melhor_valor < beta:
            beta = melhor_valor

    tempo = time.perf_counter() - inicio
    return Decisao(motor.id_jogador_atual, tipo, nivel, melhor_jogada, melhor_valor, valores, contadores, tempo)


# =============================================================================
#  Q-LEARNING (etapa 4): joga pela tabela treinada, sem busca
# =============================================================================

def carregar_q_learning(arquivo=qlearning.ARQUIVO_TABELA):
    """
    Carrega a tabela treinada do Q-Learning para a memória. A interface e o simulador chamam uma vez,
    ao iniciar; depois disso, cada jogada do Q-Learning só consulta a tabela (o arquivo não é lido
    de novo e nada é treinado).
    :return: (True, descrição da tabela carregada) ou (False, o motivo de o Q-Learning não poder jogar).
    """
    try:
        tabela = qlearning.tabela_treinada(arquivo)
        treino = qlearning.informacoes_da_tabela(arquivo).get("treino") or {}
    except (OSError, ValueError) as erro:
        return False, str(erro)
    descricao = f"{arquivo} carregada ({formatar_inteiro(len(tabela))} estados"
    if treino.get("partidas"):
        descricao += f", {formatar_inteiro(treino['partidas'])} partidas de treino"
    return True, descricao + ")"


def escolher_jogada_q(motor, tabela=None):
    """
    Decide a jogada do jogador da vez com a tabela Q treinada. Não há busca: o agente consulta a
    tabela uma vez para cada ação disponível (alocar em cada castelo, rerrolar ou passar) e fica
    com a de maior valor Q. Joga com ε = 0 (nada é sorteado) e não atualiza a tabela.
    :param tabela: Tabela Q a usar (sem informar, a tabela treinada de tabela_q.json).
    :return: DecisaoQ com a jogada escolhida, o valor Q e o que foi consultado na tabela.
    """
    if not motor.gerar_jogadas_possiveis():
        raise ValueError("Não há jogadas possíveis: a partida terminou.")
    if tabela is None:
        tabela = qlearning.tabela_treinada()

    inicio = time.perf_counter()
    jogada, estado, valor = qlearning.escolher_acao(tabela, motor, 0)  # ε = 0: sempre a ação de maior Q
    tempo = time.perf_counter() - inicio

    consultas = qlearning.valores_das_acoes(tabela, motor)  # o que o agente leu da tabela, para mostrar e guardar
    return DecisaoQ(motor.id_jogador_atual, jogada, estado, valor, consultas, tempo)


# =============================================================================
#  TEMPO MÉDIO DE EXECUÇÃO (por algoritmo e nível)
# =============================================================================

class TemposMedios:
    """Soma o tempo de busca de cada decisão, separado por algoritmo e nível, enquanto o programa está aberto."""
    def __init__(self):
        self.dados = {}  # (tipo, nivel) -> (jogadas, tempo total em segundos); o nível é None para o Q-Learning

    @staticmethod
    def _chave(tipo, nivel):
        """O Q-Learning não tem nível: todas as jogadas dele ficam na mesma linha."""
        return tipo, (nivel if tipo in TIPOS_COM_NIVEL else None)

    def registrar(self, decisao):
        chave = self._chave(decisao.tipo, decisao.nivel)
        jogadas, total = self.dados.get(chave, (0, 0.0))
        self.dados[chave] = (jogadas + 1, total + decisao.tempo)

    def media(self, tipo, nivel):
        """(tempo médio em segundos, número de jogadas), ou None se esse algoritmo e nível ainda não jogaram."""
        chave = self._chave(tipo, nivel)
        if chave not in self.dados:
            return None
        jogadas, total = self.dados[chave]
        return total / jogadas, jogadas

    def texto(self, participante):
        """Linha para a tela: 'Alfa-Beta nível 4 · tempo médio 12,3 ms (23 jogadas)'."""
        nome = nome_da_ia(participante.tipo, participante.nivel)
        media = self.media(participante.tipo, participante.nivel)
        if media is None:
            return f"{nome} · tempo médio: ainda sem jogadas"
        tempo, jogadas = media
        return f"{nome} · tempo médio {formatar_tempo(tempo)} ({jogadas} {'jogada' if jogadas == 1 else 'jogadas'})"

    def tabela(self):
        """A tabela algoritmo | nível | jogadas | tempo médio, em linhas de texto."""
        linhas = [f"{'Algoritmo':<10s} | {'Nível':>5s} | {'Jogadas':>7s} | Tempo médio"]
        for (tipo, nivel) in sorted(self.dados, key=lambda chave: (NOMES_TIPO[chave[0]], chave[1] or 0)):
            tempo, jogadas = self.media(tipo, nivel)
            texto_nivel = "-" if nivel is None else str(nivel)
            linhas.append(f"{NOMES_TIPO[tipo]:<10s} | {texto_nivel:>5s} | {jogadas:>7d} | {formatar_tempo(tempo)}")
        return linhas


# =============================================================================
#  FORMATAÇÃO
# =============================================================================

def formatar_tempo(segundos):
    """Tempo legível: '850 µs', '12,3 ms' ou '4,56 s'."""
    if segundos < 0.001:
        return f"{segundos * 1e6:.0f} µs"
    if segundos < 1:
        return f"{segundos * 1000:.1f} ms".replace(".", ",")
    return f"{segundos:.2f} s".replace(".", ",")


def formatar_inteiro(numero):
    """Número com separador de milhar: 12345 -> '12.345'."""
    return f"{numero:,}".replace(",", ".")


def formatar_valor(valor):
    """
    Valor com sinal ('?' se não existir). A heurística e o valor minimax são inteiros: '+5', '-3' e '0'.
    O valor Q é fracionário e sai com duas casas: '+0,85'.
    """
    if valor is None:
        return "?"
    if isinstance(valor, float):
        return f"{valor:+.2f}".replace(".", ",")
    if valor == 0:
        return "0"
    return f"{valor:+}"
