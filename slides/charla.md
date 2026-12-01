---
marp: true
theme: video-guide
paginate: true
lang: es
title: De un documento a una serie de videos, solo con AWS
footer: AWS User Group Pereira · 30 de noviembre de 2026
---

<!-- _class: lead -->
<!-- _paginate: false -->
<!-- _footer: "" -->

## AWS User Group Pereira

# De un documento a una serie de videos

Cómo funciona por dentro, qué falló y qué se midió

<!--
40 minutos con demo. Ritmo: 4 de motivo, lanzar la demo, arquitectura mientras corre (10),
ver el video (4), iteraciones con sus números (16), lo que viene y preguntas (6).
-->

---

## Quién habla

<div class="row">
<div>

<div class="speaker">
<div class="photo"><span>SE</span></div>
<div>

# Sergio Estrella

**Forward Deployed Engineer**

</div>
</div>

`linkedin.com/in/djkde`

`sergioestrella.com`

</div>
<div class="qr">

![w:300](assets/qr/enlaces.svg)

<span class="muted">Todos mis enlaces</span>

</div>
</div>

<!--
Treinta segundos. El QR lleva a la página de enlaces; vuelve a aparecer al final.
-->

---

## Por qué existe

# Aprender de un documento largo cuesta

Con clases **cortas y concretas** se aprende más rápido.

Pero casi todo lo que hay que aprender en el trabajo llega como documento: una especificación, una guía, un RFC.

<div class="muted">El problema no es el contenido. Es el formato.</div>

<!--
Plantearlo como algo que le pasa a cualquier equipo: la documentación existe, pero nadie la lee completa.
Un minuto. Se puede abrir con una pregunta al público: ¿quién leyó completo el último documento que le mandaron?
-->

---

## Lo que había

<div class="row">
<div class="box">

### Un resumen en audio o video

Sirve, pero entrega **una sola clase** por documento.

Un documento largo no cabe en una clase corta.

</div>
<div class="box">

### Un curso de plataforma

Clases cortas y bien hechas.

Del orden de **30 a 50 USD por clase**, y sobre los temas que la plataforma elige, no sobre el documento de tu equipo.

</div>
</div>

<!--
NotebookLM como ejemplo del primer caso, Platzi del segundo. Confirmar la cifra antes de decirla.
-->

---

## La apuesta

# Un documento entra, de 1 a 5 videos salen

- Narrados **en español**, cada uno se entiende por separado.
- Las citas se toman **literales** del documento y se verifican en código.
- Por una **fracción** del precio de una clase.

<div class="muted">La regla del juego: solo servicios de AWS. Estamos en el AWS User Group.</div>

<!--
Aclarar aquí: hay servicios que pueden dar un resultado similar o mejor.
ElevenLabs en lugar de Polly, LangChain o LangGraph en lugar de Step Functions.
La restricción fue una decisión, no una limitación del problema.
-->

---

<!-- _class: demo -->

## Demo, parte 1

# Subimos un documento

Lo dejamos trabajando y volvemos en cinco minutos.

<!--
Abrir la web, ingresar el código, subir el documento de demo, mostrar la página de progreso.
Si algo falla: hay un video de respaldo en slides/media/demo-backup.mp4.
-->

---

<!-- _class: diagram -->

## Mientras corre · los servicios

![diagram](assets/diagrams/aws-services.svg)

<!--
Recorrer los números en orden:
1 CloudFront sirve la web desde un bucket privado. 2 El navegador llama a la API con el código.
3 La API lo compara con Secrets Manager. 4 El documento sube directo a S3 con una subida firmada.
5 La API inicia Step Functions (máximo 5 al día). 6 Cada etapa lee y escribe en S3 por id.
7 Plan y 8 Script usan Mistral Large 3 en Bedrock. 9 Narrate pide la voz a Polly.
10 Render dibuja los trozos, cuatro a la vez. 11 Concat une y guarda. 12 La API firma la URL del video.
No hay API Gateway: es una Lambda con URL de función. Todas las Lambdas son imágenes de contenedor.
Aquí cabe otra vez la aclaración de alternativas.
-->

---

<!-- _class: diagram -->

## Una generación, paso a paso

![diagram](assets/diagrams/sequence.svg)

