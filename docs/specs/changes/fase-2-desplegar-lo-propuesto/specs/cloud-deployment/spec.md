# Delta — cloud-deployment

## ADDED Requirements

### Requirement: REQ-018 — Se crea lo que se propone

El sistema SHALL proponer solo servicios que pueda crear, SHALL generar la infraestructura de todos los servicios de la propuesta aprobada, y SHALL rechazar las alternativas de la IA que no estén en su catálogo.

#### Scenario: Cada perfil genera lo propuesto

- GIVEN un proyecto de cada perfil de AWS
- WHEN el sistema genera la infraestructura de su propuesta
- THEN cada servicio propuesto tiene su recurso en Terraform

#### Scenario: La IA elige algo que no se puede crear

- GIVEN una propuesta con base de datos
- WHEN la IA la sustituye por un servicio sin plantilla
- THEN la propuesta conserva el servicio original
- AND el sistema explica por qué no aplicó el cambio

#### Scenario: Un proyecto con varias aplicaciones

- GIVEN un proyecto con dos aplicaciones desplegables
- WHEN la persona pide desplegarlo en un entorno real
- THEN el sistema termina antes de generar la infraestructura
- AND el mensaje nombra las aplicaciones encontradas

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-018.feature uc='UC-011 Aprobar una propuesta' actor=operator kind=functional -->

### Requirement: REQ-019 — El coste es el de lo propuesto

El sistema SHALL calcular el coste mostrado con los datos de su catálogo para los servicios de la propuesta, y SHALL ignorar las cifras de la IA.

#### Scenario: La IA da otra cifra

- GIVEN una propuesta en la que la IA cambia un servicio por otro del catálogo
- WHEN la IA indica un coste distinto al del catálogo
- THEN la propuesta muestra el coste del catálogo

#### Scenario: El total es la suma

- GIVEN una propuesta con varios servicios
- WHEN el sistema muestra el total
- THEN el total es la suma de los costes de esos servicios

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-019.feature uc='UC-011 Aprobar una propuesta' actor=operator kind=functional -->

### Requirement: REQ-020 — Se publica lo construido

El sistema SHALL desplegar la imagen que acaba de construir, identificada por su digest, SHALL usar el puerto y la ruta de salud del proyecto, y SHALL subir los ficheros de un sitio estático.

#### Scenario: La imagen es la construida

- GIVEN un proyecto con Dockerfile y una propuesta aprobada
- WHEN el sistema construye la imagen y genera el servicio
- THEN el servicio usa el digest de esa imagen
- AND no usa la etiqueta latest

#### Scenario: El puerto es el del proyecto

- GIVEN una aplicación que escucha en el puerto 3000
- WHEN el sistema genera la infraestructura
- THEN el servicio y el balanceador usan el puerto 3000

#### Scenario: La ruta de salud es la del proyecto

- GIVEN una aplicación Node con perfil standard
- WHEN el sistema genera la infraestructura
- THEN la comprobación de salud no usa la ruta de Spring Boot

#### Scenario: Un sitio estático queda publicado

- GIVEN un sitio estático ya compilado
- WHEN la persona lo despliega
- THEN sus ficheros están en el almacenamiento del sitio
- AND la caché de la entrada se renueva

#### Scenario: Sitio sin compilar

- GIVEN un sitio estático sin ficheros compilados
- WHEN la persona lo despliega
- THEN el despliegue termina antes de aplicar cambios
- AND el mensaje pide compilarlo

#### Scenario: Sin imagen no hay servicio

- GIVEN un proyecto con servidor y sin Dockerfile
- WHEN la persona lo despliega en un entorno real
- THEN el despliegue termina antes de aplicar cambios
- AND el mensaje pide un Dockerfile

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-020.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->

### Requirement: REQ-021 — La única entrada es HTTPS

El sistema SHALL publicar las aplicaciones con servidor en una dirección HTTPS, SHALL redirigir HTTP a HTTPS y SHALL impedir el acceso directo al balanceador desde internet.

#### Scenario: Dirección cifrada

- GIVEN un despliegue de una aplicación con servidor
- WHEN el sistema muestra el resultado
- THEN la dirección de la aplicación empieza por https

#### Scenario: HTTP se redirige

- GIVEN la infraestructura generada para una aplicación con servidor
- WHEN una petición llega por HTTP
- THEN la entrada la redirige a HTTPS

#### Scenario: El balanceador no es público

- GIVEN la infraestructura generada para una aplicación con servidor
- WHEN Checkov la analiza
- THEN el balanceador es interno
- AND no aparece CKV_AWS_260

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-021.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->

### Requirement: REQ-022 — La base de datos queda conectada y protegida

El sistema SHALL entregar a la aplicación la conexión a su base de datos, SHALL mantener la contraseña fuera del estado y del plan de Terraform, y SHALL guardar una copia final al destruir prod.

#### Scenario: La aplicación recibe la conexión

- GIVEN un proyecto con base de datos en cualquier perfil que la incluya
- WHEN el sistema genera el servicio
- THEN el servicio recibe servidor, puerto, nombre, usuario y contraseña
- AND la contraseña llega como referencia a un secreto

#### Scenario: La contraseña no queda en el estado

- GIVEN una infraestructura con base de datos aplicada en AWS Emulator
- WHEN se lee el estado de Terraform
- THEN la contraseña no aparece

#### Scenario: Copia final en prod

- GIVEN una infraestructura de prod con base de datos
- WHEN el sistema genera Terraform
- THEN la base de datos tiene un nombre para la copia final

#### Scenario: Prod se destruye solo tras confirmarlo

- GIVEN un entorno prod con protección contra borrado
- WHEN la persona confirma su destrucción
- THEN el sistema retira la protección y después destruye el entorno

#### Scenario: Sin confirmar, la protección sigue

- GIVEN un entorno prod con protección contra borrado
- WHEN la persona pide destruirlo y no lo confirma
- THEN el sistema no retira la protección ni destruye nada

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-022.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->

### Requirement: REQ-023 — Los registros se conservan

El sistema SHALL guardar los registros de toda aplicación con servidor y SHALL conservarlos 30 días en prod y 7 en los demás entornos.

#### Scenario: Todos los perfiles con servidor

- GIVEN un proyecto micro, small, standard o large
- WHEN el sistema genera la infraestructura de prod
- THEN el servicio envía sus registros a CloudWatch
- AND la conservación es de 30 días

#### Scenario: Conservación en feature

- GIVEN un proyecto con servidor
- WHEN el sistema genera la infraestructura de feature
- THEN la conservación es de 7 días

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-023.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->

### Requirement: REQ-024 — Una versión que falla no se queda

El sistema SHALL volver a la versión anterior cuando la nueva no llegue a estar sana, y SHALL terminar con error indicando qué versión quedó en marcha.

#### Scenario: La versión nueva no arranca

- GIVEN una aplicación en marcha y una versión nueva que no llega a estar sana
- WHEN la persona despliega la versión nueva
- THEN vuelve la versión anterior
- AND el despliegue termina con error y nombra la versión en marcha

#### Scenario: El primer despliegue falla

- GIVEN un entorno sin versiones anteriores
- WHEN la primera versión no llega a estar sana
- THEN el despliegue termina con error
- AND el mensaje dice que no hay versión anterior

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-024.feature uc='UC-006 Desplegar en un entorno real' actor=operator kind=functional -->
