# Delta — deploy-safety

## MODIFIED Requirements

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

<!-- specgate:trace status=Implemented feature=features/deploy-safety/REQ-006.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->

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

<!-- specgate:trace status=Implemented feature=features/deploy-safety/REQ-007.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->
