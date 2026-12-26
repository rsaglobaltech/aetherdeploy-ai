# Design: validacion-en-aws-real

> Owner: architect — how the system meets the Discover. Name each acceptance
> criterion (AC-1, AC-2…) where it is answered.

## Modules

- Ninguno nuevo. Se corrige lo que la prueba descubra en `github/`, `providers/aws/` y las plantillas.

## Mechanisms

- AC-1 — Una aplicación de ejemplo, en un repositorio nuevo, recorre feature, integration, release, hotfix y prod con los workflows generados. El emulador no evalúa permisos como AWS ni ejecuta los contenedores de ECS, así que no sustituye esta prueba.
- AC-2 — Se despliega en prod una imagen que no arranca y se comprueba qué digest sigue en marcha.
- AC-3 — Al terminar se destruyen los entornos y se buscan los recursos por la etiqueta del proyecto. El informe no incluye números de cuenta ni secretos.

## Channels

- Los workflows de GitHub que genera `aetherdeploy github init`.

## Decisions

- Este requisito era REQ-034 de la fase 3. Se separa porque ahora no hay cuenta de AWS, y las demás piezas de la fase están entregadas.
- Hasta superar esta prueba, el uso en producción no está validado.
- Además del recorrido se comprueban el clon de Aurora con cambio de contraseña y los permisos del rol que calcula el plan.
- Si la fase 4 ya está entregada, se comprueban también la llegada de un aviso y la retirada de una versión por sus errores.
- No se crea ningún recurso sin permiso previo de la persona, con el coste estimado delante.