<!--
Todo pasa por una sola Lambda de API. El archivo nunca la atraviesa: va directo a S3 con un POST firmado.
La ejecución se llama igual que el documento, así que repetir el clic no gasta dos veces.
Mientras corre, el navegador pregunta cada 2 segundos, y la API arma el progreso con el estado de
Step Functions y lo que las etapas ya dejaron en S3.
-->

---

<!-- _class: diagram -->

## El flujo en Step Functions

![diagram](assets/diagrams/workflow.svg)

<!--
Un Choice manda cada archivo a su ingesta según la extensión; Word todavía se rechaza.
Después del Plan, un Map procesa hasta 2 videos a la vez: guion, narración en paralelo con el mapa,
y un segundo Map que renderiza hasta 4 trozos a la vez.
Los errores que un reintento no arregla (límite de gasto, documento rechazado, StageError) no se
reintentan; el throttling espera más. Corrida real de ayer: 5 min 24 s.
-->

---

## Una regla para todas las etapas

# El contrato de etapa

1. Recibe **solo ids y claves**, nunca datos grandes.
2. Lee sus insumos de S3 por id.
3. **Sale temprano** con un error tipado si algo no cumple.
4. Genera, y verifica en código lo que el modelo escribió.
5. Deja su artefacto y un **fragmento de metadata**.
6. Devuelve solo claves: el estado del flujo nunca crece.

<div class="muted">Por eso cada etapa se puede probar, repetir y medir sola.</div>

---

<!-- _class: diagram -->

## Por dentro de una etapa con modelo

![diagram](assets/diagrams/stage.svg)

<!--
Recibe solo ids y falla antes de gastar si algo no cuadra. El modelo escribe dentro de una gramática
derivada de un modelo Pydantic, y el código verifica lo mecánico: largos, citas que existan en el documento.
El evaluador solo marca 1 o 0 por criterio, con su evidencia; el puntaje lo calcula el código.
En el peor caso son 6 llamadas al modelo.
-->

---

<!-- _class: diagram -->

## Lo que vive en S3

![diagram](assets/diagrams/data.svg)

<!--
No hay base de datos. Cada etapa escribe su artefacto y su propio fragmento en meta/.
La barra de progreso y la página de inicio se arman listando esas claves.
El costo se suma con solo listar costs/, porque el monto va en el nombre de la clave.
-->

---

<!-- _class: tight -->

## Verificar en código

# Lo que no se le pregunta al modelo

| Regla | Cómo se verifica |
|---|---|
| La cita existe en el documento | Búsqueda literal de palabras completas, ignorando saltos y espacios |
| Largo de cada ciclo y de cada frase | Conteo de palabras; el aviso lleva el número medido |
| Siglas y términos en inglés explicados | Lista de términos contra la narración |
| Un objeto conserva su nombre en todo el video | Normalización en código, con conteo |
| El gasto no pasa del límite | Cada llamada reserva su costo antes de salir |

<!--
Una cita que no aparece en el documento se descarta; el video conserva al menos una verificada.
El control de gasto es una línea: si lo gastado más lo estimado pasa el límite, la llamada no sale.
-->

---

## Iteración 1

# El render no cabía

<div class="row">
<div class="box">

### Antes

Una sola Lambda, 15 minutos como máximo.

Un video de 4 minutos tardaba **14**.
Uno de 5 minutos **no terminaba**.

</div>
<div class="box">

### Después

Chunks de un minuto, en paralelo, unidos sin recodificar.

El mismo video: unos **3 minutos** de render.

</div>
</div>

<!--
El límite de memoria de Lambda de la cuenta (3008 MB) fue parte del problema: la CPU va atada a la memoria.
-->

---

<!-- _class: diagram -->

## El render en chunks

![diagram](assets/diagrams/render.svg)

<!--
Una Lambda sola llegaba a 846 s, pegada al límite de 900. Ahora el video se corta en trozos de
1800 frames, un minuto cada uno, y cada trozo es una Lambda. Concat los une sin recodificar y mezcla
la narración una sola vez, así no hay costuras en el audio. El mismo video baja a 215 s de render.
-->

---

## Iteración 2

# Las imágenes eran lo más caro

