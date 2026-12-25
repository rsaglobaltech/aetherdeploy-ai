@change:fase-2-desplegar-lo-propuesto
Feature: Se crea lo que se propone

  @REQ-018
  Scenario: Cada perfil genera lo propuesto
    Given un proyecto de cada perfil de AWS
    When el sistema genera la infraestructura de su propuesta
    Then cada servicio propuesto tiene su recurso en Terraform

  @REQ-018
  Scenario: La IA elige algo que no se puede crear
    Given una propuesta con base de datos
    When la IA la sustituye por un servicio sin plantilla
    Then la propuesta conserva el servicio original
    And el sistema explica por qué no aplicó el cambio

  @REQ-018
  Scenario: Un proyecto con varias aplicaciones
    Given un proyecto con dos aplicaciones desplegables
    When la persona pide desplegarlo en un entorno real
    Then el sistema termina antes de generar la infraestructura
    And el mensaje nombra las aplicaciones encontradas
