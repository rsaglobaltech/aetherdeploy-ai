# Delta — cloud-deployment

## ADDED Requirements

### Requirement: REQ-041 — Los datos se pueden recuperar y viajan cifrados

El sistema SHALL conservar 7 días de copias de la base de datos de prod, y SHALL cifrar en reposo y en tránsito la caché de todos los entornos reales.

#### Scenario: Copias de prod

- GIVEN un proyecto con base de datos
- WHEN el sistema genera la infraestructura de prod
- THEN la base de datos conserva 7 días de copias

#### Scenario: Copias de los demás entornos

- GIVEN un proyecto con base de datos
- WHEN el sistema genera la infraestructura de feature
- THEN la base de datos conserva 1 día de copias

#### Scenario: Caché cifrada en todos los perfiles

- GIVEN un proyecto con caché de cualquier perfil con servidor
- WHEN el sistema genera su infraestructura
- THEN la caché cifra los datos guardados y las conexiones
- AND la aplicación recibe una dirección rediss://

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-041.feature uc='UC-032 Recuperar los datos de prod' actor=operator kind=functional -->

### Requirement: REQ-042 — El navegador recibe cabeceras de seguridad

El sistema SHALL enviar cabeceras de seguridad en las respuestas de las aplicaciones y de los sitios estáticos, y SHALL respetar las que ya envíe la aplicación cuando el servicio lo permita.

#### Scenario: Una aplicación con servidor

- GIVEN un proyecto con servidor
- WHEN el sistema genera su infraestructura
- THEN su entrada HTTPS usa la política gestionada SecurityHeadersPolicy

#### Scenario: Un sitio estático

- GIVEN un sitio estático
- WHEN el sistema genera su infraestructura
- THEN su entrada HTTPS usa la política gestionada SecurityHeadersPolicy

<!-- specgate:trace status=Implemented feature=features/cloud-deployment/REQ-042.feature uc='UC-033 Visitar una aplicación protegida' actor=operator kind=functional -->
