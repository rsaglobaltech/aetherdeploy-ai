@change:fase-3-entornos-y-versiones
Feature: Ningún arreglo se pierde

  @REQ-033
  Scenario: Un hotfix parte de main
    Given prod con v1.4.0 y release/1.5.0 abierta
    When la persona despliega hotfix/1.4.1 creada desde main
    Then el sistema la acepta

  @REQ-033
  Scenario: Un hotfix con cambios de una release
    Given prod con v1.4.0 y release/1.5.0 abierta
    When la persona despliega hotfix/1.4.1 creada desde release/1.5.0
    Then el sistema la rechaza y dice que debe partir de v1.4.0

  @REQ-033
  Scenario: Aviso a las releases abiertas
    Given v1.4.1 en prod y release/1.5.0 sin ese arreglo
    When termina el despliegue de prod
    Then el sistema avisa de que hay que mezclar main en release/1.5.0

  @REQ-033
  Scenario: Una release sin el arreglo
    Given v1.4.1 en prod y release/1.5.0 sin ese arreglo
    When la persona pide desplegar release/1.5.0 en release
    Then el sistema la rechaza y dice que falta v1.4.1
