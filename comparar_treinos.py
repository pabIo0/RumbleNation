"""
Comparações de treinos do Q-learning (etapa 4). São duas, e as duas têm o mesmo jeito de medir:
  - planos (o padrão): contra quem vale mais a pena treinar? Só muda o adversário de treino.
  - estados (--estados): as versões do estado resumido (1 a 4; ver qlearning.py), com o plano de
    20.000 partidas e com o dobro de partidas; e, com a versão 2, a segunda fase do treino contra
    Alfa-Beta mais fortes que o 1 (variantes 5 a 7). A variante 8 é a versão 4 (fase em 5 faixas).

Cada variante treina uma tabela do zero, com o mesmo treino do treino_qlearning.py (mesmos
parâmetros). Depois, cada tabela joga congelada (ε = 0, sem aprender) contra o Aleatório e o
Alfa-Beta, em sementes que nem o treino nem a avaliação do treino_qlearning.py usam. Assim, a escolha
não é feita nas mesmas sementes que vão para o relatório.

Para o resultado não depender de sorte:
  - cada tabela é medida nas 3 últimas avaliações do treino (a cada 1.000 partidas) e vale a média,
    porque uma avaliação sozinha oscila alguns pontos;
  - cada variante é treinada com dois sorteios diferentes (SORTEIOS) e vale a média dos dois. A
    diferença entre os dois sorteios mostra o tamanho da sorte: diferenças entre variantes menores
    que ela são empate.
  - na comparação de estados, a tabela final também joga contra o Alfa-Beta 4 e 6 (em menos
    partidas, porque eles são mais lentos).
Os treinos rodam em paralelo, um por núcleo do processador.

Conferência em sementes novas (--confirmar): as tabelas finais de duas variantes (as 3 e 4, se não
disser outras) jogam de novo contra o Alfa-Beta 6, em sementes que a comparação não usou, e contra o
Alfa-Beta 7. As 4 tabelas jogam as mesmas partidas, então a diferença entre as duas variantes é medida
partida a partida, com a margem de erro (intervalo de 95%).

Rodar, na pasta do projeto:
    python comparar_treinos.py                    os 4 planos (8 treinos: 4 planos x 2 sorteios)
    python comparar_treinos.py 2 4                só os planos 2 e 4
    python comparar_treinos.py --estados          as 8 variantes do estado (16 treinos)
    python comparar_treinos.py --estados 8        só a variante 8 (as outras entram no quadro como já
                                                  estavam gravadas)
    python comparar_treinos.py --confirmar        a conferência em sementes novas das variantes 3 e 4
    python comparar_treinos.py --confirmar 3 8    a mesma conferência, com as variantes 3 e 8
    python comparar_treinos.py --estados --teste  versão curta, só para conferir que tudo funciona
                                                  (leva 1 ou 2 minutos; os números não valem para decidir;
                                                  grava na pasta comparacao_estados_teste/)

Grava (a tabela_q.json do projeto não muda), na pasta comparacao_treinos/ ou comparacao_estados/:
    comparacao_resumo.csv                o quadro final: uma variante por linha
    comparacao_detalhada.csv             cada medida: variante, sorteio, momento do treino e adversário
    tabela_q_<variante>_<sorteio>.json   a tabela de cada treino
    confirmacao_resumo.csv               (--confirmar) variante 3 x 4: vitórias, saldo, diferença e margem
    confirmacao_detalhada.csv            (--confirmar) o resultado de cada uma das 4 tabelas
    confirmacao_<A>_<B>_resumo.csv       (--confirmar A B) o mesmo, para outra dupla de variantes
Quando só algumas variantes são treinadas, as outras são lidas da comparacao_detalhada.csv já gravada
(se o que está gravado bate com a definição delas), e o quadro continua com todas.

Para adotar o que ganhar: troque o PLANO_DE_TREINO no treino_qlearning.py (e o VERSAO_ESTADO no
qlearning.py, se for o estado novo) e rode o treino oficial (python treino_qlearning.py), que grava
a tabela, a planilha e o gráfico do relatório.
"""
import csv
import math
import multiprocessing
import os
import random
import signal
import sys
import time
from collections import defaultdict, namedtuple

import qlearning
import treino_qlearning as treino
from treino_qlearning import milhar, virgula, nome_do_adversario, texto_do_plano, formatar_duracao

VERSAO_DO_ARQUIVO = qlearning.VERSAO_ESTADO  # a versão do estado escrita no qlearning.py

# ==========================================
# O QUE COMPARAR
# ==========================================

