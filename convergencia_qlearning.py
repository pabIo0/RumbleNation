"""
Convergência do treino do Q-learning do Rumble Nation (etapa 4).

Mostra a partir de que ponto do treino a tabela Q para de mudar. O treino é determinístico (o sorteio tem
semente fixa), então este arquivo refaz em memória o treino que gerou a tabela_q.json, sem as avaliações,
e tira uma foto da tabela a cada BLOCO partidas. No fim, confere que a tabela refeita é igual à do
arquivo: assim os números valem para a tabela que a apresentação carrega. Nenhum arquivo do treino muda.

O que é medido em cada foto:
  - Decisões que mudaram: a tabela final joga congelada contra os adversários da avaliação (as mesmas
    sementes, como J1 e como J2), e cada decisão com mais de uma opção vira uma posição fixa. Em cada
    foto, a conta é em quantas dessas posições a jogada escolhida mudou desde a foto anterior.
  - Variação dos valores Q: quanto os valores mudaram desde a foto anterior, em média, nos pares
    (estado, ação) que as duas fotos têm.
  - Estados na tabela: quantas situações o agente já tinha encontrado.

A taxa de aprendizado e o ε param no mínimo, então a tabela nunca congela de todo durante o treino: as
decisões continuam trocando um pouco. Por isso o arquivo também mede o tamanho dessas trocas no último
bloco: a diferença de Q entre a escolha nova e a antiga, comparada com a distância típica entre a melhor
e a segunda opção.

Rodar:  python convergencia_qlearning.py     leva de 5 a 10 minutos (refaz as partidas do treino, sem avaliar)

Lê:     tabela_q.json           a tabela treinada (o plano e o sorteio do treino estão gravados nela)
        treino_qlearning.csv    o desempenho medido no treino, para o último painel do gráfico
Grava:  convergencia_qlearning.csv   planilha para o Excel (separador ';' e vírgula decimal), uma linha por foto
        convergencia_qlearning.png   gráfico da convergência (precisa do matplotlib)
"""
import csv
import json
import math
import random
import statistics
import sys
import time

from logica_jogo import LogicaJogo
import qlearning
import treino_qlearning as treino
from treino_qlearning import (milhar, virgula, formatar_duracao, nome_do_adversario, normalizar_chave,
                              COR_DO_ADVERSARIO, CORES_EXTRAS, COR_FUNDO, COR_TEXTO, COR_TEXTO_SECUNDARIO,
                              COR_GRADE, COR_EIXO)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")  # Evita erro com 'ε' em consoles antigos

# ==========================================
# PARÂMETROS
# ==========================================

FOTO_A_CADA = treino.BLOCO       # partidas de treino entre duas fotos da tabela
ULTIMAS_FOTOS = 10               # o patamar final é a média destas últimas fotos
FOTOS_POR_MEDIA = 3              # fotos seguidas em cada média (uma foto sozinha oscila)
TOLERANCIA_PONTOS = 1.5          # pontos percentuais em volta do patamar final das decisões que mudam
MOSTRAR_A_CADA = 5000            # partidas entre duas linhas de andamento na tela

ARQUIVO_TABELA = qlearning.ARQUIVO_TABELA
ARQUIVO_TREINO = treino.ARQUIVO_CSV
ARQUIVO_CSV = "convergencia_qlearning.csv"
ARQUIVO_GRAFICO = "convergencia_qlearning.png"
COR_DA_TABELA = CORES_EXTRAS[3]  # as curvas da tabela não são de nenhum adversário: cor fora das deles


# ==========================================
# O TREINO QUE GEROU A TABELA
# ==========================================

def plano_da_tabela(informacoes):
    """
    O plano e o sorteio gravados junto com a tabela, no formato do treino_qlearning: ([(chave, partidas)], semente).
    Os nomes gravados são os de mostrar ('Alfa-Beta 1'); a mistura volta a ser 'mistura'.
    Sem o plano gravado, vale o PLANO_DE_TREINO.
    """
    dados = informacoes.get("treino") or {}
    plano = []
    for nome, partidas in dados.get("plano") or []:
        chave = "mistura" if nome == nome_do_adversario("mistura") else normalizar_chave(nome)
        plano.append((chave, int(partidas)))
    return plano or list(treino.PLANO_DE_TREINO), dados.get("semente_do_sorteio", treino.SEMENTE_DO_SORTEIO)


