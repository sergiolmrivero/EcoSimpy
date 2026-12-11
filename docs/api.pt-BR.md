# Referência da API do EcoSimpy

[English](api.md) | **Português**

Esta referência descreve a API pública do EcoSimpy **0.3.0**. Os itens
marcados **(novo na 0.3.0)** ou **(novo na 0.2.0)** não existiam nas versões
anteriores.

## Conteúdo

- [Visão geral](#visão-geral)
  - [Ciclo de vida da simulação](#ciclo-de-vida-da-simulação)
  - [Convenções](#convenções)
- [Arquivos da aplicação](#arquivos-da-aplicação)
  - [config.json](#configjson)
  - [model.json](#modeljson)
  - [scenarios.json](#scenariosjson)
  - [Definição de variável](#definição-de-variável)
- [Escrevendo um modelo](#escrevendo-um-modelo)
- [Arquivos de observação](#arquivos-de-observação)
- [Referência dos módulos](#referência-dos-módulos)
  - [EcoSimpy (pacote)](#ecosimpy-pacote)
  - [simulation](#simulation)
  - [schedule](#schedule)
  - [scenario](#scenario)
  - [agent](#agent)
  - [space](#space)
  - [event](#event)
  - [entityVars](#entityvars)
  - [probDistributions](#probdistributions)
  - [observer](#observer)
  - [modelFormat](#modelformat)
  - [scenarioFormat](#scenarioformat)
  - [make_config_json](#make_config_json)

---

## Visão geral

O EcoSimpy executa, em lote, simulações baseadas em agentes. O motor lê um
diretório de *aplicação*, monta os componentes do modelo e executa cada
cenário. As variáveis observadas são gravadas em arquivos parquet.

```python
from EcoSimpy import Simulation, make_config_json

make_config_json("caminho/da/app")  # uma vez: grava caminho/da/app/config.json
sim = Simulation("caminho/da/app")  # lê config.json, model.json, scenarios.json
sim.execute_simulation()            # initialize_simulation() + run_simulation()
```

A aplicação fornece dois módulos Python:

| Módulo | Conteúdo |
| ------ | -------- |
| `agents.py` | Uma classe para cada `agent_type` do `model.json`, subclasse de `DiscreteEventAgent` (ou de `Agent`). |
| `spaces.py` | Uma classe para cada `space_type` do `model.json`, subclasse de `Space`. |

### Ciclo de vida da simulação

1. **`Simulation(app_dir)`** lê `config.json`, `model.json` e
   `scenarios.json` e os normaliza para o formato de dicionários. Apaga os
   arquivos `.csv` e `.parquet` antigos de `runs/` (`clean_run=True`) e
   coloca o diretório da app no `sys.path`, para que `agents` e `spaces`
   possam ser importados.
2. **`initialize_simulation()`** cria os componentes nesta ordem:
   definições dos observadores, schedule, cenários, espaços (com suas
   variáveis), agentes (com suas variáveis) e observadores. Espaços e
   agentes recebem as variáveis iniciais do **primeiro** cenário.
3. **`run_simulation()`** executa cada cenário, na ordem do arquivo.
   - `pre_scenario()` define os parâmetros e as variáveis do cenário e
     sorteia as variáveis dos espaços e dos agentes.
   - Em seguida o cenário faz `no_of_runs` execuções. Antes de cada execução,
     as variáveis dos agentes (e, com `reset_spaces_each_run`, as dos
     espaços) são sorteadas de novo quando `reset_each_run` é verdadeiro.
     Com uma semente, os geradores aleatórios são iniciados de novo no
     começo de cada cenário e de cada execução (`Simulation.seed_run`).
   - Com `run_simulation(parallel_runs=N)`, as execuções rodam em `N`
     processos (veja [Execuções em paralelo](#execuções-em-paralelo)).
   - Em cada execução o schedule faz `no_of_steps` passos (a partir de `0`,
     de `step_interval` em `step_interval`).
   - Em cada passo, cada agente chama `dev_step(passo)`, que executa `step()`
     e registra a observação do agente. Depois, cada espaço chama
     `dev_update(passo)`, que executa `update()` e registra a observação do
     espaço.
4. **`post_simulation()`** fecha os observadores, que gravam suas últimas
   linhas.

### Convenções

- **Dois formatos de arquivo.** `model.json` e `scenarios.json` aceitam um
  formato antigo (listas de definições) e um novo (dicionários indexados por
  nome). Toda leitura normaliza para o formato novo, e as funções de
  normalização são idempotentes.
- **As classes são localizadas pelo nome.** `agent_type` é uma classe de
  `agents.py` e `space_type` uma classe de `spaces.py`. `schedule_type`,
  `scenario_type` e `observer_type` são nomes de classes do próprio EcoSimpy.
- **Tipos de agente.** O motor só cria os tipos de agente que têm variáveis
  em `agents_init` do primeiro cenário.
- **Papéis.** Cada população de agentes tem um papel (`agent_role`). Quando
  não é informado, é `DEFAULT_ROLE` (`"default"`). Agentes e observadores
  são guardados por tipo e por papel.
- **Itens inexistentes.** A maioria das buscas que não encontram nada (um tipo
  de agente, uma variável ou um espaço desconhecido) imprime uma mensagem
  terminada com o nome do módulo, como `(simulation.py)`, e devolve `None` ou
  `{}` em vez de lançar exceção. As exceções estão indicadas abaixo.

---

## Arquivos da aplicação

```text
app/
├── config.json               # caminhos da app (gravado por make_config_json)
├── agents.py                 # classes de agentes
├── spaces.py                 # classes de espaços
├── models/model.json         # simulação, schedule, espaços e populações de agentes
├── scenarios/scenarios.json  # parâmetros e variáveis de cada cenário
└── runs/                     # arquivos de observação (parquet)
```

### config.json

O arquivo é gravado por [`make_config_json`](#make_config_json). Todos os
caminhos são absolutos. Os caminhos de diretório terminam com o separador,
porque o motor os junta aos nomes de arquivo por concatenação de strings.

```json
{
  "Description": "Configuration file for EcoSimpy simulation",
  "License": "GPL-3.0",
  "paths": {
    "app": "/home/usuario/app",
    "runs": "/home/usuario/app/runs/",
    "results": "/home/usuario/app/results/",
    "analisys": "/home/usuario/app/analisys/",
    "models": "/home/usuario/app/models/",
    "scenarios": "/home/usuario/app/scenarios/"
  }
}
```

| Chave | Uso |
| ----- | --- |
| `paths.app` | Incluído no `sys.path`; contém `agents.py` e `spaces.py`. |
| `paths.models` | Diretório do `model.json`. |
| `paths.scenarios` | Diretório do `scenarios.json`. |
| `paths.runs` | Diretório dos arquivos de observação. |
| `paths.results`, `paths.analisys` | Gravados para uso da própria aplicação; o motor não os lê. |

### model.json

Formato novo:

```json
{
  "simulation_name": "KlSch",
  "model_name": "Kaldor_Schumpeter",
  "simulation_parameters": {},
  "schedule": {"MyMxSchd": {"schedule_type": "MixedSchedule"}},
  "spaces": {
    "Market": {"space_type": "Market", "has_observer": true}
  },
  "agents": {
    "Firm": {
      "agent_type": "Firm",
      "agent_role": "producer",
      "agent_spaces": {"Market": true},
      "no_of_agents": 100,
      "has_observer": true
    }
  }
}
```

| Chave | Tipo | Descrição |
| ----- | ---- | --------- |
| `simulation_name` | str | Nome da simulação. Aparece nos nomes dos arquivos de observação e na coluna `simulation`. |
| `model_name` | str | Nome do modelo (`Simulation.model_name`). |
| `simulation_parameters` | dict | Guardados em `Simulation.json_model_defs`. O motor usa só `seed` (int, opcional; veja `Simulation.seed`) e `parallel_runs` (int, opcional; veja `run_simulation`). No formato antigo é uma lista de `{"parameter_name", "parameter_value"}`. |
| `schedule` | dict | `{schedule_name: {"schedule_type": ...}}`. `schedule_type` é `MixedSchedule` ou `EventSchedule`. As outras chaves são parâmetros do schedule (p. ex. `ticks`, `tie_break` do `EventSchedule`). Se houver vários, vale o último. |
| `spaces` | dict | `{space_name: definição}`. |
| `spaces.*.space_type` | str | Classe de `spaces.py`. O padrão é o nome do espaço. |
| `spaces.*.has_observer` | bool | Cria um observador para o espaço (padrão `false`). |
| `agents` | dict | `{agent_prefix: definição}`, uma entrada por população. |
| `agents.*.agent_type` | str | Classe de `agents.py`. O padrão é o prefixo. |
| `agents.*.agent_role` | str | Papel dos agentes da população. Padrão `"default"`. |
| `agents.*.agent_spaces` | dict \| list | Espaços em que os agentes entram: `{"Market": true}` ou `["Market"]`. As entradas com `false` são ignoradas. |
| `agents.*.no_of_agents` | int | Tamanho da população. Os agentes se chamam `<agent_prefix>_<n>`, com `n` a partir de `0`. |
| `agents.*.has_observer` | bool | Cria um observador para os agentes deste tipo e papel (padrão `false`). |

No formato antigo, `schedule`, `spaces` e `agents` são listas, e cada item
traz seu nome (`schedule_name`, `space_name`, `agent_prefix`). A chave
`agents_classes` do formato antigo é ignorada.

### scenarios.json

Formato novo:

```json
{
  "scenarios": {
    "Scenario1": {
      "scenario_type": "Scenario",
      "scenario_parameters": {
        "no_of_runs": 3,
        "no_of_steps": 60,
        "step_unit": "step",
        "step_interval": 1,
        "reset_each_run": true
      },
      "scenario_variables": {
        "Scenario": {"omega": {"var_type": "deterministic", "var_value": 0.4}}
      },
      "spaces_init": {
        "Market": {"avg_price": {"var_value": 0.0, "observed": true}}
      },
      "agents_init": {
        "Firm": {
          "cash": {
            "var_type": "stochastic",
            "var_dist": {"distribution": "lognormal",
                         "parameters": {"mean": 6.36, "sigma": 0.05}},
            "observed": true
          }
        }
      }
    }
  }
}
```

| Chave | Descrição |
| ----- | --------- |
| `scenario_type` | Classe do cenário. Só existe `"Scenario"` (o padrão). |
| `scenario_parameters` | Cada parâmetro vira um atributo do `Scenario`. O motor lê `no_of_runs` (padrão `1`), `no_of_steps` (`10`), `step_unit` (`"step"`; com o `EventSchedule`, também `"time"`, tempo contínuo), `step_interval` (`1`), `reset_each_run` (`false`) e `reset_spaces_each_run` **(novo na 0.3.0)** (`false`: com `reset_each_run`, sorteia também as variáveis dos espaços a cada execução). Qualquer outro parâmetro também é definido. |
| `scenario_variables` | `{grupo: {var_name: definição}}`. Cada variável vira um atributo do `Scenario`; o nome do grupo (p. ex. `"Scenario"`) não é usado. |
| `spaces_init` | `{nome ou tipo do espaço: {var_name: definição}}`. A entrada pelo nome do espaço tem precedência sobre a entrada pelo tipo. |
| `agents_init` | `{agent_type: {var_name: definição}}`. Todos os agentes do tipo recebem as variáveis. Uma variável estocástica é sorteada separadamente para cada agente. |

No formato antigo, `scenarios` é uma lista cujos itens trazem
`scenario_name`; `scenario_parameters` é uma lista de
`{"parameter_name", "parameter_value"}`; e cada grupo de variáveis é uma
lista de definições, cada uma com seu `var_name`.

### Definição de variável

| Chave | Descrição |
| ----- | --------- |
| `var_type` | `"deterministic"` (padrão) ou `"stochastic"`. |
| `var_value` | Valor de uma variável determinística. |
| `var_dist` | Distribuição de uma variável estocástica. Veja abaixo. |
| `observed` | `true`: a variável é uma coluna do observador do tipo de agente ou do espaço. Padrão `false`. |
| `description` | Texto livre. O motor o ignora. |
| `var_name` | Só no formato antigo: o nome da variável. |

Um `var_dist` tem uma de duas formas:

- **Descrição** **(novo na 0.2.0)**: um dicionário
  `{"distribution": <nome>, "parameters": <dict ou lista>}`. O valor é
  sorteado por uma função de [`probDistributions`](#probdistributions), sem
  avaliar código:

  ```json
  {"distribution": "lognormal", "parameters": {"mean": 1.608, "sigma": 0.05}}
  {"distribution": "uniform", "parameters": [0, 1]}
  {"distribution": "bernoulli", "parameters": {"p": 0.08}}
  ```

- **Expressão** (formato antigo): uma expressão Python avaliada com `eval`,
  com o numpy disponível como `np`, p. ex. `"np.random.uniform(0, 1)"`. Use
  apenas com arquivos confiáveis. O `utils/convert_var_dist.py` converte
  expressões em descrições.

As duas formas sorteiam com o gerador global do numpy (`np.random`), então
`np.random.seed(...)` (ou uma `seed` da simulação) torna as variáveis reproduzíveis. Com a mesma semente,
as duas formas dão os mesmos valores.

---

## Escrevendo um modelo

O motor cria as classes de agentes com
`ClasseDoAgente(simulation, scenario, agent_number, agent_def)`. Se você
sobrescrever o `__init__`, mantenha essa assinatura e chame
`super().__init__`. As classes de espaços são criadas com
`ClasseDoEspaco(simulation, name)`.

```python
# agents.py
from EcoSimpy import DiscreteEventAgent


class Firm(DiscreteEventAgent):
    def step(self):
        # as variáveis de agents_init são atributos do agente
        market = self.get_a_space("Market")
        omega = self.active_scenario.omega          # variável do cenário
        self.cash = self.cash * (1 + omega * market.avg_price)
```

```python
# spaces.py
from EcoSimpy import Space


class Market(Space):
    def update(self):
        # self.agents: {agent_name: agente} dos agentes neste espaço
        prices = [agent.cash for agent in self.agents.values()]
        self.avg_price = sum(prices) / len(prices) if prices else 0.0
```

O que um agente pode usar:

| Atributo ou método | Significado |
| ------------------ | ----------- |
| `self.name`, `self.type`, `self.role` | Nome (`<prefixo>_<n>`), nome da classe e papel. |
| `self.simulation` (apelido `self.model`) | A `Simulation`, para chegar a outros agentes (`agents_of_type`, `agents_of_role`) e aos espaços (`simulation.spaces`). |
| `self.active_scenario` | O `Scenario` em execução. Seus parâmetros e variáveis são atributos. |
| `self.spaces` | `{space_name: espaço}` dos espaços em que o agente está. |
| `self.my_step` | Passo atual (`DiscreteEventAgent`). |
| `self.set_dead()` | Retira o agente da simulação. |

---

## Arquivos de observação

Há um observador para cada tipo e papel de agente com `has_observer: true` em
pelo menos uma de suas populações. Há também um observador para cada espaço
com `has_observer: true`.

| Observador | Nome | Registra |
| ---------- | ---- | -------- |
| Agentes do papel padrão | `<agent_type>_obs1` | Uma linha por agente, depois do `step()` do agente. |
| Agentes de outro papel | `<agent_type>_<agent_role>_obs1` | Idem. |
| Espaço | `<space_name>_obs1` | Uma linha por passo, depois do `update()` do espaço. |

As variáveis observadas são as que têm `observed: true` no primeiro cenário.
Cada observador grava
`runs/<simulation_name>_<nome_do_observador>_<AAAA-MM-DDTHH_MM>.parquet`, um
arquivo comprimido com zstd e gravado em blocos de
`Observer.DEFAULT_FLUSH_ROWS` (100 000) linhas durante a simulação.

| Coluna | Tipo | Conteúdo |
| ------ | ---- | -------- |
| `simulation` | string | `simulation_name`. |
| `observer` | string | Nome do observador. |
| `scenario` | string | Nome do cenário. |
| `run` | int64 | Número da execução, a partir de `0`. |
| `step` | int64 | Passo. |
| `sim_time` | float64 | Tempo de simulação (`EventSchedule.now`) da observação. Só com o `EventSchedule`. **(novo na 0.3.0)** |
| `time` | string | Hora real da observação (ISO, minutos). |
| `agent_name` / `space_name` | string | Entidade observada. |
| `agent_role` | string | Só nos observadores de agentes. |
| *uma coluna por variável observada* | float64 para números; outros tipos como vierem | Uma variável que a entidade não tem fica nula. |

```python
import pandas as pd
df = pd.read_parquet("runs/KlSch_Firm_obs1_2026-12-11T10_30.parquet",
                     columns=["scenario", "run", "step", "agent_name", "cash"])
```

---

## Referência dos módulos

### EcoSimpy (pacote)

Nomes que podem ser importados diretamente de `EcoSimpy`:

| Nome | Definido em |
| ---- | ----------- |
| `Simulation` | [simulation](#simulation) |
| `Schedule`, `EventSchedule`, `MixedSchedule`, `ScheduleCreator` | [schedule](#schedule) |
| `Scenario`, `ScenarioCreator` | [scenario](#scenario) |
| `Agent`, `DiscreteEventAgent`, `EventAgent`, `AgentPopulationCreator`, `AgentCreator` | [agent](#agent) |
| `Space`, `SpaceCreator` | [space](#space) |
| `Event` | [event](#event) |
| `EntityVarsCreator`, `EntityVar` | [entityVars](#entityvars) |
| `normalize_scenarios_defs`, `normalize_scenarios` | [scenarioFormat](#scenarioformat) |
| `normalize_model_defs`, `DEFAULT_ROLE` | [modelFormat](#modelformat) |
| `Observer`, `ObserverCreator` | [observer](#observer) |
| `make_config_json`, `generate_config_file` | [make_config_json](#make_config_json) |

Metadados: `__title__` (`"EcoSimpy"`), `__version__`, `__license__`
(`"GPL-3.0"`), `__copyright__`.

Os demais módulos são importados como `from EcoSimpy import probDistributions`
ou `from EcoSimpy.modelFormat import normalize_agents`.

---

### simulation

#### `class Simulation(app_dir, config_file="config.json", model_file="model.json", scenarios_file="scenarios.json", clean_run=True, seed=None)`

Uma simulação em lote. Lê os arquivos da aplicação, cria e guarda todos os
componentes e executa os cenários.

**Parâmetros**

| Nome | Tipo | Padrão | Descrição |
| ---- | ---- | ------ | --------- |
| `app_dir` | str | | Diretório da aplicação, onde está o `config_file`. No Windows ele é juntado ao `config_file` sem separador, então termine-o com `\`. |
| `config_file` | str | `"config.json"` | Nome do arquivo de configuração. |
| `model_file` | str | `"model.json"` | Nome do arquivo do modelo, em `paths.models`. |
| `scenarios_file` | str | `"scenarios.json"` | Nome do arquivo de cenários, em `paths.scenarios`. |
| `clean_run` | bool | `True` | Apaga os arquivos `.csv` e `.parquet` de `paths.runs` antes de executar. |
| `seed` | int | `None` | Semente aleatória. Quando `None`, usa a `seed` de `simulation_parameters` (model.json), se houver. **(novo na 0.3.0)** |

**Exceções:** `FileNotFoundError` se um arquivo não existe;
`json.JSONDecodeError` se um arquivo não é JSON válido; `KeyError` se falta
um caminho no `config.json`.

**Atributos definidos pelo construtor**

| Atributo | Descrição |
| -------- | --------- |
| `simulation_config` | Conteúdo do `config.json`. |
| `json_model_defs`, `json_scenarios_defs` | Modelo e cenários, normalizados para o formato de dicionários. |
| `path_to_app`, `path_to_simulation`, `path_to_scenarios`, `path_to_runs` | Caminhos do `config.json` (`path_to_simulation` é `paths.models`). |
| `model_file`, `scenarios_file` | Caminhos completos dos arquivos do modelo e dos cenários. |
| `seed`, `random`, `seeded` | A semente e o `random.Random` iniciado com ela, usados para embaralhar agentes e espaços em `mixed_agents` e `mixed_spaces`. Com uma semente (argumento ou `simulation_parameters`), `random` e `np.random` também são iniciados, e a mesma semente dá a mesma simulação (`seeded` é `True`); eles são iniciados de novo no começo de cada cenário e execução (`seed_run`). Sem ela, a semente é `time.time()` e os geradores globais não são tocados. `set_seed(seed)` a altera. |
| `init_args` | `app_dir`, `config_file`, `model_file` e `scenarios_file` dados ao construtor (usados para criar a simulação de novo nos processos das execuções em paralelo). **(novo na 0.3.0)** |
| `active_scenario` | `Scenario` em execução (`None` até `create_scenarios`). |

**Atributos definidos por `initialize_simulation`**

| Atributo | Descrição |
| -------- | --------- |
| `name`, `model_name` | `simulation_name` e `model_name` do `model.json`. |
| `schedule` | O `Schedule`. |
| `scenarios` | `{scenario_name: Scenario}`. |
| `spaces` | `{space_name: Space}`. |
| `agents` | `{agent_name: agente}` dos agentes na simulação. |
| `agents_by_type` | `{agent_type: {agent_name: agente}}`. |
| `agents_by_role` | `{agent_type: {agent_role: {agent_name: agente}}}`. |
| `observers` | `{nome_do_observador: Observer}`. |
| `agent_observers`, `space_observers` | Observadores de agentes e de espaços. |
| `observers_by_agent` | `{agent_type: {nome_do_observador: Observer}}`. |
| `observers_by_role` | `{agent_type: {agent_role: {nome_do_observador: Observer}}}`. |
| `observers_by_space` | `{space_name: {nome_do_observador: Observer}}`. |
| `agents_init_dict`, `spaces_init` | `agents_init` e `spaces_init` do primeiro cenário. |

##### Execução

| Método | Descrição |
| ------ | --------- |
| `execute_simulation(parallel_runs=None)` | `initialize_simulation()` seguido de `run_simulation(parallel_runs)`. **(novo na 0.3.0)** |
| `initialize_simulation()` | Cria as definições dos observadores, o schedule, os cenários, os espaços, os agentes e os observadores. Lança `ValueError` se o modelo ou os cenários não foram carregados, ou se não há cenário. Lança `ModuleNotFoundError` se falta `agents.py` ou `spaces.py`, e `AttributeError` se um `agent_type` ou `space_type` não é classe deles. |
| `run_simulation(parallel_runs=None)` | `pre_simulation()`, depois `execute_scenario()` de cada cenário, depois `post_simulation()`. `parallel_runs` (padrão: `simulation_parameters.parallel_runs`, senão `1`): com `N > 1`, as execuções rodam em `N` processos (veja [Execuções em paralelo](#execuções-em-paralelo)). Levanta `ValueError` se não for um int positivo. **(novo na 0.3.0)** |
| `seed_run(scenario_name, run_nr=None)` | Com semente, inicia `random`, `np.random` e o `random` da simulação com uma semente derivada da semente, do cenário e da execução (`run_nr=None`: o começo do cenário) e a devolve; sem semente, não faz nada e devolve `None`. Chamado pelo `Scenario` no começo de cada cenário e execução, para que uma execução sorteie os mesmos números qualquer que seja a execução anterior (e em qualquer processo). **(novo na 0.3.0)** |
| `runs_are_independent(scenario)` | Estático. `True` se as execuções do cenário podem rodar em outros processos: `reset_each_run` é verdadeiro ou há uma só execução. **(novo na 0.3.0)** |
| `pre_simulation()` | Gancho executado antes do primeiro cenário. Não faz nada; sobrescreva-o numa subclasse. |
| `post_simulation()` | Fecha todos os observadores e imprime o arquivo que cada um gravou. Uma subclasse que o sobrescreva deve chamar `super().post_simulation()`. |

##### Execuções em paralelo

**(novo na 0.3.0)** `run_simulation(parallel_runs=N)` com `N > 1` executa as execuções em `N`
processos (`concurrent.futures.ProcessPoolExecutor`, método de início
`"spawn"`). Cada tarefa é uma execução `(cenário, run_nr)`: o processo cria
a sua própria `Simulation` (mesmos arquivos, `clean_run=False`, mesma
semente), chama `initialize_simulation()`, `pre_simulation()`, o
`pre_scenario()` do cenário, `execute_run(run_nr)`, `post_scenario()` e
`post_simulation()`; os seus observadores gravam num diretório temporário
em `runs/`. O processo principal então acrescenta os arquivos, na ordem dos
cenários e das execuções, aos seus próprios observadores
(`Observer.append_file`), de modo que cada observador grava um arquivo, com
o mesmo nome e as mesmas linhas de uma execução serial com a mesma semente
(exceto a coluna de relógio `time`). O diretório temporário é apagado no
final, também em caso de erro.

- Execuções que dependem umas das outras (`reset_each_run` falso e mais de
  uma execução) rodam em série, no processo principal, com uma mensagem.
- Sem semente, uma semente é sorteada e impressa, para que a simulação
  possa ser repetida.
- Um erro numa execução é levantado no processo principal, com uma nota que
  diz o cenário e a execução; as execuções não iniciadas são canceladas.
- As mensagens e barras de progresso dos processos são descartadas.
- **O script que roda a simulação deve proteger o seu código com
  `if __name__ == "__main__":`**: cada processo o importa de novo ("spawn").
- Cada execução começa do estado de uma simulação nova. Numa execução
  serial, o que não é variável do cenário (atributos definidos no
  `__init__`, históricos, as variáveis dos espaços sem
  `reset_spaces_each_run`, o estado das variáveis do cenário) passa de uma
  execução para a seguinte; as execuções em paralelo não o veem, e um
  modelo assim dá outros resultados (estatisticamente equivalentes). Para
  ter os mesmos resultados, reinicie esse estado no `pre_run` ou guarde-o
  em variáveis.
- `pre_simulation` e `post_simulation` também rodam em cada processo.

##### Agentes

| Método | Devolve | Descrição |
| ------ | ------- | --------- |
| `agents_of_type(agent_type)` | dict | `{agent_name: agente}` do tipo; `{}` e uma mensagem se o tipo não existe. |
| `agents_of_role(agent_type, agent_role=DEFAULT_ROLE)` | dict | `{agent_name: agente}` do tipo e papel; `{}` e uma mensagem se não existe. |
| `agents_roles(agent_type)` | list | Papéis dos agentes do tipo. |
| `agents_number()` / `no_of_agents()` | int | Número de agentes na simulação. |
| `agents_of_type_number(agent_type)` | int | Número de agentes do tipo. Lança `KeyError` se o tipo não existe. |
| `check_agent_type(agent_type)` | bool | Se o tipo tem agentes. |
| `mixed_agents()` | gerador | Os agentes em ordem aleatória (`self.random`). Um agente retirado durante a iteração é pulado. |
| `enter_simulation(agent_name, agent)` | | Inclui o agente em `agents`, `agents_by_type` e `agents_by_role`. Chamado por `Agent.__init__`. |
| `exit_simulation(agent_name)` | | Retira o agente dos três dicionários; imprime uma mensagem se ele não está lá. |
| `agent_rng(agent_name, scenario_name="", run_nr="")` | `numpy.random.Generator` | Um gerador derivado da semente (`seed_sequence`), do nome do agente, do cenário e da execução: os mesmos argumentos dão a mesma sequência. Usado por `Agent.rng`. **(novo na 0.3.0)** |

`enter_simulation`, `exit_simulation` (e `enter_model`, `exit_model`) são adiados para o fim do lote quando chamados na fase de decisão de um lote de duas fases (veja `EventSchedule`).
| `enter_model(agent_name, agent)` / `exit_model(agent_name)` | | Apelidos de `enter_simulation` / `exit_simulation`. |

##### Espaços

| Método | Devolve | Descrição |
| ------ | ------- | --------- |
| `mixed_spaces()` | gerador | Os espaços em ordem aleatória. |

##### Etapas de montagem (chamadas por `initialize_simulation`)

| Método | Descrição |
| ------ | --------- |
| `generate_observers_def()` | Monta e devolve `observers_def_list`: uma definição por tipo e papel de agente observado, mais os observadores dos espaços. |
| `generate_space_observers_def()` | Acrescenta uma definição por espaço com `has_observer`. |
| `agent_observer_name(agent_type, agent_role=DEFAULT_ROLE)` | *Estático.* Nome do observador: `<tipo>_obs1` ou `<tipo>_<papel>_obs1`. |
| `generate_agents_to_create()` | `agents_to_create`: os tipos de agente com variáveis em `agents_init`. |
| `create_schedule(schedule_def)` | Cria o `schedule` com `ScheduleCreator`. |
| `create_scenarios()` | Cria os `scenarios` com `ScenarioCreator` e define o primeiro como `active_scenario`. |
| `create_spaces()` | Cria os `spaces` com `SpaceCreator` e depois chama `create_spaces_vars()`. |
| `create_spaces_vars()` | Define as variáveis de cada espaço a partir de `spaces_init` (primeiro pelo nome, depois pelo tipo). |
| `create_agents()` | Cria as populações com `AgentPopulationCreator` e depois chama `create_agents_vars()`. Lança `RuntimeError` se o modelo não foi carregado. |
| `create_agents_vars()` | Define as variáveis de cada agente a partir de `agents_init`, sorteando um valor para cada agente. |
| `create_observers(observers_def, path_to_runs)` | Cria os observadores com `ObserverCreator` e preenche os atributos `observers*`. |

---

### schedule

#### `class Schedule(name, model)`

Classe base dos schedules.

| Parâmetro | Descrição |
| --------- | --------- |
| `name` | Nome do schedule (chave no `model.json`). |
| `model` | A `Simulation`. |

Atributos: `name`, `model`, `scenario_name`. As subclasses também definem
`run_nr` e `step`, que os observadores leem.

##### `execute(scenario_name, step_unit, step_interval, no_of_steps, run_nr)`

Executa uma execução de um cenário. Na classe base lança
`NotImplementedError`.

| Parâmetro | Descrição |
| --------- | --------- |
| `scenario_name` | Nome do cenário em execução. |
| `step_unit` | `"step"` (o `EventSchedule` também aceita `"time"`). Qualquer outro valor lança `Exception`. |
| `step_interval` | Incremento entre os passos. |
| `no_of_steps` | Os passos são `range(0, no_of_steps, step_interval)`. |
| `run_nr` | Número da execução. |

Uma barra de progresso (`tqdm`) mostra o cenário e a execução.

#### `class MixedSchedule(name, model)`

Em cada passo, todos os agentes agem em ordem aleatória
(`Simulation.mixed_agents`) e depois todos os espaços se atualizam em ordem
aleatória (`Simulation.mixed_spaces`). Agentes podem entrar ou sair da
simulação durante um passo.

- `get_step()`: devolve o passo atual.

#### `class EventSchedule(name, model, ticks=True, tie_break="fifo", sampling=True, execution="serial", max_workers=None, min_parallel_batch=None, check_parallel=False, check_mode="writes")` **(novo na 0.3.0)**

Um simulador de eventos discretos. Os eventos pendentes ficam numa fila de
prioridade e são executados na ordem de `time`, depois `priority` (menor
primeiro), depois a ordem de agendamento (`tie_break="fifo"`) ou uma ordem
aleatória sorteada com `Simulation.random` (`tie_break="random"`). `events`
é o dict `{event_id: Event}` dos eventos pendentes.

`execute(...)` executa os eventos com `time < no_of_steps`; os que sobram no
fim são descartados, e `now` volta a 0. Eventos agendados antes do
`execute` (entre execuções) são executados nela. Um evento cujo `agent` está
morto (`alive` falso) é ignorado.

**Passos e tempo.** Os passos (ticks) de uma execução ficam nos tempos
`k * step_interval < no_of_steps`, `k = 0, 1, ...`. Com `step_unit: "step"`
(`step_interval` deve ser um número inteiro) o passo do tick `k` é o seu
tempo, como no `MixedSchedule`. Com `step_unit: "time"` (tempo contínuo;
`step_interval` pode ser fracionário, p. ex. `0.25`) o passo é o índice `k`.
Os eventos podem ter qualquer tempo; `now` é o tempo atual e `step` o passo
do último tick até ele.

**Início de uma execução.** Depois de agendar os ticks e a amostragem, o
schedule chama `on_start(now)` de todo agente que o tem (`EventAgent`), na
ordem de `Simulation.agents`.

**Ticks** (`ticks`, padrão `true`). Em cada passo o schedule chama
`dev_step(step)` de todos os agentes (ordem aleatória, prioridade 0) e
depois `dev_update(step)` de todos os espaços (ordem aleatória, prioridade
100), como o `MixedSchedule`: um modelo feito para o `MixedSchedule` dá os
mesmos resultados (com a mesma semente). Eventos do usuário no tempo de um
passo rodam, pela prioridade, antes dos agentes (`< 0`), junto com eles
(`0`, na ordem de agendamento), entre agentes e espaços (`1`–`99`) ou depois
dos espaços (`> 100`).

**Amostragem** (`sampling`, padrão `true`). Em cada passo, depois de todos
os outros eventos daquele tempo, o schedule observa as entidades que os
ticks não observam: com ticks, os agentes com `sampled_observation`
verdadeiro (`EventAgent`); sem ticks, todos os agentes e espaços. Os
observadores de uma simulação com `EventSchedule` têm a coluna `sim_time`.

**Execução** (`execution`). `"serial"` (padrão) executa um evento de cada
vez. `"two_phase"` executa os *lotes* em duas fases. Um lote é o tick dos
agentes, ou um grupo de eventos com `parallel` verdadeiro no mesmo tempo e
prioridade. Primeiro cada item do lote decide, na ordem do lote (o tick dos
agentes chama `_dev_decide`, isto é, `step()` / `decide(now)`; um lote de
eventos executa as ações). Enquanto isso, os eventos agendados vão para um
buffer e as mudanças estruturais (`enter_simulation`, `exit_simulation`,
`set_dead`, `Space.enter`, `Space.exit`) são adiadas. Depois os eventos do
buffer são agendados (na ordem do lote), os commits rodam (`_dev_commit`:
`commit(now)` e a observação; num lote de eventos, `commit(now)` de cada
agente, uma vez) e as mudanças adiadas são aplicadas (na ordem do lote e,
dentro de um item, na ordem em que foram feitas). Um agente cuja classe sobrescreve `dev_step` roda o `dev_step`
inteiro na fase de decisão.

O contrato de um item do lote: na fase de decisão ele só *lê* o estado
compartilhado (espaços, outros agentes) e só *escreve* o próprio estado (e
sorteia com `agent.rng`). Um modelo que o segue dá os mesmos resultados em
qualquer ordem do lote, que é a condição para a execução paralela. Em
`"two_phase"` (e `"threads"`), um agente que morre no seu passo ainda age até
o fim do lote.

`"threads"` é o `"two_phase"` com a fase de decisão num pool de threads
(`concurrent.futures.ThreadPoolExecutor`, criado no início de cada execução e
fechado no fim, inclusive depois de um erro). Os itens de um lote são
divididos em `max_workers` blocos contíguos (padrão: o número de CPUs), uma
tarefa por bloco; um lote menor que `min_parallel_batch` (padrão 64) é
decidido na thread principal. Os eventos do buffer e as mudanças adiadas
ficam por item e são mesclados na ordem do lote, então o resultado não
depende da ordem em que as threads terminam: um modelo que segue o contrato
dá os mesmos resultados que com `"two_phase"` e `"serial"`. Os commits, a
observação, os ticks dos espaços e a amostragem rodam na thread principal; o
mesmo vale para os agentes cuja classe sobrescreve `dev_step` (eles observam
nele). Um erro numa thread é lançado na thread principal, com uma nota que
dá o nome do agente (o primeiro erro na ordem do lote). Na primeira execução
o schedule informa se o GIL está ativo (`gil_enabled()`): com o GIL, as
decisões em Python não rodam ao mesmo tempo, e as threads só compensam quando
o `step()` libera o GIL (E/S, algumas extensões em C); com um interpretador
free-threaded (`python3.13t` ou posterior) elas rodam em vários núcleos.

`check_parallel` (depuração, com `"two_phase"` ou `"threads"`) verifica o
contrato de duas fases dos lotes. `true` verifica todos os lotes; um inteiro
`N`, os `N` primeiros lotes de cada execução. Quando um lote viola o
contrato, emite um `ParallelOrderWarning` e registra `(now, step, achados)` em
`order_dependent`. Um lote verificado é decidido na thread principal, na
ordem do lote (também com `"threads"`), para que a verificação seja
determinística e um modelo que viola o contrato não tenha corrida nele. Há
dois modos (`check_mode`):

- `"writes"` (padrão; barato, não copia nem reexecuta nada). Durante a fase
  de decisão, registra: as atribuições feitas pelo agente de um item em
  *outro* agente, num espaço ou na simulação, com o autor
  (`"CG_3 wrote HH_12.unemployed"`; o `__setattr__` das classes deles é
  embrulhado enquanto o lote é decidido); os atributos dos espaços e da
  simulação que são redefinidos ou cujos contêineres (list, dict, set) mudam
  no lugar (`"Market.orders changed in place"`); e os sorteios nos geradores
  compartilhados `random`, `np.random` e `Simulation.random`. Não vê uma
  mudança dentro de um contêiner de outro agente (p. ex.
  `bank.loans.append(...)`) nem dentro de um array numpy.
- `"replay"` decide o lote de novo, na ordem inversa, a partir de uma cópia
  do estado anterior (o `__dict__` dos agentes do lote e dos espaços, com um
  único `copy.deepcopy`, e os geradores), compara os dois resultados e segue
  com o estado da ordem do lote. Acha qualquer dependência de ordem desse
  estado, mas copia o estado quatro vezes por lote e, depois dele, os agentes
  e espaços ficam com cópias dos objetos que referenciavam: use-o só em
  modelos pequenos cujo estado fica nos agentes e espaços.

| Membro | Descrição |
| ------ | --------- |
| `schedule_event(an_event)`, `collect_event(an_event)` | Põe um evento na fila. `ValueError` se o tempo dele é anterior a `now`. |
| `schedule_at(time, action, *args, priority=0, agent=None, parallel=False, tag=None, **kwargs)` | Cria e agenda um `Event`. Devolve o evento. |
| `schedule_in(delay, action, ...)` | O mesmo, em `now + delay`. |
| `cancel(an_event)`, `cancel_agent_events(agent)` | Cancela um evento, ou os eventos pendentes de um agente (devolve quantos). |
| `pending(agent=None, tag=None)`, `peek_time()` | Eventos pendentes na ordem de execução (só os de `agent` / com `tag`, quando informados); tempo do próximo (`None` se não há). |
| `run_until(end_time)`, `clear()` | Executa os eventos anteriores a `end_time`; descarta os eventos pendentes. |
| `now`, `step`, `get_step()`, `run_nr`, `scenario_name`, `current_event`, `running` | Tempo atual, passo (tick) atual, execução, cenário, evento em execução e se uma execução está em andamento. |
| `ticks`, `sampling`, `tie_break`, `execution` | Os parâmetros. |
| `run_batch(decisions, commits=())`, `defer(action, *args)`, `deciding` | Executa um lote em duas fases (listas de chamáveis; as decisões no pool com `"threads"`); adia `action(*args)` para o fim do lote; `True` na fase de decisão. Na fase de decisão, `cancel` marca o evento na hora e o retira de `events` no fim do lote. |
| `max_workers`, `min_parallel_batch`, `check_parallel`, `check_mode`, `order_dependent` | Os parâmetros paralelos; os lotes que o `check_parallel` achou dependentes da ordem. `current_event` é o evento executado pela thread que chama. |

#### `class ParallelOrderWarning(RuntimeWarning)`, `gil_enabled()` **(novo na 0.3.0)**

O aviso do `check_parallel`; `gil_enabled()` é `True` quando o GIL do
interpretador está ativo.

#### `class ScheduleCreator(model, schedule_def)`

Cria o schedule a partir da definição `schedule` do `model.json` (em
qualquer formato). `schedule_type` deve ser o nome de uma classe deste
módulo (`MixedSchedule` ou `EventSchedule`); as outras chaves da definição
são passadas à classe como argumentos nomeados. Um nome desconhecido imprime
uma mensagem e lança `AttributeError`. O schedule fica em `provided_schedule`. Se houver vários, vale o
último.

---

### scenario

#### `class Scenario(simulation, name, parameters, variables, agents_init, spaces_init)`

Um cenário: seus parâmetros, suas variáveis e as variáveis iniciais dos
espaços e dos agentes. Cada parâmetro e cada variável do cenário é um
atributo do objeto, p. ex. `scenario.no_of_runs` ou `scenario.omega`.

| Parâmetro | Descrição |
| --------- | --------- |
| `simulation` | A `Simulation`. |
| `name` | Nome do cenário. |
| `parameters` | `scenario_parameters` (dict ou lista antiga). |
| `variables` | `scenario_variables`. |
| `agents_init` | `agents_init`. |
| `spaces_init` | `spaces_init`. |

Parâmetros padrão: `no_of_runs=1`, `no_of_steps=10`, `step_unit="step"`,
`step_interval=1`, `reset_each_run=False`, `reset_spaces_each_run=False`.

Outros atributos: `scenario_vars` (`{var_name: EntityVar}`),
`agents_vars_generator` e `spaces_vars_generator` (`EntityVarsCreator`),
`schedule`, `agents_vars` e `spaces_vars` (definidos quando o cenário é
executado).

##### Execução

| Método | Descrição |
| ------ | --------- |
| `execute_scenario()` | `pre_scenario()`; `execute_run(run_nr)` para cada execução; por fim `post_scenario()`. |
| `execute_run(run_nr)` | Uma execução: inicia os geradores para a execução (`Simulation.seed_run`), chama `pre_run()` se `reset_each_run`, depois `run(run_nr)`. **(novo na 0.3.0)** |
| `pre_scenario()` | Inicia os geradores para o cenário (`Simulation.seed_run`), define de novo os parâmetros e as variáveis, pega o schedule da simulação e sorteia as variáveis dos espaços e dos agentes. |
| `pre_run()` | Sorteia de novo as variáveis dos agentes (e, antes, as dos espaços, se `reset_spaces_each_run`: a ordem do `pre_scenario`). As variáveis do cenário não são reiniciadas. |
| `run(run_nr)` | Faz uma execução: `schedule.execute(name, step_unit, step_interval, no_of_steps, run_nr)`. |
| `run_threaded(run_nr)` | Como `run`, mas num pool de threads, esperando a execução terminar. |
| `post_scenario()` | Gancho executado depois da última execução. Não faz nada. |

##### Variáveis

| Método | Descrição |
| ------ | --------- |
| `initialize_parameters()` | Define cada parâmetro como atributo. |
| `create_variables(variables)` | Cria os `EntityVar` de `scenario_variables` em `scenario_vars`. |
| `initialize_variables()` | Define cada variável do cenário como atributo, sorteando de novo as estocásticas. |
| `get_scenario_variable(var_name)` | Valor de um parâmetro ou variável; `None` e uma mensagem se não existe. |
| `initialize_schedule()` | `self.schedule = simulation.schedule`. |

##### Agentes e espaços

| Método | Descrição |
| ------ | --------- |
| `initialize_agents()` | Para cada tipo de `agents_init`, define o cenário como `active_scenario` de cada agente e sorteia suas variáveis. |
| `initialize_one_agent_vars(agent)` | Sorteia as variáveis de um agente (p. ex. um criado durante a execução) e define seu cenário. Chame depois de `initialize_agents`. |
| `initialize_one_var(var_name, agent_type, agent)` | Sorteia uma variável de um agente. |
| `init_an_agent_vars(agent, agent_vars)` | Define `agent_vars` (`{var_name: EntityVar}`) no agente. |
| `initialize_spaces()` | Sorteia as variáveis de cada espaço (pelo nome, senão pelo tipo). |
| `vars_of_space(space)` | `{var_name: EntityVar}` de um espaço. |
| `initialize_one_space_vars(space)` | Sorteia as variáveis de um espaço. |
| `initialize_one_space_var(var_name, space_name, space)` | Sorteia uma variável de um espaço. |
| `init_a_space_vars(space, space_vars)` | Define `space_vars` no espaço. |

#### `class ScenarioCreator(simulation, scenarios_def)`

Cria `scenarios` (`{scenario_name: Scenario}`) a partir dos `scenarios` do
`scenarios.json` (em qualquer formato). `scenario_type` deve ser o nome de
uma classe deste módulo (`"Scenario"`).

---

### agent

#### `class Agent(simulation, scenario=None, agent_number=None, agent_def=None)`

Classe base dos agentes. Ao ser criado, o agente entra na simulação
(`simulation.enter_simulation`) e nos espaços de `agent_spaces`, e fica vivo.

| Parâmetro | Descrição |
| --------- | --------- |
| `simulation` | A `Simulation`. |
| `scenario` | O `Scenario` ativo. |
| `agent_number` | Número do agente na sua população. |
| `agent_def` | Definição da população (`agent_type`, `agent_prefix`, `agent_role`, `agent_spaces`, ...). |

**Atributos:** `name` (`<agent_prefix>_<agent_number>`), `type`, `role`,
`simulation` e `model` (o mesmo objeto), `active_scenario`, `spaces`
(`{space_name: Space}`), `alive`, mais um atributo por variável.

| Método | Devolve | Descrição |
| ------ | ------- | --------- |
| `step()` | | O comportamento do agente em um passo. Aqui não faz nada; sobrescreva-o. |
| `enter_space(space_name)` | | Entra num espaço da simulação. Lança `KeyError` se o espaço não existe. Um espaço inexistente em `agent_spaces` na criação só imprime uma mensagem. |
| `get_a_space(space_name)` | Space | Um espaço em que o agente está. Lança `KeyError` caso contrário. |
| `get_attribute(attribute_name)` | qualquer | Valor de um atributo; `None` e uma mensagem se não existe. |
| `create_var(a_var_name, a_var_value)` | | Define um atributo. |
| `set_active_scenario(a_scenario)` | | Define `active_scenario`. |
| `set_alive()` | | `alive = True`. |
| `set_dead()` | | `alive = False` e retira o agente da simulação. O agente continua nos seus espaços; chame `space.exit(name)` para retirá-lo de lá. Na fase de decisão de um lote de duas fases, acontece no fim do lote. |
| `rng` | `numpy.random.Generator` | Gerador aleatório do agente. A sequência depende só da semente, do nome do agente, do cenário e da execução, não da ordem de execução; uma nova sequência começa a cada execução. Use-o (e não `random`, `np.random` ou `simulation.random`) na fase de decisão de um lote de duas fases. **(novo na 0.3.0)** |
| `is_alive()` | bool | `alive`. |
| `executionLoop()` | | Chama `step()` enquanto o agente está vivo. |

#### `class DiscreteEventAgent(simulation, scenario, agent_number, agent_def)`

O agente dos schedules por passo: age uma vez a cada passo. Crie uma
subclasse e sobrescreva `step()`.

| Método | Descrição |
| ------ | --------- |
| `dev_step(this_step)` | Chamado pelo schedule: define `my_step` e, se o agente está vivo, chama `step()` e `inform_observers()`. É `_dev_decide(this_step)` (o passo) seguido de `_dev_commit(this_step)` (a observação), que a execução em duas fases chama separadamente. |
| `step()` | O comportamento do agente. Sobrescreva-o. |
| `get_my_step()` | Passo atual (`my_step`). |
| `inform_observers()` | Registra o agente nos observadores do seu tipo e papel. |

#### `class EventAgent(simulation, scenario, agent_number, agent_def)` **(novo na 0.3.0)**

Um agente da simulação orientada a eventos, subclasse de `DiscreteEventAgent`.
Ele age por meio de eventos: `on_start(now)` agenda os primeiros no início de
cada execução, e cada ação pode agendar as seguintes. `step()` (sem
argumentos) é opcional: roda em cada passo com os ticks do `EventSchedule`,
ou com o `MixedSchedule`.

Com um `EventSchedule` que amostra (o padrão), o agente é observado pela
amostragem, uma vez por passo, depois de todos os eventos daquele tempo;
caso contrário é observado no `dev_step`, como um `DiscreteEventAgent`.

| Membro | Descrição |
| ------ | --------- |
| `on_start(now)` | Chamado pelo `EventSchedule` no início de cada execução. Aqui não faz nada; sobrescreva-o. Um `EventAgent` criado durante uma execução precisa que quem o cria o chame. |
| `schedule(delay, action, *args, priority=0, parallel=False, tag=None, **kwargs)` | Agenda `action` em `now + delay` para este agente. `action` é um método do agente (ou o nome dele, p. ex. `"arrive"`), chamado com `args` e `kwargs`, ou uma função, chamada com `(agent, *args, **kwargs)`. `tag` é, por padrão, o nome da ação. Devolve o `Event`. |
| `schedule_at(time, action, ...)` | O mesmo, em `time`. |
| `pending_events()`, `cancel_events()` | Eventos pendentes do agente; cancela-os (devolve quantos). |
| `set_dead()` | Cancela os eventos pendentes e depois sai da simulação (no fim do lote, numa decisão de duas fases). |
| `decide(now)`, `commit(now)` | As duas fases do passo. `decide` (padrão: chama `step()`) lê o estado compartilhado e escreve o do próprio agente; `commit` (padrão: nada) aplica os efeitos no estado compartilhado, depois de todos os agentes do lote decidirem. Na execução serial, `commit` vem logo depois do `decide` do mesmo agente. |
| `now`, `event_schedule` | Tempo atual e o schedule da simulação. |
| `collect_space_actions(now=None)` | Agenda, em `now`, um evento para cada item de `space.actions` (`{nome: função(agente)}`) dos espaços do agente. Devolve os eventos. |
| `sampled_observation` | Atributo de classe, `True`: observado pela amostragem do `EventSchedule`. |

```python
from EcoSimpy import EventAgent


class Source(EventAgent):
    """ Chegadas de Poisson """

    def on_start(self, now):
        self.arrivals = 0
        self.schedule(self.simulation.random.expovariate(self.rate), "arrive")

    def arrive(self):
        self.arrivals += 1
        self.schedule(self.simulation.random.expovariate(self.rate), "arrive")
```

#### `class AgentPopulationCreator(simulation, scenario, agents_def)`

Cria os agentes de todas as populações de `agents_def` (em qualquer
formato), agrupados por `agent_type` e `agent_role`. Importa o módulo
`agents` da aplicação.

| Método | Devolve |
| ------ | ------- |
| `get_agent_class(agent_type)` | A classe de `agents.py`. Lança `AttributeError` se ela não está definida. |
| `get_agents()` | `{agent_name: agente}`. |
| `get_agents_by_type(agent_type)` | `{agent_name: agente}` do tipo; `None` e uma mensagem se não existe. |
| `get_all_agents_by_type()` | `{agent_type: {agent_name: agente}}`. |
| `get_agents_by_role(agent_type, agent_role=DEFAULT_ROLE)` | `{agent_name: agente}` do tipo e papel; `None` e uma mensagem se não existe. |
| `get_all_agents_by_role()` | `{agent_type: {agent_role: {agent_name: agente}}}`. |

#### `class AgentCreator(simulation, scenario, an_agent_def, agent_number)`

Cria um único agente a partir de uma definição de população, por exemplo um
agente novo durante uma execução. O agente fica em `new_agent` e seu nome em
`agent_name`. Como todo agente, ele entra na simulação e nos seus espaços ao
ser criado. Suas variáveis não são definidas: chame
`scenario.initialize_one_agent_vars(creator.new_agent)`.

```python
from EcoSimpy import AgentCreator

definition = self.simulation.agents_def["Firm"]   # definição da população
creator = AgentCreator(self.simulation, self.active_scenario, definition, 1000)
self.active_scenario.initialize_one_agent_vars(creator.new_agent)
```

---

### space

#### `class Space(simulation, name)`

Classe base dos espaços, onde os agentes interagem.

| Parâmetro | Descrição |
| --------- | --------- |
| `simulation` | A `Simulation`. |
| `name` | Nome do espaço (chave no `model.json`). |

**Atributos:** `name`, `type` (nome da classe), `simulation` e `model`,
`agents` (`OrderedDict` `{agent_name: agente}`), `my_step`, mais um atributo
por variável.

| Método | Descrição |
| ------ | --------- |
| `update()` | O comportamento do espaço em um passo. Aqui não faz nada; sobrescreva-o. |
| `dev_update(this_step)` | Chamado pelo schedule depois que os agentes agem: define `my_step` e chama `update()` e `inform_observers()`. |
| `enter(agent_name, agent)` | Inclui um agente (uma única vez). Adiado para o fim do lote numa decisão de duas fases. |
| `exit(agent_name)` | Retira um agente, se estiver presente. Adiado para o fim do lote numa decisão de duas fases. |
| `inform_observers()` | Registra o espaço nos seus observadores. |
| `actions` | Atributo de classe, `{}`: ações oferecidas aos agentes (`{nome: função(agente)}`), agendadas por `EventAgent.collect_space_actions`. **(novo na 0.3.0)** |
| `create_var(a_var_name, a_var_value)` | Define um atributo. |

#### `class SpaceCreator(simulation, spaces_def)`

Cria `spaces` (`{space_name: Space}`) a partir dos `spaces` do `model.json`
(em qualquer formato), com as classes do módulo `spaces` da aplicação.

---

### event

#### `class Event(time, action, priority=0, agent=None, args=None, kwargs=None, cancelled=False, status="active", event_id=None, parallel=False, tag=None)`

Uma ação agendada, para o `EventSchedule`. Os eventos são
comparados por `(time, priority)`, então podem ser ordenados ou guardados num
heap.

| Parâmetro | Tipo | Descrição |
| --------- | ---- | --------- |
| `time` | float | Tempo de simulação do evento. |
| `action` | callable | Função a executar. `Event(time, priority, action)` também é aceito. |
| `priority` | int | Ordem entre eventos do mesmo tempo (menor primeiro). |
| `agent` | qualquer | Quando informado, é passado como primeiro argumento de `action`. |
| `args`, `kwargs` | tuple, dict | Outros argumentos de `action`. |
| `cancelled` | bool | Um evento cancelado não é executado. |
| `status` | str | `"active"` ou `"inactive"`; um evento inativo não é executado. |
| `event_id` | int | Identificador único. É atribuído automaticamente quando omitido (também quando os eventos são criados por várias threads). |
| `parallel` | bool | Pode rodar num lote paralelo (para a execução paralela; ignorado pela serial). **(novo na 0.3.0)** |
| `tag` | str | Rótulo livre, p. ex. o nome da ação. **(novo na 0.3.0)** |

**Exceções:** `TypeError` se nenhuma ação chamável é informada; `ValueError`
para um `status` inválido.

| Método | Descrição |
| ------ | --------- |
| `execute()` | Chama `action(agent, *args, **kwargs)` (sem `agent` se ele é `None` ou se `action` é um método do próprio agente, p. ex. `agent.buy`) e devolve o resultado. Devolve `None` sem executar se o evento está cancelado ou inativo. |
| `cancel()` | Marca o evento como cancelado. |
| `set_status(status)` | Define `"active"` ou `"inactive"`. Lança `ValueError` para outro valor. |

---

### entityVars

#### `class EntityVar(name, var_type, var_dist=None, value=None)`

A definição de uma variável de um cenário, de um espaço ou de um agente. Ela
gera um valor ao ser criada.

| Parâmetro | Descrição |
| --------- | --------- |
| `name` | Nome da variável. |
| `var_type` | `"deterministic"` ou `"stochastic"`. |
| `var_dist` | Para variáveis estocásticas: um dicionário de [descrição](#definição-de-variável) **(novo na 0.2.0)** ou uma string com uma expressão. |
| `value` | Para variáveis determinísticas: o valor. |

Atributos: `name`, `var_type`, `dist`, `value` (último valor gerado).

##### `generate_value()`

Gera o valor e o devolve. O valor também fica em `value`.

- determinística: devolve `value`.
- estocástica, dicionário: sorteia com
  `probDistributions.generate_value(var_dist)`.
- estocástica, string: avalia a expressão com `eval` (numpy como `np`).

Se não for possível sortear (nome desconhecido, parâmetros errados,
expressão inválida ou outro tipo), imprime
`Error evaluating distribution ...`, define `value` como `None` e devolve
`None`.

```python
from EcoSimpy import EntityVar

EntityVar("k", "deterministic", value=3).generate_value()          # 3
EntityVar("k", "stochastic", {"distribution": "uniform",
                              "parameters": [2, 3]}).generate_value() # 2 <= x < 3
EntityVar("k", "stochastic", "np.random.poisson(4)").generate_value()
```

#### `class EntityVarsCreator(schedule_name, simulation, scenario, entities_init)`

Cria os `EntityVar` das entidades de um cenário. É usado pelo `Scenario` para
`agents_init` e `spaces_init`.

| Método | Devolve | Descrição |
| ------ | ------- | --------- |
| `initialize_entities_vars(entities)` | dict | `{tipo: {var_name: EntityVar}}` para os tipos de `entities_init` que são chaves de `entities`. Imprime uma mensagem para os demais. |
| `vars_by_entity_type(entity_type)` | dict | `{var_name: EntityVar}` de um tipo (`{}` se não houver). |
| `set_agent_var(entity_type, var_name)` | qualquer | Um novo valor de uma variável; `None` e uma mensagem se não existe. |
| `set_entities_vars()` | | Sorteia **um** valor por variável e o dá a todos os agentes do tipo. |

---

### probDistributions

**(novo na 0.2.0)** As distribuições das descrições de `var_dist`. Cada uma é
uma função com os nomes de parâmetros e os valores padrão de `np.random`, e
sorteia com o gerador global do numpy.

```python
from EcoSimpy import probDistributions as pd

pd.generate_value({"distribution": "normal", "parameters": {"loc": 0, "scale": 2}})
pd.get_distribution("lognormal")(1.6, 0.05)
```

| Função | Devolve | Equivalente em `np.random` |
| ------ | ------- | -------------------------- |
| `normal(loc=0.0, scale=1.0)` | float | `normal` |
| `uniform(low=0.0, high=1.0)` | float em `[low, high)` | `uniform` |
| `lognormal(mean=0.0, sigma=1.0)` | float | `lognormal` |
| `exponential(scale=1.0)` | float | `exponential` |
| `beta(a, b)` | float em `[0, 1]` | `beta` |
| `gamma(shape, scale=1.0)` | float | `gamma` |
| `triangular(left, mode, right)` | float | `triangular` |
| `bernoulli(p=0.5)` | bool | `bool(np.random.random() < p)` |
| `binomial(n, p)` | int | `binomial` |
| `poisson(lam=1.0)` | int | `poisson` |
| `randint(low, high=None)` | int em `[low, high)`, ou `[0, low)` | `randint` |
| `choice(a, p=None)` | um elemento de `a` | `choice` |
| `multinomial(n, pvals)` | vetor de contagens | `multinomial` |

#### `DISTRIBUTIONS`

`dict` que associa cada nome acima à sua função.

#### `get_distribution(name)`

Devolve a função de uma distribuição. `name` não diferencia maiúsculas de
minúsculas e pode ter o prefixo `np.random.`.

**Exceções:** `TypeError` se `name` não é string; `ValueError` se a
distribuição não existe.

#### `generate_value(var_dist)`

Sorteia um valor de uma descrição
`{"distribution": nome, "parameters": dict | lista | None}`. Parâmetros num
dicionário são passados por nome, numa lista por posição. Sem parâmetros,
valem os padrões.

**Exceções:** `TypeError` se `var_dist` não é dicionário, se `parameters` não
é dicionário nem lista, ou se os parâmetros não correspondem à função;
`ValueError` se `distribution` falta ou não existe.

---

### observer

#### `class Observer(name, simulation, entity_class, agent_vars, path_to_results, entity_kind="agent", flush_rows=None, entity_role=None)`

Registra as variáveis observadas dos agentes de um tipo e papel, ou de um
espaço, num arquivo parquet. Veja [Arquivos de
observação](#arquivos-de-observação).

| Parâmetro | Descrição |
| --------- | --------- |
| `name` | Nome do observador; faz parte do nome do arquivo. |
| `simulation` | A `Simulation` (seu `schedule` já deve existir). |
| `entity_class` | Tipo de agente, ou nome do espaço. |
| `agent_vars` | Nomes das variáveis observadas. |
| `path_to_results` | Diretório do arquivo. |
| `entity_kind` | `"agent"` ou `"space"`. Lança `ValueError` para outro valor. |
| `flush_rows` | Linhas guardadas na memória antes de gravar um bloco (padrão `DEFAULT_FLUSH_ROWS`, 100 000). |
| `entity_role` | Papel dos agentes observados (padrão `DEFAULT_ROLE`; não é usado nos espaços). |

Atributos de classe: `ENTITY_KINDS`, `DEFAULT_FLUSH_ROWS`, `COMPRESSION`
(`"zstd"`). Atributos: `filename`, `columns`, `obs_no` (linhas observadas),
`closed`.

| Método | Devolve | Descrição |
| ------ | ------- | --------- |
| `observe(step, entity)` | | Registra uma linha da entidade no passo. |
| `flush()` | | Grava no arquivo as linhas guardadas. Lança `RuntimeError` se o observador está fechado e `TypeError` se uma variável mudou de tipo entre blocos. |
| `append_file(filename)` | int | Grava as linhas do buffer, depois acrescenta as linhas de um arquivo parquet de um observador do mesmo modelo (por exemplo, de uma execução feita em outro processo) e devolve o número delas. Levanta `RuntimeError` se o observador estiver fechado e `TypeError` se os tipos forem diferentes. **(novo na 0.3.0)** |
| `close()` | str \| None | Grava as linhas restantes e fecha o arquivo. Devolve o nome do arquivo, ou `None` se nada foi observado. Pode ser chamado de novo. |
| `create_dataframe()` | DataFrame | Fecha o observador e lê o arquivo inteiro em `observations`. Para resultados grandes, use `pandas.read_parquet(observer.filename, columns=[...])`. |
| `save_dataframe(df_name=None)` | str \| None | Mantido por compatibilidade: o mesmo que `close()`. |
| `basic_observation(entity)` | | Usado por `observe`. |
| `observation_time()` | str | Hora real das observações do passo atual. |
| `define_observable_entity(entity_class)` | | Troca a entidade observada. |

#### `class ObserverCreator(simulation, observer_def, path_to_results)`

Cria os observadores a partir da lista montada por
`Simulation.generate_observers_def`. Cada definição tem `observer_type`
(`"Observer"`), `observer_name`, `observable_vars` e, ou `observer_agent` com
um `observer_role` opcional, ou `observer_space`.

Atributos: `observers`, `agent_observers`, `space_observers`,
`observers_by_agent`, `observers_by_role`, `observers_by_space` (veja
[`Simulation`](#simulation)).

---

### modelFormat

Normalização do `model.json`. Todas as funções aceitam o formato antigo ou o
novo e devolvem o novo. Cada entrada devolvida também traz o próprio nome
(`schedule_name`, `space_name`, `agent_prefix`).

| Nome | Devolve |
| ---- | ------- |
| `DEFAULT_ROLE` | `"default"`, o papel dos agentes sem `agent_role`. |
| `normalize_model_defs(model_defs)` | O modelo inteiro, normalizado. `agents_classes` é descartado. |
| `normalize_simulation_parameters(parameters)` | `{parameter_name: valor}`. |
| `normalize_schedule(schedule_def)` | `{schedule_name: definição}`. Aceita também um único dicionário de schedule. |
| `normalize_spaces(spaces_def)` | `{space_name: definição}`; `space_type` tem como padrão o nome. |
| `normalize_agents(agents_def)` | `{agent_prefix: definição}`. |
| `normalize_agent_def(agent_def, agent_prefix=None)` | Uma população, com `agent_type`, `agent_prefix`, `agent_role` e `agent_spaces` preenchidos. |
| `normalize_agent_spaces(agent_spaces)` | `{space_name: bool}` a partir de uma lista, de um dicionário ou de um único nome. |
| `active_spaces(agent_spaces)` | Lista dos nomes de espaço marcados como verdadeiros. |
| `group_agents_by_type_and_role(agents_def)` | `{agent_type: {agent_role: {agent_prefix: definição}}}`, na ordem das definições. |

Um nome definido mais de uma vez numa lista imprime uma mensagem, e vale a
última definição.

---

### scenarioFormat

Normalização do `scenarios.json`, com as mesmas regras de `modelFormat`. Cada
variável devolvida também traz seu `var_name`.

| Função | Devolve |
| ------ | ------- |
| `normalize_scenarios_defs(scenarios_defs)` | O arquivo inteiro, normalizado. |
| `normalize_scenarios(scenarios)` | `{scenario_name: definição}`. |
| `normalize_scenario(scenario_def)` | Um cenário com `scenario_type` (padrão `"Scenario"`), `scenario_parameters`, `scenario_variables`, `spaces_init` e `agents_init`. |
| `normalize_parameters(parameters)` | `{parameter_name: valor}`. |
| `normalize_entities_init(entities_init)` | `{entidade: {var_name: definição}}`. |
| `normalize_vars(vars_def, owner="")` | `{var_name: definição}`; `owner` dá o nome da entidade nas mensagens. |

---

### make_config_json

#### `make_config_json(target_dir=None)`

Grava o `config.json` em `target_dir` (padrão: o diretório atual), com os
caminhos descritos em [config.json](#configjson). Não cria os diretórios.

**Devolve:** `True` se o arquivo foi gravado; `False`, com uma mensagem, se
`target_dir` não existe.

#### `generate_config_file()`

`make_config_json` para o diretório atual.

#### `get_abs_path(*parts)`

`os.path.abspath(os.path.join(*parts))`.

#### `get_path_connector()`

O separador de caminhos: `"\\"` no Windows, `"/"` nos demais sistemas.