- Cada imagen generada: unos **0,04 USD**. Un video de 5 minutos: cerca de **0,32 USD** solo en imágenes.
- Y eran lo menos controlable: estilo, texto dentro de la imagen, filtros.

**Cambio:** escenas vectoriales dibujadas en código, con un catálogo cerrado de escenarios y objetos.

Costo de dibujar una escena: **cero llamadas al modelo**.

---

## Iteración 3

# El guion en ciclos

<div class="flow">
<span>Situación</span><i>→</i>
<span>Concepto</span><i>→</i>
<span>Consecuencia</span><i>↺</i>
</div>

<br>

- **Situación:** algo que puedes imaginar, antes de nombrar el término.
- **Concepto:** le pone nombre y lo explica con el documento.
- **Consecuencia:** qué pasa si lo dejas así, y abre el ciclo siguiente.

<div class="muted">"Si enrollas un cable en un tubo y le pasas corriente" · "eso es un electroimán" · "pero el cable se calienta"</div>

---

<!-- _class: demo -->

## Demo, parte 2

# Veamos el video

---

## Lo que se ve

![w:1120](assets/video-scenes.png)

<div class="muted">Un escenario por video. Cada objeto conserva su lugar y su nombre, y muestra su estado.</div>

---

<!-- _class: tight -->

## Iteración 4

# Prompts que se pueden depurar

```yaml
---
name: script-evaluator
description: System prompt of the Script evaluator: answers each rubric criterion 1 or 0...
inputs: none; the user message holds the document and the script read aloud
outputs: script_review JSON: one entry per criterion, named by its id, with cycle, beat, evidence and met
version: 3.0.0
---
```

- **Versión A.B.C:** A cambia el contrato con el código, B cambia las reglas, C es redacción.
- La versión de cada prompt queda en la **metadata** de cada video.
- **Guía base** neutra; las reglas de cada familia de modelos, en un archivo aparte **por rol**.

---

<!-- _class: tight -->

## Criterios sin ambigüedad

# Qué sí y qué no

```text
### situation_pictured
Question: Is every situation something the viewer can picture?

Do:
- Set 1 when a situation describes a thing or an action.
- Set 0 when a situation is only an abstract statement.

Don't:
- Don't set 0 because the situation is about software or a process, when it names an action.
- Don't set 0 because the situation opens with "si": the writer was told so.
```

<div class="muted">Los "Don't" salieron de falsos positivos reales: antes, el evaluador reprobaba lo que el escritor tenía orden de hacer.</div>

---

<!-- _class: tight -->

## Salidas estructuradas

# El modelo no puede salirse del molde

```python
class ScriptCriterion(Closed):        # un modelo Pydantic por salida
    cycle: Integer
    beat: Beat
    evidence: Evidence                # no vacía: validador en código
    met: Literal[0, 1]

outputConfig={"textFormat": {"type": "json_schema",
    "structure": {"jsonSchema": {"schema": json.dumps(schema), "name": schema_name}}}}
```

- Del modelo salen **el esquema** que se envía a Bedrock y **la validación** de la respuesta.
- Bedrock compila el esquema en una gramática: la respuesta **tiene** esa forma.
- Lo que la gramática no admite (largos, rangos) queda como validador.

---

## El evaluador

# Un 1 o un 0 por criterio

El evaluador responde **cada criterio**, con una línea de evidencia. El puntaje lo calcula el código.

Primer bench con el evaluador nuevo:

<div class="big">2 de 9</div>

revisiones se podían leer. Las otras siete no tenían puntaje.

---

<!-- _class: tight -->

## El evaluador

# Qué había en una respuesta cortada

```text
{   "situation_pictured":                              {     "cycle": 1,
    "beat": "situation",     "evidence": "La situación 'Tienes un documento
    largo que nadie lee' no describe una acción o cosa concreta..."
                                                                          
                                                                          
```

Después de la primera evidencia: **espacios en blanco** hasta agotar los tokens.

- La gramática obliga a que el JSON sea válido, y los espacios entre elementos **son JSON válido**.
- Una respuesta sana mide unos **300 tokens**. Las cortadas llegaban exactas al techo.
- Subir el techo no servía: los espacios llenaban cualquier techo.

