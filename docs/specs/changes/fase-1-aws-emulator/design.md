# Design: fase-1-aws-emulator

> Owner: architect — how the system meets the Discover. Name each acceptance
> criterion (AC-1, AC-2…) where it is answered.

## Modules

- `src/aetherdeploy/emulator/__init__.py`, `src/aetherdeploy/emulator/runner.py` y `src/aetherdeploy/emulator/Dockerfile` (nuevos): construyen, inician, comprueban y detienen AWS Emulator.
- `src/aetherdeploy/agent/nodes/execution.py`: `local` arranca la aplicación y aplica Terraform en el emulador; desaparece el recorrido propio de `feature`.
- `src/aetherdeploy/docker/composer.py`: rutas, dependencias y nombre propio por proyecto; desaparecen LocalStack y nginx.
- `src/aetherdeploy/agent/nodes/generation.py`: genera también Terraform para `local`, con estado local.
- `src/aetherdeploy/environments.py`: `feature` pasa a ser un entorno real.
- `src/aetherdeploy/terraform/templates/aws/`: sin direcciones de LocalStack y con una versión de Aurora disponible.
- `src/aetherdeploy/cli_credentials.py`, `src/aetherdeploy/credentials/store.py`, `src/aetherdeploy/conversation.py`, `src/aetherdeploy/cli.py` y `cli-ui/`: sin el token de LocalStack.
- `tests/emulator/` y `.github/workflows/emulator.yml` (nuevos): aplican las cinco plantillas.

## Mechanisms

- AC-1 — Amazon no publica una imagen lista. Se construye una con el Dockerfile de su guía, que instala su paquete oficial. Se inicia con el límite de 2 GiB de esa guía.
- AC-2 — Terraform se ejecuta con un entorno limpio: dirección, certificado, credenciales y configuración del emulador. Las variables y ficheros de AWS de la persona no se heredan. Antes de aplicar se comprueba que el emulador responde. Los puertos se publican solo en `127.0.0.1`.
- AC-3 — La ruta se resuelve antes de usarla. Compose construye desde la raíz del proyecto. Sin Dockerfile, se instalan las dependencias antes de arrancar. El resultado depende de la comprobación de salud que ya existe.
- AC-4 — Cada proyecto tiene un identificador calculado de su ruta. Lo usan el nombre de Compose y su propio emulador, con puertos distintos. El puerto de la aplicación se comprueba antes de arrancar.
- AC-5 — Un trabajo de GitHub Actions en Ubuntu genera, aplica y vuelve a planificar cada perfil. No necesita secretos.
- AC-6 — `feature` entra en `REAL_ENVIRONMENTS`, así que recibe los controles de la fase 0 sin código propio.
- AC-7 — El emulador se inicia con `--telemetry off`.

## Channels

El evento de resultado de la conversación separa las direcciones de la
aplicación de los recursos emulados, y `cli-ui` los muestra aparte.

## Decisions

- Un emulador por proyecto. Rechazado: uno compartido, porque destruir un proyecto obligaría a distinguir sus recursos de los demás. Coste: hasta 2 GiB de memoria por proyecto en marcha.
- La aplicación se ejecuta en Docker Compose, no en el ECS emulado. En la auditoría, el contenedor no arrancó dentro del emulador.
- El emulador guarda todo en memoria: al detenerlo se pierde, y el siguiente despliegue local empieza de cero.
- El emulador no sirve para probar seguridad, según su propia guía. Un despliegue local correcto no sustituye a los controles de los entornos reales.
- Amazon solo ofrece la descarga `LTS/latest`; no se encontró una dirección para una versión fija. Cada comprobación registra la versión usada.
- Fuera de esta fase: HTTPS y el balanceador de standard en prod, imagen de la aplicación y propuesta igual a lo generado (fase 2); cuentas y GitHub Actions de despliegue (fase 3).