def refazer_treino(plano, semente_do_sorteio):
    """
    Refaz o treino em memória e tira uma foto da tabela antes de começar e a cada FOTO_A_CADA partidas.
    A foto entra no lugar da avaliação do treino_qlearning, que é chamada nesses mesmos pontos; a
    avaliação não mexe no sorteio do treino, então tirá-la não muda nenhuma partida.
    :return: (tabela final, fotos [(partidas, tabela)], blocos do treino)
    """
    total = sum(partidas for _, partidas in plano)
    fotos = []
    inicio = time.perf_counter()

    def fotografar(tabela, partidas_jogadas):
        fotos.append((partidas_jogadas, {estado: dict(acoes) for estado, acoes in tabela.items()}))
        if partidas_jogadas and partidas_jogadas % MOSTRAR_A_CADA == 0:
            print(f"  {milhar(partidas_jogadas):>6} de {milhar(total)} partidas "
                  f"({formatar_duracao(time.perf_counter() - inicio)})", flush=True)
        return {}  # nenhuma avaliação

    avaliar_a_cada = treino.AVALIAR_A_CADA
    treino.AVALIAR_A_CADA = FOTO_A_CADA
    try:
        tabela, blocos = treino.treinar(plano, mostrar=False, avaliacao=fotografar,
                                        semente_do_sorteio=semente_do_sorteio)
    finally:
        treino.AVALIAR_A_CADA = avaliar_a_cada
    return tabela, fotos, blocos


def estados_possiveis():
    """Quantas chaves de estado existem na versão do estado em uso (as de alocar e as de rerrolar/passar)."""
    q = qlearning
    if q.VERSAO_ESTADO == 1:
        return len(q.FASES) * len(q.SITUACOES) * len(q.VALORES) * len(q.TROPAS) * len(q.VIZINHOS) + len(q.FASES)
    return (len(q.FASES) * len(q.SITUACOES_NA_AUDITORIA) * len(q.VALORES) * len(q.TROPAS) * len(q.VIZINHOS)
            * len(q.CORRIDAS) + len(q.FASES) * len(q.PLACARES))


def partida_do_minimo(inicial, minimo, decaimento):
    """Depois de quantas partidas um parâmetro que cai a cada partida (ε ou taxa de aprendizado) chega ao mínimo."""
    return math.ceil(math.log(minimo / inicial) / math.log(decaimento))


# ==========================================
# POSIÇÕES FIXAS E DECISÕES
# ==========================================

def posicoes_fixas(tabela):
    """
    As decisões da tabela final, congelada, nas partidas da avaliação do treino: cada adversário de
    ADVERSARIOS_DE_AVALIACAO, cada semente de SEMENTES_DE_AVALIACAO, como J1 e como J2.
    Fica cada decisão com mais de uma opção, guardada como a lista de opções (estado, ação). O estado
    de uma opção não depende da tabela, então a mesma lista serve para todas as fotos.
    """
    posicoes = []
    for chave in treino.ADVERSARIOS_DE_AVALIACAO:
        for semente in treino.SEMENTES_DE_AVALIACAO:
            for lado in (1, 2):
                adversario = treino.criar_adversario(chave, random.Random(f"avaliacao:{semente}:{lado}"))
                motor = LogicaJogo(treino.TROPAS, seed=semente)
                while motor.gerar_jogadas_possiveis():
                    if motor.id_jogador_atual != lado:
                        motor.aplicar_jogada(adversario(motor), conferir=False)
                        continue
                    valores = qlearning.valores_das_acoes(tabela, motor)
                    if len(valores) > 1:
                        posicoes.append([(estado, jogada.tipo) for jogada, estado, _ in valores])
                    jogada = max(valores, key=lambda item: item[2])[0]  # como o escolher_acao com ε = 0
                    motor.aplicar_jogada(jogada, conferir=False)
    return posicoes


