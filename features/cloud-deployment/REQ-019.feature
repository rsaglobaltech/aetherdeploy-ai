@change:fase-2-desplegar-lo-propuesto
Feature: El coste es el de lo propuesto

  @REQ-019
  Scenario: La IA da otra cifra
    Given una propuesta en la que la IA cambia un servicio por otro del catálogo
    When la IA indica un coste distinto al del catálogo
    Then la propuesta muestra el coste del catálogo

  @REQ-019
  Scenario: El total es la suma
    Given una propuesta con varios servicios
    When el sistema muestra el total
    Then el total es la suma de los costes de esos servicios
