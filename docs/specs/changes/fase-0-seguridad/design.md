# Design: fase-0-seguridad

> Owner: architect — how the system meets the Discover. Name each acceptance
> criterion (AC-1, AC-2…) where it is answered.

## Modules

- `src/aetherdeploy/cli_nlu.py`: acción, negación y entorno.
- `src/aetherdeploy/environments.py` (nuevo): lista única de entornos válidos y su validación.
- `src/aetherdeploy/agent/graph.py`: único recorrido de despliegue y promoción.
- `src/aetherdeploy/agent/nodes/`: `execution.py`, `promotion.py`, `policy.py`, `generation.py`.
- `src/aetherdeploy/cli.py` y `src/aetherdeploy/sdk.py`: piden datos y muestran resultados; sin reglas propias.
- `src/aetherdeploy/analyzers/llm_enricher.py`: oculta los valores antes de crear el texto.
- `src/aetherdeploy/policy/checker.py`: ya informa de los escáneres omitidos; `agent/nodes/policy.py` decide bloquear.
- `src/aetherdeploy/output/renderer.py`: `render_step`, que hoy no existe.

## Mechanisms

- AC-1 — Una función común de destrucción exige el entorno y el nombre escrito. Conversación, CLI y SDK la usan.
- AC-2 — La detección devuelve "sin acción" ante una negación o una duda. Desaparece `deploy` como valor por defecto.
- AC-3 — Se eliminan los valores `prod` por defecto de la CLI, el SDK y el agente. Un entorno vacío produce una pregunta o un error.
- AC-4 — En `.env` y ficheros de configuración se conservan las claves y se ocultan los valores.
- AC-5 — La conversación deja de llamar a `generation_node` y `execution_node` por separado y usa el grafo completo.
- AC-6 — `policy_node` bloquea si ningún escáner termina bien; `run_policy_gate` conserva su resultado actual, que un test existente fija. `AETHER_POLICY_DISABLED` deja de valer en entornos reales.
- AC-7 — `render_step` se implementa, el guardado usa la versión asíncrona de SQLite y la promoción vuelve a generación con `prod`.
- AC-8 — Una comprobación previa rechaza GCP y Azure antes de generar.

## Channels

Se añade a la conversación una petición de confirmación para destruir, que la
interfaz `cli-ui` debe mostrar y responder. No hay API ni colas nuevas.

## Decisions

- Un solo recorrido para todos los canales. Rechazado: repetir los controles en cada canal, porque ya se desincronizaron.
- Bloquear cuando falta el escáner. Rechazado: solo avisar, porque es lo que hoy deja pasar todo.
- El SDK sin función de aprobación deja de aprobar solo, salvo en simulación, como fija un test existente. Es un cambio incompatible para quien ya lo use.
- En esta fase, los entornos reales son hotfix y prod; feature sigue en local hasta la fase 3.
- Fuera de esta fase: AWS Emulator, plantillas, HTTPS, imagen y OpenTelemetry.
