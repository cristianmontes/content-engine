# Matriz empírica de campos

Fase 5.1.E.1. Esta tabla describe los 98 documentos de 14 ZIP, sin definir obligatoriedad futura.
Hay 187 rutas, 157 presentes en todos los paquetes. Las claves observadas usan camelCase.
Cada raíz representa un objeto. Los corchetes agrupan elementos sin importar la posición.
Un elemento ausente de una lista vacía no cuenta como propiedad omitida.

**Lectura.** P es el número de paquetes, N el de valores, F las ausencias entre objetos
padre presentes y V los contenedores vacíos. Los tipos incluyen frecuencias y hasta
dos ejemplos de paquete por variación. Los intervalos corresponden a valores numéricos
o a longitudes de listas y números de claves. Se separan enteros de decimales según
la representación JSON. Ningún valor fue null y ningún objeto estuvo vacío.
El informe externo `field-matrix.json` desglosa cada observación por paquete,
sus ausencias, frecuencias de tipos, longitudes, rangos y valores categóricos seleccionados.

1 = apollo-daphne | 2 = arachne | 3 = birth-aphrodite | 4 = birth-athena | 5 = icarus | 6 = king-midas | 7 = narcissus | 8 = orpheus-eurydice | 9 = pandora | 10 = perseus-medusa | 11 = poseidon-athena | 12 = prometheus | 13 = sisyphus | 14 = theseus-minotaur

## character-bible.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `character-bible` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 4…4 |
| `character-bible.characters` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 2…8 |
| `character-bible.characters[]` | 14 | 51 | 0 | 0 | object × 51 (1, 2) | long. 12…12 |
| `character-bible.characters[].accessories` | 14 | 51 | 0 | 0 | array × 15 (3, 8) / string × 36 (1, 2) | long. 1…5 |
| `character-bible.characters[].accessories[]` | 4 | 23 | 0 | 0 | string × 23 (3, 8) |  |
| `character-bible.characters[].apparentAge` | 14 | 51 | 0 | 0 | integer × 43 (1, 2) / string × 8 (12) | 20…85 |
| `character-bible.characters[].appearance` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].build` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].clothing` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].colorPalette` | 14 | 51 | 0 | 0 | array × 45 (1, 2) / string × 6 (13) | long. 1…4 |
| `character-bible.characters[].colorPalette[]` | 13 | 90 | 0 | 0 | string × 90 (1, 2) |  |
| `character-bible.characters[].facialFeatures` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].hairAndBeard` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].id` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].invariants` | 14 | 51 | 0 | 0 | array × 45 (1, 2) / string × 6 (13) | long. 1…4 |
| `character-bible.characters[].invariants[]` | 13 | 137 | 0 | 0 | string × 137 (1, 2) |  |
| `character-bible.characters[].name` | 14 | 51 | 0 | 0 | string × 51 (1, 2) |  |
| `character-bible.characters[].referenceImages` | 14 | 51 | 0 | 5 | array × 51 (1, 2) | long. 0…10 |
| `character-bible.characters[].referenceImages[]` | 14 | 65 | 0 | 0 | string × 65 (1, 2) |  |
| `character-bible.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.visualGuide` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 7…7 |
| `character-bible.visualGuide.aesthetic` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.visualGuide.architecture` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.visualGuide.artDirection` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.visualGuide.color` | 14 | 14 | 0 | 0 | array × 8 (1, 2) / string × 6 (3, 8) | long. 3…4 |
| `character-bible.visualGuide.color[]` | 8 | 25 | 0 | 0 | string × 25 (1, 2) |  |
| `character-bible.visualGuide.lighting` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.visualGuide.scale` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `character-bible.visualGuide.setting` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |

