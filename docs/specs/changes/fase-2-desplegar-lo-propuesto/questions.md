# Questions

| # | Question | Blocks | Options seen | Answer | Status |
|---|---|---|---|---|---|
| Q1 | El catálogo ofrece seis alternativas sin plantilla: EKS, DynamoDB, RDS PostgreSQL, Redis Serverless, SQS y EventBridge. SQS se añade porque ya se propone siempre. ¿Qué se hace con las otras cinco? | REQ-018 | Retirarlas hasta que cada una tenga plantilla probada (recomendado); crear ya las cinco plantillas | Sí: EKS, DynamoDB, RDS PostgreSQL, Redis Serverless y EventBridge se retiran del catálogo hasta que cada una tenga una plantilla probada. | reviewed |
| Q2 | ¿Qué dirección HTTPS tiene la aplicación? | REQ-021 | La de CloudFront, sin comprar dominio (recomendado); un dominio propio desde ahora | La de CloudFront, sin comprar dominio. | reviewed |
| Q3 | Un proyecto con varias aplicaciones solo despliega una, aunque la propuesta dice varias. ¿Qué se hace en esta fase? | REQ-018 | Rechazarlo con un mensaje claro y resolverlo en una fase propia (recomendado); desplegar ya todas las aplicaciones | Rechazarlo con un mensaje claro que nombre las aplicaciones; se resuelve en una fase propia. | reviewed |
