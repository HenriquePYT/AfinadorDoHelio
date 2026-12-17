<div align="center">
  <img src="assets/afh.png" alt="Logo AFH - Afinador do Hélio" width="180" />

  <h1>Afinador do Hélio</h1>
  <p><strong>Helio's Guitar Tune — Afinador de violão em Python &amp; Web</strong></p>

  <p>
    <img src="https://img.shields.io/badge/vers%C3%A3o-1.0.0-blue?style=flat-square" alt="Versão 1.0.0" />
    <img src="https://img.shields.io/badge/Python-3.x-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3" />
    <img src="https://img.shields.io/badge/HTML5-E34F26?style=for-the-badge&logo=html5&logoColor=white" alt="HTML5" />
    <img src="https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black" alt="JavaScript" />
    <img src="https://img.shields.io/badge/%C3%81udio-YIN%20%2B%20Hz-8b6b52?style=for-the-badge" alt="Áudio YIN + Hz" />
  </p>
</div>

---

## 🎸 Sobre o Projeto

O **Afinador do Hélio** (*Helio's Guitar Tune*) nasceu de uma ideia real e com um propósito especial: **ajudar o meu pai** na hora de afinar o violão.

Por enquanto, o projeto leva o nome dele e reúne o arquivo **HTML** (com a interface web e o modo de uso direto no navegador/simulação) e o código em **Python** (`AfinadorDoHelio.py`). No futuro, o projeto vai ganhar **outro nome**, mas a essência continua a mesma: usar bibliotecas para converter o som captado em vários números (amostras de áudio) e trabalhar com **Hertz (Hz)** para identificar a frequência das cordas com precisão.

### Quem Construiu o Quê

- **Todo o Backend (em Python):** Construído por **mim**, cuidando da captura de áudio, processamento em fila/thread separada, detecção de frequência em **Hz**, lógica de estabilidade por corda e servidores WebSocket/HTTP.
- **Todo o Frontend (no HTML):** Construído pelo **Claude AI**, trazendo a interface visual, animação de abertura, medidor em arco, métricas em tempo real e histórico na tela.

---

## 🆕 O Que Há de Novo (`v1.0.0`)

- **Detecção de Frequência com YIN em Hertz (Hz):** Substitui o *argmax* simples da FFT por **YIN** (diferença média normalizada cumulativa + interpolação parabólica), alcançando precisão na casa dos décimos de Hz em vez de passos largos por *bin*.
- **Análise em Janela e Passo Contínuo:** Analisa janelas de `4096` amostras a `44100 Hz` com passo (`HOP`) de `1024` amostras, com leitura de áudio separada do cálculo para evitar engasgos no fluxo de som.
- **Filtro de Mediana contra Ruídos:** Usa mediana das leituras recentes para descartar picos isolados e evitar saltos falsos.
- **Comunicação em Tempo Real (WebSocket + HTTP):** O backend sobe o servidor WebSocket (`localhost:8765`, enviando `{"freq": ...}` em Hz ou `null`) e entrega a página HTML automaticamente em `http://localhost:8000`.
- **Acompanhamento de Afinação:** Monitora a estabilidade das 6 cordas (`E2`, `A2`, `D3`, `G3`, `B3`, `E4`) com feedback visual e em tempo real.

---

## 🔬 Como Funciona o Som até os Hertz (no Python)

Em `AfinadorDoHelio.py`, o som do violão vira dado numérico e frequência passo a passo:

1. **Som → Números (Amostras de Áudio):** O microfone captura o sinal analógico e o converte em um array numérico de ponto flutuante (`float32` via `sounddevice` e `numpy`).
2. **Volume e Janela:** O programa calcula o RMS para checar se há som acima do limiar mínimo e monta uma janela de `4096` amostras.
3. **Periodicidade e Hertz (`Hz`):** A função `detectar_frequencia()` calcula a diferença entre trechos deslocados do sinal (via FFT e CMNDF), encontra o período fundamental, refina com interpolação parabólica e converte esse período em **Hertz** (`fs / tau_fino`).
4. **Comparação com as Cordas:** A frequência em `Hz` é comparada com as cordas padrão do violão:
   - **E2 (Mi Grave):** `82.41 Hz`
   - **A2 (Lá):** `110.00 Hz`
   - **D3 (Ré):** `146.83 Hz`
   - **G3 (Sol):** `196.00 Hz`
   - **B3 (Si):** `246.94 Hz`
   - **E4 (Mi Agudo):** `329.63 Hz`

---

## 📁 Arquivos do Projeto

```text
├── assets/
│   ├── .gitkeep                                                  # Mantém a pasta rastreada no Git
│   └── afh.png                                                   # Logo AFH exibido no README
├── AfinadorDoHelio.py                                            # Backend em Python (YIN, Hz, WebSocket e HTTP)
└── Afinador do Helio - Helio´s Guitar tune - 1.0.0 Version.html  # Frontend web / simulação / microfone
