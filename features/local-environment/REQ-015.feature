@change:fase-1-aws-emulator
Feature: Los proyectos locales no se mezclan

  @REQ-015
  Scenario: Dos proyectos a la vez
    Given un proyecto desplegado en local
    When la persona despliega otro proyecto con un puerto distinto
    Then los dos responden

  @REQ-015
  Scenario: Puerto ocupado
    Given un proyecto local que usa el puerto 3000
    When la persona despliega otro proyecto que usa el puerto 3000
    Then el sistema dice que el puerto 3000 está ocupado
    And el primer proyecto sigue respondiendo

  @REQ-015
  Scenario: Destruir uno conserva el otro
    Given dos proyectos desplegados en local
    When la persona destruye local en el primero y lo confirma
    Then se eliminan los contenedores y la infraestructura emulada del primero
    And el segundo sigue respondiendo
