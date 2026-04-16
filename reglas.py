"""
reglas.py — Reglas de negocio para cada fase del cálculo de comisiones.

Fase 1: Comisiones por Recaudo (query_base, excluyendo Sodimac/Alfagres)
Fase 2: Comisiones por Ventas (ventas_netas, solo Sodimac/Alfagres)
Fase 3: Penalización por Cartera Vencida (>89 días)
Fase 4: Penalización por Devoluciones
"""

import pandas as pd
from utils import (
    clasificar_cliente, buscar_comision, es_asesor_excluido,
    normalizar_asesor, leer_numero, calcular_base_sin_iva
)
from validaciones import RegistroValidaciones, RegistroAuditoria


# =============================================================================
# FASE 1 — COMISIONES POR RECAUDO
# =============================================================================

def fase1_recaudo(df: pd.DataFrame, mapa_asesores: dict,
                  validaciones: RegistroValidaciones,
                  auditoria: RegistroAuditoria) -> pd.DataFrame:
    """
    Calcula comisiones por recaudo.
    
    Archivo: query_base
    Detecta columnas por nombre de header para manejar variaciones entre meses.
    """
    resultados = {}  # {asesor: total_comision}
    
    # Detectar columnas por nombre
    cols = {str(c).strip().lower(): i for i, c in enumerate(df.columns)}
    
    idx_asesor = next((v for k, v in cols.items() if "nombre de empleado" in k), 1)
    idx_numdoc = next((v for k, v in cols.items() if "número de documento" in k or "numero de documento" in k), 2)
    idx_codigo = next((v for k, v in cols.items() if "código de deudor" in k or "codigo de deudor" in k), 3)
    idx_nombre = next((v for k, v in cols.items() if "nombre de deudor" in k), 4)
    idx_total = next((v for k, v in cols.items() if "total del documento" in k), None)
    if idx_total is None:
        idx_total = next((v for k, v in cols.items() if "total" in k and "documento" in k and "(me)" not in k and "(ms)" not in k), 7)
    idx_base = next((v for k, v in cols.items() if "base comisión" in k or "base comision" in k), 8)
    
    for idx, row in df.iterrows():
        fila_num = idx + 2  # +2 por header y 0-index
        
        asesor = str(row.iloc[idx_asesor]) if pd.notna(row.iloc[idx_asesor]) else ""
        num_doc = str(row.iloc[idx_numdoc]) if pd.notna(row.iloc[idx_numdoc]) else ""
        codigo = str(row.iloc[idx_codigo]) if pd.notna(row.iloc[idx_codigo]) else ""
        nombre_cliente = str(row.iloc[idx_nombre]) if pd.notna(row.iloc[idx_nombre]) else ""
        total_documento = leer_numero(row.iloc[idx_total])
        base_comision_i = leer_numero(row.iloc[idx_base])
        
        # CN usa Base Comisión (ya sin IVA), CE usa Total documento (no tiene IVA)
        if str(codigo).startswith("CE"):
            base_comision = total_documento
        else:
            base_comision = base_comision_i
        
        # Excluir asesores no válidos
        if es_asesor_excluido(asesor):
            validaciones.agregar(
                "excluido", "Fase 1 - Recaudo", f"Asesor excluido: {asesor}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="query_base"
            )
            continue
        
        if not asesor or asesor.strip() == "":
            continue
        
        # Clasificar cliente
        clasif = clasificar_cliente(codigo, nombre_cliente)
        tipo_cliente = clasif["tipo"]
        
        # Excluir Sodimac y Alfagres (van en Fase 2)
        if tipo_cliente in ("sodimac", "alfagres"):
            validaciones.agregar(
                "info", "Fase 1 - Recaudo",
                f"Excluido de recaudo (va a ventas): {tipo_cliente}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="query_base", valor=base_comision
            )
            continue
        
        if tipo_cliente == "no_clasificado":
            validaciones.agregar(
                "alerta", "Fase 1 - Recaudo",
                f"Cliente no clasificado, código: {codigo}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="query_base", valor=base_comision
            )
            continue
        
        if clasif["conflicto"]:
            validaciones.agregar(
                "conflicto", "Fase 1 - Recaudo",
                clasif["detalle_conflicto"],
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="query_base"
            )
        
        # Buscar comisión
        match = buscar_comision(mapa_asesores, asesor, tipo_cliente, codigo)
        
        if not match["encontrado"]:
            validaciones.agregar(
                "no_encontrado", "Fase 1 - Recaudo",
                f"Asesor/tipo no encontrado en tabla: {asesor} / {tipo_cliente}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="query_base", valor=base_comision
            )
            continue
        
        # Si la base en tabla es "Ventas", este asesor no comisiona por recaudo
        if match["base"].strip().lower() == "ventas":
            continue
        
        porcentaje = match["comision"]
        valor_comision = base_comision * porcentaje
        
        # Acumular
        if asesor not in resultados:
            resultados[asesor] = 0.0
        resultados[asesor] += valor_comision
        
        # Auditoría
        auditoria.agregar(
            fase="Fase 1 - Recaudo",
            archivo="query_base",
            fila=fila_num,
            asesor=asesor,
            codigo_cliente=codigo,
            nombre_cliente=nombre_cliente,
            tipo_cliente=tipo_cliente,
            base_valor=base_comision,
            porcentaje=porcentaje,
            valor_calculado=valor_comision,
            tipo_operacion="comision_recaudo",
            metodo_clasificacion=clasif["metodo"],
            observaciones=f"Match: {match['metodo_match']}",
            numero_documento=num_doc
        )
    
    return pd.DataFrame([
        {"Asesor": k, "Comision_Recaudo": v}
        for k, v in resultados.items()
    ])


