# Questions

| # | Question | Blocks | Options seen | Answer | Status |
|---|---|---|---|---|---|
| Q1 | ¿Qué modelo de ramas se usa? | REQ-025, REQ-028, REQ-033 | GitFlow con develop; GitFlow sin develop | Sin develop. Main es producción. Feature/* y bugfix/* no urgentes se mezclan en la release en curso; los fallos urgentes van a main con hotfix/X.Y.Z. Un tag vX.Y.Z en main publica. | reviewed |
| Q2 | ¿Cuántas cuentas de AWS se usan? | REQ-031 | Dos; una sola | Dos: feature e integration en una; release, hotfix y prod en la otra. | reviewed |
| Q3 | ¿Qué despliegues no piden aprobación? | REQ-002, REQ-006, REQ-026 | Solo feature e integration; ninguno | Feature e integration. Integration se actualiza con cada mezcla en su release. El entorno feature se destruye al cerrar su pull request. Release, hotfix y prod piden aprobación. | reviewed |
| Q4 | ¿Qué datos tiene cada entorno? | REQ-026, REQ-032 | Vacíos; copia de prod | Feature e integration, datos de prueba. Release y hotfix son un espejo de prod con una copia temporal protegida. | reviewed |
| Q5 | ¿Con qué proyecto se prueba en AWS real? | REQ-034 | Una aplicación pequeña de ejemplo; un proyecto existente | Una aplicación pequeña de ejemplo en un repositorio nuevo, destruida al terminar y con permiso previo antes de crear recursos. | reviewed |
