# Questions

| # | Question | Blocks | Options seen | Answer | Status |
|---|---|---|---|---|---|
| Q1 | AWS Emulator pasa al entorno local. ¿Feature se convierte ya en un entorno real de AWS, con los controles de hotfix y prod? | REQ-006, REQ-007 | Sí, ya en esta fase (recomendado): feature queda bloqueado para plantillas con servidor hasta tener HTTPS en la fase 2; no, feature usa también el emulador hasta la fase 3 | Sí: feature pasa a ser un entorno real de AWS en esta fase, con los controles de hotfix y prod. AWS Emulator queda para local. | reviewed |
| Q2 | Amazon actualiza el emulador varias veces al día y no ofrece versiones fijas para descargar. Si una versión nueva rompe la comprobación de plantillas, ¿debe bloquear el pull request? | REQ-016 | Sí, bloquear (recomendado): se ve qué versión falló y se decide; no, solo avisar | Sí: si las plantillas no se aplican en la versión actual de AWS Emulator, la comprobación bloquea el pull request. | reviewed |
