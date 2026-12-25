@change:fase-0-seguridad
Feature: Los secretos no llegan a la IA

  @REQ-005
  Scenario: Valor de .env
    Given un proyecto cuyo .env contiene DB_PASSWORD=fake-secret-value
    When el sistema prepara el texto para la IA
    Then el texto contiene DB_PASSWORD
    And el texto no contiene fake-secret-value

  @REQ-005
  Scenario: Valor en la configuración
    Given un proyecto cuyo docker-compose.yml contiene POSTGRES_PASSWORD: fake-secret-value
    When el sistema prepara el texto para la IA
    Then el texto no contiene fake-secret-value
