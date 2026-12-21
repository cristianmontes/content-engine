# Auditoría empírica de Creative Package · 5.1.E.1

## Resultado

Se inspeccionaron 14 ZIP (454 322 458 bytes), 266 miembros, 98 JSON y 168 PNG.
Los 252 miembros enumerados en los manifiestos coinciden en tamaño y SHA-256.
Los 168 PNG pasan el perfil visual. Ningún guion externo se acepta directamente
como ScriptDocument. Las diez huellas exactas se pueden describir con ocho
grupos de rasgos. No hay evidencia contractual para identificar quién ejecutó
cada flujo manual, skill, lote, Dot directo o programado.

## Inventario

Cada nombre de archivo se obtiene añadiendo `-creative-package-v1.zip` al ID.
La única raíz es el mismo ID. Cada ZIP contiene siete JSON y doce PNG sin
entradas de directorio adicionales. C y U suman bytes de miembros comprimidos
y descomprimidos. El tamaño ZIP incluye el contenedor. Método 8 es DEFLATE
y 0 es almacenamiento directo. Los prefijos de huella son solo para lectura.

| ID | ZIP bytes | C | U | U/C | Método | Grupo | Huella |
|---|---:|---:|---:|---:|---:|---|---|
| apollo-daphne | 34881545 | 34878883 | 35409454 | 1.01521 | 8 | A | bf1a3032a5 |
| arachne | 34441110 | 34438676 | 35019553 | 1.01687 | 8 | A | 09cb6ecca0 |
| birth-aphrodite | 30891561 | 30888823 | 32066834 | 1.03814 | 8 | E | 17c4b00825 |
| birth-athena | 34329070 | 34326446 | 34878370 | 1.01608 | 8 | A | 09cb6ecca0 |
| icarus | 31730659 | 31728263 | 32424935 | 1.02196 | 8 | C | 7e9e703652 |
| king-midas | 33473117 | 33470569 | 33470569 | 1.00000 | 0 | B | 957111ba48 |
| narcissus | 33634616 | 33632106 | 34204194 | 1.01701 | 8 | A | 09cb6ecca0 |
| orpheus-eurydice | 28598919 | 28596143 | 28596143 | 1.00000 | 0 | F | 5fce8bc65d |
| pandora | 31013554 | 31011120 | 31011120 | 1.00000 | 0 | B | 957111ba48 |
| perseus-medusa | 30007448 | 30004748 | 30809792 | 1.02683 | 8 | D | e73abad24a |
| poseidon-athena | 33855301 | 33852563 | 35043528 | 1.03518 | 8 | E | d1acb770ac |
| prometheus | 33750824 | 33748276 | 34304876 | 1.01649 | 8 | H | 44d58d88c8 |
| sisyphus | 30648000 | 30645528 | 31330022 | 1.02234 | 8 | G | 969967bd43 |
| theseus-minotaur | 33066734 | 33063958 | 33627477 | 1.01704 | 8 | A | 09cb6ecca0 |

## Compatibilidad por paquete

Todos tienen 12 segmentos, 12 escenas, 12 imágenes aprobadas e incluidas,
objetivo de 60 s y suma sugerida de 60 s. Las palabras declaradas coinciden
con las calculadas y su número equivale aquí a las palabras por minuto
planificadas. G cuenta generaciones declaradas. Cat. indica entradas de catálogo
y entre paréntesis las no utilizadas por personajes o escenas. Vacías cuenta
escenas sin personajes declarados. Racha mide el máximo consecutivo y Primera
indica la primera escena con un personaje, con base uno. Fuentes cuenta URL.

