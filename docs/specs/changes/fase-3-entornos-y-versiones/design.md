# Design: fase-3-entornos-y-versiones

> Owner: architect — how the system meets the Discover. Name each acceptance
> criterion (AC-1, AC-2…) where it is answered.

## Modules

- `src/aetherdeploy/environments.py` y `src/aetherdeploy/cli_nlu.py`: los seis entornos y sus nombres en español e inglés.
- `src/aetherdeploy/versions.py` (nuevo): qué entorno corresponde a cada rama o tag y qué versión lleva.
- `src/aetherdeploy/projects.py`: nombre único de cada entorno, a partir del proyecto, el entorno y la rama.
- `src/aetherdeploy/providers/aws/provider.py` y `src/aetherdeploy/terraform/state_backend.py`: almacén del estado por cuenta y bloqueo.
- `src/aetherdeploy/terraform/plans.py` (nuevo) y `src/aetherdeploy/terraform/runner.py`: guardar, comprobar y aplicar un plan.
- `src/aetherdeploy/providers/aws/releases.py` (nuevo): qué commit y digest se validó, en qué entorno y qué versión está en prod.
- `src/aetherdeploy/agent/nodes/build.py` y `src/aetherdeploy/providers/aws/registry.py`: construir una vez por commit y desplegar por digest.
- `src/aetherdeploy/agent/nodes/`, `src/aetherdeploy/agent/graph.py` y `src/aetherdeploy/conversation.py`: rechazos, promoción y plan aprobado.
- `src/aetherdeploy/secrets/` y `src/aetherdeploy/secrets/external.py` (nuevo): credenciales por entorno.
- `src/aetherdeploy/providers/aws/mirror.py` (nuevo): si prod tiene datos que copiar, y retirar la protección de un entorno desde otra máquina.
- `src/aetherdeploy/agent/nodes/approval.py` (nuevo): la decisión de la persona sobre el plan.
- `src/aetherdeploy/agent/nodes/record.py` (nuevo): anota la versión validada o publicada y avisa de lo que queda por hacer.
- `src/aetherdeploy/machine.py` (nuevo): el resultado en JSON del modo no interactivo.
- `src/aetherdeploy/cli.py` y `src/aetherdeploy/sdk.py`: modo no interactivo.
- `src/aetherdeploy/github/` (nuevo): genera los workflows y los permisos de AWS del proyecto.
- `src/aetherdeploy/terraform/templates/aws/`: nombres por entorno, espejo de prod y copia de los datos.

## Mechanisms

- AC-1 — Hoy el estado se guarda en `<proyecto>/<entorno>/terraform.tfstate` y los recursos se llaman `<proyecto>-<entorno>`: dos ramas usan lo mismo. El nombre de feature añade un resumen corto de la rama y respeta el límite de 32 caracteres de los balanceadores.
- AC-2 — Un workflow destruye el entorno al cerrarse el pull request; si falla, queda en rojo y nombra lo que queda. Release y hotfix se destruyen cuando la persona lo confirma, y el sistema recuerda que siguen activos.
- AC-3 — Mezclar en main puede crear un commit nuevo. Se compara el árbol de Git del tag con el del commit validado: si son idénticos, el código es el mismo y se usa su digest, sin reconstruir. Release, hotfix y prod comparten cuenta y repositorio de imágenes. Un sitio estático se guarda como un paquete identificado por su SHA-256.
- AC-4 — `terraform plan -out` guarda el plan y `terraform apply` recibe ese fichero. Terraform ya rechaza un plan si el estado cambió. El sistema añade la caducidad y el SHA-256 que la persona aprueba.
- AC-5 — GitHub se identifica en AWS con OIDC y recibe credenciales temporales. Un rol por entorno y otro para calcular el plan, limitados por repositorio y environment de GitHub.
- AC-6 — Los roles de feature e integration no existen en la cuenta de prod. Los de release y hotfix solo cambian sus recursos y, de prod, solo leen lo necesario para copiar los datos.
- AC-7 — En modo no interactivo, cada punto que hoy pregunta termina con un error que dice qué falta. El resultado se escribe en JSON.
- AC-8 — La copia de prod no sale de su cuenta. Release y hotfix tienen su mismo cifrado y aislamiento de red. Una contraseña nueva sustituye a la de prod.
- AC-9 — La copia de los datos usa un clon de Aurora (`restore_to_point_in_time` con `copy-on-write`): escribir en él no cambia el original. Las credenciales externas se piden por entorno; si falta una, no se despliega.
- AC-10 — Con el historial de Git se comprueba que cada release contenga main antes de validarla. Así un hotfix publicado no desaparece, y main no añade nada sin validar.
- AC-11 — Se prueba en AWS real con la aplicación de ejemplo. El emulador no evalúa permisos como AWS ni ejecuta los contenedores de ECS, así que no sustituye esta prueba.

