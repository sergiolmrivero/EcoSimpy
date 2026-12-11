# Simulação orientada a eventos no EcoSimpy: avaliação e plano de implementação

Data: 2026-12-11 · Versão analisada: 0.2.0 (`main`, commit 1c1064c)

Módulos analisados: `agent.py` (`EventAgent`), `schedule.py` (`EventSchedule`),
`event.py` (`Event`) e as partes do motor que eles tocam: `simulation.py`,
`scenario.py`, `space.py` e `observer.py`.

---

## 1. Resumo

O protótipo não funciona porque **não há um laço de eventos**: `EventSchedule.execute`
é `pass`. Ninguém chama `EventAgent.step`, e o agente depende de atributos que o
`Space` não tem (`actions`, `schedule`). Os eventos ficam num `dict`, sem ordem de
execução, e o `EventSchedule` não expõe o que o `Observer` lê (`run_nr`).

Dá para fazer a implementação **sem quebrar a API pública**, desde que:

1. o `EventSchedule` mantenha a assinatura de `Schedule.execute(...)` e os atributos
   que o resto do motor lê (`scenario_name`, `run_nr`, `step`, `get_step()`);
2. o `EventSchedule` traga um **adaptador de "ticks"**: eventos periódicos que chamam
   `dev_step`/`dev_update`. Assim qualquer modelo atual (`DiscreteEventAgent` + `Space`)
   roda sem nenhuma alteração ao trocar `"schedule_type"` no `model.json`;
3. o paralelismo seja **opcional** e configurado no `model.json`, porque ele muda a
   semântica do modelo e não só o desempenho (seção 4).

Execução paralela do step dos agentes:

* **Dentro de um step** (agentes no mesmo instante), threads só dão ganho real no
  CPython *free-threaded* (3.13t+) ou com código que libera o GIL (numpy). Com
  processos não compensa: o grafo agente↔simulação↔espaço↔observer teria de ser
  serializado, e o estado modificado nos processos filhos se perde.
* **Entre runs/cenários** (réplicas de Monte Carlo), processos são o caminho de maior
  ganho e menor risco, com uma condição: os runs precisam ser independentes
  (`reset_each_run: true`).

Plano em 5 fases (seção 6). As fases 1 e 2 deixam a simulação por eventos funcionando
em modo serial, que é o que hoje não existe. As fases 3 e 4 tratam do paralelismo.

---

## 2. Diagnóstico do protótipo

Testes feitos contra o código atual (script de prova, não incluído no repositório):

| # | Problema | Onde | Efeito |
|---|----------|------|--------|
| 1 | `execute()` é `pass`; não há fila nem relógio | `schedule.py:44-49` | a simulação não faz nada |
| 2 | eventos em `dict` por `event_id`, sem ordem temporal | `schedule.py:39-42` | não dá para extrair "o próximo evento" |
| 3 | `EventAgent.step` itera `a_space.actions` e usa `a_space.schedule` | `agent.py:144-149` | `AttributeError: 'Space' object has no attribute 'actions'` |
| 4 | `EventAgent.step(this_step)` tem assinatura diferente de `Agent.step()` | `agent.py:139` | quebra o contrato da hierarquia |
| 5 | `EventAgent` não tem `dev_step` | `agent.py` | com `MixedSchedule`: `AttributeError` |
| 6 | `EventSchedule` não tem `run_nr` nem `step` | `schedule.py` | `Observer.basic_observation` falha (`observer.py:101`) |
| 7 | o schedule é único (`simulation.schedule`), mas o protótipo o procura no espaço | `agent.py:149` | confusão de responsabilidade |
| 8 | `Event.execute` põe o agente como 1º argumento mesmo quando a ação já é um método ligado (`agent.metodo`) | `event.py:95` | o agente é passado duas vezes |
| 9 | não há desempate determinístico entre eventos com o mesmo `(time, priority)` | `event.py` | a ordem depende da implementação do heap |
| 10 | um agente morto (`set_dead`) mantém seus eventos pendentes | `agent.py:76` | ações executam para agentes fora da simulação |
| 11 | nada limpa a fila nem zera o relógio entre runs | — | um run "vaza" eventos para o seguinte |
| 12 | `Agent.executionLoop` faz `while self.alive: self.step()` | `agent.py:86` | laço infinito; não é compatível com um schedule |
| 13 | `ScheduleCreator` passa só `(name, model)` ao schedule | `schedule.py:110` | não há como configurar o schedule pelo `model.json` |
| 14 | `Scenario.run_threaded` submete **uma** tarefa e espera por ela | `scenario.py:149` | nenhum paralelismo real |

O que já está bom e deve ser mantido: a classe `Event` (validação, as duas assinaturas,
`cancel`, `set_status`, `event_id`, ordenação por `(time, priority)`, compatível com
`heapq`) e o padrão do `ScheduleCreator`, que escolhe a classe pelo nome no JSON.

---

## 3. Impacto no motor, módulo por módulo

### 3.1 `schedule.py`: o centro da mudança

O `EventSchedule` passa a ser um **simulador de eventos discretos** (DES):

* uma fila de prioridade `heapq` com entradas `(time, priority, seq, event)`. O `seq`
  (um contador do schedule) dá desempate FIFO determinístico **sem alterar a comparação
  de `Event`**, que é testada (`test_id_not_used_in_comparison`,
  `test_equality_ignores_action_and_agent`);
* `now` (o tempo simulado), `schedule_event(event)` e `schedule_at/schedule_in(...)`
  como atalhos, `cancel(event)` com remoção preguiçosa (a entrada fica no heap e é
  descartada quando sai);
* `collect_event(event)` continua existindo como sinônimo de `schedule_event`, e
  `events` continua sendo o `dict {event_id: event}` dos eventos pendentes, para
  compatibilidade com os testes;
* `execute(scenario_name, step_unit, step_interval, no_of_steps, run_nr)` com a mesma
  assinatura: limpa a fila, zera `now`, cria os eventos iniciais (ticks e `on_start`
  dos agentes) e consome a fila até o horizonte;
