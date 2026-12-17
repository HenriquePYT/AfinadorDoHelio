"""
Afinador do Hélio - backend

O que mudou em relação à versão anterior
----------------------------------------
1. Detecção de frequência com YIN (diferença normalizada + interpolação parabólica).
   O argmax da FFT com 2048 amostras tinha resolução de ~21,5 Hz por bin, maior que a
   distância entre as notas graves do violão. Agora a precisão fica na casa dos
   décimos de Hz.
2. Janela de análise de 4096 amostras (~93 ms) com passo de 1024 (~43 leituras/s).
3. O áudio é só enfileirado no callback; o cálculo roda em uma thread separada,
   para não causar falhas (underruns) no stream.
4. Mediana das últimas 3 leituras para descartar picos isolados.
5. Servidor WebSocket (porta 8765) enviando {"freq": 110.12} ou {"freq": null}.
6. Servidor HTTP (porta 8000) que entrega o arquivo afinador-do-helio.html, então basta
   rodar este script. O navegador abre sozinho.
7. Histórico de afinações (afh.json): quando as 6 cordas ficam afinadas ao mesmo tempo,
   registra o total e a data/hora. O arquivo fica na mesma pasta deste script.

Instalação:  pip install numpy sounddevice "websockets>=12"
Uso:         coloque este arquivo e afinador-do-helio.html na mesma pasta e execute
             python AfinadorDoHelio.py
"""
import asyncio
import json
import os
import queue
import threading
import webbrowser
from collections import deque
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import sounddevice as sd
import websockets

CORDAS = [
    {"nome": "E2 (Mi Grave)", "freq": 82.41},
    {"nome": "A2 (Lá)", "freq": 110.00},
    {"nome": "D3 (Ré)", "freq": 146.83},
    {"nome": "G3 (Sol)", "freq": 196.00},
    {"nome": "B3 (Si)", "freq": 246.94},
    {"nome": "E4 (Mi Agudo)", "freq": 329.63},
]

SAMPLE_RATE = 44100
JANELA = 4096          # amostras analisadas por leitura
HOP = 1024             # a cada quantas amostras novas fazemos uma leitura
VOLUME_MIN = 0.02      # RMS mínimo (mesmo limiar da versão original)
FMIN, FMAX = 60.0, 400.0   # faixa de busca (cobre E2 até E4 com folga)
YIN_LIMIAR = 0.15      # quanto menor, mais rigoroso
TOLERANCIA_HZ = 0.8    # só para o texto do console; a interface usa o mesmo valor

WS_HOST, WS_PORT = "localhost", 8765
HTTP_PORT = 8000
PASTA = Path(__file__).resolve().parent
PAGINA = "afinador-do-helio.html"

ARQUIVO_HISTORICO = PASTA / "afh.json"   # fica na pasta do script, não importa de onde você rodar
ESTAVEL_LEITURAS = 20          # leituras seguidas dentro da tolerância (~0,5 s) para a corda contar como afinada
TOLERANCIA_SAIDA_HZ = 1.3      # passou disso, a corda deixa de contar como afinada (evita oscilar na borda)


def detectar_frequencia(x, fs=SAMPLE_RATE):
    """Estima a frequência fundamental (Hz) com YIN. Retorna None se não houver tom claro."""
    tau_max = int(fs / FMIN) + 1
    tau_min = max(2, int(fs / FMAX))
    w = len(x) - tau_max
    if w <= 0:
        return None

    x = x - np.mean(x)

    # Função de diferença d(tau) = sum_j (x[j] - x[j+tau])^2, calculada via FFT
    energia = np.concatenate(([0.0], np.cumsum(x ** 2)))
    n = 1 << int(np.ceil(np.log2(len(x) + w)))
    corr = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(x[:w], n)), n)[:tau_max]
    taus = np.arange(tau_max)
    d = energia[w] + (energia[w + taus] - energia[taus]) - 2.0 * corr
    d[0] = 0.0

    # Diferença média normalizada cumulativa (CMNDF)
    cmnd = np.ones(tau_max)
    soma = np.cumsum(d[1:])
    cmnd[1:] = d[1:] * taus[1:] / np.maximum(soma, 1e-12)

    # Primeiro vale abaixo do limiar (evita erros de oitava)
    abaixo = np.where(cmnd[tau_min:] < YIN_LIMIAR)[0]
    if abaixo.size:
        tau = tau_min + int(abaixo[0])
        while tau + 1 < tau_max and cmnd[tau + 1] < cmnd[tau]:
            tau += 1
    else:
        tau = tau_min + int(np.argmin(cmnd[tau_min:]))
        if cmnd[tau] > 0.35:       # sem periodicidade clara (ruído, fala, etc.)
            return None

    # Interpolação parabólica em torno do vale: precisão sub-amostra
    tau_fino = float(tau)
    if 1 <= tau < tau_max - 1:
        a, b, c = cmnd[tau - 1], cmnd[tau], cmnd[tau + 1]
        den = a - 2.0 * b + c
        if abs(den) > 1e-12:
            tau_fino = tau + 0.5 * (a - c) / den

    return fs / tau_fino


