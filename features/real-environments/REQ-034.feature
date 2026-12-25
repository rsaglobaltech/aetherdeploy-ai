@change:fase-3-entornos-y-versiones
Feature: Los entornos funcionan en AWS real

  @REQ-034
  Scenario: Una rama en AWS real
    Given la aplicación de prueba en su repositorio de GitHub
    When se abre un pull request de feature/saludo
    Then la dirección HTTPS de su entorno responde con el código 200

  @REQ-034
  Scenario: Una versión en AWS real
    Given release/1.0.0 validada en release y mezclada en main
    When la persona crea v1.0.0 y aprueba su plan
    Then la dirección HTTPS de prod responde con el código 200
    And el digest en marcha es el validado en release

  @REQ-034
  Scenario: Un hotfix en AWS real
    Given v1.0.0 en prod
    When la persona valida hotfix/1.0.1, la mezcla en main, crea v1.0.1 y aprueba su plan
    Then el digest en marcha en prod es el validado en hotfix

  @REQ-034
  Scenario: Una versión rota en prod
    Given prod con una versión que funciona
    When se despliega una versión que no arranca
    Then prod sigue respondiendo con la anterior
    And el despliegue termina con error

  @REQ-034
  Scenario: No queda nada encendido
    Given el recorrido terminado
    When se buscan los recursos del proyecto
    Then solo quedan los que el sistema anunció que conserva
