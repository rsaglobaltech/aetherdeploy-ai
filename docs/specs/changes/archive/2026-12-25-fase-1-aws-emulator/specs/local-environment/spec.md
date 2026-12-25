# Delta — local-environment

## ADDED Requirements

### Requirement: REQ-012 — Local usa AWS Emulator

El sistema SHALL aplicar la infraestructura del entorno local en AWS Emulator, sin cuenta de AWS, sin LocalStack y sin pedir credenciales ni tokens, y SHALL arrancar la aplicación en Docker en la misma máquina.

#### Scenario: Despliegue local sin cuenta

- GIVEN una máquina con Docker y Terraform y sin credenciales de AWS
- WHEN la persona despliega un proyecto Node en local
- THEN Terraform crea la infraestructura en AWS Emulator
- AND la aplicación responde en una dirección de localhost

#### Scenario: El resultado distingue lo emulado

- GIVEN un despliegue local terminado
- WHEN el sistema muestra el resultado
- THEN la dirección de la aplicación aparece separada de los recursos emulados

#### Scenario: Falta Docker o Terraform

- GIVEN una máquina sin Terraform
- WHEN la persona pide desplegar en local
- THEN el sistema nombra el programa que falta
- AND no arranca ningún contenedor

#### Scenario: La infraestructura falla

- GIVEN una infraestructura que AWS Emulator rechaza
- WHEN la persona despliega en local
- THEN el despliegue termina como fallido y muestra el error

<!-- specgate:trace status=Implemented feature=features/local-environment/REQ-012.feature uc='UC-009 Desplegar en local' actor=operator kind=functional -->

### Requirement: REQ-013 — Local nunca llega a AWS

El sistema SHALL dirigir a AWS Emulator todas las llamadas del entorno local y SHALL detenerse si no puede hacerlo, aunque la máquina tenga credenciales reales de AWS.

#### Scenario: Hay credenciales reales

- GIVEN una máquina con credenciales de AWS en variables de entorno y en ficheros
- WHEN la persona despliega en local
- THEN Terraform solo recibe las credenciales y la dirección de AWS Emulator

#### Scenario: El emulador no responde

- GIVEN que AWS Emulator no llega a responder
- WHEN la persona despliega en local
- THEN el despliegue se detiene antes de terraform apply

#### Scenario: Solo escucha en esta máquina

- GIVEN un despliegue local en marcha
- WHEN otra máquina de la red intenta conectarse a AWS Emulator
- THEN la conexión se rechaza

<!-- specgate:trace status=Implemented feature=features/local-environment/REQ-013.feature uc='UC-009 Desplegar en local' actor=operator kind=functional -->

### Requirement: REQ-014 — Local arranca desde cualquier carpeta

El sistema SHALL arrancar en local un proyecto indicado con ruta relativa o absoluta, tenga o no Dockerfile, y SHALL dar el despliegue por correcto solo cuando la aplicación responda.

#### Scenario: Ruta relativa con Dockerfile

- GIVEN un proyecto Node con Dockerfile en la carpeta actual
- WHEN la persona despliega en local sin indicar la ruta
- THEN la aplicación responde

#### Scenario: FastAPI sin Dockerfile

- GIVEN un proyecto FastAPI sin Dockerfile
- WHEN la persona lo despliega en local
- THEN sus dependencias se instalan
- AND la aplicación responde

#### Scenario: La aplicación no responde

- GIVEN una aplicación que termina al arrancar
- WHEN la persona la despliega en local
- THEN el despliegue termina como fallido y muestra los últimos registros de la aplicación

<!-- specgate:trace status=Implemented feature=features/local-environment/REQ-014.feature uc='UC-009 Desplegar en local' actor=operator kind=functional -->

### Requirement: REQ-015 — Los proyectos locales no se mezclan

El sistema SHALL mantener separados los contenedores, los datos y la infraestructura emulada de cada proyecto local.

#### Scenario: Dos proyectos a la vez

- GIVEN un proyecto desplegado en local
- WHEN la persona despliega otro proyecto con un puerto distinto
- THEN los dos responden

#### Scenario: Puerto ocupado

- GIVEN un proyecto local que usa el puerto 3000
- WHEN la persona despliega otro proyecto que usa el puerto 3000
- THEN el sistema dice que el puerto 3000 está ocupado
- AND el primer proyecto sigue respondiendo

#### Scenario: Destruir uno conserva el otro

- GIVEN dos proyectos desplegados en local
- WHEN la persona destruye local en el primero y lo confirma
- THEN se eliminan los contenedores y la infraestructura emulada del primero
- AND el segundo sigue respondiendo

<!-- specgate:trace status=Implemented feature=features/local-environment/REQ-015.feature uc='UC-009 Desplegar en local' actor=operator kind=functional -->

### Requirement: REQ-016 — Las plantillas AWS se aplican en el emulador

El proyecto SHALL comprobar en cada pull request que las cinco plantillas de AWS (nano, micro, small, standard y large) se aplican en AWS Emulator sin errores y que un segundo plan no propone cambios. Si alguna falla, la comprobación SHALL bloquear el pull request y SHALL mostrar la versión de AWS Emulator usada.

#### Scenario: Las cinco plantillas se aplican

- GIVEN las cinco plantillas generadas para local
- WHEN la comprobación las aplica en AWS Emulator
- THEN las cinco terminan sin errores

#### Scenario: El segundo plan no tiene cambios

- GIVEN una plantilla aplicada en AWS Emulator
- WHEN la comprobación calcula otro plan
- THEN el plan no propone cambios

#### Scenario: Una plantilla rota se detecta

- GIVEN una plantilla con una versión de Aurora que no existe
- WHEN la comprobación la aplica
- THEN la comprobación falla y nombra la plantilla y la versión de AWS Emulator
- AND el pull request queda bloqueado

<!-- specgate:trace status=Implemented feature=features/local-environment/REQ-016.feature uc='UC-010 Comprobar las plantillas' actor=developer kind=non-functional -->

### Requirement: REQ-017 — El emulador no envía telemetría

El sistema SHALL iniciar AWS Emulator con la telemetría desactivada, salvo que la persona la active de forma explícita.

#### Scenario: Telemetría desactivada al iniciar

- GIVEN una máquina sin configuración de telemetría
- WHEN el sistema inicia AWS Emulator
- THEN lo inicia con la telemetría desactivada

<!-- specgate:trace status=Implemented feature=features/local-environment/REQ-017.feature uc='UC-009 Desplegar en local' actor=operator kind=functional -->
