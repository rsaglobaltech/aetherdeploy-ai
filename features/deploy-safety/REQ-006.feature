@change:fase-1-aws-emulator
Feature: Todos los canales pasan por los mismos controles

  @REQ-006
  Scenario: Despliegue desde la conversación
    Given una conversación con una propuesta aprobada para prod
    When la persona escribe /deploy
    Then los controles se ejecutan antes de terraform apply

  @REQ-006
  Scenario: Un control que falla detiene el despliegue
    Given una propuesta aprobada para hotfix
    When el control de políticas falla
    Then terraform apply no se ejecuta

  @REQ-006
  Scenario: Hotfix comprueba credenciales
    Given que no hay credenciales de AWS
    When la persona pide desplegar hotfix
    Then el sistema pide las credenciales antes de generar cambios

  @REQ-006
  Scenario: Feature es un entorno real
    Given una propuesta aprobada para feature
    When la persona escribe /deploy
    Then los controles se ejecutan antes de terraform apply

  @REQ-006
  Scenario: SDK sin aprobación
    Given una llamada al SDK para desplegar prod sin función de aprobación
    When la propuesta está lista
    Then el despliegue termina sin aplicar cambios