def valores_na_foto(foto, opcoes):
    """O valor Q de cada opção numa foto da tabela (um par que a foto ainda não tem vale 0, como no obter_q)."""
    return [foto.get(estado, {}).get(acao, 0.0) for estado, acao in opcoes]


def escolhas(foto, posicoes):
    """A opção que a foto escolhe em cada posição: a de maior Q; no empate, a primeira (como o escolher_acao)."""
    resultado = []
    for opcoes in posicoes:
        valores = valores_na_foto(foto, opcoes)
        resultado.append(valores.index(max(valores)))
    return resultado


# ==========================================
# MEDIDAS
# ==========================================

def medir(fotos, blocos, posicoes):
    """Uma linha por foto: ε, taxa de aprendizado, estados, decisões que mudaram e variação dos valores Q."""
    parametros = {bloco.partidas_jogadas: (bloco.epsilon, bloco.taxa) for bloco in blocos}
    final = escolhas(fotos[-1][1], posicoes)
    linhas = []
    anterior = None  # (escolhas, foto) da foto anterior
    for partidas, foto in fotos:
        atuais = escolhas(foto, posicoes)
        epsilon, taxa = parametros[partidas]
        linha = {"partidas": partidas, "epsilon": epsilon, "taxa": taxa, "estados": len(foto),
                 "pares": sum(len(acoes) for acoes in foto.values()),
                 "iguais_a_final": 100.0 * sum(a == b for a, b in zip(atuais, final)) / len(posicoes)}
        if anterior is not None:
            escolhas_antes, foto_antes = anterior
            linha["mudaram"] = 100.0 * sum(a != b for a, b in zip(atuais, escolhas_antes)) / len(posicoes)
            variacoes = [abs(valor - foto_antes[estado][acao]) for estado, acoes in foto.items()
                         for acao, valor in acoes.items() if acao in foto_antes.get(estado, {})]
            if variacoes:  # a primeira foto é a tabela vazia: não há o que comparar
                linha["variacao_media"] = sum(variacoes) / len(variacoes)
                linha["maior_variacao"] = max(variacoes)
        linhas.append(linha)
        anterior = (atuais, foto)
    return linhas


def estavel_desde(linhas, campo, tolerancia):
    """
    A partir de que foto o campo ficou no patamar final, com a regra do ponto_de_estabilizacao do treino:
      - o patamar final é a média das ULTIMAS_FOTOS;
      - cada ponto é a média de FOTOS_POR_MEDIA fotos seguidas;
      - vale a primeira foto a partir da qual TODAS essas médias ficam a no máximo `tolerancia` do patamar.
    :return: (partidas, patamar final), ou None se houver fotos de menos para dizer.
    """
    pontos = [(linha["partidas"], linha[campo]) for linha in linhas if campo in linha]
    if len(pontos) < ULTIMAS_FOTOS + FOTOS_POR_MEDIA:
        return None
    patamar = sum(valor for _, valor in pontos[-ULTIMAS_FOTOS:]) / ULTIMAS_FOTOS
    desde = None
    for i in range(len(pontos) - FOTOS_POR_MEDIA + 1):
        media = sum(valor for _, valor in pontos[i:i + FOTOS_POR_MEDIA]) / FOTOS_POR_MEDIA
        if abs(media - patamar) <= tolerancia:
            if desde is None:
                desde = pontos[i][0]
        else:
            desde = None
    return desde, patamar


def tamanho_das_trocas(fotos, posicoes):
    """
    As decisões que ainda trocam no último bloco são entre opções quase empatadas? As duas medidas são
    na tabela final.
    :return: (decisões que trocaram, diferença mediana de Q entre a escolha nova e a antiga,
              distância mediana entre a melhor e a segunda opção, em todas as posições)
    """
    final = fotos[-1][1]
    novas, antigas = escolhas(final, posicoes), escolhas(fotos[-2][1], posicoes)
    diferencas, distancias = [], []
    for opcoes, nova, antiga in zip(posicoes, novas, antigas):
        valores = valores_na_foto(final, opcoes)
        ordenados = sorted(valores, reverse=True)
        distancias.append(ordenados[0] - ordenados[1])
        if nova != antiga:
            diferencas.append(valores[nova] - valores[antiga])
    return len(diferencas), (statistics.median(diferencas) if diferencas else 0.0), statistics.median(distancias)


