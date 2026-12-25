# Questions

| # | Question | Blocks | Options seen | Answer | Status |
|---|---|---|---|---|---|
| Q1 | ¿Se elimina el entorno staging, que hoy existe, para dejar solo local, feature, hotfix y prod? | REQ-004 | Eliminarlo (recomendado); conservarlo como quinto entorno | Sí: se elimina staging. Los entornos son local, feature, hotfix y prod. | reviewed |
| Q2 | Checkov bloquea las plantillas micro, small, standard y large por abrir el puerto 80 a internet (CKV_AWS_260). ¿Se mantiene el bloqueo hasta añadir HTTPS en la fase 2? | REQ-007 | Mantener el bloqueo (recomendado); permitir una excepción temporal para esa regla | Sí: se mantiene el bloqueo por CKV_AWS_260 en hotfix y prod hasta añadir HTTPS en la fase 2. | reviewed |
| Q3 | El test test_aws_microservices_selects_eks exige EKS, pero no existe plantilla de EKS y hoy se propone ECS. ¿Qué se hace? | REQ-011 | Mantener ECS y autorizar cambiar ese test (recomendado, no hay clúster); proponer EKS y rechazar el despliegue hasta la fase 6 | Se mantiene ECS para microservicios y se autoriza cambiar test_aws_microservices_selects_eks para que espere ECS. | reviewed |