# Planos de treino: número -> etapas (adversário, partidas). Todos com 20.000 partidas e com o estado versão 1,
# como na primeira tabela oficial (a comparação foi feita antes da troca do estado). "mistura" = a cada partida,
# um dos adversários de treino_qlearning.MISTURA (Alfa-Beta 1, 2 ou 3), sorteado.
PLANOS = {
    1: [("aleatorio", 10000), ("alfabeta1", 10000)],                      # o plano da primeira tabela oficial
    2: [("aleatorio", 5000), ("alfabeta1", 5000), ("alfabeta2", 10000)],
    3: [("aleatorio", 10000), ("alfabeta2", 10000)],
    4: [("aleatorio", 10000), ("mistura", 10000)],
}

# Estados: número -> (versão do estado, plano de treino)
ESTADOS = {
    1: (1, [("aleatorio", 10000), ("alfabeta1", 10000)]),  # versão 1 com 20.000 partidas (a primeira tabela oficial)
    2: (2, [("aleatorio", 10000), ("alfabeta1", 10000)]),  # versão 2 com o mesmo plano
    3: (2, [("aleatorio", 20000), ("alfabeta1", 20000)]),  # versão 2 com o dobro de partidas (a tabela oficial depois da troca)
    4: (3, [("aleatorio", 20000), ("alfabeta1", 20000)]),  # versão 3 (testada) com o plano da tabela oficial
    # A segunda fase contra Alfa-Beta mais fortes, com a versão 2 (a comparação de planos foi feita com a versão 1)
    5: (2, [("aleatorio", 20000), ("alfabeta2", 20000)]),
    6: (2, [("aleatorio", 20000), ("alfabeta3", 20000)]),
    7: (2, [("aleatorio", 20000), ("mistura", 20000)]),    # Alfa-Beta 1, 2 ou 3, sorteado a cada partida
    8: (4, [("aleatorio", 20000), ("alfabeta1", 20000)]),  # versão 4 (fase em 5 faixas) com o plano da tabela oficial
}

Experimento = namedtuple("Experimento", "titulo rotulo pasta variantes adversarios_no_fim")
EXPERIMENTOS = {
    "planos": Experimento("COMPARAÇÃO DE PLANOS DE TREINO DO Q-LEARNING", "Plano", "comparacao_treinos",
                          {numero: (1, plano) for numero, plano in PLANOS.items()}, ()),
    "estados": Experimento("COMPARAÇÃO DO ESTADO E DO ADVERSÁRIO DE TREINO", "Variante", "comparacao_estados",
                           ESTADOS, (("alfabeta4", range(50_000, 50_200)),    # 200 sementes x 2 lados = 400 partidas
                                     ("alfabeta6", range(50_000, 50_100)))),  # 100 sementes x 2 lados = 200 partidas
}

SORTEIOS = (2026, 7)                                 # 2026 é o sorteio do treino oficial
ADVERSARIOS = ("aleatorio", "alfabeta1", "alfabeta2", "alfabeta3")
SEMENTES = range(50_000, 50_500)                     # 500 sementes x 2 lados = 1.000 partidas por adversário
AVALIACOES_NO_FIM = 3                                # mede a tabela nas últimas 3 avaliações (a cada 1.000 partidas)

# Versão de teste (--teste): planos 10 vezes mais curtos e poucas sementes
DIVISOR_DO_TESTE = 10
SEMENTES_DO_TESTE = range(50_000, 50_020)
SEMENTES_NO_FIM_DO_TESTE = range(50_000, 50_005)

# Conferência em sementes novas (--confirmar): (adversário, sementes, sementes por tarefa)
CONFIRMAR_VARIANTES = (3, 4)                             # a dupla padrão: estado versão 2 x versão 3, mesmo plano
CONFIRMACAO = (("alfabeta6", range(50_100, 50_350), 25),  # 250 sementes x 2 lados = 500 partidas por tabela
               ("alfabeta7", range(50_000, 50_060), 10))  # 60 sementes x 2 lados = 120 (o 7 é mais lento)
CONFIRMACAO_DO_TESTE = (("alfabeta6", range(50_100, 50_102), 1), ("alfabeta7", range(50_000, 50_001), 1))
# A comparação mediu o Alfa-Beta 6 nas sementes 50.000 a 50.099 e não mediu o Alfa-Beta 7.


def descricao(versao, plano):
    """'estado versão 1, 10.000 contra o Aleatório, depois ...' (sem a versão quando a variante não escolhe uma)."""
    if versao is None:
        return texto_do_plano(plano)
    return f"estado versão {versao}, {texto_do_plano(plano)}"


# =============================================================================
#  UM TREINO (roda num processo separado)
# =============================================================================

