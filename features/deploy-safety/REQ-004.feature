@change:fase-3-entornos-y-versiones
Feature: El entorno es explícito y conocido

  @REQ-004
  Scenario: Reconoce hotfix
    Given una conversación iniciada
    When la persona escribe "elimina el hotfix"
    Then la acción se dirige a hotfix
    And prod no se menciona como destino

  @REQ-004
  Scenario: Reconoce producción en español
    Given una conversación iniciada
    When la persona escribe "despliega en producción"
    Then la acción se dirige a prod

  @REQ-004
  Scenario: Entorno sin indicar
    Given una conversación iniciada
    When la persona escribe "despliega"
    Then el sistema pregunta en qué entorno
    And no se genera infraestructura

  @REQ-004
  Scenario: Entorno mal escrito
    Given un proyecto analizado
    When la persona pide desplegar en porduccion
    Then el sistema rechaza el entorno y muestra los seis válidos

  @REQ-004
  Scenario: Staging deja de ser un entorno válido
    Given un proyecto analizado
    When la persona pide desplegar en staging
    Then el sistema rechaza el entorno y muestra los seis válidos

  @REQ-004
  Scenario: Reconoce release e integration
    Given una conversación iniciada
    When la persona escribe "despliega en release"
    Then la acción se dirige a release
    And prod no se menciona como destino
