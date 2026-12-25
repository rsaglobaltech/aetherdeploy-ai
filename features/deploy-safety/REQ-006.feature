@change:fase-3-entornos-y-versiones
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

  @REQ-006
  Scenario: Un pull request pasa los controles sin aprobación
    Given un pull request de una rama del propio repositorio
    When se despliega en su entorno feature
    Then los controles se ejecutan antes de terraform apply
    And un control que falla impide aplicar los cambios

  @REQ-006
  Scenario: Integration pasa los controles sin aprobación
    Given un pull request mezclado en release/1.4.0
    When se despliega en integration
    Then los controles se ejecutan antes de terraform apply