## manifest.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `manifest` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 11…11 |
| `manifest.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `manifest.files` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 18…18 |
| `manifest.files[]` | 14 | 252 | 0 | 0 | object × 252 (1, 2) | long. 5…7 |
| `manifest.files[].height` | 1 | 12 | 240 | 0 | integer × 12 (12) | 1672…1672 |
| `manifest.files[].id` | 14 | 252 | 0 | 0 | string × 252 (1, 2) |  |
| `manifest.files[].mimeType` | 14 | 252 | 0 | 0 | string × 252 (1, 2) |  |
| `manifest.files[].path` | 14 | 252 | 0 | 0 | string × 252 (1, 2) |  |
| `manifest.files[].sha256` | 14 | 252 | 0 | 0 | string × 252 (1, 2) |  |
| `manifest.files[].sizeBytes` | 14 | 252 | 0 | 0 | integer × 252 (1, 2) | 592…3582495 |
| `manifest.files[].width` | 1 | 12 | 240 | 0 | integer × 12 (12) | 941…941 |
| `manifest.generatedAt` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `manifest.generatedImages` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 12…18 |
| `manifest.includedImages` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 12…12 |
| `manifest.packageType` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `manifest.referenceCatalog` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 3…12 |
| `manifest.referenceCatalog[]` | 14 | 92 | 0 | 0 | object × 92 (1, 2) | long. 4…4 |
| `manifest.referenceCatalog[].description` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `manifest.referenceCatalog[].id` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `manifest.referenceCatalog[].sha256` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `manifest.referenceCatalog[].source` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `manifest.requestedScenes` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 12…12 |
| `manifest.scenes` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 12…12 |
| `manifest.scenes[]` | 14 | 168 | 0 | 0 | object × 168 (1, 2) | long. 4…4 |
| `manifest.scenes[].characters` | 14 | 168 | 0 | 38 | array × 168 (1, 2) | long. 0…4 |
| `manifest.scenes[].characters[]` | 14 | 166 | 0 | 0 | string × 166 (1, 2) |  |
| `manifest.scenes[].imagePath` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `manifest.scenes[].referenceImages` | 14 | 168 | 0 | 66 | array × 168 (1, 2) | long. 0…2 |
| `manifest.scenes[].referenceImages[]` | 14 | 121 | 0 | 0 | string × 121 (1, 2) |  |
| `manifest.scenes[].sceneId` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `manifest.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `manifest.status` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |

## metadata.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `metadata` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 10…10 |
| `metadata.alternativeTitles` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 2…3 |
| `metadata.alternativeTitles[]` | 14 | 29 | 0 | 0 | string × 29 (1, 2) |  |
| `metadata.category` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `metadata.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `metadata.extendedDescription` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `metadata.hashtags` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 2…5 |
| `metadata.hashtags[]` | 14 | 54 | 0 | 0 | string × 54 (1, 2) |  |
| `metadata.keywords` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 4…7 |
| `metadata.keywords[]` | 14 | 71 | 0 | 0 | string × 71 (1, 2) |  |
| `metadata.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `metadata.shortDescription` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `metadata.thumbnailText` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `metadata.title` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |

