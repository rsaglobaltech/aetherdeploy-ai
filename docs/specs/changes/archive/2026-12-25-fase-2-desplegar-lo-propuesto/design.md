# Design: fase-2-desplegar-lo-propuesto

> Owner: architect — how the system meets the Discover. Name each acceptance
> criterion (AC-1, AC-2…) where it is answered.

## Modules

- `src/aetherdeploy/providers/aws/services.py` y `src/aetherdeploy/providers/aws/provider.py`: catálogo y propuesta con solo lo que tiene plantilla.
- `src/aetherdeploy/agent/nodes/proposal.py`: valida lo que elige la IA contra el catálogo.
- `src/aetherdeploy/terraform/generator.py`: puerto y ruta de salud del proyecto; comprueba que cada servicio propuesto se genera.
- `src/aetherdeploy/terraform/templates/aws/`: entrada cifrada, imagen, conexión a los datos, registros y vuelta atrás.
- `src/aetherdeploy/agent/nodes/build.py` y `src/aetherdeploy/providers/aws/registry.py`: un único repositorio de imágenes por entorno.
- `src/aetherdeploy/agent/nodes/execution.py`: comprueba qué versión quedó en marcha.

## Mechanisms

- AC-1 — Comparado perfil a perfil: small propone Redis y no lo crea; standard y large proponen SQS y no lo crean. Las plantillas los añaden. Una prueba compara la propuesta con el Terraform de cada perfil.
- AC-2 — El coste sale del catálogo del servicio elegido, no del texto de la IA. Infracost, si está instalado, sigue calculando el coste sobre Terraform.
- AC-3 — Hoy la imagen se sube a `app/prod` y micro, small y large leen `app-prod:latest`. Queda un solo repositorio, creado antes de construir, y el servicio recibe la imagen por su digest. El puerto, hoy siempre 8080, sale del análisis del proyecto. La ruta de salud también: standard usa hoy `/actuator/health` para cualquier aplicación.
- AC-4 — CloudFront es la única entrada y redirige a HTTPS. El balanceador pasa a ser interno, en subredes privadas, y se conecta como VPC origin. Su grupo de seguridad solo admite la lista de direcciones de CloudFront. Así desaparece CKV_AWS_260 sin relajar el control.
- AC-5 — Contraseña efímera de Terraform, escrita con los argumentos `master_password_wo` y `secret_string_wo`: no se guarda en el plan ni en el estado. ECS la lee de Secrets Manager.
- AC-6 — Grupo de CloudWatch y `awslogs` en micro y small, que hoy no los tienen.
- AC-7 — Tras aplicar, los ficheros ya compilados del proyecto se suben al bucket y se invalida la caché de CloudFront. Hoy ningún paso los sube.
- AC-8 — Circuit breaker de ECS con rollback. Tras aplicar, se compara la imagen en marcha con la desplegada. Si no coincide, el despliegue termina con error.

## Channels

El resultado del despliegue añade la imagen en marcha y si hubo vuelta atrás.
La dirección de la aplicación pasa a ser la de CloudFront.

## Decisions

- Contraseña efímera en lugar de la gestionada por RDS que decía el plan. La de RDS se cambia cada siete días de forma predeterminada, y ECS solo la lee al arrancar: la aplicación perdería la conexión. Coste: exige Terraform 1.11 o posterior, y los ficheros generados fijan hoy 1.9.0.
- CloudFront con VPC origin. Rechazado: balanceador público con certificado, porque exige un dominio propio y deja una segunda entrada. Límite de AWS: no admite gRPC ni Lambda@Edge en el origen.
- Entre CloudFront y el balanceador se usa HTTP dentro de la conexión privada de AWS. Cifrar también ese tramo exige un certificado con dominio propio.
- La variante de micro con esta entrada se aplicó en AWS Emulator, y un segundo plan no tuvo cambios. Checkov ya no señaló CKV_AWS_260. No se ha probado en AWS.
- La vuelta atrás cubre la imagen, no las migraciones de base de datos. En el primer despliegue no hay versión anterior a la que volver.
- La vuelta atrás no se puede comprobar en el emulador, porque allí el contenedor no arrancó. Se prueba la configuración generada y la lectura del resultado. La prueba real necesita la cuenta de la fase 3.
- Destruir prod falla hoy por dos causas: falta el nombre de la copia final, y la base de datos o el balanceador tienen protección contra borrado. Se añade el nombre. La protección se mantiene y solo se retira después de que la persona confirme el entorno (REQ-002), justo antes de destruir.
- El repositorio de imágenes lo crea el paso de construcción, no Terraform: destruir un entorno no borra sus imágenes.
- Fuera de esta fase: aplicar el plan guardado y OIDC (fase 3); alarmas, WAF y paneles (fase 4).
