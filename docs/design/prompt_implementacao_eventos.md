# Prompt: implementação da simulação orientada a eventos no EcoSimpy

> Como usar: cole o bloco abaixo no Claude Code, na raiz do repositório EcoSimpy.
> Troque `<FASE>` pela fase desejada (uma de cada vez: 0, 1, 2, 3, 4 ou 5) ou
> escreva "fases 0 a 2". O relatório de referência é
> `docs/design/simulacao_orientada_a_eventos.md`.

---

```text
Contexto
--------
Leia antes de qualquer coisa: @docs/design/simulacao_orientada_a_eventos.md
(é o relatório de avaliação; as seções 3 a 6 são a especificação).
Leia também: @src/EcoSimpy/schedule.py @src/EcoSimpy/event.py
@src/EcoSimpy/agent.py @src/EcoSimpy/simulation.py @src/EcoSimpy/scenario.py
@src/EcoSimpy/space.py @src/EcoSimpy/observer.py @tests/conftest.py
@tests/test_event.py @tests/test_schedule.py

Tarefa
------
Implementar a FASE <FASE> do plano da seção 6 do relatório (simulação orientada
a eventos no EcoSimpy). Não implemente fases posteriores.

Restrições (valem para todas as fases)
--------------------------------------
1. Preservar a API pública listada em "Fica igual" (seção 5 do relatório).
   Em particular:
   - Schedule.execute(scenario_name, step_unit, step_interval, no_of_steps, run_nr)
     mantém a assinatura;
   - ScheduleCreator(model, schedule_def).provided_schedule continua funcionando,
     e MixedSchedule não muda de comportamento;
   - a comparação/igualdade de Event NÃO muda (o desempate é um `seq` interno do
     schedule, numa tupla (time, priority, seq, event) dentro do heap);
   - EventSchedule.collect_event e EventSchedule.events continuam existindo;
   - o esquema dos parquet gerados com MixedSchedule não muda;
   - novas chaves de model.json/scenarios.json são sempre opcionais, com padrão
     que reproduz o comportamento atual.
2. A única quebra permitida é a listada em "Muda (quebra controlada)" (seção 5).
   Se achar necessária outra quebra, PARE e me pergunte antes.
3. Todos os testes existentes têm de passar (`python -m pytest -q`; hoje são 481).
   Não altere testes existentes, exceto TestEventWithSchedule em
   tests/test_event.py, que pode ser reescrita na fase 2.
4. Estilo do projeto: docstrings e comentários em inglês, mensagens de print com
   o sufixo "(<modulo>.py)", sem novas dependências obrigatórias (só a biblioteca
   padrão, numpy, pandas e pyarrow). requires-python >= 3.13.
5. Determinismo: com a mesma semente, a mesma simulação produz as mesmas
   observações. Nenhuma ordem pode depender de id(), hash() ou da ordem de
   término de threads.
6. Não faça commit nem push. No fim, mostre o resumo das mudanças.

Especificação por fase (resumo; os detalhes estão no relatório)
---------------------------------------------------------------
FASE 0: preparação
- Semente configurável: parâmetro opcional `seed` (nos simulation parameters
  do model.json ou nos scenario_parameters; decida e justifique). O padrão
  continua sendo time.time().
- Schedule.__init__(self, name, model, **params): guarda os params conhecidos e
  ignora os outros. ScheduleCreator repassa a definição menos schedule_type e
  schedule_name.
- Teste "golden": a app de conftest.py com MixedSchedule e semente fixa; guardar as
  observações (DataFrame) para comparação nas fases seguintes (fixture
  reutilizável).

FASE 1: EventSchedule serial
- Heap (time, priority, seq, event); now; schedule_event, schedule_at, schedule_in,
  cancel (preguiçoso), cancel_agent_events, pending(), peek_time(), run_until(t).
- execute(): limpa a fila, zera now e seq, define run_nr/scenario_name, agenda os
  eventos iniciais e consome a fila até o horizonte:
    step_unit 'step' -> ticks 0, step_interval, ... < no_of_steps;
    step_unit 'time' -> horizonte contínuo = no_of_steps (só a validação aqui;
                        a semântica completa vem na fase 2).
  Qualquer outro step_unit -> a mesma exceção do MixedSchedule.
- Adaptador de ticks (parâmetro `ticks`, padrão true): um evento AgentTick
  (prioridade 0) por tick, que chama dev_step(k) em simulation.mixed_agents() para
  os agentes que têm dev_step, e um SpaceTick (prioridade 1), que chama
  dev_update(k) em simulation.mixed_spaces(). UM evento por tick, não um por agente.
- tie_break: 'fifo' (padrão) | 'random' (usa simulation.random) para eventos
  com o mesmo (time, priority).
- Atributos lidos pelo Observer: scenario_name, run_nr, step (int, tick corrente),
  get_step(). Barra de progresso tqdm como no MixedSchedule.
- Event.execute: se action for um método ligado com __self__ is agent, não
  antepor o agente.
- Testes novos (tests/test_event_schedule.py): ordem temporal, desempate fifo e
  random (reprodutível com semente), prioridade, cancelamento, horizonte, reset
  entre runs, eventos agendados por eventos, agente morto sem eventos executados,
  step_unit inválido e EQUIVALÊNCIA: a app do conftest com EventSchedule (ticks)
  e com MixedSchedule, mesma semente -> as mesmas observações (fixture golden da
  fase 0).

FASE 2: EventAgent e observação por eventos
- EventAgent(DiscreteEventAgent): step() sem argumentos; on_start(now);
  schedule(delay, action, *args, priority=0, parallel=False, **kwargs);
  schedule_at(time, ...); cancel_events(); set_dead cancela os eventos pendentes.
  Utilitário opcional collect_space_actions(now) (o comportamento do protótipo,
  só se o espaço tiver `actions`). Space.actions = {} como atributo de classe.
- O schedule chama on_start dos agentes que o têm no início de cada run.
- Evento de amostragem periódico (a cada step_interval, por último no instante)
  que observa os agentes EventAgent e os espaços observados; coluna sim_time
  (float64) só nos observers de simulações com EventSchedule. A coluna step
  continua int64 (índice do tick).
- step_unit 'time' completo (eventos com tempo fracionário).
- Event: campos opcionais parallel (bool) e tag (str), ambos com compare=False.
- Reescrever TestEventWithSchedule. Exemplo mínimo testado (por exemplo, uma fila
  M/M/1 ou chegadas de Poisson num mercado) usando a app do conftest.
- Atualizar docs/api.md, docs/api.pt-BR.md, o docstring do pacote em __init__.py
  e o docstring de event.py (remover o "NOT IMPLEMENTED YET").

FASE 3: duas fases (ainda serial)
- DiscreteEventAgent.dev_step = _dev_decide(k) (step) + _dev_commit(k)
  (inform_observers), sem mudar o comportamento.
- EventAgent.decide(now) (padrão: step) e commit(now) (padrão: nada).
- Durante a fase de decisão de um lote: schedule() vai para um buffer por lote,
  mesclado depois da barreira na ordem do lote; enter_simulation/exit_simulation/
  set_dead/Space.enter/Space.exit são adiados e aplicados no commit.
- agent.rng: numpy.random.Generator por agente, derivado da semente da simulação
  por SeedSequence.spawn (determinístico e independente da ordem de criação dos
  agentes dentro da população).
- Testes: em modo de duas fases serial, um modelo conforme dá o mesmo resultado
  com qualquer ordem do lote; mudanças estruturais adiadas são aplicadas
  corretamente.

FASE 4: lote paralelo com threads
- execution: 'serial' (padrão) | 'threads'; max_workers; min_parallel_batch.
- Lote = eventos parallel=True com o mesmo (time, priority); no adaptador de
  ticks, AgentTick vira um lote quando execution == 'threads'.
- ThreadPoolExecutor criado uma vez por run e fechado no fim do run (inclusive
  em caso de exceção); agentes divididos em max_workers blocos; uma exceção numa
  thread é repropagada no thread principal com o nome do agente.
- Observação, commit e mescla de eventos acontecem só na thread principal.
- Lock na geração de Event._ids (ou ids gerados pelo schedule).
- check_parallel (depuração): roda o lote serialmente em duas ordens e avisa se a
  fase de decisão depender da ordem.
- Registrar no log se o GIL está ativo (sys._is_gil_enabled(), quando existir).
- Testes: threads == duas fases serial (mesma semente); repetir N vezes com
  max_workers > 1 sem divergência; check_parallel detecta um modelo que escreve
  em espaço no step().

FASE 5: runs paralelos com processos
- Simulation.run_simulation(parallel_runs=None | int): com N > 1, distribuir
  (scenario_name, run_nr, seed derivada) por ProcessPoolExecutor. Cada processo
  cria a própria Simulation(app_dir, clean_run=False) e roda só aquele run. Os
  observers gravam arquivos por run, concatenados no fim, com o mesmo nome de
  arquivo final da execução serial.
- Exige reset_each_run true: se for false, emitir aviso e rodar em série.
- Testes: observações paralelas == serial (ordenando por scenario, run, step,
  name).

Entrega esperada ao fim da fase
-------------------------------
- Código e testes da fase, com todos os testes passando (mostre a saída final do
  pytest).
- Uma lista curta: arquivos alterados; decisões tomadas onde o relatório deixou
  em aberto; desvios do relatório e o motivo; o que fica para a próxima fase.
- Atualize a seção 6 do relatório marcando a fase como concluída e anotando as
  decisões.
```

---

## Dicas de uso

* **Uma fase por sessão.** As fases 1 e 4 são as maiores. Revise o diff antes de
  passar à próxima.
* **Fase mínima útil:** 0 + 1 já fazem a simulação por eventos funcionar e
  rodar todos os modelos atuais.
* **Planejar antes de codar:** para a fase 4, acrescente ao prompt "Primeiro
  apresente o plano e espere minha aprovação" (ou use o modo de planejamento).
* **Benchmark da fase 4:** rode `ecosimpy-benchmark` num interpretador com GIL e
  num free-threaded (`python3.14t`) para ver o ganho real.