## quality-report.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `quality-report` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 8…8 |
| `quality-report.approved` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 12…12 |
| `quality-report.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `quality-report.generated` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 12…18 |
| `quality-report.regenerations` | 14 | 14 | 0 | 5 | array × 14 (1, 2) | long. 0…6 |
| `quality-report.regenerations[]` | 9 | 18 | 0 | 0 | object × 18 (2, 4) | long. 6…8 |
| `quality-report.regenerations[].newPrompt` | 2 | 7 | 11 | 0 | string × 7 (6, 9) |  |
| `quality-report.regenerations[].newReference` | 9 | 18 | 0 | 2 | array × 11 (5, 6) / string × 7 (2, 4) | long. 0…2 |
| `quality-report.regenerations[].newReference[]` | 3 | 14 | 0 | 0 | string × 14 (5, 6) |  |
| `quality-report.regenerations[].originalPrompt` | 9 | 18 | 0 | 0 | string × 18 (2, 4) |  |
| `quality-report.regenerations[].originalReference` | 9 | 18 | 0 | 2 | array × 11 (5, 6) / string × 7 (2, 4) | long. 0…2 |
| `quality-report.regenerations[].originalReference[]` | 3 | 12 | 0 | 0 | string × 12 (5, 6) |  |
| `quality-report.regenerations[].reason` | 9 | 18 | 0 | 0 | string × 18 (2, 4) |  |
| `quality-report.regenerations[].rejectedSha256` | 2 | 7 | 11 | 0 | string × 7 (6, 9) |  |
| `quality-report.regenerations[].result` | 9 | 18 | 0 | 0 | string × 18 (2, 4) |  |
| `quality-report.regenerations[].sceneId` | 9 | 18 | 0 | 0 | string × 18 (2, 4) |  |
| `quality-report.requested` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 12…12 |
| `quality-report.reviewMethod` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `quality-report.scenes` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 12…12 |
| `quality-report.scenes[]` | 14 | 168 | 0 | 0 | object × 168 (1, 2) | long. 14…16 |
| `quality-report.scenes[].anatomy` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].approvedAsset` | 2 | 24 | 144 | 0 | string × 24 (6, 9) |  |
| `quality-report.scenes[].aspectDeviationPercent` | 14 | 168 | 0 | 0 | number × 168 (1, 2) | 0.05316321105794941…0.05316321105794941 |
| `quality-report.scenes[].attempts` | 2 | 24 | 144 | 0 | integer × 24 (6, 9) | 1…3 |
| `quality-report.scenes[].cinematography` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].composition` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].coverLossPercent` | 14 | 168 | 0 | 0 | number × 168 (1, 2) | 0.05313496280552332…0.05316321105794941 |
| `quality-report.scenes[].height` | 14 | 168 | 0 | 0 | integer × 168 (1, 2) | 1672…1672 |
| `quality-report.scenes[].horizontalCropSourcePixels` | 14 | 168 | 0 | 0 | integer × 2 (6, 9) / number × 166 (1, 2) | 0…0.5 |
| `quality-report.scenes[].motion` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].narrativeMatch` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].review` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].scaleToCover` | 14 | 168 | 0 | 0 | number × 168 (1, 2) | 1.1483253588516746…1.148936170212766 |
| `quality-report.scenes[].sceneId` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].status` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `quality-report.scenes[].width` | 14 | 168 | 0 | 0 | integer × 168 (1, 2) | 940…941 |
| `quality-report.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |

## research.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `research` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 6…6 |
| `research.adaptations` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 1…4 |
| `research.adaptations[]` | 14 | 29 | 0 | 0 | string × 29 (1, 2) |  |
| `research.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `research.mythology` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `research.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `research.selectedVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `research.sources` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 1…3 |
| `research.sources[]` | 14 | 26 | 0 | 0 | object × 26 (1, 2) | long. 3…3 |
| `research.sources[].finding` | 14 | 26 | 0 | 0 | string × 26 (1, 2) |  |
| `research.sources[].url` | 14 | 26 | 0 | 0 | string × 26 (1, 2) |  |
| `research.sources[].work` | 14 | 26 | 0 | 0 | string × 26 (1, 2) |  |

## script.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `script` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 8…8 |
| `script.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `script.language` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `script.narrativeText` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `script.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `script.segments` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 12…12 |
| `script.segments[]` | 14 | 168 | 0 | 0 | object × 168 (1, 2) | long. 3…3 |
| `script.segments[].id` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `script.segments[].order` | 14 | 168 | 0 | 0 | integer × 168 (1, 2) | 1…12 |
| `script.segments[].text` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `script.targetDurationSeconds` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 60…60 |
| `script.title` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `script.wordCount` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 81…97 |

## storyboard.json