* horizonte: com `step_unit == 'step'`, os ticks são `0, step_interval, …` com
  `< no_of_steps`, como no `MixedSchedule`; com `step_unit == 'time'` (novo), o
  horizonte é `no_of_steps` em unidades de tempo contínuo, e os eventos podem ter
  tempo fracionário;
* atributos lidos pelo resto do motor: `scenario_name`, `run_nr`, `step` (índice do
  tick corrente, inteiro), `get_step()`.

**Adaptador de ticks** (a peça que preserva a API): em cada tick `k` o schedule agenda

* `AgentTick` (prioridade 0) → para cada agente com `dev_step`, em ordem aleatória
  (`simulation.mixed_agents()`): `agent.dev_step(k)`;
* `SpaceTick` (prioridade 1) → `space.dev_update(k)` para cada espaço
  (`simulation.mixed_spaces()`).

Resultado: `MixedSchedule` vira um caso particular de `EventSchedule`, e os modelos
atuais rodam igual nos dois. Isso serve de teste de regressão: com a mesma semente,
os dois schedules devem gerar as mesmas observações.

`ScheduleCreator` deve repassar os parâmetros extras do `model.json`:
`self.schedule_class(name, model, **params)`, com `params` sendo a definição menos
`schedule_type`/`schedule_name`. `Schedule.__init__` aceita `**kwargs` e ignora o
que não conhece, de modo que `MixedSchedule` continua funcionando. Formato proposto:

```json
"schedule": {
  "MyEvSchd": {
    "schedule_type": "EventSchedule",
    "ticks": true,
    "tie_break": "random",
    "execution": "serial",
    "max_workers": 4,
    "min_parallel_batch": 64
  }
}
```

`normalize_schedule` já preserva chaves extras (`_by_name` copia o dict).

### 3.2 `event.py`: ajustes pequenos

* **Método ligado:** se `action` for um método ligado com `action.__self__ is agent`,
  não antepor o agente. O teste `test_execute_passes_agent_first` usa função livre e
  continua valendo.
* Campo opcional `parallel: bool = False` (`compare=False`): marca eventos que podem
  rodar no lote paralelo (fase 4).
* Campo opcional `tag`/`name` para depuração e para filtrar eventos.
* Remover do docstring o aviso "NOT IMPLEMENTED YET" quando a fase 1 terminar.
* `Event._ids = itertools.count(1)` é global ao processo. Serve para unicidade, mas
  não deve ser usado para ordenar: o desempate é o `seq` do schedule.

### 3.3 `agent.py`

* `EventAgent` é redefinido com uma API própria, compatível com `Agent`:
  * `step()` **sem argumentos**, como na classe base; `self.now`/`self.my_step` dão o
    tempo;
  * `on_start(now)`: chamado pelo schedule no início de cada run, para agendar os
    primeiros eventos;
  * `schedule(delay, action, *args, priority=0, parallel=False, **kwargs)` e
    `schedule_at(time, ...)`: atalhos para `self.simulation.schedule`;
  * `cancel_events()`: chamado por `set_dead` (ou `set_dead` sobrescrito em
    `EventAgent`), cancela os eventos pendentes do agente;
  * `dev_step(this_step)` herdado do comportamento do `DiscreteEventAgent`, para que um
    `EventAgent` também funcione no `MixedSchedule`. Recomendação: `EventAgent` herdar
    de `DiscreteEventAgent`.
* O comportamento do protótipo (gerar um evento por "ação do espaço") pode ficar como
  um utilitário opcional, `collect_space_actions(now)`, que só funciona se o espaço
  definir `actions`. Os testes de `TestEventWithSchedule` em `tests/test_event.py`
  precisam ser **reescritos** porque testam o protótipo, que muda de assinatura. É
  a única quebra planejada, e numa API que nunca funcionou.
* `executionLoop`: marcar como obsoleto (*deprecated*), ou fazê-lo rodar um único
  `step()` por chamada.

### 3.4 `space.py`

Nenhuma mudança obrigatória. Opcionais:

* `Space.actions = {}` como atributo de classe, se `collect_space_actions` for mantido;
* `Space.schedule_update(delay)`, para que espaços também agendem eventos próprios
  (por exemplo, compensação de mercado em tempo contínuo).

### 3.5 `simulation.py`

* `_add_agent`/`_remove_agent`: quando o schedule está numa **fase paralela**, entradas
  e saídas de agentes são adiadas (enfileiradas) e aplicadas no commit (seção 4).
* Semente: hoje `self.seed = time.time()`. Para que paralelismo e regressão sejam
  verificáveis, aceitar `seed` nos parâmetros da simulação/cenário e derivar dela
  `numpy.random.SeedSequence`, com um `spawn` por agente (`agent.rng`).
* `mixed_agents()` copia as chaves antes de embaralhar, o que é seguro contra
  modificação durante a iteração. Manter.

### 3.6 `scenario.py`

* `run()`: sem mudança (já delega ao schedule).
* `run_threaded()`: remover ou substituir pelo executor de runs da fase 5.
* `step_unit` aceita `'time'` além de `'step'`.

### 3.7 `observer.py`

* Lê `schedule.scenario_name` e `schedule.run_nr`; o `EventSchedule` passa a tê-los.
* A coluna `step` é convertida para `int64` (`observer.py:126`). Com tempo contínuo,
  `step` deve continuar sendo o **índice inteiro do tick de observação**. Para o tempo
  simulado, uma coluna nova `sim_time` (float64), incluída **só** quando o schedule
  for orientado a eventos, mantém o esquema dos arquivos do `MixedSchedule` como está.
* Quando a observação acontece:
  * com `DiscreteEventAgent` sob o adaptador de ticks, nada muda (`dev_step` chama
    `inform_observers`);
  * com `EventAgent`, observar a cada evento gera volume imprevisível e séries
    irregulares. Recomendado: um **evento de amostragem** periódico (a cada
    `step_interval`, prioridade máxima, isto é, por último no instante) que observa
    todos os agentes e espaços observados, como uma "foto" do estado.
