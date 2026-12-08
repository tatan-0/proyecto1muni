# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Funcionarios municipales y equipos de las delegaciones de La Serena que consultan el seguimiento de resultados territoriales y mantienen los catálogos del sistema.

## Product Purpose

El Sistema de Gestión de Resultados (SGR) reúne la consulta del seguimiento territorial de las delegaciones y la administración de los catálogos que organizan esa información. El éxito consiste en que sus usuarios puedan entender el estado de los resultados y mantener esos datos de referencia desde una interfaz municipal clara.

## Operating Context

- Aplicación académica construida para la Municipalidad de La Serena.
- Las vistas principales incluyen dashboard por rol, ficha de funcionario, agenda/tubo, validación de evidencias, semáforo, resumen de delegación, vista por cargos, rezagados, atención social, alertas, auditoría y exportación.
- El usuario del proyecto tiene a cargo Diseño y Experiencia de Usuario (UX/UI), prototipos funcionales, consistencia visual, adaptación responsive e integración de retroalimentación. La seguridad técnica está fuera de su responsabilidad asignada.

## Capabilities and Constraints

- Django sirve la aplicación web y persiste los catálogos maestros en una base de datos. El desarrollo local usa SQLite; el proyecto documenta MySQL para despliegue.
- Los catálogos incluyen delegaciones, cargos con funciones y responsabilidades, funcionarios, indicadores/funciones y servicios.
- Los siete perfiles descritos en el Descriptor de Funciones 2026 se cargan como cargos de referencia y sus responsabilidades aparecen en la ficha del funcionario.
- Los indicadores, ponderadores y metas trimestrales de la matriz SGR se cargan con `load_demo_data` y se versionan por período de medición.
- Los registros de demostración son ficticios.
- Las gestiones (con código de evidencia y validación), ausencias, compromisos del tubo de trabajo, felicitaciones, reclamos, casos sociales, comentarios y auditoría se guardan en la base de datos.
- El cumplimiento y el semáforo se calculan con las reglas de Octubre 2026 y la matriz SGR (ver `docs/reglas-negocio.md`); todos los valores de negocio son parámetros del período.
- Una gestión solo aporta avance si su indicador pertenece al cargo actual del funcionario; los registros históricos incompatibles se muestran como no contabilizables.
- No se confirmó un diferenciador de mercado ni se deben inventar afirmaciones de impacto o resultados institucionales.

## Brand Commitments

- Usar el nombre institucional Municipalidad de La Serena y el nombre SGR.
- Conservar la identidad cromática de la interfaz municipal existente. El usuario pidió evitar una presentación excesivamente minimalista y mantener sus colores.
- Mantener el contenido y los datos de demostración claramente identificados como ficticios.

## Evidence on Hand

- `README.md`: propósito, capacidades, alcance de demostración y stack.
- `gestion/models.py`: estructura persistente de delegaciones, cargos, funcionarios, indicadores y servicios.
- `gestion/urls.py` y `gestion/templates/gestion/`: vistas y terminología actualmente implementadas.
- `db.sqlite3`: base local de desarrollo; no constituye evidencia de datos municipales reales.

## Product Principles

- Mostrar con claridad qué información está guardada y qué partes aún son demostrativas.
- Organizar el seguimiento según delegaciones y responsabilidades municipales.
- Permitir mantener los catálogos de referencia desde el sistema.
- Mantener una experiencia visual institucional, coherente y adaptable a distintos tamaños de pantalla.
