@change:fase-4-seguridad-y-observabilidad
Feature: Una excepción de seguridad tiene motivo y fecha

  @REQ-037
  Scenario: Una excepción vigente
    Given una excepción con motivo para un fallo de la imagen y fecha límite dentro de 10 días
    When la persona despliega en release
    Then el despliegue continúa
    And el plan muestra el fallo, el motivo y la fecha límite

  @REQ-037
  Scenario: Una excepción caducada
    Given una excepción cuya fecha límite fue ayer
    When la persona despliega en release
    Then el despliegue se detiene y el mensaje dice que ha caducado

  @REQ-037
  Scenario: Una excepción sin motivo
    Given una excepción sin motivo
    When la persona despliega en feature
    Then el despliegue se detiene y el mensaje nombra la regla sin motivo

  @REQ-037
  Scenario: La variable de entorno ya no basta
    Given AETHER_ALLOW_POLICY con la regla que bloquea y ninguna excepción escrita
    When la persona despliega en prod
    Then el despliegue se detiene
    And el mensaje dice en qué fichero se escribe la excepción

  @REQ-037
  Scenario: Lo que nunca se permite
    Given una excepción escrita para CKV_AWS_260
    When la persona despliega en feature
    Then el despliegue se detiene
