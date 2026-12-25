# Discover: fase-2-desplegar-lo-propuesto

> Owner: product — what the business needs and why. No technology here: the
> design says how.

## Context

Quien despliega aprueba una propuesta con unos servicios y un coste, pero la
herramienta puede crear otra cosa. Algunos servicios propuestos no se crean, y
un proyecto con varias aplicaciones solo despliega una. La aplicación publicada
puede no arrancar: el entorno no usa la versión recién construida y supone un
puerto fijo. Un sitio estático queda vacío, porque nadie sube sus ficheros. Además, el tráfico viaja sin cifrar, por lo que los controles de
seguridad bloquean cualquier aplicación con servidor.

## Use case

1. La persona pide desplegar su proyecto en un entorno real.
2. La herramienta propone solo lo que sabe crear, con su coste.
3. La persona aprueba y se crea exactamente eso.
4. La aplicación arranca con la versión recién construida y conectada a sus datos.
5. La persona la abre en una dirección cifrada y puede consultar sus registros.
6. Si una versión nueva no funciona, vuelve la anterior y la persona lo sabe.

## Acceptance criteria

- AC-1: Lo que se aprueba es lo que se crea.
- AC-2: El coste mostrado corresponde a lo que se crea.
- AC-3: Se ejecuta la versión recién construida, no otra.
- AC-4: Nadie accede a la aplicación sin cifrado ni saltándose la entrada.
- AC-5: La aplicación se conecta a sus datos sin que la contraseña quede expuesta.
- AC-6: Los registros de toda aplicación con servidor se pueden consultar.
- AC-7: Un sitio estático queda publicado con sus ficheros.
- AC-8: Una versión que no funciona no sustituye a la que funcionaba.