# =============================================================================
# FASE 2 — COMISIONES POR VENTAS (Sodimac + Alfagres + Firplak Tiendas)
# =============================================================================

def fase2_ventas(df: pd.DataFrame, mapa_asesores: dict,
                 validaciones: RegistroValidaciones,
                 auditoria: RegistroAuditoria) -> pd.DataFrame:
    """
    Calcula comisiones por ventas netas.
    
    Archivo: ventas_netas (ya consolidado: ventas + notas crédito)
    Columnas:
        C (idx 2): Vendedor Senior
        J (idx 9): CARDCODE
        K (idx 10): CARDNAME
        V (idx 21): Valor Total
    
    Reglas:
        - Sodimac/Alfagres: todos los asesores que tengan esos tipos en tabla
        - Firplak Tiendas: asesores que tienen "firplak tiendas" en tabla,
          comisionan sobre ventas de clientes que NO son Sodimac ni Alfagres
    """
    resultados = {}
    
    for idx, row in df.iterrows():
        fila_num = idx + 2
        
        asesor = str(row.iloc[2]) if pd.notna(row.iloc[2]) else ""
        num_doc = str(row.iloc[1]) if pd.notna(row.iloc[1]) else ""  # Col B: DOCNUM
        cardcode = str(row.iloc[9]) if pd.notna(row.iloc[9]) else ""
        cardname = str(row.iloc[10]) if pd.notna(row.iloc[10]) else ""
        valor_total = leer_numero(row.iloc[21])
        
        # Excluir asesores no válidos
        if es_asesor_excluido(asesor):
            continue
        
        if not asesor or asesor.strip() == "":
            continue
        
        # Clasificar cliente
        clasif = clasificar_cliente(cardcode, cardname)
        tipo_cliente = clasif["tipo"]
        
        # Determinar qué tipo buscar en la tabla de comisiones
        tipo_busqueda = None
        
        if tipo_cliente in ("sodimac", "alfagres"):
            # Sodimac/Alfagres: buscar con ese tipo exacto
            tipo_busqueda = tipo_cliente
        else:
            # Para clientes normales (nacional/internacional):
            # Verificar si el asesor tiene ese tipo con base "Ventas" en la tabla
            match_ventas = buscar_comision(mapa_asesores, asesor, tipo_cliente, cardcode)
            if match_ventas["encontrado"] and match_ventas["base"].strip().lower() == "ventas":
                tipo_busqueda = tipo_cliente
            else:
                # Este asesor no comisiona sobre ventas de este tipo de cliente
                continue
        
        # Buscar comisión
        match = buscar_comision(mapa_asesores, asesor, tipo_busqueda, cardcode)
        
        if not match["encontrado"]:
            validaciones.agregar(
                "no_encontrado", "Fase 2 - Ventas",
                f"Asesor/tipo no encontrado en tabla: {asesor} / {tipo_busqueda}",
                asesor=asesor, codigo=cardcode, cliente=cardname,
                fila=fila_num, archivo="ventas_netas", valor=valor_total
            )
            continue
        
        porcentaje = match["comision"]
        valor_comision = valor_total * porcentaje
        
        if asesor not in resultados:
            resultados[asesor] = 0.0
        resultados[asesor] += valor_comision
        
        auditoria.agregar(
            fase="Fase 2 - Ventas",
            archivo="ventas_netas",
            fila=fila_num,
            asesor=asesor,
            codigo_cliente=cardcode,
            nombre_cliente=cardname,
            tipo_cliente=tipo_busqueda,
            base_valor=valor_total,
            porcentaje=porcentaje,
            valor_calculado=valor_comision,
            tipo_operacion="comision_ventas",
            metodo_clasificacion=clasif["metodo"],
            observaciones=f"Match: {match['metodo_match']}",
            numero_documento=num_doc
        )
    
    return pd.DataFrame([
        {"Asesor": k, "Comision_Ventas": v}
        for k, v in resultados.items()
    ])


