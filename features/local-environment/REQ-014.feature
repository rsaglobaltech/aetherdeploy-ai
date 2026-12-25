@change:fase-1-aws-emulator
Feature: Local arranca desde cualquier carpeta

  @REQ-014
  Scenario: Ruta relativa con Dockerfile
    Given un proyecto Node con Dockerfile en la carpeta actual
    When la persona despliega en local sin indicar la ruta
    Then la aplicación responde

  @REQ-014
  Scenario: FastAPI sin Dockerfile
    Given un proyecto FastAPI sin Dockerfile
    When la persona lo despliega en local
    Then sus dependencias se instalan
    And la aplicación responde

  @REQ-014
  Scenario: La aplicación no responde
    Given una aplicación que termina al arrancar
    When la persona la despliega en local
    Then el despliegue termina como fallido y muestra los últimos registros de la aplicación
