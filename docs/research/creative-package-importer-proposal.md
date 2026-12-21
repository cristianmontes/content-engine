# Propuesta de importación de Creative Package

Documento de diseño para revisión. La [auditoría](creative-package-contract-audit.md)
se limita al diagnóstico sin persistir episodios. Una primera entrega útil sería
inspeccionar y validar un ZIP local y presentar sus conflictos antes de escribir.

## Evidencia de compatibilidad

Se probaron las siete raíces de cada paquete con model_validate_json para
cada uno de los cinco contratos internos (490 combinaciones). Ninguna se
acepta directamente. El mismo literal 1.0 no implica la misma semántica.
La conversión experimental de los 252 registros files a ArtifactReference
sí pasó en memoria, asignando un kind ilustrativo por MIME y la versión
interna explícita. Esa prueba comprueba forma, sin publicar artefactos.

| Destino | Reutilizable | Transformación, información ausente o pérdida |
|---|---|---|
| EpisodeBrief | episodeId, targetDurationSeconds | Confirmar idioma y perfil. Solicitar topic, audience, objective, format y tone. Un título o categoría no establece el encargo original. |
| ContentProfile | target aporta orientación y timing a veces aporta indicios | Seleccionar un perfil local validado. Confirmar identidad, nombre, idioma, estilo narrativo y visual, tono, WPM y referencia de voz. Un profileId de timing no demuestra que sea el perfil editorial. |
| ScriptDocument | episodeId, title y texto por segmento | Declarar scriptId nuevo, mapear id a segmentId, comprobar order antes de conservar posición y obtener role explícito o una política aprobada. Guardar aparte wordCount, duración, narrativa exacta y orden original. |
| ArtifactReference | id, sha256, sizeBytes, mimeType y path | Proponer artifactId con ámbito y kind explícito, convertir mimeType a mediaType y anteponer la ruta interna autorizada. Volver a medir bytes. Separar el hash original del canónico. |
| GenerationProvenance | ZIP y miembros medidos como evidencia de entrada | Registrar solo el evento de ingestión local observado. generatedAt del manifiesto pertenece al paquete. No aporta reloj individual, modelo, revisión, semilla, solicitud preparada, proveedor, coste ni tiempo verificables. |

Los 14 guiones tienen idioma es-419, que no coincide con la región alfabética
de dos letras del contrato actual. No truncar a es sin consentimiento.
Conservar la etiqueta original y requerir un mapeo explícito o una futura
revisión versionada del contrato. El modelo rechaza además claves externas,
la ausencia de scriptId, segmentId y role. Los IDs de personaje en mayúsculas
y C1B-N tampoco cumplen la gramática interna de slugs. Conservar el ID y
su ámbito con un mapa reversible y detectar colisiones antes de transformarlo.

El flujo script import actual espera un ScriptDocument interno, valida el
idioma del brief y registra una copia canónica con procedencia manual. No
debe usarse para atribuir una generación ni para ingerir directamente estos
JSON. El almacén admite copias binarias y documentos canónicos con registro
explícito. No hay caché global direccionada por contenido. El manifiesto
local es propiedad de storage. Nunca sustituirlo por el externo.

## Contrato externo candidato

Creative Studio sería productor y un adaptador de Content Engine sería
consumidor. Negociar la versión del paquete por separado de las siete
versiones documentales. Conservar datos originales autorizados, versión,
huella y diagnóstico incluso si se requiere revisión. No usar el ZIP
directamente como contrato de Video Engine.

1. Manifiesto con identidad, versión, estado, catálogo, escenas, contadores
   y lista de miembros con ruta, ID, MIME, bytes y SHA-256. Definir formalmente
   la exclusión de su propio hash y una posible firma externa.
2. Guion con texto continuo, idioma original, estimaciones y segmentos
   ordenados. Storyboard con enlaces explícitos muchos a muchos, fragmentos,
   duración provisional y destino de imagen. Permitir formatos verticales y
   horizontales, duraciones variables y, por ejemplo, 8–14 escenas para 60 s.
3. Personajes y referencias con variantes diferenciadas para ID de catálogo,
   ruta local y recurso externo. Mantener edades textuales y distinguir una
   cadena de una lista. No dividir texto libre por comas. Conservar framing
   textual o estructurado y las cuatro formas de timing sin inventar claves.
4. Calidad por escena con lista de regeneraciones independiente de la lista
   aprobada. Diferenciar hashes, rutas y conjuntos de referencias. Conservar
   extensiones de intentos cuando existan. No exigir bytes de descartes.
5. Investigación y metadatos como documentos diferenciados. Preservar fuentes,
   adaptaciones y alternativas editoriales sin visitas de red. No hay hoy
   modelos internos completos para estos documentos, personajes, storyboard,
   catálogo o revisión visual. Archivar evidencia autorizada por separado.

Aplicar la [matriz](creative-package-field-matrix.md) como conjunto de casos,
sin convertir presencia universal en obligatoriedad. Detectar rasgos A–H
por documento tras validar tipos y versiones. Priorizar discriminadores
positivos como framing objeto, claves de timing y attempts. Una lista vacía
no demuestra el tipo de sus elementos. Si dos reglas chocan, o una combinación
es nueva, presentar los rasgos y detener la normalización hasta revisión.
No depender de fechas, orden de claves, cantidad fija de escenas o nombres.

## Secuencia de implementación propuesta

