@change:fase-4-seguridad-y-observabilidad
Feature: Una imagen con fallos graves no se despliega

  @REQ-036
  Scenario: Un fallo grave con arreglo
    Given una imagen con un fallo grave corregido en otra versión
    When la persona la despliega en feature
    Then la imagen no se publica
    And el mensaje nombra el fallo, el paquete y la versión que lo corrige

  @REQ-036
  Scenario: Un fallo sin arreglo
    Given una imagen cuyo único fallo grave no tiene arreglo
    When la persona la despliega en feature
    Then el despliegue continúa
    And el resultado cuenta el fallo como pendiente

  @REQ-036
  Scenario: Un fallo conocido después de validar
    Given una versión validada en release en la que después se conoce un fallo grave con arreglo
    When se calcula el plan de prod
    Then el sistema lo rechaza y nombra el fallo

  @REQ-036
  Scenario: Sin poder analizar
    Given que el escáner de imágenes no está instalado o termina con error
    When la persona despliega en un entorno real
    Then el despliegue se detiene antes de publicar la imagen
    And el mensaje dice qué hay que instalar o qué falló
