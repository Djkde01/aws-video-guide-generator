# RFC-014: Despliegues azul-verde para la API de pagos

- **Estado:** en revisión
- **Autores:** equipo de plataforma
- **Revisores:** equipo de pagos, equipo de guardia
- **Fecha límite para comentarios:** dos semanas después de su publicación

> Documento de ejemplo para la demo. La empresa, los equipos y las cifras son inventados.

## Resumen

Hoy la API de pagos se despliega reemplazando los servidores uno por uno. Durante esos minutos conviven dos versiones del código atendiendo tráfico real, y volver atrás toma el mismo tiempo que desplegar. Este RFC propone pasar a despliegues azul-verde: dos entornos completos e idénticos, uno que atiende a los clientes y otro donde se instala la versión nueva, y un cambio de tráfico que se puede deshacer en segundos.

## Motivación

En el último trimestre hubo once despliegues de la API de pagos. Tres terminaron en incidente:

- En el primero, una versión nueva leía un campo que la versión anterior todavía no escribía. Mientras convivieron, uno de cada cinco pagos falló durante catorce minutos.
- En el segundo, el despliegue quedó a medias porque un servidor no pasó su chequeo de salud. La mitad del tráfico se quedó en la versión vieja durante cuarenta minutos, hasta que alguien de guardia lo notó.
- En el tercero, volver a la versión anterior tardó veintidós minutos, porque hubo que repetir el despliegue completo en sentido inverso.

Los tres comparten la misma causa: el despliegue actual no tiene un momento claro en el que la versión nueva empieza a atender, ni una forma rápida de devolverse. El equipo de guardia pidió expresamente que un retroceso tome menos de un minuto.

## Propuesta

Mantener dos entornos de producción idénticos, llamados azul y verde. En cualquier momento, solo uno recibe el tráfico de los clientes; lo llamamos el entorno activo. El otro queda en espera.

Un despliegue pasa a tener cuatro pasos:

1. **Instalar** la versión nueva en el entorno en espera, sin tocar el activo.
2. **Verificar** el entorno en espera con las pruebas de humo y con tráfico sintético: pagos de prueba que recorren el flujo completo contra el procesador en modo de pruebas.
3. **Cambiar el tráfico** en el balanceador, primero el 5 % durante diez minutos y después el 100 %.
4. **Conservar** el entorno anterior intacto durante una hora, por si hay que devolverse.

Devolverse es repetir el paso 3 en sentido contrario. No se reinstala nada, porque la versión anterior sigue encendida.

## Diseño detallado

### El cambio de tráfico

El balanceador reparte por peso entre los dos grupos de servidores. El cambio se hace modificando esos pesos, no el DNS, porque el DNS tarda en propagarse y cada cliente lo guarda en caché por un tiempo distinto. Con pesos, el cambio se aplica a las conexiones nuevas de inmediato y las conexiones abiertas terminan en el entorno donde empezaron.

Durante los diez minutos al 5 % se comparan tres métricas entre los dos entornos: tasa de errores, latencia en el percentil 99 y tasa de pagos aprobados. Si alguna se desvía más de lo acordado, el tráfico vuelve solo al entorno anterior y se avisa al canal de guardia. Nadie tiene que estar mirando.

### La base de datos

Es la parte delicada. Los dos entornos comparten la misma base de datos, así que durante el cambio ambas versiones del código la leen y la escriben. Por eso todo cambio de esquema debe ser compatible hacia atrás y se hace en tres despliegues separados, patrón conocido como expandir y contraer:

1. **Expandir:** se agrega la columna o tabla nueva. El código viejo la ignora.
2. **Migrar:** el código nuevo escribe en ambos lugares y lee del nuevo.
3. **Contraer:** cuando ya no queda código que use lo viejo, se elimina.

Un cambio que borra o renombra una columna en un solo paso no se puede desplegar con este esquema. La revisión de código lo rechaza con una regla automática.

### Las tareas en segundo plano

Los trabajos programados, como la conciliación nocturna, no deben correr en los dos entornos a la vez. Cada trabajo toma un candado en la base de datos antes de empezar, y solo el entorno activo puede tomarlo. El entorno en espera arranca con los trabajos apagados.

### Costo

Tener dos entornos encendidos duplica el costo de cómputo de la API mientras dura la ventana de una hora. Fuera de esa ventana, el entorno en espera se reduce al mínimo de un servidor. Estimamos un aumento del 12 % en el costo mensual de cómputo de pagos.

## Alternativas consideradas

- **Despliegue canario puro:** enviar un porcentaje creciente del tráfico a servidores nuevos dentro del mismo grupo. Reduce el riesgo, pero no resuelve el retroceso lento, porque la versión anterior se va apagando a medida que avanza.
- **Banderas de funcionalidad únicamente:** desplegar el código apagado y encenderlo después. Sirve para cambios de comportamiento, pero no protege contra un fallo de arranque, una dependencia rota o un cambio de configuración.
- **Dejar todo como está y mejorar las pruebas:** las pruebas habrían detectado el primer incidente, pero no los otros dos.

Azul-verde y las banderas no compiten. La propuesta es usar ambas: el despliegue cambia el código y la bandera cambia el comportamiento.

## Riesgos

- **Cambios de esquema incompatibles.** Es el riesgo principal. Se mitiga con la regla automática en revisión y con una guía de migraciones.
- **Diferencias entre entornos.** Si azul y verde no son idénticos, la verificación del paso 2 no vale. Ambos se crean desde la misma definición de infraestructura y se compara su configuración antes de cada despliegue.
- **Sesiones y cachés.** Las sesiones viven fuera de los servidores, así que sobreviven al cambio. Las cachés locales arrancan vacías en el entorno nuevo, y los primeros minutos pueden ser más lentos; por eso se empieza con el 5 %.

## Plan de adopción

1. **Semana 1 y 2:** crear el segundo entorno y el cambio por pesos en el ambiente de pruebas.
2. **Semana 3:** hacer cinco despliegues azul-verde en pruebas, incluido un retroceso a propósito.
3. **Semana 4:** primer despliegue en producción, en horario de bajo tráfico y con el equipo de guardia presente.
4. **Semana 6:** retirar el despliegue anterior si los tres primeros en producción salieron sin incidentes.

## Criterios de éxito

- Un retroceso toma menos de un minuto, medido desde que se decide hasta que el 100 % del tráfico está en la versión anterior.
- Ningún despliegue deja dos versiones atendiendo tráfico sin que eso sea intencional.
- En el trimestre siguiente, cero incidentes causados por la convivencia de versiones.

## Preguntas abiertas

- ¿La ventana de una hora con el entorno anterior encendido es suficiente para los errores que aparecen tarde, como los de conciliación?
- ¿Quién aprueba un despliegue que incluye el paso de contraer el esquema, que no se puede deshacer?
