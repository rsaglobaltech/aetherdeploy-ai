@change:fase-2-desplegar-lo-propuesto
Feature: Una versión que falla no se queda

  @REQ-024
  Scenario: La versión nueva no arranca
    Given una aplicación en marcha y una versión nueva que no llega a estar sana
    When la persona despliega la versión nueva
    Then vuelve la versión anterior
    And el despliegue termina con error y nombra la versión en marcha

  @REQ-024
  Scenario: El primer despliegue falla
    Given un entorno sin versiones anteriores
    When la primera versión no llega a estar sana
    Then el despliegue termina con error
    And el mensaje dice que no hay versión anterior
