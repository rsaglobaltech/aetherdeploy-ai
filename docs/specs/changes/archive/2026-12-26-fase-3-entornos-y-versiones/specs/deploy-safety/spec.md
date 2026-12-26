# Delta — deploy-safety

## MODIFIED Requirements

### Requirement: REQ-002 — Destruir exige confirmar el entorno

El sistema SHALL destruir un entorno solo después de que la persona escriba el nombre exacto de ese entorno en respuesta a una confirmación que lo muestra. Esto se aplica por igual en la conversación, la CLI y el SDK. La única excepción SHALL ser el entorno feature de un pull request, que se destruye al cerrarlo.

#### Scenario: Sin confirmación no se destruye

- GIVEN un entorno prod desplegado
- WHEN la persona pide destruir prod y no escribe su nombre
- THEN Terraform no ejecuta destroy
- AND la persona lee que no se ha destruido nada

#### Scenario: El nombre exacto confirma

- GIVEN un entorno hotfix desplegado
- WHEN la persona pide destruir hotfix y escribe hotfix
- THEN Terraform ejecuta destroy solo en hotfix

#### Scenario: Otro nombre cancela

- GIVEN una confirmación pendiente para destruir hotfix
- WHEN la persona escribe prod
- THEN Terraform no ejecuta destroy en ningún entorno

#### Scenario: Cerrar un pull request no destruye otro entorno

- GIVEN un pull request con su entorno feature, y hotfix y prod desplegados
- WHEN el pull request se cierra
- THEN Terraform ejecuta destroy solo en el entorno feature de ese pull request

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-002.feature kind=functional status=Implemented uc="UC-002 Destruir un entorno" -->

### Requirement: REQ-004 — El entorno es explícito y conocido

El sistema SHALL aceptar únicamente los entornos local, feature, integration, release, hotfix y prod, y SHALL pedir el entorno cuando no se indique, sin usar prod por defecto en ningún canal.

#### Scenario: Reconoce hotfix

- GIVEN una conversación iniciada
- WHEN la persona escribe "elimina el hotfix"
- THEN la acción se dirige a hotfix
- AND prod no se menciona como destino

#### Scenario: Reconoce producción en español

- GIVEN una conversación iniciada
- WHEN la persona escribe "despliega en producción"
- THEN la acción se dirige a prod

#### Scenario: Entorno sin indicar

- GIVEN una conversación iniciada
- WHEN la persona escribe "despliega"
- THEN el sistema pregunta en qué entorno
- AND no se genera infraestructura

#### Scenario: Entorno mal escrito

- GIVEN un proyecto analizado
- WHEN la persona pide desplegar en porduccion
- THEN el sistema rechaza el entorno y muestra los seis válidos

#### Scenario: Staging deja de ser un entorno válido

- GIVEN un proyecto analizado
- WHEN la persona pide desplegar en staging
- THEN el sistema rechaza el entorno y muestra los seis válidos

#### Scenario: Reconoce release e integration

- GIVEN una conversación iniciada
- WHEN la persona escribe "despliega en release"
- THEN la acción se dirige a release
- AND prod no se menciona como destino

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-004.feature kind=functional status=Implemented uc="UC-004 Elegir el entorno" -->

### Requirement: REQ-006 — Todos los canales pasan por los mismos controles

El sistema SHALL ejecutar secretos, políticas, coste, cuotas e imagen, en ese orden, antes de aplicar cambios en feature, integration, release, hotfix y prod, tanto desde la conversación como desde la CLI y el SDK, y SHALL exigir una aprobación explícita de la propuesta. Las únicas excepciones a esa aprobación SHALL ser el entorno feature de un pull request y el despliegue de una release en integration; sus controles se ejecutan igualmente.

#### Scenario: Despliegue desde la conversación

- GIVEN una conversación con una propuesta aprobada para prod
- WHEN la persona escribe /deploy
- THEN los controles se ejecutan antes de terraform apply

