@change:fase-3-entornos-y-versiones
Feature: Se aplica el plan aprobado

  @REQ-029
  Scenario: El plan aprobado
    Given un plan calculado para prod
    When la persona lo aprueba
    Then se aplica ese plan sin calcular otro

  @REQ-029
  Scenario: El entorno cambió
    Given un plan aprobado para prod
    When prod cambió después de calcularlo
    Then no se aplica nada y el sistema pide calcular otro

  @REQ-029
  Scenario: El plan caducó
    Given un plan calculado hace más de 24 horas
    When la persona lo aprueba
    Then no se aplica nada y el sistema pide calcular otro

  @REQ-029
  Scenario: El plan no es el aprobado
    Given un plan guardado que alguien ha modificado
    When la persona lo aprueba
    Then no se aplica nada y el sistema dice que no coincide

  @REQ-029
  Scenario: Lo que lee la persona
    Given un plan calculado para prod
    When la persona abre su resumen
    Then ve la versión, lo que se crea, cambia y destruye, y el coste
    And no ve secretos

  @REQ-029
  Scenario: Crear el tag no despliega
    Given una release validada y mezclada en main
    When la persona crea su tag
    Then se calcula el plan de prod
    And prod no cambia hasta que la persona lo aprueba
