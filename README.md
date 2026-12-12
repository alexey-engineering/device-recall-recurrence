# Recurrencia de retiros de dispositivos médicos

**Después de corregir un dispositivo médico y cerrar su retiro, ¿con qué frecuencia el mismo fabricante vuelve a retirar el mismo tipo de dispositivo?**

El 45 % de los retiros cerrados va seguido de otro en los cinco años siguientes (IC 95 %: 42 a 48 %). El historial es lo que más separa los casos: 22 % tras un primer retiro y 81 % a partir del quinto.

El análisis cubre 18 310 retiros cerrados de 2562 fabricantes, con datos públicos de la FDA. El resultado se entrega como [dashboard de Excel](reports/dashboard.xlsx) y como [JSON](reports/results.json).

![Hoja Resumen: 45 % de reincidencia a 5 años, curvas por número de retiro y barras por causa y especialidad](docs/dashboard.png)

<sub>Recreación de la hoja Resumen a partir de los mismos resultados. El Excel usa gráficos nativos y puede variar en detalles tipográficos.</sub>

## Resultados

| Pregunta | Resultado | Lectura |
|---|---|---|
| ¿Cuánto tarda? | 26 % reincide en el primer año | El 58 % de la reincidencia a 5 años ocurre ahí: conviene concentrar el seguimiento al inicio |
| ¿El cierre marca el final? | En el 38 % de los casos hubo otro retiro antes de cerrar el primero | La fecha de cierre es administrativa; no conviene usarla como señal de problema resuelto |
| ¿Qué causa reincide más? | Software, 66 % a 5 años | Parte del efecto es de composición: la mitad de esos retiros son de radiología. Fuera de ella baja a 55 % |
| ¿Se mantiene al ajustar? | Razón de riesgos 1,24 (IC 95 %: 1,12 a 1,37) | Frente a fallos de proceso, con igual especialidad e historial. Es la única causa con diferencia clara |
| ¿Se repite la misma falla? | 25 % a 5 años con la misma categoría de causa | Frente al 45 % global: en buena parte de los casos no se repite la categoría de causa |

**Uso previsto:** priorizar vigilancia en ingeniería biomédica, compras y calidad. Un fabricante con cuatro retiros previos del mismo tipo de dispositivo justifica más seguimiento que uno con el primero.

## Lo que estos datos no permiten afirmar

- **No prueban que las correcciones fallen.** La FDA no publica cuántas unidades hay en uso. Un fabricante con más productos en el mercado puede acumular más retiros con la misma calidad.
- **Un retiro no equivale a daño al paciente.** También puede reflejar una vigilancia interna más estricta.
- **«Mismo tipo de dispositivo» es el código de producto de la FDA**, que agrupa modelos distintos. La reincidencia no implica que fallara la misma unidad ni el mismo modelo.
- **Los años recientes casi no aportan.** El 99 % de los retiros iniciados en 2023 sigue abierto y el análisis empieza en el cierre. Con solo los iniciados antes de 2020, el resultado es 45 %.
- **La tendencia por año de cierre no es interpretable.** El modelo la incluye como control, pero está afectada por ese mismo sesgo de selección.
- **No se observa la salida del mercado.** Un fabricante que cerró cuenta como «sin reincidencia», lo que tiende a subestimarla.

## Datos