#### Scenario: Un control que falla detiene el despliegue

- GIVEN una propuesta aprobada para hotfix
- WHEN el control de políticas falla
- THEN terraform apply no se ejecuta

#### Scenario: Hotfix comprueba credenciales

- GIVEN que no hay credenciales de AWS
- WHEN la persona pide desplegar hotfix
- THEN el sistema pide las credenciales antes de generar cambios

#### Scenario: Feature es un entorno real

- GIVEN una propuesta aprobada para feature
- WHEN la persona escribe /deploy
- THEN los controles se ejecutan antes de terraform apply

#### Scenario: SDK sin aprobación

- GIVEN una llamada al SDK para desplegar prod sin función de aprobación
- WHEN la propuesta está lista
- THEN el despliegue termina sin aplicar cambios

#### Scenario: Un pull request pasa los controles sin aprobación

- GIVEN un pull request de una rama del propio repositorio
- WHEN se despliega en su entorno feature
- THEN los controles se ejecutan antes de terraform apply
- AND un control que falla impide aplicar los cambios

#### Scenario: Integration pasa los controles sin aprobación

- GIVEN un pull request mezclado en release/1.4.0
- WHEN se despliega en integration
- THEN los controles se ejecutan antes de terraform apply

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-006.feature kind=functional status=Implemented uc="UC-006 Desplegar en un entorno real" -->

### Requirement: REQ-007 — Sin escáner no hay despliegue real

El sistema SHALL bloquear un despliegue en feature, integration, release, hotfix o prod cuando ningún escáner de políticas se haya ejecutado correctamente, y SHALL decir qué escáner instalar. El hallazgo CKV_AWS_260 SHALL bloquear el despliegue en feature, integration, release, hotfix y prod.

#### Scenario: Ningún escáner instalado

- GIVEN que ni Checkov ni tfsec están instalados
- WHEN la persona pide desplegar en prod
- THEN el despliegue se detiene antes de crear la imagen
- AND el mensaje nombra Checkov

#### Scenario: Feature sin escáner se detiene

- GIVEN que ni Checkov ni tfsec están instalados
- WHEN la persona pide desplegar en feature
- THEN el despliegue se detiene antes de crear la imagen

#### Scenario: El escáner falla

- GIVEN que Checkov termina con un error de ejecución
- WHEN el sistema comprueba las políticas
- THEN el despliegue se detiene

#### Scenario: El puerto 80 abierto a internet bloquea

- GIVEN una infraestructura de prod en la que Checkov encuentra CKV_AWS_260
- WHEN el sistema comprueba las políticas
- THEN el despliegue se detiene
- AND el mensaje nombra CKV_AWS_260

#### Scenario: Release sin escáner se detiene

- GIVEN que ni Checkov ni tfsec están instalados
- WHEN la persona pide desplegar en release
- THEN el despliegue se detiene antes de crear la imagen

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-007.feature kind=functional status=Implemented uc="UC-006 Desplegar en un entorno real" -->

### Requirement: REQ-010 — Promover genera y controla prod

El sistema SHALL generar la infraestructura propia de prod al promover desde release o hotfix, y SHALL pasarla por los mismos controles que un despliegue directo a prod.

#### Scenario: Promoción aprobada

- GIVEN un despliegue correcto en release
- WHEN la persona aprueba promover a prod
- THEN se genera la infraestructura de prod
- AND los controles se ejecutan antes de terraform apply

#### Scenario: Promoción rechazada

- GIVEN un despliegue correcto en release
- WHEN la persona rechaza promover a prod
- THEN no se genera ni se aplica nada en prod

#### Scenario: Feature no se promueve a prod

- GIVEN un despliegue correcto en feature
- WHEN la persona pide promoverlo a prod
- THEN el sistema lo rechaza y dice que antes debe pasar por release o hotfix

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-010.feature kind=functional status=Implemented uc="UC-008 Promover a producción" -->
