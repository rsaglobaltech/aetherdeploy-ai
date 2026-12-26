# Design: fase-4-seguridad-y-observabilidad

> Owner: architect — how the system meets the Discover. Name each acceptance
> criterion (AC-1, AC-2…) where it is answered.

## Modules

- `policy/`: lee el resultado del escáner de imágenes y las excepciones. Decide qué bloquea.
- `docker/` y `agent/nodes/build.py`: escanean la imagen antes de publicarla.
- `terraform/templates/aws/`: alarmas, avisos, panel, copias, cifrado de la caché y cabeceras.
- `providers/aws/services.py`: el coste de alarmas, paneles y copias.
- `github/`: los permisos nuevos, la dirección de avisos y la instalación del escáner.
- `observability.py`: las trazas del propio AetherDeploy.

## Mechanisms

- AC-1 — Grype analiza la imagen entre `docker build` y `docker push`. Al calcular el plan de prod analiza de nuevo el digest validado, porque los fallos se publican después de construir. Bloquea lo grave y lo crítico que tenga arreglo. Si no puede analizar, no se despliega.
- AC-2 — Las excepciones están en `.github/aetherdeploy/exceptions.json`, dentro del repositorio: regla, motivo y fecha límite. Git guarda quién la añadió. `AETHER_ALLOW_POLICY` deja de valer en los entornos reales.
- AC-3 — Alarmas de CloudWatch que avisan por correo con SNS: errores 5xx, latencia y copias sanas del balanceador; CPU y memoria libre de Aurora; mensajes en la cola de fallidos. Cada perfil recibe solo las de los servicios que tiene.
- AC-4 — El servicio de ECS vigila una alarma de errores 5xx durante el despliegue y unos minutos después, y vuelve a la versión anterior. Complementa al control que ya existe, que solo detecta las que no arrancan.
- AC-5 — Un panel de CloudWatch por entorno. Su dirección aparece en el resultado del despliegue.
- AC-6 — `backup_retention_period` pasa de 1 día, el valor de Aurora si no se indica, a 7. La caché usa siempre un tipo que admite cifrado en reposo y en tránsito.
- AC-7 — La política gestionada `SecurityHeadersPolicy` de CloudFront. Respeta las cabeceras que ya envíe la aplicación, salvo `X-Content-Type-Options`, que fija siempre.
- AC-8 — `setup_otel` existe, pero nada la llama: `AETHER_OTEL_ENABLED` no hace nada aunque el README la anuncia. Se conecta, y las trazas pasan por la misma limpieza de secretos que los registros.

## Channels

- La dirección de avisos llega como secreto de GitHub `AETHER_ALERT_EMAIL`, o como variable en local. No se escribe en el repositorio.
- AWS envía un correo de confirmación. Hasta que la persona lo acepta, no llega ningún aviso; el resultado del despliegue lo recuerda.
- El resultado en JSON añade los fallos encontrados, las excepciones usadas y la dirección del panel.

## Decisions

- Grype y no Trivy. En marzo de 2026 se publicaron versiones maliciosas de Trivy y de sus acciones de GitHub (GHSA-69fq-xp46-6x23). Hoy está corregido, pero este escáner se ejecuta con permisos sobre la nube. Grype se instala con versión y SHA-256 fijos.
- La base de datos de Grype ocupa 3,9 GB en disco, medidos con la versión 0.124.0. Alarga cada ejecución, y en un repositorio privado gasta minutos de GitHub. Se medirá el tiempo y se guardará en caché si compensa.
- Solo bloquea lo que tiene arreglo: una imagen base corriente tiene decenas de fallos sin arreglo, y bloquearlos impediría desplegar.
- Un hotfix también se analiza. Si el fallo es anterior y corre prisa, se usa una excepción con fecha.
- Si la alarma ya está activa al empezar un despliegue, ECS no la tiene en cuenta. Así se puede publicar el arreglo de una caída.
- El tiempo de vigilancia se fija de forma explícita: la documentación de AWS no da un valor exacto por defecto.
- Las alarmas de CloudFront se publican en us-east-1. Se usan las del balanceador, en la región del proyecto. Un sitio estático usa las de CloudFront.
- Coste orientativo en us-east-1: 0,10 USD al mes por alarma y 3 USD por panel; AWS incluye gratis 10 alarmas y 3 paneles. Las copias se cobran según su tamaño.
- Los permisos generados en la fase 3 cambian: quien ya los haya aplicado debe aplicarlos otra vez. Hoy nadie los ha aplicado.
- El emulador admite alarmas, avisos por correo y paneles: se aplican y un segundo plan no muestra cambios. No ejecuta los contenedores, así que la retirada por errores y la llegada del correo se comprobarán en `validacion-en-aws-real`.
- Fuera de esta fase: firma de imágenes. Ya se despliega por digest, y prod solo acepta el validado.
- Fuera de esta fase: trazas dentro de la aplicación. Exigen cambiar su código.
- Fuera de esta fase: el cortafuegos web en todos los proyectos. Sigue solo en los que cobran pagos, porque tiene un coste fijo al mes.
- Fuera de esta fase: Prometheus, Loki y Grafana. Pertenecen a Kubernetes y on-premise, en la fase 6.