* O `Observer` **não é thread-safe**: `basic_observation` faz vários `append` em
  listas de colunas diferentes, e com threads as linhas se desalinham. Toda observação
  precisa acontecer fora da fase paralela.

---

## 4. Execução paralela do step dos agentes

### 4.1 O paralelismo muda o modelo

No `MixedSchedule`, os agentes agem **um de cada vez, em ordem aleatória**, e cada um
vê o que os anteriores já mudaram (atualização *assíncrona*). Se rodarem em paralelo,
todos leem o estado do início do instante (atualização *síncrona*). Esses dois esquemas
podem gerar dinâmicas diferentes (o resultado clássico de Huberman & Glance, 1993,
sobre os autômatos celulares de Nowak–May).

Por isso o paralelismo tem que ser **opcional** e explícito, e a semântica escolhida
tem que ser a de **duas fases**:

1. **Fase de decisão (paralela):** cada agente do lote lê o estado compartilhado e só
   escreve no **próprio** estado privado (intenções, `my_play`, pedidos de compra).
2. **Barreira.**
3. **Fase de commit (serial):** efeitos sobre estado compartilhado, criação e remoção
   de agentes, novos eventos, observação. Ordem determinística ou aleatória com a
   semente da simulação.

O El Farol já segue esse padrão: o agente decide `my_play` no `step()` e o espaço
agrega no `update()`. É o caso ideal.

### 4.2 Lote paralelo

* **Lote** é o conjunto de eventos com o mesmo `(time, priority)` marcados com
  `parallel=True`. Com o adaptador de ticks e `execution != "serial"`, o `AgentTick`
  vira um lote com todos os `dev_step` do instante.
* Para o `DiscreteEventAgent` em modo paralelo, o `step()` roda em paralelo e o
  `inform_observers()` roda serialmente depois da barreira. Para isso, `dev_step` é
  dividido internamente em `_dev_decide(k)` e `_dev_commit(k)`, mantendo `dev_step`
  como a composição dos dois, sem mudar a API.
* Para um `EventAgent` que queira controlar as duas fases, há os ganchos opcionais
  `decide(now)` (paralelo) e `commit(now)` (serial). O padrão é `decide = step`,
  `commit = no-op`.

### 4.3 Riscos de concorrência e como tratá-los

| Recurso compartilhado | Risco | Tratamento |
|---|---|---|
| fila do schedule (`heapq`) | corrida em `heappush` | durante a fase paralela, `schedule()` grava num buffer local da thread; os buffers são mesclados depois da barreira, na ordem do lote, o que preserva o determinismo |
| `simulation.agents`, `agents_by_type/role`, `space.agents` | `RuntimeError: dict changed size` e índices inconsistentes | `enter_simulation`/`exit_simulation`/`set_dead`/`enter`/`exit` adiados para o commit |
| `Observer.buffer` | colunas desalinhadas | observar só no commit |
| `simulation.random`, módulo `random` global | resultados não reprodutíveis | `agent.rng` por agente (`SeedSequence.spawn`); documentar que `decide` não deve usar `random` global |
| estado de espaços (`space.x += ...`) | *lost update* | regra: na fase de decisão os espaços são só lidos; quem escreve é o `update()` do espaço ou o commit |
| `Event._ids` (`itertools.count`) | `next()` é atômico no CPython com GIL, mas não há garantia no free-threaded | um `Lock` em volta, ou ids gerados pelo schedule |

Com `execution: "threads"`, pode haver um modo de depuração (`"check_parallel": true`)
que roda o lote serialmente em duas ordens diferentes e avisa se o resultado da fase
de decisão depender da ordem. Isso detecta modelos que não seguem o contrato.

### 4.4 Threads, processos ou free-threading

| Opção | Ganho esperado | Custo / risco |
|---|---|---|
| `ThreadPoolExecutor` em CPython com GIL | quase nenhum para `step()` em Python puro; algum para numpy ou E/S | baixo; útil como base de corretude |
| `ThreadPoolExecutor` em CPython free-threaded (`python3.13t`/`3.14t`, `sys._is_gil_enabled() == False`) | aproximadamente linear até o número de núcleos, se o lote for grande | numpy, pyarrow e pandas precisam de wheels free-threaded; os riscos da 4.3 deixam de ser teóricos |
| `ProcessPoolExecutor` **por step** | negativo na prática | serializar agentes com referências a `simulation`/espaços/observers (`ParquetWriter` não é serializável); o estado alterado no filho não volta sem um protocolo de *deltas* |
| `ProcessPoolExecutor` **por run/cenário** | aproximadamente linear no número de núcleos | cada processo cria a própria `Simulation(app_dir)`; observers gravam arquivos por run (`..._s<cen>_r<run>.parquet`), concatenados no fim. Exige runs independentes (`reset_each_run: true`; sem isso os agentes carregam estado de um run para o seguinte) |

Recomendação: implementar threads com a semântica de duas fases (corretude e
free-threading no futuro) e paralelismo de runs por processos (o ganho imediato).
Paralelismo por processos dentro de um step não entra no escopo.

O executor deve ser criado **uma vez por run** (não por lote), os agentes devem ser
divididos em `max_workers` blocos (uma tarefa por bloco, e não uma por agente), e
lotes menores que `min_parallel_batch` rodam em série.

---

## 5. API: o que fica, o que entra, o que muda

**Fica igual** (verificado pelos 481 testes atuais):

* `Simulation(app_dir, ...)`, `execute_simulation`, `initialize_simulation`,
  `run_simulation`, `agents_of_type`, `agents_of_role`, `mixed_agents`, `mixed_spaces`,
  `enter_simulation`, `exit_simulation`;
* `Schedule.execute(scenario_name, step_unit, step_interval, no_of_steps, run_nr)`,
  `ScheduleCreator(model, schedule_def).provided_schedule`, `MixedSchedule`;
* `DiscreteEventAgent.dev_step/step/inform_observers/get_my_step`, `Space.update/dev_update`;
* `Event(...)` com as duas assinaturas, ordenação e igualdade, `cancel`, `set_status`,
  `execute`, `event_id`;