| | |
|---|---|
| **Fuente** | [openFDA](https://open.fda.gov/data/downloads/): retiros, acciones de cumplimiento y clasificación de dispositivos |
| **Corte** | Exportación del 11 de diciembre de 2026; último retiro iniciado el 6 de noviembre de 2026 |
| **Licencia** | CC0 1.0, dominio público |
| **Cobertura** | 59 989 registros, 22 825 eventos, 11 327 pares de fabricante y tipo de dispositivo |

La FDA reemplaza sus archivos en cada exportación, así que un enlace con huella fija dejaría de funcionar. Por eso el repositorio incluye una instantánea de menos de 1 MB con solo las columnas necesarias. [`manifest.json`](data/snapshot/manifest.json) guarda su SHA-256 y el de los archivos originales.

Los registros de la FDA contienen nombres, teléfonos y direcciones de contacto. La carga trabaja con una lista de columnas permitidas, de modo que esos datos no llegan a la base ni al repositorio. El fabricante aparece solo con su identificador público (FEI).

## Método

```mermaid
flowchart LR
    A[openFDA] -->|"--refresh"| B[Columnas permitidas]
    B --> C[Instantánea CSV + SHA-256]
    C --> D[(SQLite)]
    D --> E[SQL: cadenas de retiros]
    E --> F[Kaplan-Meier y Cox]
    F --> G[results.json]
    F --> H[dashboard.xlsx]
```

1. **Unidad de análisis.** Evento de retiro × fabricante × tipo de dispositivo. Un evento con cien lotes cuenta una vez y se cierra cuando se cierra el último.
2. **Desenlace.** Primer retiro del mismo fabricante y tipo de dispositivo iniciado *después* del cierre. Los casos sin nuevo retiro se censuran en la fecha de corte.
3. **Incidencia acumulada.** Kaplan-Meier, con intervalos por *bootstrap* que remuestrea fabricantes y no retiros.
4. **Efecto ajustado.** Cox para eventos recurrentes en escala de tiempo entre eventos, estratificado por especialidad y número de retiro, con errores agrupados por fabricante.

### Decisiones y alternativas

| Decisión | Alternativa descartada | Motivo |
|---|---|---|
| Contar desde el cierre | Contar desde el inicio | Responde a «después de corregir». La alternativa se publica como sensibilidad: 55 % |
| Agrupar por fabricante al estimar la incertidumbre | Tratar los retiros como independientes | Pocos fabricantes aportan muchos retiros; ignorarlo estrecha los intervalos de forma artificial |
| Estratificar por número de retiro | Incluirlo como covariable | El riesgo basal cambia de forma con el historial, no solo de nivel |
| Dejar la gravedad fuera del modelo | Ajustar por clase I, II o III | La FDA no la publica para los retiros más antiguos; incluirla eliminaría buena parte de la cohorte |
| SQLite de la biblioteca estándar | Servidor o motor adicional | Los datos caben en memoria; un motor más solo añade instalación y superficie de ataque |
| Fórmulas de Excel enlazadas a la hoja `Datos` | Valores pegados en cada hoja | Cada cifra del dashboard se puede rastrear |

### Verificación

- Las estimaciones de Cox se contrastaron con `survival::coxph` de R 4.5: las razones de riesgos coinciden en cuatro decimales y los intervalos difieren en menos de 0,0005.
- La prueba de extremo a extremo recalcula todo desde la instantánea y exige que coincida con `results.json`.
- Las pruebas comprueban también los valores dentro de cada gráfico nativo y que cada fórmula apunte a su dato.

## Reproducir

Requiere Python 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
PYTHONPATH=src .venv/bin/python -m device_recall_recurrence
.venv/bin/pytest -q
```

Tarda menos de un minuto y no usa la red una vez instaladas las dependencias. Para actualizar a la exportación vigente de la FDA (unos 390 MB), añade `--refresh`. Las cifras cambiarán, y con ellas `results.json`.

```
sql/         construcción de cadenas y calidad de datos
src/         descarga, carga, estadística y dashboard
data/        instantánea pública con su manifiesto
reports/     resultados y Excel
tests/       unidad, integración y extremo a extremo
```

## Seguridad

- Descargas solo por HTTPS desde `download.open.fda.gov`, con certificados verificados, sin redirecciones y con límite de tamaño.
- Los archivos se leen como JSON dentro del ZIP. No se extraen ni se ejecutan.
- El texto de la fuente nunca se convierte en fórmulas de Excel, y el libro no contiene macros ni vínculos externos.
- Dependencias fijadas por SHA-256, solo *wheels* y con al menos tres semanas de publicadas. Las acciones de CI se fijan por *commit*.

## Licencia

Código bajo [MIT](LICENSE). Datos de la FDA bajo CC0 1.0. Proyecto independiente, sin relación con la FDA; no es consejo clínico ni regulatorio.
