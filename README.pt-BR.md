# EcoSimpy

> Motor ABM para simulação econômica em Python

[English](https://github.com/sergiolmrivero/EcoSimpy/blob/main/README.md) | **Português** · [Referência da API](https://github.com/sergiolmrivero/EcoSimpy/blob/main/docs/api.pt-BR.md)

[![PyPI](https://img.shields.io/pypi/v/EcoSimpy)](https://pypi.org/project/EcoSimpy/)
![Python](https://img.shields.io/badge/python-%3E%3D3.13-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-GPL--3.0-green)
![Status](https://img.shields.io/badge/status-alfa-orange)

**Bibliotecas:**
[![NumPy](https://img.shields.io/badge/NumPy-013243?logo=numpy&logoColor=white)](https://numpy.org/)
[![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![PyArrow](https://img.shields.io/badge/PyArrow-D22128?logo=apache&logoColor=white)](https://arrow.apache.org/docs/python/)
[![tqdm](https://img.shields.io/badge/tqdm-FFC107)](https://tqdm.github.io/)

O EcoSimpy executa, em lote, **simulações baseadas em agentes (ABM)**. Um modelo
é descrito em arquivos JSON e implementado em dois módulos do usuário
(`agents.py` e `spaces.py`). O motor cria os agentes e os espaços, executa os
cenários passo a passo e grava as variáveis observadas em arquivos **parquet**.

---

## Conteúdo

- [Instalação](#instalação)
- [Aplicação de simulação](#aplicação-de-simulação)
- [Executando uma simulação](#executando-uma-simulação)
- [Fluxo de execução](#fluxo-de-execução)
- [Módulos](#módulos)
- [Testes](#testes)
- [Publicação de versões](#publicação-de-versões)
- [Licença](#licença)
- [Referência da API](https://github.com/sergiolmrivero/EcoSimpy/blob/main/docs/api.pt-BR.md)

---

## Instalação

```bash
pip install EcoSimpy
```

Requer **Python ≥ 3.13**.

---

## Aplicação de simulação

Uma simulação é um diretório (a *app*) com a seguinte estrutura:

```text
app/
├── config.json               # caminhos da app (gere-o com make_config_json)
├── agents.py                 # classes de agentes (subclasses de DiscreteEventAgent, ...)
├── spaces.py                 # classes de espaços (subclasses de Space)
├── models/
│   └── model.json            # nome da simulação, schedule, espaços e populações de agentes
├── scenarios/
│   └── scenarios.json        # parâmetros e variáveis do cenário, dos espaços e dos agentes
└── runs/                     # arquivos de observação (parquet) das execuções
```

**Observação:** as classes são localizadas pelo nome: o `agent_type` em
`model.json` é uma classe de `agents.py`, e o `space_type` é uma classe de
`spaces.py`.

`model.json` e `scenarios.json` aceitam dois formatos; ambos são normalizados
para o novo formato quando lidos:

| Formato    | Estrutura                    |
|------------|------------------------------|
| **Antigo** | listas                       |
| **Novo**   | dicionários indexados por nome |

As variáveis estocásticas descrevem sua distribuição pelo nome e pelos
parâmetros (`{"distribution": "lognormal", "parameters": {"mean": 1.6, "sigma": 0.05}}`).
Expressões como `"np.random.lognormal(1.6, 0.05)"` continuam funcionando, e
`utils/convert_var_dist.py scenarios.json -o novo.json` (ou `--in-place`)
as converte, conferindo que cada conversão sorteia os mesmos valores.

---

## Executando uma simulação

```python
from EcoSimpy import Simulation, make_config_json

make_config_json("caminho/da/app")  # uma vez; grava caminho/da/app/config.json
sim = Simulation("caminho/da/app")  # lê config, modelo e cenários
sim.execute_simulation()            # initialize_simulation() + run_simulation()
```

Com `reset_each_run` verdadeiro, as execuções podem rodar em processos:
`sim.execute_simulation(parallel_runs=4)` (ou `"parallel_runs": 4` em
`simulation_parameters`) dá os mesmos arquivos de observação da execução
serial com a mesma semente. O script deve proteger o seu código com
`if __name__ == "__main__":`. Veja
[Execuções em paralelo](docs/api.pt-BR.md#execuções-em-paralelo).

---

## Fluxo de execução

### 1. `initialize_simulation()`

Cria os componentes da simulação, nesta ordem:

1. definições dos observadores
2. schedule
3. cenários
4. espaços
5. agentes
6. observadores

**Importante:** só são criados os tipos de agente que têm variáveis em
`agents_init` (primeiro cenário).

### 2. `run_simulation()`

Executa cada cenário:

- as variáveis dos **espaços** e dos **agentes** são inicializadas;
- o schedule executa `no_of_runs` execuções de `no_of_steps` passos;
- em **cada passo**:
  1. cada agente age — `dev_step`: `step()` e seus observadores;
  2. cada espaço é atualizado — `dev_update`: `update()` e seus observadores.

Ao final, os observadores fecham seus arquivos.

---

## Módulos

A API completa (classes, métodos, parâmetros e formatos dos arquivos) está na
[Referência da API](https://github.com/sergiolmrivero/EcoSimpy/blob/main/docs/api.pt-BR.md).

| Módulo | Descrição |
| ------ | --------- |
| **`simulation`** | `Simulation`: lê `config.json`, `model.json` e `scenarios.json`, cria todos os componentes, executa os cenários e mantém os agentes por nome, por tipo e por papel (`agents_of_type`, `agents_of_role`, `enter_simulation`, `exit_simulation`, `mixed_agents`, `mixed_spaces`, ...). |
| **`schedule`** | `Schedule` (interface) e suas implementações: `MixedSchedule` (agentes e espaços em ordem aleatória a cada passo) e `EventSchedule` (eventos discretos numa fila de prioridade; roda os modelos do `MixedSchedule` sem mudanças, por meio de ticks de passo). `ScheduleCreator` constrói o schedule de `model.json`. |
| **`scenario`** | `Scenario`: parâmetros (`no_of_runs`, `no_of_steps`, `step_unit`, `step_interval`, `reset_each_run` e quaisquer outros) e variáveis de um cenário. Inicializa as variáveis dos espaços (`spaces_init`, por nome ou tipo de espaço) e as variáveis dos agentes (`agents_init`, por tipo de agente) e executa as execuções. `ScenarioCreator` constrói os cenários de `scenarios.json`. |
| **`agent`** | `Agent` (nome, tipo, papel, espaços, estado de vida, variáveis), `DiscreteEventAgent` (age uma vez por passo e informa os observadores de seu tipo e papel) e `EventAgent` (age por meio de eventos que agenda: `on_start`, `schedule`, `schedule_at`). `AgentPopulationCreator` cria as populações de `model.json`, agrupadas por `agent_type` e `agent_role`; `AgentCreator` cria um único agente. |
| **`space`** | `Space`: onde os agentes interagem (entrada, saída, atualização, variáveis e observadores). `SpaceCreator` constrói os espaços de `model.json`. |
| **`event`** | `Event`: uma ação agendada (`time`, `priority`, `action`, `agent`, `args`, `kwargs`), ordenada por tempo e prioridade, com um `event_id` único; pode ser cancelada, desativada e executada. |
| **`entityVars`** | `EntityVar`: definição de uma variável, determinística (`var_value`) ou estocástica (`var_dist`). Uma distribuição é descrita pelo nome e pelos parâmetros, p. ex. `{"distribution": "lognormal", "parameters": {"mean": 1.6, "sigma": 0.05}}`, e sorteada por `probDistributions` sem avaliar código; o formato antigo, uma expressão avaliada com numpy como `np` (p. ex. `"np.random.uniform(0, 1)"`), continua aceito. `EntityVarsCreator` cria as variáveis de um cenário para cada tipo de entidade. |
| **`probDistributions`** | As distribuições de `var_dist` como funções, com os nomes de parâmetros de `np.random`: `normal`, `uniform`, `lognormal`, `exponential`, `beta`, `gamma`, `triangular`, `bernoulli`, `binomial`, `poisson`, `randint`, `choice`, `multinomial`. `generate_value(var_dist)` sorteia um valor; os parâmetros podem vir por nome (dict) ou por posição (lista). |
| **`observer`** | `Observer`: registra as variáveis observadas dos agentes de um tipo e papel, ou de um espaço, em um arquivo parquet comprimido com zstd (`runs/<simulation>_<observer>_<time>.parquet`), gravado em blocos durante a simulação. `ObserverCreator` constrói os observadores: um por `agent_type` + `agent_role` e um por espaço com `has_observer: true`; as variáveis observadas são as que têm `observed: true` em `scenarios.json`. |
| **`modelFormat`** | Normalização de `model.json` (schedule, espaços, agentes e parâmetros da simulação) para o formato de dicionário; papel padrão dos agentes (`DEFAULT_ROLE`) e agrupamento dos agentes por tipo e papel. |
| **`scenarioFormat`** | Normalização de `scenarios.json` (parâmetros e variáveis de cenários, espaços e agentes) para o formato de dicionário. |
| **`make_config_json`** | `make_config_json` e `generate_config_file`: gravam o `config.json` de uma app (caminhos de `runs`, `results`, `analisys`, `models` e `scenarios`). |

---

## Testes

A partir da raiz do repositório:

```bash
pytest
```

---

## Publicação de versões

As versões são publicadas no PyPI pelo GitHub Actions ([`.github/workflows/publish.yml`](.github/workflows/publish.yml)) com Trusted Publishing, de modo que nenhum token de API fica armazenado.

1. Aumente o `__version__` em `src/EcoSimpy/__init__.py` (o único lugar onde a versão é definida; o `pyproject.toml` a lê de lá).
2. Faça commit e push na `main`.
3. Rode `utils/release.sh`: ele verifica o repositório e envia a tag `vX.Y.Z`.
4. O workflow roda os testes, confere se a tag corresponde ao `__version__`, gera o sdist e o wheel e os envia ao PyPI.

Rodar o workflow manualmente (Actions → Publish → Run workflow) publica no TestPyPI.

Configuração única:

- No PyPI, projeto EcoSimpy → *Manage* → *Publishing* → adicione um trusted publisher do GitHub: owner `sergiolmrivero`, repositório `EcoSimpy`, workflow `publish.yml`, environment `pypi`. Faça o mesmo no TestPyPI com o environment `testpypi`.
- No GitHub, *Settings* → *Environments*: crie `pypi` e `testpypi` (opcionalmente exigindo revisores para `pypi`).

`utils/upload_new_version.sh` continua disponível como alternativa manual, que publica com um token de API.

---

## Licença

Distribuído sob a licença **GPL-3.0**. Veja [LICENSE](LICENSE).
