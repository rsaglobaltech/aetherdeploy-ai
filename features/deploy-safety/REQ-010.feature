@change:fase-3-entornos-y-versiones
Feature: Promover genera y controla prod

  @REQ-010
  Scenario: Promoción aprobada
    Given un despliegue correcto en release
    When la persona aprueba promover a prod
    Then se genera la infraestructura de prod
    And los controles se ejecutan antes de terraform apply

  @REQ-010
  Scenario: Promoción rechazada
    Given un despliegue correcto en release
    When la persona rechaza promover a prod
    Then no se genera ni se aplica nada en prod

  @REQ-010
  Scenario: Feature no se promueve a prod
    Given un despliegue correcto en feature
    When la persona pide promoverlo a prod
    Then el sistema lo rechaza y dice que antes debe pasar por release o hotfix
