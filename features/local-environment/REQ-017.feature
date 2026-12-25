@change:fase-1-aws-emulator
Feature: El emulador no envía telemetría

  @REQ-017
  Scenario: Telemetría desactivada al iniciar
    Given una máquina sin configuración de telemetría
    When el sistema inicia AWS Emulator
    Then lo inicia con la telemetría desactivada
