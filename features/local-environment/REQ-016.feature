@change:fase-1-aws-emulator
Feature: Las plantillas AWS se aplican en el emulador

  @REQ-016
  Scenario: Las cinco plantillas se aplican
    Given las cinco plantillas generadas para local
    When la comprobación las aplica en AWS Emulator
    Then las cinco terminan sin errores

  @REQ-016
  Scenario: El segundo plan no tiene cambios
    Given una plantilla aplicada en AWS Emulator
    When la comprobación calcula otro plan
    Then el plan no propone cambios

  @REQ-016
  Scenario: Una plantilla rota se detecta
    Given una plantilla con una versión de Aurora que no existe
    When la comprobación la aplica
    Then la comprobación falla y nombra la plantilla y la versión de AWS Emulator
    And el pull request queda bloqueado