def trocas_de_adversario(blocos):
    """Onde o adversário de treino muda: [(partidas, chave do adversário seguinte)]."""
    jogados = [bloco for bloco in blocos if bloco.partidas() > 0]
    return [(jogados[i - 1].partidas_jogadas, jogados[i].adversario)
            for i in range(1, len(jogados)) if jogados[i].adversario != jogados[i - 1].adversario]


# ==========================================
# PLANILHA E GRÁFICO
# ==========================================

def gravar_csv(linhas, arquivo=ARQUIVO_CSV):
    """Planilha no padrão do Excel em português, como a do treino: separador ';', vírgula decimal, UTF-8 com BOM."""
    cabecalho = ["Partidas jogadas", "Epsilon", "Taxa de aprendizado", "Estados na tabela", "Pares estado-ação",
                 "Decisões que mudaram desde a foto anterior (%)", "Variação média de Q desde a foto anterior",
                 "Maior variação de Q desde a foto anterior", "Decisões iguais às da tabela final (%)"]
    with open(arquivo, "w", newline="", encoding="utf-8-sig") as saida:
        escritor = csv.writer(saida, delimiter=";")
        escritor.writerow(cabecalho)
        for linha in linhas:
            escritor.writerow([linha["partidas"], virgula(linha["epsilon"], 4), virgula(linha["taxa"], 4),
                               linha["estados"], linha["pares"],
                               virgula(linha["mudaram"], 2) if "mudaram" in linha else "",
                               virgula(linha["variacao_media"], 4) if "variacao_media" in linha else "",
                               virgula(linha["maior_variacao"], 4) if "maior_variacao" in linha else "",
                               virgula(linha["iguais_a_final"], 2)])


def ler_desempenho(arquivo=ARQUIVO_TREINO):
    """As vitórias da avaliação gravadas pelo treino: {adversário: [(partidas, %)]}. Sem o arquivo, {}."""
    try:
        with open(arquivo, "r", newline="", encoding="utf-8-sig") as entrada:
            linhas = list(csv.reader(entrada, delimiter=";"))
    except FileNotFoundError:
        return {}
    if not linhas:
        return {}
    cabecalho, desempenho = linhas[0], {}
    for chave in treino.ADVERSARIOS_DE_AVALIACAO:
        coluna = f"Avaliação x {nome_do_adversario(chave)} (%)"
        if coluna in cabecalho:
            i = cabecalho.index(coluna)
            pontos = [(int(linha[0]), float(linha[i].replace(",", "."))) for linha in linhas[1:]
                      if len(linha) > i and linha[i]]
            if pontos:
                desempenho[chave] = pontos
    return desempenho


