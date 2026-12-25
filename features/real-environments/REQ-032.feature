@change:fase-3-entornos-y-versiones
Feature: Release y hotfix son un espejo de prod

  @REQ-032
  Scenario: La misma infraestructura
    Given un proyecto desplegado en prod
    When el sistema genera release
    Then el tamaño, el número de copias y los servicios son los de prod

  @REQ-032
  Scenario: La copia no cambia prod
    Given prod con datos
    When se despliega release y la aplicación escribe en su base de datos
    Then los datos de prod no cambian

  @REQ-032
  Scenario: La primera versión
    Given un proyecto que nunca se ha desplegado en prod
    When se despliega su primera release
    Then la base de datos nace vacía y el sistema lo dice

  @REQ-032
  Scenario: Servicios externos
    Given un proyecto que necesita la clave PAYMENTS_API_KEY
    When se despliega release sin una clave propia para ese entorno
    Then el sistema se detiene y nombra PAYMENTS_API_KEY
    And no usa la de prod

  @REQ-032
  Scenario: Una release y un hotfix a la vez
    Given release/1.5.0 desplegada en release
    When se despliega hotfix/1.4.1
    Then hotfix se crea sin cambiar release

  @REQ-032
  Scenario: Al terminar
    Given la versión v1.4.0 en prod
    When la persona confirma destruir release
    Then se destruyen el entorno y su copia de los datos
