# Delta — deploy-safety

## ADDED Requirements

### Requirement: REQ-036 — Una imagen con fallos graves no se despliega

El sistema SHALL analizar la imagen antes de publicarla en un entorno real y otra vez al calcular el plan de prod, y SHALL detener el despliegue cuando tenga un fallo crítico o grave con arreglo disponible, o cuando no se haya podido analizar.

#### Scenario: Un fallo grave con arreglo

- GIVEN una imagen con un fallo grave corregido en otra versión
- WHEN la persona la despliega en feature
- THEN la imagen no se publica
- AND el mensaje nombra el fallo, el paquete y la versión que lo corrige

#### Scenario: Un fallo sin arreglo

- GIVEN una imagen cuyo único fallo grave no tiene arreglo
- WHEN la persona la despliega en feature
- THEN el despliegue continúa
- AND el resultado cuenta el fallo como pendiente

#### Scenario: Un fallo conocido después de validar

- GIVEN una versión validada en release en la que después se conoce un fallo grave con arreglo
- WHEN se calcula el plan de prod
- THEN el sistema lo rechaza y nombra el fallo

#### Scenario: Sin poder analizar

- GIVEN que el escáner de imágenes no está instalado o termina con error
- WHEN la persona despliega en un entorno real
- THEN el despliegue se detiene antes de publicar la imagen
- AND el mensaje dice qué hay que instalar o qué falló

<!-- specgate:trace status=Implemented feature=features/deploy-safety/REQ-036.feature uc='UC-026 Rechazar una versión insegura' actor=operator kind=functional -->

### Requirement: REQ-037 — Una excepción de seguridad tiene motivo y fecha

El sistema SHALL aceptar en los entornos reales solo las excepciones escritas en el repositorio con regla, motivo y una fecha límite de 30 días como máximo, y SHALL mostrar las que use en el resultado y en el plan.

#### Scenario: Una excepción vigente

- GIVEN una excepción con motivo para un fallo de la imagen y fecha límite dentro de 10 días
- WHEN la persona despliega en release
- THEN el despliegue continúa
- AND el plan muestra el fallo, el motivo y la fecha límite

#### Scenario: Una excepción caducada

- GIVEN una excepción cuya fecha límite fue ayer
- WHEN la persona despliega en release
- THEN el despliegue se detiene y el mensaje dice que ha caducado

#### Scenario: Una excepción sin motivo

- GIVEN una excepción sin motivo
- WHEN la persona despliega en feature
- THEN el despliegue se detiene y el mensaje nombra la regla sin motivo

#### Scenario: La variable de entorno ya no basta

- GIVEN AETHER_ALLOW_POLICY con la regla que bloquea y ninguna excepción escrita
- WHEN la persona despliega en prod
- THEN el despliegue se detiene
- AND el mensaje dice en qué fichero se escribe la excepción

#### Scenario: Lo que nunca se permite

- GIVEN una excepción escrita para CKV_AWS_260
- WHEN la persona despliega en feature
- THEN el despliegue se detiene

<!-- specgate:trace status=Implemented feature=features/deploy-safety/REQ-037.feature uc='UC-027 Aceptar un riesgo durante un tiempo' actor=operator kind=functional -->