# =============================================================================
# FASE 3 — PENALIZACIÓN POR CARTERA VENCIDA (>89 días)
# =============================================================================

def fase3_cartera(df: pd.DataFrame, mapa_asesores: dict,
                  validaciones: RegistroValidaciones,
                  auditoria: RegistroAuditoria) -> pd.DataFrame:
    """
    Calcula penalización por cartera vencida (>89 días de atraso).
    
    Archivo: cartera_vencida
    Columnas:
        A (idx 0): Empleado de Ventas
        B (idx 1): Codigo del Cliente
        C (idx 2): Nombre del Cliente
        D (idx 3): Recibo de caja No
        J (idx 9): Días de atraso
        L (idx 11): Pago aplicado
    
    Reglas:
        - Solo filas con dias_atraso > 89
        - penalizacion = (Pago_aplicado / 1.19) * porcentaje
    """
    resultados = {}
    
    for idx, row in df.iterrows():
        fila_num = idx + 2
        
        asesor = str(row.iloc[0]) if pd.notna(row.iloc[0]) else ""
        codigo = str(row.iloc[1]) if pd.notna(row.iloc[1]) else ""
        nombre_cliente = str(row.iloc[2]) if pd.notna(row.iloc[2]) else ""
        num_doc = str(row.iloc[3]) if pd.notna(row.iloc[3]) else ""  # Col D: Recibo de caja No
        dias_atraso_raw = row.iloc[9]   # Col J: Días de atraso
        dias_atraso = leer_numero(dias_atraso_raw)
        pago_total = leer_numero(row.iloc[11])  # Col L: Pago aplicado
        
        # Saltar filas sin datos de días
        if pd.isna(dias_atraso_raw) or dias_atraso == 0:
            continue
        
        # Solo >89 días
        if dias_atraso <= 89:
            continue
        
        if es_asesor_excluido(asesor):
            continue
        
        if not asesor or asesor.strip() == "":
            continue
        
        # Clasificar cliente
        clasif = clasificar_cliente(codigo, nombre_cliente)
        tipo_cliente = clasif["tipo"]
        
        if tipo_cliente == "no_clasificado":
            validaciones.agregar(
                "alerta", "Fase 3 - Cartera",
                f"Cliente no clasificado en cartera: {codigo}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="cartera_vencida", valor=pago_total
            )
            continue
        
        # Buscar comisión
        match = buscar_comision(mapa_asesores, asesor, tipo_cliente, codigo)
        
        if not match["encontrado"]:
            validaciones.agregar(
                "no_encontrado", "Fase 3 - Cartera",
                f"Asesor/tipo no encontrado: {asesor} / {tipo_cliente}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="cartera_vencida", valor=pago_total
            )
            continue
        
        # REGLA: Si la base es "Ventas", no aplica penalización de cartera
        if match["base"].strip().lower() == "ventas":
            continue
        
        porcentaje = match["comision"]
        base_sin_iva = calcular_base_sin_iva(pago_total, codigo)
        penalizacion = base_sin_iva * porcentaje
        
        if asesor not in resultados:
            resultados[asesor] = 0.0
        resultados[asesor] += penalizacion
        
        auditoria.agregar(
            fase="Fase 3 - Cartera Vencida",
            archivo="cartera_vencida",
            fila=fila_num,
            asesor=asesor,
            codigo_cliente=codigo,
            nombre_cliente=nombre_cliente,
            tipo_cliente=tipo_cliente,
            base_valor=pago_total,
            porcentaje=porcentaje,
            valor_calculado=penalizacion,
            tipo_operacion="penalizacion_cartera",
            metodo_clasificacion=clasif["metodo"],
            observaciones=f"Días atraso: {int(dias_atraso)}. Base sin IVA: {base_sin_iva:,.2f}",
            numero_documento=num_doc
        )
    
    return pd.DataFrame([
        {"Asesor": k, "Penalizacion_Cartera": v}
        for k, v in resultados.items()
    ])


