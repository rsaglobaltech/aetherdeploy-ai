@change:fase-4-seguridad-y-observabilidad
Feature: Se puede seguir lo que hizo un despliegue

  @REQ-043
  Scenario: Trazas activadas
    Given AETHER_OTEL_ENABLED con valor true y un destino que responde
    When la persona ejecuta un despliegue en simulación
    Then el destino recibe una traza con cada paso

  @REQ-043
  Scenario: Un secreto en una traza
    Given las trazas activadas y una clave en el entorno
    When un paso falla con un error que contiene esa clave
    Then la traza no contiene la clave

  @REQ-043
  Scenario: El destino no responde
    Given las trazas activadas y un destino apagado
    When la persona ejecuta un despliegue en simulación
    Then el despliegue termina con código 0

  @REQ-043
  Scenario: Faltan las dependencias
    Given las trazas activadas sin las dependencias de OpenTelemetry
    When la persona ejecuta un comando
    Then el sistema avisa de qué hay que instalar
