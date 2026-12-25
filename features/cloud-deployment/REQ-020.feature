@change:fase-2-desplegar-lo-propuesto
Feature: Se publica lo construido

  @REQ-020
  Scenario: La imagen es la construida
    Given un proyecto con Dockerfile y una propuesta aprobada
    When el sistema construye la imagen y genera el servicio
    Then el servicio usa el digest de esa imagen
    And no usa la etiqueta latest

  @REQ-020
  Scenario: El puerto es el del proyecto
    Given una aplicación que escucha en el puerto 3000
    When el sistema genera la infraestructura
    Then el servicio y el balanceador usan el puerto 3000

  @REQ-020
  Scenario: La ruta de salud es la del proyecto
    Given una aplicación Node con perfil standard
    When el sistema genera la infraestructura
    Then la comprobación de salud no usa la ruta de Spring Boot

  @REQ-020
  Scenario: Un sitio estático queda publicado
    Given un sitio estático ya compilado
    When la persona lo despliega
    Then sus ficheros están en el almacenamiento del sitio
    And la caché de la entrada se renueva

  @REQ-020
  Scenario: Sitio sin compilar
    Given un sitio estático sin ficheros compilados
    When la persona lo despliega
    Then el despliegue termina antes de aplicar cambios
    And el mensaje pide compilarlo

  @REQ-020
  Scenario: Sin imagen no hay servicio
    Given un proyecto con servidor y sin Dockerfile
    When la persona lo despliega en un entorno real
    Then el despliegue termina antes de aplicar cambios
    And el mensaje pide un Dockerfile
