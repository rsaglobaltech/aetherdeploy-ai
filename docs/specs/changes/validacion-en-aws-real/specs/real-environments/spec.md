# Delta — real-environments

## ADDED Requirements

### Requirement: REQ-035 — Los entornos funcionan en AWS real

El sistema SHALL superar, en AWS real, el recorrido completo de feature, integration, release, hotfix y prod, incluida la vuelta a la versión anterior, y SHALL dejar constancia del resultado sin publicar identificadores de la cuenta ni secretos.

#### Scenario: Una rama en AWS real

- GIVEN la aplicación de prueba en su repositorio de GitHub
- WHEN se abre un pull request de feature/saludo
- THEN la dirección HTTPS de su entorno responde con el código 200

#### Scenario: Una versión en AWS real

- GIVEN release/1.0.0 validada en release y mezclada en main
- WHEN la persona crea v1.0.0 y aprueba su plan
- THEN la dirección HTTPS de prod responde con el código 200
- AND el digest en marcha es el validado en release

#### Scenario: Un hotfix en AWS real

- GIVEN v1.0.0 en prod
- WHEN la persona valida hotfix/1.0.1, la mezcla en main, crea v1.0.1 y aprueba su plan
- THEN el digest en marcha en prod es el validado en hotfix

#### Scenario: Una versión rota en prod

- GIVEN prod con una versión que funciona
- WHEN se despliega una versión que no arranca
- THEN prod sigue respondiendo con la anterior
- AND el despliegue termina con error

#### Scenario: No queda nada encendido

- GIVEN el recorrido terminado
- WHEN se buscan los recursos del proyecto
- THEN solo quedan los que el sistema anunció que conserva

<!-- specgate:trace feature=features/real-environments/REQ-035.feature uc='UC-025 Comprobar en la nube real' actor=operator kind=functional -->
