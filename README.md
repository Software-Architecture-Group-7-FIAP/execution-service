# execution-service

[![Quality gate](https://sonarcloud.io/api/project_badges/measure?project=Software-Architecture-Group-7-FIAP_execution-service&metric=alert_status)](https://sonarcloud.io/summary/overall?id=Software-Architecture-Group-7-FIAP_execution-service) [![Cobertura](https://sonarcloud.io/api/project_badges/measure?project=Software-Architecture-Group-7-FIAP_execution-service&metric=coverage)](https://sonarcloud.io/summary/overall?id=Software-Architecture-Group-7-FIAP_execution-service)

Microsserviço de **Execução e Produção** do sistema da oficina mecânica (Tech Challenge SOAT, Fase 4).

Responsabilidades: catálogo de serviços e peças/insumos, controle de estoque (reserva, baixa, liberação, reposição), fila de execução da OS e acompanhamento de diagnóstico e reparo. Participa da saga orquestrada pelo os-service e avisa o início e o fim da execução.

Visão geral do sistema: [arquitetura da Fase 4](https://github.com/Software-Architecture-Group-7-FIAP/.github/blob/main/docs/arquitetura.md).

## Arquitetura

Hexagonal: o domínio não conhece FastAPI, banco nem filas. Os casos de uso dependem de interfaces (`ports`), e os adaptadores as implementam.

```mermaid
flowchart LR
    gw([API Gateway]) --> api
    os([os-service]) -- "REST: cotação" --> api
    subgraph svc[execution-service]
        api[api<br/>rotas REST] --> app[application<br/>catálogo, estoque, execução, comandos]
        msg[messaging<br/>consumidor SQS] --> app
        app --> dom[domain<br/>catálogo, estoque, execução]
        app --> ports{{ports}}
        ports --> ddb[dynamo<br/>repositórios e outbox]
    end
    ddb --> tab[(DynamoDB)]
    q[[fila auto-shop-execution]] --> msg
    svc -- eventos --> sns{{SNS auto-shop-events}}
```

| Pasta (`src/execution_service`) | Conteúdo |
|---|---|
| `domain` | Entidades imutáveis, regras e transições de status |
| `application` | Casos de uso, mensagens da saga e interfaces (`ports.py`) |
| `adapters` | Implementações: DynamoDB, filas, JWT |
| `api` | Rotas, validação de entrada e tradução dos erros |
| `runtime.py`, `server.py`, `telemetry.py` | Montagem das dependências, partida do container e New Relic |

## Stack

| Item | Escolha |
|---|---|
| Linguagem | Python 3.12 |
| Framework | FastAPI + Uvicorn |
| Ambiente e dependências | [uv](https://docs.astral.sh/uv/) (`uv.lock`) |
| Tarefas | [poethepoet](https://poethepoet.natn.io/): os mesmos comandos rodam local e na CI |
| Qualidade | ruff, pytest + pytest-cov (gate de 80%) |
| Banco | Amazon DynamoDB (single-table, on-demand) |
| Testes do adapter | [moto](https://docs.getmoto.org/) (DynamoDB em memória) |

## Executar localmente

Pré-requisitos: `uv` e Docker.

```bash
uv sync                  # cria .venv com Python 3.12 e as dependências
uv run poe check         # lint + formatação + testes com cobertura
uv run uvicorn execution_service.main:app --reload   # API em http://localhost:8000/docs
```

## Tarefas

| Comando | O que faz |
|---|---|
| `uv run poe lint` | `ruff check` |
| `uv run poe format-check` | Confere a formatação |
| `uv run poe format` | Formata o código |
| `uv run poe test` | pytest com cobertura (falha abaixo de 80%) |
| `uv run poe manifests` | Valida a renderização dos overlays Kustomize |
| `uv run poe security` | Bandit e pip-audit |
| `uv run poe openapi` | Atualiza `docs/openapi.json` |
| `uv run poe check` | lint + formatação + segurança + testes + manifests |
| `uv run poe cluster-local` | Cria o cluster k3d `auto-shop` (uma vez por máquina) |
| `uv run poe deploy-local` | Builda a imagem, importa no k3d e aplica `k8s/overlays/local` |
| `uv run poe undeploy-local` | Remove os recursos do serviço do cluster local |

## Testes e cobertura

`uv run poe test` roda tudo e falha abaixo de 80% de cobertura. A CI repete o teste em todo PR e envia o resultado ao Sonar: [relatório de cobertura](https://sonarcloud.io/component_measures?id=Software-Architecture-Group-7-FIAP_execution-service&metric=coverage).

Organização: `tests/unit` (domínio e estoque), `tests/api` (rotas) e `tests/messaging` (comandos da saga).

## Imagem Docker

```bash
docker build -t execution-service:local .
docker run --rm -p 8000:8000 execution-service:local
```

Imagem multi-stage, roda com usuário não-root (UID 10001) e tem healthcheck em `/health/live`.

## Kubernetes

```
k8s/
  base/                 Deployment, Service, HPA (comuns a todos os ambientes)
  overlays/local/       namespace auto-shop-local, imagem execution-service:local (k3d), ingress /local/execution-service,
                        DynamoDB Local em memória + initContainer que cria a tabela
  overlays/hml/         namespace auto-shop-hml, ingress /hml/execution-service (imagem injetada pelo CD)
  overlays/prod/        namespace auto-shop-prod, ingress /prod/execution-service (imagem injetada pelo CD)
```

- **Deployment**: sem `replicas` (o HPA é a única fonte de escala), probes de liveness/readiness, `requests`/`limits`, usuário não-root, sistema de arquivos somente leitura (`/tmp` em `emptyDir`), sem token de ServiceAccount.
- **Service**: ClusterIP, porta 80 -> 8000. Outros serviços chamam `http://execution-service`.
- **HPA**: 1 a 3 pods, alvo de 70% de CPU (o k3s já inclui o metrics-server).
- **Ingress** (Traefik): `/<ambiente>/execution-service/*` vai para o Service. Um Middleware remove o prefixo, e o ConfigMap define `UVICORN_ROOT_PATH` para o Swagger funcionar atrás dele.
- **ConfigMap**: gerado por overlay (`configMapGenerator`); o hash no nome reinicia os pods quando a configuração muda.

Ambiente local com [k3d](https://k3d.io) (k3s dentro do Docker, a mesma distribuição usada na AWS):

```bash
uv run poe cluster-local    # uma vez por máquina
uv run poe deploy-local
kubectl --context k3d-auto-shop -n auto-shop-local get pods,svc,hpa,ingress
curl http://localhost:8080/local/execution-service/health/ready
```

As tarefas fixam `--context k3d-auto-shop`, então nunca atingem outro cluster configurado no `kubectl`.

## Modelo de dados (DynamoDB)

Uma tabela por ambiente (`auto-shop-execution-<ambiente>`), chaves `PK`/`SK` e um índice `GSI1` para listagens e fila.

| Entidade | PK | SK | GSI1PK / GSI1SK |
|---|---|---|---|
| Serviço do catálogo (com as peças necessárias embutidas) | `SERVICE#<id>` | `META` | `SERVICES` / nome |
| Produto (peça/insumo) | `PRODUCT#<id>` | `META` | `PRODUCTS` / nome |
| Guarda de SKU único | `SKU#<sku>` | `META` | - |
| Reserva de estoque | `ORDER#<os>` | `RESERVATION#<produto>` | - |
| Execução | `ORDER#<os>` | `EXECUTION` | `QUEUE` / `<prioridade>#<entrada>` (só enquanto não finalizada nem cancelada) |
| Outbox de eventos | `OUTBOX` | `<ocorrido em>#<id>` | - |

Por que DynamoDB: acesso sempre por chave (produto, OS) ou listas pequenas, sem joins; transações condicionais garantem a reserva atômica de estoque; custo zero parado (on-demand) e nenhum servidor para administrar.

Estoque: o produto guarda `available_quantity` e `reserved_quantity`. Reserva, liberação e baixa são um único `TransactWriteItems` condicional (tudo ou nada; nunca fica negativo). Reservar de novo a mesma OS devolve a reserva existente. Reserva liberada pode ser refeita; depois da baixa, reservar de novo responde 409 e o estoque não muda. Faltando estoque, a resposta é `SHORTAGE` e nada é reservado (a saga leva a OS para "Aguardando compra").

Cotação: serviço repetido na mesma cotação responde 422, para não cobrar a mão de obra duas vezes.

Execução: `Na fila -> Em diagnóstico -> Em reparo -> Finalizada`, com controle otimista de concorrência. Finalizar dá baixa nas peças reservadas da OS na mesma transação. A fila ordena por prioridade (`Urgente`, `Alta`, `Normal`, `Baixa`) e depois por ordem de chegada.

## Mensageria (saga)

O os-service é o orquestrador (ADR no README dele). Este serviço consome comandos da fila `auto-shop-execution-<ambiente>.fifo` e publica eventos no tópico `auto-shop-events-<ambiente>.fifo`.

| Comando recebido | Efeito | Resposta |
|---|---|---|
| `ReserveStock` | Reserva tudo ou nada | `StockReserved` ou `StockShortage` |
| `EnqueueExecution` | Coloca a OS na fila | - |
| `CancelExecution` (compensação) | Tira da fila e libera o estoque na mesma transação | `ExecutionCancelled`, ou `ExecutionCancelRejected` se a oficina já começou |

| Evento por ação do admin | Quando |
|---|---|
| `ExecutionStarted` | A execução sai de `Na fila` |
| `ExecutionFinished` | Execução finalizada |
| `ExecutionFailed` | A oficina não consegue concluir: as peças voltam ao estoque na mesma transação e a saga reembolsa o cliente |
| `StockReplenished` | Reposição de estoque (a saga tenta de novo as OS em "Aguardando compra") |

- Ordem por OS (FIFO, grupo = id da OS). Comandos são idempotentes; falha repete 5 vezes e vai para a DLQ.
- A resposta é publicada antes de apagar o comando. Eventos de ações do admin são gravados no outbox na mesma transação e publicados em seguida; uma varredura a cada 30 s cobre a queda do pod.
- O consumidor roda numa thread do processo da API, para economizar pods no nó único.

## Endpoints

Swagger:

- [Sempre disponível](https://petstore.swagger.io/?url=https://raw.githubusercontent.com/Software-Architecture-Group-7-FIAP/execution-service/main/docs/openapi.json), só para leitura. Usa o `docs/openapi.json`, e um teste garante que ele acompanha o código.
- [hml](https://api.oficina-workshop.com.br/hml/execution-service/docs) e [prod](https://api.oficina-workshop.com.br/prod/execution-service/docs), com a plataforma ligada.

Admin: `Authorization: Bearer <JWT>` emitido pelo `POST /auth/login` do os-service (HS256, `iss=os-service`, `aud=gateway`). Interno: header `X-Internal-Token`.

| Método | Caminho | Auth | Descrição |
|---|---|---|---|
| GET | `/health/live`, `/health/ready` | - | Health (não acessa o DynamoDB) |
| GET | `/docs` | - | Swagger UI |
| POST, GET | `/services` | admin | Cadastrar e listar serviços do catálogo |
| GET, PUT, DELETE | `/services/{id}` | admin | Detalhar, alterar e remover serviço |
| POST, GET | `/products` | admin | Cadastrar e listar peças/insumos |
| GET, PUT, DELETE | `/products/{id}` | admin | Detalhar, alterar e remover (bloqueado com reserva ativa) |
| POST | `/products/{id}/restock` | admin | Reposição de estoque |
| GET | `/executions/queue` | admin | Fila de execução |
| GET | `/executions/{os}` | admin | Execução da OS |
| POST | `/executions/{os}/diagnosis`, `/repair`, `/finish` | admin | Avança a execução (finish dá baixa no estoque) |
| POST | `/executions/{os}/fail` | admin | Reparo impossível, com motivo: libera as peças e dispara a compensação |
| POST | `/internal/quote` | interno | Cota serviços + peças com preço do catálogo |
| POST | `/internal/reservations` | interno | Reserva estoque da OS (`RESERVED` ou `SHORTAGE`) |
| GET, DELETE | `/internal/reservations/{os}` | interno | Consulta e libera (compensação) as reservas |
| POST | `/internal/executions` | interno | Coloca a OS na fila (idempotente) |

## Infra (Terraform)

`infra/terraform` (state `execution-service/fase4/infra.tfstate`), lendo `/auto-shop/platform/node-role-name` do `k8s-infra`:

- Tabelas `auto-shop-execution-hml` e `auto-shop-execution-prod` (on-demand, sem PITR).
- Fila de comandos e DLQ por ambiente (FIFO, retenção de 14 dias, criptografia SSE-SQS).
- Token interno por ambiente em SSM SecureString (`/auto-shop/execution-service/<ambiente>/internal-token`).
- Policy na role do nó: DynamoDB só nas duas tabelas, leitura de `/auto-shop/execution-service/*` e do `jwt-secret` e `events-topic-arn` do os-service, consumo da própria fila e publicação no tópico.

Aplicação pela pipeline: o merge em `develop` que muda o Terraform roda o `plan`, espera aprovação no environment `infra` e aplica exatamente aquele plano.

## Decisões e riscos aceitos

- **IAM por nó, não por pod.** No k3s todos os pods usam a role da EC2, então um pod de hml consegue ler os segredos de prod e os dos outros serviços. Nomes e valores são separados por ambiente, mas o acesso não. Aceito porque é um nó único, de estudo, sem dados reais; o isolamento por serviço está no backlog.
- **`/internal` e `/docs` respondem no IP público.** O API Gateway não expõe `/internal`, mas a porta 80 da EC2 é aberta, porque o gateway chega por ela. O que protege `/internal` é o `X-Internal-Token` (aleatório, um por serviço e ambiente). Esse trecho é HTTP: o certificado fica na borda.
- **JWT do funcionário em HS256, com segredo compartilhado pelos 3 serviços.** O authorizer do API Gateway só aceita RSA, então cada serviço valida o token. O token do cliente é RS256, emitido pela `lambda-auth`.
- **Rotas `/internal/reservations` e `/internal/executions`:** para operação e testes. O os-service só chama `/internal/quote`; o resto da saga vem pela fila. Usar essas rotas numa OS com saga ativa deixa a saga desatualizada.
- **Máximo de 49 peças diferentes por OS:** finalizar usa 2 operações por peça, e a transação do DynamoDB aceita 100.
- **Tabelas sem PITR e sem proteção contra exclusão**, inclusive em prod: ambiente de estudo, sem dados reais.
- **Primeira criação:** o deploy depende do que o Terraform cria. Num PR que muda os dois, o `apply` espera aprovação e o deploy não espera por ele: aplique antes, ou rode o deploy de novo.

## Observabilidade

New Relic em hml e prod (`newrelic.ini`); no k3d o agente não sobe. `python -m execution_service.server` lê a license key no SSM e inicia o uvicorn com o agente. Sem a chave, o serviço sobe normalmente.

- **Trace pela mensageria**: cada mensagem leva os cabeçalhos W3C no campo `trace`, gravados junto com o outbox. O consumidor abre uma transação no mesmo trace. Uma saga tem vários traces, um por ação humana; `saga_id` e `service_order_id` juntam todos. Todos os traces são guardados, sem amostragem.
- **Logs JSON** no stdout e no New Relic, com `trace.id` e, durante o consumo de mensagens, `saga_id` (no New Relic, `context.saga_id`).
- **Privacidade**: URL, texto das exceções e corpo das requisições não são enviados.

## CI/CD

Workflow reutilizável `python-service-ci.yml` (repo `.github`):

| Evento | Jobs |
|---|---|
| Pull request | lint, Bandit e pip-audit, testes (gate 80%), render dos manifests, `docker build`, Sonar |
| Push em `develop` | os mesmos + push da imagem `ghcr.io/software-architecture-group-7-fiap/execution-service:sha-<commit>` + deploy no environment `hml` |
| Push em `main` | os mesmos + Sonar da `main` + deploy no environment `prod` |

O deploy assume a role AWS `auto-shop-github-deploy` via OIDC (sem secrets), lê o kubeconfig no SSM, aplica `k8s/overlays/<ambiente>` com a imagem do commit, espera o rollout e faz smoke test em `http://<ip-da-plataforma>/<ambiente>/execution-service/health/ready`. A plataforma precisa estar ligada (workflow `platform` no `k8s-infra`).

## Fluxo de branches

- `develop`: homologação (deploy automático em `auto-shop-hml`)
- `main`: produção (deploy automático em `auto-shop-prod`)
- As duas são protegidas; toda mudança entra por Pull Request. A `main` só aceita PR vindo da `develop` (check `from develop`), com 1 aprovação. Environment `hml` só aceita `develop`; `prod` só aceita `main`.
