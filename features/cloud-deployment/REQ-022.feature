@change:fase-2-desplegar-lo-propuesto
Feature: La base de datos queda conectada y protegida

  @REQ-022
  Scenario: La aplicación recibe la conexión
    Given un proyecto con base de datos en cualquier perfil que la incluya
    When el sistema genera el servicio
    Then el servicio recibe servidor, puerto, nombre, usuario y contraseña
    And la contraseña llega como referencia a un secreto

  @REQ-022
  Scenario: La contraseña no queda en el estado
    Given una infraestructura con base de datos aplicada en AWS Emulator
    When se lee el estado de Terraform
    Then la contraseña no aparece

  @REQ-022
  Scenario: Copia final en prod
    Given una infraestructura de prod con base de datos
    When el sistema genera Terraform
    Then la base de datos tiene un nombre para la copia final

  @REQ-022
  Scenario: Prod se destruye solo tras confirmarlo
    Given un entorno prod con protección contra borrado
    When la persona confirma su destrucción
    Then el sistema retira la protección y después destruye el entorno

  @REQ-022
  Scenario: Sin confirmar, la protección sigue
    Given un entorno prod con protección contra borrado
    When la persona pide destruirlo y no lo confirma
    Then el sistema no retira la protección ni destruye nada