def gravar_grafico(linhas, desempenho, trocas, estabilidade, posicoes, arquivo=ARQUIVO_GRAFICO):
    """
    Gráfico da convergência, com o mesmo eixo de partidas em todos os painéis:
      1. decisões que mudaram desde a foto anterior;
      2. variação média dos valores Q desde a foto anterior;
      3. vitórias da tabela congelada na avaliação do treino (se a planilha do treino estiver na pasta).
    :return: False se o matplotlib não estiver instalado (a planilha tem os mesmos números).
    """
    try:
        import matplotlib
        matplotlib.use("Agg")  # grava o arquivo sem abrir janela
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter, MaxNLocator
    except ImportError:
        return False

    paineis = 3 if desempenho else 2
    figura, eixos = plt.subplots(paineis, 1, sharex=True, figsize=(9.5, 3.4 * paineis), dpi=150,
                                 gridspec_kw={"hspace": 0.42})
    mudanca, variacao = eixos[0], eixos[1]
    total = linhas[-1]["partidas"]
    figura.patch.set_facecolor(COR_FUNDO)
    for painel in eixos:
        painel.set_facecolor(COR_FUNDO)
        painel.grid(axis="y", color=COR_GRADE, linewidth=0.8)
        painel.set_axisbelow(True)
        for lado in ("top", "right", "left"):
            painel.spines[lado].set_visible(False)
        painel.spines["bottom"].set_color(COR_EIXO)
        painel.tick_params(colors=COR_TEXTO_SECUNDARIO, length=0, labelsize=9)
        for troca_em, _ in trocas:
            painel.axvline(troca_em, color=COR_EIXO, linewidth=0.8, zorder=1)
    eixos[-1].tick_params(axis="x", length=3, color=COR_EIXO)
    eixos[-1].xaxis.set_major_formatter(FuncFormatter(lambda valor, _: milhar(int(valor))))
    eixos[-1].set_xlabel("Partidas de treino jogadas", color=COR_TEXTO_SECUNDARIO, fontsize=10)
    eixos[-1].set_xlim(-0.015 * total, 1.09 * total)  # folga para o primeiro ponto e para os valores do fim

    def titulo(painel, texto):
        painel.set_title(texto, loc="left", fontsize=10.5, color=COR_TEXTO, pad=8)

    def valor_no_fim(painel, x, y, texto):
        painel.annotate(texto, (x, y), xytext=(6, 0), textcoords="offset points", va="center", fontsize=9,
                        color=COR_TEXTO)

    def aviso(painel, x, y, texto):
        painel.annotate(texto, (x, y), xytext=(0, 30), textcoords="offset points", ha="left", va="bottom",
                        fontsize=8.5, color=COR_TEXTO_SECUNDARIO,
                        bbox=dict(boxstyle="square,pad=0.15", facecolor=COR_FUNDO, edgecolor="none"),
                        arrowprops=dict(arrowstyle="-", color=COR_TEXTO_SECUNDARIO, linewidth=0.8, shrinkA=0,
                                        shrinkB=3, relpos=(0, 0)))

    def linha(painel, xs, ys):
        painel.plot(xs, ys, color=COR_DA_TABELA, linewidth=2, solid_capstyle="round", solid_joinstyle="round")

    # Painel 1: decisões que mudaram
    pontos = [(item["partidas"], item["mudaram"]) for item in linhas if "mudaram" in item]
    xs, ys = [x for x, _ in pontos], [y for _, y in pontos]
    linha(mudanca, xs, ys)
    passo = 10 if max(ys) > 40 else 5
    topo = passo * (int(max(ys) // passo) + 1)
    mudanca.set_ylim(0, topo)
    mudanca.set_yticks(range(0, topo + 1, passo))
    mudanca.yaxis.set_major_formatter(FuncFormatter(lambda valor, _: f"{valor:.0f}%"))
    valor_no_fim(mudanca, xs[-1], ys[-1], f"{virgula(ys[-1])}%")
    if estabilidade and estabilidade[0] is not None:
        desde, patamar = estabilidade
        aviso(mudanca, desde, dict(pontos)[desde], f"daqui em diante, cerca de {virgula(patamar)}% a cada {milhar(FOTO_A_CADA)} partidas")
    for troca_em, chave in trocas:
        mudanca.annotate(f"daqui em diante, treino contra o {nome_do_adversario(chave)}", (troca_em, topo),
                         xytext=(5, -3), textcoords="offset points", va="top", fontsize=8.5,
                         color=COR_TEXTO_SECUNDARIO)
    titulo(mudanca, f"Decisões que mudaram desde a foto anterior da tabela (uma foto a cada {milhar(FOTO_A_CADA)} partidas)")

    # Painel 2: variação dos valores Q
    pontos = [(item["partidas"], item["variacao_media"]) for item in linhas if "variacao_media" in item]
    xs, ys = [x for x, _ in pontos], [y for _, y in pontos]
    linha(variacao, xs, ys)
    variacao.set_ylim(0, max(ys) * 1.08)
    variacao.yaxis.set_major_locator(MaxNLocator(5))
    variacao.yaxis.set_major_formatter(FuncFormatter(lambda valor, _: virgula(valor, 2)))
    valor_no_fim(variacao, xs[-1], ys[-1], virgula(ys[-1], 3))
    piso = partida_do_minimo(qlearning.TAXA_APRENDIZADO, qlearning.TAXA_APRENDIZADO_MIN,
                             qlearning.TAXA_APRENDIZADO_DECAY)
    if xs[0] <= piso <= xs[-1]:
        x_piso = min(xs, key=lambda x: abs(x - piso))
        aviso(variacao, x_piso, dict(pontos)[x_piso],
              f"taxa de aprendizado chega ao mínimo ({virgula(qlearning.TAXA_APRENDIZADO_MIN, 2)})")
    titulo(variacao, "Variação média dos valores Q desde a foto anterior (média sobre os pares estado-ação)")

    # Painel 3: desempenho da tabela congelada (o mesmo do gráfico do treino)
    if desempenho:
        painel = eixos[2]
        cores = dict(COR_DO_ADVERSARIO)
        extras = iter(c for c in CORES_EXTRAS if c != COR_DA_TABELA)
        for chave, pontos in desempenho.items():
            cor = cores.get(chave) or next(extras, COR_TEXTO_SECUNDARIO)
            painel.plot([x for x, _ in pontos], [y for _, y in pontos], color=cor, linewidth=2, marker="o",
                        markersize=4.5, markeredgecolor=COR_FUNDO, markeredgewidth=1.1, solid_capstyle="round",
                        solid_joinstyle="round", label=f"contra o {nome_do_adversario(chave)}")
            valor_no_fim(painel, pontos[-1][0], pontos[-1][1], f"{virgula(pontos[-1][1])}%")
        painel.set_ylim(0, 100)
        painel.set_yticks(range(0, 101, 20))
        painel.yaxis.set_major_formatter(FuncFormatter(lambda valor, _: f"{valor:.0f}%"))
        partidas_na_avaliacao = 2 * len(treino.SEMENTES_DE_AVALIACAO)
        titulo(painel, f"Vitórias da tabela congelada (ε = 0) em {milhar(partidas_na_avaliacao)} partidas de avaliação")
        legenda = painel.legend(loc="lower right", frameon=False, fontsize=9, ncol=len(desempenho), handlelength=1.6,
                                columnspacing=1.6, bbox_to_anchor=(0.92, 0.0))
        for texto in legenda.get_texts():
            texto.set_color(COR_TEXTO_SECUNDARIO)

    nomes = [nome_do_adversario(chave) for chave in treino.ADVERSARIOS_DE_AVALIACAO]
    contra = ", ".join(nomes[:-1]) + " e " + nomes[-1] if len(nomes) > 1 else nomes[0]
    sementes = treino.SEMENTES_DE_AVALIACAO
    figura.suptitle("Q-learning no Rumble Nation: convergência do treino", x=0.065, y=0.982, ha="left",
                    fontsize=13, color=COR_TEXTO, fontweight="bold")
    figura.text(0.065, 0.949, f"Posições fixas: {milhar(len(posicoes))} decisões da tabela final contra {contra} "
                f"(sementes {sementes[0]} a {sementes[-1]}, como J1 e como J2)", ha="left", va="top", fontsize=9,
                color=COR_TEXTO_SECUNDARIO)
    figura.subplots_adjust(left=0.075, right=0.975, top=0.895 if paineis == 3 else 0.86, bottom=0.06 if paineis == 3 else 0.08)
    figura.savefig(arquivo, facecolor=COR_FUNDO)
    plt.close(figura)
    return True


# ==========================================
# EXECUÇÃO
# ==========================================

def main():
    print("=" * 72)
    print("  CONVERGÊNCIA DO TREINO DO Q-LEARNING")
    print("=" * 72)
    try:
        tabela_do_arquivo = qlearning.carregar_tabela(ARQUIVO_TABELA)  # também acerta a versão do estado
        informacoes = qlearning.informacoes_da_tabela(ARQUIVO_TABELA)
    except (FileNotFoundError, ValueError) as erro:
        print(f"[ERRO] {erro}")
        return 1
    plano, semente_do_sorteio = plano_da_tabela(informacoes)
    print(f"Tabela: {ARQUIVO_TABELA}, {milhar(len(tabela_do_arquivo))} estados (estado versão {qlearning.VERSAO_ESTADO}).")
    print(f"Treino refeito: {treino.texto_do_plano(plano)}; sorteio {semente_do_sorteio}; sem as avaliações.")
    print(f"Uma foto da tabela a cada {milhar(FOTO_A_CADA)} partidas. Leva de 5 a 10 minutos.")
    print()

    inicio = time.perf_counter()
    tabela, fotos, blocos = refazer_treino(plano, semente_do_sorteio)
    print(f"Treino refeito em {formatar_duracao(time.perf_counter() - inicio)}.")
    if json.loads(json.dumps(tabela)) == tabela_do_arquivo:
        print(f"A tabela refeita é igual à {ARQUIVO_TABELA}: os números abaixo valem para ela.")
    else:
        print(f"[AVISO] A tabela refeita é diferente da {ARQUIVO_TABELA} (ela veio de outro treino ou de outra versão"
              " do código). Os números abaixo valem para o treino refeito, não para o arquivo.")

    print("Montando as posições fixas e comparando as fotos...", flush=True)
    posicoes = posicoes_fixas(tabela)
    linhas = medir(fotos, blocos, posicoes)
    trocas, diferenca, distancia = tamanho_das_trocas(fotos, posicoes)
    estabilidade = estavel_desde(linhas, "mudaram", TOLERANCIA_PONTOS)
    piso = partida_do_minimo(qlearning.TAXA_APRENDIZADO, qlearning.TAXA_APRENDIZADO_MIN, qlearning.TAXA_APRENDIZADO_DECAY)

    gravar_csv(linhas)
    grafico = gravar_grafico(linhas, ler_desempenho(), trocas_de_adversario(blocos), estabilidade, posicoes)

    primeira = next(linha for linha in linhas if "mudaram" in linha)
    primeira_variacao = next(linha for linha in linhas if "variacao_media" in linha)
    ultima = linhas[-1]
    try:
        possiveis = f" (de {milhar(estados_possiveis())} possíveis)"
    except AttributeError:  # o qlearning.py mudou os nomes das características
        possiveis = ""
    print()
    print("RESULTADO")
    print(f"  Posições fixas: {milhar(len(posicoes))} decisões com mais de uma opção.")
    print(f"  Estados na tabela: {milhar(primeira['estados'])} depois de {milhar(primeira['partidas'])} partidas, "
          f"{milhar(ultima['estados'])} no fim{possiveis}.")
    print(f"  Decisões que mudaram a cada {milhar(FOTO_A_CADA)} partidas: {virgula(primeira['mudaram'])}% nas primeiras "
          f"{milhar(FOTO_A_CADA)}, {virgula(ultima['mudaram'])}% nas últimas.")
    if estabilidade and estabilidade[0] is not None:
        desde, patamar = estabilidade
        print(f"  A tabela converge por volta de {milhar(desde)} partidas: daí em diante, as decisões que mudam ficam")
        print(f"  em torno de {virgula(patamar)}% a cada {milhar(FOTO_A_CADA)} partidas "
              f"(no máximo {virgula(TOLERANCIA_PONTOS)} ponto de diferença, na média de {FOTOS_POR_MEDIA} fotos seguidas).")
    else:
        print("  As decisões que mudam não chegaram a um patamar estável neste treino.")
    print(f"  A taxa de aprendizado chega ao mínimo ({virgula(qlearning.TAXA_APRENDIZADO_MIN, 2)}) depois de {milhar(piso)} partidas.")
    print(f"  Variação média de Q: {virgula(primeira_variacao['variacao_media'], 3)} na primeira comparação, "
          f"{virgula(ultima['variacao_media'], 3)} na última.")
    print(f"  No último bloco, {milhar(trocas)} decisões trocaram, com diferença mediana de Q de {virgula(diferenca, 3)}")
    print("  entre a escolha nova e a antiga. Em todas as posições, a distância mediana entre a melhor e a")
    conclusao = ": as trocas do fim são entre opções quase empatadas" if trocas and 4 * diferenca <= distancia else ""
    print(f"  segunda opção é {virgula(distancia, 3)}{conclusao}.")
    print()
    print("Arquivos gravados:")
    print(f"    {ARQUIVO_CSV}")
    if grafico:
        print(f"    {ARQUIVO_GRAFICO}")
    else:
        print("[AVISO] Gráfico não gravado: o matplotlib não está instalado. Instale com  pip install matplotlib")
    return 0


if __name__ == "__main__":
    sys.exit(main())