def _ignorar_ctrl_c():
    """Nos processos de treino: só o processo principal trata o Ctrl+C (e encerra os outros)."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def treinar_e_medir(tarefa):
    """
    Treina uma tabela com a variante e o sorteio pedidos e mede a tabela nas últimas avaliações.
    :param tarefa: (rótulo, número, versão do estado ou None, plano, sorteio, sementes da medida,
                    medidas só da tabela final [(adversário, sementes)], arquivo da tabela)
    :return: dicionário com as medidas (só tipos simples, para voltar ao processo principal).
    """
    rotulo_variante, numero, versao, plano, sorteio, sementes, no_fim, arquivo = tarefa
    qlearning.VERSAO_ESTADO = VERSAO_DO_ARQUIVO if versao is None else versao
    total = sum(partidas for _, partidas in plano)
    medir_em = [total - i * treino.AVALIAR_A_CADA for i in range(AVALIACOES_NO_FIM)]
    medir_em = [partidas for partidas in medir_em if partidas > 0]
    rotulo = f"[{rotulo_variante.lower()} {numero}, sorteio {sorteio}]"
    inicio = time.perf_counter()

    def avaliacao(tabela, partidas):
        if partidas in medir_em:
            contra = list(ADVERSARIOS) + ([chave for chave, _ in no_fim] if partidas == total else [])
            print(f"{rotulo} {milhar(partidas)} partidas: medindo a tabela contra "
                  f"{', '.join(nome_do_adversario(chave) for chave in contra)} "
                  f"({formatar_duracao(time.perf_counter() - inicio)} até aqui)", flush=True)
            medidas = {chave: treino.avaliar(tabela, chave, sementes) for chave in ADVERSARIOS}
            if partidas == total:
                for chave, sementes_no_fim in no_fim:
                    medidas[chave] = treino.avaliar(tabela, chave, sementes_no_fim)
            return medidas
        if partidas > 0 and partidas % (total // 4) == 0:
            print(f"{rotulo} {milhar(partidas)} de {milhar(total)} partidas "
                  f"({formatar_duracao(time.perf_counter() - inicio)})", flush=True)
        return {}

    tabela, blocos = treino.treinar(plano, mostrar=False, avaliacao=avaliacao, semente_do_sorteio=sorteio)
    segundos = time.perf_counter() - inicio

    medidas = []  # (partidas de treino, adversário, vitórias, empates, derrotas, saldo médio)
    for bloco in blocos:
        for chave, resultado in bloco.avaliacoes.items():
            medidas.append((bloco.partidas_jogadas, chave, resultado.vitorias, resultado.empates,
                            resultado.derrotas, resultado.saldo_medio))

    qlearning.salvar_tabela(tabela, arquivo, {
        "partidas": total, "tropas": treino.TROPAS, "semente_do_sorteio": sorteio,
        "plano": [[nome_do_adversario(chave), partidas] for chave, partidas in plano],
    })
    return {"numero": numero, "sorteio": sorteio, "segundos": segundos, "estados": len(tabela),
            "versao": qlearning.VERSAO_ESTADO, "medidas": medidas}


# =============================================================================
#  RESULTADO
# =============================================================================

def taxa_media(resultados, numero, chave, sorteio=None):
    """Vitórias (%) da variante contra o adversário: média das medidas (de um sorteio ou de todos)."""
    taxas = [100.0 * v / (v + e + d)
             for r in resultados if r["numero"] == numero and (sorteio is None or r["sorteio"] == sorteio)
             for _, c, v, e, d, _ in r["medidas"] if c == chave]
    return sum(taxas) / len(taxas) if taxas else None


def gravar_detalhada(resultados, experimento, variantes, arquivo):
    with open(arquivo, "w", newline="", encoding="utf-8-sig") as saida:
        escritor = csv.writer(saida, delimiter=";")
        escritor.writerow([experimento.rotulo, "Descrição", "Versão do estado", "Sorteio", "Partidas de treino",
                           "Adversário", "Vitórias", "Empates", "Derrotas", "Partidas", "Vitórias (%)",
                           "Saldo médio de pontos"])
        for r in sorted(resultados, key=lambda r: (r["numero"], r["sorteio"])):
            versao, plano = variantes[r["numero"]]
            for partidas, chave, v, e, d, saldo in r["medidas"]:
                escritor.writerow([r["numero"], descricao(versao, plano), r["versao"], r["sorteio"], partidas,
                                   nome_do_adversario(chave), v, e, d, v + e + d, virgula(100.0 * v / (v + e + d)),
                                   virgula(saldo, 2)])


def quadro(resultados, experimento, variantes, sorteios):
    """O quadro final: (cabeçalho, colunas, linhas), com a média de cada variante e a diferença entre os sorteios."""
    colunas = list(ADVERSARIOS) + [chave for chave, _ in experimento.adversarios_no_fim]
    cabecalho = [experimento.rotulo] + [nome_do_adversario(chave) for chave in colunas] + ["Média dos Alfa-Beta"]
    alfabetas = [chave for chave in colunas if chave.startswith("alfabeta")]
    linhas = []
    for numero in variantes:
        medias = [taxa_media(resultados, numero, chave) for chave in colunas]
        media_ab = sum(taxa_media(resultados, numero, chave) for chave in alfabetas) / len(alfabetas)
        diferencas = []
        for chave in colunas:
            por_sorteio = [taxa_media(resultados, numero, chave, s) for s in sorteios]
            diferencas.append(max(por_sorteio) - min(por_sorteio) if len(por_sorteio) > 1 else None)
        linhas.append((numero, medias, media_ab, diferencas))
    return cabecalho, colunas, linhas


def gravar_resumo(cabecalho, linhas, variantes, sorteios, arquivo):
    with open(arquivo, "w", newline="", encoding="utf-8-sig") as saida:
        escritor = csv.writer(saida, delimiter=";")
        extras = [f"Diferença entre sorteios x {nome} (pontos)" for nome in cabecalho[1:-1]] if len(sorteios) > 1 else []
        escritor.writerow(cabecalho[:1] + ["Descrição"] + [f"{nome} (%)" for nome in cabecalho[1:]] + extras)
        for numero, medias, media_ab, diferencas in linhas:
            linha = [numero, descricao(*variantes[numero])] + [virgula(m) for m in medias] + [virgula(media_ab)]
            if len(sorteios) > 1:
                linha += [virgula(d) for d in diferencas]
            escritor.writerow(linha)


def _treino_gravado_confere(r, versao, total, partidas_por_adversario):
    """O treino lido da planilha tem a versão do estado, o total de partidas e as partidas por adversário esperados?"""
    if r is None or r["versao"] != versao:
        return False
    no_fim = {chave: v + e + d for partidas, chave, v, e, d, _ in r["medidas"] if partidas == total}
    return no_fim == partidas_por_adversario and all(
        v + e + d == partidas_por_adversario.get(chave) for _, chave, v, e, d, _ in r["medidas"])


def resultados_gravados(pasta, experimento, todas, numeros, sementes, no_fim):
    """
    As variantes que não vão ser treinadas agora, lidas da comparacao_detalhada.csv já gravada na pasta,
    para o quadro final continuar com todas. Uma variante só entra se o que está gravado bate com a
    definição atual dela (versão do estado, total de partidas, os dois sorteios e as partidas por
    adversário); senão fica de fora, com um aviso, e precisa ser treinada de novo.
    :return: lista de resultados no mesmo formato de treinar_e_medir.
    """
    arquivo = os.path.join(pasta, "comparacao_detalhada.csv")
    if not os.path.exists(arquivo):
        return []
    por_treino = {}
    try:
        with open(arquivo, encoding="utf-8-sig", newline="") as entrada:
            for linha in csv.DictReader(entrada, delimiter=";"):
                numero, sorteio = int(linha[experimento.rotulo]), int(linha["Sorteio"])
                if numero in numeros or numero not in todas:
                    continue
                versao = int(linha.get("Versão do estado") or 1)  # as planilhas antigas dos planos não têm a coluna (versão 1)
                r = por_treino.setdefault((numero, sorteio), {"numero": numero, "sorteio": sorteio, "segundos": None,
                                                              "estados": None, "versao": versao, "medidas": []})
                r["medidas"].append((int(linha["Partidas de treino"]), treino.normalizar_chave(linha["Adversário"]),
                                     int(linha["Vitórias"]), int(linha["Empates"]), int(linha["Derrotas"]),
                                     float(linha["Saldo médio de pontos"].replace(",", "."))))
    except (KeyError, ValueError, TypeError):
        print(f"[!] Não deu para ler {arquivo}: o quadro fica só com o que for treinado agora.")
        return []

    partidas_por_adversario = {chave: 2 * len(sementes) for chave in ADVERSARIOS}
    partidas_por_adversario.update({chave: 2 * len(sementes_no_fim) for chave, sementes_no_fim in no_fim})
    recuperados = []
    for numero in sorted({n for n, _ in por_treino}):
        versao, plano = todas[numero]
        versao = VERSAO_DO_ARQUIVO if versao is None else versao
        total = sum(partidas for _, partidas in plano)
        treinos = [por_treino.get((numero, sorteio)) for sorteio in SORTEIOS]
        if all(_treino_gravado_confere(r, versao, total, partidas_por_adversario) for r in treinos):
            recuperados.extend(treinos)
        else:
            opcao = "--estados " if experimento is EXPERIMENTOS["estados"] else ""
            print(f"[!] {experimento.rotulo} {numero}: o que está gravado em {arquivo} não bate com a definição atual. "
                  f"Fica fora do quadro (para incluir: python comparar_treinos.py {opcao}{numero}).")
    return recuperados


def lista(numeros):
    """[1, 2, 3] -> '1, 2 e 3'."""
    textos = [str(n) for n in numeros]
    return textos[0] if len(textos) == 1 else f"{', '.join(textos[:-1])} e {textos[-1]}"


# =============================================================================
#  CONFERÊNCIA EM SEMENTES NOVAS (--confirmar)
# =============================================================================

def jogar_confirmacao(tarefa):
    """
    Num processo separado: uma tabela congelada (ε = 0, sem aprender) joga um pedaço das sementes
    contra um adversário, como J1 e como J2, do mesmo jeito que a avaliação do treino.
    :return: (arquivo da tabela, adversário, [(semente, lado, saldo do Q-learning), ...])
    """
    arquivo, chave, sementes = tarefa
    tabela = qlearning.tabela_treinada(arquivo)  # também passa o VERSAO_ESTADO para a versão da tabela
    partidas = []
    for semente in sementes:
        for lado in (1, 2):
            adversario = treino.criar_adversario(chave, random.Random(f"avaliacao:{semente}:{lado}"))
            partidas.append((semente, lado, treino.jogar_partida(tabela, semente, lado, adversario)))
    return arquivo, chave, partidas


def media_e_margem(valores):
    """Média e margem de erro de 95% (1,96 erro padrão da média)."""
    media = sum(valores) / len(valores)
    if len(valores) < 2:
        return media, 0.0
    variancia = sum((valor - media) ** 2 for valor in valores) / (len(valores) - 1)
    return media, 1.96 * math.sqrt(variancia / len(valores))


def com_sinal(numero, casas=1):
    """+2,4 / -2,9."""
    return f"{numero:+.{casas}f}".replace(".", ",")


def confirmar(teste, variantes=CONFIRMAR_VARIANTES):
    """
    As tabelas finais das duas variantes (os 2 sorteios de cada) jogam as mesmas
    partidas da CONFIRMACAO. Para cada partida (semente e lado), a diferença entre as variantes é a
    média dos 2 sorteios de uma menos a média dos 2 sorteios da outra; a margem de erro sai da
    variação dessas diferenças entre as partidas.
    """
    experimento = EXPERIMENTOS["estados"]
    pasta = experimento.pasta + ("_teste" if teste else "")
    lotes = CONFIRMACAO_DO_TESTE if teste else CONFIRMACAO
    antes, depois = variantes
    tabelas = {(numero, sorteio): os.path.join(pasta, f"tabela_q_variante{numero}_{sorteio}.json")
               for numero in variantes for sorteio in SORTEIOS}
    faltando = [arquivo for arquivo in tabelas.values() if not os.path.exists(arquivo)]
    if faltando:
        print("Faltam as tabelas da comparação de estados: " + ", ".join(faltando))
        print(f"Rode antes: python comparar_treinos.py --estados {' '.join(str(n) for n in variantes)}"
              + (" --teste" if teste else ""))
        sys.exit(1)
    versoes = {}
    for (numero, sorteio), arquivo in tabelas.items():
        informacoes = qlearning.informacoes_da_tabela(arquivo)
        versoes[numero] = (informacoes.get("parametros") or {}).get("versao_estado", 1)
        partidas = (informacoes.get("treino") or {}).get("partidas")
        _, plano = experimento.variantes[numero]
        esperadas = sum(p for _, p in plano) // (DIVISOR_DO_TESTE if teste else 1)
        if versoes[numero] != experimento.variantes[numero][0] or partidas != esperadas:
            print(f"[!] {arquivo} não é a tabela da variante {numero} ({descricao(*experimento.variantes[numero])}). "
                  f"Rode de novo: python comparar_treinos.py --estados {numero}" + (" --teste" if teste else ""))
            sys.exit(1)

    tarefas = [(arquivo, chave, list(sementes[inicio:inicio + pedaco]))
               for chave, sementes, pedaco in lotes
               for inicio in range(0, len(sementes), pedaco)
               for arquivo in tabelas.values()]
    processos = max(1, min(len(tarefas), os.cpu_count() or 1))
    print(f"=== CONFERÊNCIA EM SEMENTES NOVAS: VARIANTE {antes} x VARIANTE {depois}"
          + (" (TESTE: versão curta, números sem valor)" if teste else "") + " ===")
    for numero in variantes:
        print(f"  Variante {numero}: {descricao(*experimento.variantes[numero])}")
    for chave, sementes, _ in lotes:
        print(f"Contra o {nome_do_adversario(chave)}: sementes {milhar(sementes[0])} a {milhar(sementes[-1])}, "
              f"{milhar(2 * len(sementes))} partidas por tabela.")
    print(f"As {len(tabelas)} tabelas (os {len(SORTEIOS)} sorteios de cada variante) jogam as mesmas partidas, "
          f"{processos} ao mesmo tempo.")
    print("O computador fica ocupado até o fim. Ctrl+C interrompe sem gravar o resultado.\n")

    inicio = time.perf_counter()
    de_qual = {arquivo: chave_tabela for chave_tabela, arquivo in tabelas.items()}
    por_partida = defaultdict(dict)  # (adversário, semente, lado) -> {(variante, sorteio): saldo}
    contexto = multiprocessing.get_context("spawn")
    pool = contexto.Pool(processos, initializer=_ignorar_ctrl_c)
    try:
        for feitas, (arquivo, chave, partidas) in enumerate(pool.imap_unordered(jogar_confirmacao, tarefas), 1):
            for semente, lado, saldo in partidas:
                por_partida[(chave, semente, lado)][de_qual[arquivo]] = saldo
            if feitas % max(1, len(tarefas) // 8) == 0 or feitas == len(tarefas):
                print(f"{feitas} de {len(tarefas)} partes prontas "
                      f"({formatar_duracao(time.perf_counter() - inicio)})", flush=True)
    except KeyboardInterrupt:
        pool.terminate()
        pool.join()
        print("\n[!] Conferência interrompida. O resultado não foi gravado.")
        sys.exit(1)
    except BaseException:
        pool.terminate()
        pool.join()
        raise
    pool.close()
    pool.join()

    detalhes, resumo = [], []
    for chave, sementes, _ in lotes:
        jogos = [resultado for (c, _, _), resultado in sorted(por_partida.items()) if c == chave]
        for (numero, sorteio) in tabelas:
            saldos = [resultado[(numero, sorteio)] for resultado in jogos]
            vitorias = sum(saldo > 0 for saldo in saldos)
            empates = sum(saldo == 0 for saldo in saldos)
            detalhes.append((numero, sorteio, chave, sementes, vitorias, empates, len(saldos) - vitorias - empates,
                             sum(saldos) / len(saldos)))
        medidas = []
        for medida in (lambda saldo: 100.0 * (saldo > 0), lambda saldo: saldo):  # vitórias (%) e saldo
            da_variante = {numero: [sum(medida(resultado[(numero, s)]) for s in SORTEIOS) / len(SORTEIOS)
                                    for resultado in jogos] for numero in variantes}
            diferenca, margem = media_e_margem([b - a for a, b in zip(da_variante[antes], da_variante[depois])])
            medidas.append((sum(da_variante[antes]) / len(jogos), sum(da_variante[depois]) / len(jogos),
                            diferenca, margem))
        resumo.append((chave, sementes, len(jogos), medidas))

    def gravar_detalhes(arquivo):
        with open(arquivo, "w", newline="", encoding="utf-8-sig") as saida:
            escritor = csv.writer(saida, delimiter=";")
            escritor.writerow(["Variante", "Descrição", "Versão do estado", "Sorteio", "Adversário", "Sementes",
                               "Vitórias", "Empates", "Derrotas", "Partidas", "Vitórias (%)", "Saldo médio de pontos"])
            for numero, sorteio, chave, sementes, v, e, d, saldo in detalhes:
                escritor.writerow([numero, descricao(*experimento.variantes[numero]), versoes[numero], sorteio,
                                   nome_do_adversario(chave), f"{milhar(sementes[0])} a {milhar(sementes[-1])}",
                                   v, e, d, v + e + d, virgula(100.0 * v / (v + e + d)), virgula(saldo, 2)])

    def gravar_resumo_da_confirmacao(arquivo):
        with open(arquivo, "w", newline="", encoding="utf-8-sig") as saida:
            escritor = csv.writer(saida, delimiter=";")
            escritor.writerow(["Adversário", "Sementes", "Partidas por tabela",
                               f"Variante {antes} (estado versão {versoes[antes]}): vitórias (%)",
                               f"Variante {depois} (estado versão {versoes[depois]}): vitórias (%)",
                               f"Diferença {depois} - {antes}: vitórias (pontos)", "Margem de erro de 95% (pontos)",
                               f"Variante {antes}: saldo médio", f"Variante {depois}: saldo médio",
                               f"Diferença {depois} - {antes}: saldo (pontos)", "Margem de erro de 95% do saldo (pontos)"])
            for chave, sementes, partidas, ((va, vb, dv, mv), (sa, sb, ds, ms)) in resumo:
                escritor.writerow([nome_do_adversario(chave), f"{milhar(sementes[0])} a {milhar(sementes[-1])}",
                                   partidas, virgula(va), virgula(vb), com_sinal(dv), virgula(mv),
                                   virgula(sa, 2), virgula(sb, 2), com_sinal(ds, 2), virgula(ms, 2)])

    nome = "confirmacao" if tuple(variantes) == CONFIRMAR_VARIANTES else f"confirmacao_{antes}_{depois}"
    arquivo_detalhado = treino.salvar(gravar_detalhes, os.path.join(pasta, f"{nome}_detalhada.csv"))
    arquivo_resumo = treino.salvar(gravar_resumo_da_confirmacao, os.path.join(pasta, f"{nome}_resumo.csv"))

    print(f"\nTerminou em {formatar_duracao(time.perf_counter() - inicio)}.")
    print(f"Vitórias do Q-learning (%), média dos {len(SORTEIOS)} sorteios de cada variante:")
    cabecalho = ["Adversário", "Partidas por tabela", f"Variante {antes} (v{versoes[antes]})",
                 f"Variante {depois} (v{versoes[depois]})", "Diferença", "Margem de erro (95%)"]
    larguras = [max(len(nome), 11) for nome in cabecalho]
    print("  ".join(nome.rjust(largura) for nome, largura in zip(cabecalho, larguras)))
    for chave, _, partidas, ((va, vb, dv, mv), _) in resumo:
        valores = [nome_do_adversario(chave), milhar(partidas), virgula(va), virgula(vb), com_sinal(dv), "±" + virgula(mv)]
        print("  ".join(valor.rjust(largura) for valor, largura in zip(valores, larguras)))
    print("Saldo médio de pontos do Q-learning:")
    for chave, _, _, (_, (sa, sb, ds, ms)) in resumo:
        print(f"  {nome_do_adversario(chave)}: variante {antes} {com_sinal(sa, 2)}, variante {depois} {com_sinal(sb, 2)}, "
              f"diferença {com_sinal(ds, 2)} (margem de erro ±{virgula(ms, 2)})")
    print("\nA diferença é medida partida a partida, porque as 4 tabelas jogam as mesmas partidas. Quando a")
    print("margem de erro é maior que a diferença, o intervalo inclui o zero: a diferença pode ser só sorte.")
    print(f"\nPlanilhas: {arquivo_resumo} e {arquivo_detalhado}")


# =============================================================================
#  EXECUÇÃO
# =============================================================================

def ler_argumentos(argumentos):
    """(experimento, teste, números das variantes). Levanta ValueError com o que estiver errado."""
    experimento = EXPERIMENTOS["estados" if "--estados" in argumentos else "planos"]
    teste = "--teste" in argumentos
    numeros = []
    for argumento in argumentos:
        if argumento in ("--teste", "--estados"):
            continue
        if not argumento.isdigit() or int(argumento) not in experimento.variantes:
            raise ValueError(f"'{argumento}' não é um número de {experimento.rotulo.lower()}. Os números são: "
                             f"{', '.join(str(n) for n in experimento.variantes)}")
        if int(argumento) not in numeros:
            numeros.append(int(argumento))
    return experimento, teste, sorted(numeros) or list(experimento.variantes)


def main():
    argumentos = sys.argv[1:]
    if "--confirmar" in argumentos:
        outros = [argumento for argumento in argumentos if argumento not in ("--confirmar", "--teste")]
        numeros = [int(a) for a in outros if a.isdigit() and int(a) in EXPERIMENTOS["estados"].variantes]
        if len(numeros) != len(outros) or len(numeros) not in (0, 2) or len(set(numeros)) != len(numeros):
            print(f"--confirmar aceita só duas variantes do estado, por exemplo --confirmar 3 8 (veio: {' '.join(outros)}).")
            sys.exit(1)
        confirmar("--teste" in argumentos, tuple(numeros) or CONFIRMAR_VARIANTES)
        return
    try:
        experimento, teste, numeros = ler_argumentos(argumentos)
    except ValueError as erro:
        print(f"{erro}.")
        print("Uso: python comparar_treinos.py                 (todos os planos de treino)")
        print("     python comparar_treinos.py 2 4             (só os planos 2 e 4)")
        print("     python comparar_treinos.py --estados       (as versões do estado)")
        print("     python comparar_treinos.py --estados 8     (só a variante 8 do estado)")
        print("     python comparar_treinos.py --confirmar 3 8 (variante 3 x variante 8 em sementes novas)")
        print("     python comparar_treinos.py --teste         (versão curta, para conferir que funciona)")
        sys.exit(1)

    def plano_da_execucao(plano):
        return [(chave, partidas // DIVISOR_DO_TESTE) for chave, partidas in plano] if teste else plano

    todas = {n: (versao, plano_da_execucao(plano)) for n, (versao, plano) in experimento.variantes.items()}
    variantes = {n: todas[n] for n in numeros}
    sementes, no_fim = SEMENTES, experimento.adversarios_no_fim
    if teste:
        sementes = SEMENTES_DO_TESTE
        no_fim = tuple((chave, SEMENTES_NO_FIM_DO_TESTE) for chave, _ in no_fim)
    for _, plano in variantes.values():
        treino.conferir_plano(plano)
    pasta = experimento.pasta + ("_teste" if teste else "")  # o teste não mexe no resultado de verdade
    os.makedirs(pasta, exist_ok=True)
    gravados = resultados_gravados(pasta, experimento, todas, numeros, sementes, no_fim)
    no_quadro = {n: todas[n] for n in sorted(set(numeros) | {r["numero"] for r in gravados})}

    prefixo = experimento.rotulo.lower()
    tarefas = [(experimento.rotulo, numero, versao, plano, sorteio, sementes, no_fim,
                os.path.join(pasta, f"tabela_q_{prefixo}{numero}_{sorteio}.json"))
               for numero, (versao, plano) in variantes.items() for sorteio in SORTEIOS]
    processos = max(1, min(len(tarefas), os.cpu_count() or 1))

    print(f"=== {experimento.titulo}" + (" (TESTE: versão curta, números sem valor)" if teste else "") + " ===")
    for numero, (versao, plano) in variantes.items():
        print(f"  {experimento.rotulo} {numero}: {descricao(versao, plano)}")
    if gravados:
        print(f"{experimento.rotulo}s {lista(sorted({r['numero'] for r in gravados}))}: já gravadas em "
              f"{pasta}{os.sep}comparacao_detalhada.csv; entram no quadro sem treinar de novo.")
    print(f"{len(tarefas)} treinos ({len(variantes)} x {len(SORTEIOS)} sorteios), {processos} ao mesmo tempo. "
          f"Cada tabela é medida nas {AVALIACOES_NO_FIM} últimas avaliações, em {milhar(2 * len(sementes))} partidas "
          f"contra cada adversário (sementes {milhar(sementes[0])} a {milhar(sementes[-1])}).")
    for chave, sementes_no_fim in no_fim:
        print(f"A tabela final também joga contra o {nome_do_adversario(chave)}, em {milhar(2 * len(sementes_no_fim))} partidas.")
    print("O computador fica ocupado até o fim. Ctrl+C interrompe sem gravar o resultado.\n")

    inicio = time.perf_counter()
    resultados = []
    contexto = multiprocessing.get_context("spawn")  # o mesmo jeito de criar processos no Windows e no Linux
    pool = contexto.Pool(processos, initializer=_ignorar_ctrl_c)
    try:
        for resultado in pool.imap_unordered(treinar_e_medir, tarefas):
            resultados.append(resultado)
            print(f"[{prefixo} {resultado['numero']}, sorteio {resultado['sorteio']}] terminou em "
                  f"{formatar_duracao(resultado['segundos'])} ({len(resultados)} de {len(tarefas)} treinos prontos)", flush=True)
    except KeyboardInterrupt:
        pool.terminate()
        pool.join()
        print("\n[!] Comparação interrompida. O resultado não foi gravado.")
        sys.exit(1)
    except BaseException:
        pool.terminate()
        pool.join()
        raise
    pool.close()
    pool.join()
    resultados += gravados

    cabecalho, colunas, linhas = quadro(resultados, experimento, no_quadro, SORTEIOS)
    arquivo_detalhado = treino.salvar(lambda nome: gravar_detalhada(resultados, experimento, no_quadro, nome),
                                      os.path.join(pasta, "comparacao_detalhada.csv"))
    arquivo_resumo = treino.salvar(lambda nome: gravar_resumo(cabecalho, linhas, no_quadro, SORTEIOS, nome),
                                   os.path.join(pasta, "comparacao_resumo.csv"))

    larguras = [max(len(cabecalho[0]), 6)] + [max(len(nome), 7) for nome in cabecalho[1:]]
    print(f"\nTerminou em {formatar_duracao(time.perf_counter() - inicio)}.")
    print(f"Vitórias do Q-learning (%): média das {AVALIACOES_NO_FIM} últimas avaliações"
          + (f" e dos {len(SORTEIOS)} sorteios" if len(SORTEIOS) > 1 else "") + ":")
    print("  ".join(nome.rjust(largura) for nome, largura in zip(cabecalho, larguras)))
    for numero, medias, media_ab, _ in linhas:
        valores = [str(numero)] + [virgula(m) for m in medias] + [virgula(media_ab)]
        print("  ".join(valor.rjust(largura) for valor, largura in zip(valores, larguras)))
    for chave, sementes_no_fim in no_fim:
        print(f"  {nome_do_adversario(chave)}: só a tabela final, em {milhar(2 * len(sementes_no_fim))} partidas por sorteio.")
    if len(SORTEIOS) > 1:
        print(f"\nDiferença entre os {len(SORTEIOS)} sorteios da mesma variante (pontos percentuais). É o tamanho da sorte:")
        print("diferenças entre variantes menores que isso são empate.")
        print("  ".join(nome.rjust(largura) for nome, largura in zip(cabecalho[:-1], larguras)))
        for numero, _, _, diferencas in linhas:
            valores = [str(numero)] + [virgula(d) for d in diferencas]
            print("  ".join(valor.rjust(largura) for valor, largura in zip(valores, larguras)))
    print()
    for numero, (versao, plano) in no_quadro.items():
        print(f"  {experimento.rotulo} {numero}: {descricao(versao, plano)}")
    print(f"\nPlanilhas: {arquivo_resumo} e {arquivo_detalhado}")
    print(f"Tabelas de cada treino: {pasta}{os.sep}tabela_q_{prefixo}<N>_<sorteio>.json (a tabela_q.json não mudou)")


if __name__ == "__main__":
    main()