| Ruta | P | N | F | V | Tipo × N (ejemplos) | Rango |
|---|---:|---:|---:|---:|---|---|
| `storyboard` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 6…6 |
| `storyboard.episodeId` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `storyboard.referenceCatalog` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 3…12 |
| `storyboard.referenceCatalog[]` | 14 | 92 | 0 | 0 | object × 92 (1, 2) | long. 4…4 |
| `storyboard.referenceCatalog[].description` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `storyboard.referenceCatalog[].id` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `storyboard.referenceCatalog[].sha256` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `storyboard.referenceCatalog[].source` | 14 | 92 | 0 | 0 | string × 92 (1, 2) |  |
| `storyboard.scenes` | 14 | 14 | 0 | 0 | array × 14 (1, 2) | long. 12…12 |
| `storyboard.scenes[]` | 14 | 168 | 0 | 0 | object × 168 (1, 2) | long. 20…20 |
| `storyboard.scenes[].cameraAngle` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].characters` | 14 | 168 | 0 | 38 | array × 168 (1, 2) | long. 0…4 |
| `storyboard.scenes[].characters[]` | 14 | 166 | 0 | 0 | string × 166 (1, 2) |  |
| `storyboard.scenes[].colorPalette` | 14 | 168 | 0 | 0 | array × 144 (1, 2) / string × 24 (12, 13) | long. 2…4 |
| `storyboard.scenes[].colorPalette[]` | 12 | 435 | 0 | 0 | string × 435 (1, 2) |  |
| `storyboard.scenes[].composition` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].emotionalTone` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].environment` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].framing` | 14 | 168 | 0 | 0 | object × 12 (12) / string × 156 (1, 2) | long. 3…3 |
| `storyboard.scenes[].framing.aspectRatio` | 1 | 12 | 0 | 0 | string × 12 (12) |  |
| `storyboard.scenes[].framing.fit` | 1 | 12 | 0 | 0 | string × 12 (12) |  |
| `storyboard.scenes[].framing.position` | 1 | 12 | 0 | 0 | string × 12 (12) |  |
| `storyboard.scenes[].imagePath` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].imagePrompt` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].lighting` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].narrationExcerpt` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].narrativePurpose` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].order` | 14 | 168 | 0 | 0 | integer × 168 (1, 2) | 1…12 |
| `storyboard.scenes[].referenceImages` | 14 | 168 | 0 | 66 | array × 168 (1, 2) | long. 0…2 |
| `storyboard.scenes[].referenceImages[]` | 14 | 121 | 0 | 0 | string × 121 (1, 2) |  |
| `storyboard.scenes[].sceneId` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].scriptSegmentIds` | 14 | 168 | 0 | 0 | array × 168 (1, 2) | long. 1…1 |
| `storyboard.scenes[].scriptSegmentIds[]` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].shotType` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].suggestedCameraMotion` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.scenes[].suggestedDurationSeconds` | 14 | 168 | 0 | 0 | integer × 138 (1, 2) / number × 30 (6, 9) | 2…8.3 |
| `storyboard.scenes[].visualDescription` | 14 | 168 | 0 | 0 | string × 168 (1, 2) |  |
| `storyboard.schemaVersion` | 14 | 14 | 0 | 0 | string × 14 (1, 2) |  |
| `storyboard.target` | 14 | 14 | 0 | 0 | object × 14 (1, 2) | long. 2…2 |
| `storyboard.target.height` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 1920…1920 |
| `storyboard.target.width` | 14 | 14 | 0 | 0 | integer × 14 (1, 2) | 1080…1080 |
| `storyboard.timing` | 14 | 14 | 0 | 0 | object × 4 (3, 8) / string × 10 (1, 2) | long. 3…4 |
| `storyboard.timing.description` | 2 | 2 | 2 | 0 | string × 2 (3, 11) |  |
| `storyboard.timing.note` | 1 | 1 | 3 | 0 | string × 1 (13) |  |
| `storyboard.timing.profileId` | 1 | 1 | 3 | 0 | string × 1 (8) |  |
| `storyboard.timing.provisional` | 2 | 2 | 2 | 0 | boolean × 2 (3, 11) |  |
| `storyboard.timing.status` | 2 | 2 | 2 | 0 | string × 2 (8, 13) |  |
| `storyboard.timing.targetDurationSeconds` | 4 | 4 | 0 | 0 | integer × 3 (3, 8) / number × 1 (13) | 60…60 |
| `storyboard.timing.wordsPerMinute` | 1 | 1 | 3 | 0 | integer × 1 (8) | 90…90 |

## Lectura por conceptos

- Las siete raíces comparten `episodeId` y `schemaVersion` de tipo cadena.
  El único valor de versión es `1.0`. El tipo del manifiesto toma
  `creative-package` (11) o `creative-package-v1` (3), el estado es `complete`.
  Los 168 estados de escena son `approved`. Los MIME observados son
  `image/png` y `application/json`. El idioma es `es-419`.
- `generatedAt` usa fecha y hora UTC con fracción de seis dígitos y +00:00 en 12
  paquetes, o tres dígitos y Z en birth-aphrodite y poseidon-athena. No hay
  fecha de generación individual verificable para cada recurso.
- Los identificadores de episodio son slugs. Se observan segmentos seg-NN y
  escenas scene-NN. Los personajes usan letras mayúsculas, abreviaturas o
  nombres en minúscula. Las referencias usan ref-NN, ref-scene-NN y C1B-N.
  Los identificadores se interpretan dentro de su documento y episodio.
- Los 12 objetos de encuadre de Prometheus usan 9:16, cover y center.
  En el resto hay texto. El estado de timing puede ser texto libre incluso
  dentro del objeto. Orpheus incluye el perfil mythology-cinematic-v1.
- Las ausencias en files corresponden a dimensiones de imágenes de Prometheus.
  Los datos de intentos, activo aprobado, nuevo prompt y hash rechazado
  aparecen en king-midas y pandora. Los campos de timing dependen de la
  forma del objeto. Las rutas bajo regenerations[] solo se pueden observar
  cuando hay reintentos. Véase la [clasificación](creative-package-contract-audit.md).
