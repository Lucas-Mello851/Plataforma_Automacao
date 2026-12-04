# Plataforma de automação e monitoramento de processos administrativos digitais

Esse é o software do meu TCC (Sistemas de Informação, UniAcademia):
*Desenvolvimento e avaliação de uma plataforma para automação e monitoramento de processos administrativos digitais em interfaces gráficas*.

Ele roda um fluxo (um arquivo JSON) numa tela de cadastro feita em Tkinter, de dois jeitos:

- **Simulado:** não mexe em nenhuma tela, só registra as etapas.
- **Real:** o PyAutoGUI clica e digita na janela de verdade.

Cada etapa vira um evento. No fim, a plataforma **confere o CSV que a aplicação gravou**. Só vira sucesso se o registro estiver lá e igual ao que foi digitado. Tudo aparece num dashboard web.

## Instalar

Precisa de Python 3.10 ou mais novo, com Tkinter (no Windows já vem junto; no Linux: `sudo apt install python3-tk`).

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

## Rodar

```bash
python run.py
```

Abre em http://127.0.0.1:8000 (a documentação da API fica em `/docs`).

- O banco SQLite e os CSVs ficam em `data/`. Pra trocar: `PLATAFORMA_DATA_DIR`.
- Os fluxos ficam em `workflows/`. Pra trocar: `PLATAFORMA_WORKFLOWS_DIR`.
- Se o Python da plataforma não tiver Tkinter, use outro: `PLATAFORMA_DEMO_PYTHON=caminho\do\python`.
- Se o navegador do portal não for achado: `PLATAFORMA_BROWSER=caminho\do\navegador`.

**Modo real:** o PyAutoGUI assume o mouse e o teclado. Não mexa no computador enquanto roda. Se jogar o mouse num canto da tela, a automação para (fail-safe). Pra desligar o fail-safe: `PLATAFORMA_FAILSAFE=0`.

Não tem login. Use só na sua máquina (ele só escuta em 127.0.0.1).

## Testes

```bash
python -m pytest                              # os 52 testes, sem tela
python -m pytest tests/test_plataforma.py     # só os casos CT01 a CT10 do artigo
```

Cobertura só dos CT01 a CT10 (cerca de 80%):

```bash
coverage run --source=app -m pytest tests/test_plataforma.py
coverage report
```

Os testes que abrem a tela de verdade têm a marca `gui` e precisam de tela:

```bash
python -m pytest -m gui
# Linux sem tela: xvfb-run -a -s "-screen 0 1280x800x24" python -m pytest -m gui
```

No Windows, o `validar_windows.bat` roda tudo de uma vez e salva os resultados em `relatorio_validacao\`.

## Telas

- `/processes`: lista de processos, botões *Executar Simulação* e *Executar Modo Real* e o registro da execução em tempo real.
- `/`: dashboard com total de execuções, taxa de sucesso, taxa de verificação, tempo médio, gráfico de duração, recomendação, histórico e botão de exportar CSV.

## Experimento com execução real

```bash
python scripts/run_real_experiment.py
```

Faz 10 cadastros reais com dados fictícios e salva em `data/experimento/`:
`execucoes_experimentais.csv`, `eventos_experimentais.csv` e `resumo_experimento.json` (média, mediana, mínimo, máximo e desvio-padrão).

Opções: `--runs N`, `--simulated`, `--no-failsafe`, `--workflow`, `--label-prefix`, `--data-dir`.

Os tempos mudam de máquina pra máquina. Use os números da sua execução.

## Extra: portal web fictício

Fora do experimento do artigo. É uma segunda aplicação pra mostrar que o motor serve pra mais de um sistema: um portal web inventado, aberto no Chrome ou Edge. Ele tem validação nos campos, resposta lenta e bloqueio de envio duplicado, como os sistemas reais.

```bash
python scripts/run_real_experiment.py --workflow fluxo_cadastro_portal_web.json --label-prefix portal --data-dir data/experimento_portal
```

Os números do artigo vêm só da tela Tkinter.

## Como funciona

1. A execução nasce com status `RUNNING`.
2. O fluxo JSON é lido e validado inteiro antes de qualquer ação.
3. Cada etapa grava um evento.
4. A verificação exige **um** registro novo no CSV, igual à entrada. Se o fluxo não tiver `verify_output`, o motor coloca a verificação sozinho. Sem ela não existe sucesso.
5. O resultado fica como `SUCCESS` (verificado) ou `FAILURE` com o tipo: `FAILURE_WORKFLOW`, `FAILURE_STEP`, `FAILURE_VERIFICATION`, `FAILURE_UNEXPECTED` ou `FAILURE_INTERRUPTED`.

Ações do fluxo: `open_app`, `wait`, `focus_field`, `type_field`, `press_key`, `confirm`, `verify_output`.
Teclas aceitas: `tab`, `shift+tab`, `enter`, `esc`, `space`, `backspace`.

Outras regras:

- Só uma execução real por vez (a segunda recebe erro 409).
- Execução que ficou em `RUNNING` porque o servidor caiu vira `FAILURE_INTERRUPTED` quando ele volta.
- Os eventos guardam só o tamanho do que foi digitado, não o valor.
- No CSV exportado, célula que começa com `= + - @` é neutralizada.
- Os fluxos só são lidos de dentro de `workflows/`.
- A recomendação do dashboard é por regras fixas, sem IA.
- O verificador é uma peça separada (`app/services/verifier.py`). Pra outro sistema que não grava CSV, é só criar outro verificador (API, banco, OCR).

## Requisitos e testes

| Requisito | Onde está | Teste |
|---|---|---|
| RF01 Cadastrar e listar processos | `routes/web.py`, `routes/api.py` | CT02 |
| RF02 Execução simulada | `SimulatedDriver`, `engine.py` | CT03 |
| RF03 Execução real | `RealDriver`, `demo_app/cadastro_app.py` | CE01 a CE10, teste `gui` |
| RF04 Eventos por etapa | `models.Event`, `engine.py` | CT03 |
| RF05 Validar a saída gravada | `services/verifier.py` | CE01 a CE10, CT03 |
| RF06 Dashboard e indicadores | `services/metrics.py` | CT02, CT09 |
| RF07 Exportar CSV | `services/exporter.py` | CT04 |
| RF08 Fluxos inválidos ou ausentes | `services/workflow.py` | CT05, CT06, CT07, CT10 |

## Pastas

```
app/            a plataforma (FastAPI, SQLAlchemy, Jinja2)
  services/     fluxo, drivers, motor, verificador, registro ao vivo, métricas, exportação
demo_app/       a tela Tkinter que a automação controla
demo_portal/    o portal web fictício
workflows/      os fluxos em JSON
scripts/        experimento real, teste pelo HTTP e diagnóstico do ambiente
tests/          os testes
```

## Limitações

- Só uma aplicação-alvo, simples.
- Os campos são achados por coordenada. No portal web, isso depende de onde a janela do navegador está.
- Só digita caracteres ASCII.
- Sem login, sem fila de execuções e sem captura de tela como prova.