| Episodio | Grupo | Palabras | s mín.–máx. | G | Cat. | Vacías | Racha | Primera | Fuentes |
|---|---|---:|---|---:|---|---:|---:|---:|---:|
| apollo-daphne | A | 84 | 5–5 | 12 | 12 (9) | 3 | 1 | 1 | 1 |
| arachne | A | 86 | 5–5 | 14 | 12 (8) | 4 | 2 | 1 | 1 |
| birth-aphrodite | E | 97 | 4–6 | 12 | 3 (0) | 6 | 5 | 6 | 2 |
| birth-athena | A | 81 | 5–5 | 13 | 12 (7) | 3 | 1 | 1 | 1 |
| icarus | C | 94 | 3–7 | 14 | 3 (0) | 3 | 1 | 1 | 2 |
| king-midas | B | 97 | 3.09–6.19 | 13 | 3 (0) | 2 | 1 | 1 | 2 |
| narcissus | A | 83 | 5–5 | 13 | 12 (10) | 4 | 2 | 1 | 1 |
| orpheus-eurydice | F | 92 | 2–7 | 12 | 5 (0) | 0 | 0 | 1 | 2 |
| pandora | B | 94 | 2.56–8.3 | 18 | 5 (0) | 5 | 2 | 3 | 3 |
| perseus-medusa | D | 90 | 4–6 | 12 | 4 (0) | 1 | 1 | 2 | 3 |
| poseidon-athena | E | 88 | 4–6 | 14 | 3 (0) | 5 | 2 | 2 | 2 |
| prometheus | H | 97 | 3–8 | 13 | 3 (0) | 0 | 0 | 1 | 3 |
| sisyphus | G | 95 | 3–8 | 12 | 3 (0) | 0 | 0 | 1 | 2 |
| theseus-minotaur | A | 89 | 5–5 | 14 | 12 (9) | 2 | 1 | 1 | 1 |

## SHA-256 de los originales

| Episodio | SHA-256 |
|---|---|
| apollo-daphne | `b674cc7c9ce9e9374463f7fec6a5b776a30bac2d750c9a87e7e9580148c36cda` |
| arachne | `300a330ee2efebb7ead41f96af59415537139c91239b1afd8fd72bcff95d4091` |
| birth-aphrodite | `8a2e84d1daafd132b90d70254dea6eef75d9d2c4f0ac9aeb12f726d983de1748` |
| birth-athena | `14c54808d6c342ee4eb88975d881ee832f3a96ffcde840105ebe1eb8dbdccf55` |
| icarus | `bae66e22f958dcb520b0bef44402302ac08abfa5064f998c9168bc15d2fe37db` |
| king-midas | `c6bd627e81bab3b83eaf919c28be9533523620cd064343a202a47f3475e759e4` |
| narcissus | `67be27d338f697362e670353e0f57489744ee3041ffc142418bca1a2e3cb357b` |
| orpheus-eurydice | `58d2fc8804ba30599886e5f00cd6255ff0dff3c26d4e7c3ade548856b5fba5f9` |
| pandora | `120fe544ed64aae389d53646cec20df43f8bd599ea2790efcdc346362d347785` |
| perseus-medusa | `6ec8af7248ffb295de2e9ab35c1c96aaa5212006c86d0fcf917f986118e38ff0` |
| poseidon-athena | `c976b7de8d5888b5721eb156cfdba48ab77109964286ff7eab7b40955fb946f1` |
| prometheus | `bf475b44de706e80ed29cb15a3d1f63a2a9c63be27a227e8ef4479fad40e3963` |
| sisyphus | `3c6ac76f3240539259fdf5cfe030ba31fb8f1a9ea2cee91c611dc1adb572c504` |
| theseus-minotaur | `ecee1b5597baa32cffd7cfea2fc3200981cfc40f13fca2ffca3d72759c66b695` |

## Estructura y variantes

La [matriz de campos](creative-package-field-matrix.md) documenta los 187 caminos
observados. Se calcula SHA-256 sobre la lista ordenada de pares de ruta y lista
ordenada de tipos, serializada con json.dumps por defecto en Python 3.12.
No intervienen orden de claves, contenidos ni repeticiones. Un array vacío no
aporta tipos de elemento. Se distinguen integer y number. Resultan diez firmas
exactas y, por documento, cuatro de personajes, dos de manifiesto, una de
metadatos, cinco de calidad, una de investigación, una de guion y siete de
storyboard. Las firmas permiten detectar cambios, pero son sensibles a listas
vacías y a enteros escritos con decimal.

La siguiente agrupación es una interpretación de esos datos. A y E reúnen
cada una dos firmas por diferencias en regeneraciones vacías o pobladas.

