# Corrección de la inferencia estadística de la ablación

Análisis independiente de 24 contrastes: CR1 por fuente, t bilateral y BH en dos familias de 12. Intervalos percentiles puntuales del 95 % con 10 000 bootstrap por fuentes. No se generó ni puntuó texto; no se modificaron manuscritos, predicciones, descriptivos ni análisis anteriores.

## Resultados

- primary: 0/12 contrastes con q < 0.05; rango de diferencias [-0.1097, +0.7687] SARI.
- secondary: 6/12 contrastes con q < 0.05; rango de diferencias [-3.4479, +2.7640] SARI.

## Cambios de significación

No cambia la significación de ningún contraste respecto de Wilcoxon/BH por familia de 12.

## Contrastes secundarios significativos

| Modelo | Dataset | Prompt | Delta SARI | IC bootstrap 95 % | q BH |
|---|---|---|---:|---|---:|
| Llama 3.1 8B | plaba | iso | +2.5639 | [1.7934, 3.3202] | 3.00651e-08 |
| Llama 3.1 8B | plaba | iso_examples | +2.7640 | [1.7984, 3.7396] | 1.11429e-06 |
| Mixtral 8x7B | cochrane | iso | -1.6498 | [-2.4639, -0.8612] | 0.000271355 |
| Mixtral 8x7B | cochrane | iso_examples | -1.4237 | [-2.4183, -0.4094] | 0.0127527 |
| Mixtral 8x7B | plaba | iso | -2.7152 | [-3.8544, -1.5727] | 2.7918e-05 |
| Mixtral 8x7B | tsar2025 | iso | -3.4479 | [-4.9818, -1.8402] | 0.000115433 |

## Precisión y comparación

Puntuaciones individuales a dos decimales, como las celdas zero-shot del análisis principal. El Wilcoxon anterior usaba esa precisión, pero sus diferencias medias e intervalos publicados usaban puntuaciones sin redondear. Cambio absoluto máximo de delta debido exclusivamente a precisión: 0.00040313 SARI. Los CSV descriptivos originales permanecen intactos.
La tabla comparativa conserva los p de Wilcoxon, q BH por familia, deltas e intervalos anteriores. El cambio inferencial combina corrección por dependencia, contraste de medias en lugar de rangos y convenciones CR1/t. No atribuir todo cambio exclusivamente al agrupamiento.

## Consecuencias científicas

Se mantiene la conclusión estadística de la ablación: no se detecta un cambio de SARI al retirar el bloque en ninguna de las 12 comparaciones primarias. Tampoco cambia ninguna decisión secundaria. La ausencia de rechazo no demuestra equivalencia ni ausencia de efectos; SARI no mide directamente organización, jerarquía o comprensión. Los contrastes secundarios describen diferencias frente al baseline y no aíslan el efecto del bloque eliminado.

Los resultados siguen condicionados a las ejecuciones y fuentes observadas. Se conservan las limitaciones de comparación histórica, longitud de prompt y salidas truncadas. La corrección por fuente resuelve la dependencia de PLABA, no estas otras limitaciones.

## Verificación de alineación

Correcta por fila, identificador, fuente, referencias y salida en todas las configuraciones.

## Verificación de PLABA

148 pares, 110 fuentes, 38 con dos referencias; cada identificador corresponde a un único texto fuente.

## Verificación del bootstrap

Una multiplicidad compartida por todas las filas y configuraciones de cada fuente. Comprobadas las 10 000 réplicas contra cálculo alternativo de numeradores y denominadores. Pruebas sintéticas con expansión explícita a filas en test_analysis.py.

## Verificación del estimando

Las diferencias coinciden con la media directa por par. Cada réplica divide por el número de pares incluidos, que puede variar en PLABA; no promedia medias de fuente con igual peso.

## Verificación de los contrastes

Exactamente 24: 12 primarios y 12 secundarios; ambas configuraciones de prompt, modelos y tres datasets.

## Verificación de BH

Dos familias separadas de 12, comprobadas contra implementación independiente por ordenación y mínimos acumulados.

## Verificación de reproducibilidad

Semilla 20261104, igual al análisis principal unificado actual. Las 10 000 réplicas se repiten con igualdad exacta; versiones y hashes registrados.

## Verificación de conservación

Hashes de todos los archivos previos de ablación y de los inputs comprobados antes de escribir resultados. Las únicas escrituras se dirigen a la carpeta independiente de entrega.

## Uso de las tablas S6

S6_primary.tex y S6_secondary.tex son propuestas independientes para reemplazar únicamente las tablas estadísticas correspondientes. Requieren longtable, booktabs y pdflscape. S6_tables_preview.tex permite compilar ambas aparte. No insertar además la antigua tabla de sensibilidad como si fuera el nuevo análisis principal. La prosa antigua sobre Wilcoxon, bootstrap por filas y dependencia no modelada necesitará actualización posterior; aquí no se ha modificado ningún documento.