## Channels

- Pull request de feature o bugfix: despliega y comenta la dirección; al cerrarlo, destruye.
- Cambio en release/*: despliega en su integration. La validación en release la pide la persona, cuando la versión está completa.
- Cambio en hotfix/*: calcula el plan de hotfix. Tag vX.Y.Z en main: calcula el de prod.
- Otro workflow, lanzado a mano con el identificador del plan, lo aplica.
- El resultado añade la versión, el commit, el digest y el identificador del plan.

## Decisions

- GitFlow sin develop. Main es producción: solo recibe releases y hotfixes. En un repositorio cuya rama principal es master, vale lo mismo para master. La release en curso reúne las funciones y los fallos no urgentes, y nace de main.
- Integration es por release, no permanente: dos releases abiertas no se pisan y no hay coste cuando no hay ninguna.
- Entre mezclar en main y aprobar el plan, main va por delante de prod. Un hotfix parte de la versión que está en prod, y el sistema lo comprueba con el tag.
- Release y hotfix son entornos separados: una release en validación no bloquea una urgencia. Cuestan como prod mientras existen.
- Las copias contienen datos personales reales. El anonimizado depende de cada proyecto y queda fuera de esta fase.
- El clon de Aurora se comprobará en AWS real antes de darlo por válido, incluido el cambio de contraseña.
- Bloqueo del estado con `use_lockfile` en S3. Terraform declara obsoleto el bloqueo con DynamoDB, que es el que se usa hoy.
- El nombre del almacén incluye el identificador de la cuenta: los nombres de S3 son globales.
- El plan se guarda cifrado en S3, no como artefacto de GitHub. Terraform advierte que puede contener datos sensibles.
- La aprobación es lanzar a mano el workflow que aplica. GitHub Pro no ofrece revisores obligatorios en repositorios privados; en los públicos se pueden activar además.
- Quien pueda escribir en el repositorio puede lanzarlo, también un agente que use la sesión de `gh` de la persona: el agente debe usar un token sin permiso para lanzar workflows.
- Los tags se protegen con una regla de GitHub. Además, el sistema recuerda qué commit publicó cada versión, por si la regla no está activa.
- GitHub cambió la identidad OIDC de los repositorios creados, renombrados o transferidos después del 15 de julio de 2026. El sistema genera el permiso con el formato que use cada repositorio.
- El rol que calcula el plan es de lectura en los recursos y solo escribe el plan y el bloqueo. Puede tener que leer los secretos que administra Terraform; se comprobará en AWS real y se limitará a esos.
- Preparar cada cuenta exige aplicar una vez los permisos con credenciales de administrador. Lo hace una persona; el sistema genera los ficheros y las instrucciones.
- AetherDeploy no está en PyPI. Los workflows lo instalan desde su repositorio, fijado a un commit. Las acciones de GitHub también se fijan por commit.
- Rechazado: Terraform workspaces para separar ramas. Comparten almacén y permisos, y un error al elegir workspace cambia otro entorno.
- El mensaje de promoción cancelada nombra `aetherdeploy promote`, que no existe. Se corrige aquí.
- Las migraciones de base de datos no se deshacen al volver a una versión anterior.
- El modelo se aplica a los proyectos que despliega AetherDeploy. Su propio repositorio sigue con ramas hacia main.
- Fuera de esta fase: escaneo de imágenes, firma, alarmas y paneles (fase 4); proyectos con varias aplicaciones.
