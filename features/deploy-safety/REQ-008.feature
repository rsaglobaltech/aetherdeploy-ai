@change:fase-0-seguridad
Feature: La CLI termina deploy y destroy

  @REQ-008
  Scenario: Deploy en simulación
    Given un proyecto Node
    When la persona ejecuta deploy con --env prod y --dry-run y aprueba la propuesta
    Then el comando muestra los pasos y termina con código 0

  @REQ-008
  Scenario: Fallo visible
    Given un despliegue que falla
    When el comando deploy termina
    Then su código de salida es distinto de 0
