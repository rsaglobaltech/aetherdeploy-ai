@change:fase-3-entornos-y-versiones
Feature: GitHub despliega sin claves guardadas

  @REQ-031
  Scenario: Sin claves
    Given un proyecto preparado para GitHub
    When se revisan sus workflows y la configuración que piden
    Then no hay claves permanentes de AWS

  @REQ-031
  Scenario: Un pull request de un fork
    Given un pull request abierto desde un fork
    When se ejecutan los workflows
    Then no obtiene acceso a AWS ni despliega nada

  @REQ-031
  Scenario: Calcular no permite aplicar
    Given el permiso con el que se calcula el plan de prod
    When se intenta cambiar un recurso de prod con él
    Then AWS lo rechaza

  @REQ-031
  Scenario: Los workflows ya existen
    Given un proyecto cuyos workflows ha modificado una persona
    When el sistema los genera otra vez
    Then no los sobrescribe sin su permiso

  @REQ-031
  Scenario: Un entorno no puede tocar otro
    Given el permiso de AWS del entorno release
    When se usa para cambiar un recurso de prod
    Then AWS lo rechaza

  @REQ-031
  Scenario: La cuenta equivocada
    Given un proyecto con sus dos cuentas configuradas
    When un despliegue de feature recibe credenciales de la cuenta de prod
    Then se detiene antes de cambiar nada y nombra el entorno
