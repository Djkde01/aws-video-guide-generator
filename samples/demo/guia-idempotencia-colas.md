# Guía técnica: consumidores idempotentes para colas de mensajes

> Documento de ejemplo para la demo. Describe prácticas generales con fines ilustrativos. Los nombres de servicios, tablas y cifras son inventados.

## Para quién es esta guía

Para quien escribe o revisa un servicio que consume mensajes de una cola: un procesador de pedidos, un emisor de facturas, un servicio de notificaciones. Se asume que conoces SQL básico y que ya publicaste o consumiste mensajes alguna vez.

## El problema

Casi todas las colas de mensajes garantizan entrega **al menos una vez**. Eso significa que un mensaje nunca se pierde, pero puede llegar dos veces o más. No es un defecto de la cola: es la única garantía que se puede cumplir cuando la red falla.

El caso típico es este. Un consumidor recibe el mensaje "cobrar el pedido 81", hace el cobro y, antes de confirmar a la cola que terminó, se cae. La cola no recibió la confirmación, así que entrega el mensaje otra vez. Otro consumidor lo toma y cobra de nuevo. El cliente paga dos veces.

Hay tres momentos en los que aparece un duplicado:

- **El consumidor falla después de procesar y antes de confirmar.** Es el caso anterior.
- **El procesamiento tarda más que el tiempo de visibilidad.** La cola cree que el consumidor murió y entrega el mensaje a otro, mientras el primero sigue trabajando.
- **El productor publica dos veces**, porque su propia llamada a la cola dio un error de red y reintentó.

Una operación es **idempotente** cuando ejecutarla dos veces deja el mismo resultado que ejecutarla una. El objetivo de esta guía es que todos los consumidores lo sean.

## Qué no funciona

- **Pedir entrega exactamente una vez.** Algunas colas ofrecen deduplicación, pero solo dentro de una ventana de minutos y solo para el envío. No cubre al consumidor que falla a mitad de camino.
- **Revisar antes de actuar, sin candado.** Consultar "¿ya cobré este pedido?" y después cobrar deja un hueco: dos consumidores pueden consultar a la vez, ver que no, y cobrar los dos.
- **Confirmar el mensaje antes de procesarlo.** Evita el duplicado, pero convierte una falla en un mensaje perdido. Es peor.

## El patrón: clave de idempotencia y tabla de procesados

### 1. Cada mensaje lleva una clave

El productor asigna a cada mensaje una **clave de idempotencia**: un identificador que representa la intención, no el envío. Si el productor reintenta, reutiliza la misma clave.

Una buena clave se deriva del negocio: `cobro:pedido-81`. Una mala clave es un identificador aleatorio generado en cada intento, porque dos envíos de la misma intención tendrían claves distintas.

El identificador que asigna la cola al mensaje tampoco sirve: cambia cuando el productor publica dos veces.

### 2. El consumidor registra la clave en la misma transacción

El consumidor mantiene una tabla de mensajes procesados, con una restricción de unicidad sobre la clave:

```sql
CREATE TABLE mensajes_procesados (
    clave         TEXT PRIMARY KEY,
    procesado_en  TIMESTAMPTZ NOT NULL DEFAULT now(),
    resultado     JSONB
);
```

El procesamiento sigue siempre este orden, dentro de **una sola transacción** de base de datos:

1. Insertar la clave en `mensajes_procesados`.
2. Si la inserción falla por clave duplicada, el mensaje ya se procesó: deshacer la transacción, confirmar el mensaje a la cola y terminar.
3. Si la inserción pasa, hacer el trabajo: actualizar el pedido, registrar el cobro.
4. Cerrar la transacción.
5. Confirmar el mensaje a la cola.

La restricción de unicidad es la que hace el trabajo. Si dos consumidores toman el mismo mensaje a la vez, la base de datos deja pasar a uno solo; el otro espera y recibe el error de duplicado. No hay hueco entre revisar y actuar, porque revisar y actuar son la misma instrucción.