# =============================================================================
# FASE 4 — PENALIZACIÓN POR DEVOLUCIONES
# =============================================================================

def fase4_devoluciones(df: pd.DataFrame, mapa_asesores: dict,
                       validaciones: RegistroValidaciones,
                       auditoria: RegistroAuditoria) -> pd.DataFrame:
    """
    Calcula penalización por devoluciones.
    
    Detecta automáticamente el layout del archivo:
    
    Layout A (10 cols - feb):
        A=#, C=Proveedor, E=Nombre, F=Importe, I=Empleado
    
    Layout B (6 cols - ene):
        A=NumeroPago, C=CodigoProveedor, D=NombreProveedor, E=Importe, F=EmpleadoVentas
    """
    resultados = {}
    
    # Detectar layout por número de columnas
    ncols = len(df.columns)
    if ncols >= 9:
        # Layout A (febrero): cols originales
        idx_doc, idx_codigo, idx_nombre, idx_importe, idx_asesor = 0, 2, 4, 5, 8
    else:
        # Layout B (enero): 6 columnas
        idx_doc, idx_codigo, idx_nombre, idx_importe, idx_asesor = 0, 2, 3, 4, 5
    
    for idx, row in df.iterrows():
        fila_num = idx + 2
        
        num_doc = str(row.iloc[idx_doc]) if pd.notna(row.iloc[idx_doc]) else ""
        codigo = str(row.iloc[idx_codigo]) if pd.notna(row.iloc[idx_codigo]) else ""
        nombre_cliente = str(row.iloc[idx_nombre]) if pd.notna(row.iloc[idx_nombre]) else ""
        importe = leer_numero(row.iloc[idx_importe])
        asesor = str(row.iloc[idx_asesor]) if pd.notna(row.iloc[idx_asesor]) else ""
        
        if es_asesor_excluido(asesor):
            continue
        
        if not asesor or asesor.strip() == "":
            continue
        
        # Clasificar cliente
        clasif = clasificar_cliente(codigo, nombre_cliente)
        tipo_cliente = clasif["tipo"]
        
        if tipo_cliente == "no_clasificado":
            validaciones.agregar(
                "alerta", "Fase 4 - Devoluciones",
                f"Cliente no clasificado: {codigo}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="devoluciones", valor=importe
            )
            continue
        
        # Buscar comisión
        match = buscar_comision(mapa_asesores, asesor, tipo_cliente, codigo)
        
        if not match["encontrado"]:
            validaciones.agregar(
                "no_encontrado", "Fase 4 - Devoluciones",
                f"Asesor/tipo no encontrado: {asesor} / {tipo_cliente}",
                asesor=asesor, codigo=codigo, cliente=nombre_cliente,
                fila=fila_num, archivo="devoluciones", valor=importe
            )
            continue
        
        # REGLA: Si la base es "Ventas", no aplica penalización de devoluciones
        if match["base"].strip().lower() == "ventas":
            continue
        
        porcentaje = match["comision"]
        base_sin_iva = calcular_base_sin_iva(importe, codigo)
        penalizacion = base_sin_iva * porcentaje
        
        if asesor not in resultados:
            resultados[asesor] = 0.0
        resultados[asesor] += penalizacion
        
        auditoria.agregar(
            fase="Fase 4 - Devoluciones",
            archivo="devoluciones",
            fila=fila_num,
            asesor=asesor,
            codigo_cliente=codigo,
            nombre_cliente=nombre_cliente,
            tipo_cliente=tipo_cliente,
            base_valor=importe,
            porcentaje=porcentaje,
            valor_calculado=penalizacion,
            tipo_operacion="penalizacion_devolucion",
            metodo_clasificacion=clasif["metodo"],
            observaciones="",
            numero_documento=num_doc
        )
    
    return pd.DataFrame([
        {"Asesor": k, "Penalizacion_Devoluciones": v}
        for k, v in resultados.items()
    ])


# =============================================================================
# DETECCIÓN DE DOBLE AFECTACIÓN
# =============================================================================

