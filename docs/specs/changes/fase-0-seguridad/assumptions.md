# Assumptions — fase-0-seguridad

| # | Assumption | Used in | Why | Status |
|---|---|---|---|---|
| A1 | Sí: se elimina staging. Los entornos son local, feature, hotfix y prod. | REQ-004 | Q1 | decided |
| A2 | Sí: se mantiene el bloqueo por CKV_AWS_260 en hotfix y prod hasta añadir HTTPS en la fase 2. | REQ-007 | Q2 | decided |
| A3 | Se mantiene ECS para microservicios y se autoriza cambiar test_aws_microservices_selects_eks para que espere ECS. | REQ-011 | Q3 | decided |
