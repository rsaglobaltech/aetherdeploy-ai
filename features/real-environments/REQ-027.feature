@change:fase-3-entornos-y-versiones
Feature: El estado de cada entorno es privado y no se corrompe

  @REQ-027
  Scenario: El nombre ya existe en otra cuenta
    Given dos cuentas de AWS con un proyecto del mismo nombre
    When cada una prepara su almacén
    Then los dos almacenes tienen nombres distintos

  @REQ-027
  Scenario: Dos ejecuciones a la vez
    Given una ejecución que está cambiando prod
    When otra intenta cambiar prod
    Then la segunda no cambia nada y dice que el entorno está ocupado

  @REQ-027
  Scenario: Un estado anterior a esta versión
    Given un entorno desplegado con el nombre de almacén anterior
    When la persona vuelve a desplegarlo
    Then el sistema se detiene y explica cómo trasladarlo, sin crear un entorno duplicado
