@change:fase-2-desplegar-lo-propuesto
Feature: La única entrada es HTTPS

  @REQ-021
  Scenario: Dirección cifrada
    Given un despliegue de una aplicación con servidor
    When el sistema muestra el resultado
    Then la dirección de la aplicación empieza por https

  @REQ-021
  Scenario: HTTP se redirige
    Given la infraestructura generada para una aplicación con servidor
    When una petición llega por HTTP
    Then la entrada la redirige a HTTPS

  @REQ-021
  Scenario: El balanceador no es público
    Given la infraestructura generada para una aplicación con servidor
    When Checkov la analiza
    Then el balanceador es interno
    And no aparece CKV_AWS_260