1. Un módulo de lectura con inventario, seguridad ZIP y streaming de integridad
   compartidos por inspect y validate. Mantener límites y contadores en la
   misma lectura para evitar inspeccionar un archivo e importar otro.
2. Un módulo de contratos externos y variantes. Verificar restricciones cruzadas
   en una función separada y devolver hallazgos estructurados con severidad,
   documento, ruta, comparación y acción. Sin volcar contenido de producción.
3. Adaptadores pequeños por diferencia observada y normalización interna en
   memoria. Mostrar transformaciones, pérdidas y datos requeridos antes de
   aceptar. Probar determinismo, colisiones, referencias externas y variantes
   con fixtures sintéticos. No crear ocho importadores independientes.
4. Solo después de aprobar los contratos, un servicio de importación con
   registro de origen, conflictos, informe y publicación mediante storage.
   Mantener el CLI fino. Evaluar primero `package inspect` y `package validate`,
   después `package import` y finalmente `package import-directory` secuencial
   con resultado por ZIP. Ninguno está implementado en esta fase.

## Integridad, repetición y recuperación

Guardar separadamente el digest de bytes del ZIP, el del inventario ordenado
de rutas y hashes originales y una identidad normalizada futura que incluya
versión del adaptador, perfil, decisiones de conversión y bytes canónicos.
La huella content del diagnóstico representa solo el segundo nivel y excluye
cabeceras, raíz y metadatos ZIP. La huella shape no prueba igualdad de contenido.

| Situación | Política propuesta |
|---|---|
| Mismo episodio y ZIP repetido | Verificar registro previo, integridad y opciones. Informar coincidencia, sin reescritura. Reutilización explícita. |
| Mismo episodio, ZIP diferente | Comparar inventario. Si solo cambia el contenedor, registrar equivalencia de miembros y ambos orígenes sin duplicar automáticamente. Si varía contenido exigir revisión y nueva revisión o workspace. |
| Versión distinta | Detectar y validar de nuevo. Rechazar versión no soportada para importación. No migrar implícitamente. |
| Bytes iguales entre episodios | Conservar identidad y procedencia independientes. Medir el coste antes de proponer deduplicación. |
| IDs o rutas en conflicto | Rechazar antes de publicar. Nunca elegir el último miembro ni sobrescribir. |
| Interrupción o workspace parcial | Para uno nuevo preparar un hermano temporal y verificar antes de renombrar. En uno existente conservar el manifiesto previo y listar huérfanos. Comparar hashes y requerir decisión explícita antes de reanudar. |
| Dos escritores | Serializar por workspace y rechazar el segundo. El supuesto actual de escritor único no proporciona un bloqueo. |

La publicación actual de artefacto y manifiesto son operaciones distintas.
Una importación de varios archivos necesita una estrategia explícita de
recuperación y una prueba final de integridad antes de declarar éxito.

## Seguridad y niveles de decisión

**Bloqueo de seguridad o integridad.** Rechazar traversal, nombres absolutos
o de unidad, separadores ambiguos, enlaces, dispositivos, entradas cifradas,
colisiones Unicode, de caja y de archivo con directorio. Comparar cabeceras
locales y centrales y controlar solapamientos. Nunca extraer indiscriminadamente.
Rechazar claves duplicadas, números no finitos, CRC fallido, hashes incorrectos,
PNG inválido y expansión excesiva. Medir bytes reales durante descompresión
y finalizar procesos con límites de memoria y tiempo. Decodificar en aislamiento,
sin red, y controlar dimensiones antes de asignar buffers. Tratar prompts,
URL y metadatos como datos no ejecutables. Aplicar lista permitida de campos,
detectar secretos antes de persistir y aislar material sospechoso sin imprimirlo.

**Límites iniciales ajustables.** Se midieron 19 entradas por paquete,
35 409 454 bytes descomprimidos como máximo, 3 582 495 por PNG, 36 415
por JSON y una expansión máxima por entrada de 6,533. Empezar con 128
entradas, 128 MiB por archivo y por expansión total, 16 MiB por imagen,
2 MiB por JSON y 8 MiB JSON acumulados, 100:1 por entrada y 16 MP por imagen.
Permiten más escenas, mayor resolución y nuevas descripciones. Revisar con
otros formatos y límites agregados de CPU, memoria, disco y tiempo por lote.
No convertir las cifras de la muestra en topes del dominio.

**Compatibilidad.** Bloquear importación de una versión desconocida, idioma
sin mapeo, ausencia de integridad exigida o enlace requerido roto, conservando
el diagnóstico. Permitir inspección de extensiones y variantes conocidas.
Avisar de referencias externas sin verificación y catálogos con entradas sin
uso. Exigir decisión si se necesitan para reproducir la producción.

**Revisión editorial y visual.** Auditar presupuesto, duración, rachas sin
personajes y resolución según el perfil elegido. Un desvío puede impedir la
entrega bajo ese perfil sin implicar corrupción del archivo. La aprobación
declarada por el productor no implica aprobación editorial interna.

## Decisiones abiertas

Acordar con el productor versión negociable, autoridad de las firmas,
identidad de revisión y semántica de referencias históricas. Resolver con
edición la etiqueta regional, perfil, roles y conservación de texto exacto.
Decidir la retención y el acceso a originales sensibles y si la recuperación
debe limitarse inicialmente a workspaces nuevos.