Si el consumidor se cae en cualquier punto antes del paso 4, la transacción se deshace entera, la clave no queda registrada y el reintento procesa el mensaje desde cero. Si se cae entre el paso 4 y el 5, el reintento encuentra la clave y solo confirma.

### 3. Los efectos externos llevan la misma clave

La transacción protege la base de datos propia. No protege una llamada a otro sistema: un cobro en la pasarela de pagos o un correo enviado no se deshacen con un `ROLLBACK`.

Hay dos formas de resolverlo:

- **Propagar la clave.** La mayoría de las pasarelas de pago aceptan una clave de idempotencia en la petición. Si se envía la misma clave dos veces, la pasarela devuelve el resultado del primer cobro sin cobrar de nuevo. Es la opción preferida.
- **Bandeja de salida.** Cuando el sistema externo no acepta claves, el consumidor no lo llama directamente. Escribe la intención en una tabla `bandeja_salida`, dentro de la misma transacción. Un proceso aparte lee esa tabla y hace la llamada. El efecto externo sigue pudiendo repetirse, pero queda aislado en un solo lugar, con su propio control.

## El tiempo de visibilidad

Cuando un consumidor toma un mensaje, la cola lo oculta a los demás durante el **tiempo de visibilidad**. Si el consumidor no confirma dentro de ese plazo, el mensaje vuelve a estar disponible.

- Configúralo en unas **seis veces** la duración normal del procesamiento. Si procesar toma cinco segundos, treinta es razonable.
- Si un trabajo puede tardar más, el consumidor debe **extender** la visibilidad mientras trabaja, con un latido cada cierto tiempo.
- Un tiempo demasiado corto genera duplicados constantes. Uno demasiado largo retrasa la recuperación cuando un consumidor muere de verdad.

Con el patrón de esta guía, un tiempo mal ajustado ya no causa errores de negocio, pero sí trabajo desperdiciado.

## Los mensajes que nunca pasan

Un mensaje que falla siempre, por ejemplo porque referencia un pedido que no existe, se reintenta sin fin y bloquea a los demás. A esto se le llama mensaje venenoso.

- Configura un **máximo de entregas**, normalmente cinco.
- Al superarlo, la cola mueve el mensaje a una **cola de mensajes fallidos**.
- Esa cola debe tener una alarma. Un mensaje allí es un caso que alguien tiene que mirar, no basura.

Distingue los errores **transitorios**, como un tiempo de espera agotado, de los **permanentes**, como un dato inválido. Los primeros se reintentan con espera creciente. Los segundos se envían directo a la cola de fallidos: reintentarlos solo gasta recursos.

## La limpieza de la tabla

La tabla de procesados crece con cada mensaje. No hace falta conservarla para siempre: solo durante el tiempo en que un duplicado puede llegar.

Ese tiempo es el período de retención de la cola más un margen. Si la cola guarda los mensajes cuatro días, borrar las claves de más de siete es seguro. Un trabajo diario elimina las filas antiguas por lotes.

## Cómo probarlo

Un consumidor no se considera idempotente hasta que pasa estas tres pruebas:

1. **Entrega doble.** Enviar el mismo mensaje dos veces seguidas y verificar que el efecto ocurre una vez.
2. **Entrega simultánea.** Entregar el mismo mensaje a dos consumidores al mismo tiempo y verificar que uno solo hace el trabajo.
3. **Caída a mitad de camino.** Interrumpir el proceso después del trabajo y antes de confirmar, y verificar que el reintento no repite el efecto.

## Lista de revisión

- El mensaje lleva una clave derivada del negocio.
- La clave se inserta en la misma transacción que el trabajo.
- La tabla tiene restricción de unicidad sobre la clave.
- Las llamadas externas propagan la clave o pasan por la bandeja de salida.
- El mensaje se confirma después de cerrar la transacción, nunca antes.
- Hay máximo de entregas, cola de fallidos y alarma.
- Las tres pruebas están automatizadas.