def registrar_afinacao():
    """Soma uma afinação completa no afh.json (total + histórico com data e hora)."""
    data_hora_atual = datetime.now().strftime("%d/%m/%y às %H:%M:%S")

    try:
        with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
    except FileNotFoundError:
        dados = {"total_afinacoes": 0, "historico": []}
    except json.JSONDecodeError:
        # arquivo corrompido: guarda uma cópia e recomeça, sem perder o que sobrou
        os.replace(ARQUIVO_HISTORICO, ARQUIVO_HISTORICO.with_suffix(".json.bak"))
        dados = {"total_afinacoes": 0, "historico": []}

    dados["total_afinacoes"] += 1
    dados["historico"].append({"tentativa": dados["total_afinacoes"],
                               "quando": data_hora_atual})

    # grava num arquivo temporário e troca de uma vez: fechar o programa no meio não corrompe o histórico
    temporario = ARQUIVO_HISTORICO.with_suffix(".json.tmp")
    with open(temporario, "w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo, indent=4, ensure_ascii=False)
    os.replace(temporario, ARQUIVO_HISTORICO)

    print(f"\nO Historico de Afinações foi atualizado com sucesso! "
          f"Você ja afinou o seu violão {dados['total_afinacoes']} vezes")


class Afinador:
    def __init__(self):
        self.fila = queue.Queue()
        self.buffer = np.zeros(0, dtype=np.float32)
        self.recentes = deque(maxlen=3)
        self.clientes = set()
        self.loop = None
        # controle da sessão de afinação (histórico)
        self.estaveis = [0] * len(CORDAS)   # leituras seguidas "afinadas" de cada corda
        self.afinadas = set()               # cordas que já contam como afinadas
        self.ja_registrou_sessao = False

    # --- áudio ---------------------------------------------------------------
    def callback(self, indata, frames, time_info, status):
        if status:
            print(f"\nStatus do áudio: {status}", flush=True)
        self.fila.put(indata[:, 0].copy())     # só enfileira; nada pesado aqui

    def analisar(self, janela):
        rms = float(np.sqrt(np.mean(janela ** 2)))
        if rms < VOLUME_MIN:
            self.recentes.clear()
            return None
        f = detectar_frequencia(janela)
        if f is None:
            return None
        self.recentes.append(f)
        return float(np.median(self.recentes))

    def processar(self):
        novos = 0
        while True:
            bloco = self.fila.get()
            self.buffer = np.concatenate((self.buffer, bloco))[-JANELA:]
            novos += len(bloco)
            if len(self.buffer) < JANELA or novos < HOP:
                continue
            novos = 0
            self.publicar(self.analisar(self.buffer))

    # --- saída ---------------------------------------------------------------
    def atualizar_sessao(self, indice, dif):
        """Uma corda só conta como afinada depois de ficar ESTAVEL_LEITURAS leituras seguidas
        dentro da tolerância (não vale só passar pela nota girando a tarracha). Quando as 6
        estão afinadas ao mesmo tempo, registra a sessão uma única vez; se alguma desafinar
        de novo, a próxima afinação completa volta a ser registrada."""
        if abs(dif) < TOLERANCIA_HZ:
            self.estaveis[indice] += 1
            if self.estaveis[indice] >= ESTAVEL_LEITURAS:
                self.afinadas.add(indice)
        else:
            self.estaveis[indice] = 0
            if abs(dif) >= TOLERANCIA_SAIDA_HZ:
                self.afinadas.discard(indice)

        if len(self.afinadas) == len(CORDAS):
            if not self.ja_registrou_sessao:
                registrar_afinacao()
                self.ja_registrou_sessao = True
        else:
            self.ja_registrou_sessao = False

    def publicar(self, freq):
        if freq is None:
            print("Hélio, estou esperando por você! 😄".ljust(80), end="\r")
        else:
            indice, corda = min(enumerate(CORDAS), key=lambda p: abs(p[1]["freq"] - freq))
            dif = freq - corda["freq"]
            estado = ("Afinado" if abs(dif) < TOLERANCIA_HZ
                      else "Muito alto" if dif > 0 else "Muito baixo")
            self.atualizar_sessao(indice, dif)
            print(f"Nota: {corda['nome']} | Alvo: {corda['freq']}Hz | "
                  f"Lido: {freq:.2f}Hz | {estado}".ljust(80), end="\r")
        if self.loop and self.clientes:
            msg = json.dumps({"freq": None if freq is None else round(freq, 3)})
            self.loop.call_soon_threadsafe(websockets.broadcast, self.clientes, msg)

    # --- servidores ----------------------------------------------------------
    def servidor_ws(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        async def handler(ws):
            self.clientes.add(ws)
            try:
                await ws.wait_closed()
            finally:
                self.clientes.discard(ws)

        async def main():
            async with websockets.serve(handler, WS_HOST, WS_PORT):
                await asyncio.Future()

        self.loop.run_until_complete(main())


class Pagina(SimpleHTTPRequestHandler):
    """Entrega o HTML do afinador na raiz."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PASTA), **kwargs)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", ""):
            self.path = "/" + PAGINA
        super().do_GET()

    def log_message(self, *args):
        pass


def main():
    afinador = Afinador()
    threading.Thread(target=afinador.servidor_ws, daemon=True).start()
    threading.Thread(target=afinador.processar, daemon=True).start()
    http = ThreadingHTTPServer(("localhost", HTTP_PORT), Pagina)
    threading.Thread(target=http.serve_forever, daemon=True).start()

    url = f"http://localhost:{HTTP_PORT}"
    print(f"Afinador do Hélio pronto em {url}  (Ctrl+C para sair)")
    webbrowser.open(url)

    try:
        with sd.InputStream(callback=afinador.callback, samplerate=SAMPLE_RATE,
                            blocksize=HOP, channels=1, dtype="float32"):
            while True:
                sd.sleep(1000)
    except KeyboardInterrupt:
        print("\nPrograma finalizado")


if __name__ == "__main__":
    main()