| Grupo | Rasgos conjuntos de detección observados |
|---|---|
| A | Catálogo local de una referencia por escena, personajes de una letra mayúscula, timing textual, color de guía en lista. Si hay regeneración usa digest y ruta. |
| B | Calidad con attempts y approvedAsset, regeneración con newPrompt y rejectedSha256, tipo creative-package-v1. |
| C | Tipo creative-package-v1 sin extensiones de B, timing textual, referencias de regeneración en listas, accesorios en texto. |
| D | Tipo creative-package, timing textual, accesorios en lista, encuadre en texto y catálogo local parcial. |
| E | Timing con provisional y description, referencias ref-scene-NN y accesorios en lista. |
| F | Timing con profileId, status y wordsPerMinute, accesorios en lista. |
| G | Timing con note y status, paletas e invariantes de personaje en texto. |
| H | Dimensiones en files para PNG, framing como objeto, edad textual y catálogo externo. |

La etiqueta v1 del nombre no resuelve estos casos. No hay packageId ni
packageVersion independientes. Todos los schemaVersion son la cadena 1.0.
Los once creative-package y tres creative-package-v1 no definen por sí solos
la estructura. B y C comparten literal pero difieren en calidad. Tampoco hay
un indicador verificable que permita separar los experimentos iniciales,
lotes, ejecuciones directas o programadas. H corresponde al Prometheus
observado por sus rasgos. No extrapolar esa asociación a otros archivos.

## Integridad y relaciones observadas

- Los 14 ZIP contienen exactamente manifest, research, script, character-bible,
  storyboard, metadata y quality-report con extensión JSON, más imágenes
  images/scene-01.png a images/scene-12.png. No hay archivos inesperados.
  No se encontraron rutas duplicadas, equivalentes por normalización o caja,
  absolutas, con unidades Windows, ambiguas, con barras inversas o traversal,
  enlaces, entradas cifradas, errores de CRC ZIP, claves JSON repetidas ni
  constantes no finitas. No se extrajo nada.
- Cada manifiesto enumera seis JSON y doce PNG. Se validaron tamaño y SHA-256
  sobre los bytes originales de los 18 miembros, además del MIME por extensión.
  Las dimensiones declaradas en H coinciden. El manifiesto queda fuera de su
  propio inventario en los 14 casos. Su digest medido y el del ZIP son
  observaciones locales, sin firma ni valor externo de confianza. No hay
  miembros huérfanos adicionales. Faltan los bytes de tres referencias externas,
  sin contradicción demostrada de sus hashes.
- Coinciden nombre, raíz, episodeId de los siete documentos y títulos de guion
  y metadatos. Hay 26 referencias de investigación con URL HTTP(S), sin URL
  repetida dentro de cada episodio. Los objetos ofrecen work, url y finding.
  No existe un grafo de citas por segmento. No se visitaron enlaces ni se
  comprobó la veracidad de las afirmaciones.
- No hubo IDs duplicados en sus ámbitos. Los 168 segmentos están ordenados
  desde uno y cada escena apunta a uno, en el mismo orden y sin omisiones.
  Un espacio entre segmentos reconstruye exactamente narrativeText en los
  14 casos. Los 168 narrationExcerpt coinciden. La función interna usa dos
  saltos de línea, diferencia relevante para conservar el texto original.
  Hay una imagen por escena y una entrada de calidad por escena. Ninguna
  ruta huérfana. Coinciden orden, IDs, referencias y personajes de las dos
  listas de escenas. No se impone esta cardinalidad para futuros episodios.
- Los 51 personajes tienen uso declarado. Las 38 escenas sin personaje son
  consistentes entre documentos. No se identifica explícitamente un protagonista.
  El JSON diagnóstico indica la primera aparición por ID sin adjudicar ese rol.
  Las 1 267 palabras medidas con count_words coinciden con lo declarado.
  Todos caen en 81–99 para la referencia 90 ±10 %. Los tiempos positivos de
  2 a 8,3 s son sugerencias. La racha inicial de cinco escenas vacías de
  birth-aphrodite merece revisión editorial independiente de la integridad.
- Los dos catálogos coinciden por episodio. Hay 92 entradas, 89 con origen
  local y hash verificado. 43 entradas de A no se usan en las listas de
  escenas o personajes. El catálogo puede inventariar más imágenes de las
  que se usaron como referencia. No hay referencias repetidas dentro de una
  misma lista. H usa tres referencias C1B externas cuyos hashes no corresponden
  a PNG incluidos. Sus personajes contienen 20 referencias por ruta y las
  escenas combinan IDs con rutas de las escenas 09 y 11. Todas las rutas
  resuelven. Hay referencias hacia adelante, incluso entre escenas 10 y 11.
  No interpretar estas listas como un orden de ejecución.
