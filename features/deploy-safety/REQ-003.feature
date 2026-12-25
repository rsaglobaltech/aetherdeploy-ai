@change:fase-0-seguridad
Feature: Una frase negada o dudosa no actúa

  @REQ-003
  Scenario: Negación en inglés
    Given una conversación iniciada
    When la persona escribe "don't destroy prod"
    Then no se inicia ninguna acción

  @REQ-003
  Scenario: Negación en español
    Given una conversación iniciada
    When la persona escribe "no despliegues en prod"
    Then no se inicia ninguna acción

  @REQ-003
  Scenario: Frase sin acción
    Given una conversación iniciada
    When la persona escribe "hola"
    Then no se inicia ningún despliegue