---

## El evaluador

# Tres causas, tres mediciones

| Lo que pasaba | Lo que lo arregló |
|---|---|
| Lista sin límite: escribía entradas hasta agotar los tokens | Estructura |
| Con límite: respondía **un** criterio cinco veces | Una propiedad obligatoria **por criterio** |
| Aun así, 4 de 9 se cortaban por espacios en blanco | Regla "JSON compacto" y **un** reintento |

<div class="muted">Dos de las tres causas no eran las que yo creía antes de medir.</div>

---

## El evaluador

# La regla que arreglaba una cosa rompía otra

| | Con la regla | Sin la regla |
|---|---|---|
| Evaluador: respuestas cortadas | <span class="ok">3 de 20</span> | <span class="bad">11 de 20</span> |
| Escritor del guion: respuestas cortadas | <span class="bad">2 de 7</span> | <span class="ok">0 de 10</span> |

**Decisión:** la regla va solo al evaluador. Las reglas por modelo ahora son **por rol**.

Resultado: <span class="ok">10 de 10</span> revisiones legibles, 10 de 10 guiones aceptados.

<!--
Sin el experimento con el escritor, la regla se habría quedado en todos los prompts.
-->

---

## Valores con evidencia

# Ningún número porque sí

- Una tabla con **cada constante**: de dónde sale y qué la respalda.
- Tres tipos de origen: **medido**, **cuota** del servicio o **elegido**.
- Un test falla si aparece una constante sin su fila.

Ejemplo: el techo de tokens del evaluador pasó de 2000 a **800** porque una respuesta sana mide entre 187 y 471.

---

## Lo que cuesta

<div class="row">
<div>

<div class="big">0,16</div>

USD por un video de 4 minutos

</div>
<div>

<div class="big">5 min</div>

de principio a fin

</div>
</div>

<br>

| Dónde se va | Costo | Tiempo |
|---|---|---|
| Narración (Polly) | **70 %** | 11 % |
| Render | 23 % | **66 %** |
| Guion y plan (Bedrock) | 7 % | 7 % |

---

## La web

<div class="row">
<div>

![w:520](assets/progress-page.png)

</div>
<div>

# Saber en qué va

- El **paso** actual y su mensaje.
- Un **porcentaje** ponderado por el tiempo medido de cada etapa.
- El **puntaje** de cada evaluador.
- Un estado diseñado para cada cosa que puede salir mal.

</div>
</div>

<!--
El porcentaje sale de pesos medidos: render es más de la mitad del tiempo y avanza por chunk terminado.
-->

---

## Lo que aprendí

- **Medir antes de ajustar.** Las dos veces que supuse la causa, estaba equivocado.
- **La estructura le gana al prompt.** Lo que el esquema obliga, el modelo no lo olvida.
- **Una regla de prompting es por modelo y por rol.** Lo que ayuda a uno le hace daño a otro.
- **Verificar en código lo que se pueda.** Las citas, los largos y las etiquetas no se le preguntan al modelo.
- **El costo no está donde uno cree.** El modelo es el 7 %; la voz, el 70 %.

---

## Lo que viene

# Escenas compuestas

<video src="media/composed.mp4" controls muted></video>

<!--
Prototipo en video, todavía no lo genera el producto. Ocho arreglos; las láminas toman foco por turno.
-->

---

## Lo que viene

- **Escenas compuestas:** fondo vectorial, personajes opcionales y de una a tres láminas en la misma escena.
- **Un ejemplo por criterio** después de cada lista de qué sí y qué no.
- **El esquema de salida dentro del prompt**, además de la gramática.
- Reescribir un término sin explicar aunque el evaluador apruebe todo.

---

<!-- _class: lead -->
<!-- _paginate: false -->

<div class="row">
<div>

# Gracias

## Preguntas

<br>

**Sergio Estrella** · Forward Deployed Engineer

`linkedin.com/in/djkde`

`sergioestrella.com`

</div>
<div class="qr">

![w:250](assets/qr/repo.svg)

<span class="muted">El repositorio en GitHub</span>

</div>
<div class="qr">

![w:250](assets/qr/enlaces.svg)

<span class="muted">Enlaces y contacto</span>

</div>
</div>