def detectar_doble_afectacion(auditoria: RegistroAuditoria,
                               validaciones: RegistroValidaciones):
    """
    Detecta asesores+clientes que aparecen tanto en cartera vencida como en devoluciones.
    """
    df = auditoria.obtener_dataframe()
    
    cartera = df[df["fase"].str.contains("Cartera")][["asesor", "codigo_cliente"]].drop_duplicates()
    devol = df[df["fase"].str.contains("Devoluciones")][["asesor", "codigo_cliente"]].drop_duplicates()
    
    if cartera.empty or devol.empty:
        return
    
    cruces = pd.merge(cartera, devol, on=["asesor", "codigo_cliente"], how="inner")
    
    for _, row in cruces.iterrows():
        validaciones.agregar(
            "doble_afectacion", "Consolidado",
            f"Asesor {row['asesor']} con cliente {row['codigo_cliente']} "
            f"aparece en cartera vencida Y devoluciones",
            asesor=row["asesor"],
            codigo=row["codigo_cliente"]
        )


# =============================================================================
# FASE 5 — RECONCILIACIONES
# =============================================================================

# Tipos de documento que generan movimiento
RECONC_TIPO_SUMA = {"RF"}      # Factura → suma comisión
RECONC_TIPO_RESTA = {"PR", "NC"}  # PR=Pago recibido, NC=Nota crédito rebate → restan comisión
RECONC_TIPO_IGNORADO = {"RC", "ID", "46"}  # Se ignoran en cálculo


