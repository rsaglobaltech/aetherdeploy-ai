@change:fase-2-desplegar-lo-propuesto
Feature: Los registros se conservan

  @REQ-023
  Scenario: Todos los perfiles con servidor
    Given un proyecto micro, small, standard o large
    When el sistema genera la infraestructura de prod
    Then el servicio envía sus registros a CloudWatch
    And la conservación es de 30 días

  @REQ-023
  Scenario: Conservación en feature
    Given un proyecto con servidor
    When el sistema genera la infraestructura de feature
    Then la conservación es de 7 días
