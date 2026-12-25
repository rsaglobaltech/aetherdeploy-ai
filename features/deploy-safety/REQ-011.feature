@change:fase-0-seguridad
Feature: Un destino sin soporte se rechaza

  @REQ-011
  Scenario: Azure se rechaza antes de generar
    Given un proyecto Node
    When la persona pide desplegar en Azure
    Then el sistema dice que solo AWS está disponible
    And no se escribe ningún fichero de Terraform

  @REQ-011
  Scenario: GCP se rechaza antes de generar
    Given un proyecto Node
    When la persona pide desplegar en GCP
    Then el sistema dice que solo AWS está disponible
    And no se escribe ningún fichero de Terraform

  @REQ-011
  Scenario: Microservicios en AWS proponen ECS
    Given un proyecto de microservicios
    When el sistema propone una arquitectura en AWS
    Then el cómputo propuesto es ECS Fargate
