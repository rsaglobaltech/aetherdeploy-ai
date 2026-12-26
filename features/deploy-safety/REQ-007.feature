@change:fase-3-entornos-y-versiones
Feature: Sin escáner no hay despliegue real

  @REQ-007
  Scenario: Ningún escáner instalado
    Given que ni Checkov ni tfsec están instalados
    When la persona pide desplegar en prod
    Then el despliegue se detiene antes de crear la imagen
    And el mensaje nombra Checkov

  @REQ-007
  Scenario: Feature sin escáner se detiene
    Given que ni Checkov ni tfsec están instalados
    When la persona pide desplegar en feature
    Then el despliegue se detiene antes de crear la imagen

  @REQ-007
  Scenario: El escáner falla
    Given que Checkov termina con un error de ejecución
    When el sistema comprueba las políticas
    Then el despliegue se detiene

  @REQ-007
  Scenario: El puerto 80 abierto a internet bloquea
    Given una infraestructura de prod en la que Checkov encuentra CKV_AWS_260
    When el sistema comprueba las políticas
    Then el despliegue se detiene
    And el mensaje nombra CKV_AWS_260

  @REQ-007
  Scenario: Release sin escáner se detiene
    Given que ni Checkov ni tfsec están instalados
    When la persona pide desplegar en release
    Then el despliegue se detiene antes de crear la imagen
