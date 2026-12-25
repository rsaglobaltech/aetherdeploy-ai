@change:fase-3-entornos-y-versiones
Feature: Sin una persona delante, termina con un resultado

  @REQ-030
  Scenario: Falta una decisión
    Given una ejecución no interactiva en prod sin plan aprobado
    When el sistema necesita una aprobación
    Then termina con error sin cambiar nada y dice qué falta

  @REQ-030
  Scenario: Resultado legible
    Given un despliegue no interactivo en feature
    When termina
    Then el resultado contiene el entorno, la dirección, la versión y si tuvo éxito
    And no contiene secretos
