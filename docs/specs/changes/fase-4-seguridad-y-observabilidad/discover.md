# Discover: fase-4-seguridad-y-observabilidad

> Owner: product — what the business needs and why. No technology here: the
> design says how.

## Context

Si la aplicación falla en prod, nadie recibe un aviso: se entera por sus
clientes. Se publican versiones con fallos de seguridad conocidos porque nadie
lee el resultado del análisis. Las excepciones de seguridad no dejan constancia
de quién ni por qué. Y los datos de prod solo se pueden recuperar de un día atrás.

## Use case

1. La persona despliega, y el sistema rechaza la versión si tiene un fallo grave que ya tiene arreglo.
2. Si no puede arreglarlo hoy, escribe una excepción con motivo y fecha límite.
3. Una versión que arranca pero da errores se retira sola.
4. Si prod falla después, la persona recibe un aviso y abre un panel con lo que pasa.
5. Si se pierden datos, los recupera de cualquier momento de la última semana.

## Acceptance criteria

- AC-1: No llega a los clientes una versión con un fallo grave conocido que ya tiene arreglo.
- AC-2: Toda excepción de seguridad tiene motivo y fecha límite.
- AC-3: Un fallo en prod avisa a una persona.
- AC-4: Una versión que da errores no se queda en marcha.
- AC-5: Se ve en un solo sitio cómo está cada entorno.
- AC-6: Los datos de prod se pueden recuperar y viajan protegidos.
- AC-7: Los visitantes tienen la protección básica del navegador.
- AC-8: Se puede seguir lo que hizo cada despliegue sin exponer secretos.
