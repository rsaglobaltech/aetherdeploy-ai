@change:fase-3-entornos-y-versiones
Feature: Cada rama de trabajo tiene su propio entorno

  @REQ-026
  Scenario: Dos ramas a la vez
    Given dos ramas del mismo proyecto
    When se despliegan las dos en feature
    Then cada una tiene sus propios recursos, estado y dirección
    And ninguna cambia los recursos de la otra

  @REQ-026
  Scenario: Un nombre de rama largo o con símbolos
    Given dos ramas con nombres largos que empiezan igual
    When el sistema calcula el nombre de sus recursos
    Then los nombres son distintos y AWS los admite

  @REQ-026
  Scenario: Se cierra el pull request
    Given un entorno feature desplegado desde un pull request
    When el pull request se cierra
    Then se destruye solo ese entorno

  @REQ-026
  Scenario: La destrucción falla
    Given un entorno feature cuyo pull request se cierra
    When AWS no permite borrar un recurso
    Then la ejecución termina con error y nombra lo que queda

  @REQ-026
  Scenario: Dos releases abiertas
    Given release/1.4.0 y release/1.5.0 abiertas
    When se mezcla un cambio en release/1.5.0
    Then solo cambia el entorno integration de release/1.5.0

  @REQ-026
  Scenario: Sin datos de clientes
    Given un proyecto con base de datos desplegado en prod
    When se despliega una rama en feature o una release en integration
    Then su base de datos no procede de la de prod
