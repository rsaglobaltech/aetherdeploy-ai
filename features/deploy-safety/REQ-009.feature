@change:fase-0-seguridad
Feature: Una sesión guardada se reanuda

  @REQ-009
  Scenario: Guardar y reanudar
    Given un deploy --persist detenido en la aprobación
    When la persona ejecuta resume con el identificador que muestra history
    Then la sesión continúa en la aprobación de la misma propuesta