* `EventSchedule.collect_event` e `EventSchedule.events`;
* formato do `model.json`/`scenarios.json` (só chaves **opcionais** novas);
* esquema dos arquivos parquet do `MixedSchedule`.

**Entra:**

* `EventSchedule`: `now`, `run_nr`, `step`, `get_step`, `schedule_event`, `schedule_at`,
  `schedule_in`, `cancel`, `cancel_agent_events`, `pending()`, `peek_time()`, `run_until(t)`;
  parâmetros `ticks`, `tie_break`, `execution`, `max_workers`, `min_parallel_batch`;
* `EventAgent`: `on_start`, `schedule`, `schedule_at`, `cancel_events`, `decide`, `commit`, `rng`;
* `Event`: `parallel`, `tag`;
* `step_unit: "time"`; coluna `sim_time` nos observers de simulações por eventos;
* semente configurável; executor de runs paralelos (opcional, por exemplo
  `Simulation.run_simulation(parallel_runs=N)`).

**Muda (quebra controlada):**

* `EventAgent.step(this_step)` → `EventAgent.step()`. Os testes de
  `TestEventWithSchedule` são reescritos;
* `Event.execute` deixa de passar o agente duas vezes a métodos ligados;
* `Scenario.run_threaded`: removido ou substituído.

---

## 6. Plano de implementação por fases

Cada fase termina com todos os testes passando e pode ser revisada e versionada
separadamente.

**Fase 0: preparação (pequena)** ✅ concluída em 2026-12-11
* Semente configurável (`seed` nos parâmetros da simulação; `time.time()` continua
  como padrão).
* `Schedule.__init__(name, model, **params)`; `ScheduleCreator` repassa os parâmetros.
* Teste de "ouro": rodar a aplicação do `conftest.py` com `MixedSchedule` e uma
  semente fixa, e guardar as observações para comparar depois.

**Fase 1: `EventSchedule` serial (o essencial)** ✅ concluída em 2026-12-11
* Heap com `(time, priority, seq, event)`, `now`, cancelamento preguiçoso, limpeza
  entre runs, horizonte por `step_unit`.
* Adaptador de ticks (`AgentTick`/`SpaceTick`), `tie_break: random|fifo`.
* `run_nr`, `scenario_name`, `step`, `get_step`.
* Correção do método ligado em `Event.execute`.
* Testes: ordenação, desempate, cancelamento, horizonte, reset entre runs, agente
  morto e **equivalência com `MixedSchedule`** (mesma semente, mesmas observações).

**Decisões e desvios das fases 0 e 1**
* Semente: `Simulation(app_dir, seed=...)` ou `"simulation_parameters": {"seed": N}`
  no `model.json` (o argumento tem precedência). Fica nos parâmetros da simulação
  porque o `Simulation.random` é criado no construtor, antes dos cenários. Só é
  aceita `int`. Com semente, `random` e `np.random` globais também são iniciados;
  sem semente, o comportamento antigo (`time.time()`, globais intocados) se mantém.
* Prioridade do tick de espaços = **100**, e não 1, porque `Event` converte a
  prioridade para `int`. Convenção: `< 0` antes dos agentes; `0` junto com o tick
  de agentes (FIFO); `1`–`99` entre agentes e espaços; `> 100` depois dos espaços.
* A fila é limpa **ao fim** de cada run (em `finally`), não no início. Assim, eventos
  agendados entre runs são executados no run seguinte. `now` volta a 0 no início e no
  fim. O `seq` não é zerado: é monotônico, o que não afeta a ordem.
* `collect_event` aceita objetos sem `time`/`priority` (usa `now` e 0), porque um
  teste existente coleta um `SimpleNamespace`.
* Agente morto: na fase 1, o laço ignora eventos com `agent.alive is False`; o
  cancelamento em `set_dead` fica para a fase 2.
* Sem `model` (`None`), não há ticks e `execute` não faz nada (teste existente).
* `step_unit: "time"` é aceito e se comporta como `"step"` (mesmo horizonte); a
  semântica própria entra na fase 2.
* O docstring "NOT IMPLEMENTED YET" de `event.py` fica para a fase 2, como previsto.
* Validação: a simulação golden (`tests/conftest.py`, fixtures `run_observations` e
  `golden_observations`) e o exemplo El Farol (5 runs × 100 passos, semente 123)
  deram observações idênticas com `MixedSchedule` e `EventSchedule`, com velocidade
  equivalente.

**Fase 2: `EventAgent` e observação por eventos** ✅ concluída em 2026-12-11
* Nova API do `EventAgent` (3.3), `cancel_events` em `set_dead`, `on_start`.
* Evento de amostragem periódico; coluna `sim_time`.
* `step_unit: "time"` (tempo contínuo).
* Exemplo mínimo: uma fila M/M/1 ou um mercado com chegadas de Poisson, em
  `tests/` ou `examples/`.
* Reescrita de `TestEventWithSchedule`; documentação em `docs/api.md` e
  `docs/api.pt-BR.md`.

**Decisões e desvios da fase 2**
* `EventAgent` herda de `DiscreteEventAgent`. `step()` é opcional (comportamento
  periódico, chamado pelos ticks); `schedule`/`schedule_at` aceitam um método, o
  **nome** de um método (`"arrive"`) ou uma função. `tag` padrão = nome da ação.
* Observação: o `EventAgent` tem `sampled_observation = True`. Com um
  `EventSchedule` que amostra (`sampling`, padrão `true`), ele **não** é observado
  no `dev_step`, só na amostragem. Com `MixedSchedule` ou `sampling: false`, é
  observado no `dev_step`, como um `DiscreteEventAgent`.
* Regra da amostragem: ela observa **o que os ticks não observam**. Com ticks, só os
  agentes com `sampled_observation`; sem ticks, todos os agentes e espaços.
  Prioridade `sys.maxsize`, depois de todos os eventos do instante.
* Passo × tempo: com `step_unit: "step"`, `step` = tempo do tick (compatível com o
  `MixedSchedule`), e `step_interval` tem de ser inteiro (`ValueError` caso
  contrário). Com `"time"`, `step` = **índice** do tick, e `step_interval` pode ser
  fracionário. Os tempos dos ticks são `k * step_interval`, sem acúmulo de erro.
  `step_interval <= 0` dá `ValueError`.
