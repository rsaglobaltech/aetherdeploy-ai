# Deploy Safety

## Requirements

### Requirement: REQ-002 — Destruir exige confirmar el entorno

El sistema SHALL destruir un entorno solo después de que la persona escriba el nombre exacto de ese entorno en respuesta a una confirmación que lo muestra. Esto se aplica por igual en la conversación, la CLI y el SDK.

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

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-002.feature kind=functional status=Implemented uc="UC-002 Destruir un entorno" -->

### Requirement: REQ-003 — Una frase negada o dudosa no actúa

El sistema SHALL tratar como conversación, sin ejecutar ninguna acción, toda frase que niegue una acción o que no pida una de forma clara, en español y en inglés.

#### Scenario: Negación en inglés

- GIVEN una conversación iniciada
- WHEN la persona escribe "don't destroy prod"
- THEN no se inicia ninguna acción

#### Scenario: Negación en español

- GIVEN una conversación iniciada
- WHEN la persona escribe "no despliegues en prod"
- THEN no se inicia ninguna acción

#### Scenario: Frase sin acción

- GIVEN una conversación iniciada
- WHEN la persona escribe "hola"
- THEN no se inicia ningún despliegue

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-003.feature kind=functional status=Implemented uc="UC-003 Pedir una acción en lenguaje natural" -->

### Requirement: REQ-004 — El entorno es explícito y conocido

El sistema SHALL aceptar únicamente los entornos local, feature, hotfix y prod, y SHALL pedir el entorno cuando no se indique, sin usar prod por defecto en ningún canal.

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
- THEN el sistema rechaza el entorno y muestra los cuatro válidos

#### Scenario: Staging deja de ser un entorno válido

- GIVEN un proyecto analizado
- WHEN la persona pide desplegar en staging
- THEN el sistema rechaza el entorno y muestra los cuatro válidos

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-004.feature kind=functional status=Implemented uc="UC-004 Elegir el entorno" -->

### Requirement: REQ-005 — Los secretos no llegan a la IA

El sistema SHALL enviar al modelo de IA los nombres de las variables de los ficheros de entorno y de configuración, y SHALL NOT enviar sus valores.

#### Scenario: Valor de .env

- GIVEN un proyecto cuyo .env contiene DB_PASSWORD=fake-secret-value
- WHEN el sistema prepara el texto para la IA
- THEN el texto contiene DB_PASSWORD
- AND el texto no contiene fake-secret-value

#### Scenario: Valor en la configuración

- GIVEN un proyecto cuyo docker-compose.yml contiene POSTGRES_PASSWORD: fake-secret-value
- WHEN el sistema prepara el texto para la IA
- THEN el texto no contiene fake-secret-value

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-005.feature kind=functional status=Implemented uc="UC-005 Analizar un proyecto" -->

### Requirement: REQ-006 — Todos los canales pasan por los mismos controles

El sistema SHALL ejecutar secretos, políticas, coste, cuotas e imagen, en ese orden, antes de aplicar cambios en feature, hotfix y prod, tanto desde la conversación como desde la CLI y el SDK, y SHALL exigir una aprobación explícita de la propuesta.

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

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-006.feature kind=functional status=Implemented uc="UC-006 Desplegar en un entorno real" -->

### Requirement: REQ-007 — Sin escáner no hay despliegue real

El sistema SHALL bloquear un despliegue en feature, hotfix o prod cuando ningún escáner de políticas se haya ejecutado correctamente, y SHALL decir qué escáner instalar. El hallazgo CKV_AWS_260 SHALL bloquear el despliegue en feature, hotfix y prod.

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

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-007.feature kind=functional status=Implemented uc="UC-006 Desplegar en un entorno real" -->

### Requirement: REQ-008 — La CLI termina deploy y destroy

El sistema SHALL completar los comandos deploy y destroy mostrando cada paso, y SHALL devolver un código de salida distinto de cero cuando la acción falle.

#### Scenario: Deploy en simulación

- GIVEN un proyecto Node
- WHEN la persona ejecuta deploy con --env prod y --dry-run y aprueba la propuesta
- THEN el comando muestra los pasos y termina con código 0

#### Scenario: Fallo visible

- GIVEN un despliegue que falla
- WHEN el comando deploy termina
- THEN su código de salida es distinto de 0

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-008.feature kind=functional status=Implemented uc="UC-006 Desplegar en un entorno real" -->

### Requirement: REQ-009 — Una sesión guardada se reanuda

El sistema SHALL guardar la sesión de deploy cuando se use --persist, mostrarla en history y permitir continuarla con resume.

#### Scenario: Guardar y reanudar

- GIVEN un deploy --persist detenido en la aprobación
- WHEN la persona ejecuta resume con el identificador que muestra history
- THEN la sesión continúa en la aprobación de la misma propuesta

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-009.feature kind=functional status=Implemented uc="UC-007 Reanudar un despliegue" -->

### Requirement: REQ-010 — Promover genera y controla prod

El sistema SHALL generar la infraestructura propia de prod al promover desde feature, y SHALL pasarla por los mismos controles que un despliegue directo a prod.

#### Scenario: Promoción aprobada

- GIVEN un despliegue correcto en feature
- WHEN la persona aprueba promover a prod
- THEN se genera la infraestructura de prod
- AND los controles se ejecutan antes de terraform apply

#### Scenario: Promoción rechazada

- GIVEN un despliegue correcto en feature
- WHEN la persona rechaza promover a prod
- THEN no se genera ni se aplica nada en prod

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-010.feature kind=functional status=Implemented uc="UC-008 Promover a producción" -->

### Requirement: REQ-011 — Un destino sin soporte se rechaza

El sistema SHALL rechazar, antes de generar infraestructura, un despliegue en GCP o Azure, y SHALL decir que solo AWS está disponible. Para microservicios en AWS, el sistema SHALL proponer ECS Fargate mientras no exista una plantilla de EKS.

#### Scenario: Azure se rechaza antes de generar

- GIVEN un proyecto Node
- WHEN la persona pide desplegar en Azure
- THEN el sistema dice que solo AWS está disponible
- AND no se escribe ningún fichero de Terraform

#### Scenario: GCP se rechaza antes de generar

- GIVEN un proyecto Node
- WHEN la persona pide desplegar en GCP
- THEN el sistema dice que solo AWS está disponible
- AND no se escribe ningún fichero de Terraform

#### Scenario: Microservicios en AWS proponen ECS

- GIVEN un proyecto de microservicios
- WHEN el sistema propone una arquitectura en AWS
- THEN el cómputo propuesto es ECS Fargate

<!-- specgate:trace actor=operator feature=features/deploy-safety/REQ-011.feature kind=functional status=Implemented uc="UC-006 Desplegar en un entorno real" -->
