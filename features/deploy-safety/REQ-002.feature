@change:fase-3-entornos-y-versiones
Feature: Destruir exige confirmar el entorno

  @REQ-002
  Scenario: Sin confirmación no se destruye
    Given un entorno prod desplegado
    When la persona pide destruir prod y no escribe su nombre
    Then Terraform no ejecuta destroy
    And la persona lee que no se ha destruido nada

  @REQ-002
  Scenario: El nombre exacto confirma
    Given un entorno hotfix desplegado
    When la persona pide destruir hotfix y escribe hotfix
    Then Terraform ejecuta destroy solo en hotfix

  @REQ-002
  Scenario: Otro nombre cancela
    Given una confirmación pendiente para destruir hotfix
    When la persona escribe prod
    Then Terraform no ejecuta destroy en ningún entorno

  @REQ-002
  Scenario: Cerrar un pull request no destruye otro entorno
    Given un pull request con su entorno feature, y hotfix y prod desplegados
    When el pull request se cierra
    Then Terraform ejecuta destroy solo en el entorno feature de ese pull request