* `on_start(now)` é chamado no início de cada run, **depois** de os ticks e a
  amostragem serem agendados, na ordem de `simulation.agents` (não de
  `mixed_agents`, para não consumir números aleatórios e manter a equivalência com o
  `MixedSchedule`). Um `EventAgent` criado durante um run precisa que quem o cria
  chame `on_start`, para evitar que ele rode antes de o `__init__` da subclasse
  terminar.
* `sim_time` (float64) entra nos observers quando `schedule.has_sim_time is True`
  (só no `EventSchedule`), logo depois de `step`. O esquema do `MixedSchedule`
  não muda.
* Quebra controlada aplicada: `EventAgent.step(this_step)` → `step()`. Os testes do
  protótipo foram reescritos em `tests/test_event.py::TestEventWithSchedule` **e
  também** em `tests/test_agent.py::TestEventAgent` (o prompt só citava o primeiro,
  mas o segundo testava o mesmo protótipo). O schedule usado é o da simulação
  (`simulation.schedule`), não o do espaço.
* Exemplo: fila M/M/1 em `tests/test_event_agent.py` (chegadas de Poisson,
  `step_unit: "time"`, `step_interval: 0.5`). Verifica conservação (chegadas −
  atendidos = no sistema), L ≈ ρ/(1−ρ) = 1, reinício por run, reprodutibilidade,
  agente morto e execução sem ticks.

**Fase 3: infraestrutura de duas fases (ainda serial)** ✅ concluída em 2026-12-11
* Separação `_dev_decide`/`_dev_commit`; `decide`/`commit` no `EventAgent`.
* Adiamento de mudanças estruturais e buffer de eventos por lote.
* `agent.rng` por agente.
* Testes: um lote em modo de duas fases **serial** tem que dar o mesmo resultado em
  qualquer ordem de execução, se o modelo segue o contrato.

**Decisões e desvios da fase 3**
* Ativação: `"execution": "two_phase"` (opt-in). O padrão `"serial"` mantém o
  comportamento das fases 1–2. Na fase 4 entra `"threads"`, que reaproveita
  `run_batch`.
* Lote = o tick dos agentes **ou** eventos `parallel=True` com o mesmo
  `(time, priority)`. O tick dos espaços não é um lote: continua serial.
* Ordem depois da barreira: (1) os eventos do buffer são agendados, na ordem do lote;
  (2) commits; (3) mudanças estruturais adiadas, na ordem em que foram feitas. Os
  eventos entram **antes** das mudanças para que um `set_dead` adiado também cancele
  os eventos agendados no próprio lote.
* Validação de "evento no passado" é imediata, mesmo na fase de decisão.
* Erro na fase de decisão descarta o buffer e as mudanças adiadas do lote e repropaga
  a exceção.
* Agente que sobrescreve `dev_step` (por exemplo, o `Player` do El Farol) é
  detectado por `_splits_dev_step()` e roda o `dev_step` inteiro na fase de
  decisão, sem commit separado. Na fase 4, esses agentes precisarão rodar em série
  ou ter a observação protegida.
* `set_dead` na decisão: o agente continua `alive` até o fim do lote e ainda é
  observado naquele passo, como no `dev_step` serial, que observa o agente que agiu
  mesmo se ele morreu no `step()`.
* Mudanças adiadas: `Simulation.enter_/exit_simulation`, `enter_/exit_model`,
  `Agent.set_dead`, `EventAgent.set_dead`, `Space.enter/exit`, via a função
  `schedule.deferred(simulation, action, *args)`.
* `agent.rng`: propriedade preguiçosa. A sequência é derivada de
  `SeedSequence(entropia da semente, spawn_key = nome + cenário + run)`, com cada
  parte prefixada pelo comprimento para não haver ambiguidade. Não depende da ordem
  de criação nem de execução, e começa uma nova sequência a cada run, o que
  **antecipa a fase 5**: um run isolado num processo terá as mesmas sequências. Sem
  semente, a entropia é aleatória.
* Equivalência: a simulação golden e o El Farol em `two_phase` deram observações
  idênticas às do `MixedSchedule`. Na execução serial em duas fases a ordem é a
  mesma; os resultados só mudariam com outra ordem, e para modelos que violam o
  contrato. **Correção (fase 4):** há mais uma diferença para modelos que violam o
  contrato. No `two_phase` o agente é observado depois de *todos* os agentes do lote
  decidirem; no serial, logo depois do próprio `step()`. Se um agente escreve no
  estado de outro durante o próprio `step` (no AB-SFC, as firmas contratam e demitem
  famílias), a dinâmica é a mesma, mas os valores observados do agente afetado
  mudam (veja os achados da fase 4).
* Custo: com 2000 agentes × 200 passos e um `step()` trivial, `two_phase` levou
  0,256 s contra 0,232 s no serial (~10%). A primeira versão, com um
  `functools.partial` por agente e por passo, levou 0,70 s; a verificação
  `_splits_dev_step` agora fica em cache por classe.

**Fase 4: lote paralelo com threads** ✅ concluída em 2026-12-11
* `execution: "threads"`, `max_workers`, `min_parallel_batch`, divisão em blocos,
  executor por run, `check_parallel`.
* Lock em `Event._ids` (ou ids do schedule).
* Testes: resultado com threads igual ao serial de duas fases; ausência de corridas
  (rodar com `max_workers` > 1 várias vezes); detecção de modelo não conforme.
* Benchmark com `ecosimpy-benchmark`, nas versões com GIL e free-threaded.

**Decisões e desvios da fase 4**
* `execution: "threads"` = `"two_phase"` com a fase de decisão num
  `ThreadPoolExecutor` criado no início de cada run e fechado no `finally`.
  `max_workers` (padrão `os.cpu_count()`), `min_parallel_batch` (padrão 64);
  `_chunks` divide os itens em blocos contíguos, uma tarefa por bloco.
