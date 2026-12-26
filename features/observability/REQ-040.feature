@change:fase-4-seguridad-y-observabilidad
Feature: Cada entorno estable tiene un panel

  @REQ-040
  Scenario: El panel de prod
    Given un proyecto con servidor y base de datos
    When el sistema despliega en prod
    Then el panel muestra tráfico, errores, lentitud, copias en marcha y base de datos
    And el resultado incluye su dirección

  @REQ-040
  Scenario: Feature no tiene panel
    Given una rama feature/pago
    When el sistema genera su infraestructura
    Then no hay panel ni alarmas

  @REQ-040
  Scenario: El coste los incluye
    Given un proyecto que se va a desplegar en prod
    When el sistema muestra el coste
    Then incluye las alarmas y el panel
