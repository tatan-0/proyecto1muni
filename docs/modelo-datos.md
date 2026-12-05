# Modelo de datos — SGR La Serena (Etapa 3)

Entidades de la app `gestion` y sus relaciones. `User` es el usuario de Django; los roles son grupos (ADMINISTRADOR, COORDINADOR, DELEGADO, VERIFICADOR, CONSULTA, FUNCIONARIO/PROFESIONAL).

```mermaid
erDiagram
    User ||--o| Funcionario : "ficha SGR"
    User ||--o| PerfilUsuario : "sector de la cuenta"
    Delegacion ||--o{ Funcionario : agrupa
    Delegacion ||--o{ PerfilUsuario : sector
    Delegacion ||--o{ OrganizacionComunitaria : territorio
    Delegacion ||--o{ Compromiso : "tubo de trabajo"
    Delegacion ||--o{ Tarea : sector
    Cargo ||--o{ Funcionario : cargo
    Cargo ||--o{ Indicador : "ítems de la matriz"
    Cargo ||--o{ IndicadorPeriodo : "ítems versionados"
    Cargo ||--o{ ExcepcionPonderacion : excepción

    PeriodoMedicion ||--o{ IndicadorPeriodo : "copia de ítems"
    PeriodoMedicion ||--o{ ExcepcionPonderacion : "RN-001"
    PeriodoMedicion ||--o{ ResultadoPeriodo : "snapshot al cierre"
    PeriodoMedicion ||--o{ MetaIndividual : metas
    PeriodoMedicion ||--o{ Compromiso : "por fecha de solicitud"
    PeriodoMedicion ||--o{ AjusteDesempeno : "felicitaciones y reclamos"
    Indicador ||--o{ IndicadorPeriodo : versiona
    Indicador ||--o{ MetaIndividual : "meta propia"
    Indicador ||--o{ Gestion : "ítem que suma"
    Indicador ||--o{ Tarea : "ítem de la tarea"
    IndicadorPeriodo ||--o{ ResultadoPeriodo : resultado

    Funcionario ||--o{ Gestion : registra
    Funcionario ||--o{ Ausencia : ausencias
    Funcionario ||--o{ MetaIndividual : metas
    Funcionario ||--o{ Compromiso : responsable
    Funcionario ||--o{ AjusteDesempeno : recibe
    Funcionario ||--o{ CasoSocial : "gestor social"
    Funcionario ||--o{ ResultadoPeriodo : resultado

    Gestion }o--o| Compromiso : "ingreso al tubo"
    Gestion |o--o| Tarea : "tarea aprobada (1:1)"
    Gestion }o--o| OrganizacionComunitaria : organización
    Gestion ||--o{ Comentario : comentarios
    Compromiso ||--o{ CompromisoHistorial : historial
    Compromiso ||--o{ Comentario : comentarios
    AreaApoyo ||--o{ Compromiso : apoyo
    OrganizacionComunitaria ||--o{ Compromiso : organización
    Tarea ||--o{ Evidencia : fotos

    TipoAtencion ||--o{ SubAtencion : detalle
    TipoAtencion ||--o{ CasoSocial : tipo
    SubAtencion ||--o{ CasoSocial : subatención
    CasoSocial ||--o{ GestionCaso : "máximo 3"
    GestionCaso |o--o| Gestion : "gestión contabilizable (1:1)"

    User ||--o{ RegistroAuditoria : "auditoría inmutable"
    User ||--o{ AlertaRevisada : "alertas revisadas"
    Servicio {
        string nombre
        bool activo
    }

    PeriodoMedicion {
        string nombre
        date fecha_inicio
        date fecha_termino
        string estado "ABIERTO/CERRADO"
        decimal tope_item_pct
        decimal tope_total_pct
        decimal valor_felicitacion_pct
        int max_felicitaciones
        decimal umbral_colectivo_pct
        decimal umbral_ambar_pct
        int max_gestiones_diarias
        int dias_alerta_vencimiento
        int dias_alerta_sin_ingreso
    }
    Gestion {
        string codigo_evidencia "PREFIJO+MMDD-NNNN"
        date fecha
        string estado_validacion "PENDIENTE/APROBADA/RECHAZADA/CORRECCION"
        image foto_evidencia
        bool ingreso_a_tubo
        int version "concurrencia optimista"
    }
    Compromiso {
        int numero "correlativo por delegación"
        date fecha_solicitud
        date fecha_compromiso
        string estado "INGRESADO/PENDIENTE/EN_PROCESO/REALIZADO"
        date fecha_realizado
        int version
    }
    CasoSocial {
        date fecha_ingreso
        string usuario_nombre
        string identificador_usuario "enmascarado en pantalla"
        bool requiere_visita
        bool ingreso_a_tubo
    }
    GestionCaso {
        int orden "1 a 3"
        string tipo
        date fecha_programada_visita
        date fecha_realizada
    }
    AjusteDesempeno {
        string tipo "FELICITACION/RECLAMO"
        string medio
        decimal valor_pct "congelado al ingresar"
        bool por_mala_atencion
    }
    RegistroAuditoria {
        datetime fecha
        string accion
        string entidad
        json valor_anterior
        json valor_nuevo
        ip ip
    }
```

## Notas

- **Versionado:** los cálculos de un período leen `IndicadorPeriodo`, no `Indicador`, así que cambiar el catálogo no altera períodos pasados.
- **Inmutables:** una `Gestion` APROBADA, un `RegistroAuditoria` y un `ResultadoPeriodo` no se modifican ni se borran. Un período CERRADO no admite cambios en sus registros.
- **Sin doble conteo:** `Gestion.tarea` y `GestionCaso.gestion` son 1:1, así que una tarea aprobada o una gestión de un caso social generan como máximo una `Gestion` contabilizable.
- Los parámetros de negocio viven en `PeriodoMedicion`; el reclamo por cargo vive en `Cargo.valor_reclamo_pct`.
