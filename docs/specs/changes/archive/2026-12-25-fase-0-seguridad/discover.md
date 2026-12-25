# Discover: fase-0-seguridad

> Owner: product — what the business needs and why. No technology here: the
> design says how.

## Context

La auditoría del 2026-12-25 encontró que AetherDeploy puede destruir producción
por una frase mal entendida, elegir producción cuando no entiende el entorno,
saltarse sus propios controles y enseñar secretos a la IA. Además, su comando
principal se cierra con un error. Hoy nadie debería usarlo con un sistema real.

## Use case

1. La persona pide una acción y nombra el entorno.
2. Si la frase es dudosa o falta el entorno, la herramienta pregunta.
3. La persona revisa la propuesta y la aprueba.
4. La herramienta pasa los controles; si uno falla, se detiene y dice por qué.
5. La herramienta aplica el cambio y muestra el resultado.
6. Para destruir, la persona escribe el nombre del entorno.

## Acceptance criteria

- AC-1: Nada se destruye sin que la persona escriba el nombre del entorno.
- AC-2: Una frase negada o dudosa no provoca ninguna acción.
- AC-3: Producción nunca es el entorno por defecto.
- AC-4: Ningún valor secreto del proyecto llega a la IA.
- AC-5: Todas las formas de uso pasan por los mismos controles y la misma aprobación.
- AC-6: Si un control no puede ejecutarse, el despliegue real se detiene.
- AC-7: Desplegar, destruir, guardar, reanudar y promover terminan sin errores internos.
- AC-8: Un destino que todavía no funciona se rechaza con un mensaje claro.
