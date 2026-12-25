@change:fase-3-entornos-y-versiones
Feature: A prod llega la versión validada

  @REQ-028
  Scenario: El tag de una release validada
    Given release/1.4.0 validada en release y mezclada en main sin otros cambios
    When la persona crea el tag v1.4.0 en main y aprueba su plan
    Then prod usa el mismo digest que release
    And no se construye ninguna imagen

  @REQ-028
  Scenario: Main lleva algo que no se validó
    Given release/1.4.0 validada y main con un cambio que esa release no contenía
    When la persona crea el tag v1.4.0 en main
    Then el sistema lo rechaza y nombra los ficheros distintos

  @REQ-028
  Scenario: Un cambio posterior invalida la validación
    Given release/1.4.0 validada y un bugfix mezclado después en ella
    When se mezcla en main y la persona crea el tag v1.4.0
    Then el sistema lo rechaza y pide validar la release otra vez

  @REQ-028
  Scenario: El tag no coincide con la rama
    Given release/1.4.0 validada y mezclada en main
    When la persona crea el tag v1.5.0
    Then el sistema lo rechaza y nombra v1.4.0

  @REQ-028
  Scenario: Un tag que cambia de commit
    Given la versión v1.4.0 ya desplegada en prod
    When el tag v1.4.0 pasa a otro commit
    Then el sistema lo rechaza y pide una versión nueva

  @REQ-028
  Scenario: Un sitio estático
    Given un sitio estático validado en release
    When la persona despliega su tag en prod
    Then prod recibe los mismos ficheros
