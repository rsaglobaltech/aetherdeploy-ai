@change:fase-1-aws-emulator
Feature: Local nunca llega a AWS

  @REQ-013
  Scenario: Hay credenciales reales
    Given una máquina con credenciales de AWS en variables de entorno y en ficheros
    When la persona despliega en local
    Then Terraform solo recibe las credenciales y la dirección de AWS Emulator

  @REQ-013
  Scenario: El emulador no responde
    Given que AWS Emulator no llega a responder
    When la persona despliega en local
    Then el despliegue se detiene antes de terraform apply

  @REQ-013
  Scenario: Solo escucha en esta máquina
    Given un despliegue local en marcha
    When otra máquina de la red intenta conectarse a AWS Emulator
    Then la conexión se rechaza
