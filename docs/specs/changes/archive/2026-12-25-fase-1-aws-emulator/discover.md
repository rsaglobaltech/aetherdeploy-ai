# Discover: fase-1-aws-emulator

> Owner: product — what the business needs and why. No technology here: the
> design says how.

## Context

Quien desarrolla necesita probar en su máquina la aplicación y su
infraestructura antes de gastar dinero en la nube. Hoy el entorno local solo
arranca la aplicación, y falla con la carpeta predeterminada. Un segundo
proyecto sustituye al primero. La infraestructura simulada depende de un
producto que ya no se quiere usar, y tres de las cinco plantillas no se pueden
aplicar en el simulador oficial.

## Use case

1. La persona pide desplegar su proyecto en local.
2. La herramienta prepara la infraestructura simulada, sin cuenta ni coste.
3. Arranca la aplicación y espera a que responda.
4. Muestra la dirección de la aplicación y, aparte, la infraestructura simulada.
5. La persona puede tener varios proyectos a la vez y destruir uno sin afectar a los demás.

## Acceptance criteria

- AC-1: Se puede desplegar en local sin cuenta en la nube y sin coste.
- AC-2: Un despliegue local no puede tocar una cuenta real.
- AC-3: Un proyecto arranca con la carpeta predeterminada y se comprueba que responde.
- AC-4: Varios proyectos locales conviven sin afectarse.
- AC-5: Cada cambio demuestra que todas las plantillas se pueden aplicar.
- AC-6: Feature es un entorno real, con los mismos controles que hotfix y producción.
- AC-7: La herramienta no envía datos de uso a terceros sin permiso.
