@change:fase-4-seguridad-y-observabilidad
Feature: Una versión que da errores se retira

  @REQ-039
  Scenario: Prod vigila los errores al desplegar
    Given un proyecto con servidor
    When el sistema genera la infraestructura de prod
    Then el servicio vigila la alarma de errores y vuelve atrás si se activa
    And la vigilancia dura 5 minutos después de sustituir la versión

  @REQ-039
  Scenario: El despliegue retirado termina con error
    Given un despliegue en prod que se retira por sus errores
    When el sistema comprueba qué versión está en marcha
    Then el resultado dice que sigue la versión anterior
    And el comando termina con un código distinto de 0
