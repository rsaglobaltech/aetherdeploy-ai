# Delta — observability

## ADDED Requirements

### Requirement: REQ-038 — Un fallo en prod avisa a una persona

El sistema SHALL crear en prod, release y hotfix alarmas de los servicios que tenga el proyecto, SHALL enviar las de prod a la dirección indicada, y SHALL rechazar un despliegue en prod sin esa dirección.

#### Scenario: Una aplicación con base de datos y cola

- GIVEN un proyecto con servidor, base de datos y cola
- WHEN el sistema genera la infraestructura de prod
- THEN hay alarmas de errores, lentitud, copias sanas, base de datos y mensajes fallidos
- AND cada una envía su aviso a la dirección indicada

#### Scenario: Un sitio estático

- GIVEN un sitio estático
- WHEN el sistema genera la infraestructura de prod
- THEN hay una alarma de errores del sitio
- AND no hay alarmas de servicios que no tiene

#### Scenario: Release no envía correos

- GIVEN una release en validación
- WHEN el sistema genera su infraestructura
- THEN tiene las mismas alarmas que prod
- AND ninguna envía correo

#### Scenario: Prod sin dirección de avisos

- GIVEN un proyecto sin dirección de avisos
- WHEN la persona pide el plan de prod
- THEN el sistema lo rechaza y dice cómo indicarla

#### Scenario: La dirección no queda a la vista

- GIVEN una dirección de avisos guardada como secreto de GitHub
- WHEN el sistema prepara el repositorio y despliega en prod
- THEN la dirección no aparece en los ficheros del repositorio ni en los registros
- AND el resultado recuerda que hay que aceptar el correo de confirmación

<!-- specgate:trace status=Implemented feature=features/observability/REQ-038.feature uc='UC-028 Recibir un aviso cuando prod falla' actor=operator kind=functional -->

### Requirement: REQ-039 — Una versión que da errores se retira

El sistema SHALL configurar cada servicio de prod, release y hotfix para volver a la versión anterior cuando la nueva arranque pero dé errores durante el despliegue o en los 5 minutos siguientes.

#### Scenario: Prod vigila los errores al desplegar

- GIVEN un proyecto con servidor
- WHEN el sistema genera la infraestructura de prod
- THEN el servicio vigila la alarma de errores y vuelve atrás si se activa
- AND la vigilancia dura 5 minutos después de sustituir la versión

#### Scenario: El despliegue retirado termina con error

- GIVEN un despliegue en prod que se retira por sus errores
- WHEN el sistema comprueba qué versión está en marcha
- THEN el resultado dice que sigue la versión anterior
- AND el comando termina con un código distinto de 0

<!-- specgate:trace status=Implemented feature=features/observability/REQ-039.feature uc='UC-029 Retirar una versión con errores' actor=operator kind=functional -->

### Requirement: REQ-040 — Cada entorno estable tiene un panel

El sistema SHALL crear en prod, release y hotfix un panel con el tráfico, los errores, la lentitud y el estado de los servicios del proyecto, y SHALL dar su dirección en el resultado.

#### Scenario: El panel de prod

- GIVEN un proyecto con servidor y base de datos
- WHEN el sistema despliega en prod
- THEN el panel muestra tráfico, errores, lentitud, copias en marcha y base de datos
- AND el resultado incluye su dirección

#### Scenario: Feature no tiene panel

- GIVEN una rama feature/pago
- WHEN el sistema genera su infraestructura
- THEN no hay panel ni alarmas

#### Scenario: El coste los incluye

- GIVEN un proyecto que se va a desplegar en prod
- WHEN el sistema muestra el coste
- THEN incluye las alarmas y el panel

<!-- specgate:trace status=Implemented feature=features/observability/REQ-040.feature uc='UC-030 Ver cómo está un entorno' actor=operator kind=functional -->

### Requirement: REQ-043 — Se puede seguir lo que hizo un despliegue

El sistema SHALL enviar las trazas de cada paso cuando la persona las active, SHALL quitar de ellas los secretos, y SHALL terminar el despliegue aunque el destino no responda.

#### Scenario: Trazas activadas

- GIVEN AETHER_OTEL_ENABLED con valor true y un destino que responde
- WHEN la persona ejecuta un despliegue en simulación
- THEN el destino recibe una traza con cada paso

#### Scenario: Un secreto en una traza

- GIVEN las trazas activadas y una clave en el entorno
- WHEN un paso falla con un error que contiene esa clave
- THEN la traza no contiene la clave

#### Scenario: El destino no responde

- GIVEN las trazas activadas y un destino apagado
- WHEN la persona ejecuta un despliegue en simulación
- THEN el despliegue termina con código 0

#### Scenario: Faltan las dependencias

- GIVEN las trazas activadas sin las dependencias de OpenTelemetry
- WHEN la persona ejecuta un comando
- THEN el sistema avisa de qué hay que instalar

<!-- specgate:trace status=Implemented feature=features/observability/REQ-043.feature uc='UC-031 Seguir un despliegue' actor=operator kind=functional -->
