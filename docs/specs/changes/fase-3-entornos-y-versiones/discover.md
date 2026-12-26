# Discover: fase-3-entornos-y-versiones

> Owner: product — what the business needs and why. No technology here: the
> design says how.

## Context

Quien desarrolla despliega desde su máquina y con sus propias claves. Dos ramas
comparten el mismo entorno, así que una pisa a la otra. No hay un sitio donde
probar juntos los cambios, ni uno igual a prod donde validar una versión. Al
pasar a prod la aplicación se construye otra vez: lo que reciben los clientes no
es exactamente lo que se probó. Además, lo aprobado se recalcula al aplicarlo.

## Use case

1. La persona abre un pull request de una función o de un arreglo, y se publica en un entorno propio.
2. Al mezclarlo en la release en curso, se prueba junto a los demás cambios en integration.
3. Cuando la release está completa, la valida en un entorno igual a prod.
4. Si aparece un fallo, lo arregla en esa release y la valida otra vez.
5. Mezcla la versión validada en main, la marca, lee los cambios que tendrá prod y los aprueba.
6. Si prod tiene un fallo urgente, lo arregla desde la versión publicada, sin arrastrar trabajo a medias.

## Acceptance criteria

- AC-1: Dos cambios en curso no se pisan.
- AC-2: Un entorno temporal no sigue costando cuando deja de hacer falta.
- AC-3: Lo que llega a prod es exactamente lo que se validó.
- AC-4: Se aplica lo que la persona aprobó, o nada.
- AC-5: Nadie guarda claves permanentes de la nube en el repositorio.
- AC-6: Ningún otro entorno puede cambiar prod.
- AC-7: Sin una persona delante, el despliegue termina siempre con un resultado claro.
- AC-8: Los datos de clientes solo están donde tienen la protección de prod.
- AC-9: Validar una versión no afecta a los clientes ni a servicios externos.
- AC-10: Un arreglo publicado no desaparece en la versión siguiente.
- AC-11: Los entornos se han probado en la nube real.
