<!-- specgate:derived — generated from spec.md, features/ and tests. Do not edit by hand: run `specgate matrix`. -->
# Traceability Matrix — aetherdeploy

Map requirements to scenarios, domain model elements, implementation artifacts, and tests.

| Requirement | Scenario ID | Feature file | Use Case | Command/Query | Aggregate | Event | Technical artifact | Test artifact | Status |
|---|---|---|---|---|---|---|---|---|---|
| REQ-001 | SCN-001 | `features/adoption/baseline.feature` | UC-001 Preserve existing behaviour | - | - | - | - | TBD | Draft |
| REQ-018 | - | `features/cloud-deployment/REQ-018.feature` | UC-011 Aprobar una propuesta | - | - | - | - | tests/cloud/test_req_018_proposal.py | Implemented |
| REQ-019 | - | `features/cloud-deployment/REQ-019.feature` | UC-011 Aprobar una propuesta | - | - | - | - | tests/cloud/test_req_019_cost.py | Implemented |
| REQ-020 | - | `features/cloud-deployment/REQ-020.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/cloud/test_req_020_publish.py, tests/emulator/test_req_022_prod.py | Implemented |
| REQ-021 | - | `features/cloud-deployment/REQ-021.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/cloud/test_req_021_https.py | Implemented |
| REQ-022 | - | `features/cloud-deployment/REQ-022.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/cloud/test_req_022_database.py, tests/cloud/test_req_022_doctor.py, tests/emulator/test_req_022_prod.py | Implemented |
| REQ-023 | - | `features/cloud-deployment/REQ-023.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/cloud/test_req_023_logs.py | Implemented |
| REQ-024 | - | `features/cloud-deployment/REQ-024.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/cloud/test_req_024_rollback.py | Implemented |
| REQ-002 | - | `features/deploy-safety/REQ-002.feature` | UC-002 Destruir un entorno | - | - | - | `src/aetherdeploy/agent/state.py` | tests/environments/test_req_026_isolation.py, tests/environments/test_req_030_machine.py, tests/safety/test_req_002_destroy.py | Implemented |
| REQ-003 | - | `features/deploy-safety/REQ-003.feature` | UC-003 Pedir una acción en lenguaje natural | - | - | - | - | tests/safety/test_req_003_unclear_phrases.py | Implemented |
| REQ-004 | - | `features/deploy-safety/REQ-004.feature` | UC-004 Elegir el entorno | - | - | - | - | tests/safety/test_req_004_environment.py | Implemented |
| REQ-005 | - | `features/deploy-safety/REQ-005.feature` | UC-005 Analizar un proyecto | - | - | - | - | tests/safety/test_req_005_llm_secrets.py | Implemented |
| REQ-006 | - | `features/deploy-safety/REQ-006.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/environments/test_req_030_machine.py, tests/safety/test_req_006_same_controls.py, tests/unit/test_preflight.py, tests/unit/test_secrets.py | Implemented |
| REQ-007 | - | `features/deploy-safety/REQ-007.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/safety/test_req_007_policy.py | Implemented |
| REQ-008 | - | `features/deploy-safety/REQ-008.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/safety/test_req_008_cli.py | Implemented |
| REQ-009 | - | `features/deploy-safety/REQ-009.feature` | UC-007 Reanudar un despliegue | - | - | - | - | tests/safety/test_req_009_resume.py | Implemented |
| REQ-010 | - | `features/deploy-safety/REQ-010.feature` | UC-008 Promover a producción | - | - | - | - | tests/safety/test_req_010_promotion.py | Implemented |
| REQ-011 | - | `features/deploy-safety/REQ-011.feature` | UC-006 Desplegar en un entorno real | - | - | - | - | tests/safety/test_req_011_unsupported.py, tests/unit/test_providers.py | Implemented |
| REQ-012 | - | `features/local-environment/REQ-012.feature` | UC-009 Desplegar en local | - | - | - | - | tests/emulator/test_local_deploy.py, tests/local/test_req_012_emulator.py | Implemented |
| REQ-013 | - | `features/local-environment/REQ-013.feature` | UC-009 Desplegar en local | - | - | - | - | tests/emulator/test_local_deploy.py, tests/local/test_req_013_never_aws.py | Implemented |
| REQ-014 | - | `features/local-environment/REQ-014.feature` | UC-009 Desplegar en local | - | - | - | - | tests/emulator/test_local_deploy.py, tests/local/test_req_014_any_folder.py | Implemented |
| REQ-015 | - | `features/local-environment/REQ-015.feature` | UC-009 Desplegar en local | - | - | - | - | tests/emulator/test_local_deploy.py, tests/local/test_req_015_projects_apart.py | Implemented |
| REQ-016 | - | `features/local-environment/REQ-016.feature` | UC-010 Comprobar las plantillas | - | - | - | - | tests/emulator/test_req_016_templates.py | Implemented |
| REQ-017 | - | `features/local-environment/REQ-017.feature` | UC-009 Desplegar en local | - | - | - | - | tests/local/test_req_017_telemetry.py | Implemented |
| REQ-025 | - | `features/real-environments/REQ-025.feature` | UC-016 Llevar una rama a su entorno | - | - | - | - | tests/environments/test_req_025_branch.py | Implemented |
| REQ-026 | - | `features/real-environments/REQ-026.feature` | UC-017 Probar una rama en su entorno | - | - | - | - | tests/environments/test_req_026_isolation.py, tests/environments/test_req_030_machine.py | Implemented |
| REQ-027 | - | `features/real-environments/REQ-027.feature` | UC-018 Guardar el estado de un entorno | - | - | - | - | tests/emulator/test_req_031_account.py, tests/environments/test_req_027_state.py | Implemented |
| REQ-028 | - | `features/real-environments/REQ-028.feature` | UC-019 Publicar una versión | - | - | - | - | tests/environments/test_req_028_version.py | Implemented |
| REQ-029 | - | `features/real-environments/REQ-029.feature` | UC-020 Aprobar los cambios de un entorno | - | - | - | - | tests/emulator/test_req_031_account.py, tests/environments/test_req_029_plan.py, tests/environments/test_req_030_machine.py | Implemented |
| REQ-030 | - | `features/real-environments/REQ-030.feature` | UC-021 Desplegar sin intervención | - | - | - | - | tests/environments/test_req_030_machine.py | Implemented |
| REQ-031 | - | `features/real-environments/REQ-031.feature` | UC-022 Preparar un repositorio de GitHub | - | - | - | - | tests/emulator/test_req_031_account.py, tests/environments/test_req_031_github.py | Implemented |
| REQ-032 | - | `features/real-environments/REQ-032.feature` | UC-023 Validar una versión antes de publicarla | - | - | - | - | tests/cloud/test_req_041_data.py, tests/emulator/test_req_031_account.py, tests/environments/test_req_032_mirror.py | Implemented |
| REQ-033 | - | `features/real-environments/REQ-033.feature` | UC-024 Arreglar prod con urgencia | - | - | - | - | tests/environments/test_req_033_fixes.py | Implemented |
