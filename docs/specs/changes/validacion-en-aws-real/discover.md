# Discover: validacion-en-aws-real

> Owner: product — what the business needs and why. No technology here: the
> design says how.

## Context

Los entornos se han probado en local y con pruebas automáticas, nunca en la nube
real. Quien publique ahí la primera vez no sabe si los permisos bastan ni si una
versión rota vuelve atrás. Hoy no hay una cuenta en la que comprobarlo.

## Use case

1. La persona da permiso para crear recursos y acepta su coste.
2. Una aplicación pequeña recorre todos los entornos, desde una rama hasta prod.
3. Se despliega a propósito una versión rota, para ver que prod sigue en pie.
4. Se destruye todo y se comprueba que no queda nada encendido.

## Acceptance criteria

- AC-1: Los entornos se han probado en la nube real.
- AC-2: Una versión rota no deja prod sin servicio.
- AC-3: La prueba no deja costes detrás ni publica datos de la cuenta.
