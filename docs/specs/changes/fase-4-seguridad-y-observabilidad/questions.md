# Questions

| # | Question | Blocks | Options seen | Answer | Status |
|---|---|---|---|---|---|
| Q1 | ¿Qué fallos de una imagen impiden desplegar? | REQ-036 | Críticos y graves con arreglo; solo críticos con arreglo; todos | Críticos y graves con arreglo, en todos los entornos reales. | reviewed |
| Q2 | ¿Cuánto puede durar una excepción? | REQ-037 | 30 días; 90 días; sin límite | 30 días como máximo. Se puede renovar con otro cambio en el repositorio. | reviewed |
| Q3 | ¿Qué entornos avisan por correo? | REQ-038 | Solo prod; prod, release y hotfix | Solo prod. Release y hotfix tienen las mismas alarmas, sin correo. | reviewed |
| Q4 | ¿Se puede publicar en prod sin dirección de avisos? | REQ-038 | No; sí, con una advertencia | No. | reviewed |
| Q5 | ¿Cuántos días de copias guarda prod? | REQ-041 | 7; 14; 35, el máximo | 7. | reviewed |