def fase5_reconciliaciones(df: pd.DataFrame, mapa_asesores: dict,
                           validaciones: RegistroValidaciones,
                           auditoria: RegistroAuditoria) -> pd.DataFrame:
    """
    Calcula ajustes por reconciliaciones.
    
    Archivo: reconciliaciones
    Columnas:
        A (idx 0): Numero de reconciliación
        E (idx 4): Empleado de ventas
        F (idx 5): Tipo de documento (RF/PR/RC/NC/ID/46)
        H (idx 7): Código cliente
        I (idx 8): Nombre cliente
        L (idx 11): Valor
    
    Reglas:
        - Excluir Sodimac/Alfagres
        - Solo procesar reconciliaciones con múltiples códigos de cliente
        - RF → suma comisión: (Valor / 1.19) * porcentaje
        - PR → resta comisión: (Valor / 1.19) * porcentaje (respetar signo)
        - RC/NC/ID/46 → ignorar
        - Tipo de cliente siempre = "cliente nacional"
    """
    from collections import defaultdict
    
    resultados = {}  # {asesor: neto_comision}
    
    # Paso 1: Agrupar por número de reconciliación y filtrar
    grupos = defaultdict(list)
    
    for idx, row in df.iterrows():
        fila_num = idx + 2
        num_reconc = str(row.iloc[0]) if pd.notna(row.iloc[0]) else ""
        nombre_cliente = str(row.iloc[8]) if pd.notna(row.iloc[8]) else ""
        nombre_norm = nombre_cliente.lower()
        
        # Excluir Sodimac y Alfagres
        if "sodimac" in nombre_norm or "alfagres" in nombre_norm:
            validaciones.agregar(
                "excluido", "Fase 5 - Reconciliaciones",
                f"Excluido por Sodimac/Alfagres: {nombre_cliente}",
                asesor=str(row.iloc[4] or ""), codigo=str(row.iloc[7] or ""),
                cliente=nombre_cliente, fila=fila_num, archivo="reconciliaciones"
            )
            continue
        
        grupos[num_reconc].append((idx, row, fila_num))
    
    # Paso 2: Filtrar solo grupos con múltiples códigos de cliente
    for num_reconc, filas in grupos.items():
        codigos_unicos = set()
        for _, row, _ in filas:
            codigo = str(row.iloc[7]) if pd.notna(row.iloc[7]) else ""
            codigos_unicos.add(codigo)
        
        if len(codigos_unicos) <= 1:
            # No es reconciliación redistribuible
            for _, row, fila_num in filas:
                validaciones.agregar(
                    "info", "Fase 5 - Reconciliaciones",
                    f"Reconciliación {num_reconc} con un solo cliente, se omite",
                    asesor=str(row.iloc[4] or ""),
                    codigo=str(row.iloc[7] or ""),
                    fila=fila_num, archivo="reconciliaciones"
                )
            continue
        
        # Paso 3: Procesar filas válidas del grupo
        for _, row, fila_num in filas:
            asesor = str(row.iloc[4]) if pd.notna(row.iloc[4]) else ""
            tipo_doc = str(row.iloc[5]) if pd.notna(row.iloc[5]) else ""
            codigo_cliente = str(row.iloc[7]) if pd.notna(row.iloc[7]) else ""
            nombre_cliente = str(row.iloc[8]) if pd.notna(row.iloc[8]) else ""
            valor = leer_numero(row.iloc[12])  # Col M: Importe aplicado (siempre positivo)
            
            # Excluir asesores no válidos
            if es_asesor_excluido(asesor) or not asesor.strip():
                continue
            
            # Determinar operación según tipo de documento
            if tipo_doc in RECONC_TIPO_IGNORADO:
                auditoria.agregar(
                    fase="Fase 5 - Reconciliaciones",
                    archivo="reconciliaciones",
                    fila=fila_num,
                    asesor=asesor,
                    codigo_cliente=codigo_cliente,
                    nombre_cliente=nombre_cliente,
                    tipo_cliente="cliente nacional",
                    base_valor=valor,
                    porcentaje=0,
                    valor_calculado=0,
                    tipo_operacion=f"ignorado ({tipo_doc})",
                    metodo_clasificacion=f"reconc:{num_reconc}",
                    observaciones=f"Tipo {tipo_doc} no genera comisión",
                    numero_documento=str(row.iloc[6] or "")
                )
                continue
            
            if tipo_doc not in RECONC_TIPO_SUMA and tipo_doc not in RECONC_TIPO_RESTA:
                validaciones.agregar(
                    "alerta", "Fase 5 - Reconciliaciones",
                    f"Tipo de documento desconocido: {tipo_doc}",
                    asesor=asesor, codigo=codigo_cliente,
                    fila=fila_num, archivo="reconciliaciones", valor=valor
                )
                continue
            
            # Valor vacío o cero
            if valor == 0:
                validaciones.agregar(
                    "alerta", "Fase 5 - Reconciliaciones",
                    f"Valor cero en fila con tipo {tipo_doc}",
                    asesor=asesor, codigo=codigo_cliente,
                    fila=fila_num, archivo="reconciliaciones"
                )
                continue
            
            # Clasificar por código del cliente (CN=nacional, CE=internacional)
            clasif = clasificar_cliente(codigo_cliente, nombre_cliente)
            tipo_cliente = clasif["tipo"]
            if tipo_cliente == "no_clasificado":
                tipo_cliente = "cliente nacional"  # fallback
            
            match = buscar_comision(mapa_asesores, asesor, tipo_cliente, codigo_cliente)
            
            if not match["encontrado"]:
                validaciones.agregar(
                    "no_encontrado", "Fase 5 - Reconciliaciones",
                    f"Asesor no encontrado: {asesor} / {tipo_cliente}",
                    asesor=asesor, codigo=codigo_cliente,
                    cliente=nombre_cliente,
                    fila=fila_num, archivo="reconciliaciones", valor=valor
                )
                continue
            
            # Si la base es "Ventas", no aplica reconciliación
            if match["base"].strip().lower() == "ventas":
                continue
            
            porcentaje = match["comision"]
            base_sin_iva = calcular_base_sin_iva(valor, codigo_cliente)
            comision_calculada = base_sin_iva * porcentaje
            
            # RF suma, PR resta (columna M siempre es positiva, el tipo determina el signo)
            if tipo_doc in RECONC_TIPO_SUMA:
                tipo_op = "suma"
                valor_final = comision_calculada  # Positivo: se suma
            else:  # PR
                tipo_op = "resta"
                valor_final = -comision_calculada  # Negativo: se resta
            
            # Acumular
            if asesor not in resultados:
                resultados[asesor] = 0.0
            resultados[asesor] += valor_final
            
            auditoria.agregar(
                fase="Fase 5 - Reconciliaciones",
                archivo="reconciliaciones",
                fila=fila_num,
                asesor=asesor,
                codigo_cliente=codigo_cliente,
                nombre_cliente=nombre_cliente,
                tipo_cliente=tipo_cliente,
                base_valor=valor,
                porcentaje=porcentaje,
                valor_calculado=valor_final,
                tipo_operacion=f"reconc_{tipo_op}",
                metodo_clasificacion=f"reconc:{num_reconc}",
                observaciones=f"Tipo doc: {tipo_doc}. M={valor:,.2f} / 1.19 * {porcentaje}",
                numero_documento=str(row.iloc[6] or "")
            )
    
    return pd.DataFrame([
        {"Asesor": k, "Comision_Reconciliacion": round(v, 2)}
        for k, v in resultados.items()
    ])
