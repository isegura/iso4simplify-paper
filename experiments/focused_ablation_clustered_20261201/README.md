# Inferencia de ablación corregida por fuentes

## Estado definitivo

Este es el análisis estadístico definitivo de la ablación. Sustituye para la
inferencia al análisis anterior de Wilcoxon/BH y bootstrap por filas, que se
conserva por trazabilidad. No cambia ninguna de las 24 decisiones de
significación: 0/12 contrastes primarios y los mismos 6/12 secundarios rechazan.
No se ha actualizado el repositorio independiente del paper desde esta entrega.

Entrega independiente. No sustituye ni modifica físicamente el manuscrito, S6,
la respuesta a revisores, los resultados anteriores o las predicciones.
Los resultados corregidos están en `results/`; el protocolo anterior permanece
en `experiments/focused_ablation/combined/wilcoxon_bh/`.

## Reproducir

Desde la raíz del repositorio, usando el entorno existente:

```powershell
.venv-eval/Scripts/python.exe -m unittest discover -s experiments/focused_ablation_clustered_20261201 -p test_analysis.py -v
.venv-eval/Scripts/python.exe experiments/focused_ablation_clustered_20261201/analyze.py --output experiments/focused_ablation_clustered_20261201/reproduction
```

El script rechaza un directorio de salida existente. No importa módulos de
generación o evaluación de métricas; solo lee puntuaciones y predicciones
existentes. La semilla es 20261104, igual a la del análisis principal unificado
actual. Se registran versiones de numpy/pandas/scipy y hashes de inputs y código.
Las dependencias mínimas exactas están en `requirements-statistics.txt`; el
entorno de ejecución existente utiliza Python 3.11. No se necesita GPU, Ollama,
PyTorch ni cargar métricas para ejecutar este análisis sobre los datos guardados.

El núcleo compartido `experiments/reviewer2_concern2/statistics_core.py` y los
59 inputs enumerados en `results/methodology.json` ya están versionados. El
script necesita conservar la estructura del repositorio para resolver sus rutas.
`results/verification.json` contiene hashes de los archivos anteriores tal como
estaban al ejecutar el análisis: es una evidencia histórica. La actualización
posterior del README del análisis antiguo se registra por separado en
`audits/repository_stabilization_20261201/`; no se alteran esos certificados.
Un hash histórico de `__pycache__` no es una dependencia reproducible y esa caché
no debe incorporarse a Git.

## Especificación

- 30 medias de celda: dos modelos, tres datasets y cinco configuraciones
  (baseline, full ISO, full ISO+examples y sus dos ablaciones). El baseline se
  incluye una sola vez por modelo/dataset, aunque aparece en dos contrastes.
- 3.730 puntuaciones, 335 grupos dataset/text_id, 30 parámetros.
- Mismo `fit_clustered`, `test_contrasts`, `adjust_by_family` y
  `cluster_bootstrap` que el estudio principal. No se altera su núcleo congelado.
- CR1 = G/(G−1) × (N−1)/(N−p); t bilateral con 124, 109 o 99 grados de libertad
  según dataset. La corrección finita usa las dimensiones del modelo conjunto
  de ablación, no las del modelo principal de 162 celdas ni modelos distintos
  seleccionados por resultado.
- Estimando por par: suma de SARI / número de pares. Agrupar sumas y recuentos
  para inferencia no convierte el estimando en una media equiponderada por fuente.
- Bootstrap estratificado por dataset: una multiplicidad entera compartida por
  todas las referencias y configuraciones de la fuente. En PLABA el denominador
  por réplica puede variar. 10.000 réplicas, percentiles 2,5/97,5 puntuales.
- Dos familias BH de 12, q < 0,05. No se usa la anterior sensibilidad BH de 24
  como regla de decisión nueva.
- SARI individuales a dos decimales, coherentes con las celdas zero-shot del
  estudio principal; se documenta el cambio frente a los deltas/IC anteriores
  basados en valores sin redondear. No se recalculan métricas.

## Archivos

- `all_24_contrasts.csv`: resultados actuales, incluido SE robusto, t, df y CI t
  adicional claramente separado del CI bootstrap principal.
- `comparison_previous_vs_clustered.csv`: valores anteriores y actuales,
  diferencia de estimación por precisión e indicador de cambio de significación.
- `S6_primary.tex`, `S6_secondary.tex`: tablas estadísticas de sustitución
  independientes, en páginas apaisadas. Requieren booktabs, longtable y pdflscape.
- `S6_tables_preview.tex`: documento mínimo para comprobar las tablas aparte.
- `methodology.json`, `verification.json`, `complete.json`: método, verificaciones
  y hashes. `REPORT.md`: resultados y consecuencias científicas.
- `clusters.csv`, `cell_estimates.csv`, `sufficient_statistics.npz` y
  `bootstrap_contrasts.npy`: trazabilidad del ajuste y las réplicas.

Las comparaciones del CSV anterior/nuevo emparejan por familia, modelo, dataset
y prompt. Los cambios de p/q reflejan tanto el nuevo contraste de medias como
la corrección por dependencia, no un efecto aislado del agrupamiento.