- Los recuentos de calidad y manifiesto concuerdan. Se declaran 186 generaciones,
  168 aprobaciones y 18 regeneraciones. En Pandora hay dos regeneraciones
  para scene-03. Los intentos explícitos de B suman 13 y 18 y coinciden por
  escena con uno más sus regeneraciones. Ninguno de los siete hashes
  rechazados de B aparece como PNG de su paquete. Los pares originalReference
  y newReference son digest y ruta en seis casos, listas en once y rutas en
  uno. Una cadena de 64 hexadecimales no demuestra por sí sola qué identifica.
  Los descartes y los proveedores reales no son verificables desde el ZIP.

## Comprobación visual técnica

Firma 89504e470d0a1a0a, IHDR con CRC válido, color 2 (RGB) y 8 bits por canal
en 168 casos. FFmpeg local decodificó un fotograma por archivo a salida nula.
Se midieron de 1 919 023 a 3 582 495 bytes por PNG. No se repite ningún
SHA-256 dentro o entre paquetes. No se evaluó similitud perceptual, composición,
calidad artística ni cumplimiento exhaustivo de la especificación PNG.

| Tamaño nativo | N | Ancho/alto | Escala cover | Desviación relativa | Fracción recortada |
|---|---:|---:|---:|---:|---:|
| 941 × 1672 | 166 | 0,56279904 | 1,14832536 | 0,00053163 | 0,00053135 |
| 940 × 1672 | 2 | 0,56220096 | 1,14893617 | 0,00053163 | 0,00053163 |

Las excepciones de ancho son king-midas escena 12 y pandora escena 11.
Para r = (ancho/alto)/(9/16), se usan max(1080/ancho, 1920/alto),
abs(r−1) y 1−min(r,1/r). Coinciden con calidad tras convertir porcentajes
a fracciones. Las 168 cumplen mínimos 864 × 1536 y máximos 1,25, 0,01
y 0,01 respectivamente. No se infiere cuándo se adoptó el perfil.

## Ejecución y límites

Desde la raíz de Content Engine, con dos directorios de resultados nuevos.

```bash
set -e
source .venv/bin/activate
inbox="$HOME/workspace/creative-studio/inbox"
tmp=$(mktemp -d)
sha256sum "$inbox"/*-creative-package-v1.zip > "$tmp/before"
python tools/audit_creative_packages.py "$inbox" --decode --reports "$tmp/run1"
python tools/audit_creative_packages.py "$inbox" --decode --reports "$tmp/run2"
diff -qr "$tmp/run1" "$tmp/run2"
sha256sum -c "$tmp/before"
```

Sin --reports se imprime un único objeto JSON. Sin --decode solo se verifican
firma y cabecera PNG, con decoded nulo. Salida 0 al completar sin fallos de
estructura o integridad detectados, 1 sin archivos o con fallos individuales,
2 para uso o destino inválido. El inventario esperado es comparativo.
Las diferencias editoriales, de perfil o de compatibilidad interna no son
errores de transporte. El modo de informes crea archivos exclusivos.
La ejecución de referencia dejó los cinco JSON en
`~/workspace/creative-studio/diagnostics/phase-5.1.e.1/`. El inventario contiene
tamaños y hashes por miembro, image-analysis detalla cada PNG y
compatibility-matrix contiene tiempos individuales y comprobaciones cruzadas.

Límites por ZIP clásico monovolumen en esta herramienta de investigación:
128 MiB tanto de archivo como de contenido declarado, directorio central de
64 KiB, 128 entradas, 16 MiB por miembro, 2 MiB por JSON, 8 MiB de JSON total
y 100:1 por entrada. Se calcula el digest por bloques y se lee cada miembro
por separado con cota de tamaño más un byte. Se aceptan métodos 0 y 8.
La exploración de campos se limita a 48 niveles y 4096 rutas por paquete.
El límite de profundidad se aplica después del análisis JSON. La imagen
admite hasta 8192 por eje y 16 millones de píxeles. FFmpeg recibe solo
bytes por tubería con 10 s por imagen y 128 MiB por asignación individual.
Estas cotas no aíslan todo el proceso ni sustituyen un lector de producción.

Véase la [propuesta de importación](creative-package-importer-proposal.md).
