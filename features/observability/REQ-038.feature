@change:fase-4-seguridad-y-observabilidad
Feature: Un fallo en prod avisa a una persona

  @REQ-038
  Scenario: Una aplicación con base de datos y cola
    Given un proyecto con servidor, base de datos y cola
    When el sistema genera la infraestructura de prod
    Then hay alarmas de errores, lentitud, copias sanas, base de datos y mensajes fallidos
    And cada una envía su aviso a la dirección indicada

  @REQ-038
  Scenario: Un sitio estático
    Given un sitio estático
    When el sistema genera la infraestructura de prod
    Then hay una alarma de errores del sitio
    And no hay alarmas de servicios que no tiene

  @REQ-038
  Scenario: Release no envía correos
    Given una release en validación
    When el sistema genera su infraestructura
    Then tiene las mismas alarmas que prod
    And ninguna envía correo

  @REQ-038
  Scenario: Prod sin dirección de avisos
    Given un proyecto sin dirección de avisos
    When la persona pide el plan de prod
    Then el sistema lo rechaza y dice cómo indicarla

  @REQ-038
  Scenario: La dirección no queda a la vista
    Given una dirección de avisos guardada como secreto de GitHub
    When el sistema prepara el repositorio y despliega en prod
    Then la dirección no aparece en los ficheros del repositorio ni en los registros
    And el resultado recuerda que hay que aceptar el correo de confirmación
