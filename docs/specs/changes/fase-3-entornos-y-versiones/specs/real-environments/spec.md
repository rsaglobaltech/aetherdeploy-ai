# Delta — real-environments

## ADDED Requirements

### Requirement: REQ-025 — La rama decide el entorno

El sistema SHALL desplegar las ramas feature/* y bugfix/* en feature, release/X.Y.Z en integration y después en release, hotfix/X.Y.Z en hotfix, y el tag vX.Y.Z de main en prod, y SHALL rechazar, sin cambiar nada, cualquier otra combinación.

#### Scenario: Una función de la release en curso

- GIVEN una rama feature/total creada desde release/1.4.0
- WHEN se abre su pull request hacia release/1.4.0
- THEN se despliega en un entorno feature propio

#### Scenario: Un fallo que no es urgente

- GIVEN una rama bugfix/total creada desde release/1.4.0
- WHEN se abre su pull request hacia release/1.4.0
- THEN se despliega en un entorno feature propio

#### Scenario: La release reúne los cambios

- GIVEN un pull request de feature/total hacia release/1.4.0
- WHEN se mezcla
- THEN el entorno integration de release/1.4.0 ejecuta el nuevo commit

#### Scenario: Una función dirigida a main

- GIVEN una rama feature/total o bugfix/total
- WHEN se abre su pull request hacia main
- THEN la comprobación falla y dice que debe ir a una release

#### Scenario: Una rama no llega a prod

- GIVEN una rama feature/total
- WHEN la persona pide desplegarla en prod
- THEN el sistema la rechaza y dice que prod solo admite un tag vX.Y.Z de main

#### Scenario: Una versión mal escrita

- GIVEN una rama release/nueva
- WHEN la persona pide desplegarla en release
- THEN el sistema la rechaza y muestra el formato release/X.Y.Z

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-025.feature uc='UC-016 Llevar una rama a su entorno' actor=operator kind=functional -->

### Requirement: REQ-026 — Cada rama de trabajo tiene su propio entorno

El sistema SHALL dar a cada rama feature/* y bugfix/* un entorno feature, y a cada release abierta un entorno integration, con recursos y estado separados de los de otras ramas y con una base de datos sin datos de prod. SHALL destruir el entorno feature cuando se cierre su pull request, y el de integration cuando la persona confirme destruirlo.

#### Scenario: Dos ramas a la vez

- GIVEN dos ramas del mismo proyecto
- WHEN se despliegan las dos en feature
- THEN cada una tiene sus propios recursos, estado y dirección
- AND ninguna cambia los recursos de la otra

#### Scenario: Un nombre de rama largo o con símbolos

- GIVEN dos ramas con nombres largos que empiezan igual
- WHEN el sistema calcula el nombre de sus recursos
- THEN los nombres son distintos y AWS los admite

#### Scenario: Se cierra el pull request

- GIVEN un entorno feature desplegado desde un pull request
- WHEN el pull request se cierra
- THEN se destruye solo ese entorno

#### Scenario: La destrucción falla

- GIVEN un entorno feature cuyo pull request se cierra
- WHEN AWS no permite borrar un recurso
- THEN la ejecución termina con error y nombra lo que queda

#### Scenario: Dos releases abiertas

- GIVEN release/1.4.0 y release/1.5.0 abiertas
- WHEN se mezcla un cambio en release/1.5.0
- THEN solo cambia el entorno integration de release/1.5.0

#### Scenario: Sin datos de clientes

- GIVEN un proyecto con base de datos desplegado en prod
- WHEN se despliega una rama en feature o una release en integration
- THEN su base de datos no procede de la de prod

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-026.feature uc='UC-017 Probar una rama en su entorno' actor=operator kind=functional -->

### Requirement: REQ-027 — El estado de cada entorno es privado y no se corrompe

El sistema SHALL guardar el estado de cada entorno en un almacén cifrado, privado y exclusivo de la cuenta, y SHALL impedir que dos ejecuciones cambien el mismo entorno a la vez.

#### Scenario: El nombre ya existe en otra cuenta

- GIVEN dos cuentas de AWS con un proyecto del mismo nombre
- WHEN cada una prepara su almacén
- THEN los dos almacenes tienen nombres distintos

#### Scenario: Dos ejecuciones a la vez

- GIVEN una ejecución que está cambiando prod
- WHEN otra intenta cambiar prod
- THEN la segunda no cambia nada y dice que el entorno está ocupado

#### Scenario: Un estado anterior a esta versión

- GIVEN un entorno desplegado con el nombre de almacén anterior
- WHEN la persona vuelve a desplegarlo
- THEN el sistema se detiene y explica cómo trasladarlo, sin crear un entorno duplicado

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-027.feature uc='UC-018 Guardar el estado de un entorno' actor=operator kind=functional -->

### Requirement: REQ-028 — A prod llega la versión validada

El sistema SHALL desplegar en prod la misma imagen, identificada por su digest, que terminó bien en release o en hotfix, sin construirla de nuevo, y SHALL rechazar un tag que no esté en main o cuyo código no sea idéntico al validado.

#### Scenario: El tag de una release validada

- GIVEN release/1.4.0 validada en release y mezclada en main sin otros cambios
- WHEN la persona crea el tag v1.4.0 en main y aprueba su plan
- THEN prod usa el mismo digest que release
- AND no se construye ninguna imagen

#### Scenario: Main lleva algo que no se validó

- GIVEN release/1.4.0 validada y main con un cambio que esa release no contenía
- WHEN la persona crea el tag v1.4.0 en main
- THEN el sistema lo rechaza y nombra los ficheros distintos

#### Scenario: Un cambio posterior invalida la validación

- GIVEN release/1.4.0 validada y un bugfix mezclado después en ella
- WHEN se mezcla en main y la persona crea el tag v1.4.0
- THEN el sistema lo rechaza y pide validar la release otra vez

#### Scenario: El tag no coincide con la rama

- GIVEN release/1.4.0 validada y mezclada en main
- WHEN la persona crea el tag v1.5.0
- THEN el sistema lo rechaza y nombra v1.4.0

#### Scenario: Un tag que cambia de commit

- GIVEN la versión v1.4.0 ya desplegada en prod
- WHEN el tag v1.4.0 pasa a otro commit
- THEN el sistema lo rechaza y pide una versión nueva

#### Scenario: Un sitio estático

- GIVEN un sitio estático validado en release
- WHEN la persona despliega su tag en prod
- THEN prod recibe los mismos ficheros

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-028.feature uc='UC-019 Publicar una versión' actor=operator kind=functional -->

### Requirement: REQ-029 — Se aplica el plan aprobado

El sistema SHALL aplicar en release, hotfix y prod el plan exacto que la persona aprobó, y SHALL rechazarlo, sin cambiar nada, si han pasado más de 24 horas, si el entorno ha cambiado desde entonces o si el plan no es el aprobado.

#### Scenario: El plan aprobado

- GIVEN un plan calculado para prod
- WHEN la persona lo aprueba
- THEN se aplica ese plan sin calcular otro

#### Scenario: El entorno cambió

- GIVEN un plan aprobado para prod
- WHEN prod cambió después de calcularlo
- THEN no se aplica nada y el sistema pide calcular otro

#### Scenario: El plan caducó

- GIVEN un plan calculado hace más de 24 horas
- WHEN la persona lo aprueba
- THEN no se aplica nada y el sistema pide calcular otro

#### Scenario: El plan no es el aprobado

- GIVEN un plan guardado que alguien ha modificado
- WHEN la persona lo aprueba
- THEN no se aplica nada y el sistema dice que no coincide

#### Scenario: Lo que lee la persona

- GIVEN un plan calculado para prod
- WHEN la persona abre su resumen
- THEN ve la versión, lo que se crea, cambia y destruye, y el coste
- AND no ve secretos

#### Scenario: Crear el tag no despliega

- GIVEN una release validada y mezclada en main
- WHEN la persona crea su tag
- THEN se calcula el plan de prod
- AND prod no cambia hasta que la persona lo aprueba

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-029.feature uc='UC-020 Aprobar los cambios de un entorno' actor=operator kind=functional -->

### Requirement: REQ-030 — Sin una persona delante, termina con un resultado

El sistema SHALL ofrecer un modo no interactivo que nunca espere una respuesta, que devuelva un código distinto de cero cuando no despliegue lo pedido y que escriba el resultado en un formato que otro programa pueda leer.

#### Scenario: Falta una decisión

- GIVEN una ejecución no interactiva en prod sin plan aprobado
- WHEN el sistema necesita una aprobación
- THEN termina con error sin cambiar nada y dice qué falta

#### Scenario: Resultado legible

- GIVEN un despliegue no interactivo en feature
- WHEN termina
- THEN el resultado contiene el entorno, la dirección, la versión y si tuvo éxito
- AND no contiene secretos

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-030.feature uc='UC-021 Desplegar sin intervención' actor=operator kind=functional -->

### Requirement: REQ-031 — GitHub despliega sin claves guardadas

El sistema SHALL generar, para el repositorio del proyecto, los workflows de sus entornos y los permisos de AWS que necesitan, sin claves permanentes, y SHALL limitar cada permiso a su repositorio y a su entorno. Los permisos de feature e integration SHALL pertenecer a una cuenta de AWS y los de release, hotfix y prod a otra.

#### Scenario: Sin claves

- GIVEN un proyecto preparado para GitHub
- WHEN se revisan sus workflows y la configuración que piden
- THEN no hay claves permanentes de AWS

#### Scenario: Un pull request de un fork

- GIVEN un pull request abierto desde un fork
- WHEN se ejecutan los workflows
- THEN no obtiene acceso a AWS ni despliega nada

#### Scenario: Calcular no permite aplicar

- GIVEN el permiso con el que se calcula el plan de prod
- WHEN se intenta cambiar un recurso de prod con él
- THEN AWS lo rechaza

#### Scenario: Los workflows ya existen

- GIVEN un proyecto cuyos workflows ha modificado una persona
- WHEN el sistema los genera otra vez
- THEN no los sobrescribe sin su permiso

#### Scenario: Un entorno no puede tocar otro

- GIVEN el permiso de AWS del entorno release
- WHEN se usa para cambiar un recurso de prod
- THEN AWS lo rechaza

#### Scenario: La cuenta equivocada

- GIVEN un proyecto con sus dos cuentas configuradas
- WHEN un despliegue de feature recibe credenciales de la cuenta de prod
- THEN se detiene antes de cambiar nada y nombra el entorno

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-031.feature uc='UC-022 Preparar un repositorio de GitHub' actor=operator kind=functional -->

### Requirement: REQ-032 — Release y hotfix son un espejo de prod

El sistema SHALL crear release y hotfix con la misma infraestructura y protecciones que prod y con una copia temporal de sus datos, SHALL darles credenciales propias para los servicios externos, y SHALL destruir la copia con el entorno.

#### Scenario: La misma infraestructura

- GIVEN un proyecto desplegado en prod
- WHEN el sistema genera release
- THEN el tamaño, el número de copias y los servicios son los de prod

#### Scenario: La copia no cambia prod

- GIVEN prod con datos
- WHEN se despliega release y la aplicación escribe en su base de datos
- THEN los datos de prod no cambian

#### Scenario: La primera versión

- GIVEN un proyecto que nunca se ha desplegado en prod
- WHEN se despliega su primera release
- THEN la base de datos nace vacía y el sistema lo dice

#### Scenario: Servicios externos

- GIVEN un proyecto que necesita la clave PAYMENTS_API_KEY
- WHEN se despliega release sin una clave propia para ese entorno
- THEN el sistema se detiene y nombra PAYMENTS_API_KEY
- AND no usa la de prod

#### Scenario: Una release y un hotfix a la vez

- GIVEN release/1.5.0 desplegada en release
- WHEN se despliega hotfix/1.4.1
- THEN hotfix se crea sin cambiar release

#### Scenario: Al terminar

- GIVEN la versión v1.4.0 en prod
- WHEN la persona confirma destruir release
- THEN se destruyen el entorno y su copia de los datos

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-032.feature uc='UC-023 Validar una versión antes de publicarla' actor=operator kind=functional -->

### Requirement: REQ-033 — Ningún arreglo se pierde

El sistema SHALL aceptar en hotfix solo ramas que partan de la versión que está en prod, y SHALL impedir que una release se valide o se publique mientras no contenga todo lo que ya está en main.

#### Scenario: Un hotfix parte de main

- GIVEN prod con v1.4.0 y release/1.5.0 abierta
- WHEN la persona despliega hotfix/1.4.1 creada desde main
- THEN el sistema la acepta

#### Scenario: Un hotfix con cambios de una release

- GIVEN prod con v1.4.0 y release/1.5.0 abierta
- WHEN la persona despliega hotfix/1.4.1 creada desde release/1.5.0
- THEN el sistema la rechaza y dice que debe partir de v1.4.0

#### Scenario: Aviso a las releases abiertas

- GIVEN v1.4.1 en prod y release/1.5.0 sin ese arreglo
- WHEN termina el despliegue de prod
- THEN el sistema avisa de que hay que mezclar main en release/1.5.0

#### Scenario: Una release sin el arreglo

- GIVEN v1.4.1 en prod y release/1.5.0 sin ese arreglo
- WHEN la persona pide desplegar release/1.5.0 en release
- THEN el sistema la rechaza y dice que falta v1.4.1

<!-- specgate:trace status=Implemented feature=features/real-environments/REQ-033.feature uc='UC-024 Arreglar prod con urgencia' actor=operator kind=functional -->

### Requirement: REQ-034 — Los entornos funcionan en AWS real

El sistema SHALL superar, en AWS real, el recorrido completo de feature, integration, release, hotfix y prod, incluida la vuelta a la versión anterior, y SHALL dejar constancia del resultado sin publicar identificadores de la cuenta ni secretos.

#### Scenario: Una rama en AWS real

- GIVEN la aplicación de prueba en su repositorio de GitHub
- WHEN se abre un pull request de feature/saludo
- THEN la dirección HTTPS de su entorno responde con el código 200

#### Scenario: Una versión en AWS real

- GIVEN release/1.0.0 validada en release y mezclada en main
- WHEN la persona crea v1.0.0 y aprueba su plan
- THEN la dirección HTTPS de prod responde con el código 200
- AND el digest en marcha es el validado en release

#### Scenario: Un hotfix en AWS real

- GIVEN v1.0.0 en prod
- WHEN la persona valida hotfix/1.0.1, la mezcla en main, crea v1.0.1 y aprueba su plan
- THEN el digest en marcha en prod es el validado en hotfix

#### Scenario: Una versión rota en prod

- GIVEN prod con una versión que funciona
- WHEN se despliega una versión que no arranca
- THEN prod sigue respondiendo con la anterior
- AND el despliegue termina con error

#### Scenario: No queda nada encendido

- GIVEN el recorrido terminado
- WHEN se buscan los recursos del proyecto
- THEN solo quedan los que el sistema anunció que conserva

<!-- specgate:trace feature=features/real-environments/REQ-034.feature uc='UC-025 Comprobar en la nube real' actor=operator kind=functional -->