* Determinismo: o buffer de eventos e as mudanças adiadas são **por item**
  (listas pré-alocadas; cada thread só escreve na lista do próprio item, via
  `threading.local`) e mesclados na ordem do lote. Isso alterou levemente a
  fase 3: as mudanças adiadas agora seguem a ordem do lote, e dentro de um item a
  ordem em que foram feitas. No modo serial é a mesma coisa.
* Durante a decisão, `self.events` é somente leitura: o agendamento vai para o
  buffer, e `cancel` marca o evento na hora e adia o `pop`. `cancel_agent_events`
  itera uma cópia. `current_event` passou a ser por thread (propriedade).
* Agentes que sobrescrevem `dev_step`, como o El Farol, são decididos na
  **thread principal**, enquanto os blocos rodam no pool, porque observam dentro
  do `dev_step`. O resultado é correto, mas esses agentes não ganham com o
  paralelismo.
* Erros: cada bloco para no primeiro erro; a thread principal espera todos os
  blocos e relança o primeiro erro **na ordem do lote**, com
  `add_note("in the decision of <agente> ...")`, e o lote é descartado.
* `Event._ids` protegido por `threading.Lock`.
* GIL: informado uma vez por schedule (`gil_enabled()`), na primeira run.
* `check_parallel` (`true` = todo lote; inteiro `N` = os N primeiros lotes de cada
  run), com dois modos (`check_mode`):
  * `"writes"` (padrão): **rastreia as escritas** na fase de decisão, sem copiar
    nem reexecutar. O `__setattr__` das classes dos agentes, dos espaços e da
    simulação é embrulhado durante o lote, e escritas em outro agente, espaço ou
    simulação são registradas com o autor (`threading.local` guarda o dono do
    item). Uma impressão digital rasa (identidade e tamanho dos contêineres) dos
    espaços e da simulação pega mudanças in-place, e o estado de `random`,
    `np.random` e `Simulation.random` antes e depois pega sorteios compartilhados.
    Não vê mudanças dentro de contêineres de outros agentes nem de arrays numpy.
    Classes embutidas (por exemplo `SimpleNamespace`) não podem ser embrulhadas e
    contam só com a impressão digital.
  * `"replay"`: a primeira versão (decidir na ordem inversa, restaurar e comparar),
    agora com **um único memo** de `deepcopy` para todos os alvos (antes, um objeto
    compartilhado por dois agentes, como um contrato, voltava como duas cópias) e
    `_same_state` **seguro contra ciclos** (antes, recursão exponencial em grafos
    cíclicos; e o `==` de dataclasses/`SimpleNamespace` recursava sem controle).
    Continua caro e pode separar o estado dos agentes de referências externas: só
    para modelos pequenos.
  * Por que mudou: na primeira versão, no AB-SFC reduzido (o modelo de
    `ecosimpy-benchmark`, com 400 famílias, 10+4 firmas e 3 bancos), a verificação
    de **um** lote não terminou em 20 min (a run normal leva 0,1 s). As causas eram
    a comparação exponencial e as cópias com memo por alvo. Com `"writes"`, a run
    inteira verificando todos os lotes levou 0,2 s; o `"replay"` corrigido, com 1
    lote, 0,8 s.
  * Achados no AB-SFC (`"writes"`, passo 0): o `step` das famílias chama
    `Labor_Market.initial_allocation()` (uma vez por run, controlado pela flag
    `allocated` do mercado), que escreve `unemployed`, `labor_qnt`, ... de todas
    as outras famílias; as firmas de bens de consumo escrevem nos bancos (`L_bt`,
    `NW`) e nas famílias (contratação); o governo escreve nos bancos e no banco
    central (títulos). **O modelo não segue o contrato**: em `"threads"` haveria
    corridas (duas famílias poderiam ver `allocated == False` ao mesmo tempo).
    Mesmo em série, `"two_phase"` muda o que se observa: `unemployed` e
    `labor_qnt` de 99 das 2400 linhas, porque a observação acontece depois de as
    firmas contratarem. O benchmark também **não é reprodutível com a mesma
    semente**: no próprio `MixedSchedule`, `Bank_obs1` (`pi_bt`, `T_bt`,
    `div_bt`) e `National_Accounts_obs1` mudam entre execuções, e por isso
    `Government_obs1` também. Os demais observers são idênticos entre
    `MixedSchedule` e `EventSchedule` serial.
* Benchmark (CPython 3.15 **com GIL**, 20 núcleos; não há interpretador
  free-threaded instalado: o teste free-threaded fica pendente). 400 agentes:
  | carga do `step()` | serial | two_phase | threads ×4 | threads ×8 |
  |---|---|---|---|---|
  | Python puro (laço) | 0,80 s | 0,71 s | 0,99 s (0,81×) | 1,29 s (0,62×) |
  | numpy `eigvalsh` 120×120 (BLAS 1 thread) | 1,94 s | 1,94 s | 2,40 s (0,81×) | 2,72 s (0,71×) |
  | `time.sleep(1 ms)` (E/S) | 1,08 s | — | 0,28 s (3,9×) | 0,14 s (7,5×) |

  Com o GIL, threads só ganham em `step()` que libera o GIL (E/S). Nesta build do
  numpy, `eigvalsh` não ganhou. Para computação em Python, o ganho depende de
  um interpretador free-threaded (abaixo) ou dos runs paralelos da fase 5.
