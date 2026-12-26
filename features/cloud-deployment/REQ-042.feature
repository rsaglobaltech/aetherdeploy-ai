@change:fase-4-seguridad-y-observabilidad
Feature: El navegador recibe cabeceras de seguridad

  @REQ-042
  Scenario: Una aplicación con servidor
    Given un proyecto con servidor
    When el sistema genera su infraestructura
    Then su entrada HTTPS usa la política gestionada SecurityHeadersPolicy

  @REQ-042
  Scenario: Un sitio estático
    Given un sitio estático
    When el sistema genera su infraestructura
    Then su entrada HTTPS usa la política gestionada SecurityHeadersPolicy
