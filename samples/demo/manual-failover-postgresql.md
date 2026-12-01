# Manual de procesos: conmutación por error de PostgreSQL

- **Código:** MP-DB-03
- **Versión:** 5
- **Aplica a:** ingenieros de guardia de bases de datos
- **Dueño del proceso:** equipo de datos

> Documento de ejemplo para la demo. La empresa, los nombres de servidores y las cifras son inventados. Describe un proceso general con fines ilustrativos y no reemplaza la documentación oficial de PostgreSQL ni los procedimientos de cada organización.

## Objetivo

Que cualquier ingeniero de guardia pueda promover una réplica a servidor primario en menos de diez minutos, sin perder datos confirmados y sin dejar dos servidores aceptando escrituras al mismo tiempo.

## Alcance

Cubre los clústeres de PostgreSQL con un primario y dos réplicas en replicación por flujo. Cubre la conmutación **no planificada**, cuando el primario falla, y la **planificada**, para mantenimiento. No cubre la restauración desde copias de seguridad, que tiene su propio manual.

## Conceptos que hay que tener claros

- **Primario:** el único servidor que acepta escrituras.
- **Réplica:** un servidor que recibe y aplica los cambios del primario. Solo acepta lecturas.
- **WAL:** el registro de escritura anticipada. Cada cambio se escribe allí antes de aplicarse. La replicación consiste en enviar ese registro a las réplicas.
- **Retraso de replicación:** cuánto WAL generó el primario que la réplica todavía no aplicó. Se mide en bytes o en segundos.
- **Réplica síncrona:** el primario no confirma una transacción hasta que esta réplica la recibió. No pierde datos confirmados, a cambio de algo de latencia.
- **Cerebro dividido:** dos servidores creen ser el primario y ambos aceptan escrituras. Es el peor resultado posible, porque los datos divergen y no se pueden unir de forma automática.

En nuestros clústeres, `db-2` es réplica síncrona y `db-3` es asíncrona.

## Antes de actuar: confirmar que el primario falló

Una conmutación innecesaria causa una interrupción que no existía. Antes de promover, se verifican tres cosas, desde **dos ubicaciones de red distintas**:

1. El primario no responde a una conexión en el puerto de PostgreSQL.
2. El primario no responde por SSH, o responde y el proceso de PostgreSQL no está en ejecución.
3. Las réplicas reportan que perdieron la conexión con el primario.

Si el primario responde desde una ubicación y no desde la otra, el problema es de red, no de base de datos. En ese caso **no se promueve**: se escala al equipo de redes.

Si la falla se confirma, se anota la hora y se abre el incidente en el canal de guardia. A partir de ahí hay diez minutos.

## Procedimiento de conmutación no planificada

### Paso 1. Aislar el primario anterior

Es el paso que evita el cerebro dividido, y se hace **antes** de promover, aunque el primario parezca apagado. Un servidor que no responde puede volver en cualquier momento.

- Si hay acceso al servidor: detener PostgreSQL y deshabilitar su arranque automático.
- Si no hay acceso: apagar la máquina desde la consola de administración, o retirarla del grupo de red que permite conexiones de la aplicación.

No se avanza hasta confirmar que el primario anterior no puede recibir escrituras.

### Paso 2. Elegir la réplica

Se consulta en cada réplica la última posición de WAL recibida:

```sql
SELECT pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn();
```

Se promueve la réplica con la posición recibida **más avanzada**. Normalmente es `db-2`, la síncrona. Si `db-3` está más adelante, algo anduvo mal con la replicación síncrona y se anota en el incidente.

Se espera a que la réplica elegida termine de aplicar todo el WAL que recibió: las dos posiciones de la consulta deben ser iguales.

### Paso 3. Promover

En la réplica elegida:

```sql
SELECT pg_promote(wait => true, wait_seconds => 60);
```

La función devuelve verdadero cuando el servidor ya acepta escrituras. Se verifica:

```sql
SELECT pg_is_in_recovery();
```

Debe devolver falso. Si devuelve verdadero después de sesenta segundos, se revisa el registro del servidor antes de reintentar.

### Paso 4. Redirigir a la aplicación

Las aplicaciones no se conectan a un servidor por nombre, sino al punto de conexión de escritura, `db-escritura`. Se actualiza ese punto de conexión para que apunte al nuevo primario.

Después se reinicia el agrupador de conexiones. Las conexiones abiertas hacia el primario anterior no se enteran del cambio por sí solas, y sin el reinicio la aplicación sigue fallando aunque la base de datos ya esté sana.

### Paso 5. Reconectar la otra réplica

La réplica que no se promovió sigue esperando al primario anterior. Se le cambia la configuración de conexión para que siga al nuevo primario y se reinicia. Se verifica en el nuevo primario que aparece conectada:

```sql
SELECT client_addr, state, sync_state FROM pg_stat_replication;
```

### Paso 6. Verificar

- Una escritura de prueba en la tabla de control pasa.
- La tasa de errores de la aplicación vuelve a su valor normal.
- El retraso de replicación de la réplica restante baja a cero.

Se anota la hora. La diferencia con la hora de confirmación de la falla es el tiempo de recuperación del incidente.

## Después: recuperar el primario anterior

El clúster quedó con un primario y una sola réplica. No se considera estable hasta volver a tener dos.

El primario anterior **no se puede encender y reconectar sin más**. Pudo haber escrito WAL que nunca llegó a las réplicas, y su historia diverge de la del nuevo primario. Hay dos opciones:

- **Rebobinar** con `pg_rewind`, que deshace los cambios divergentes y lo deja listo para seguir al nuevo primario. Es rápido, pero requiere que el servidor se haya apagado limpiamente y que la opción de sumas de verificación o `wal_log_hints` estuviera activa.
- **Reconstruir** desde cero con una copia base del nuevo primario. Es más lento y siempre funciona.

En ambos casos el servidor vuelve como réplica. No se le devuelve el rol de primario de inmediato: eso sería una segunda conmutación, y se hace en una ventana planificada si hace falta.

## Conmutación planificada

Para mantenimiento, el procedimiento es el mismo con tres diferencias que lo hacen más seguro:

1. Se avisa con un día de anticipación y se elige un horario de bajo tráfico.
2. Antes de empezar, se detienen las escrituras en la aplicación y se espera a que el retraso de replicación sea **cero**.
3. El primario se detiene de forma ordenada, lo que garantiza que envió todo su WAL. No hay divergencia, y después puede reconectarse como réplica sin rebobinar.

Una conmutación planificada debe tomar menos de dos minutos de interrupción de escrituras.

## Qué no hacer

- **No promover dos réplicas.** Si la primera promoción parece no responder, se investiga; no se promueve la otra.
- **No saltarse el aislamiento** porque "el servidor está claramente caído".
- **No encender el primario anterior** para "ver qué pasó" mientras siga en la red de la aplicación.
- **No promover por un problema de red** visto desde una sola ubicación.

## Cuándo escalar

Se llama al responsable del equipo de datos, a cualquier hora, si ocurre una de estas situaciones:

- Ninguna réplica tiene el WAL al día y promover implica perder transacciones confirmadas.
- Hay señales de cerebro dividido: escrituras recientes en dos servidores.
- Pasaron diez minutos y la aplicación sigue sin poder escribir.

## Registros

Cada conmutación deja un registro en el incidente: hora de detección, hora de confirmación, réplica promovida y su posición de WAL, hora de recuperación y cómo se recuperó el primario anterior. Cada trimestre se hace una conmutación planificada de práctica en el ambiente de pruebas, y el tiempo medido se compara con el objetivo de diez minutos.