* **Teste free-threaded (2026-12-11)**: `/usr/bin/python3.15t` (3.15.2, build
  free-threading do Fedora), num venv com numpy 2.5.5, pandas 3.1.2, pyarrow
  26.0.1 e tqdm; o GIL continua desligado depois de importá-los
  (`sys._is_gil_enabled()` é `False`). i9-13900H: 6 núcleos P (12 threads) + 8 E.
  * Suíte: 695 testes passam (3 vezes a suíte inteira e 20 vezes
    `test_threads`, `test_two_phase` e `test_event_schedule`, sem falhas
    intermitentes). A primeira execução achou **uma corrida que o GIL escondia**: num
    lote verificado pelo `check_parallel`, o modelo de teste que viola o contrato
    (`market.total += 1` no `step`) perdia incrementos. Correção: um lote
    verificado é decidido na thread principal, na ordem do lote (também com
    `"threads"`). A verificação fica determinística, o lote suspeito não tem corrida
    e a detecção não muda (ela vem do `__setattr__` e das impressões digitais,
    não do paralelismo). Documentado em `docs/api*.md`.
  * Benchmark (mesmo script, 400 agentes, 10 passos, BLAS com 1 thread; mesma
    sessão nos dois interpretadores):
    | carga do `step()` | interpretador | serial | two_phase | threads ×4 | ×8 | ×16 |
    |---|---|---|---|---|---|---|
    | Python puro (3000 iterações) | com GIL | 0,68 s | 0,69 s | 1,27 s (0,54×) | 1,27 s (0,54×) | 1,79 s (0,38×) |
    | Python puro (3000 iterações) | free-threaded | 0,75 s | 0,74 s | 0,22 s (3,5×) | 0,20 s (3,6×) | 0,15 s (4,9×) |
    | numpy `eigvalsh` 120×120 | com GIL | 1,96 s | 1,95 s | 2,40 s (0,82×) | 3,92 s (0,50×) | 5,07 s (0,39×) |
    | numpy `eigvalsh` 120×120 | free-threaded | 1,67 s | 1,67 s | 0,56 s (3,0×) | 0,52 s (3,2×) | 0,46 s (3,7×) |
    | Python puro (30000 iterações, 5 passos) | free-threaded | 3,92 s | — | 1,20 s (3,3×) | 0,87 s (4,5×) | 0,60 s (6,5×) |

    O serial sem GIL é ~10% mais lento em Python puro (custo conhecido do build
    free-threaded). Com pouca carga por lote (~70 ms por passo) o ganho para em ~3,6×
    a partir de 8 threads: o custo fixo de cada lote (submeter os pedaços, juntar
    buffers e diferidos, observar) pesa. Com 10× mais carga, chega a 6,5× com 16.
    Os núcleos E e o SMT limitam a escala acima de 6–8 threads.

**Fase 5: runs paralelos com processos (opcional, maior ganho)** ✅ concluída em 2026-12-11
* `run_simulation(parallel_runs=N)`: cada tarefa é `(app_dir, scenario_name, run_nr, seed)`;
  cada processo cria a própria `Simulation`; observers gravam por run; concatenação no fim.
