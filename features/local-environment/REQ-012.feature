@change:fase-1-aws-emulator
Feature: Local usa AWS Emulator

  @REQ-012
  Scenario: Despliegue local sin cuenta
    Given una máquina con Docker y Terraform y sin credenciales de AWS
    When la persona despliega un proyecto Node en local
    Then Terraform crea la infraestructura en AWS Emulator
    And la aplicación responde en una dirección de localhost

  @REQ-012
  Scenario: El resultado distingue lo emulado
    Given un despliegue local terminado
    When el sistema muestra el resultado
    Then la dirección de la aplicación aparece separada de los recursos emulados

  @REQ-012
  Scenario: Falta Docker o Terraform
    Given una máquina sin Terraform
    When la persona pide desplegar en local
    Then el sistema nombra el programa que falta
    And no arranca ningún contenedor

  @REQ-012
  Scenario: La infraestructura falla
    Given una infraestructura que AWS Emulator rechaza
    When la persona despliega en local
    Then el despliegue termina como fallido y muestra el error
