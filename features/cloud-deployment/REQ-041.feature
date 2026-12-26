@change:fase-4-seguridad-y-observabilidad
Feature: Los datos se pueden recuperar y viajan cifrados

  @REQ-041
  Scenario: Copias de prod
    Given un proyecto con base de datos
    When el sistema genera la infraestructura de prod
    Then la base de datos conserva 7 días de copias

  @REQ-041
  Scenario: Copias de los demás entornos
    Given un proyecto con base de datos
    When el sistema genera la infraestructura de feature
    Then la base de datos conserva 1 día de copias

  @REQ-041
  Scenario: Caché cifrada en todos los perfiles
    Given un proyecto con caché de cualquier perfil con servidor
    When el sistema genera su infraestructura
    Then la caché cifra los datos guardados y las conexiones
    And la aplicación recibe una dirección rediss://