* Exige `reset_each_run: true` (aviso ou erro se for falso).
* Testes: mesmas observações (a menos da ordem das linhas) que a execução serial.
* Decisões e desvios:
  * API: `run_simulation(parallel_runs=None)` e `execute_simulation(parallel_runs=None)`;
    o padrão vem de `simulation_parameters.parallel_runs` (senão 1). O argumento tem
    precedência. Valor que não seja int positivo (inclusive `bool`) → `ValueError`.
  * **Semente por execução** (`Simulation.seed_run(scenario, run_nr)`): para um processo
    reproduzir a execução *k* sem rodar as anteriores, com semente os geradores
    (`random`, `np.random`, `simulation.random`) passam a ser iniciados de novo no começo
    de cada cenário e de cada execução, com uma semente derivada de
    `SeedSequence(seed, spawn_key=(0, cenário, execução))` (o prefixo 0 separa das chaves
    de `agent_rng`). Isso **muda a sequência sorteada em série** em relação à fase 0,
    mas só com semente (recurso desta branch, ainda não publicado); sem semente nada
    muda. Efeito colateral bom: a execução 1 é a mesma com 2 ou com 3 execuções.
  * `Scenario.execute_run(run_nr)` (semente + `pre_run` + `run`) é usado tanto por
    `execute_scenario` quanto pelo processo. Novo parâmetro de cenário
    `reset_spaces_each_run` (padrão `false`): com `reset_each_run`, também sorteia de
    novo as variáveis dos espaços. Sem ele, as variáveis dos espaços passam de uma
    execução para a seguinte no modo serial, e o paralelo não as reproduz.
  * Processo (`_execute_one_run`, função de módulo): `ProcessPoolExecutor` com
    `"spawn"` (seguro com threads e igual em todos os sistemas). O processo cria
    `Simulation(**init_args, clean_run=False, seed=seed)`, aponta `path_to_runs` para
    `runs/.parallel_runs_*/scenario<i>_run<r>/` e roda `initialize_simulation`,
    `pre_simulation`, `pre_scenario`, `execute_run`, `post_scenario`, `post_simulation`.
    stdout/stderr do processo são descartados.
  * Junção: o processo principal acrescenta os arquivos na ordem (cenário, execução)
    com o novo `Observer.append_file(filename)` (lê o parquet e escreve no
    `ParquetWriter` do observador). O resultado é **um arquivo por observador, com o
    mesmo nome e as mesmas linhas na mesma ordem do serial** (menos a coluna `time`, de
    relógio). O diretório temporário é apagado no `finally`.
  * `reset_each_run: false` com mais de uma execução: as execuções do cenário rodam em
    série no processo principal, com mensagem (em vez de erro). Sem semente, uma
    semente é sorteada (`secrets.randbits(63)`) e impressa.
  * Erros: a exceção do processo sobe no principal com nota "in the run R of the
    scenario S"; as tarefas pendentes são canceladas. `BrokenProcessPool` ganha uma
    nota sobre `if __name__ == "__main__":`, que é obrigatório: no "spawn" cada processo
    importa de novo o script principal (sem a proteção, o benchmark quebrou assim).
  * **Ressalva de equivalência:** cada execução paralela parte de uma simulação nova.
    No serial, o que não é variável do cenário (atributos do `__init__`, históricos,
    espaços sem `reset_spaces_each_run`, estado das variáveis do cenário) passa de uma
    execução para a seguinte. Para esses modelos o paralelo dá resultados diferentes
    (estatisticamente equivalentes) do serial. O El Farol era um caso assim: ele
    reiniciava `memory`, `strategy` e `frequency` dentro do passo 0 de cada nova
    execução (`Player.dev_step` com `has_played`), intercalado com os sorteios dos
    outros jogadores. Num processo novo, `has_played` é falso e os valores vinham
    da construção. A execução 0 era idêntica e as demais diferiam. **Corrigido no
    modelo** (`examples/el_farol`): o `Player` reinicia o estado no
    `set_active_scenario`, que o EcoSimpy chama no início do cenário e de cada
    execução, logo depois de `seed_run`. Agora série == `parallel_runs` (5 × 100 e
    20 × 300: idênticos; 20 × 300 em 31,6 s em série, 10,2 s com 4 processos e
    9,2 s com 10). O modelo de teste (golden) reinicia tudo e é idêntico.
  * Testes: `tests/test_parallel_runs.py` (20 testes): paralelo == serial (2 cenários
    × 3 execuções; também com `EventSchedule` `two_phase`), linhas em ordem serial,
    um arquivo por observador e nenhum diretório temporário, mais processos que
    execuções, `parallel_runs` do modelo e precedência do argumento, cenário
    dependente em série, semente sorteada e impressa (e reproduzível), valores
    inválidos, erro numa execução com nota, `seed_run` (independência das execuções
    anteriores, sem semente, sementes distintas) e `Observer.append_file`.
  * Benchmark (El Farol, 20 execuções × 300 passos, 1,8 milhão de linhas, 20 núcleos):
    | `parallel_runs` | 1 | 4 | 10 | 20 |
    |---|---|---|---|---|
    | tempo | 31,0 s | 9,4 s (3,3×) | 7,1 s (4,4×) | 7,4 s (4,2×) |

    Acima de ~10 processos o ganho para: o custo fixo de cada processo (spawn,
    importar numpy/pandas/pyarrow, ler o modelo) e a junção dos arquivos no
    processo principal passam a dominar. Cada processo roda uma só execução; agrupar
    várias execuções por processo é uma otimização possível, não feita.
  * **AB-SFC completo (`ecosimpy-benchmark`, 2026-12-11)**: 8000 famílias, 100+20
    firmas, 10 bancos, 3 execuções × 60 passos, 1,46 milhão de linhas, semente 7,
    BLAS com 1 thread; Python 3.15 com GIL e 3.15t sem GIL.
    | configuração | com GIL | sem GIL | observações vs `MixedSchedule` com GIL |
    |---|---|---|---|
    | `MixedSchedule` | 63,7 s (repetido: 58,2 s) | 63,2 s | idênticas |
    | `EventSchedule` serial | 57,7 s | 70,8 s | idênticas |
    | `EventSchedule` `two_phase` | 59,3 s | 82,0 s | diferem (56 mil linhas de famílias, bancos): momento da observação |
    | `MixedSchedule`, `parallel_runs=3` | 22,2 s (2,6×) | 25,8 s | **idênticas** |
    | `EventSchedule` `threads` ×4/×8/×16 | erro em ~1 s | erro em ~1 s | corridas: o modelo viola o contrato |

    Em cada modo, as observações com e sem GIL são idênticas entre si. Sem GIL, o
    modelo fica até ~35% mais lento (com variação grande entre execuções), e as
    threads não servem para ele. Para chegar a esta tabela, três correções:
    (1) **o modelo não era reprodutível com a mesma semente**: `Bank.clients` era um
    `set` de agentes, que itera na ordem de `id()`, e as somas de depósitos e juros
    mudavam na última casa. Corrigido no `ecosimpy-benchmark` (`dict` ordenado).
    (2) **o `new_run` do modelo não reiniciava todo o estado**: na execução 1 em
    série, famílias e firmas ainda tinham `has_offer`/`demand_satisfied` = `True`,
    `labor_contracted`, `w_ht`, `Se_ct_1`, `inv_ct_1`, ... da execução 0, e o modelo
    testa vários deles com `hasattr`/`getattr`. Corrigido no `ecosimpy-benchmark`:
    `EconomicAgent.new_run` remove os atributos criados nos passos da execução
    anterior e reinicia as flags; `scenarios.json` ganhou
    `"reset_spaces_each_run": true`. (3) **EcoSimpy**: o `pre_run` com
    `reset_spaces_each_run` iniciava os espaços depois dos agentes (o inverso do
    `pre_scenario`); o `new_run` de `NationalAccounts`, chamado na iniciação dos
    agentes, ficava com valores diferentes. Agora os espaços vêm primeiro (teste
    `TestResetSpacesOrder`). As threads quebram com erros variados ("Set changed
    size during iteration", atributos ausentes, "equipment already in the
    capital_stock"), compatíveis com a violação do contrato de duas fases já vista
    pelo `check_parallel`.

---

## 7. Riscos e questões em aberto

1. **Semântica:** o adaptador de ticks reproduz o `MixedSchedule`, mas modelos que
   misturam ticks e eventos contínuos precisam de convenção clara sobre a ordem num
   mesmo instante. Proposta: eventos de usuário com `priority` < 0 vêm antes dos
   agentes, entre 0 e 1 entre agentes e espaços, e > 1 depois dos espaços.
2. **Desempenho do laço em Python:** uma entrada de heap por agente e por tick custa
   mais que o `for` do `MixedSchedule`. O adaptador agenda **um** evento por tick (que
   itera os agentes), e não um por agente, para limitar o custo.
3. **Free-threading** depende de numpy, pandas e pyarrow com wheels `cp3xt`.
   Validado em 2026-12-11 com Python 3.15t (seção 6, fase 4): os wheels existem,
   o GIL fica desligado e as threads ganham 3–6,5×. Só vale para modelos que seguem o
   contrato de duas fases.
4. **Runs não independentes** (`reset_each_run: false`) não podem ser paralelizados
   por processos.
5. **`Event._ids` global** sobrevive entre simulações no mesmo processo; não usar como
   chave de ordenação.
6. **Modelos que violam o contrato de duas fases** (escrevem em espaços no `step()`)
   rodam com threads, mas dão resultados não determinísticos. Mitigação:
   `check_parallel` e documentação.

(Item 1: a convenção de prioridades foi ajustada na fase 1; veja as decisões na seção 6.)
